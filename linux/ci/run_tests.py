"""Run one part of the test suite, as several pytest processes side by side. This is inspired by Jim Kitchen.

    python run_tests.py PART PARTS PROCESSES        PART from 1

pytest-xdist can't share these tests out: a few have random names. So each process gets whole files, the longest first, always to the process
with the least to do. PART and PARTS split the files the same way between machines.
"""
import os
import re
import subprocess
import sys
import time

GAME = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "game")


def share(files: list[str], weight: dict[str, int], groups: int) -> list[list[str]]:
    out, load = [[] for _ in range(groups)], [0] * groups
    for name in sorted(files, key=lambda n: (-weight[n], n)):
        least = load.index(min(load))
        out[least].append(name)
        load[least] += weight[name]
    return out


def main(part: int, parts: int, processes: int) -> int:
    folder = os.path.join(GAME, "tests")
    files = [name for name in os.listdir(folder) if name.startswith("test_") and name.endswith(".py")]
    weight = {name: 4000 + os.path.getsize(os.path.join(folder, name)) for name in files}
    mine = share(files, weight, parts)[part - 1]
    groups = [group for group in share(mine, weight, processes) if group]
    print("part %d of %d: %d of %d test files in %d processes" % (part, parts, len(mine), len(files), len(groups)), flush=True)
    began, running = time.time(), []
    # no window and no sound: SDL's dummy drivers (the names of SDL 2 and of SDL 3)
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_VIDEO_DRIVER="dummy", SDL_AUDIODRIVER="dummy", SDL_AUDIO_DRIVER="dummy")
    for number, group in enumerate(groups):
        log = open("tests-%d-%d.txt" % (part, number), "w+", encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--timeout", "900", "-rfEs", "--continue-on-collection-errors",
                   *("tests/" + name for name in sorted(group))]
        running.append((subprocess.Popen(command, cwd=GAME, env=env, stdout=log, stderr=subprocess.STDOUT), log))
    bad, total = 0, {}
    for process, log in running:
        code = process.wait()
        log.seek(0)
        text = log.read()
        last = text.rstrip().splitlines()[-1] if text.strip() else "nothing was printed"
        for count, what in re.findall(r"(\d+) (passed|failed|skipped|errors?|deselected)", last):
            total[what] = total.get(what, 0) + int(count)
        print("exit %d: %s" % (code, last), flush=True)
        if code:
            bad += 1
            print(text[-60000:], flush=True)
    print("%s in %d seconds" % (", ".join("%d %s" % (n, what) for what, n in sorted(total.items())), time.time() - began))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:4])))
