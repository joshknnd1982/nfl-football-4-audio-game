"""The window module the program uses on this system (app.main): the Win32 window, or SDL's on Linux. This is inspired by Jim Kitchen.

A test that starts the whole program changes parts of it: `from thewindow import window_module`."""
import sys

if sys.platform == "win32":
    import nfl4.ui.window as window_module
else:
    import nfl4.ui.sdl_window as window_module

__all__ = ["window_module"]
