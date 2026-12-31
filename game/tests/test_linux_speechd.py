"""The Speech Dispatcher backend (Linux) against a fake server: voices, speakers, rate, volume, order, interruption, a server that breaks.
This is inspired by Jim Kitchen.

The fake keeps the server's own rules, read in its source: a new output module takes the voice's name away, a voice type too; the notices of a
text come on the client's own thread, some before speak() has returned; a cancelled text is reported as cancelled. The tests run everywhere; the
real server is used by linux/ci/speech_check.py on GitHub Actions.
"""
import os
import threading
import time

import pytest

from nfl4.game import extra_texts
from nfl4.speech import speechd_backend as sd
from nfl4.speech.manager import SpeechManager
from nfl4.speech.roles import ANNOUNCER, REFEREE
from nfl4.speech.roles import COLOR as ANALYST
from nfl4.speech.roles import SIDELINE as REPORTER
from nfl4.speech.sapi5 import RoleVoice

VOICES = {
    "openevv": [("enus-" + kind, "en-US", kind) for kind in ("male1", "female1", "child", "male2", "male3", "female2")],
    "rhvoice": [("Alan", "en-GB", None), ("SLT", "en-US", None), ("Anna", "ru", None)],
    "festival": [],
    "dummy": [("dummy", "en", None)],
}


class Server:
    def __init__(self, voices=None, seconds=0.005, language="en"):
        self.voices, self.seconds, self.language = VOICES if voices is None else voices, seconds, language
        self.said, self.clients, self.number = [], [], 0
        self.down = False           # nobody answers
        self.mute = False           # texts are taken and their notices never come
        self.lock = threading.Lock()

    def connect(self, name="game"):
        if self.down:
            raise ConnectionRefusedError("no server")
        client = Client(self)
        self.clients.append(client)
        return client

    def texts(self):
        return [entry["text"] for entry in self.said]


class Connection:
    callback = None

    def set_callback(self, callback):
        self.callback = callback


class Client:
    def __init__(self, server):
        self.server, self._conn, self.closed = server, Connection(), False
        self.state = {"module": next(iter(server.voices), "") or "", "voice": None, "type": "male1", "rate": 50, "pitch": 0, "volume": 100}
        self.playing, self.priority, self.language = [], None, server.language

    def _alive(self):
        if self.server.down or self.closed:
            raise BrokenPipeError("the server is gone")

    def get_output_module(self):
        return self.state["module"]

    def get_language(self):
        return self.language

    def set_language(self, language):
        self.language = language

    def get_rate(self):
        return self.state["rate"]

    def get_pitch(self):
        return self.state["pitch"]

    def get_volume(self):
        return self.state["volume"]

    def list_output_modules(self):
        self._alive()
        return tuple(self.server.voices)

    def list_synthesis_voices(self, language=None):
        self._alive()
        found = self.server.voices[self.state["module"]]
        return tuple(v for v in found if language is None or v[1].lower().split("-")[0] == language)

    def set_priority(self, priority):
        self.priority = priority

    def set_output_module(self, module):
        self._alive()
        assert module in self.server.voices
        self.state.update(module=module, voice=None)

    def set_voice(self, kind):
        self.state.update(type=kind, voice=None)

    def set_synthesis_voice(self, name):
        assert any(v[0] == name for v in self.server.voices[self.state["module"]]), "the module has no voice " + name
        self.state.update(voice=name, type=None)

    def set_rate(self, value):
        assert isinstance(value, int) and -100 <= value <= 100
        self.state["rate"] = value

    def set_pitch(self, value):
        assert isinstance(value, int) and -100 <= value <= 100
        self.state["pitch"] = value

    def set_volume(self, value):
        assert isinstance(value, int) and -100 <= value <= 100
        self.state["volume"] = value

    def speak(self, text):
        self._alive()
        with self.server.lock:
            self.server.number += 1
            number = self.server.number
        entry = dict(self.state, text=text, client=self, start=time.monotonic(), end=None, cancelled=False)
        self.server.said.append(entry)
        stop = threading.Event()
        self.playing.append(stop)
        if not self.server.mute:
            begun = threading.Event()
            threading.Thread(target=self._play, args=(number, entry, stop, begun), daemon=True).start()
            begun.wait(1.0)                         # the BEGIN notice comes before speak() has its answer
        return 225, "OK MESSAGE QUEUED", (str(number),)

    def _play(self, number, entry, stop, begun):
        self._conn.callback(number, 1, "begin")
        begun.set()
        entry["cancelled"] = stop.wait(self.server.seconds * len(entry["text"]))
        entry["end"] = time.monotonic()
        self._conn.callback(number, 1, "cancel" if entry["cancelled"] else "end")

    def cancel(self):
        for stop in self.playing:
            stop.set()

    def close(self):
        self.closed = True


@pytest.fixture
def make():
    made = []

    def build(server=None, **options):
        engine = sd.SpeechdBackend(connect=(server or Server()).connect, **options)
        engine.start(5.0)
        made.append(engine)
        return engine
    yield build
    for engine in made:
        engine.close()


def crew(**voices):
    return {role: RoleVoice(voices.get(role), 100) for role in (ANNOUNCER, ANALYST, REPORTER, REFEREE)}


def by_text(server):
    return {entry["text"]: entry for entry in server.said}


# ----- voices -----

def test_the_list_starts_with_the_players_own_voice_and_has_english_voices_of_every_module():
    voices = sd.read_voices(Server().connect())
    assert (voices[0].voice_id, voices[0].engine) == (sd.DEFAULT_ID, "OpenEVV")
    assert [v.index for v in voices] == list(range(len(voices)))
    ids = [v.voice_id for v in voices]
    assert "speechd:openevv/enus-female1" in ids and "speechd:rhvoice/SLT" in ids
    assert not any("Anna" in i or "dummy" in i for i in ids)                     # Russian; a module that cannot speak
    assert [i for i in ids if "festival" in i] == ["speechd:festival/type:" + kind for kind, _ in sd.TYPE_NAMES]


def test_the_crew_gets_a_second_man_a_woman_and_a_third_man():
    """The radio crew takes the first voices nobody uses (extras/broadcast.py), and the default voice is the first man."""
    ids = [v.voice_id for v in sd.read_voices(Server().connect())]
    assert ids[1:4] == ["speechd:openevv/enus-male2", "speechd:openevv/enus-female1", "speechd:openevv/enus-male3"]


def test_every_voice_is_listed_once_and_modules_without_names_still_have_three_to_give():
    for names in (["a"], ["a", "b"], ["a", "b", "c", "d"], ["Alan", "SLT"], ["x", "SLT", "CLB", "BDL"]):
        found = [(name, "en-us") for name in names]
        assert sorted(sd._crew_first(found)) == sorted(names)


def test_a_module_that_breaks_does_not_hide_the_others():
    class Broken(Client):
        def set_output_module(self, module):
            if module == "openevv":
                raise RuntimeError("module gone")
            super().set_output_module(module)
    ids = [v.voice_id for v in sd.read_voices(Broken(Server()))]
    assert "speechd:rhvoice/SLT" in ids and not any("openevv" in i for i in ids)


@pytest.mark.parametrize("name, spoken, gender", [
    ("enus-elderly-female", "elderly-female, American English", "Female"), ("enus-male2", "male2, American English", "Male"),
    ("English (America)+Annie", "English (America), Annie", "Female"), ("English (America)+Alex", "English (America), Alex", "Male"),
    ("SLT", "SLT", "Female"), ("Alan", "Alan", "Male"), ("engb-child", "child, British English", ""), ("type:female2", "female voice 2", "Female"),
    ("type:child_male", "boy's voice", "Male"), ("English (Great Britain)", "English (Great Britain)", "")])
def test_names_and_genders(name, spoken, gender):
    assert (sd.spoken_name(name), sd.gender_of(name)) == (spoken, gender)


def test_saved_ids():
    assert sd.split_id(sd.voice_id("espeak-ng", "English (America)+Annie")) == ("espeak-ng", "English (America)+Annie")
    for other in (None, "", sd.DEFAULT_ID, "speechd:x", "speechd:/x", r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices\Tokens\MSTTS_V110_enUS_DavidM"):
        assert sd.split_id(other) is None


def test_the_catalog_reads_on_its_own_connection_and_closes_it():
    server = Server()
    catalog = sd.SpeechdCatalog(connect=server.connect)
    assert len(catalog.voices()) > 5 and all(client.closed for client in server.clients)
    broken = Server()
    broken.down = True
    assert not sd.SpeechdCatalog(connect=broken.connect).voices()


# ----- speakers -----

def test_the_default_voice_is_never_touched_and_the_speakers_have_their_own(make):
    server = Server()
    engine = make(server, roles=crew(**{ANALYST: "speechd:openevv/enus-male2", REPORTER: "speechd:rhvoice/SLT",
                                        REFEREE: "speechd:festival/type:male3"}), default_role=ANNOUNCER)
    for role in (ANNOUNCER, ANALYST, REPORTER, REFEREE, ANNOUNCER):
        assert engine.speak("this is %s" % role, role=role)
    engine.wait_until_done()
    said = [(e["text"].split()[-1], e["module"], e["voice"], e["type"]) for e in server.said]
    assert said == [(ANNOUNCER.split()[-1], "openevv", None, "male1"), (ANALYST.split()[-1], "openevv", "enus-male2", None),
                    (REPORTER.split()[-1], "rhvoice", "SLT", None), (REFEREE.split()[-1], "festival", None, "male3"),
                    (ANNOUNCER.split()[-1], "openevv", None, "male1")]
    assert server.said[0]["client"] is server.said[-1]["client"] is not server.said[1]["client"]
    assert engine.role_details(REPORTER).gender == "Female" and "RHVoice" in engine.role_details(REPORTER).name
    assert engine.role_details(ANNOUNCER).voice_id == sd.DEFAULT_ID


def test_no_two_texts_ever_overlap_and_their_order_is_kept(make):
    server = Server(seconds=0.002)
    engine = make(server, roles=crew(**{ANALYST: "speechd:openevv/enus-male2", REPORTER: "speechd:rhvoice/SLT"}), default_role=ANNOUNCER)
    wanted = []
    for n in range(24):
        wanted.append("line %d" % n)
        engine.speak(wanted[-1], role=(ANNOUNCER, ANALYST, REPORTER)[n % 3])
    engine.wait_until_done()
    assert server.texts() == wanted
    assert all(b["start"] >= a["end"] for a, b in zip(server.said, server.said[1:]))


def test_a_saved_voice_that_is_gone_is_spoken_with_the_default_voice_until_one_is_chosen(make):
    server = Server()
    engine = make(server, roles=crew(**{ANALYST: "speechd:cepstral/Callie", REPORTER: "speechd:rhvoice/Nobody", REFEREE: "speechd:rhvoice/slt"}))
    assert engine.role_details(ANALYST).voice_id == engine.role_details(REPORTER).voice_id == sd.DEFAULT_ID
    assert engine.role_details(REFEREE).voice_id == "speechd:rhvoice/slt"                 # only the case differs
    engine.set_role_voice(ANALYST, "speechd:openevv/enus-male3")
    engine.speak("hello", role=ANALYST)
    engine.wait_until_done()
    assert server.said[0]["voice"] == "enus-male3"


def test_a_settings_file_of_windows_speaks_with_the_default_voice(make):
    engine = make(roles=crew(**{ANALYST: r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices\Tokens\TTS_MS_EN-US_ZIRA_11.0"}))
    assert engine.started.ok and engine.role_details(ANALYST).voice_id == sd.DEFAULT_ID


# ----- rate, pitch, volume -----

def test_original_is_the_players_own_rate_and_a_step_is_ten(make):
    server = Server()
    engine = make(server, roles=crew())
    assert engine.base_rate == engine.rate == 5                      # the fake's rate 50, on the game's scale
    engine.speak("own")
    engine.speak("faster", rate_step=2)
    engine.wait_until_done()
    engine.set_rate(-10)
    engine.speak("slowest")
    engine.speak("excited", lift=5)
    engine.wait_until_done()
    engine.set_rate(None)
    engine.speak("own again")
    engine.wait_until_done()
    said = by_text(server)
    assert [said[t]["rate"] for t in ("own", "faster", "slowest", "own again")] == [50, 70, -100, 50]
    assert said["excited"]["rate"] > -100 and said["excited"]["pitch"] > 0 == said["own again"]["pitch"]


def test_the_volume_is_a_share_of_the_players_own_volume(make):
    server = Server()
    engine = make(server, roles=crew())
    for volume in (100, 50, 0):
        engine.set_role_volume(ANNOUNCER, volume)
        engine.speak("at %d" % volume, role=ANNOUNCER)
        engine.wait_until_done()
    assert [e["volume"] for e in server.said] == [100, 0, -100]


def test_an_english_game_on_a_desktop_of_another_language(make):
    for language, wanted in (("cs", "en"), ("en-US", "en-US"), ("en", "en"), ("de_DE", "en")):
        server = Server(language=language)
        make(server, roles=crew()).speak("hello")
        assert server.clients[0].language == wanted and server.clients[0].priority == "message"


# ----- waiting and interruption -----

def test_wait_until_done_ends_with_the_last_word(make):
    server = Server(seconds=0.01)
    engine = make(server)
    engine.speak("ten letter")
    engine.speak("ten more le")
    assert engine.is_speaking() and engine.queue_length() >= 1
    engine.wait_until_done()
    assert all(e["end"] is not None and not e["cancelled"] for e in server.said) and not engine.is_speaking()


def test_a_stop_cuts_the_text_and_forgets_the_queue_and_the_next_text_is_said(make):
    server = Server(seconds=0.05)
    engine = make(server)
    engine.speak("a very long text that a key press must cut short at once")
    engine.speak("never said")
    while not server.said:
        time.sleep(0.005)
    began = time.monotonic()
    engine.stop()
    assert not engine.is_speaking()
    engine.wait_until_done()
    engine.speak("next")
    engine.wait_until_done()
    assert server.texts() == ["a very long text that a key press must cut short at once", "next"]
    assert server.said[0]["cancelled"] and server.said[0]["end"] - began < 0.5
    assert not server.said[1]["cancelled"]


def test_a_wait_can_be_given_up(make):
    engine = make(Server(seconds=1.0))
    engine.speak("long long long")
    abort = threading.Event()
    threading.Timer(0.1, abort.set).start()
    began = time.monotonic()
    engine.wait_until_done(abort)
    assert time.monotonic() - began < 2.0


def test_blank_texts_are_only_waits_and_lines_become_one(make):
    server = Server()
    engine = make(server)
    assert engine.speak(" ") and engine.speak("")
    engine.speak("  first and\n ten ")
    engine.wait_until_done()
    assert server.texts() == ["first and ten"]


# ----- a server that is not there, or breaks -----

def test_the_systems_server_is_the_one_to_start_when_the_client_has_none_of_its_own(monkeypatch, tmp_path):
    server = tmp_path / "speech-dispatcher"
    server.write_text("")
    monkeypatch.setattr(sd.shutil, "which", lambda name: str(server) if name == server.name else None)
    monkeypatch.setenv("SPEECHD_CMD", "")
    sd._find_server(str(server))                                    # the client's own is there: nothing to do
    assert not os.environ["SPEECHD_CMD"]
    sd._find_server(str(tmp_path / "gone"))
    assert os.environ["SPEECHD_CMD"] == str(server)
    monkeypatch.setenv("SPEECHD_CMD", "the player's")
    sd._find_server(str(tmp_path / "gone"))
    assert os.environ["SPEECHD_CMD"] == "the player's"


def test_no_server_and_no_module_are_told_not_raised(make):
    server = Server()
    server.down = True
    engine = make(server)
    assert not engine.started.ok and "no server" in engine.started.error
    assert not engine.is_available() and engine.speak("x") is False
    engine.wait_until_done()
    assert not make(Server(voices={"dummy": []})).started.ok


def test_a_lost_server_is_connected_to_again(make):
    server = Server()
    engine = make(server, roles=crew(**{ANALYST: "speechd:openevv/enus-male2"}), default_role=ANNOUNCER)
    engine.speak("before", role=ANALYST)
    engine.wait_until_done()
    for client in server.clients:
        client.closed = True                         # the server was started again: the old connections are dead
    engine.speak("after", role=ANALYST)
    engine.wait_until_done()
    assert server.texts() == ["before", "after"] and server.said[1]["voice"] == "enus-male2"


def test_a_dead_server_never_stops_the_game_and_speech_comes_back(make):
    now = [1000.0]
    server = Server()
    engine = make(server, clock=lambda: now[0])
    server.down = True
    for n in range(5):
        assert engine.speak("lost %d" % n)
    engine.wait_until_done()
    assert server.texts() == [] and engine.is_available()
    server.down = False
    now[0] += sd.RETRY_SECONDS + 0.1
    engine.speak("back")
    engine.wait_until_done()
    assert server.texts() == ["back"]


def test_a_text_whose_end_is_never_told_does_not_hold_the_game(make, monkeypatch):
    monkeypatch.setattr(sd, "BEGIN_LIMIT", 0.2)
    server = Server()
    engine = make(server)
    server.mute = True
    engine.speak("silent")
    began = time.monotonic()
    engine.wait_until_done()
    assert time.monotonic() - began < 3.0
    server.mute = False
    engine.speak("fine")
    engine.wait_until_done()
    assert server.texts() == ["silent", "fine"]


def test_close_ends_the_thread_and_every_connection(make):
    server = Server(seconds=1.0)
    engine = make(server, roles=crew(**{ANALYST: "speechd:openevv/enus-male2"}))
    engine.speak("a long goodbye", role=ANALYST)
    while not server.said:
        time.sleep(0.005)
    engine.close()
    assert not engine._thread.is_alive() and all(client.closed for client in server.clients)
    assert engine.speak("x") is False


def test_a_reply_that_never_comes_has_a_limit(monkeypatch):
    monkeypatch.setattr(sd, "REPLY_LIMIT", 0.2)

    class Inside:
        _ssip_reply_semaphore = threading.Semaphore(0)
        _com_buffer = ["answer"]
        _communication_thread = threading.current_thread()

    class Outside:
        _conn = Inside()
    sd._bound_replies(Outside, RuntimeError)
    Inside._ssip_reply_semaphore.release()
    assert Outside._conn._recv_response() == "answer"
    with pytest.raises(RuntimeError):
        Outside._conn._recv_response()


# ----- in the game -----

def test_the_manager_speaks_whatever_the_mode_of_the_settings_says(make):
    server = Server()
    engine = make(server, roles=crew(), default_role=ANNOUNCER)
    for mode in ("auto", "sapi", "nvda", "jaws"):
        SpeechManager(engine, None, mode, None).say("mode %s" % mode, role=REFEREE, lift=2)
    assert server.texts() == ["mode auto", "mode sapi", "mode nvda", "mode jaws"]
    assert "Speech Dispatcher" in extra_texts.one_output_label(engine.name)
