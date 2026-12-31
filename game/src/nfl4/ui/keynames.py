"""The names of the key codes in the debug log. This is inspired by Jim Kitchen.

The codes are Windows virtual-key codes on every system (game/keys.py)."""
from __future__ import annotations

KEY_NAMES = {8: "Backspace", 9: "Tab", 13: "Enter", 16: "Shift", 17: "Ctrl", 18: "Alt", 19: "Pause", 20: "CapsLock", 27: "Escape",
             32: "Space", 33: "PageUp", 34: "PageDown", 35: "End", 36: "Home", 37: "Left", 38: "Up", 39: "Right", 40: "Down",
             44: "PrintScreen", 45: "Insert", 46: "Delete", 91: "LeftWindows", 92: "RightWindows", 93: "Menu", 144: "NumLock",
             145: "ScrollLock", 186: "Semicolon", 187: "Equals", 188: "Comma", 189: "Minus", 190: "Period", 191: "Slash",
             192: "Backquote", 219: "OpenBracket", 220: "Backslash", 221: "CloseBracket", 222: "Quote",
             # the keys Windows keeps (WINDOWS_KEYS, D-205): named, so a log says "VolumeUp", not "vk175" (B-W43)
             166: "BrowserBack", 167: "BrowserForward", 168: "BrowserRefresh", 169: "BrowserStop", 170: "BrowserSearch",
             171: "BrowserFavorites", 172: "BrowserHome", 173: "VolumeMute", 174: "VolumeDown", 175: "VolumeUp", 176: "MediaNext",
             177: "MediaPrevious", 178: "MediaStop", 179: "MediaPlayPause", 180: "LaunchMail", 181: "LaunchMedia", 182: "LaunchApp1",
             183: "LaunchApp2"}


def key_name(vk: int) -> str:
    if 48 <= vk <= 57 or 65 <= vk <= 90:
        return chr(vk)
    if 96 <= vk <= 105:
        return "Numpad%d" % (vk - 96)
    if 112 <= vk <= 135:
        return "F%d" % (vk - 111)
    return KEY_NAMES.get(vk, "vk%d" % vk)
