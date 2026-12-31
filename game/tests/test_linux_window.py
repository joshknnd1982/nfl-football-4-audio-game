"""The game window on Linux (ui/sdl_window.py) on SDL's dummy video driver: no window appears and no keyboard is taken. This is inspired by Jim Kitchen.

The same window in a real X server, with a window manager and screen readers, is tested by linux/ci/play.py and linux/ci/screen_reader.py.
"""
import threading
import time

import pytest

from nfl4.data import debuglog
from nfl4.game.keys import KeyInput
from nfl4.game.texts import CAPTION
from nfl4.ui import sdl_window
from nfl4.ui.keynames import key_name

pygame = pytest.importorskip("pygame")


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_VIDEO_DRIVER", "dummy")
    monkeypatch.setattr(sdl_window, "FRONT_WAIT", 0.1)
    pygame.display.quit()
    pygame.display.init()
    if pygame.display.get_driver() != "dummy":
        pygame.display.quit()
        pytest.skip("SDL did not take its dummy video driver")
    made = []

    def build(**calls):
        got = []
        window = sdl_window.GameWindow(calls.get("on_key", lambda code: got.append(code)), calls.get("on_close", lambda: got.append("closed")),
                                       on_char=calls.get("on_char", lambda char: got.append(char)))
        made.append(window)
        return window, got
    yield build
    for window in made:
        window.destroy()


def press(key, scancode=0, mod=0, text=""):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, scancode=scancode, mod=mod, unicode=text))
    if text:
        pygame.event.post(pygame.event.Event(pygame.TEXTINPUT, text=text))


def test_the_window_has_the_title_and_the_name_of_the_desktop_file(make):
    import os
    window, _ = make()
    assert window.title == CAPTION and CAPTION.strip()
    assert {os.environ[name] for name in ("SDL_VIDEO_X11_WMCLASS", "SDL_VIDEO_WAYLAND_WMCLASS", "SDL_APP_ID")} == {"nfl-football-4"}
    window.destroy()
    assert window.title == "" and window.in_front() is False


def test_a_key_comes_before_its_character_and_the_window_closes_in_order(make):
    window, got = make()
    press(pygame.K_a, text="a")
    press(pygame.K_RETURN)
    press(pygame.K_1, mod=pygame.KMOD_LSHIFT, text="!")
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    window.run()
    assert got == [65, "a", 13, 49, "!", "closed"]


def test_every_key_the_game_uses(make):
    window, _ = make()
    k = pygame
    wanted = {k.K_UP: 38, k.K_DOWN: 40, k.K_LEFT: 37, k.K_RIGHT: 39, k.K_HOME: 36, k.K_END: 35, k.K_PAGEUP: 33, k.K_PAGEDOWN: 34, k.K_RETURN: 13,
              k.K_ESCAPE: 27, k.K_SPACE: 32, k.K_BACKSPACE: 8, k.K_TAB: 9, k.K_DELETE: 46, k.K_LALT: 18, k.K_RALT: 18, k.K_LCTRL: 17,
              k.K_LSHIFT: 16, k.K_KP_ENTER: 13, k.K_KP_PLUS: 107, k.K_LEFTBRACKET: 219, k.K_RIGHTBRACKET: 221, k.K_SEMICOLON: 186, k.K_QUOTE: 222}
    wanted.update({getattr(k, "K_F%d" % n): 111 + n for n in range(1, 13)})
    wanted.update({getattr(k, "K_" + chr(97 + n)): 65 + n for n in range(26)})
    wanted.update({getattr(k, "K_%d" % n): 48 + n for n in range(10)})
    assert {key: window.code_of(key, 0, False) for key in wanted} == wanted
    assert [code for code in wanted.values() if key_name(code).startswith("vk")] == [107]        # the keypad's plus, which the game does not use


def test_the_keypad_follows_num_lock(make):
    window, _ = make()
    k = pygame
    assert [window.code_of(getattr(k, "K_KP%d" % n), 0, True) for n in range(10)] == list(range(96, 106))
    assert [window.code_of(getattr(k, "K_KP%d" % n), 0, False) for n in (8, 2, 4, 6, 7, 1, 9, 3, 0)] == [38, 40, 37, 39, 36, 35, 33, 34, 45]


def test_other_keyboard_layouts(make):
    """The letter of the layout counts; a key whose sign the game does not know goes by its place (the digits of a French keyboard)."""
    window, _ = make()
    assert window.code_of(pygame.K_a, pygame.KSCAN_Q, False) == 65
    assert window.code_of(ord("&"), pygame.KSCAN_1, False) == 49
    assert window.code_of(0xE0, pygame.KSCAN_0, False) == 48
    assert window.code_of(0x44F, pygame.KSCAN_Z, False) == 90                # a Russian layout


def test_volume_and_unknown_keys_belong_to_the_desktop(make):
    window, got = make()
    for key in (0x40000080, 0x40000081, 0x4000007F, 0x40000105):             # volume up, volume down, mute, play or pause
        press(key, scancode=key & 0x1FF)
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    window.run()
    assert got == ["closed"]


def test_typed_text_letter_by_letter_and_no_control_characters(make):
    window, got = make()
    for text in ("José", "\r", "\x7f"):
        pygame.event.post(pygame.event.Event(pygame.TEXTINPUT, text=text))
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    window.run()
    assert got == ["J", "o", "s", "é", "closed"]


def test_close_from_another_thread_ends_the_loop(make):
    window, got = make()
    threading.Timer(0.1, window.close).start()
    began = time.monotonic()
    window.run()
    assert got == ["closed"] and time.monotonic() - began < 3.0
    window.close()                                                           # again, after the end: harmless


def test_an_error_in_a_key_does_not_end_the_window(make):
    seen = []

    def bad(code):
        seen.append(code)
        if len(seen) == 1:
            raise RuntimeError("one bad key")
    window, _ = make(on_key=bad)
    press(pygame.K_a)
    press(pygame.K_b)
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    window.run()
    assert seen == [65, 66]


def test_the_keys_reach_the_games_own_key_input(make):
    keys = KeyInput()
    window, _ = make(on_key=keys.post, on_char=keys.post_char, on_close=lambda: None)
    press(pygame.K_DOWN)
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    window.run()
    keys.pump()
    assert keys.code_text == "40"


def test_what_is_typed_is_never_in_the_log(make, monkeypatch):
    lines = []
    monkeypatch.setattr(debuglog, "event", lambda *args, **values: lines.append((args, values)))
    monkeypatch.setattr(debuglog, "typing_now", lambda: True)
    window, _ = make()
    press(pygame.K_s, text="s")
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    window.run()
    keys = [values for args, values in lines if args[:1] == ("key",)]
    assert keys and all(values.get("typed") and "vk" not in values and "name" not in values for values in keys)


def test_no_desktop_session_is_told_plainly(monkeypatch):
    monkeypatch.setattr(pygame.display, "set_mode", lambda *a, **k: (_ for _ in ()).throw(pygame.error("No available video device")))
    monkeypatch.setattr(pygame.display, "init", lambda: None)
    monkeypatch.setattr(pygame.display, "set_caption", lambda title: None)
    with pytest.raises(sdl_window.NoDisplay, match="needs a desktop session"):
        sdl_window.GameWindow(lambda code: None, lambda: None)
