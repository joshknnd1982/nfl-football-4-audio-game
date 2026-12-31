"""The real game, played with the keyboard, and what it said. This is inspired by Jim Kitchen.

    desktop.sh python play.py COMMAND        COMMAND: the installed nfl-football-4
"""
import sys
import time

import desk

report = desk.Report()
folder = desk.fresh_folder("play")
speech = desk.Speech(folder, ms_per_char=0.5)
game = desk.Game(speech, sys.argv[1:], folder)
window = game.wait_for_window()
print("window", window, desk.run("xprop", "-id", window, "WM_CLASS", "_NET_WM_NAME"))
began = time.monotonic()
idle = 0
while time.monotonic() - began < 150 and game.process.poll() is None:
    fresh = speech.new()
    for line in fresh:
        print("%7.2f %s/%s r%d p%d v%d | %s" % (line["t"] - began, line["module"], line["voice"], line["rate"], line["pitch"], line["volume"],
                                              desk.plain(line["text"])), flush=True)
    if fresh:
        idle = 0
    if speech.quiet(0.7):
        idle += 1
        if idle > 2:
            print("%7.2f key Return" % (time.monotonic() - began), flush=True)
            desk.key("Return")
            idle = 0
    time.sleep(0.15)
print(game.printed())
log = game.log()
print(len(log), "characters of log"); print(log[-6000:])
