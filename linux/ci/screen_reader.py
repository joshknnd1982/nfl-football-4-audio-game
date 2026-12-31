"""Do the game's keys arrive while a screen reader runs, and does the screen reader know the game's window? This is inspired by Jim Kitchen.

    desktop.sh python screen_reader.py orca|linda GAME READER...        GAME: the installed nfl-football-4; READER: the command of the reader

The keys go through the X server (XTEST), so a key the screen reader has grabbed goes to the screen reader and not to the game, as on a real
keyboard. The game writes every key it gets in its log.
"""
import atexit
import os
import re
import signal
import subprocess
import sys
import time

import desk

KEYS = {"Up": "Up", "Down": "Down", "Left": "Left", "Right": "Right", "Home": "Home", "End": "End", "Prior": "PageUp", "Next": "PageDown",
        "BackSpace": "Backspace", "space": "Space", "F1": "F1", "F2": "F2", "F3": "F3", "F4": "F4", "F5": "F5", "F6": "F6", "F7": "F7", "F8": "F8",
        "F9": "F9", "F11": "F11", "F12": "F12", "a": "A", "t": "T", "w": "W", "z": "Z", "0": "0", "1": "1", "9": "9", "Control_L": "Ctrl",
        "Shift_L": "Shift", "bracketleft": "OpenBracket", "Return": "Enter", "Escape": "Escape"}
LINDA_CONFIG = """schemaVersion = 25
[general]
	language = en
	playStartAndExitSounds = False
	showWelcomeDialogAtStartup = False
[speech]
	synth = silence
[braille]
	display = noBraille
[keyboard]
	keyboardLayout = desktop
	NVDAModifierKeys = 6
[addonStore]
	automaticUpdates = disabled
	baseServerURL = http://127.0.0.1:1
"""

which, command, reader = sys.argv[1], sys.argv[2], sys.argv[3:]
report = desk.Report()
folder = desk.fresh_folder("reader-" + which)
speech = desk.Speech(folder, ms_per_char=0.2)
home = os.path.join(folder, "home")
os.makedirs(home, exist_ok=True)
log = os.path.join(folder, which + ".log")
env = dict(os.environ, HOME=home, XDG_RUNTIME_DIR=speech.runtime, NO_AT_BRIDGE="0")
if which == "linda":
    config = os.path.join(folder, "linda")
    os.makedirs(config)
    with open(os.path.join(config, "nvda.ini"), "w") as handle:
        handle.write(LINDA_CONFIG)
    reader += ["-c", config, "-f", log, "-l", "12", "--disable-addons"]
else:
    reader += ["--debug-file", log]
subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "toolkit-accessibility", "true"], env=env, check=False)
reading = subprocess.Popen(reader, env=env, stdout=open(os.path.join(folder, "reader.txt"), "w"), stderr=subprocess.STDOUT, start_new_session=True)
atexit.register(desk.stop, reading)


def read(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def wait(what, seconds: float) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if what():
            return True
        time.sleep(0.1)
    return False


ready = {"linda": lambda: "NVDA initialized" in read(log) or "Linda initialized" in read(log), "orca": lambda: len(read(log)) > 2000}[which]
report.check("%s starts" % which, wait(ready, 60) and reading.poll() is None, read(os.path.join(folder, "reader.txt"))[-600:])
time.sleep(3)
speech.new()

game = desk.Game(speech, [command], folder)
window = game.wait_for_window()
report.check("the game's window comes to the front", wait(lambda: desk.active_window() == window, 10), desk.run("xprop", "-id", window, "_NET_WM_NAME", check=False))
wait(lambda: "Welcome to" in " ".join(line.get("text", "") for line in speech.lines()), 10)
time.sleep(4)


def told() -> str:
    """What the screen reader said, in its own log; Orca also speaks through the same Speech Dispatcher."""
    return read(log) + "\n".join(line.get("text", "") for line in speech.lines())


if which == "linda":
    report.check("linda says the window's title", "NFL Football 4" in read(log))
else:           # SDL's windows are not in AT-SPI, so Orca, which reads nothing else, cannot know them; the game's welcome is what is heard
    print("note    orca %s the window's title" % ("says" if "NFL Football 4 by" in told() else "does not say"))


def heard() -> list[str]:
    return re.findall(r" key \w+ down .*?\bname=\"?([^\s\"]+)", game.log())


# every key alone, one after the other: the game must get each, once
time.sleep(0.5)
lost = []
for name, wanted in KEYS.items():
    before = len(heard())
    desk.key(name)
    if not wait(lambda: len(heard()) > before, 3):
        lost.append((name, "nothing"))
    elif heard()[before:][-1].split("+")[-1] != wanted:
        lost.append((name, heard()[before:]))
    time.sleep(0.15)
report.check("the game gets every key it uses while %s runs" % which, not lost, lost or "%d keys" % len(KEYS))

# a command of the screen reader (Insert with a letter) stays the screen reader's
time.sleep(1)
before, noted = len(heard()), len(read(log))
desk.run("xdotool", "keydown", "Insert", "key", "t", "keyup", "Insert")
time.sleep(1.5)
kept = "T" not in [name.split("+")[-1] for name in heard()[before:]]
report.check("Insert with T is the screen reader's", kept, {"game": heard()[before:], "reader": desk.plain(read(log)[noted:])[-500:]})
before = len(heard())
desk.key("Down")
report.check("and the next key is the game's again", wait(lambda: "Down" in heard()[before:], 3))
spoken = [line for line in speech.lines() if line["event"] == "say"]
report.check("the game spoke all the while", len(spoken) > 5, len(spoken))
print("\n".join("%s %s" % (line["module"], desk.plain(line["text"])[:150]) for line in spoken[:40]))
if report.bad:
    print("--- the reader's log\n" + read(log)[-6000:])
    print("--- speech-dispatcher\n" + speech.printed())
    print("--- the game's log\n%s\n...\n%s" % (game.log()[:12000], game.log()[-4000:]))
game.process.terminate()
os.killpg(reading.pid, signal.SIGTERM)
speech.close()
report.end()
