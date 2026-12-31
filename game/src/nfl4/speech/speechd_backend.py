"""Speech Dispatcher backend: the game's voices on Linux. This is inspired by Jim Kitchen.

On Linux the game speaks through Speech Dispatcher, the speech service of the desktop (playbook 7.2 and 9.4), with its own Python module
(`speechd.client`). This backend stands where SapiBackend stands on Windows and answers the same calls, so nothing else of the game changes:
every speaker (speech/roles.py) has a voice and a volume, a text may ask for a rate step or an excitement (speech/lift.py), and everything
goes through ONE first-in-first-out queue.

How it keeps the game's timing:
* One thread owns the connection. It hands the server ONE text at a time and waits for the server's END (or CANCEL) notice before the next,
  so wait_until_done() ends when the last word was heard, and a text never overtakes another whatever voice either has.
* A stop clears the queue and cancels the text that is speaking. The cancel is sent before the next text.
* The priority is "message": a game text is never dropped by the next one, and it takes the place of a screen reader's queued "text"
  messages when the screen reader speaks through Speech Dispatcher too.
* Every wait has a limit, and a lost server is connected to again, so a broken speech service never stops the game.

Voices. A saved voice is "speechd:MODULE/VOICE" (the output module and its own name for the voice). No saved voice means the player's own
Speech Dispatcher voice, which is the voice of the desktop: it is spoken on a connection where no voice is ever set. A module that lists no
voices is offered with the eight voice types every module has ("speechd:MODULE/type:female1").

Numbers. The game keeps SAPI 5's scales (-10 to 10 for the rate and the pitch, 0 to 100 for the volume), which its menus and settings.txt
use; Speech Dispatcher's go from -100 to 100. One step is ten of Speech Dispatcher's. "original" is the player's own Speech Dispatcher rate.

What Speech Dispatcher cannot do: the referee's public-address sound is made from the speech as samples, and a server that plays the speech
itself never hands them over. The referee speaks plainly; the microphone's click before and after him is a sound of the game and still plays.
"""
from __future__ import annotations

import collections
import logging
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass

from .backend import SpeechBackend
from .lift import lift_of
from .sapi5 import (DEFAULT_ROLE, PITCH_MAX, PITCH_MIN, RATE_MAX, RATE_MIN, VOLUME_MAX, VOLUME_MIN, RoleVoice, SapiStart, VoiceDetails,
                    clamp)
from .voices import VoiceCatalog, VoiceInfo

log = logging.getLogger(__name__)

CLIENT_NAME = "nfl-football-4"
PREFIX = "speechd:"
DEFAULT_ID = "speechd:default"
DEFAULT_NAME = "your Speech Dispatcher voice"
TYPE_MARK = "type:"
LANGUAGE = "en"                    # every text of the game is English
FAVOURITE = "en-us"                # and the football is American: these voices come first
STEP = 10                          # one step of the game's rate and pitch, on Speech Dispatcher's scale
SKIPPED_MODULES = frozenset({"dummy"})   # it only plays a recording that says speech is not set up

BEGIN_LIMIT = 30.0                 # another program's text may be speaking first
SPEAK_LIMIT = 10.0                 # the most a text may take: this and SPEAK_PER_CHAR for every character
SPEAK_PER_CHAR = 0.4
REPLY_LIMIT = 10.0                 # the longest the server may take to answer one command
RETRY_SECONDS = 3.0                # after a server that could not be reached

MODULE_NAMES = {"espeak-ng": "eSpeak NG", "espeak-ng-mbrola": "eSpeak NG with MBROLA", "openevv": "OpenEVV", "rhvoice": "RHVoice",
                "festival": "Festival", "flite": "Flite", "pico": "Pico", "voxin": "Voxin", "mimic3-generic": "Mimic 3",
                "piper-generic": "Piper"}
TYPE_NAMES = (("male1", "male voice 1"), ("female1", "female voice 1"), ("male2", "male voice 2"), ("female2", "female voice 2"),
              ("male3", "male voice 3"), ("female3", "female voice 3"), ("child_male", "boy's voice"), ("child_female", "girl's voice"))

ACCENTS = {"us": "American English", "gb": "British English"}

# Speech Dispatcher tells no gender, and the game says "He" or "She" of a speaker (roles.pronoun). The names of the voices that the usual
# modules have: eSpeak NG's variants (its files' "gender" lines), OpenEVV and the other Eloquence voices, RHVoice, Flite, Festival, DECtalk.
WOMEN = frozenset("""female female1 female2 female3 female4 female5 f1 f2 f3 f4 f5 child_female alicia andrea annie anika anikarobot aunty
                  belinda grandma linda shelby steph steph2 steph3 whisperf shelley sandy flo fastflo clb slt lyubov dasha evgeniya anna elena irina
                  betty rita ursula wendy allison ava samantha susan karen tessa zoe amy kathy""".split())
MEN = frozenset("""male male1 male2 male3 male4 male5 male6 male7 male8 m1 m2 m3 m4 m5 m6 m7 m8 child_male alex andy adam announcer antonio
                anxiousandy benjamin boris caleb croak david demonic denis diogo ed edward edward2 gene gene2 grandpa gustave henrique hugo iven
                iven2 iven3 iven4 jacky john kaukovalta lee marcelo marco mario max michael michel miguel mike nguyen norbert pablo paul pedro quincy
                reed ricishaymax rob robert robosoft sandro storm travis tweaky victor whisper zac rocko glen alan bdl evgeniy ksp jmk awb rms kal kal16
                harry frank dennis tom ryan""".split())


def voice_id(module: str, name: str) -> str:
    return "%s%s/%s" % (PREFIX, module, name)


def split_id(saved: str | None) -> tuple[str, str] | None:
    """(module, the module's own name of the voice) of a saved voice; None for the default voice and for a voice of another system."""
    text = (saved or "").strip()
    if text.lower() == DEFAULT_ID or not text.lower().startswith(PREFIX):
        return None
    module, slash, name = text[len(PREFIX):].partition("/")
    return (module, name) if slash and module and name else None


def gender_of(name: str) -> str:
    """"Female", "Male" or "" of a voice's name. Of "English (America)+Annie" only the variant counts."""
    tail = name.rsplit("+", 1)[-1].casefold()
    if tail.startswith(TYPE_MARK):
        tail = tail[len(TYPE_MARK):]
    words = set(re.findall(r"[^\W_]+(?:_[^\W_]+)*", tail))
    if words & WOMEN:
        return "Female"
    return "Male" if words & MEN else ""


def module_name(module: str) -> str:
    return MODULE_NAMES.get(module.lower(), module)


def spoken_name(name: str) -> str:
    """How the voice menu says a voice: "English (America), Annie", "elderly-female, American English" (OpenEVV's name is
    "enus-elderly-female", and a letter typed in the list looks for the start of a name), "male voice 1"."""
    if name.startswith(TYPE_MARK):
        return dict(TYPE_NAMES).get(name[len(TYPE_MARK):], name[len(TYPE_MARK):])
    tagged = re.fullmatch(r"en[-_]?(us|gb)-(.+)", name, re.IGNORECASE)
    if tagged:
        name = "%s, %s" % (tagged.group(2), ACCENTS[tagged.group(1).lower()])
    return name.replace("+", ", ").replace("_", " ")


# ----- the connection -----

def open_client(name: str = "game"):
    """A new connection to the player's Speech Dispatcher (started when the service is not running yet). Raises when there is none."""
    from speechd import client as speechd_client
    _find_server(speechd_client.paths.SPD_SPAWN_CMD)
    client = speechd_client.SSIPClient(CLIENT_NAME, component=name)
    _bound_replies(client, speechd_client.SSIPCommunicationError)
    return client


def _find_server(built_in: str) -> None:
    """speechd.client starts a server that does not run yet, from the path it was built with. The Nix package has the client alone, so there it
    is the server of the system, wherever that is (SPEECHD_CMD is the client's own variable for it)."""
    if not os.environ.get("SPEECHD_CMD") and not os.path.exists(built_in):
        found = shutil.which("speech-dispatcher")
        if found:
            os.environ["SPEECHD_CMD"] = found


def _bound_replies(client, error) -> None:
    """speechd.client waits for a command's answer with no limit, so a server that dies between the command and the answer would hold the
    speech thread for ever (its own source says so: "This check is dumb but seems to work"). Here the wait has an end."""
    connection = getattr(client, "_conn", None)
    waiting = getattr(connection, "_ssip_reply_semaphore", None)
    if waiting is None or not hasattr(connection, "_com_buffer") or not hasattr(connection, "_communication_thread"):
        log.debug("this speechd module has other insides; its own waiting is used")
        return

    def receive():
        until = time.monotonic() + REPLY_LIMIT
        while not waiting.acquire(timeout=0.1):
            if not connection._communication_thread.is_alive() or time.monotonic() > until:
                if waiting.acquire(blocking=False):            # the answer came at the last moment
                    break
                raise error("Speech Dispatcher did not answer")
        return connection._com_buffer.pop(0)

    connection._recv_response = receive


def read_voices(client) -> list[VoiceInfo]:
    """Every voice the game offers, the player's default voice first (index 0), then the default module's, then the other modules'. English
    voices only, unless a module has none. Inside a module the first three are a second man, a woman and a third man where the names tell:
    the radio crew takes the first voices nobody uses (extras/broadcast.py: the analyst, the reporter, the referee), and the default voice
    is nearly always the module's first man."""
    default = client.get_output_module() or ""
    modules = [m for m in client.list_output_modules() if m.lower() not in SKIPPED_MODULES]
    modules.sort(key=lambda m: m.lower() != default.lower())           # a stable sort: the others keep the server's order
    voices = [VoiceInfo(0, DEFAULT_ID, DEFAULT_NAME, module_name(default) if default else "")]
    for module in modules:
        try:
            names = list_module(client, module)
        except Exception as exc:                                       # one broken module never hides the others
            log.warning("the voices of the module %s could not be read: %s", module, exc)
            continue
        for name in names:
            voices.append(VoiceInfo(len(voices), voice_id(module, name), spoken_name(name), module_name(module)))
    return voices


def list_module(client, module: str) -> list[str]:
    client.set_output_module(module)
    listed = client.list_synthesis_voices(LANGUAGE) or client.list_synthesis_voices()
    found: list[tuple[str, str]] = []
    seen = set()
    for name, language, _variant in listed:
        if name and name.lower() not in seen:
            seen.add(name.lower())
            found.append((name, (language or "").lower().replace("_", "-")))
    if not found:
        return [TYPE_MARK + kind for kind, _ in TYPE_NAMES]
    found = [voice for voice in found if voice[1].split("-")[0] == LANGUAGE] or found        # a module may list all it has
    return _crew_first(found)


def _crew_first(found: list[tuple[str, str]]) -> list[str]:
    near = [name for name, language in found if language == FAVOURITE] or [name for name, _ in found]
    men = [name for name in near if gender_of(name) == "Male"]
    women = [name for name in near if gender_of(name) == "Female"]
    first = men[1:2] + women[:1] + men[2:3]
    if len(first) < 3:
        first += [name for name in near[1:] + near[:1] if name not in first][:3 - len(first)]
    chosen = set(first)
    rest = [name for name in near if name not in chosen]
    taken = chosen | set(rest)
    return first + rest + [name for name, _ in found if name not in taken]


class SpeechdCatalog(VoiceCatalog):
    """The voice list of F12, read on its own thread and on its own short connection, so it never holds up the speech."""

    def __init__(self, connect=lambda: open_client("voice-list")):
        super().__init__(token_source=None, com_init=False)
        self._connect = connect

    def _build(self) -> None:
        voices: list[VoiceInfo] = []
        try:
            client = self._connect()
            try:
                voices = read_voices(client)
            finally:
                client.close()
        except Exception as exc:
            log.warning("voice list unavailable: %s", exc)
        finally:
            with self._lock:
                self._voices, self._broken = voices, 0
            self._loaded.set()


class _Line:
    """One connection: what was last set on it, and the notices the server sent about its texts."""

    def __init__(self, client, changed):
        self.client = client
        self._changed = changed                       # called after every notice (the backend wakes its waits)
        self._lock = threading.Lock()
        self._notices: dict[int, set[str]] = {}
        self._set: dict[str, object] = {}
        self.base_rate = _number(client.get_rate(), 0)
        self.base_pitch = _number(client.get_pitch(), 0)
        self.base_volume = _number(client.get_volume(), 100)
        self.module = client.get_output_module() or ""
        client._conn.set_callback(self._notice)       # every notice with its number: one that comes before speak() returns is not lost
        client.set_priority("message")
        language = (client.get_language() or "").lower()
        if language and language.replace("_", "-").split("-")[0] != LANGUAGE:
            client.set_language(LANGUAGE)             # an English game on a desktop of another language

    def _notice(self, message, _client, kind, **_more) -> None:       # the client's own thread
        with self._lock:
            self._notices.setdefault(int(message), set()).add(kind)
        self._changed()

    def settle(self, voice: tuple[str, str] | None, **numbers) -> None:
        """Set what differs from the last text: the voice, then rate, pitch and volume."""
        if voice is not None and self._set.get("voice") != voice:
            module, name = voice
            self._set.pop("voice", None)
            self.client.set_output_module(module)     # this also takes the last voice's name away
            if name.startswith(TYPE_MARK):
                self.client.set_voice(name[len(TYPE_MARK):])
            else:
                self.client.set_synthesis_voice(name)
            self._set["voice"] = voice
        for what, value in numbers.items():
            if self._set.get(what) != value:
                getattr(self.client, "set_" + what)(value)
                self._set[what] = value

    def speak(self, text: str) -> int:
        with self._lock:
            self._notices.clear()                     # one text at a time: the older ones are over
        return int(self.client.speak(text)[2][0])

    def has(self, message: int, *kinds: str) -> bool:
        with self._lock:
            return bool(self._notices.get(message, set()).intersection(kinds))

    def cancel(self) -> None:
        self.client.cancel()

    def close(self) -> None:
        try:
            self.client.close()
        except Exception as exc:
            log.debug("closing a Speech Dispatcher connection failed: %s", exc)


def _number(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(eq=False)
class _Text:
    text: str
    role: str
    rate_step: int = 0
    lift: int = 0
    stopped: bool = False


class SpeechdBackend(SpeechBackend):
    name = "Speech Dispatcher"
    takes_roles = True
    takes_lift = True

    def __init__(self, rate: int | None = None, pitch: int = 0, roles: dict[str, RoleVoice] | None = None, default_role: str | None = None,
                 connect=open_client, clock=time.monotonic):
        roles = roles or {DEFAULT_ROLE: RoleVoice()}
        self._roles = {name: RoleVoice(r.voice_id or None, clamp(r.volume, VOLUME_MIN, VOLUME_MAX), r.effect) for name, r in roles.items()}
        self._default_role = default_role if default_role in self._roles else next(iter(self._roles))
        self._rate = None if rate is None else clamp(rate, RATE_MIN, RATE_MAX)
        self._pitch = clamp(pitch, PITCH_MIN, PITCH_MAX)
        self._connect = connect
        self._clock = clock
        self._cv = threading.Condition()
        self._queue: collections.deque[_Text] = collections.deque()
        self._current: _Text | None = None
        self._closed = False
        self._lines: dict[bool, _Line] = {}            # False: the player's own voice, never set; True: a voice the player chose
        self._missing: set[str] = set()                # saved voices this computer does not have (lower case)
        self._retry_at = 0.0
        self._first_request = 0.0
        self.first_utterance = ""
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self.started = SapiStart(ok=False, error="not started")

    # ----- life cycle -----

    def start(self, timeout: float = 15.0) -> SapiStart:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="speechd-speech", daemon=True)
            self._thread.start()
        if not self._ready.wait(timeout):
            self.started = SapiStart(ok=False, error=f"Speech Dispatcher did not answer within {timeout} s")
            log.error(self.started.error)
        return self.started

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._drop()
            self._cv.notify_all()
        if self._thread is not None and self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(3.0)

    def is_available(self) -> bool:
        return self.started.ok and not self._closed

    # ----- SpeechBackend -----

    def speak(self, text: str, role: str | None = None, rate_step: int = 0, lift: int = 0) -> bool:
        if not self.is_available():
            return False
        if not str(text).strip():
            return True                                # nothing to say; say(" ") only waits for what is queued
        with self._cv:
            if not self._first_request:
                self._first_request = self._clock()
            self._queue.append(_Text(str(text), role if role in self._roles else self._default_role, int(rate_step), int(lift or 0)))
            self._cv.notify_all()
        return True

    def stop(self) -> None:
        with self._cv:
            self._drop()
            self._cv.notify_all()

    def _drop(self) -> None:
        """Under the lock: forget what waits; the speech thread cancels what is speaking."""
        self._queue.clear()
        if self._current is not None:
            self._current.stopped = True
            self._current = None

    def wait_until_done(self, abort: threading.Event | None = None) -> None:
        with self._cv:
            while (self._queue or self._current is not None) and self.is_available():
                if abort is not None and abort.is_set():
                    return
                self._cv.wait(0.02)

    def is_speaking(self) -> bool:
        with self._cv:
            return bool(self._queue) or self._current is not None

    def queue_length(self) -> int:
        with self._cv:
            return len(self._queue)

    # ----- speakers -----

    @property
    def roles(self) -> tuple[str, ...]:
        return tuple(self._roles)

    @property
    def default_role(self) -> str:
        return self._default_role

    def role_voice(self, role: str) -> RoleVoice:
        with self._cv:
            wanted = self._roles.get(role) or self._roles[self._default_role]
            return RoleVoice(wanted.voice_id, wanted.volume, wanted.effect)

    def set_role_voice(self, role: str, voice_id: str | None) -> None:
        if role in self._roles:
            with self._cv:
                self._roles[role].voice_id = voice_id or None
                self._missing.discard((voice_id or "").strip().lower())      # chosen from the list just now: it is there

    def set_role_volume(self, role: str, volume: int) -> None:
        if role in self._roles:
            with self._cv:
                self._roles[role].volume = clamp(volume, VOLUME_MIN, VOLUME_MAX)

    def set_role_effect(self, role: str, effect: str | None) -> None:
        """Kept, and not heard: the public-address sound needs the speech as samples (see the top of this file)."""
        if role in self._roles:
            with self._cv:
                self._roles[role].effect = effect or None

    def role_details(self, role: str, timeout: float = 3.0) -> VoiceDetails | None:
        if not self.is_available():
            return None
        voice = self._voice_of(role)
        if voice is None:
            return VoiceDetails(DEFAULT_ID, self.started.voice_name, "")
        module, name = voice
        return VoiceDetails(voice_id(module, name), "%s, %s" % (spoken_name(name), module_name(module)), gender_of(name))

    def _voice_of(self, role: str) -> tuple[str, str] | None:
        """(module, name) for a speaker; None for the player's own Speech Dispatcher voice."""
        wanted = self.role_voice(role).voice_id
        if not wanted or wanted.strip().lower() in self._missing:
            return None
        return split_id(wanted)

    # ----- settings -----

    @property
    def voice_name(self) -> str:
        return self.started.voice_name

    @property
    def voice_id(self) -> str:
        return self.started.voice_id

    @property
    def base_rate(self) -> int:
        return self.started.base_rate

    @property
    def rate(self) -> int:
        return self.started.base_rate if self._rate is None else self._rate

    def set_rate(self, rate: int | None) -> None:
        self._rate = None if rate is None else clamp(rate, RATE_MIN, RATE_MAX)

    def set_volume(self, volume: int) -> None:
        self.set_role_volume(self._default_role, volume)

    def set_pitch(self, pitch: int) -> None:
        self._pitch = clamp(pitch, PITCH_MIN, PITCH_MAX)

    def set_voice(self, voice_id: str | None) -> None:
        self.set_role_voice(self._default_role, voice_id)

    # ----- the speech thread -----

    def _wake(self) -> None:
        with self._cv:
            self._cv.notify_all()

    def _run(self) -> None:
        try:
            self.started = self._open()
        except Exception as exc:
            log.warning("Speech Dispatcher is not usable: %s", exc, exc_info=exc)
            self.started = SapiStart(ok=False, error="Speech Dispatcher: %s: %s" % (type(exc).__name__, exc))
        self._ready.set()
        if not self.started.ok:
            self._hang_up()
            return
        while True:
            with self._cv:
                while not self._queue and not self._closed:
                    self._cv.wait()
                if self._closed:
                    break
                item = self._current = self._queue.popleft()
            try:
                self._say(item)
            except Exception as exc:                   # nothing may end this thread: the game would be silent
                log.exception("a text could not be spoken: %s", exc)
            with self._cv:
                if self._current is item:
                    self._current = None
                self._cv.notify_all()
        self._hang_up()

    def _open(self) -> SapiStart:
        line = self._line(False)
        modules = [m for m in line.client.list_output_modules() if m.lower() not in SKIPPED_MODULES]
        if not modules:
            return SapiStart(ok=False, error="Speech Dispatcher runs, but it has no speech module that works")
        self._check_saved(modules)
        name = "%s, %s" % (DEFAULT_NAME, module_name(line.module)) if line.module else DEFAULT_NAME
        base = clamp(round(line.base_rate / STEP), RATE_MIN, RATE_MAX)
        log.info("Speech Dispatcher: modules %s, the default is %s, its rate %d, pitch %d, volume %d", ", ".join(modules), line.module,
                 line.base_rate, line.base_pitch, line.base_volume)
        return SapiStart(ok=True, voice_count=len(modules), voice_id=DEFAULT_ID, voice_name=name, base_rate=base)

    def _check_saved(self, modules: list[str]) -> None:
        """A saved voice whose module or name is gone is spoken with the default voice, and the game says so once (app.note_voices)."""
        saved = {r.voice_id for r in self._roles.values() if r.voice_id}
        known = {m.lower() for m in modules}
        listed: dict[str, set[str]] = {}
        for wanted in saved:
            voice = split_id(wanted)
            if voice is None:
                continue                               # the default voice, or a voice of Windows in a copied settings.txt
            module, name = voice
            if module.lower() in known and module.lower() not in listed:
                client = self._connect()
                try:
                    listed[module.lower()] = {n.lower() for n in list_module(client, module)}
                finally:
                    client.close()
            if name.lower() not in listed.get(module.lower(), ()) and not (name.startswith(TYPE_MARK) and module.lower() in known):
                log.warning("the saved voice %s is not on this computer", wanted)
                self._missing.add(wanted.strip().lower())

    def _line(self, chosen: bool) -> _Line:
        line = self._lines.get(chosen)
        if line is None:
            line = self._lines[chosen] = _Line(self._connect(), self._wake)
        return line

    def _hang_up(self) -> None:
        lines, self._lines = list(self._lines.values()), {}
        for line in lines:
            line.close()

    def _say(self, item: _Text) -> None:
        if self._clock() < self._retry_at:
            return                                     # the server could not be reached a moment ago: the text is lost
        for attempt in (1, 2):
            try:
                self._say_on(item)
                return
            except Exception as exc:
                log.warning("Speech Dispatcher failed (%s: %s)%s", type(exc).__name__, exc, "; connecting again" if attempt == 1 else "")
                self._hang_up()
                if item.stopped or self._closed:
                    return
        self._retry_at = self._clock() + RETRY_SECONDS

    def _say_on(self, item: _Text) -> None:
        voice = self._voice_of(item.role)
        line = self._line(voice is not None)
        lift = lift_of(item.lift)
        rate = line.base_rate if self._rate is None else self._rate * STEP
        volume = clamp(self.role_voice(item.role).volume + lift.volume, VOLUME_MIN, VOLUME_MAX)
        line.settle(voice, rate=clamp(rate + (item.rate_step + lift.rate) * STEP, -100, 100),
                    pitch=clamp(line.base_pitch + (self._pitch + lift.pitch) * STEP, -100, 100),
                    volume=clamp(round((line.base_volume + 100) * volume / 100) - 100, -100, 100))
        if item.stopped or self._closed:
            return
        message = line.speak(" ".join(item.text.split()))
        if not self.first_utterance:
            self.first_utterance = "%.0f ms after it was asked for" % ((self._clock() - self._first_request) * 1000)
        begun = False
        limit = self._clock() + BEGIN_LIMIT
        with self._cv:
            while not (item.stopped or self._closed or line.has(message, "end", "cancel")):
                if not begun and line.has(message, "begin"):
                    begun, limit = True, self._clock() + SPEAK_LIMIT + SPEAK_PER_CHAR * len(item.text)
                if self._clock() >= limit:
                    break
                self._cv.wait(0.25)
            over = line.has(message, "end", "cancel")
        if over:
            return
        if not (item.stopped or self._closed):
            log.warning("no end of speech was reported for a text of %d characters (%s); going on", len(item.text),
                        "begun" if begun else "not begun")
        line.cancel()
