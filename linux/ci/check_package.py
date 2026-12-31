"""Part of the package's build (package.nix): is every part there, and does every sound event have a sound? This is inspired by Jim Kitchen.

    python check_package.py free|original        with the installed program on PYTHONPATH
"""
import os
import sys

from nfl4.audio.ids import SOUND_IDS
from nfl4.audio.library import SoundLibrary
from nfl4.audio.wavdata import load_sound_file
from nfl4.data import paths
from nfl4.extras import stadium
from nfl4.game.names import load_surnames

import audioop  # noqa: F401
import pygame
import speechd  # noqa: F401
import xdg.BaseDirectory  # noqa: F401  (speechd imports it when it connects)


def main(kind: str) -> None:
    assets = os.path.join(paths.program_dir(), "assets")
    library = SoundLibrary()
    seen = {}
    for sound_id in SOUND_IDS:
        pick = library.pick(sound_id)
        assert pick.sound is not None, sound_id + " has no sound"
        assert pick.source == ("generated" if sound_id == "beep_exit" else kind), "%s comes from %s" % (sound_id, pick.source)
        assert any(pick.sound.samples()), sound_id + " is silent"
        same = seen.setdefault(pick.sound.pcm, sound_id)
        assert same == sound_id, "%s and %s are the same sound" % (same, sound_id)
    assert library.check_all() == [], library.problems()
    assert os.path.isdir(os.path.join(assets, "sounds")) == (kind == "original")
    assert os.path.isdir(os.path.join(assets, "sounds_free")) == (kind == "free")
    stadium_files = [name for name in os.listdir(stadium.shipped_folder()) if name.endswith(".wav")]
    assert len(stadium_files) == 18
    for name in stadium_files:
        load_sound_file(os.path.join(stadium.shipped_folder(), name))
    assert len(load_surnames()) > 1000
    print("%d sound events, all with a sound (%s); %d stadium sounds; pygame %s" % (len(seen), kind, len(stadium_files), pygame.ver))


main(sys.argv[1])
