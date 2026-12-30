"""Records the signs of use: those that are measured, and those that the user looks for."""
import re

from pc_check.checks.base import FAIL, LOOKED, MEASURED, NOT_EVALUATED, PASS, WARN, SignFound
from pc_check.checks.formats import week_name, week_start
from pc_check.checks.questions import LOOKS, TITLES
from pc_check.checks.serials import best_number, without_label
from pc_check.checks.signs import SIGNS

# GIGABYTE and APC serial numbers contain the year and week of production, for example 2620.
DATE_IN_SERIAL = {"motherboard": "(?:SN|(?=[0-9]{10,12}$))([0-9]{4})", "ups": "S?[0-9A-Z]{2}([0-9]{4})"}


def add_sign(check, name, status, found, text="", todo="", how=MEASURED, questions=()):
    """Record one sign of use. It counts for the answer to "is it new?" of its part."""
    sign, title = SIGNS[name], TITLES[SIGNS[name].part]
    text = text or "%s, %s: %s" % (title, sign.name[0].lower() + sign.name[1:], found)
    check.found.signs.append(SignFound(name, found, status, text))
    check.add(status, title + " new", text, todo, how, questions)


def look(check, question, used=FAIL):
    """The user looks at a part and chooses. 'used' is the status for the answer "used"."""
    answer = check.ask(question)
    status = {"new": PASS, "used": used, "not sure": WARN}.get(answer, NOT_EVALUATED)
    todo = {FAIL: "If it was used before, ask the seller for a new one.",
            WARN: "Ask the seller to look at it with you and to explain. You can answer again.",
            NOT_EVALUATED: "Look at it with the seller, or at a photo from the build. Nobody can show it? "
                           "Accept this point at the end."}.get(status, "")
    add_sign(check, LOOKS[question], status, "you chose: " + (answer if status != NOT_EVALUATED else "nothing yet"),
             todo=todo, how=LOOKED, questions=(question,))


def is_old(check, date):
    return (check.today - date).days > check.order["new_or_used"]["warn_over_age_days"]


def date_in_serial(check, name, measured, questions):
    """When the motherboard or the UPS was made, from its serial number.

    'measured': the PC knows that number. 'questions' are the ones about the number on the box.
    """
    part = SIGNS[name].part
    title, serial = TITLES[part], best_number(check, part)
    found = re.match(DATE_IN_SERIAL[part], re.sub(r"\s", "", without_label(serial)))
    made = week_start(found[1], check.today) if found else None
    if made:
        days = (check.today - made).days
        add_sign(check, name, WARN if is_old(check, made) else PASS, week_name(made),
                 "%s was made in the week of %s, %d days ago (from its serial number)" % (title, made, days),
                 "It is old for a new part. Ask the seller if it was used or returned, and get an invoice with today's date.",
                 MEASURED if measured else LOOKED, questions)
    elif serial:
        # The sticker can show another number. Then the number without a date is perhaps that one.
        sticker = [one.name for one in check.found.answered if one.name == part + ".sticker_serial"]
        add_sign(check, name, NOT_EVALUATED, "not known", "%s: its serial number does not tell when it was made" % title,
                 "Look for a date on the box or on the part.", LOOKED, (*questions, *sticker))
    else:
        add_sign(check, name, NOT_EVALUATED, "not known", "%s: its serial number is not known, so its date is not known" % title,
                 "Type the serial number.", LOOKED, questions)
