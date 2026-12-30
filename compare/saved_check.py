"""Reads the files that the app saved in one real check, and computes the result of the app again.

It does not start the session: "Go on" opens questions again, so the result would be another one.
"""
import datetime
import json
import pathlib
import re
from typing import NamedTuple

from pc_check.checks import Findings, Inputs, judge
from pc_check.checks.verdict import mark
from pc_check.reader.readings import SNAPSHOT_FORM
from pc_check.result.files import REPORT
from pc_check.result.report import report
from pc_check.result.words import view_of
from pc_check.session import answers, numbers
from pc_check.session.progress import NotReadable, Progress, load
from pc_check.session.question_order import in_order
from pc_check.session.views import DONE, NOT_DONE

PROGRESS = "progress.json"
READINGS_NAME = re.compile(r"readings-(\d{4}-\d\d-\d\d-\d{6})(?:-(\d+))?\.json")
FIRST_LINE = re.compile(r"PC check of ((\d{4}-\d\d-\d\d), \d\d:\d\d)")


class CannotCompare(Exception):
    """This check cannot be compared. The text is the reason in simple words. It holds no value of the check."""


class SavedCheck(NamedTuple):
    folder: pathlib.Path
    progress: Progress
    readings: dict
    readings_name: str
    read_at: datetime.datetime      # when the app read the parts
    report: str | None              # result.txt. None: it is not there
    when: str                       # date and time in the first line of result.txt, or ""
    today: datetime.date            # the day of the check, for both tools


class Heat(NamedTuple):
    state: str


class Numbers(NamedTuple):
    fields: dict


class State(NamedTuple):
    """What the text report needs from a state of the session."""
    verdict: str
    results: list
    points: list
    questions: list
    questions_left: int
    findings: Findings
    heat: Heat
    numbers: Numbers


# ------------------------------------------------------------ The files

def load_check(folder):
    folder = pathlib.Path(folder)
    if not folder.is_dir():
        raise CannotCompare("The folder %s is not there." % folder)
    progress = _progress(folder)
    read_at, path = _last_readings(folder, datetime.datetime.fromisoformat(progress.saved))
    text = _report(folder / REPORT)
    when, today = _day_of(text) or ("", datetime.date.fromisoformat(progress.saved[:10]))
    return SavedCheck(folder, progress, _readings(path), path.name, read_at, text, when, today)


def _progress(folder):
    try:
        progress = load(folder / PROGRESS)
    except NotReadable:
        raise CannotCompare("The file %s cannot be read." % PROGRESS) from None
    if progress is None:
        raise CannotCompare("The file %s is not there. It holds the answers of the check." % PROGRESS)
    return progress


def _last_readings(folder, saved):
    """The last file that is not later than the answers. A later one is from a start in which the user did nothing."""
    found = [(datetime.datetime.strptime(name[1], "%Y-%m-%d-%H%M%S"), int(name[2] or 1), path)
             for path in folder.iterdir() for name in [READINGS_NAME.fullmatch(path.name)] if name]
    before = [one for one in found if one[0] <= saved]
    if not before:
        raise CannotCompare("A file readings-<date>-<time>.json %s. It holds the values of the PC. A practice check has none, "
                            "so it cannot be compared." % ("from before the last answer is not there" if found else "is not there"))
    read_at, _, path = max(before)
    return read_at, path


def _readings(path):
    try:
        taken = json.loads(path.read_bytes())
        readings = taken["readings"]
        if taken["form"] == SNAPSHOT_FORM and all(set(answer) in ({"value"}, {"missing"}) for answer in readings.values()):
            return readings
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    raise CannotCompare("The file %s cannot be read." % path.name)


def _report(path):
    try:
        return path.read_bytes().decode("utf-8", "replace")
    except FileNotFoundError:
        return None
    except OSError:
        raise CannotCompare("The file %s cannot be read." % path.name) from None


def _day_of(text):
    """Date with time, and the date, of the first line of result.txt. None, if there is no such line."""
    found = FIRST_LINE.fullmatch((text or "").partition("\n")[0])
    try:
        return (found[1], datetime.date.fromisoformat(found[2])) if found else None
    except ValueError:
        return None


# ------------------------------------------------------------ The result of the app

def result_of(order, check):
    """The state that the app showed for these files. The checks compute it again."""
    progress = check.progress
    judged = judge(Inputs(order, check.readings, progress.heat_test, answers.counting(progress), check.today, answers.opened(progress)),
                   progress.accepted)
    questions = in_order(judged.questions)
    return State(judged.verdict, judged.results, judged.points, questions, len(questions), judged.findings,
                 Heat(DONE if progress.heat_test else NOT_DONE), Numbers(numbers.shown(order, progress)))


def report_again(order, check, state):
    """The text report for this state, as the app saves it, with the time of result.txt."""
    return report(view_of(order, state), check.when, False).encode("utf-8", "replace").decode("utf-8")


def accepted_results(state):
    """What the user accepted, each one once, with the status from before."""
    accepted = {mark(result) for result in state.results if result.status == "ACCEPTED"}
    return list({mark(result): result for result in state.findings.results if mark(result) in accepted}.values())
