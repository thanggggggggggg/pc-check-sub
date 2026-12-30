"""Compares both tools for one saved check of a real PC: python3.12 -m compare --check FOLDER

The report and the made-up PC hold real serial numbers. So the terminal shows only areas, statuses and names of
questions, also after a mistake.
"""
import contextlib
import datetime
import hashlib
import json
import os
import pathlib
import re
import signal
import sys
import tempfile
import tomllib
from typing import NamedTuple

from compare import check_page, old_tool, simulated
from compare.differences import Difference, areas
from compare.old_check import OldResult, run_old_tool
from compare.page import count_line
from compare.play import IN_MEMORY
from compare.saved_check import CannotCompare, SavedCheck, State, load_check, report_again, result_of
from pc_check.checks.base import NOT_EVALUATED
from pc_check.result.files import REPORT
from pc_check.session.files import save_file

PAGE, APPROVED = "comparison.html", "comparison-approved.toml"
LINE_WORDS = ("old", "new", "date", "reason")
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
OTHER_VALUES = "The line for it in %s has another old or new value." % APPROVED
NOT_FINISHED = "The line for it in %s has no date like 2026-12-31, or no reason." % APPROVED
RETIRED = "The old tool is retired, so this check cannot be compared any more. Its unchanged copy is in %s."
STILL_THERE = "The old %s is still there. It does not hold this comparison." % PAGE


class Stopped(BaseException):
    """The user stops the comparison. The old tool catches KeyboardInterrupt itself, but not this one."""


class Compared(NamedTuple):
    check: SavedCheck
    state: State
    old: OldResult
    again: str          # the text report, made again from the saved files
    found: list         # the differences


class Judged(NamedTuple):
    approved: list      # pairs of a difference and its line
    opened: list        # pairs of a difference and what is wrong with its line, or ""
    unseen: list        # the names of the lines whose difference is not there any more


# ------------------------------------------------------------ The comparison

def compare_check(order, folder):
    check = load_check(folder)
    state = result_of(order, check)
    with _folder_in_memory() as made_up_pc:
        old = run_old_tool(order, check, state, made_up_pc)
    again = report_again(order, check, state)
    return Compared(check, state, old, again, _differences(check, state, old, again))


@contextlib.contextmanager
def _folder_in_memory():
    """A folder for the made-up PC, which holds real serial numbers. A stop waits until the whole folder is deleted."""
    if not os.access(IN_MEMORY, os.W_OK | os.X_OK):
        raise CannotCompare("The folder %s cannot be used. The comparison needs it, because it is only in the memory." % IN_MEMORY)
    before = signal.pthread_sigmask(signal.SIG_BLOCK, ())
    try:
        with tempfile.TemporaryDirectory(prefix="pc-check-", dir=IN_MEMORY) as folder:
            try:
                yield folder
            finally:
                signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)      # a stop that waited comes now


def _differences(check, state, old, again):
    found = []
    if check.report is None:
        found.append(Difference(REPORT, "no file", NOT_EVALUATED))
    elif check.report != again:
        found.append(Difference(REPORT, "the saved report", "another report"))
    if old.verdict != state.verdict:
        found.append(Difference("verdict", old.verdict, state.verdict))
    found += areas(simulated.as_pairs(result[:2] for result in old.results), simulated.pairs_of(state.results))
    return found + _questions(state, old)


def _questions(state, old):
    """A question that only one tool asked, or that has no answer. The old tool did not ask for what is in its list."""
    still_open = {question.name for question in state.questions}
    asked = ({question.name for question in state.findings.answered} | still_open) - old.listed
    found = [Difference("question " + name, "asked", "not asked") for name in sorted(set(old.asked) - asked)]
    found += [Difference("question " + name, "asked" if name in old.asked else "not asked", "no answer" if name in still_open else "asked")
              for name in sorted(asked) if name in still_open or name not in old.asked]
    return found + [Difference("question without a name %d" % number, "asked", "not known") for number, _ in enumerate(old.unknown, 1)]


# ------------------------------------------------------------ What the user approved

def load_approved(folder):
    """The lines of the user: where the difference is -> its line."""
    path = pathlib.Path(folder, APPROVED)
    try:
        lines = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:      # its text can hold a part of the file, so only the place is shown
        place = re.search(r"\(at [a-z0-9 ,]+\)", str(error))
        raise CannotCompare("The file %s cannot be read%s." % (APPROVED, " " + place[0] if place else "")) from None
    if not all(isinstance(line, dict) and set(line) == set(LINE_WORDS) for line in lines.values()):
        raise CannotCompare("Each line of %s needs these four words: %s." % (APPROVED, ", ".join(LINE_WORDS)))
    return lines


def judge(found, lines):
    approved, opened = [], []
    for one in found:
        line = lines.get(one.where)
        wrong = _why_not(one, line) if line else ""
        if line and not wrong:
            approved.append((one, line))
        else:
            opened.append((one, wrong))
    return Judged(approved, opened, sorted(set(lines) - {one.where for one in found}))


def _why_not(one, line):
    if (line["old"], line["new"]) != (one.old, one.new):
        return OTHER_VALUES
    return "" if _is_day(line["date"]) and str(line["reason"]).strip() else NOT_FINISHED


def _is_day(value):
    try:
        return bool(datetime.date.fromisoformat(str(value)))
    except ValueError:
        return False


def line_for(one):
    """The finished line for the file. Only the date and the reason are missing."""
    return '%s = { old = %s, new = %s, date = "", reason = "" }' % tuple(map(json.dumps, one))


# ------------------------------------------------------------ The command

def main(order, order_name, folder):
    """Compare, save the report, and print what is different. It returns the exit code."""
    if not old_tool.OLD_TOOL.exists():
        return _fails(folder, RETIRED % _backup())
    try:
        with _stops_cleanly():
            return _report(order, order_name, folder)
    except CannotCompare as reason:
        return _fails(folder, str(reason))
    except Stopped:
        return _fails(folder, "The comparison was stopped.")
    except Exception as error:      # its text can hold a serial number, so only its place is shown
        place = error.__traceback__
        while place.tb_next:
            place = place.tb_next
        return _fails(folder, "The comparison ended because of a mistake in it: %s in %s, line %d." % (
            type(error).__name__, pathlib.Path(place.tb_frame.f_code.co_filename).name, place.tb_lineno))


def _fails(folder, reason):
    print(reason, file=sys.stderr)
    if os.path.lexists(os.path.join(folder, PAGE)):
        print(STILL_THERE, file=sys.stderr)
    return 1


def _backup():
    """The last backup folder that has the old tool."""
    name = old_tool.OLD_TOOL.name
    found = sorted((old_tool.ROOT / "_bmad-output").glob("backup-*/" + name))
    return found[-1].parent.relative_to(old_tool.ROOT) if found else "a folder _bmad-output/backup-<date>"


@contextlib.contextmanager
def _stops_cleanly():
    """Ctrl-C, a closed terminal and "kill" end the comparison in a way that still deletes the made-up PC."""
    def stop(*_):
        for one in SIGNALS:
            signal.signal(one, signal.SIG_IGN)      # nothing interrupts the end
        raise Stopped
    before = {one: signal.signal(one, stop) for one in SIGNALS if signal.getsignal(one) != signal.SIG_IGN}
    try:
        yield
    finally:
        for one, action in before.items():
            signal.signal(one, action)


def _report(order, order_name, folder):
    compared = compare_check(order, folder)
    judged = judge(compared.found, load_approved(folder))
    opened = len(judged.opened) + len(judged.unseen)
    about = _about(order_name, compared)
    path = compared.check.folder / PAGE
    not_saved = save_file(path, check_page.build(compared, judged, about, [line_for(one) for one, _ in judged.opened]))
    if not_saved:
        raise CannotCompare("The report cannot be saved. %s." % not_saved)
    for name, value in about:
        print("%s: %s" % (name, value))
    for line in _lines(compared, judged):
        print(line)
    print("Report: %s" % path)
    print(count_line(len(judged.approved), opened))
    return 1 if opened else 0


def _about(order_name, compared):
    check, state, old = compared.check, compared.state, compared.old
    same = {None: NOT_EVALUATED + ", the file is not there", compared.again: "the same"}.get(check.report, "NOT the same")
    return [("Order file", order_name), ("Check", "%s, last answer %s" % (check.folder, check.progress.saved.replace("T", " "))),
            ("Readings", check.readings_name), ("Day of the check", check.today.isoformat()),
            ("Heat test", (check.progress.heat_test_done or "not done").replace("T", " ")),
            ("Old tool", "%s, sha256 %s" % (old_tool.OLD_TOOL.name, hashlib.sha256(old_tool.OLD_TOOL.read_bytes()).hexdigest()[:16])),
            ("%s and the result made again" % REPORT, same), ("Verdict of the old tool", old.verdict), ("Verdict of the new app", state.verdict)]


def _lines(compared, judged):
    for one, line in judged.approved:
        yield "  approved %s: old %s, new %s, on %s" % (*one, line["date"])
    for one, wrong in judged.opened:
        yield "  OPEN %s: old %s, new %s" % one
        if wrong:
            yield "       " + wrong
    for name in judged.unseen:
        yield "  OPEN %s: the approved difference is not there" % json.dumps(name)
    for area in compared.old.not_accepted:
        yield "  The user accepted a point in %s, and the old tool does not have this point" % area
