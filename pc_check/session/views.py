"""What the session returns. The page and the result only show these values, and change nothing in them."""
import datetime
from typing import NamedTuple

from pc_check.checks import Findings, Question
from pc_check.checks.heat import Measured
from pc_check.checks.questions import TITLES

NOT_DONE, RUNS, DONE = "not done", "runs", "done"       # the heat test


class Reply(NamedTuple):
    """What an action did. Without 'refused' it was done, also if it is not saved."""
    refused: str = ""                   # why nothing changed
    not_saved: str = ""                 # why a file could not be saved. The check goes on
    started_again: str = ""             # why all questions start again
    old_answers: dict | None = None     # name of a question -> the answer that is corrected
    mistakes: dict | None = None        # name of a question -> why its number cannot be right


class Start(NamedTuple):
    saved: str          # date and time of the saved check, or ""
    must_choose: bool   # the user must choose first: continue the saved check, or start again
    reason: str         # why all questions start from the beginning, or ""


class HeatState(NamedTuple):
    state: str                  # NOT_DONE, RUNS or DONE
    done: str                   # date and time, or ""
    kept: bool                  # the test was made before the last start of the app
    notes: list                 # the warnings and the accepted points of a kept test
    last_sample: dict | None    # while it runs
    seconds_left: float         # while it runs
    problem: str                # why the last test has no result, or why a saved one is not used
    today: bool                 # the test is from today
    changes: int                # another number each time a test starts, ends or is deleted. So a page knows if it is old
    minutes: float              # how long a full test takes
    sample_seconds: float       # the time between two measurements
    so_far: list                # while it runs: the results of its areas, if the test ended now. The real ones still wait
    warnings: list              # while it runs: what is wrong until now, one text for each line
    measured: Measured | None   # while it runs: the last sample in numbers


class Numbers(NamedTuple):
    fields: dict        # name of a question -> the value of the user's list or of the user, or "". Never a value of the PC
    confirmed: bool     # the user confirmed the numbers of this check, and the user's list is still the same


class State(NamedTuple):
    start: Start
    questions: list             # the open ones in their order
    current: Question | None
    questions_left: int
    old_answers: dict           # for each open question that is corrected
    results: list
    points: list                # what is not OK, the worst first
    verdict: str
    findings: Findings          # with the proof data: serials, signs, warranties and commands
    heat: HeatState
    readiness: list             # the 12 points
    labels: dict                # part -> where the serial number is, and how it looks
    warranty_pages: dict        # part -> the page, its link and a note
    not_saved: str              # why the last file could not be saved, or ""
    numbers: Numbers
    answered: frozenset         # the questions that the user answered. A value of the user's list does not count
    reader_gone: str            # why the reader does not answer any more, or "". Then nothing can be measured again
    now: datetime.datetime      # the clock of this check. In a practice check, the date is the one of the made-up PC


def labels(order):
    return {part: {name: value for name, value in order[part].items() if "label_" in name} for part in TITLES}


def warranty_pages(order):
    return {part: {name: order[part]["warranty_" + name] for name in ("page", "link", "note")} for part in TITLES}
