"""The project's own sounds for the original's 26 events (audio/freesounds.py), and a copy of the game without the original files.
This is inspired by Jim Kitchen."""
import os

import pytest

from nfl4.audio import freesounds
from nfl4.audio.ids import FOOT_COUNT, foot_id
from nfl4.audio.library import FREE_FOLDER, SoundLibrary
from nfl4.audio.wavdata import load_sound_file
from nfl4.data import paths
from nfl4.game import extra_texts, sounds


@pytest.fixture(scope="module")
def free(tmp_path_factory):
    assets = tmp_path_factory.mktemp("assets")
    freesounds.make_all(str(assets / FREE_FOLDER))
    return assets


def library(assets, tmp_path):
    return SoundLibrary(shipped_dir=str(assets / "sounds"), player_dir=str(tmp_path / "mine"))


def test_every_event_has_a_sound_of_its_own(free, tmp_path):
    found = library(free, tmp_path)
    assert found.check_all() == [] and found.free_sounds and found.shipped_source == "free"
    seen = set()
    for number in range(FOOT_COUNT):
        pick = found.pick(foot_id(number))
        assert pick.source == "free" and max(map(abs, pick.sound.samples())) > 1500, number
        seen.add(pick.sound.pcm)
    assert len(seen) == FOOT_COUNT


def test_none_of_them_is_an_original(free):
    folder = os.path.join(paths.program_dir(), "assets", "sounds")
    if not os.path.isdir(folder):
        pytest.skip("no original files here")
    originals = {load_sound_file(os.path.join(folder, name)).pcm for name in os.listdir(folder) if name.lower().endswith(".wav")}
    ours = {load_sound_file(str(free / FREE_FOLDER / name)).pcm for name in os.listdir(free / FREE_FOLDER)}
    assert len(ours) == FOOT_COUNT and not ours & originals


def test_they_are_the_same_every_time(free, tmp_path):
    stadium = freesounds.Stadium(os.path.join(paths.program_dir(), "assets", "sounds_nx"))
    for number in (3, 14, 20):
        again = freesounds.make(number, stadium)
        assert again.pcm == load_sound_file(str(free / FREE_FOLDER / ("foot%d.wav" % number))).pcm


def test_the_whistle_of_a_tackle_begins_where_the_nfl_rules_cut_the_sound(free, tmp_path):
    """With the N. F. L. rules the hit is played up to HIT_ENDS and the one whistle follows; Classic plays all of it, whistle and all."""
    found = library(free, tmp_path)
    assert set(freesounds.WHISTLE_AT) == {4, 5, 6} and len(sounds.HIT_ENDS) == 3
    for (number, begins), cut in zip(sorted(freesounds.WHISTLE_AT.items()), (sounds.HIT_ENDS[key] for key in sorted(sounds.HIT_ENDS))):
        assert 0.0 < begins - cut < 0.08
        sound = found.pick(foot_id(number)).sound
        samples = sound.samples()
        before = samples[int((begins - 0.03) * sound.rate):int(begins * sound.rate)]
        after = samples[int((begins + 0.1) * sound.rate):int((begins + 0.5) * sound.rate)]
        assert max(map(abs, before)) < 400 < 5000 < max(map(abs, after))


def test_the_loops_have_no_seam(free, tmp_path):
    found = library(free, tmp_path)
    for number in (1, 2, 14):
        samples, channels = found.pick(foot_id(number)).sound.samples(), 2
        for side in range(channels):
            one = samples[side::channels]
            steps = [abs(b - a) for a, b in zip(one, one[1:])]
            assert abs(one[0] - one[-1]) <= max(steps)


def test_a_copy_with_the_original_files_uses_them(tmp_path, free):
    found = SoundLibrary(player_dir=str(tmp_path / "mine"))
    if not os.path.isdir(os.path.join(paths.program_dir(), "assets", "sounds")):
        pytest.skip("no original files here")
    assert not found.free_sounds and found.shipped_source == "original" and found.pick(foot_id(0)).source == "original"


def test_the_players_own_file_comes_first(free, tmp_path):
    import shutil
    (tmp_path / "mine").mkdir()
    shutil.copy(free / FREE_FOLDER / "foot7.wav", tmp_path / "mine" / "foot11.wav")
    assert library(free, tmp_path).pick(foot_id(11)).source == "player"


def test_the_game_says_which_sounds_it_has():
    assert any(extra_texts.ORIGINAL_SOUNDS_LINE in line for line in extra_texts.ABOUT_LINES)
    assert "own" in extra_texts.pool_played(1, 3, "free") and "original" in extra_texts.pool_played(1, 3, "original")
