"""What the two tables of the result say: the four answers of each part, and the 12 lines about the whole PC.

The rules are in the list "Result and files" of the plan. A table never decides a status: the word of a cell is the worst
one of its results.
"""
from typing import NamedTuple

from pc_check.checks import worst
from pc_check.checks.base import ACCEPTED, FAIL, LOOKED, MEASURED, NOT_EVALUATED, PASS, WARN
from pc_check.checks.questions import TITLES
from pc_check.checks.serials import OTHER_STYLE
from pc_check.result.words import ONLY_ACCEPTED, WORDS, questions_of, waits_for_test
from pc_check.session.views import RUNS

MODEL, SERIAL, NEW, WARRANTY = "", " serial", " new", " warranty"       # the end of an area, for example "GPU serial"
COLUMNS = {MODEL: "Right model?", SERIAL: "Serial matches?", NEW: "Looks new?", WARRANTY: "Warranty OK?"}
LOOKS_NEW = "LOOKS NEW"
WHOLE_PC = {
    "BIOS version": ("BIOS",), "GPU slot and cable": ("PCIe", "GPU slot", "GPU cable", "GPU settings"), "GPU at full load": ("GPU load",),
    "GPU serial on the invoice": ("Invoice",), "Promise that all parts are new": ("Promise",), "CPU cooling": ("Cooling",),
    "Hardware errors": ("Stability",), "RAM speed and slots": ("RAM setup",), "SSD speed": ("SSD link",), "Other drives": ("Other drives",),
    "Motherboard power": ("Board power",), "UPS power": ("UPS power",)}
STRONG, MEDIUM, WEAK = "Strong", "Medium", "Weak"
STRENGTHS = {"ssd": STRONG, "gpu": MEDIUM, "motherboard": MEDIUM, "ups": MEDIUM}        # all others: WEAK
WHY_SO_STRONG = {STRONG: "This part counts its own use.", MEDIUM: "This part keeps some traces of its past.",
                 WEAK: "This part keeps no trace that shows use. The seller's promise on paper protects you."}
PARTLY, NO_PROOF_YET = "Only partly checked", "No proof yet"


class Cell(NamedTuple):
    status: str
    word: str
    look: str       # of the word
    small: str      # the text below it
    results: list


def strength(part):
    return STRENGTHS.get(part, WEAK)


def part_table(view):
    """part -> its four cells, in the order of COLUMNS."""
    return {part: {end: _cell(view, (title + end,), strength(part) if end == NEW else "") for end in COLUMNS} for part, title in TITLES.items()}


def pc_table(view):
    """Name of a line -> its cell."""
    return {name: _cell(view, areas) for name, areas in WHOLE_PC.items()}


def _cell(view, areas, proof=""):
    """'proof' is how strong the proof is, in the column "Looks new?"."""
    results = [result for result in view.state.results if result.area in areas]
    status = worst([result.status for result in results])
    word, look = WORDS[status]
    return Cell(status, LOOKS_NEW if proof and status == PASS else word, look, _small(view, status, results, proof), results)


def _small(view, status, results, proof):
    """The first line that fits, as in the list."""
    there = {result.status for result in results}
    if status in (PASS, WARN, FAIL):
        if status == WARN and ACCEPTED in there:
            return PARTLY
        known = {result.how for result in results}
        return proof + " proof" if proof else "Measured, and you looked" if known == {MEASURED, LOOKED} else "Measured" if known == {MEASURED} else "You looked"
    if status == ACCEPTED:
        return ONLY_ACCEPTED
    if questions_of(results) & view.open_names:
        return "Question open"
    if status == NOT_EVALUATED:
        if any(waits_for_test(view.state, result) for result in results):
            return "Test runs"
        return PARTLY if there & {PASS, WARN} else NO_PROOF_YET
    return "Not here yet"


def count_line(view, points):
    """How many of the 36 answers have proof. 'points' are the lines of the list for the seller."""
    cells = [cell for row in part_table(view).values() for cell in row.values()]
    proven = "%d of %d answers have proof." % (sum(cell.status in (PASS, WARN) for cell in cells), len(cells))
    if view.open_names or view.state.heat.state == RUNS:
        return proven
    return "%s %d open point%s." % (proven, len(points), "" if len(points) == 1 else "s")


# ------------------------------------------------------------ The proof data behind the cells

def result_of(view, area, found):
    """The result that this number, sign or warranty belongs to. It knows if the user accepted it."""
    return next(result for result in view.state.results if (result.area, result.text) == (area, found.text))


def numbers_of(view, part):
    """Each pair of numbers of this part, with its result. The RAM has two."""
    title = TITLES[part]
    return [(pair, result_of(view, title + SERIAL, pair)) for pair in view.state.findings.serials if pair.part.partition(" ")[0] == title]


def differences(pair):
    """For each character of two numbers: is it another one? Empty, if there is nothing to mark.

    Only for two real numbers of the same length that do not match. So "O" and "0" have no marker in a number that is OK.
    """
    numbers = pair.box, pair.inside
    if pair.status == PASS or len(pair.box) != len(pair.inside) or pair.inside.startswith(OTHER_STYLE) or \
            not all(any(sign.isdecimal() for sign in number) for number in numbers):
        return []
    marks = [one != other for one, other in zip(*numbers)]
    return marks if any(marks) else []


def ordered(view, part):
    """What the order says. The PSU and the RAM also have the model of the quotation, from the order file or from the user."""
    rules = view.order[part]
    model = rules.get("quotation_model", "").strip() or view.state.numbers.fields.get(part + ".quotation_model", "").strip()
    return ", ".join(text for text in (rules["name"], model) if text)


def papers(order):
    """The papers to keep: a name, and why."""
    return (("The signed handover list.", "The seller gives the %s months of warranty only with this paper." % order["warranty_rules"]["seller_months"]),
            ("Every invoice.", "Without it, some makers count the warranty from the day the part was made."))
