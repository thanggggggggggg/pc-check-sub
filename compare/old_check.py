"""Runs the old tool, unchanged, on a PC that is made only from the files of one saved check.

The old tool gets stand-ins for everything that reaches out of it: the PC, the keyboard, the screen, the clock and
the folder. So it reads nothing of this computer, starts no program, and saves only in the folder of the made-up PC.
"""
import argparse
import datetime
import functools
import math
import os
import pathlib
import types
from typing import NamedTuple

from compare import old_tool
from compare.pc_from_files import PCFromFiles
from compare.saved_check import CannotCompare, accepted_results
from compare.translate import UnknownQuestion, key_name, old_reply, question_name
from pc_check.checks import CANNOT_CHECK
from pc_check.checks.verdict import NOT_CHECKED
from pc_check.session import answers
from pc_check.session.serial_list import MODELS, QUESTIONS

LIST = "serials.txt"
RESULTS = "verify_pc_result_*.txt"      # the old tool saves it at its end
NOON = datetime.time(12)
CHOICE = "Your choice:"


class OldResult(NamedTuple):
    verdict: str
    results: list       # area, status and text of each one
    asked: dict         # name of a question that the old tool asked -> its text
    listed: set         # the names that the old tool got as its list, so it did not ask them
    unknown: list       # the texts of questions that the comparison does not know
    not_accepted: list  # the areas of accepted points that the old tool does not have


class OldPoint(NamedTuple):
    """One result of the old tool that can be accepted."""
    area: str
    text: str
    status: str
    names: frozenset    # of the questions it depends on


class User:
    """Gives the old tool the saved answers, and accepts the same points."""

    def __init__(self, tool, given, accepted):
        self.tool, self.given, self.accepted = tool, given, accepted
        self.asked, self.unknown, self.not_accepted, self.to_accept = {}, [], [], None

    def reply(self, text=""):
        if CHOICE in text:
            return self.choose()
        try:
            name = question_name(text)
        except UnknownQuestion:
            self.unknown.append(text)
            return ""
        if name and name in self.asked and name.endswith("box_serial_again"):
            name = name.replace("_again", "_last")
        if name is None or name in self.asked:      # the old tool asks again if it cannot use an answer. Then Enter ends it
            return ""
        self.asked[name] = text
        return old_reply(text, self.given.get(name))

    def choose(self):
        """Accept the next point, or show the result."""
        rows = self.tool.final_results()
        if self.to_accept is None:
            self.to_accept, self.not_accepted = same_points(self.accepted, _open_rows(rows))
        for number, point in enumerate(self.tool.open_points(rows), 1):
            if point[0].status in NOT_CHECKED and any((row.area, row.text) in self.to_accept for row in point):
                return "a %d" % number
        return ""


def _open_rows(rows):
    return list({(row.area, row.text): OldPoint(row.area, row.text, row.status, frozenset(map(_name_of, row.keys)))
                 for row in rows if row.status in NOT_CHECKED}.values())


def _name_of(key):
    try:
        return key_name(key)
    except UnknownQuestion:
        return key      # no result of the app has this name


def same_points(accepted, rows):
    """Area and text of each old result that is the same point as an accepted one, and the areas without such a result.

    The questions have new texts, so their names decide. A point without a question has the same text, or it is the
    only one with this area and status.
    """
    found, waiting, free = set(), list(accepted), list(rows)
    for is_same in (_same_questions, _one_question, _same_text):
        for new in list(waiting):
            old = next((row for row in free if row.area == new.area and is_same(new, row)), None)
            if old:
                found.add((old.area, old.text))
                waiting.remove(new)
                free.remove(old)
    missing = []
    for new in waiting:
        same = [row for row in free if (row.area, row.status) == (new.area, new.status) and _without_question(new, row)]
        if len(same) == 1:
            found.add((same[0].area, same[0].text))
        else:
            missing.append(new.area)
    return found, missing


def _same_questions(new, old):
    return bool(old.names) and old.names == set(new.questions)


def _one_question(new, old):
    return bool(old.names & set(new.questions))


def _without_question(new, old):
    return not (new.questions and old.names)


def _same_text(new, old):
    """The old tool writes the names of the parts in capital letters."""
    return _without_question(new, old) and new.text.casefold() == old.text.casefold()


# ------------------------------------------------------------ The run

def run_old_tool(order, check, state, folder):
    """'state' is the result of the app, and 'folder' an empty folder for the made-up PC."""
    record, tool = check.progress.heat_test, old_tool.load("old_tool_of_a_saved_check", old_tool.OLD_TOOL)
    log_of_test = record and datetime.datetime.fromisoformat(check.progress.heat_test_done) >= check.read_at
    pc = PCFromFiles(folder, check.readings, record["samples"] if record else [],
                     record["system_log"] if log_of_test else check.readings.get("system_log", {}).get("value"))
    given = {**answers.counting(check.progress), **{part + ".quotation_model": model for part, model in _models(order).items()}}
    user, serials = User(tool, given, accepted_results(state)), os.path.join(folder, LIST)
    _put_into(tool, pc, user, check.today, ["--serials", serials, "--minutes", repr(record["planned_minutes"] if record else 0)])
    listed = _write_list(tool, serials, given)
    tool.main()
    if not list(pathlib.Path(folder).glob(RESULTS)):
        raise CannotCompare("The old tool stopped before its result.")
    rows = tool.final_results()
    return OldResult(tool.verdict(rows)[1], [(row.area, row.status, row.text) for row in rows], user.asked, listed, user.unknown,
                     user.not_accepted)


def _models(order):
    """The models of the quotation that the order file has. The user types the others."""
    models = {part: order[part]["quotation_model"].strip() for part in MODELS.values()}
    return {part: model for part, model in models.items() if model}


def _write_list(tool, path, given):
    """The list for the old tool, and the names in it. It refuses a whole list because of one line, so each line is tried alone.

    A value that does not fit is not in the list. Then the old tool asks for it.
    """
    names = {**QUESTIONS, **{line: part + ".quotation_model" for line, part in MODELS.items()}}
    lines = {}
    for line, name in names.items():
        value = given.get(name, CANNOT_CHECK)
        if value != CANNOT_CHECK:
            _save_lines(path, ["%s = %s" % (line, value)])
            if not tool.load_serials(path) and tool.serial_list == {line: value}:
                lines[name] = "%s = %s" % (line, value)
            tool.serial_list.clear()
    _save_lines(path, lines.values())
    return set(lines)


def _save_lines(path, lines):
    pathlib.Path(path).write_text("\n".join(lines), encoding="utf-8", errors="replace")


# ------------------------------------------------------------ The stand-ins

class _Arguments(argparse.ArgumentParser):
    """Reads these words, and not the ones of the command that the user typed."""

    def __init__(self, words, **options):
        super().__init__(**options)
        self.words = words

    def parse_args(self):
        return super().parse_args(self.words)


class _NoLoad:
    """In place of a program that keeps the CPU busy."""

    def __init__(self, **_):
        """The heat test is already over, so nothing starts."""

    start = terminate = lambda self: None


def _put_into(tool, pc, user, today, words):
    tool.SYS, tool.PROC, tool.DEV = (os.path.join(pc.root, name) for name in ("sys", "proc", "dev"))
    tool.run, tool.nvme_log, tool.tpm_answer, tool.gpu_cores = pc.run, pc.ssd_log, pc.clock_of_tpm, lambda: pc.value("gpu_cores")
    tool.input, tool.print = user.reply, lambda *_, **__: None
    tool.argparse = types.SimpleNamespace(ArgumentParser=functools.partial(_Arguments, words))
    tool.os = _os_in(pc.root)
    tool.sys = types.SimpleNamespace(platform="linux")
    tool.shutil = types.SimpleNamespace(which=lambda name: name if name in (pc.value("programs") or ()) else None)
    tool.multiprocessing = types.SimpleNamespace(Process=_NoLoad)
    tool.subprocess = tool.ctypes = None        # the functions that use them are replaced
    tool.datetime = types.SimpleNamespace(date=_calendar(today), datetime=datetime.datetime, timedelta=datetime.timedelta)
    # The clock stands still during the heat test, and jumps to its end after the last saved measurement.
    tool.time = types.SimpleNamespace(sleep=pc.measure, monotonic=lambda: math.inf if pc.heat_test_is_over else 0,
                                      strftime=datetime.datetime.combine(today, NOON).strftime)


def _os_in(folder):
    """The module os for a program that runs with full rights in this folder."""
    path = types.SimpleNamespace(**{**vars(os.path), "abspath": functools.partial(os.path.join, folder)})
    return types.SimpleNamespace(**{**vars(os), "path": path, "geteuid": lambda: 0, "environ": {}, "cpu_count": lambda: 1,
                                    "access": lambda *_: True})


def _calendar(day):
    class Calendar(datetime.date):
        @classmethod
        def today(cls):
            return cls(day.year, day.month, day.day)
    return Calendar
