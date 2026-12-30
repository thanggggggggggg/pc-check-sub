"""Opens the page in the normal browser of the user."""
import os
import shutil
import subprocess

PROGRAMS = ("xdg-open", "x-www-browser", "firefox")     # the first one knows the normal browser
FAILS_IN_SECONDS = 3


def open_page(address):
    """False if no browser opens. The browser is a program of its own, so Ctrl-C in the terminal does not end it."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False        # there is no desktop. A browser for the terminal would take the window of the app
    return any(_starts(name, address) for name in PROGRAMS if shutil.which(name))


def _starts(name, address):
    try:
        program = subprocess.Popen([name, address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        return program.wait(FAILS_IN_SECONDS) == 0
    except subprocess.TimeoutExpired:
        return True         # it is the browser itself, and it runs
    except OSError:
        return False
