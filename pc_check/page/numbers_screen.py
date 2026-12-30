"""The screen "Numbers": one form with all serial numbers, the date code, the warranties, and perhaps two models."""
from pc_check.checks.questions import TITLES, split_name
from pc_check.html import box_label, join, lead, note, row, tag
from pc_check.page.frame import NUMBERS_FORM, STOP_WITH_NUMBERS, Screen
from pc_check.page.screens import list_notes, reason_note

EMPTY_IS_FINE = " An empty field is fine: the app asks for it later."
FROM_LIST = "They come from serials.txt. Compare each one with the box or with the seller's handover list. Correct what is wrong."
MADE_UP = "They are made up. In the real check, compare each one with the box or with the seller's handover list. Correct what is wrong."
NOTHING_YET = "Copy each number from the box or from the seller's handover list."
DATE_HINT = "4 digits, for example 2541. No photo of the CPU? Leave it empty."


class Form:
    """The fields with their values, and the reason for each one that cannot be right."""

    def __init__(self, values, mistakes):
        self.values, self.mistakes = values, mistakes

    def names(self, topic):
        return [name for name in self.values if split_name(name)[1] == topic]

    def field(self, name, hint=""):
        """A field with its reason and its hint below it."""
        wrong, below = self.mistakes.get(name), []
        if wrong:
            below.append(tag("p", wrong if wrong.endswith(".") else wrong + ".", class_="error", id="error-" + name))
        if hint:
            below.append(tag("p", hint, class_="soft", id="hint-" + name))
        about = " ".join(["error-" + name] * bool(wrong) + ["hint-" + name] * bool(hint))
        return join(tag("input", id=name, name=name, value=self.values[name], autocomplete="off", spellcheck="false",
                        aria_invalid="true" if wrong else None, aria_describedby=about or None), *below)


def numbers(order, saved, typed, mistakes, notes, reason, practice):
    """'saved' and 'typed' are the values of the fields, and 'mistakes' the reasons: name of a question -> text.

    'reason' says why all questions start again, or it is empty.
    """
    form, empty = Form({**saved, **typed}, mistakes), not any(saved.values())
    first = MADE_UP if practice else NOTHING_YET if empty else FROM_LIST
    return Screen("Numbers", "Are these numbers right?", join(
        reason_note(reason),
        lead(first + EMPTY_IS_FINE),
        _mistakes_note(form) if mistakes else None,
        list_notes(notes),
        tag("form", _serials(form, order), _warranties(form), _models(form, order),
            row(tag("button", "Save the numbers" if empty else "The numbers are right", class_="main")),
            id=NUMBERS_FORM, method="post", action="numbers", class_="numbers-form")), stop=STOP_WITH_NUMBERS)


def title(name):
    """cpu.date_code -> CPU date code"""
    _, topic, part = split_name(name)
    return part + {"date_code": " date code", "warranty": " warranty", "quotation_model": " model"}.get(topic, "")


def _mistakes_note(form):
    links = [tag("a", "Go to " + title(name), href="#" + name) for name in form.values if name in form.mistakes]
    many = "1 number cannot be right." if len(links) == 1 else "%d numbers cannot be right." % len(links)
    return note(tag("p", tag("b", many), " Nothing is saved yet."), row(*links), bad=True, role="alert")


def _label(name, text, **attributes):
    return tag("label", text, for_=name, **attributes)


def _serials(form, order):
    rows = []
    for name in form.names("box_serial"):
        part, drawn = split_name(name)[0], order[split_name(name)[0]]
        more = join(*(join(_label(date, title(date), class_="second"), form.field(date, DATE_HINT)) for date in form.names("date_code")))
        rows.append(tag("div", _label(name, title(name)), tag("div", form.field(name), more if part == "cpu" else None),
                        box_label(drawn["label_brand"], drawn["label_lines"])))
    return tag("div", *rows, class_="numbers")


def _warranties(form):
    fields = [tag("div", _label(name, TITLES[split_name(name)[0]]), form.field(name)) for name in form.names("warranty")]
    return join(tag("h2", "Warranty end dates", id="warranties"), tag("p", "A date like 2029-12-28, or VALID, EXPIRED or NOT FOUND."),
                tag("div", *fields, class_="numbers dates", role="group", aria_labelledby="warranties"))


def _models(form, order):
    """The models of the quotation, if the order file does not have them."""
    fields = [tag("div", _label(name, title(name)), form.field(name, order[split_name(name)[0]]["quotation_model_hint"]))
              for name in form.names("quotation_model")]
    return join(tag("h2", "From your quotation"), tag("div", *fields, class_="numbers dates")) if fields else None
