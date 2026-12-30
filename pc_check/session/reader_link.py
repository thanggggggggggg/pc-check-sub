"""The connection to the reader: the app writes one line with a name, the reader writes one line with the answer."""
import contextlib
import json
import os
import pathlib
import select
import subprocess
import sys
import threading
import time

READER = pathlib.Path(__file__).resolve().parents[1] / "reader"
COMMAND = (sys.executable, "-I", "-B", str(READER))     # with these options, Python loads no foreign file and leaves no file
LONGEST_ANSWER_SECONDS = 180        # the reader itself stops a program after 60 seconds
MOST_BYTES = 65536                  # in one step
STRANGE = "The reader gave an answer that the app does not understand"


class ReaderGone(Exception):
    """The reader does not answer any more. The text is the reason in simple words."""


class ReaderLink:
    """A running reader. 'command' starts it, for example with sudo in front of COMMAND."""

    def __init__(self, command=COMMAND, longest_seconds=LONGEST_ANSWER_SECONDS):
        self.lock, self.longest_seconds, self.rest = threading.Lock(), longest_seconds, b""
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        except OSError:
            raise ReaderGone("The reader cannot be started") from None

    def heat_test_starts(self):
        """Only a simulated PC needs to know it. The reader gets no word."""

    def ask(self, name):
        """{"value": ...}, or {"missing": the reason in simple words}."""
        with self.lock:
            try:
                self.process.stdin.write(json.dumps(name).encode("ascii") + b"\n")
                answer = json.loads(self._line())
                if type(answer) is dict and set(answer) in ({"value"}, {"missing"}) and not self.rest:
                    return answer
                reason = STRANGE
            except TimeoutError:
                reason = "The reader did not answer in time"
            except (OSError, EOFError):
                reason = "The connection to the reader is lost"
            except (ValueError, RecursionError):        # it is not JSON, or this link is closed
                reason = "The connection to the reader is lost" if self.process.stdin.closed else STRANGE
            except BaseException:       # for example Ctrl-C
                self._close()
                raise
            self._close()       # a late answer would belong to another name
            raise ReaderGone(reason)

    def _line(self):
        end, waiting = time.monotonic() + self.longest_seconds, select.poll()
        waiting.register(self.process.stdout, select.POLLIN)
        while b"\n" not in self.rest:
            if not waiting.poll(max(0, end - time.monotonic()) * 1000):
                raise TimeoutError
            more = os.read(self.process.stdout.fileno(), MOST_BYTES)
            if not more:
                raise EOFError
            self.rest += more
        line, _, self.rest = self.rest.partition(b"\n")
        return line

    def _close(self):
        for pipe in (self.process.stdin, self.process.stdout):
            with contextlib.suppress(OSError):
                pipe.close()

    def close(self):
        """End the reader: it stops when its input closes. The app cannot stop a program with full rights by force."""
        with contextlib.suppress(OSError):
            self.process.stdin.close()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(5)
        if self.lock.acquire(timeout=1):        # not if the heat test still waits for an answer
            self._close()
            self.lock.release()
