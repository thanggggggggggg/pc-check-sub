"""Judges the warranty of a part. No maker lets a program look it up, so the user opens the official page."""
import datetime
import re

from pc_check.checks.base import FAIL, LOOKED, NOT_EVALUATED, PASS, WARN, WarrantyFound
from pc_check.checks.questions import CANNOT_CHECK, TITLES
from pc_check.checks.serials import best_number

DAYS_IN_YEAR = 365.25
WORDS = ("VALID", "EXPIRED", "NOT FOUND")
FROM_THE_BOX = "the S/N from the box"        # if no number of the part is known


def warranty_answer(text):
    """An end date like 2029-12-28, or one of the words. None if it is something else."""
    value = " ".join((text or "").upper().split())
    if value in WORDS:
        return value
    if not re.fullmatch("[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}", value):
        return None
    try:
        return datetime.date(*(int(piece) for piece in value.split("-"))).isoformat()
    except ValueError:
        return None


def full_days(rules):
    """The usual full time in days: shortest and longest."""
    return [round(DAYS_IN_YEAR * rules[name]) for name in ("warranty_min_years", "warranty_max_years")]


def usual_time(rules):
    low, high = rules["warranty_min_years"], rules["warranty_max_years"]
    return "%s years" % high if low == high else "%s to %s years" % (low, high)


def _days_left(check, value):
    """Days until the end date, or None if the answer is not a date."""
    return (datetime.date.fromisoformat(value) - check.today).days if value and value[0].isdigit() else None


def _is_too_late(check, part, value):
    left = _days_left(check, value)
    return left is not None and left > full_days(check.order[part])[1] + check.order["warranty_rules"]["warn_over_late_days"]


def check_warranty(check, part):
    """Ask for the end date, and once more if it is later than it can normally be."""
    rules, name, again = check.order[part], part + ".warranty", part + ".warranty_again"
    answer, asked = check.ask(name, _steps(check, part)), [name]
    value = warranty_answer(answer) if answer != CANNOT_CHECK else None
    if _is_too_late(check, part, value):
        second = check.ask(again, _steps(check, part), value=value, usual=usual_time(rules))
        asked.append(again)
        if second is None:
            _add(check, part, asked, (NOT_EVALUATED, value, "not checked", "ends %s, later than the usual %s" % (
                value, usual_time(rules)), "Read the date on the official page again."))
            return
        value = warranty_answer(second) or value
    _add(check, part, asked, _judge(check, part, value))


def _add(check, part, asked, judged):
    status, ends, started, text, todo = judged
    text = "%s warranty %s" % (TITLES[part], text)
    check.found.warranties.append(WarrantyFound(TITLES[part], ends, started, status, text))
    check.add(status, TITLES[part] + " warranty", text, todo, LOOKED, asked)


def _judge(check, part, value):
    """The status, two short texts for the table (ends on, started), the text, and what to do."""
    by_serial = check.order[part]["warranty_by_serial"]
    if value is None:
        return (NOT_EVALUATED, "-", "not checked", "was not checked",
                "Type the serial number on the official page, and answer the question about the warranty." if by_serial else
                "Look for the warranty time on the invoice, or ask the seller to write it there.")
    if value == "VALID":
        return PASS, "no date", "valid, no date shown", "is valid (no date shown)", ""
    if value == "NOT FOUND" and by_serial:
        return (WARN, "not found", "serial not found", "was not found by its serial number",
                "This does not prove the part is fake. Ask the seller which company handles the warranty, and get it in writing.")
    if value == "NOT FOUND":
        return (WARN, "not found", "not on the invoice", "is not on the invoice",
                "Ask the seller to write the warranty time on the invoice.")
    left = _days_left(check, value)
    if left is None or left < 0:
        return (FAIL, value, "already over", "is already over (%s)" % value,
                "A new part must have a full warranty. Ask the seller for a different one.")
    return _judge_date(check, part, value, left)


def _judge_date(check, part, value, left):
    rules, usual = check.order[part], usual_time(check.order[part])
    shortest, longest = full_days(rules)
    if _is_too_late(check, part, value):
        return (WARN, value, "longer than usual", "ends %s, later than the usual %s" % (value, usual),
                "Read the date on the official page again. If it is right, ask the seller why it is longer.")
    started, one_time = max(0, shortest - left), shortest == longest
    text = "ends %s: with %s, it started about %d days ago" % (value, usual, started) if one_time else \
        "ends %s (the usual time is %s)" % (value, usual)
    ago = "about %d days ago" % started
    if started > check.order["warranty_rules"]["warn_over_started_days"]:
        return (WARN, value, ago if one_time else "shorter than usual", text,
                "Either the part was sold before, or the maker counts from the day it was made. "
                "Ask the seller, and get an invoice with today's date.")
    return PASS, value, ago if one_time else "fits the usual time", text, ""


def _steps(check, part):
    """How a person checks this warranty: pairs of a short label and what to do."""
    rules = check.order[part]
    if rules["warranty_by_serial"]:
        steps = [("Open", rules["warranty_link"]), ("Type", best_number(check, part) or FROM_THE_BOX)]
    else:
        steps = [("Proof", "the invoice or handover list names this part, the date and the warranty time"),
                 ("Rules", rules["warranty_link"])]
    good = "the usual time is %s" % usual_time(rules)
    if rules["warranty_min_years"] == rules["warranty_max_years"]:
        ends = check.today + datetime.timedelta(days=full_days(rules)[1])
        good = "ends about %s from today, near %d-%02d" % (usual_time(rules), ends.year, ends.month)
    return (*steps, ("Good", good), ("Note", rules["warranty_note"]))
