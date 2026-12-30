"""Which typed text cannot be the serial number on a box. The list "Start and numbers" of the plan has these rules.

A strange length is no reason: a wrong number is found later, by the number inside the part or by its sticker.
"""
import re

from pc_check.checks.questions import split_name
from pc_check.checks.serials import clean, is_number

LEAST_MORE = 6      # a serial number that starts with the part number has at least so many more characters


def mistake(order, name, text, alone=False):
    """The reason, or "". 'name' is the question about the box. 'alone': the page has only this field."""
    part, _, _ = split_name(name)
    if not is_number(text):
        return "This is no serial number. If there is none, %s." % ("choose Cannot check" if alone else "leave the field empty")
    # The user perhaps copied the whole line, for example "Model SRV3KI-E".
    typed, rules = clean(re.sub(r"^\s*(P/?N|MODEL)\b", "", text.upper())), order[part]
    if any(typed.startswith(other) and len(typed) < len(other) + LEAST_MORE for other in _part_numbers(rules["label_lines"])):
        return "This is the part number, not the serial number. Look for S/N."
    if part == "gpu" and _starts_with(typed.removeprefix("NVD"), rules["wrong_board_number_starts"]):
        return "Stop: this is the part number of a card that you did not order."
    if part == "ups" and _starts_with(typed, [rules["shop_code_start"]]):
        return "This is probably the code of the shop. Look for S/N on the UPS box."
    return ""


def _part_numbers(lines):
    """The P/N and the model on the label."""
    found = [re.fullmatch(r"\s*(?:P/N|MODEL)\b[\s:]*(.+)", line.upper()) for line in lines]
    return [clean(one[1]) for one in found if one and clean(one[1])]


def _starts_with(typed, starts):
    return any(typed.startswith(clean(start)) for start in starts if clean(start))
