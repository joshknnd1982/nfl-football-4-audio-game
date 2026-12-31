"""The project's own sounds for the original's 26 events, foot0 to foot25. This is inspired by Jim Kitchen.

Jim Kitchen's wav files (assets/sounds) are not under this project's license (SOUNDS_NOTICE.txt), so a package that must be free leaves them
out. This module makes a sound for every one of their events from nothing but its own code and the project's own stadium sounds
(assets/sounds_nx, MIT), so no event of the game goes silent. Nothing here is taken from the original files: only what each event is for, about
how long it lasts and about how loud it is (WAV_EVENT_MAP), so that the game's timing and levels still fit.

    python -m nfl4.audio.freesounds FOLDER        writes foot0.wav to foot25.wav (about half a minute; always the same bytes)

The library (audio/library.py) plays them from assets/sounds_free when assets/sounds has no file for the event. The Nix package makes them
when it is built with withOriginalSounds = false (package.nix at the top of the repository). The usual package and the Windows builds have the
original files and do not use this module.

The three tackles end in the project's one whistle at the moment game/sounds.HIT_ENDS cuts the original's: Classic plays them whole, and the
N. F. L. rules cut them there and blow the one whistle, as with the original files.
"""
from __future__ import annotations

import math
import os
import random
import sys
from array import array

from .tonegen import write_wav
from .wavdata import Sampled, load_sound_file

RATE = 22050
TOY_RATE = 11025          # the short celebration sounds: the game shifts them by up to 2,000 Hz of their own rate, about 18 percent here
WHISTLE_AT = {4: 2.78, 5: 1.74, 6: 1.38}      # seconds: when the hit's own whistle begins (game/sounds.HIT_ENDS: just before)
FREE_IDS = tuple(range(26))

# how loud: the root mean square of the whole sound (0 to 1), near the original's, which the game's levels were made for
LEVELS = {0: .16, 1: .05, 2: .15, 3: .24, 4: .30, 5: .30, 6: .30, 7: .28, 8: .035, 9: .045, 10: .10, 11: .20, 12: .16, 13: .30, 14: .30,
          15: .20, 16: .18, 17: .22, 18: .22, 19: .22, 20: .24, 21: .18, 22: .18, 23: .22, 24: .24, 25: .17}


# ----- small tools: a sound in the making is a list of floats -----

def silence(seconds: float, rate: int = RATE) -> list[float]:
    return [0.0] * max(1, int(seconds * rate))


def noise(seconds: float, rng: random.Random, rate: int = RATE) -> list[float]:
    draw = rng.random
    return [2.0 * draw() - 1.0 for _ in range(max(1, int(seconds * rate)))]


def band(samples: list[float], low: float, high: float, rate: int = RATE) -> list[float]:
    """One second-order band-pass from low to high Hz."""
    centre = math.sqrt(low * high)
    q = centre / (high - low)
    w = 2.0 * math.pi * min(centre, rate * 0.45) / rate
    alpha = math.sin(w) / (2.0 * q)
    a0 = 1.0 + alpha
    b, a1, a2 = alpha / a0, -2.0 * math.cos(w) / a0, (1.0 - alpha) / a0
    out, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
    for x in samples:
        y = b * (x - x2) - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        out.append(y)
    return out


def fade(samples: list[float], attack: float, decay: float, rate: int = RATE) -> list[float]:
    """A quick rise, then an exponential fall that has lost 60 dB after `decay` seconds."""
    rise = max(1, int(attack * rate))
    k = math.log(1000.0) / max(1.0, decay * rate)
    return [s * (min(1.0, i / rise) * math.exp(-k * max(0, i - rise))) for i, s in enumerate(samples)]


def edges(samples: list[float], seconds: float = 0.004, rate: int = RATE) -> list[float]:
    """Short ramps at both ends, so nothing clicks."""
    n = min(len(samples) // 2, max(1, int(seconds * rate)))
    for i in range(n):
        samples[i] *= i / n
        samples[-1 - i] *= i / n
    return samples


def mix(into: list[float], sound: list[float], at: float, gain: float = 1.0, wrap: bool = False, rate: int = RATE) -> None:
    """Add a sound at `at` seconds. wrap: what runs over the end goes on at the beginning (a loop without a seam)."""
    start, size = int(at * rate), len(into)
    for i, s in enumerate(sound):
        place = start + i
        if place >= size:
            if not wrap:
                break
            place %= size
        into[place] += s * gain


def tone(seconds: float, start: float, end: float, partials, rate: int = RATE, vibrato: float = 0.0) -> list[float]:
    """A tone gliding from start to end Hz, with the strengths of its partials (1st, 2nd, ...)."""
    n = max(1, int(seconds * rate))
    phase, out = 0.0, []
    for i in range(n):
        hz = start + (end - start) * i / n
        if vibrato:
            hz *= 1.0 + vibrato * math.sin(2.0 * math.pi * 5.5 * i / rate)
        phase += 2.0 * math.pi * hz / rate
        out.append(sum(level * math.sin(k * phase) for k, level in enumerate(partials, 1) if level and k * hz < rate * 0.45))
    return out


def finish(samples: list[float], level: float) -> list[int]:
    """To 16 bits at the wanted loudness; peaks are rounded off softly, never cut."""
    mean = sum(samples) / len(samples)
    power = math.sqrt(sum((s - mean) ** 2 for s in samples) / len(samples)) or 1.0
    gain = level / power
    for _ in range(12):                       # the rounding takes some loudness away: go up a little until it fits
        out = [math.tanh((s - mean) * gain) for s in samples]
        now = math.sqrt(sum(s * s for s in out) / len(out))
        if now >= level * 0.98:
            break
        gain *= min(2.0, level / max(now, 1e-9))
    return [int(round(s * 32000.0)) for s in out]


def pack(channels: list[list[float]], level: float, rate: int = RATE) -> Sampled:
    done = [finish(channel, level) for channel in channels]
    pcm = array("h")
    if len(done) == 1:
        pcm.extend(done[0])
    else:
        for left, right in zip(*done):
            pcm.append(left)
            pcm.append(right)
    return Sampled(pcm.tobytes(), rate, len(done))


class Stadium:
    """The project's own stadium sounds, as floats at RATE."""

    def __init__(self, folder: str):
        self.folder = folder

    def get(self, name: str) -> list[float]:
        sound = load_sound_file(os.path.join(self.folder, name + ".wav"))
        if sound.rate != RATE or sound.channels != 1:
            raise ValueError("%s is not %d Hz, one channel" % (name, RATE))
        return [s / 32768.0 for s in sound.samples()]


# ----- the building blocks of a football game -----

BRASS = (1.0, 0.75, 0.6, 0.42, 0.3, 0.2, 0.13, 0.08)
NOTE = {name: 440.0 * 2.0 ** ((n - 9) / 12.0) for n, name in enumerate(("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"))}


def pitch(name: str) -> float:
    """"Bb4" in Hz."""
    return NOTE[name[:-1]] * 2.0 ** (int(name[-1]) - 4)


def brass(name: str, seconds: float) -> list[float]:
    hz = pitch(name)
    out = [a + 0.6 * b for a, b in zip(tone(seconds, hz * 0.985, hz * 1.002, BRASS, vibrato=0.004), tone(seconds, hz * 1.004, hz * 0.999, BRASS))]
    n = len(out)
    rise, fall = int(0.018 * RATE), int(0.06 * RATE)
    return [s * min(1.0, i / rise) * (0.72 + 0.28 * math.exp(-i / (0.12 * RATE))) * min(1.0, (n - i) / fall) for i, s in enumerate(out)]


def snare(rng: random.Random, seconds: float = 0.13) -> list[float]:
    rattle = fade(band(noise(seconds, rng), 1200, 7000), 0.001, seconds)
    body = fade(tone(seconds, 210, 170, (1.0,)), 0.001, seconds * 0.7)
    return [a + 0.5 * b for a, b in zip(rattle, body)]


def cymbal(rng: random.Random, seconds: float) -> list[float]:
    return fade(band(noise(seconds, rng), 3500, 9500), 0.004, seconds)


def thud(rng: random.Random, hz: float = 95.0, seconds: float = 0.22) -> list[float]:
    """A body or a ball: a low drop with a slap of noise at its start."""
    low = fade(tone(seconds, hz * 1.6, hz * 0.7, (1.0, 0.35)), 0.002, seconds)
    slap = fade(band(noise(seconds, rng), 300, 2200), 0.001, seconds * 0.35)
    return [a + 1.4 * b for a, b in zip(low, slap)]


def pads(rng: random.Random, seconds: float = 0.16) -> list[float]:
    """Shoulder pads and helmets: a hard plastic clack over a short thump."""
    hz = rng.uniform(420, 900)
    clack = fade(tone(seconds, hz, hz * 0.96, (1.0, 0.0, 0.6, 0.0, 0.35)), 0.001, seconds * 0.5)
    scrape = fade(band(noise(seconds, rng), 900, 5200), 0.001, seconds * 0.6)
    return [0.55 * a + 1.3 * b + 0.9 * c for a, b, c in zip(clack, scrape, thud(rng, rng.uniform(80, 130), seconds))]


def grunt(rng: random.Random, seconds: float = 0.24) -> list[float]:
    """A man's effort: a rough low voice through an open mouth."""
    hz = rng.uniform(95, 150)
    voice = tone(seconds, hz * 1.15, hz * 0.85, tuple(1.0 / k for k in range(1, 22)), vibrato=0.03)
    breath = noise(seconds, rng)
    mouth = [a + 0.5 * b for a, b in zip(band([v + 0.25 * n for v, n in zip(voice, breath)], 420, 780), band(voice, 950, 1400))]
    n = len(mouth)
    return [s * math.sin(math.pi * min(1.0, (i + 1) / n)) ** 0.6 for i, s in enumerate(mouth)]


def crowd(seconds: float, rng: random.Random, excited: float) -> list[float]:
    """Thousands of people, as a loop without a seam: the roar of voices in three bands that swell and sink, and single shouts."""
    extra = 0.5
    size = int(seconds * RATE)
    out = [0.0] * (size + int(extra * RATE))
    for low, high, level in ((260, 700, 1.0), (750, 1500, 0.7 + 0.5 * excited), (1900, 3400, 0.16 + 0.35 * excited)):
        roar = band(noise(seconds + extra, rng), low, high)
        steps = [rng.uniform(0.6, 1.0) for _ in range(int((seconds + extra) * 3) + 3)]
        for i in range(min(len(out), len(roar))):
            at = i * 3.0 / RATE
            k = int(at)
            swell = steps[k] + (steps[k + 1] - steps[k]) * (at - k)
            out[i] += roar[i] * level * swell
    keep = int(extra * RATE)                               # the end melts into the beginning
    for i in range(keep):
        part = i / keep
        out[i] = out[i] * math.sqrt(part) + out[size + i] * math.sqrt(1.0 - part)
    del out[size:]
    for _ in range(int(seconds * (5 + 9 * excited))):
        length = rng.uniform(0.18, 0.55)
        hz = rng.uniform(170, 420) * (1.0 + 0.25 * excited)
        shout = band(tone(length, hz, hz * rng.uniform(0.8, 1.35), tuple(1.0 / k for k in range(1, 13)), vibrato=0.02), 500, rng.uniform(1100, 2100))
        n = len(shout)
        shout = [s * math.sin(math.pi * i / n) for i, s in enumerate(shout)]
        mix(out, shout, rng.uniform(0, seconds), rng.uniform(0.05, 0.22) * (0.6 + excited), wrap=True)
    return out


def whistle(stadium: Stadium, seconds: float) -> list[float]:
    """The project's one whistle, held: the middle of whistle.wav goes round (with its trill) until it is long enough."""
    blow = stadium.get("whistle")
    first, last = int(len(blow) * 0.25), int(len(blow) * 0.70)
    middle, seam = blow[first:last], int(0.02 * RATE)
    out = blow[:last]
    while len(out) < int(seconds * RATE) - (len(blow) - last):
        start = len(out) - seam
        for i in range(seam):
            part = i / seam
            out[start + i] = out[start + i] * math.sqrt(1.0 - part) + middle[i] * math.sqrt(part)
        out.extend(middle[seam:])
    start = len(out) - seam
    tail = blow[last - seam:]
    for i in range(seam):
        part = i / seam
        out[start + i] = out[start + i] * (1.0 - part) + tail[i] * part
    out.extend(tail[seam:])
    return edges(out)


def fanfare(beats, beat: float, seconds: float, rng: random.Random, drums) -> list[float]:
    """beats: (when, how long, notes) in beats; drums: beats with a snare stroke."""
    out = silence(seconds)
    for when, length, notes in beats:
        for n, name in enumerate(notes.split()):
            mix(out, brass(name, length * beat), when * beat, 1.0 if n == 0 else 0.55)
    for when in drums:
        mix(out, snare(rng), when * beat, 0.9)
    return out


# ----- the events -----

def _intro(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    beat = 0.21
    tune = ((0, 1, "Bb4 F4 D4"), (1, 0.5, "D5 Bb4"), (1.5, 0.5, "D5 Bb4"), (2, 1, "F5 D5 Bb4"), (3, 1, "Eb5 C5 A4"), (4, 0.5, "D5 Bb4"),
            (4.5, 0.5, "Eb5 C5"), (5, 1, "F5 D5 Bb4"), (6, 1, "G5 Eb5 C5"), (7, 1, "A5 F5 C5"), (8, 5.5, "Bb5 F5 D5 Bb4 Bb3"))
    out = fanfare(tune, beat, 3.4, rng, [0, 1, 1.5, 2, 3, 3.5, 4, 5, 5.5, 6, 6.5, 7, 7.25, 7.5, 7.75, 8])
    mix(out, cymbal(rng, 1.5), 8 * beat, 1.3)
    return [edges(out)]


def _super_bowl(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    beat = 0.30
    tune = ((0, 1.5, "F4 C4 A3"), (1.5, 0.5, "F4 C4"), (2, 1, "A4 F4 C4"), (3, 1, "C5 A4 F4"), (4, 3, "D5 Bb4 F4 Bb3"), (7, 1, "C5 A4 F4"),
            (8, 1.5, "Bb4 G4 D4"), (9.5, 0.5, "C5 G4"), (10, 1, "D5 Bb4 G4"), (11, 1, "E5 C5 G4"), (12, 3, "F5 C5 A4 F3"),
            (16, 1, "F5 C5 A4"), (17, 0.5, "F5 C5"), (17.5, 0.5, "G5 D5"), (18, 1.5, "A5 F5 C5"), (19.5, 0.5, "G5 E5"), (20, 1, "F5 D5 Bb4"),
            (21, 1, "G5 E5 C5"), (22, 7, "A5 F5 C5 F4 F3"))
    drums = [n * 0.5 for n in range(0, 24)] + [12 + n * 0.25 for n in range(16)] + [16 + n * 0.5 for n in range(12)] + [22]
    out = fanfare(tune, beat, 11.4, rng, drums)
    for when in (4, 12, 22):
        mix(out, cymbal(rng, 2.4), when * beat, 1.2)
    for name, at, gain in (("crowd_cheer", 1.0, 3.0), ("crowd_roar", 4.0, 3.0), ("crowd_cheer", 5.6, 3.4), ("crowd_applause", 8.0, 3.0)):
        mix(out, stadium.get(name), at, gain)
    n = len(out)
    out = [s * min(1.0, (n - i) / (1.2 * RATE)) for i, s in enumerate(out)]
    return [edges(out)]


def _crowd_bed(seconds: float, excited: float):
    def make(stadium: Stadium, rng: random.Random) -> list[list[float]]:
        return [crowd(seconds, rng, excited), crowd(seconds, rng, excited)]
    return make


def _hike(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    out = silence(3.0)
    mix(out, stadium.get("ball_catch"), 0.0, 3.0)
    mix(out, thud(rng, 160, 0.12), 0.0, 0.8)
    at = 0.22
    while at < 2.6:                                        # the lines meet: hard at first, then thinning out
        force = max(0.25, 1.0 - at / 3.0)
        mix(out, pads(rng), at, force * rng.uniform(0.6, 1.1))
        if rng.random() < 0.45:
            mix(out, grunt(rng), at + 0.03, 1.6 * force)
        at += rng.uniform(0.05, 0.13) * (1.0 + at)
    return [edges(out)]


def _tackle(number: int, bodies: int):
    """The hit of `bodies` men up to WHISTLE_AT, then the whistle."""
    def make(stadium: Stadium, rng: random.Random) -> list[list[float]]:
        begin = WHISTLE_AT[number]
        blow = whistle(stadium, 1.0)
        out = silence(begin + len(blow) / RATE + 0.25)
        hits = silence(begin - 0.03)
        span = 0.55 * (bodies - 1)
        mix(hits, stadium.get("hit_pads"), 0.0, 2.6)
        mix(hits, stadium.get("hit_helmet"), 0.02, 2.0)
        for n in range(bodies * 3):
            at = 0.0 if n == 0 else rng.uniform(0.0, 0.3 + span)
            mix(hits, pads(rng, rng.uniform(0.14, 0.24)), at, rng.uniform(0.7, 1.1))
        for n in range(bodies):
            mix(hits, grunt(rng, rng.uniform(0.2, 0.34)), 0.06 + span * n / max(1, bodies - 1) if bodies > 1 else 0.06, 2.2)
            mix(hits, thud(rng, rng.uniform(60, 90), 0.35), 0.12 + rng.uniform(0.1, 0.4) + span * n / max(1, bodies), 1.8)
        for n in range(int((begin - 0.6 - span) * 6)):    # they get up: loose gear
            mix(hits, pads(rng, 0.07), 0.55 + span + rng.uniform(0.0, max(0.05, begin - 0.75 - span)), rng.uniform(0.05, 0.16))
        mix(out, edges(hits, 0.02), 0.0)
        loud = max(abs(s) for s in blow) or 1.0
        mix(out, blow, begin, 1.1 / loud)
        return [out]
    return make


def _kick(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    out = silence(0.6)
    mix(out, thud(rng, 120, 0.32), 0.0, 1.6)
    mix(out, fade(band(noise(0.12, rng), 700, 3500), 0.001, 0.08), 0.0, 2.2)
    mix(out, fade(band(noise(0.4, rng), 500, 1500), 0.08, 0.4), 0.08, 0.35)      # the ball leaves
    return [edges(out)]


def _far_horn(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    a, b = tone(1.3, 311, 309, BRASS), tone(1.3, 392, 390, BRASS)
    n = len(a)
    far = band([(x + 0.8 * y) * min(1.0, i / 900) * min(1.0, (n - i) / 5000) for i, (x, y) in enumerate(zip(a, b))], 280, 900)
    return [edges(far + silence(0.1))]


def _far_claps(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    out = silence(1.5)
    for at in (0.0, 0.3, 0.6, 0.75, 0.9):
        for _ in range(14):
            mix(out, fade(band(noise(0.05, rng), 900, 2600), 0.001, 0.045), at + rng.uniform(0.0, 0.045), rng.uniform(0.3, 1.0))
    return [edges(out)]


def _far_drum(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    out = silence(2.1)
    for at, hard in ((0.0, 1.0), (0.45, 0.6), (0.675, 0.6), (0.9, 1.0), (1.35, 0.7), (1.575, 0.8)):
        mix(out, fade(tone(0.5, 120, 78, (1.0, 0.4, 0.2)), 0.003, 0.4), at, hard)
        mix(out, fade(tone(0.2, 560, 555, (1.0, 0.0, 0.5)), 0.001, 0.18), at, 0.25 * hard)
    return [edges(out)]


def _whistle(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    out = silence(1.9)
    mix(out, whistle(stadium, 0.42), 0.0)
    mix(out, whistle(stadium, 1.15), 0.55)
    return [out]


def _ball(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    out = silence(0.4)
    mix(out, thud(rng, 150, 0.16), 0.0, 1.0)
    mix(out, stadium.get("ball_catch"), 0.0, 2.5)
    return [edges(out)]


def _bleep(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    return [edges(tone(0.36, 1000, 1000, (1.0,)), 0.006)]


def _play_noise(stadium: Stadium, rng: random.Random) -> list[list[float]]:
    """A loop while the play runs: many feet, pads, efforts. Two different sides."""
    seconds, sides = 4.4, []
    for _ in range(2):
        out = silence(seconds)
        for _runner in range(5):
            at, stride = rng.uniform(0, 0.2), rng.uniform(0.125, 0.17)
            stride = seconds / round(seconds / stride)     # a whole number of steps, so the loop has no stumble
            while at < seconds:
                mix(out, thud(rng, rng.uniform(70, 110), 0.09), at, rng.uniform(0.25, 0.5), wrap=True)
                at += stride
        for _hit in range(16):
            mix(out, pads(rng), rng.uniform(0, seconds), rng.uniform(0.25, 0.8), wrap=True)
        for _effort in range(6):
            mix(out, grunt(rng), rng.uniform(0, seconds), rng.uniform(0.6, 1.3), wrap=True)
        sides.append(out)
    return sides


def _toy(make):
    def wrapped(stadium: Stadium, rng: random.Random) -> list[list[float]]:
        return [edges(make(rng, TOY_RATE), 0.002, TOY_RATE)]
    return wrapped


def _pop(rng, rate):
    return fade(tone(0.13, 900, 180, (1.0, 0.3), rate), 0.001, 0.11, rate)


def _shaker(rng, rate):
    out = silence(0.19, rate)
    for at in (0.0, 0.09):
        mix(out, fade(band(noise(0.09, rng, rate), 2500, 4900, rate), 0.012, 0.08, rate), at, 1.0, rate=rate)
    return out


def _party_horn(rng, rate):
    n = 0.55
    reed = tone(n, 330, 470, tuple(1.0 / k for k in range(1, 11)), rate, vibrato=0.02)
    return [s * min(1.0, i / 300) * min(1.0, (len(reed) - i) / 700) for i, s in enumerate(band(reed, 350, 2400, rate))]


def _cowbell(rng, rate):
    a, b = tone(0.34, 587, 587, (1.0, 0.0, 0.4), rate), tone(0.34, 845, 845, (1.0, 0.0, 0.3), rate)
    return fade([x + y for x, y in zip(a, b)], 0.001, 0.3, rate)


def _slide(rng, rate):
    return fade(tone(0.26, 600, 1700, (1.0, 0.12), rate), 0.015, 0.7, rate)


def _clap(rng, rate):
    out = silence(0.2, rate)
    for at in (0.0, 0.011, 0.024):
        mix(out, fade(band(noise(0.15, rng, rate), 700, 2600, rate), 0.001, 0.13, rate), at, 1.0, rate=rate)
    return out


def _woodblock(rng, rate):
    return fade(tone(0.12, 1050, 1000, (1.0, 0.0, 0.45), rate), 0.001, 0.08, rate)


def _bell(rng, rate):
    a, b = tone(0.3, 1318, 1318, (1.0, 0.35), rate), tone(0.3, 1975, 1975, (1.0,), rate)
    return fade([x + 0.6 * y for x, y in zip(a, b)], 0.001, 0.32, rate)


def _boing(rng, rate):
    n = int(0.3 * rate)
    phase, out = 0.0, []
    for i in range(n):
        phase += 2.0 * math.pi * (210 + 120 * math.sin(2.0 * math.pi * 13 * i / rate) * (1.0 - i / n)) / rate
        out.append(math.sin(phase) + 0.5 * math.sin(2 * phase) + 0.25 * math.sin(3 * phase))
    return fade(out, 0.002, 0.4, rate)


def _honk(rng, rate):
    a, b = tone(0.22, 415, 405, BRASS, rate), tone(0.22, 523, 512, BRASS, rate)
    n = len(a)
    return [(x + y) * min(1.0, i / 120) * min(1.0, (n - i) / 500) for i, (x, y) in enumerate(zip(a, b))]


MAKERS = {0: _intro, 1: _crowd_bed(5.0, 0.0), 2: _crowd_bed(4.0, 0.8), 3: _hike, 4: _tackle(4, 5), 5: _tackle(5, 2), 6: _tackle(6, 1), 7: _kick,
          8: _far_horn, 9: _far_claps, 10: _far_drum, 11: _whistle, 12: _ball, 13: _bleep, 14: _play_noise,
          15: _toy(_pop), 16: _toy(_shaker), 17: _toy(_party_horn), 18: _toy(_cowbell), 19: _toy(_slide), 20: _toy(_clap), 21: _toy(_woodblock),
          22: _toy(_bell), 23: _toy(_boing), 24: _toy(_honk), 25: _super_bowl}


def make(number: int, stadium: Stadium) -> Sampled:
    """The project's own foot<number>. The random numbers have the event's number as their seed: the same sound every time."""
    rate = TOY_RATE if 15 <= number <= 24 else RATE
    return pack(MAKERS[number](stadium, random.Random(4000 + number)), LEVELS[number], rate)


def make_all(folder: str, stadium_folder: str | None = None) -> list[str]:
    """foot0.wav to foot25.wav in `folder` (made if needed); the paths."""
    if stadium_folder is None:
        from ..data import paths
        stadium_folder = os.path.join(paths.program_dir(), "assets", "sounds_nx")
    stadium = Stadium(stadium_folder)
    os.makedirs(folder, exist_ok=True)
    written = []
    for number in FREE_IDS:
        path = os.path.join(folder, "foot%d.wav" % number)
        write_wav(path, make(number, stadium))
        written.append(path)
    return written


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m nfl4.audio.freesounds FOLDER")
    print("%d sounds written to %s" % (len(make_all(sys.argv[1])), sys.argv[1]))
