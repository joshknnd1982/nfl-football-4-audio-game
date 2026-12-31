#!/usr/bin/env python3
"""A Speech Dispatcher module that writes down what it is told to say, instead of speaking. This is inspired by Jim Kitchen.

    sd_record.py CONFIG       started by speech-dispatcher; CONFIG has the lines  log PATH,  ms_per_char NUMBER  and  voice NAME LANGUAGE VARIANT

Every text becomes one line of JSON in the log, with the voice, rate, pitch and volume it was to be said with, then one line for its end or its
stop. A text takes ms_per_char for each of its characters, so waiting, order and interruption are as with a real voice.
"""
import html
import json
import re
import select
import sys
import time


class Module:
    def __init__(self, config: str):
        self.voices, self.log, self.ms = [], None, 1.0
        with open(config, encoding="utf-8") as handle:
            for line in handle:
                words = line.split()
                if words[:1] == ["voice"]:
                    self.voices.append(words[1:4])
                elif words[:1] == ["log"]:
                    self.log, self.speed = open(words[1], "a", encoding="utf-8", buffering=1), words[1] + ".speed"
                elif words[:1] == ["ms_per_char"]:
                    self.ms = float(words[1])
                elif words[:1] == ["name"]:
                    self.name = words[1]
        self.set, self.pending, self.until, self.number = {}, b"", None, 0

    def pace(self) -> float:
        """The speed a test asked for since (desk.Speech.slow), or the one of the configuration."""
        try:
            with open(self.speed, encoding="utf-8") as handle:
                return float(handle.read())
        except (OSError, ValueError):
            return self.ms

    def write(self, **what) -> None:
        self.log.write(json.dumps({"t": round(time.monotonic(), 4), "module": self.name, **what}) + "\n")

    @staticmethod
    def say(*lines: str) -> None:
        sys.stdout.buffer.write(("\n".join(lines) + "\n").encode())
        sys.stdout.buffer.flush()

    def line(self) -> str | None:
        """The next line of the server, or None when the text that is being said ends first."""
        while b"\n" not in self.pending:
            wait = None if self.until is None else max(0.0, self.until - time.monotonic())
            if not select.select([sys.stdin.buffer.raw], [], [], wait)[0]:
                return None
            data = sys.stdin.buffer.raw.read(65536)
            if not data:
                sys.exit(0)
            self.pending += data
        first, self.pending = self.pending.split(b"\n", 1)
        return first.decode("utf-8", "replace")

    def block(self) -> list[str]:
        lines, hold = [], self.until
        self.until = None
        while (line := self.line()) != ".":
            lines.append(line[1:] if line.startswith(".") else line)
        self.until = hold
        return lines

    def over(self, how: str, answer: str) -> None:
        self.until = None
        self.write(event=how, n=self.number)
        self.say(answer)

    def run(self) -> None:
        while True:
            line = self.line()
            if line is None:
                self.over("end", "702 END")
            elif line == "INIT":
                self.say("299-ready", "299 OK LOADED SUCCESSFULLY")
            elif line in ("SPEAK", "CHAR", "KEY", "SOUND_ICON"):
                self.say("202 OK RECEIVING MESSAGE")
                text = html.unescape(re.sub(r"<[^>]*>", "", "\n".join(self.block())))
                self.number += 1
                self.write(event="say", n=self.number, kind=line, text=text, voice=self.set.get("synthesis_voice"), type=self.set.get("voice"),
                           **{what: int(self.set.get(what, 0)) for what in ("rate", "pitch", "volume")}, language=self.set.get("language"))
                self.say("200 OK SPEAKING", "701 BEGIN")
                self.until = time.monotonic() + self.pace() * len(text) / 1000
            elif line == "STOP" or line == "PAUSE":
                if self.until is not None:
                    self.over("stop", "703 STOP" if line == "STOP" else "704 PAUSE")
            elif line.startswith("LIST VOICES"):
                asked = line.split()[2:3]
                self.say(*("200-" + "\t".join(voice) for voice in self.voices if not asked or voice[1].split("-")[0] == asked[0]), "200 OK VOICE LIST SENT")
            elif line == "SET":
                self.say("203 OK RECEIVING SETTINGS")
                self.set.update(item.partition("=")[::2] for item in self.block())
                self.say("203 OK SETTINGS RECEIVED")
            elif line == "AUDIO":
                self.say("207 OK RECEIVING AUDIO SETTINGS")
                # this module "plays" by itself, so the server needs no sound device
                self.say("300 MODULE ERROR" if "audio_output_method=server" in self.block() else "203 OK AUDIO INITIALIZED")
            elif line == "LOGLEVEL":
                self.say("207 OK RECEIVING LOGLEVEL SETTINGS")
                self.block()
                self.say("203 OK LOGLEVEL SET")
            elif line.startswith("DEBUG"):
                self.say("200 OK DEBUGGING")
            elif line == "QUIT":
                self.say("210 OK QUIT")
                return
            else:
                self.say("300 ERR UNKNOWN COMMAND")


if __name__ == "__main__":
    Module(sys.argv[1]).run()
