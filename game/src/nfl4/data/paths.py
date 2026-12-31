"""Where NFL Football 4 keeps per-user files and finds its own files. This is inspired by Jim Kitchen.

Portability seam (playbook 7.2, 9.3): only this module knows Windows folder names, and Linux's (the XDG Base Directory folders):
settings.txt in $XDG_CONFIG_HOME/nfl-football-4 (~/.config), the saved games, the franchise, the player's sounds and customization files in
$XDG_DATA_HOME/nfl-football-4 (~/.local/share), the logs in $XDG_STATE_HOME/nfl-football-4/logs (~/.local/state).
Per-user data: %APPDATA%\\Kitchensinc Revival\\NFL Football 4 (settings, the season files, saved game, the player's
sounds and customization files, logs). GAP_REGISTER G-F8 and D-024 item 3: the original kept its files in
Documents\\kitchensinc, shared with Jim Kitchen's other programs; the game never reads or writes that folder.
Program folder: the folder of nfl4.exe in a build, game/ when run from source.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys

VENDOR_FOLDER = "Kitchensinc Revival"
GAME_FOLDER = "NFL Football 4"
LINUX_FOLDER = "nfl-football-4"
# how a spoken notice names the folders of settings.txt and of the player's files
if os.name == "nt":
    SPOKEN_SETTINGS_FOLDER = "the NFL Football 4 folder inside Kitchensinc Revival in your AppData Roaming folder"
    SPOKEN_DATA_FOLDER = "the NFL Football 4 folder of Kitchensinc Revival in your AppData Roaming folder"
else:
    SPOKEN_SETTINGS_FOLDER = "the NFL Football 4 folder, named nfl-football-4, inside dot config in your home folder"
    SPOKEN_DATA_FOLDER = "the NFL Football 4 folder, named nfl-football-4, inside dot local, share, in your home folder"


def _xdg(variable: str, *default: str) -> str:
    """A folder of the XDG Base Directory specification; a relative value counts as not set, as the specification says."""
    base = os.environ.get(variable, "")
    if not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), *default)
    return os.path.join(base, LINUX_FOLDER)


def user_data_dir() -> str:
    """Per-user data folder. NFL4_DATA_DIR overrides it (tests, portable use)."""
    override = os.environ.get("NFL4_DATA_DIR")
    if override:
        return override
    if os.name != "nt":
        return _xdg("XDG_DATA_HOME", ".local", "share")
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(base, VENDOR_FOLDER, GAME_FOLDER)


def settings_dir() -> str:
    """The folder of settings.txt: the data folder; on Linux the configuration folder."""
    if os.name == "nt" or os.environ.get("NFL4_DATA_DIR"):
        return user_data_dir()
    return _xdg("XDG_CONFIG_HOME", ".config")


def log_dir() -> str:
    if os.name == "nt" or os.environ.get("NFL4_DATA_DIR"):
        return os.path.join(user_data_dir(), "logs")
    return os.path.join(_xdg("XDG_STATE_HOME", ".local", "state"), "logs")


def customize_dir() -> str:
    """The player's customization files (teams.txt, divisions.txt, surnames.txt, footplay.txt, the extras' files and
    the sounds subfolder for the player's own sounds; D-032 item 11, D-035). Made, read and healed by data/customize.py
    (S7.7), except footplay.txt, which data/files/store.py keeps (S7.5)."""
    return os.path.join(user_data_dir(), "customize")


def commercials_dir() -> str:
    """The player's own commercial files (owner rule 0.14, playbook 7.7.1; game/commercials.py). The game ships none."""
    return os.path.join(user_data_dir(), "commercials")


def export_dir() -> str:
    """Where the Sounds menu saves generated sounds as wav files (playbook 7.7)."""
    return os.path.join(user_data_dir(), "exported sounds")


def open_folder(path: str) -> bool:
    """Show a folder in Windows Explorer, or in the desktop's file manager on Linux (portability seam)."""
    try:
        os.makedirs(path, exist_ok=True)
        if os.name == "nt":
            os.startfile(path)   # noqa: S606 (Windows only, a folder the program itself made)
        else:
            subprocess.Popen(["xdg-open", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        return True
    except OSError as exc:
        logging.getLogger("nfl4.data").warning("the folder %s could not be opened: %s", path, exc)
        return False


def program_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
