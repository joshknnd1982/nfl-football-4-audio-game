"""The game's Speech Dispatcher backend with a real Speech Dispatcher. This is inspired by Jim Kitchen.

    python speech_check.py                    with speechd on PYTHONPATH; no display is needed
    python speech_check.py MODULE CONFIG      only OpenEVV, Sona's default voice: its Speech Dispatcher module

First with modules that write down what they are told (sd_record.py): which voice, how fast, in which order, how a stop cuts, a server that dies.
Then with the real eSpeak NG module, playing into a recording: its list of voices, their genders, that a text is heard to its end, and a stop.
"""
import atexit
import audioop
import os
import shutil
import subprocess
import sys
import time

import desk

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(desk.HERE)), "game", "src"))

from nfl4.speech import speechd_backend as sd  # noqa: E402
from nfl4.speech.roles import ALL_ROLES, ANNOUNCER, COLOR, REFEREE, SIDELINE  # noqa: E402
from nfl4.speech.sapi5 import RoleVoice  # noqa: E402

report = desk.Report()
check = report.check


def crew(**voices):
    return {role: RoleVoice(voices.get(role), 95) for role in ALL_ROLES}


def engine_for(speech, **voices):
    os.environ["XDG_RUNTIME_DIR"] = speech.runtime
    engine = sd.SpeechdBackend(roles=crew(**voices), default_role=ANNOUNCER)
    began = time.monotonic()
    started = engine.start()
    return engine, started, time.monotonic() - began


def timed(work):
    began = time.monotonic()
    work()
    return time.monotonic() - began


def recorded() -> None:
    """The recording modules."""
    speech = desk.Speech(desk.fresh_folder("speech"), ms_per_char=5)
    engine, started, seconds = engine_for(speech, **{COLOR: "speechd:openevv/enus-male2", SIDELINE: "speechd:rhvoice/SLT",
                                                    REFEREE: "speechd:openevv/enus-gone"})
    check("starts", started.ok, "%s, %.2f s" % (started.voice_name, seconds))
    check("the player's own rate is the original rate", started.base_rate == 5, started.base_rate)
    voices = sd.SpeechdCatalog().voices()
    check("lists the voices, the player's own first, English only", voices[0].voice_id == sd.DEFAULT_ID and len(voices) == 13,
          ", ".join(v.name for v in voices))

    texts = {ANNOUNCER: "The announcer speaks.", COLOR: "The analyst speaks.", SIDELINE: "The reporter speaks.", REFEREE: "The referee speaks."}
    for role, text in texts.items():
        engine.speak(text, role=role)
        engine.speak("Faster.", role=role, rate_step=2)
    spent = timed(engine.wait_until_done)
    lines = speech.lines()
    said = [line for line in lines if line["event"] == "say"]
    got = [(line["module"], line["voice"]) for line in said[::2]]
    check("every speaker has the voice the player chose, and a voice that is gone falls back to the player's own",
          [(m, v if v not in (None, "NULL") else "") for m, v in got] == [("openevv", ""), ("openevv", "enus-male2"), ("rhvoice", "SLT"), ("openevv", "")], got)
    check("a faster line is faster by two steps", all(b["rate"] - a["rate"] == 20 for a, b in zip(said[::2], said[1::2])), [line["rate"] for line in said])
    # the server's volume is 0 of -100 to 100; 95 percent of the way from silence to there is -5
    check("95 percent of the player's volume", {line["volume"] for line in said} == {-5}, {line["volume"] for line in said})
    check("one text at a time, in order, over two modules", [line["event"] for line in lines] == ["say", "end"] * 8)
    length = sum(len(line["text"]) for line in said) * 0.005
    check("a wait lasts as long as the speech", length <= spent < length + 1.5, "%.2f s of %.2f s speech" % (spent, length))

    speech.new()
    engine.speak("This long sentence is cut in its middle, because the player presses a key while it is being said. " * 2, role=SIDELINE)
    engine.speak("This one is never said.")
    while not speech.new():
        time.sleep(0.01)
    time.sleep(0.2)
    cut = timed(lambda: (engine.stop(), engine.wait_until_done()))
    engine.speak("After the key.")
    engine.wait_until_done()
    last = speech.lines()[-4:]
    check("a stop cuts the speech and empties the queue", [line["event"] for line in last] == ["say", "stop", "say", "end"] and
          last[2]["text"] == "After the key.", "%.0f ms" % (cut * 1000))
    check("the next text begins at once", last[2]["t"] - last[1]["t"] < 0.2, "%.0f ms" % ((last[2]["t"] - last[1]["t"]) * 1000))

    # a screen reader that also uses Speech Dispatcher says its texts with the priority "text"
    other = sd.open_client("other")
    other.set_priority("text")
    engine.speak("The game's own sentence is not cut by a screen reader that says a text.")
    time.sleep(0.1)
    other.speak("A screen reader's text.")
    engine.speak("And the game's next one follows.")
    engine.wait_until_done()
    time.sleep(0.5)
    events = speech.lines()[-6:]
    ends = {line["n"]: line["event"] for line in events if line["event"] != "say"}
    mine = [line for line in events if line["event"] == "say" and "game's" in line["text"]]
    check("a screen reader's text does not cut the game's", len(mine) == 2 and all(ends[line["n"]] == "end" for line in mine),
          [(line["event"], line["n"], line.get("text", "")[:14]) for line in events])
    other.close()

    speech.kill()
    lost = timed(lambda: (engine.speak("Lost, the server is gone."), engine.wait_until_done()))
    check("a dead server does not hold the game", lost < 25, "%.1f s" % lost)
    speech.start()
    time.sleep(sd.RETRY_SECONDS + 0.5)
    speech.new()
    engine.speak("The server is back.", role=SIDELINE)
    engine.wait_until_done()
    back = speech.new()
    check("the speech comes back with the server, with the right voice", [(line["text"], line["voice"]) for line in back] == [("The server is back.", "SLT")], back)
    closing = timed(engine.close)
    check("closes", closing < 3, "%.2f s" % closing)
    speech.close()

    os.environ["SPEECHD_ADDRESS"] = "unix_socket:/nowhere/speechd.sock"
    nobody = sd.SpeechdBackend()
    seconds = timed(nobody.start)
    check("no Speech Dispatcher at all is told, not raised", not nobody.started.ok and seconds < 16, "%.1f s: %s" % (seconds, nobody.started.error[:160]))
    del os.environ["SPEECHD_ADDRESS"]


def started_by_the_game() -> None:
    """No server runs, and the client's own path to one leads nowhere, as in the package: the system's is started, with the player's configuration."""
    print("\n==== a server that does not run yet ====", flush=True)
    folder = desk.fresh_folder("spawn")
    speech = desk.Speech(folder, ms_per_char=1)
    speech.close()
    os.remove(speech.socket) if os.path.exists(speech.socket) else None
    home = os.path.join(folder, "home")
    shutil.copytree(speech.config, os.path.join(home, ".config", "speech-dispatcher"))
    os.environ.update(HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"))
    os.environ.pop("SPEECHD_CMD", None)
    from speechd import paths
    paths.SPD_SPAWN_CMD = "/nowhere/speech-dispatcher"
    engine, started, seconds = engine_for(speech)
    check("the game starts the system's server", started.ok, "%.2f s %s %s" % (seconds, started.voice_name, started.error))
    engine.speak("Spoken by a server the game started.")
    engine.wait_until_done()
    check("and speaks through it", [line["text"] for line in speech.new()] == ["Spoken by a server the game started."])
    server = desk.server_of(speech.socket)
    modules = desk.children(server)
    engine.close()
    desk.end([server] + modules)
    del os.environ["XDG_CONFIG_HOME"]


def real(name: str, module: str, config: str, chosen: str, least: int) -> None:
    """A real module of Speech Dispatcher. Its sound goes to a PulseAudio output that is no device but takes as long as one, and is recorded.
    libao is the way nixpkgs' Speech Dispatcher plays, Sona's too."""
    print("\n==== the real %s ====" % name, flush=True)
    folder = desk.fresh_folder("real-" + name)
    os.environ.update(HOME=folder, XDG_RUNTIME_DIR=os.path.join(folder, "run"))
    os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
    with open(os.path.join(folder, ".libao"), "w") as handle:
        handle.write("default_driver=pulse\n")
    pulse = subprocess.Popen(["pulseaudio", "-n", "-v", "--daemonize=no", "--use-pid-file=no", "--exit-idle-time=-1", "--disable-shm", "-L",
                              "module-null-sink sink_name=nowhere rate=44100 channels=1 format=s16le", "-L", "module-native-protocol-unix"],
                             stderr=open(os.path.join(folder, "pulse.txt"), "w"))
    atexit.register(desk.stop, pulse)
    until = time.monotonic() + 15
    while subprocess.run(["pactl", "info"], capture_output=True).returncode and time.monotonic() < until:
        time.sleep(0.2)
    heard = os.path.join(folder, "heard.raw")
    recorder = subprocess.Popen(["parec", "-d", "nowhere.monitor", "--format=s16le", "--rate=44100", "--channels=1", "--latency-msec=50"],
                                stdout=open(heard, "wb"))
    atexit.register(desk.stop, recorder)
    server = desk.Speech(folder, modules={}, extra='AddModule "%s" "%s" "%s"\nDefaultModule %s' % (name, module, config, name), output="libao")
    engine, started, seconds = engine_for(server, **{COLOR: "speechd:%s/%s" % (name, chosen)})
    if not check("starts with the real %s" % name, started.ok, "%s, %.2f s %s" % (started.voice_name, seconds, started.error)):
        server.close()
        return
    catalog = sd.SpeechdCatalog()
    seconds = timed(lambda: catalog.voices(60))
    voices = catalog.voices()
    check("lists its English voices quickly", len(voices) > least and seconds < 5, "%d voices in %.2f s; %s" % (len(voices), seconds, [v.name for v in voices[:9]]))
    check("the first three are a man, a woman and a man, of America", [sd.gender_of(v.name) for v in voices[1:4]] == ["Male", "Female", "Male"]
          and all("America" in v.name for v in voices[1:4]), [v.voice_id for v in voices[1:4]])
    details = engine.role_details(COLOR)
    check("the chosen voice is there", details.voice_id == "speechd:%s/%s" % (name, chosen) and details.gender == "Female", details)
    for role in (COLOR, ANNOUNCER):
        time.sleep(1)
        at = os.path.getsize(heard)
        seconds = timed(lambda: (engine.speak("Second down and seven, on the forty yard line.", role=role), engine.wait_until_done()))
        time.sleep(0.5)
        with open(heard, "rb") as handle:
            handle.seek(at - at % 2)
            sound = handle.read()
        sound = sound[:len(sound) // 2 * 2]
        loud = [n for n in range(0, len(sound) - 882, 882) if audioop.rms(sound[n:n + 882], 2) > 100]        # pieces of 10 ms
        length = (loud[-1] - loud[0]) / 88200 if loud else 0
        check("a real text is heard, and the game waits for its end", 1 < length < 8 and abs(seconds - length) < 0.8,
              "%s: %.2f s of speech, %.2f s waited, level %d" % (role, length, seconds, audioop.rms(sound, 2) if sound else 0))
    cut = timed(lambda: (engine.speak("A long sentence that the player does not want to hear to its end, because it is third down. " * 3),
                         time.sleep(1.5), engine.stop(), engine.wait_until_done()))
    time.sleep(0.4)
    at = os.path.getsize(heard)
    time.sleep(1)
    with open(heard, "rb") as handle:
        handle.seek(at - at % 2)
        after = handle.read(88200 // 2 * 2)
    check("a stop makes a real voice silent", cut < 2.5 and after and audioop.rms(after[:len(after) // 2 * 2], 2) < 100, "%.2f s, then level %d" %
          (cut, audioop.rms(after[:len(after) // 2 * 2], 2) if after else -1))
    if name == "espeak-ng":
        genders(voices)
    engine.close()
    server.close()
    if report.bad:
        print("--- pactl\n" + subprocess.run(["pactl", "list"], capture_output=True, text=True).stdout[-4000:])
        with open(os.path.join(folder, "pulse.txt"), errors="replace") as handle:
            print("--- pulseaudio\n" + handle.read()[-5000:])
        print("--- speech-dispatcher\n" + server.printed())
    for process in (recorder, pulse):
        desk.stop(process)


def genders(voices) -> None:
    wrong, known = [], 0
    variants = os.path.join(os.environ["ESPEAK_DATA"], "voices", "!v")
    listed = {v.name.rsplit(", ", 1)[-1].casefold() for v in voices}
    for name in sorted(os.listdir(variants)):
        with open(os.path.join(variants, name), encoding="utf-8", errors="replace") as handle:
            facts = dict(line.split(None, 1) for line in handle if len(line.split(None, 1)) == 2)
        gender = facts.get("gender", "").split()[:1]
        if gender and gender[0] in ("male", "female") and name.replace("_", " ").casefold() in listed:
            known += 1
            if sd.gender_of("English (America)+" + name) != gender[0].capitalize():
                wrong.append((name, gender[0], sd.gender_of("English (America)+" + name)))
    check("the genders of its voices are the ones its files say", known > 20 and not wrong, "%d voices; %s" % (known, wrong))


if sys.argv[1:]:
    real("openevv", sys.argv[1], sys.argv[2], "enus-female1", 7)            # Sona's default voice
else:
    recorded()
    started_by_the_game()
    real("espeak-ng", "sd_espeak-ng", "espeak-ng.conf", "English (America)+Annie", 100)
report.end()
