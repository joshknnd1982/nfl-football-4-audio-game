"""Folders, downloads and the system report on Linux. This is inspired by Jim Kitchen."""
import os
import stat
import sys
import time

import pytest

from nfl4.data import debuglog, paths, web

linux = pytest.mark.skipif(sys.platform == "win32", reason="Linux only")


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("NFL4_DATA_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "NFL4_LOG", "NFL4_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


@linux
def test_the_folders_of_the_xdg_specification(home, monkeypatch):
    assert paths.settings_dir() == str(home / ".config" / "nfl-football-4")
    assert paths.user_data_dir() == str(home / ".local" / "share" / "nfl-football-4")
    assert paths.log_dir() == str(home / ".local" / "state" / "nfl-football-4" / "logs")
    for name in ("CONFIG_HOME", "DATA_HOME", "STATE_HOME"):
        monkeypatch.setenv("XDG_" + name, str(home / name))
    assert paths.settings_dir() == str(home / "CONFIG_HOME" / "nfl-football-4")
    assert paths.customize_dir().startswith(str(home / "DATA_HOME" / "nfl-football-4"))
    assert paths.log_dir() == str(home / "STATE_HOME" / "nfl-football-4" / "logs")
    monkeypatch.setenv("XDG_DATA_HOME", "not/absolute")                       # the specification: ignored
    assert paths.user_data_dir() == str(home / ".local" / "share" / "nfl-football-4")


def test_one_folder_for_everything_when_the_player_names_it(tmp_path, monkeypatch):
    monkeypatch.setenv("NFL4_DATA_DIR", str(tmp_path))
    assert paths.settings_dir() == paths.user_data_dir() == str(tmp_path)
    assert paths.log_dir() == os.path.join(str(tmp_path), "logs")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_keeps_its_one_folder(monkeypatch):
    monkeypatch.delenv("NFL4_DATA_DIR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", r"C:\elsewhere")
    assert paths.settings_dir() == paths.user_data_dir() and paths.user_data_dir().endswith(os.path.join("Kitchensinc Revival", "NFL Football 4"))


@linux
def test_settings_and_their_notes_are_linux_ones(home):
    from nfl4.data.settingsfile import SettingsStore
    store = SettingsStore()
    store.load()
    store.save()
    file = home / ".config" / "nfl-football-4" / "settings.txt"
    text = file.read_text(encoding="utf-8")
    assert "Speech Dispatcher" in text and "Notepad" not in text
    assert not (home / ".local" / "share" / "nfl-football-4" / "settings.txt").exists()


@linux
def test_a_folder_opens_in_the_file_manager(tmp_path, monkeypatch):
    program = tmp_path / "bin" / "xdg-open"
    program.parent.mkdir()
    program.write_text('#!/bin/sh\necho "$1" > "%s"\n' % (tmp_path / "opened"))
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", "%s:%s" % (program.parent, os.environ["PATH"]))
    folder = tmp_path / "my files"
    paths.open_folder(str(folder))
    until = time.monotonic() + 5
    while time.monotonic() < until and not (tmp_path / "opened").exists():
        time.sleep(0.02)
    time.sleep(0.05)
    assert (tmp_path / "opened").read_text().strip() == str(folder) and folder.is_dir()


# ----- downloads -----

class Opened:
    """What urllib gives: an answer, or an error, or a redirect."""

    def __init__(self, monkeypatch, result):
        import urllib.request
        self.asked = []

        class Opener:
            def open(_self, request, timeout):
                self.asked.append((request.full_url, dict(request.headers), timeout))
                if isinstance(result, Exception):
                    raise result
                return result
        monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: Opener())


class Answer:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def read(self, size):
        return self.body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_download_and_its_limits(monkeypatch):
    opened = Opened(monkeypatch, Answer(b"rosters"))
    assert web._fetch_urllib("https://example.test/a.txt", 5.0, 100) == (200, b"rosters")
    assert opened.asked[0][2] == 5.0
    with pytest.raises(web.WebError) as error:
        web._fetch_urllib("https://example.test/a.txt", 5.0, 3)
    assert error.value.kind == "too_large"


def test_a_missing_file_is_an_answer_and_errors_have_their_kinds(monkeypatch):
    import io
    import socket
    import urllib.error
    Opened(monkeypatch, urllib.error.HTTPError("https://example.test", 404, "Not Found", {}, io.BytesIO(b"none")))
    assert web._fetch_urllib("https://example.test", 5.0, 100) == (404, b"none")
    for problem, kind in ((urllib.error.URLError(socket.gaierror(-2, "unknown")), "offline"), (TimeoutError(), "timeout"),
                          (urllib.error.URLError(TimeoutError()), "timeout"), (urllib.error.URLError(ConnectionRefusedError()), "offline"),
                          (ValueError("?"), "failed")):
        Opened(monkeypatch, problem)
        with pytest.raises(web.WebError) as error:
            web._fetch_urllib("https://example.test", 5.0, 100)
        assert error.value.kind == kind


# ----- the system report -----

@linux
def test_the_report_tells_the_linux_facts(home):
    from nfl4.data import sysreport
    facts = dict(sysreport.linux_section())
    assert facts["linux_system"] and "total" in facts["memory_mb"] and int(facts["free_space_mb"]) > 0
    assert any(name.startswith("python") for name, _pid in sysreport.processes())


@linux
def test_the_log_hides_the_account_and_the_computer(monkeypatch):
    monkeypatch.setenv("HOME", "/home/somebody")
    monkeypatch.setattr(debuglog.platform, "node", lambda: "kitchen-table")
    line = debuglog.redact("/home/somebody/.config/nfl-football-4 on kitchen-table")
    assert line == "/home/<user>/.config/nfl-football-4 on <computer>"


@linux
def test_the_screen_readers_of_linux_are_found():
    from nfl4.data import sysreport
    assert {"orca", "linda"} <= set(sysreport.SCREEN_READERS)


@linux
def test_nothing_of_windows_is_loaded():
    assert not {"win32com", "pythoncom", "winreg", "nfl4.ui.window"} & set(sys.modules)
