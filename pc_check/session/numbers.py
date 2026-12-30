"""The numbers that the user confirms on one page: serial numbers, the date code, warranties, and models of the quotation."""
from pc_check.checks.questions import CANNOT_CHECK, TITLES, question
from pc_check.session import answers
from pc_check.session.progress import Answer
from pc_check.session.question_order import follow_ups

BOX_NUMBERS = tuple(name for part in TITLES for name in (
    ("ram.box_serial_1", "ram.box_serial_2") if part == "ram" else (part + ".box_serial",)))
DATE_CODE = "cpu.date_code"
WARRANTIES = tuple(part + ".warranty" for part in TITLES)


def names(order):
    """The questions of the page. The models are only there if the order file does not have them."""
    models = [part + ".quotation_model" for part in ("psu", "ram") if not order[part]["quotation_model"].strip()]
    return (*BOX_NUMBERS, DATE_CODE, *WARRANTIES, *models)


def shown(order, progress):
    """The value of each field: from the user's list or from the user, never from the PC."""
    given = answers.counting(progress)
    return {name: "" if given.get(name) == CANNOT_CHECK else given.get(name, "") for name in names(order)}


def read(order, fields, today):
    """The value of each field in the form that the checks know, and the reason for each field that cannot be right."""
    values, reasons = {}, {}
    for name in names(order):
        text = fields.get(name, "")
        values[name], reason = answers.typed_value(order, question(order, name), text, today) if text.strip() else ("", "")
        if reason:
            reasons[name] = reason
    return {name: value for name, value in values.items() if name in fields}, reasons


def save(order, progress, values):
    """Only a changed value becomes an answer of the user. An empty one opens its question."""
    before = shown(order, progress)
    for name, value in values.items():
        if value == before[name]:
            continue
        for other in follow_ups(name):
            progress.answers.pop(other, None)
        if value:
            progress.answers[name] = Answer(value, answers.seen_text(question(order, name)))
        else:
            answers.open_question(progress, name)
