"""The running heat test: it keeps the CPU busy, and measures every few seconds. It works in the background."""
import contextlib
import os
import pathlib
import subprocess
import sys
import threading
import time

from pc_check.checks.heat import error_lines, with_errors
from pc_check.session.progress import SAMPLE_NAMES
from pc_check.session.reader_link import ReaderGone

LOAD_PROGRAM = pathlib.Path(__file__).with_name("cpu_load.py")
END_SECONDS = 5     # a load program ends by itself in much less
LONGEST_GAP_SECONDS = 90        # between two samples. The reader itself gives up after 60
LEAST_BUSY = 0.5                # the part of the time that the load programs must really work
STOPPED = "The heat test was stopped, so it has no result"
PAUSED = "The heat test was paused, or the CPU was not busy enough, so it has no result. Do not press Ctrl-Z, and start it again"
FAILED = "The heat test ended because of a mistake in this app, so it has no result"


class Clock:
    """The time of a heat test in seconds. It cannot jump. A practice check plays the test faster."""

    def __init__(self, speed=1):
        self.speed = speed

    def now(self):
        return time.monotonic() * self.speed

    def wait(self, stopped, seconds):
        """Wait, but not longer than until the event 'stopped'."""
        stopped.wait(seconds / self.speed)


class NoRecord(Exception):
    """The test ended too early. The text is the reason in simple words."""


def _cpu_seconds(load):
    """How long this program really worked. A program that is paused is still there, but does nothing."""
    fields = pathlib.Path("/proc/%d/stat" % load.pid).read_text(encoding="utf-8").rpartition(")")[2].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


class HeatRun:
    """One heat test. At its end it calls done(this run, the record or None, the reason why there is no record).

    'so_far' is the record that the test would have if it ended at this moment. It is None until the first measurement.
    """

    def __init__(self, pc, minutes, sample_seconds, load_programs, clock, done):
        self.pc, self.minutes, self.sample_seconds, self.load_programs = pc, minutes, sample_seconds, load_programs
        self.clock, self.done = clock, done
        self.stopped, self.loads = threading.Event(), []
        self.so_far, self.end, self.reader_gone = None, None, False
        self.thread = threading.Thread(target=self._run, name="heat test", daemon=True)

    def start(self):
        self.thread.start()

    @property
    def last_sample(self):
        return self.so_far["samples"][-1] if self.so_far else None

    def seconds_left(self):
        return self.minutes * 60 if self.end is None else max(0, self.end - self.clock.now())

    def stop(self):
        """End the test without a record. The CPU gets free at once, also if the reader hangs."""
        self.stopped.set()
        self._close_loads()

    def _run(self):
        record, reason = None, ""
        try:
            record = self._measure()
        except (NoRecord, ReaderGone) as error:
            reason, self.reader_gone = str(error), isinstance(error, ReaderGone)
        except OSError:
            reason = "The programs that keep the CPU busy could not be started, so the heat test has no result"
        finally:
            self._end_loads()
            self.done(self, record, reason or FAILED)

    def _measure(self):
        for _ in range(self.load_programs):
            self._go_on()
            self.loads.append(subprocess.Popen([sys.executable, "-I", "-B", str(LOAD_PROGRAM)], stdin=subprocess.PIPE))
        self.end, samples, errors = self.clock.now() + self.minutes * 60, [], {}
        start = before = time.monotonic()
        while not samples or self.clock.now() < self.end:
            self.clock.wait(self.stopped, self.sample_seconds)
            self._go_on()
            samples.append(self.pc.ask("heat_sample").get("value") or dict.fromkeys(SAMPLE_NAMES))
            last, before = before, time.monotonic()
            if before - last > LONGEST_GAP_SECONDS:
                raise NoRecord(PAUSED)
            log = self.pc.ask("system_log").get("value")
            errors.update(dict.fromkeys(error_lines(log)))      # they count until the end, also if somebody clears the log
            self.so_far = {"planned_minutes": self.minutes, "samples": [*samples], "system_log": with_errors(log, errors)}
        self._go_on()
        if sum(map(_cpu_seconds, self.loads)) < LEAST_BUSY * len(self.loads) * (before - start):
            raise NoRecord(PAUSED)
        self._go_on()
        return self.so_far

    def _go_on(self):
        """Without all load programs, the CPU was not at full load. Then a low temperature is no proof."""
        if self.stopped.is_set():
            raise NoRecord(STOPPED)
        if any(load.poll() is not None for load in self.loads):
            raise NoRecord("A program that keeps the CPU busy ended too early, so the heat test has no result")

    def _close_loads(self):
        for load in list(self.loads):
            with contextlib.suppress(OSError):
                load.stdin.close()      # this ends the program

    def _end_loads(self):
        self._close_loads()
        end = time.monotonic() + END_SECONDS
        for load in self.loads:
            try:
                load.wait(max(0, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                load.kill()
                load.wait()
