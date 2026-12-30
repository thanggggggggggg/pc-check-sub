"""Only one app runs for one data folder. A lock of the system on a file says it, and the file holds the address of the page.

The lock ends with the app, also after a stop by force or a power cut. So a file that is left over stops nobody.
"""
import contextlib
import fcntl
import http.client
import os
import pathlib
import time
import urllib.parse

from pc_check.page.server import Handler

NAME = "app.lock"
WAIT_SECONDS = 3        # for the page of an app that just started
ANSWER_SECONDS = 1
LONGEST_ADDRESS = 200


class AlreadyRuns(Exception):
    """Another app has the lock."""


class Lock:
    """The lock of this app. If the folder cannot be written, there is none, and the page "Missing" says why."""

    def __init__(self, folder):
        self.file = None
        with contextlib.suppress(OSError):
            pathlib.Path(folder).mkdir(mode=0o700, parents=True, exist_ok=True)
            # Only this user can read the address. A link that somebody left there is not followed.
            self.file = os.open(pathlib.Path(folder, NAME), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            os.fchmod(self.file, 0o600)
        if self.file is None:
            return
        try:
            fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.file)
            raise AlreadyRuns from None
        except OSError:
            return      # this disk has no locks
        os.ftruncate(self.file, 0)

    def write(self, address):
        if self.file is not None:
            with contextlib.suppress(OSError):
                os.pwrite(self.file, address.encode("ascii"), 0)

    def release(self):
        """The file stays, and is empty. Without its lock, removing it could remove the one of the next app."""
        if self.file is not None:
            with contextlib.suppress(OSError):
                os.ftruncate(self.file, 0)
            os.close(self.file)
            self.file = None


def running_page(folder):
    """The address of the app that runs, or "" if it does not answer: it waits for the password, or it is paused."""
    end = time.monotonic() + WAIT_SECONDS
    while True:
        address = _address(folder)
        if address and _answers(address):
            return address
        if time.monotonic() > end:
            return ""
        time.sleep(0.1)


def _address(folder):
    try:
        with open(pathlib.Path(folder, NAME), encoding="ascii", errors="replace") as file:
            return file.read(LONGEST_ADDRESS)
    except OSError:
        return ""


def _answers(address):
    """Another program can have this port now, so the answer must come from this app."""
    place = urllib.parse.urlsplit(address)
    link = http.client.HTTPConnection(place.netloc, timeout=ANSWER_SECONDS)
    try:
        link.request("GET", place.path)
        answer = link.getresponse()
        return answer.status == 200 and answer.getheader("Server", "").startswith(Handler.server_version)
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        link.close()
