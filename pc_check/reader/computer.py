"""How files, devices and programs of a PC are read. The tests give it a made-up folder."""
import contextlib
import os
import shutil
import subprocess
import time

LONGEST_ANSWER_SECONDS = 60
LOOK_SECONDS = 0.2      # how often the reader looks if the app is still there while a program runs


class NotReadable(Exception):
    """A reading has no value. The text is the reason in simple words."""


class TookTooLong(NotReadable):
    """A program hangs. Asking it for the next value would take as long again, so the whole reading ends."""


class AppIsGone(Exception):
    """Nobody waits for an answer any more."""


def _stop(process):
    """Stop a program by force. If a broken driver holds it, even that does not work, so do not wait for long."""
    process.kill()
    process.stdout.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(1)


class Computer:
    """The PC whose files are below 'root'. The real PC has the root "/".

    'app_is_there' says if somebody still waits for the answer. If not, a program that runs is stopped.
    """

    def __init__(self, root="/", longest_seconds=LONGEST_ANSWER_SECONDS, app_is_there=lambda: True):
        self.root, self.longest_seconds, self.app_is_there = root, longest_seconds, app_is_there

    def path(self, place):
        return os.path.join(self.root, place)

    def text(self, place):
        """The text of a small file, or None if it is empty or cannot be read."""
        raw = self.data(place)
        return (raw or b"").decode("utf-8", "replace").strip() or None

    def data(self, place):
        """The bytes of a file, or None if it cannot be read. A file can be there and have no bytes."""
        try:
            with open(self.path(place), "rb") as file:
                return file.read()
        except OSError:
            return None

    def names(self, folder):
        """The sorted names in a folder."""
        try:
            return sorted(os.listdir(self.path(folder)))
        except FileNotFoundError:
            raise NotReadable("This PC has no folder /%s" % folder) from None
        except OSError:
            raise NotReadable("The folder /%s cannot be read" % folder) from None

    def has_program(self, name):
        return shutil.which(name) is not None

    def run(self, *command):
        """What a program prints. It is None if the program is not there or fails."""
        if not self.app_is_there():
            raise AppIsGone
        if not self.has_program(command[0]):
            return None
        try:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       encoding="utf-8", errors="replace")
        except OSError:
            return None
        text = self._wait(process, command[0])
        return text.strip() if process.returncode == 0 else None

    def _wait(self, process, name):
        """The text of a program that ends in time. The reader never waits for one that cannot be stopped."""
        end = time.monotonic() + self.longest_seconds
        while True:
            try:
                return process.communicate(timeout=LOOK_SECONDS)[0]
            except subprocess.TimeoutExpired:
                if not self.app_is_there():
                    _stop(process)
                    raise AppIsGone from None
                if time.monotonic() > end:
                    _stop(process)
                    raise TookTooLong("The program %s took longer than %g seconds" % (name, self.longest_seconds)) from None

    def output(self, *command):
        """As run(), but without a value there is a reason."""
        if not self.has_program(command[0]):
            raise NotReadable("The program %s is not installed" % command[0])
        text = self.run(*command)
        if text is None:
            hint = "" if os.geteuid() == 0 else ". Perhaps it needs full rights"
            raise NotReadable("The program %s ended with an error%s" % (command[0], hint))
        return text
