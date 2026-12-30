"""What makes a value of the order file wrong. Each function returns the reason, or "" if all is well.

A reason names the entry and never repeats its text: somebody may have pasted a serial number there.
"""
import re
import sys

from pc_check.order.entries import NUMBER, NUMBERS, PAIRS, TEXT, TEXTS, YES_NO


def value_mistake(name, entry, value):
    """Why this value cannot be right."""
    if not _is_kind(entry.kind, value):
        return "%s must be %s" % (name, entry.kind)
    if entry.kind == TEXT:
        return _text_mistake(name, entry, value)
    if entry.kind == NUMBER:
        return _number_mistake(name, entry, value)
    if entry.kind in (TEXTS, NUMBERS):
        return _list_mistake(name, entry, value)
    return ""


def _is_kind(kind, value):
    if kind == TEXT:
        return isinstance(value, str)
    if kind == NUMBER:      # True and False are numbers in Python, but not here
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == YES_NO:
        return isinstance(value, bool)
    one = TEXT if kind == TEXTS else NUMBER
    return isinstance(value, list) and all(_is_kind(one, x) for x in value)


def _text_mistake(name, entry, text):
    if not text.strip():
        return "" if entry.may_be_empty else "%s must not be empty" % name
    if entry.pattern and not re.fullmatch(entry.pattern, text, re.DOTALL):
        return "%s must be %s" % (name, entry.allowed)
    return ""


def _number_mistake(name, entry, number):
    if number < 0:
        return "%s must not be below 0" % name
    if not number <= sys.float_info.max:    # also False for nan
        return "%s must be a real number" % name
    if number == 0 and not entry.may_be_0:
        return "%s must not be 0" % name
    if name.endswith("_percent") and number > 100:
        return "%s must not be more than 100 percent" % name
    return ""


def _list_mistake(name, entry, values):
    if not values and not entry.may_be_empty and not entry.size:
        return "%s must not be an empty list" % name
    if entry.size and len(values) != entry.size:
        return "%s must have exactly %d values" % (name, entry.size)
    for value in values:
        if entry.kind == NUMBERS:
            reason = _number_mistake("each number in " + name, entry, value)
        else:       # an empty text is wrong even if the list may be empty: every name contains it
            reason = "" if value.strip() else "%s must not have an empty text in its list" % name
        if reason:
            return reason
    if entry.once and sum(text.startswith(entry.once) for text in values) != 1:
        return "%s must have exactly one text that starts with %s" % (name, entry.once)
    return ""


def pair_mistakes(section):
    """Each pair of entries in the wrong order: (the two names, the reason)."""
    return [((low, high), "%s must not be above %s" % (low, high))
            for low, high in PAIRS if low in section and section[low] > section[high]]
