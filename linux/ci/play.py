"""The real game, started twice and played with the keyboard, and what it said. This is inspired by Jim Kitchen.

    desktop.sh python play.py COMMAND        COMMAND: the installed nfl-football-4

The first start chooses voices, makes a season and plays; then the window is closed with Alt and F4. The second start must know all of it.
Everything the game says is read from the recording voices of Speech Dispatcher (sd_record.py), so what is checked here is what a player hears.
"""
import os
import re
import subprocess
import sys
import time
import zipfile

import desk

PLAYS = 8
# speaker, as F12 names them -> (engine, start of the voice's name); the others keep the player's own voice
CHOICES = {"your quarterback": ("RHVoice", "Alan"), "the color commentator": ("RHVoice", "SLT"), "the referee": ("OpenEVV", "male3")}
QUESTIONS = re.compile(r"Choose the voice for|Voices of|which kind of season|choose your team|[Ii]s this correct|correct for the name|enter the name|"
                       r"Keep .* as your coach|Zac Taylor select|play game|coin toss|choose your kick off|select the play for|What do you want to do")


class Player:
    """Reads and answers like a player. `io` has new() (the texts said since the last call), quiet(seconds), key(name) and state()."""

    def __init__(self, io, seconds: float = 300):
        self.io, self.said, self.at, self.last_key = io, [], 0, time.monotonic()
        self.began, self.until = time.monotonic(), time.monotonic() + seconds

    def read(self) -> None:
        for line in self.io.new():
            line["text"] = desk.plain(line["text"])
            self.said.append(line)
            print("%7.2f %s/%s r%d p%d v%d | %s" % (time.monotonic() - self.began, line["module"], line["voice"], line["rate"], line["pitch"],
                                                  line["volume"], line["text"][:300]), flush=True)

    def key(self, *names: str) -> None:
        for name in names:
            print("%7.2f ---- key %s" % (time.monotonic() - self.began, name), flush=True)
            self.io.key(name)
        self.at, self.last_key = len(self.said), time.monotonic()

    def recent(self) -> str:
        """What was said since the last key."""
        return " / ".join(line["text"] for line in self.said[self.at:])

    def ask(self, key: str, pattern: str, seconds: float = 8) -> str:
        """Press a key, wait for an answer that fits, and for its end. "" when none came."""
        self.read()
        self.key(key)
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.read()
            found = re.search(pattern, self.recent())
            if found and self.io.quiet(0.3):
                return found.group(0)
            time.sleep(0.03)
        return ""

    def wait_for_question(self) -> str:
        """The next question. The game goes on by itself between two; when it says nothing for long, Enter hurries it as a player would."""
        while time.monotonic() < self.until:
            self.read()
            text = self.recent()
            if QUESTIONS.search(text) and self.io.quiet(0.5):
                return text
            if time.monotonic() - self.last_key > 6 and self.io.quiet(5):
                self.key("Return")
            time.sleep(0.03)
        raise SystemExit("PROBLEM no question came; the last texts: %s\n%s" % (self.recent()[-500:], self.io.state()))

    def choose_voice(self, who: str) -> str:
        """In the list of engines for one speaker: the engine, then the voice."""
        engine, name = CHOICES.get(who, ("OpenEVV", "your Speech Dispatcher voice"))
        for what in (engine + ",", name):
            for _ in range(12):
                if re.search(r"(^|\. |/ )" + re.escape(what), self.recent()):
                    break
                self.ask("Down", r"\w")
            else:
                raise SystemExit("PROBLEM %s is not in the list: %s" % (what, self.recent()))
            if what == name:
                break
            self.ask("Return", "Voices of")
        return self.ask("Return", "Voice set to [^.]*")

    def first_start(self) -> dict:
        """From the welcome to the first play menu. Gives what was set for each speaker."""
        chosen = {}
        while True:
            text = self.wait_for_question()
            who = re.search(r"Choose the voice for ([^.]+)\.", text)
            if who:
                chosen[who.group(1)] = self.choose_voice(who.group(1))
                self.at = max(0, len(self.said) - 1)                       # the next question may have come with the answer
                while time.monotonic() - self.last_key < 0.6:
                    self.read()
                    time.sleep(0.03)
            elif "select the play for" in text:
                return chosen
            else:
                self.key("Return")

    def play(self, plays: int, key: str = "Return") -> list[str]:
        """Call `plays` plays; the texts of each."""
        told = []
        while len(told) < plays:
            text = self.wait_for_question()
            if "select the play for" not in text:
                self.key("Return")
                continue
            at = len(self.said)
            self.key(key)
            self.wait_for_question()
            told.append(" / ".join(line["text"] for line in self.said[at:]))
        return told


def functions(player: Player, check) -> None:
    """The function keys at a play menu."""
    check("F3 says the score", player.ask("F3", r"[^/]*\b(nothing|0|zero|score)[^/]*"), player.recent()[:160])
    check("F4 says the clock", player.ask("F4", r"[^/]*(quarter|clock)[^/]*"), player.recent()[:160])
    check("F1 says the question again", player.ask("F1", "select the play for"), player.recent()[:160])
    check("F9 opens the added functions", player.ask("F9", r"[Ff]unctions[^/]*"), player.recent()[:200])
    for _ in range(12):
        if "Speech settings" in player.recent():
            break
        player.ask("Down", r"\w")
    check("the speech settings name Speech Dispatcher", player.ask("Return", "Speech output: Speech Dispatcher"), player.recent()[:200])
    names = []
    for _ in range(12):
        player.ask("Down", r"\w")
        names.append(player.recent())
    check("the folder items are there", any("settings file" in n for n in names) and any("saved games, sounds" in n for n in names), names)
    for _ in range(3):
        if "select the play for" in player.recent():
            break
        player.ask("Escape", r"\w", 3)


def main() -> None:
    report = desk.Report()
    check = report.check
    folder = desk.fresh_folder("play")
    speech = desk.Speech(folder, ms_per_char=1)

    class Desk:
        new, quiet, key = speech.new, speech.quiet, staticmethod(desk.key)

        @staticmethod
        def state() -> str:
            """What the programs wrote, for a test that cannot go on."""
            return "\n--- ".join(["", "speech-dispatcher\n" + speech.printed(), "the game\n" + game.printed(), "its log\n" + game.log()[-9000:]])

    # ----- the first start -----
    game = desk.Game(speech, sys.argv[1:], folder)
    window = game.wait_for_window()
    facts = desk.run("xprop", "-id", window, "WM_CLASS", "_NET_WM_NAME", "WM_STATE")
    check("the window has its title", '"NFL Football 4' in facts, facts.replace("\n", "; "))
    check("the window has the name of the menu entry", '"nfl-football-4"' in facts)
    until = time.monotonic() + 5
    while not desk.has_keyboard(window) and time.monotonic() < until:
        time.sleep(0.05)
    check("the first window the game opens stays, and has the keyboard", desk.has_keyboard(window), "active %s, focus %s, the game %s" % (
        desk.active_window(), desk.run("xdotool", "getwindowfocus", check=False), window))
    player = Player(Desk)
    chosen = player.first_start()
    said = [line["text"] for line in player.said]
    check("it says its welcome first", said[0].startswith("Welcome to Josh Kennedy's"), said[0])
    check("every speaker was asked for", len(chosen) == 8 and all(chosen.values()), chosen)
    for who, (_engine, name) in CHOICES.items():
        check("%s got the voice that was chosen" % who, name in chosen[who], chosen[who])
    samples = [(line["module"], line["voice"]) for line in player.said if "This is how this voice will speak" in line["text"]]
    check("the samples were spoken with those voices", {("rhvoice", "Alan"), ("rhvoice", "SLT"), ("openevv", "enus-male3")} <= set(samples), samples)
    functions(player, check)

    plays = player.play(PLAYS)
    print("\n".join("play %d: %s" % (n, text[:700]) for n, text in enumerate(plays, 1)))
    check("%d plays were called and told" % PLAYS, all("Hike" in text or "hike" in text or "kick" in text or "clock" in text for text in plays))
    analyst = {(line["module"], line["voice"]) for line in player.said if line["voice"] == "SLT"}
    check("the color commentator speaks with the chosen voice", analyst == {("rhvoice", "SLT")}, analyst)
    crew = {line["voice"] for line in player.said if line["module"] == "openevv"} - {None, "NULL", "enus-male3"}
    check("the sideline reporter gets a voice of their own without being asked", len(crew) == 1, crew)
    lifted = sorted({(line["rate"], line["pitch"], line["volume"]) for line in player.said if line["module"] == "openevv"})
    check("exciting calls are lifted, the others are not", any(p > 0 for _r, p, _v in lifted) and any(p == 0 for _r, p, _v in lifted), lifted)

    # a key cuts a long text
    player.wait_for_question()
    speech.slow(40)
    player.key("F6")
    time.sleep(1.5)
    began, before = time.monotonic(), len(speech.lines())
    player.key("Down")
    while not any(line["event"] == "stop" for line in speech.lines()[before:]) and time.monotonic() < began + 5:
        time.sleep(0.02)
    cut = next((line for line in speech.lines()[before:] if line["event"] == "stop"), None)
    check("a key cuts a long text", cut, "%.0f ms after the key" % ((cut["t"] - began) * 1000) if cut else speech.lines()[-3:])
    speech.slow(1)
    time.sleep(1)

    desk.run("xdotool", "key", "alt+F4")
    try:
        code = game.process.wait(12)
    except subprocess.TimeoutExpired:
        code = "still running"
    check("Alt and F4 close the game", code == 0, code)
    home = game.home
    files = sorted(os.path.relpath(os.path.join(where, name), home) for where, _dirs, names in os.walk(home) for name in names)
    check("the settings are in .config", ".config/nfl-football-4/settings.txt" in files)
    check("the season is in .local/share", any(name.startswith(".local/share/nfl-football-4/") for name in files), files)
    check("the log is in .local/state", any(name.startswith(".local/state/nfl-football-4/logs/") for name in files))
    log = game.log()
    bad = [line for line in log.splitlines() if re.search(r" (ERROR|CRITICAL) |Traceback", line)]
    check("no error in the log", not bad, bad[:10])
    sounds = re.findall(r" sound \w+ play .*?\bid=(\"[^\"]*\"|\S+) chain=(\w+) .*?\bresult=(\w+)", log)
    check("the sounds are the original's, and all play", {chain for _id, chain, _result in sounds} >= {"original"}
          and "free" not in {chain for _id, chain, _result in sounds} and {result for _id, _chain, result in sounds} == {"ok"}, sorted(set(sounds)))

    # ----- the second start -----
    print("\n==== the second start ====", flush=True)
    speech.new()
    game = desk.Game(speech, sys.argv[1:], folder)
    game.wait_for_window()
    player = Player(Desk, 120)
    first = []
    while "select the play for" not in player.wait_for_question():
        first.append(player.recent())
        player.key("Return")
    told = " / ".join(line["text"] for line in player.said)
    check("the voices are not asked for again", "Choose the voice" not in told)
    check("the game that was not finished is offered", "game that was not finished" in told, told[:400])
    check("and goes on", "getting saved game" in told and "coin toss" not in told, told[-300:])
    player.play(2)
    check("the chosen voices are kept", any(line["voice"] in ("SLT", "Alan") for line in player.said))
    game.process.terminate()
    game.process.wait(10)

    # ----- the problem report -----
    made = subprocess.run([*sys.argv[1:], "--problem-report", "--quiet", "--folder=" + folder], capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, HOME=home, XDG_RUNTIME_DIR=speech.runtime))
    reports = [name for name in os.listdir(folder) if name.endswith(".zip")]
    if check("a problem report can be made", made.returncode == 0 and len(reports) == 1, (made.returncode, made.stdout[-300:], made.stderr[-300:], reports)):
        with zipfile.ZipFile(os.path.join(folder, reports[0])) as bundle:
            system = bundle.read("system.txt").decode("utf-8")
        check("it knows the system and its voices", "linux_system" in system and "OpenEVV" in system, "")
        print(system)
    speech.close()
    report.end()


if __name__ == "__main__":
    main()
