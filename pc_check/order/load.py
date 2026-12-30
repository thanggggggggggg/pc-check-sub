"""Reads the order file, and refuses it if a line is wrong or an entry is missing.

Every entry is one line, so each line is read alone. That gives the line number of a mistake.
"""
import codecs
import json
import re
import tomllib

from pc_check.order.entries import SECTIONS
from pc_check.order.rules import pair_mistakes, value_mistake

# A whole text in quotation marks, or a note.
_TEXT_OR_NOTE = re.compile(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'|#.*')
_NAME = "[A-Za-z0-9_-]+"       # a name without quotation marks
_EXAMPLES = 'Write a value like this: "text", 480, 1.9, true or ["one", "two"]'


class OrderError(Exception):
    """The order file is refused. 'line' is the number of the wrong line, or None. The caller names the file."""

    def __init__(self, reason, line=None):
        super().__init__("Line %d: %s" % (line, reason) if line else reason)
        self.reason, self.line = reason, line


def load_order(path):
    """Return the order as plain sections, for example order["gpu"]["cores"]."""
    order, lines = _read_lines(_file_bytes(path))
    _refuse_missing(order)
    _refuse_pairs(order, lines)
    return order


def _file_bytes(path):
    try:
        with open(path, "rb") as file:
            return file.read()
    except (FileNotFoundError, NotADirectoryError):
        reason = "the file is not there"
    except IsADirectoryError:
        reason = "this is a folder, not a file"
    except PermissionError:
        reason = "you are not allowed to read this file"
    except OSError:
        reason = "the file cannot be read"
    raise OrderError(reason)


def _read_lines(data):
    """Return the order, and the line number of each section and entry."""
    order, lines, section = {}, {}, None
    data = data.removeprefix(codecs.BOM_UTF8).replace(b"\r\n", b"\n")      # a file from Windows
    for number, raw in enumerate(data.split(b"\n"), 1):
        text, content = _read_line(raw, number)
        if not content:
            continue
        if text.startswith("["):
            section = _new_section(content, lines, number)
            order[section] = {}
        else:
            name, value = _new_entry(content, section, lines, number)
            order[section][name] = value
    return order, lines


def _read_line(raw, number):
    """Return the text of one line, and what Python's TOML reader finds in it."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise OrderError("this line has a character that is not UTF-8. Save the file as UTF-8", number) from None
    try:
        return text.strip(), tomllib.loads(text)
    except (ValueError, RecursionError):
        raise OrderError(_why_not_readable(text), number) from None


def _why_not_readable(text):
    """Python's own reasons are hard to understand, so look for the usual mistakes."""
    rest = _TEXT_OR_NOTE.sub(lambda found: "" if found[0][0] == "#" else "TEXT", text)
    if '"' in rest or "'" in rest:
        return "a quotation mark is missing. One entry is one line, also a long text"
    if re.fullmatch(r"\s*(\[.*|[^\[=]*\]\s*)", rest):      # [gpu or gpu]
        return "a section must be alone on its line and look like this: [gpu]"
    name, equals, value = rest.partition("=")
    if not equals:
        return "the = sign is missing. Write: name = value"
    if not name.strip() or not value.strip():
        return "the name or the value is missing. Write both on one line: name = value"
    name = name.strip(" \t")        # any other space is a part of the name
    if not all(re.fullmatch(_NAME, part.strip(" \t")) for part in name.split(".")):
        return "the name %s is not known. A name can only have a-z, A-Z, 0-9, _ and -" % _shown(
            [name.replace("TEXT", "...")])
    if value.count("[") > value.count("]"):
        return "a ] is missing. One entry is one line, also a long list"
    if any(found[0] == '"' and "\\" in found for found in _TEXT_OR_NOTE.findall(text)):
        return "a \\ in a text must be written twice: \\\\"
    return "the value cannot be read. " + _EXAMPLES


def _new_section(content, lines, number):
    names = []
    while isinstance(content, dict) and content:
        name, content = next(iter(content.items()))
        names.append(name)
    section = _shown(names)
    if section not in SECTIONS:
        raise OrderError("the section [%s] is not known" % section, number)
    if content != {}:
        raise OrderError("write the section with one pair of brackets: [%s]" % section, number)
    if section in lines:
        raise OrderError("the section [%s] is already in line %d" % (section, lines[section]), number)
    lines[section] = number
    return section


def _new_entry(content, section, lines, number):
    name, value = next(iter(content.items()))
    if section is None:
        raise OrderError("the entry %s is before the first section" % _shown([name]), number)
    if name not in SECTIONS[section]:
        raise OrderError("the name %s is not known in [%s]" % (_shown([name]), section), number)
    if (section, name) in lines:
        raise OrderError("the name %s is already used in [%s], in line %d" % (
            name, section, lines[section, name]), number)
    reason = value_mistake(name, SECTIONS[section][name], value)
    if reason:
        raise OrderError(reason, number)
    lines[section, name] = number
    return name, value


def _shown(names):
    """A name as it is written in the file. A strange one gets quotation marks."""
    return ".".join(x if re.fullmatch(_NAME, x) else json.dumps(x, ensure_ascii=False) for x in names)


def _refuse_missing(order):
    missing = []
    for section, entries in SECTIONS.items():
        names = [name for name in entries if name not in order.get(section, {})]
        if section not in order:
            missing.append("the whole section [%s]: %s" % (section, ", ".join(names)))
        elif names:
            missing.append("in [%s]: %s" % (section, ", ".join(names)))
    if missing:
        raise OrderError("these entries are missing:\n  " + "\n  ".join(missing))


def _refuse_pairs(order, lines):
    """The later line of a pair counts, because the mistake is not visible before it."""
    wrong = [(max(lines[section, low], lines[section, high]), reason)
             for section, entries in order.items() for (low, high), reason in pair_mistakes(entries)]
    if wrong:
        line, reason = min(wrong)
        raise OrderError(reason, line)
