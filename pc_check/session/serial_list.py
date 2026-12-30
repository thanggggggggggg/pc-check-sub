"""Reads serials.txt, the list of the old tool. It reads each line in the same way as the old tool.

The old tool stops at a mistake. The app uses all other lines, and shows a note for each line that it cannot use.
"""
import os
import re
import stat
from typing import NamedTuple

from pc_check.checks.formats import week_start
from pc_check.checks.questions import TITLES
from pc_check.checks.serials import clean
from pc_check.checks.warranty import warranty_answer

BOXES = {**{part.upper(): part + ".box_serial" for part in TITLES if part != "ram"},
         "RAM 1": "ram.box_serial_1", "RAM 2": "ram.box_serial_2"}
WARRANTIES = {part.upper() + " WARRANTY": part + ".warranty" for part in TITLES}
MODELS = {"PSU MODEL": "psu", "RAM MODEL": "ram"}
CPU_DATE = "CPU DATE"
QUESTIONS = {**BOXES, **WARRANTIES, CPU_DATE: "cpu.date_code"}
LONGEST_NAME = 40       # of a wrong name in a note


class Note(NamedTuple):
    """Something in the list that the user must know."""
    about: str
    text: str


class SerialList(NamedTuple):
    values: dict        # name of a question -> value
    notes: list


def read_list(path, order, today):
    """The values and the notes. A list that is not there is an empty one."""
    try:
        text = _text(path)
    except FileNotFoundError:
        return SerialList({}, [])
    except OSError as error:
        return SerialList({}, [Note(path.name, "The app cannot read this list: %s. The app did not use it." % (
            error.strerror or "the disk gives an error"))])
    lines, models, notes = {}, {}, []
    seen = {}       # name -> number of its first line
    for number, line in enumerate(text.splitlines(), 1):
        if not _without_note(line):
            continue
        name, value = _name_and_value(line)
        reason = _mistake(name, value, seen, today)
        seen.setdefault(name, number)
        if reason:
            notes.append(Note("%s, line %d" % (path.name, number), reason + " The app did not use this line."))
        elif value and name in MODELS:
            models[MODELS[name]] = value
        elif value:
            lines[QUESTIONS[name]] = warranty_answer(value) if name in WARRANTIES else value
    more, about_models = _compare_models(models, order, path.name)
    return SerialList({**lines, **more}, notes + about_models)


def _text(path):
    # Without O_NONBLOCK, a pipe with this name would stop the app.
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise OSError(None, "it is not a file")
        return re.sub("\r\n?", "\n", file.read().decode("utf-8-sig", "replace"))


def _without_note(line):
    return re.sub(r"(^|\s)#.*", "", line).strip()


def _name_and_value(line):
    """"gpu: 123  # a note" -> GPU and 123. In a model, # belongs to the text."""
    name, value = _split(_without_note(line))
    name = re.sub(r"^RAM\s*([12])$", r"RAM \1", " ".join(name.upper().split()))
    return name, (_split(line)[1] if name in MODELS else value).strip()


def _split(line):
    name, _, value = re.sub("[=:]", "=", line, count=1).partition("=")
    return name, value


def _mistake(name, value, seen, today):
    """Why this line cannot be used, or "". A line without a value is no mistake."""
    if not name:
        return "There is no part name before the = sign."
    if name not in QUESTIONS and name not in MODELS:
        return "%s is not a part name." % (name[:LONGEST_NAME] + "..." * (len(name) > LONGEST_NAME))
    if name in seen:
        return "%s is already in line %d." % (name, seen[name])
    if not value or name in MODELS:
        return ""
    if name in WARRANTIES:
        return "" if warranty_answer(value) else "Write the warranty end date like 2029-12-31, or VALID, EXPIRED or NOT FOUND."
    if not clean(value):
        return "%s is not a serial number." % value
    if name == CPU_DATE and not week_start(value, today):
        return "Write the year and the week as 4 digits, for example 2541. The week must not be in the future."
    return ""


def _compare_models(models, order, file_name):
    """The values that the order file does not have, and a note for each model that is another one than in the order."""
    values, notes = {}, []
    for part, model in models.items():
        ordered = order[part]["quotation_model"].strip()
        if not ordered:
            values[part + ".quotation_model"] = model
        elif _plain(model) != _plain(ordered):
            notes.append(Note(TITLES[part] + " model", "%s says %s. The order says %s. The app uses the order." % (file_name, model, ordered)))
    return values, notes


def _plain(model):
    """Spaces, dashes and capital letters make no difference."""
    return re.sub(r"[\s\-\u2010-\u2015]", "", model).casefold()
