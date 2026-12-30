"""What the session remembers after a stop, and its file. It holds only inputs, never a result or a status."""
import dataclasses
import datetime
import json
import math
import os
from typing import NamedTuple

from pc_check.checks.identity import KINDS, LISTS
from pc_check.reader.graphics import HEAT_VALUES

FORM = 1
LONGEST_SAMPLE_TEXT = 100
SAMPLE_NAMES = ("cpu_temperature", *HEAT_VALUES)


class NotReadable(Exception):
    """The saved progress cannot be used. The text is the reason in simple words."""


class Answer(NamedTuple):
    answer: str | None      # None: the question was opened again. A value of the user's list does not count then
    text: str               # the question that the user saw


@dataclasses.dataclass
class Progress:
    parts: dict             # what is inside the PC, see checks/identity.py
    listed: dict            # the values of the user's list
    answers: dict = dataclasses.field(default_factory=dict)     # name of a question -> Answer
    accepted: dict = dataclasses.field(default_factory=dict)    # (area, text) of a result -> the names of its questions
    heat_test: dict | None = None
    heat_test_done: str | None = None       # date and time
    question: str | None = None             # the name of the current question
    saved: str = ""                         # date and time
    confirmed: dict | None = None           # the user's list when the user confirmed the numbers
    looked_up: dict = dataclasses.field(default_factory=dict)   # part -> the serial number that its warranty answer belongs to


def as_text(progress, now):
    """The text of the file progress.json."""
    return json.dumps({
        "form": FORM, "saved": now.isoformat(timespec="seconds"), "parts": progress.parts, "list": progress.listed,
        "answers": {name: one._asdict() for name, one in progress.answers.items()},
        "accepted": [{"area": area, "text": text, "questions": list(names)} for (area, text), names in sorted(progress.accepted.items())],
        "heat_test": progress.heat_test, "heat_test_done": progress.heat_test_done, "question": progress.question,
        "confirmed": progress.confirmed, "looked_up": progress.looked_up}, indent=1) + "\n"


def load(path):
    """The saved progress, or None if there is none."""
    try:
        # A link is not followed. Without O_NONBLOCK, a pipe with this name would stop the app.
        with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as file:
            return _progress(json.loads(file.read()))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        raise NotReadable("The saved progress cannot be read, so all questions start from the beginning") from None


def _need(good):
    if not good:
        raise ValueError


def _is_texts(value):
    """A table with only texts."""
    return type(value) is dict and all(type(text) is str for text in value.values())


def _progress(data):
    _need(type(data) is dict and type(data["form"]) is int and data["form"] == FORM)
    datetime.datetime.fromisoformat(data["saved"])
    _need(_is_texts(data["list"]) and type(data["question"]) in (str, type(None)))
    _need(data["confirmed"] is None or _is_texts(data["confirmed"]))
    _need(_is_texts(data["looked_up"]))
    answers = {name: Answer(one["answer"], one["text"]) for name, one in data["answers"].items()}
    _need(all(type(one.answer) in (str, type(None)) and type(one.text) is str for one in answers.values()))
    accepted = {(one["area"], one["text"]): tuple(one["questions"]) for one in data["accepted"]}
    _need(all(type(word) is str for pair, names in accepted.items() for word in (*pair, *names)))
    record, done = data["heat_test"], data["heat_test_done"]
    if record is None:
        _need(done is None)
    else:
        datetime.datetime.fromisoformat(done)
        _need_heat_test(record)
    return Progress(_parts(data["parts"]), data["list"], answers, accepted, record, done, data["question"], data["saved"],
                    data["confirmed"], data["looked_up"])


def _parts(parts):
    lists = [parts[kind] for kind in LISTS if kind in parts]
    _need(set(parts) <= set(KINDS) and all(type(one) is list and all(type(text) is str for text in one) for one in lists))
    _need(_is_texts({kind: text for kind, text in parts.items() if kind not in LISTS}))
    return parts


def _need_heat_test(record):
    minutes, samples = record["planned_minutes"], record["samples"]
    _need(type(minutes) in (int, float) and math.isfinite(minutes) and type(samples) is list and samples)
    _need(type(record["system_log"]) in (str, type(None)))
    values = [sample[name] for sample in samples for name in SAMPLE_NAMES]
    _need(all(value is None or type(value) is str and 0 < len(value) <= LONGEST_SAMPLE_TEXT for value in values))
