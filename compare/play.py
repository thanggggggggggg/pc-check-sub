"""Plays the runs of a simulated PC with the new session: the same answers, corrections, stops and starts."""
import datetime
import json
import os
import pathlib
import tempfile
from typing import NamedTuple

from compare import simulated
from pc_check.session import Clock, Session, SimulatedPC, State
from pc_check.session.progress import SAMPLE_NAMES

CHOICES = ("continue", "start again", "no choice")      # what the user can do if there is a saved check
IN_MEMORY = "/dev/shm"      # a folder in the memory of Linux, so nobody waits for the disk


NO_HEAT_TEST = {"planned_minutes": 10, "samples": [dict.fromkeys(SAMPLE_NAMES)], "system_log": None}     # if nobody starts one


class Played(NamedTuple):
    start: str | None       # as in the field "start" of a run
    needs_heat_test: bool   # there is no heat test at the start, or it is not used again
    asked: set              # the names of the questions that the app asked
    refused: list           # what the app refused, although the old tool did it
    heat_tests: int         # how many ran
    before: list            # for each step: area and status of all results before it
    state: State            # at the end of the run


class StepClock(Clock):
    """A clock that takes no time. 'step' is the time between two samples."""

    def __init__(self):
        super().__init__()
        self.time, self.step = 0, 60

    def now(self):
        return self.time

    def wait(self, stopped, seconds):
        self.time += self.step


class CountingPC(SimulatedPC):
    """Counts the heat tests, also one that the app starts without a reason."""
    heat_tests = 0

    def ask(self, name):
        self.heat_tests += name == "heat_sample" and not self.played
        return super().ask(name)


class Player:
    """One run of the app, with a user who does the same as the user of the old tool."""

    def __init__(self, order, pc, run, folder):
        self.order, self.pc, self.run, self.folder = order, pc, run, folder
        self.source, self.clock = CountingPC(run["snapshot"]["readings"], NO_HEAT_TEST), StepClock()
        self.asked, self.refused, self.before = set(), [], []
        self.session = self.open_app(simulated.order_of(order, pc, run))

    def open_app(self, order):
        now = datetime.datetime.combine(datetime.date.fromisoformat(self.pc["today"]), datetime.time(12))
        return Session(order, self.source, self.folder, self.run["list"], 0, practice=True, now=lambda: now, clock=self.clock)

    def play(self):
        start, wanted = self.start(), self.run.get("start")
        if wanted == "start again":
            self.session.start_again()
        elif start == "continue" and wanted != "no choice":
            self.session.continue_check()
        needs = self.session.state().heat.state == "not done"
        if wanted != "no choice":
            if needs and self.run["heat_test"]:
                self.heat_test(self.run["heat_test"], self.start_heat_test)
            self.answer(self.run["answers"])
            for step in self.run.get("steps", ()):
                self.do(step)
        self.wait()
        state = self.session.state()
        self.session.close()
        start = wanted if start == "continue" and wanted in CHOICES else start
        return Played(start, needs, self.asked, self.refused, self.source.heat_tests, self.before, state)

    def start(self):
        begin = self.session.state().start
        if begin.must_choose:
            return "continue"
        return "new" if "Another part" in begin.reason else "not readable" if begin.reason else None

    def answer(self, answers):
        """Answer each open question once, as the user of the old tool did."""
        given = set()
        while True:
            questions = self.session.state().questions
            self.asked |= {question.name for question in questions}
            question = next((one for one in questions if one.name in answers and one.name not in given), None)
            if not question:
                return
            given.add(question.name)
            reply = self.session.answer(question.name, answers[question.name], question.text)
            if reply.refused:
                self.refused.append("answer to %s: %s" % (question.name, reply.refused))

    def heat_test(self, heat_test, start):
        """The samples of the old tool. Then 'start' starts the test, and it takes no time."""
        self.source.heat_test = heat_test
        self.clock.step = heat_test["planned_minutes"] * 60 / len(heat_test["samples"]) + 1e-6
        self.took(start(), "heat test")

    def start_heat_test(self):
        return self.session.start_heat_test(self.source.heat_test["planned_minutes"])

    def took(self, reply, what):
        """The old tool did this, so the app must not refuse it."""
        if reply.refused:
            self.refused.append("%s: %s" % (what, reply.refused))
        self.wait()

    def wait(self):
        run = self.session.heat_run
        if run:
            run.thread.join()

    def do(self, step):
        if "before" in step:
            self.before.append(simulated.pairs_of(self.session.state().results))
        if "snapshot" in step:
            self.source.readings = step["snapshot"]["readings"]
        action = step["action"]
        if step.get("quotation_models"):
            self.session.close()
            models = {**self.run.get("quotation_models", self.pc["quotation_models"]), **step["quotation_models"]}
            self.session = self.open_app(simulated.with_models(self.order, models))
            self.took(self.session.continue_check(), "continue")
        elif action == "start the heat test":
            self.heat_test(step["heat_test"], self.start_heat_test)
        else:
            result = self.find(step["point"])
            method = {"accept": self.session.accept, "correct": self.session.correct, "check again": self.session.check_again}[action]
            if "heat_test" in step:
                self.heat_test(step["heat_test"], lambda: method(result.area, result.text))
            elif action == "accept" and step["point"]["status"] not in ("NOT_EVALUATED", "PENDING"):
                if not method(result.area, result.text).refused:        # the old tool refused it
                    self.refused.append("accept: not refused")
            else:
                self.took(method(result.area, result.text), action)
        self.answer(step.get("answers", {}))

    def find(self, wanted):
        """The point of the old tool in the list of the app. It has the same areas, and if possible the same status."""
        state = self.session.state()
        points = [point.results for point in state.points] + [(result,) for result in state.results if result.status == "PASS" and result.questions]
        same = [point for point in points if sorted({result.area for result in point}) == wanted["areas"]]
        best = [point for point in same if point[0].status == wanted["status"]]
        # Another status is noticed before the step. Then the first point of the same areas is the best guess.
        return (best[wanted["place"]] if len(best) > wanted["place"] else [*same, *points][0])[0]


def play_pc(order, pc):
    """What the app says in each run. A readiness run has only its points, so it gives None."""
    return [played for _, _, played in play_runs(order, pc)]


def play_runs(order, pc, player=Player):
    """Each run with its data folder and what the app says. The folder is there until the next run."""
    with tempfile.TemporaryDirectory(prefix="pc-check-", dir=IN_MEMORY if os.access(IN_MEMORY, os.W_OK) else None) as top:
        folder = pathlib.Path(top, "0")
        for number, run in enumerate(pc["runs"], 1):
            if "readiness" in run["expected"]:
                yield run, None, None
                continue
            if "start" not in run:
                folder = pathlib.Path(top, str(number))      # there is no saved check
            _change_file(run, folder)
            yield run, folder, player(order, pc, run, folder).play()


def _change_file(run, folder):
    path = folder / "progress.json"
    if run.get("start") == "not readable":
        folder.mkdir(exist_ok=True)
        path.write_text("{", encoding="utf-8")
    if run.get("damaged_answers"):
        saved = json.loads(path.read_text(encoding="utf-8"))
        for name, value in run["damaged_answers"].items():
            saved["answers"][name]["answer"] = value
        path.write_text(json.dumps(saved), encoding="utf-8")
