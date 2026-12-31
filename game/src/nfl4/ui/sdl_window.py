"""The game window on Linux: SDL's, through pygame, with no controls, only a caption. This is inspired by Jim Kitchen.

The same small interface as the Windows window (ui/window.py): `on_key(code)` with the virtual-key code the game knows (game/keys.py), right
after it `on_char(char)` when the key typed something, `on_close()` when the window is closed, show, run, close, destroy and message_box.

It is a real window of the desktop: it has a title, it takes the keyboard focus, and the window manager and the screen readers know it by its
name (WM_CLASS "nfl-football-4", the name of the .desktop file). A screen reader says its title when it comes to the front. SDL draws no
controls and tells the screen reader nothing else, and the game speaks for itself.

Keys. SDL gets every key the X server or the compositor gives the window. A screen reader keeps only its own commands (its Insert or Caps Lock
key, and the keys pressed with it), so the arrows, Enter, Escape, the letters and digits and F1 to F12 come through. What this module turns
into the game's codes is the key as the keyboard layout names it (the letter A is A on a French keyboard too), as Windows does; a key the
layout gives another sign (the digits of a French keyboard) goes by its place. The volume and media keys belong to the desktop (D-205).
"""
from __future__ import annotations

import logging
import os
import sys
import time

from ..data import debuglog
from ..game.keys import WINDOWS_KEYS
from ..game.texts import CAPTION
from .keynames import key_name

log = logging.getLogger(__name__)

APP_ID = "nfl-football-4"
SIZE = (420, 160)
REPEAT_DELAY, REPEAT_EVERY = 500, 33          # milliseconds: a held key, as Windows repeats it
FRONT_WAIT = 2.0                              # seconds show() waits for the window manager to give the window the keyboard
CTRL, SHIFT, ALT = 17, 16, 18

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# a plain picture is enough: for a faster one SDL closes the first window and opens a second, and a screen reader may say the title twice
os.environ.setdefault("SDL_FRAMEBUFFER_ACCELERATION", "0")
for _name in ("SDL_VIDEO_X11_WMCLASS", "SDL_VIDEO_WAYLAND_WMCLASS", "SDL_APP_ID"):       # SDL 2's names and SDL 3's
    os.environ.setdefault(_name, APP_ID)


class NoDisplay(Exception):
    """There is no desktop session to open a window in."""


def _key_tables(pygame) -> tuple[dict[int, int], dict[int, int]]:
    """(SDL key -> code, SDL scancode -> code). The second is for keys whose sign is not in the first."""
    k = pygame
    keys = {k.K_BACKSPACE: 8, k.K_TAB: 9, k.K_RETURN: 13, k.K_KP_ENTER: 13, k.K_LSHIFT: SHIFT, k.K_RSHIFT: SHIFT, k.K_LCTRL: CTRL, k.K_RCTRL: CTRL,
            k.K_LALT: ALT, k.K_RALT: ALT, k.K_PAUSE: 19, k.K_CAPSLOCK: 20, k.K_ESCAPE: 27, k.K_SPACE: 32, k.K_PAGEUP: 33, k.K_PAGEDOWN: 34,
            k.K_END: 35, k.K_HOME: 36, k.K_LEFT: 37, k.K_UP: 38, k.K_RIGHT: 39, k.K_DOWN: 40, k.K_PRINTSCREEN: 44, k.K_INSERT: 45,
            k.K_DELETE: 46, k.K_LGUI: 91, k.K_RGUI: 92, k.K_MENU: 93, k.K_KP_MULTIPLY: 106, k.K_KP_PLUS: 107, k.K_KP_MINUS: 109,
            k.K_KP_DIVIDE: 111, k.K_NUMLOCKCLEAR: 144, k.K_SCROLLLOCK: 145, k.K_SEMICOLON: 186, k.K_EQUALS: 187, k.K_COMMA: 188,
            k.K_MINUS: 189, k.K_PERIOD: 190, k.K_SLASH: 191, k.K_BACKQUOTE: 192, k.K_LEFTBRACKET: 219, k.K_BACKSLASH: 220,
            k.K_RIGHTBRACKET: 221, k.K_QUOTE: 222}
    keys.update({k.K_a + n: 65 + n for n in range(26)})
    keys.update({k.K_0 + n: 48 + n for n in range(10)})
    keys.update({getattr(k, "K_F%d" % n): 111 + n for n in range(1, 16)})
    places = {k.KSCAN_LEFTBRACKET: 219, k.KSCAN_RIGHTBRACKET: 221, k.KSCAN_SEMICOLON: 186, k.KSCAN_APOSTROPHE: 222, k.KSCAN_COMMA: 188,
              k.KSCAN_PERIOD: 190, k.KSCAN_SLASH: 191, k.KSCAN_MINUS: 189, k.KSCAN_EQUALS: 187, k.KSCAN_BACKSLASH: 220, k.KSCAN_GRAVE: 192}
    places.update({getattr(k, "KSCAN_%d" % n): 48 + n for n in range(10)})
    places.update({getattr(k, "KSCAN_%s" % chr(65 + n)): 65 + n for n in range(26)})
    return keys, places


def _keypad(pygame, numlock: bool) -> dict[int, int]:
    """The keypad: digits with Num Lock, the arrows and Home to Page Down without it, as Windows gives them."""
    k = pygame
    pads = [k.K_KP0, k.K_KP1, k.K_KP2, k.K_KP3, k.K_KP4, k.K_KP5, k.K_KP6, k.K_KP7, k.K_KP8, k.K_KP9]
    if numlock:
        return {**{pad: 96 + n for n, pad in enumerate(pads)}, k.K_KP_PERIOD: 110}
    return {**dict(zip(pads, (45, 35, 40, 34, 37, 12, 39, 36, 38, 33))), k.K_KP_PERIOD: 46}


class GameWindow:
    def __init__(self, on_key, on_close, on_char=None, title: str = CAPTION):
        import pygame
        self._pygame = pygame
        self._on_key = on_key
        self._on_close = on_close
        self._on_char = on_char
        self._closing = False            # close() was called: seen by the loop even if its event is lost
        self._open = False
        try:
            pygame.display.init()
            pygame.display.set_caption(title)
            pygame.display.set_mode(SIZE)
        except pygame.error as exc:
            raise NoDisplay("NFL Football 4 needs a desktop session to open its window: %s" % exc) from exc
        self._open = True
        self._keys, self._places = _key_tables(pygame)
        self._pads = {lock: _keypad(pygame, lock) for lock in (False, True)}
        pygame.event.set_blocked([pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL])
        pygame.key.set_repeat(REPEAT_DELAY, REPEAT_EVERY)
        pygame.key.start_text_input()
        pygame.display.flip()

    # ----- what the program uses -----

    @property
    def title(self) -> str:
        return self._pygame.display.get_caption()[0] if self._open else ""

    def in_front(self) -> bool:
        return self._open and bool(self._pygame.key.get_focused())

    def show(self) -> bool:
        """The window is shown when it is made; here it waits until the window manager has given it the keyboard, and asks once for it."""
        until = time.monotonic() + FRONT_WAIT
        asked = False
        while not self.in_front():
            self._pygame.event.pump()
            left = until - time.monotonic()
            if left <= 0:
                return False
            if not asked and left < FRONT_WAIT / 2:
                asked = True
                try:
                    self._pygame.Window.from_display_module().focus()
                except Exception as exc:
                    log.debug("the window could not ask for the keyboard: %s", exc)
            time.sleep(0.01)
        return True

    def run(self) -> None:
        """The event loop; returns when the window has been destroyed."""
        pygame = self._pygame
        while self._open:
            event = pygame.event.wait(250)              # the end of the wait lets Python handle signals, and sees _closing
            try:
                if event.type == pygame.KEYDOWN:
                    self._key(event)
                elif event.type == pygame.TEXTINPUT:
                    self._text(event.text)
                elif event.type in (pygame.WINDOWEXPOSED, pygame.WINDOWSIZECHANGED):
                    pygame.display.flip()
                elif event.type in (pygame.QUIT, pygame.WINDOWCLOSE) or self._closing:
                    self._close()
            except Exception:                           # one bad event never ends the window
                log.exception("window event %s failed", event)

    def _close(self) -> None:
        if not self._open:
            return
        debuglog.event("app", "window_close", logging.INFO)
        try:
            self._on_close()
        finally:
            self.destroy()

    def _key(self, event) -> None:
        code = self.code_of(event.key, event.scancode, bool(event.mod & self._pygame.KMOD_NUM))
        if not code:
            debuglog.event("key", "ignored", sdl_key=event.key, scancode=event.scancode, why="not a key of the game",
                           ctx=debuglog.current_context())
            return
        self._log_key(code, event.mod)
        if code in WINDOWS_KEYS:
            return
        self._on_key(code)

    def code_of(self, key: int, scancode: int, numlock: bool) -> int:
        """The game's code of an SDL key; 0 for a key the game does not know (the volume and media keys among them)."""
        return self._pads[numlock].get(key) or self._keys.get(key) or self._places.get(scancode, 0)

    def _text(self, text: str) -> None:
        if self._on_char is None:
            return
        for char in text:
            if ord(char) >= 32 and ord(char) != 127:
                try:
                    self._on_char(char)
                except Exception:
                    log.exception("character handler failed")

    def _log_key(self, code: int, mod: int) -> None:
        """As ui/window.log_key: while the player types text only `typed` is written, never the key (playbook 7.11, privacy)."""
        if debuglog.typing_now():
            debuglog.event("key", "down", typed=True, ctx=debuglog.current_context())
            return
        held = "".join(name for name, bits, own in (("Ctrl+", self._pygame.KMOD_CTRL, CTRL), ("Shift+", self._pygame.KMOD_SHIFT, SHIFT),
                                                    ("Alt+", self._pygame.KMOD_ALT, ALT)) if mod & bits and code != own)
        debuglog.event("key", "down", vk=code, name=held + key_name(code), ctx=debuglog.current_context())

    def close(self) -> None:
        """Ask the window to close, from any thread (the game thread calls it when the game ends)."""
        self._closing = True
        try:
            self._pygame.event.post(self._pygame.event.Event(self._pygame.QUIT))
        except self._pygame.error as exc:               # already closed, or the queue is full: the loop sees _closing
            log.debug("the close event could not be posted: %s", exc)

    def destroy(self) -> None:
        if self._open:
            self._open = False
            self._pygame.display.quit()

    def message_box(self, text: str, title: str) -> None:
        """A plain box with OK, used only when nothing can speak. SDL shows it with zenity, which screen readers read (the Nix package brings it);
        without zenity it draws a box of its own that tells them nothing but its title, so the title says it all. The text also goes to the
        terminal."""
        print("%s: %s" % (title, text), file=sys.stderr)
        try:
            self._pygame.display.message_box("%s: %s" % (title, " ".join(text.split())), text, "warn")
        except Exception as exc:
            log.warning("the message box could not be shown: %s", exc)
