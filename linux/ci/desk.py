"""A small desktop for the tests: Speech Dispatcher with voices that write down what they say, folders of its own, the game started as a player
starts it, and the keyboard. This is inspired by Jim Kitchen.

It runs inside an X server with a window manager and a D-Bus session (linux/ci/desktop.sh).
"""
import atexit
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# OpenEVV's names are the ones Sona's default voice has
VOICES = {
    "openevv": ["enus-%s en-US %s" % (kind, kind) for kind in
                ("male1", "female1", "child", "male2", "male3", "female2", "elderly-female", "elderly-male")],
    "rhvoice": ["Alan en-GB none", "BDL en-US none", "CLB en-US none", "SLT en-US none", "Anna ru none"],
}


def run(*command, check=True, **more) -> str:
    return subprocess.run([str(c) for c in command], check=check, capture_output=True, text=True, timeout=30, **more).stdout.strip()


def stop(process) -> None:
    """End a program this test started, if it still runs."""
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def children(pid: int) -> list[int]:
    """The programs that this one started, and that still run."""
    try:
        with open("/proc/%d/task/%d/children" % (pid, pid)) as handle:
            return [int(number) for number in handle.read().split()]
    except OSError:
        return []


def end(pids: list[int]) -> None:
    """End these programs, by their numbers: others of the same name may belong to somebody."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def server_of(path: str) -> int:
    """The number of the program that answers at this socket."""
    with socket.socket(socket.AF_UNIX) as talk:
        talk.connect(path)
        return struct.unpack("3i", talk.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]


class Speech:
    """speech-dispatcher with the recording modules. The game finds it as any program does: by the socket in XDG_RUNTIME_DIR."""

    def __init__(self, folder: str, ms_per_char: float = 1.0, modules=VOICES, extra: str = "", output: str = "pulse"):
        self.folder, self.record, self.seen = folder, os.path.join(folder, "said.jsonl"), 0
        self.runtime = os.path.join(folder, "run")
        self.config = os.path.join(folder, "sdconf")
        os.makedirs(self.runtime, mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(self.config, "modules"), exist_ok=True)
        open(self.record, "a").close()
        lines = ["LogLevel 3", 'AudioOutputMethod "%s"' % output, 'DefaultLanguage "en"', "DefaultRate 50", extra]
        for name, voices in modules.items():
            with open(os.path.join(self.config, "modules", name + ".conf"), "w") as handle:
                handle.write("name %s\nlog %s\nms_per_char %s\n" % (name, self.record, ms_per_char) + "".join("voice %s\n" % v for v in voices))
            lines.append('AddModule "%s" "%s" "%s.conf"' % (name, os.path.join(HERE, "sd_record.py"), name))
        if modules:
            lines.append("DefaultModule " + next(iter(modules)))
        with open(os.path.join(self.config, "speechd.conf"), "w") as handle:
            handle.write("\n".join(lines) + "\n")
        self.server = None
        atexit.register(self.close)
        self.start()

    @property
    def socket(self) -> str:
        return os.path.join(self.runtime, "speech-dispatcher", "speechd.sock")

    def start(self) -> None:
        os.makedirs(os.path.dirname(self.socket), exist_ok=True)
        if os.path.exists(self.socket):
            os.remove(self.socket)
        self.server = subprocess.Popen(["speech-dispatcher", "-s", "-t", "0", "-C", self.config, "-L", self.folder, "-P",
                                        os.path.join(self.folder, "sd.pid"), "-c", "unix_socket", "-S", self.socket])
        until = time.monotonic() + 20
        while not os.path.exists(self.socket):
            assert self.server.poll() is None and time.monotonic() < until, "speech-dispatcher did not start"
            time.sleep(0.05)

    def kill(self) -> None:
        modules = children(self.server.pid)      # they would outlive it
        self.server.send_signal(signal.SIGKILL)
        self.server.wait()
        end(modules)

    def close(self) -> None:
        stop(self.server)

    def printed(self) -> str:
        """The server's own log."""
        try:
            with open(os.path.join(self.folder, "speech-dispatcher.log"), errors="replace") as handle:
                return handle.read()[-3000:]
        except OSError as exc:
            return str(exc)

    def lines(self) -> list[dict]:
        with open(self.record, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle.read().splitlines() if line.endswith("}")]

    def new(self) -> list[dict]:
        """The texts said since the last call."""
        said = [line for line in self.lines() if line["event"] == "say"]
        fresh, self.seen = said[self.seen:], len(said)
        return fresh

    def slow(self, ms_per_char: float) -> None:
        """From the next text on, speak at another speed (sd_record.py reads the file before each text)."""
        with open(self.record + ".speed", "w") as handle:
            handle.write(str(ms_per_char))

    def quiet(self, seconds: float) -> bool:
        """Nothing is being said now, and nothing was for so long."""
        lines = self.lines()
        return bool(lines) and lines[-1]["event"] != "say" and time.monotonic() - lines[-1]["t"] >= seconds


class Game:
    def __init__(self, speech: Speech, command, folder: str, **environment):
        self.home, self.speech = os.path.join(folder, "home"), speech
        os.makedirs(self.home, exist_ok=True)
        env = {name: value for name, value in os.environ.items() if not name.startswith(("PYTHON", "XDG_CONFIG", "XDG_DATA_HOME", "XDG_STATE", "NFL4"))}
        env.update(HOME=self.home, XDG_RUNTIME_DIR=speech.runtime, SDL_AUDIODRIVER="dummy", **environment)
        self.out = open(os.path.join(folder, "game.txt"), "a+")
        command = [os.path.abspath(command[0]), *command[1:]]              # it starts in the player's home folder
        self.process = subprocess.Popen(command, env=env, stdout=self.out, stderr=subprocess.STDOUT, cwd=self.home)
        self.window = ""
        atexit.register(stop, self.process)

    def wait_for_window(self, seconds: float = 30) -> str:
        """The window with the game's title (SDL may make and drop a window of its own first)."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            assert self.process.poll() is None, "the game ended: " + self.printed()
            for found in run("xdotool", "search", "--onlyvisible", "--class", "nfl-football-4", check=False).split():
                if "NFL Football 4" in run("xprop", "-id", found, "_NET_WM_NAME", check=False):
                    self.window = found
                    return self.window
            time.sleep(0.1)
        raise AssertionError("no window: " + self.printed())

    def printed(self) -> str:
        self.out.flush()
        with open(self.out.name) as handle:
            return handle.read()[-3000:]

    def log(self) -> str:
        folder = os.path.join(self.home, ".local", "state", "nfl-football-4", "logs")
        text = ""
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as handle:
                text += handle.read()
        return text


def key(*names: str) -> None:
    """Real key presses through the X server: they go where the focus is, past any screen reader's grabs, as a keyboard's do."""
    run("xdotool", "key", "--clearmodifiers", *names)


def active_window() -> str:
    return run("xdotool", "getactivewindow", check=False)


def has_keyboard(window: str) -> bool:
    """The window manager calls it the active window, and the X server gives it (or a window in it) the keys."""
    focus = run("xdotool", "getwindowfocus", check=False)
    return active_window() == window and focus in (window, *run("xdotool", "search", "--maxdepth", "3", "--class", "nfl-football-4", check=False).split())


def fresh_folder(name: str) -> str:
    folder = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "nfl4-" + name)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    return folder


class Report:
    def __init__(self):
        self.bad = 0

    def check(self, what: str, ok, detail="") -> bool:
        print("%s %s%s" % ("ok     " if ok else "PROBLEM", what, "  (%s)" % (detail,) if detail != "" else ""), flush=True)
        self.bad += not ok
        return bool(ok)

    def end(self) -> None:
        print("%d problems" % self.bad if self.bad else "all passed", flush=True)
        sys.exit(1 if self.bad else 0)


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
