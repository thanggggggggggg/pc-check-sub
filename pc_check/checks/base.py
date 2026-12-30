"""What goes into a check, and what comes out.

A check judges with its inputs only. It reads no file, starts no program, does not look at the clock,
prints nothing and builds no page.
"""
import datetime
from typing import NamedTuple

from pc_check.checks.questions import CANNOT_CHECK, in_one_line, question

PASS, FAIL, WARN, NOT_EVALUATED, PENDING = "PASS", "FAIL", "WARN", "NOT_EVALUATED", "PENDING"
ACCEPTED = "ACCEPTED"           # not checked, and the user accepted that by name
WORST_FIRST = (FAIL, NOT_EVALUATED, PENDING, WARN, ACCEPTED, PASS)
MEASURED, LOOKED = "measured", "you looked"     # how a result is known


class Inputs(NamedTuple):
    order: dict             # the order file, for example order["gpu"]["cores"]
    readings: dict          # name -> {"value": ...} or {"missing": the reason}
    heat_test: dict | None  # planned_minutes, samples and system_log. None: not done, or skipped
    answers: dict           # name of a question -> the answer. A value of the user's list is an answer too
    today: datetime.date
    opened: frozenset = frozenset()     # the questions that the user opened again and did not answer yet


class Result(NamedTuple):
    status: str
    area: str
    text: str
    todo: str = ""
    how: str = MEASURED
    questions: tuple = ()   # the names of the questions it depends on


class SerialPair(NamedTuple):
    part: str
    box: str
    inside: str
    status: str
    text: str               # of its result. With the area, it says which result this is


class SignFound(NamedTuple):
    name: str               # a name in signs.SIGNS
    found: str
    status: str
    text: str               # of its result


class WarrantyFound(NamedTuple):
    part: str
    ends: str
    started: str
    status: str
    text: str               # of its result


class Command(NamedTuple):
    """How the user can check a measured value with another program."""
    what: str
    command: str
    shows: str


class Findings(NamedTuple):
    results: list
    questions: list         # the open ones
    answered: list          # the questions that have an answer, with the text that they have now
    serials: list
    signs: list
    warranties: list
    commands: list


def no_findings():
    return Findings([], [], [], [], [], [], [])


def worst(statuses):
    return next((status for status in WORST_FIRST if status in statuses), NOT_EVALUATED)


class Check:
    """One check while it runs: its inputs, and what it has found so far."""

    def __init__(self, inputs):
        self.order, self.answers, self.today = inputs.order, inputs.answers, inputs.today
        self.readings, self.heat_test, self.opened = inputs.readings, inputs.heat_test, inputs.opened
        self.found = no_findings()

    def value(self, name):
        """The value of a reading, or None if it is missing."""
        return self.readings.get(name, {}).get("value")

    def add(self, status, area, text, todo="", how=MEASURED, questions=()):
        self.found.results.append(Result(status, area, text, "" if status == PASS else todo, how, tuple(questions)))

    def given(self, name):
        """The answer as a text, without asking. It is empty if there is none, or if nobody can check it."""
        answer = (self.answers.get(name) or "").strip()
        return "" if answer == CANNOT_CHECK else answer

    def ask(self, name, hints=(), **words):
        """The answer, or None. Without an answer, the question is open."""
        has_answer = name in self.answers
        asked = self.found.answered if has_answer else self.found.questions
        if all(name != other.name for other in asked):
            asked.append(question(self.order, name, hints, words))
        return (self.given(name) or CANNOT_CHECK) if has_answer else None

    def text_answer(self, name):
        """The answer as a text. It is empty if the question is open or cannot be answered."""
        self.ask(name)
        return self.given(name)

    def quotation_model(self, part):
        """The model on the quotation, and the questions that it depends on. The order file comes first."""
        ordered, name = self.order[part]["quotation_model"].strip(), part + ".quotation_model"
        return (ordered, ()) if ordered else (self.text_answer(name), (name,))

    def yes_no(self, name, todo, no=FAIL, also=(), **words):
        """Ask about something that software cannot see. 'no' is the status for the answer no."""
        answer, asked = self.ask(name, **words), question(self.order, name, (), words)
        status, word = {"yes": (PASS, "yes"), "no": (no, "NO")}.get(answer, (NOT_EVALUATED, "not checked"))
        self.add(status, asked.area, "%s -> %s" % (in_one_line(asked), word), todo, LOOKED, (name, *also))

    def close(self, *areas):
        """Say it for each of these areas that has no result: a check that did not run is never OK."""
        done = {result.area for result in self.found.results}
        for area in areas:
            if area not in done:
                self.add(NOT_EVALUATED, area, "This was not checked", "Solve the other points, then check again.")
