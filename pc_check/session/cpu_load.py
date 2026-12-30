"""Keeps one CPU core busy for the heat test. The app starts this file once for each core, as a new program:

    subprocess.Popen([sys.executable, "-I", "-B", <this file>], stdin=subprocess.PIPE)

It ends when its input closes. That also happens if the app is stopped by force, so the load never stays.
"""
import hashlib
import os
import select
import signal
import sys

LOWEST_PRIORITY = 19        # so the browser stays usable
BLOCK = b"x" * 1000000      # about a millisecond of work between two looks at the input


def app_is_there(app):
    """False if the input is closed. The app never writes anything."""
    ready, _, _ = select.select([app], [], [], 0)
    return not ready


def main():
    signal.signal(signal.SIGINT, signal.SIG_IGN)        # Ctrl-C is for the app
    os.nice(LOWEST_PRIORITY)
    while app_is_there(sys.stdin):
        hashlib.sha512(BLOCK).digest()


if __name__ == "__main__":
    main()
