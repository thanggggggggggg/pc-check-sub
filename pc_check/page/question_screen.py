"""The page of one question: its text, what helps to answer it, and its buttons or its field."""
import base64
from typing import NamedTuple

from pc_check.checks.questions import CANNOT_CHECK, HELP, LOOK, SERIAL, TEXT, WARRANTY, WEEK, YES_NO, split_name
from pc_check.checks.warranty import FROM_THE_BOX, warranty_answer
from pc_check.html import FOLDER, box_label, join, lead, note, outside_link, row, sentence, tag
from pc_check.page.frame import Origin, Screen, form
from pc_check.page.numbers_screen import Form

CANNOT = (CANNOT_CHECK, "Cannot check")
EXPIRED, NOT_FOUND = ("EXPIRED", "Expired"), ("NOT FOUND", "Not found")
BUTTONS = {     # kind of a question -> pairs of an answer and the text of its button
    YES_NO: (("yes", "Yes"), ("no", "No"), CANNOT),
    LOOK: (("new", "Looks new"), ("used", "Looks used"), ("not sure", "Not sure"), CANNOT),
    SERIAL: (CANNOT,), TEXT: (CANNOT,), WEEK: (CANNOT,),
    WARRANTY: (("VALID", "Valid, no date shown"), EXPIRED, NOT_FOUND, CANNOT),
}
REALLY = (CANNOT_CHECK, "The box really shows this number")
SECOND_LOOK = {     # these pages have other buttons. A typed "valid" or its button would turn a warning into OK
    "box_serial_again": (REALLY,), "box_serial_last": (REALLY,),
    "warranty_again": ((CANNOT_CHECK, "The page really shows this date"), EXPIRED, NOT_FOUND),
}
LABELS = {"box_serial": "S/N on the %s box", "box_serial_again": "S/N on the %s box", "box_serial_last": "S/N on the %s box",
          "sticker_serial": "Number on the %s", "quotation_model": "Model of the %s", "date_code": "%s: year and week, 4 digits"}
OFF_LOOK = "Look at your photo, or at the part. The PC was off for this look."
DATE_HINT = "Year-month-day, for example 2029-12-28."
ONLY_DATE = "Write a date like 2029-12-28, or choose one of the buttons."
EMPTY = "Type the value, or choose Cannot check."
ONLY_BUTTONS = "Choose one of the buttons."
NEEDS_INTERNET = " (new tab, needs internet)"


class Extra(NamedTuple):
    """What a page needs besides the question and the state of the session."""
    origin: Origin
    last: str = ""              # the last question that the user answered, if its answer can be changed
    typed: str | None = None    # the text that the user typed, if it was refused
    mistake: str = ""           # why it was refused
    made_up: str | None = None  # the answer of the made-up PC, in a practice check


def buttons(question):
    """Pairs of an answer and the text of its button, in their order."""
    return SECOND_LOOK.get(split_name(question.name)[1]) or BUTTONS[question.kind]


def has_field(question):
    return question.kind not in (YES_NO, LOOK)


def why_not(question, value, typed):
    """Why this page does not take the answer, before the session looks at it, or "". 'typed': it comes from the field."""
    if not typed:
        return "" if value in dict(buttons(question)) else ONLY_BUTTONS
    if not has_field(question):
        return ONLY_BUTTONS
    if value.strip().casefold() in ("", CANNOT_CHECK):      # only the button means "cannot check"
        return for_page(question, EMPTY)
    is_date = (warranty_answer(value) or "")[:1].isdigit()
    return ONLY_DATE if question.kind == WARRANTY and not is_date else ""


def for_page(question, reason):
    """The reason, if it names a button that this page does not have."""
    return reason if CANNOT in buttons(question) else reason.replace("choose Cannot check", "choose one of the buttons")


def screen(question, state, extra):
    """'state' is what the session returns."""
    first, _, facts = question.text.partition("\n")
    help_text = dict(question.hints).get(HELP, "")
    more = {YES_NO: _yes_no, LOOK: _look, WARRANTY: _warranty}.get(question.kind, _field_page)
    return Screen(first, first, join(
        lead(_with_number(question, facts, state)) if facts else None,
        _mistake_note(question, extra),
        tag("p", sentence(help_text), class_=None if facts else "lead") if help_text and question.kind in (YES_NO, WARRANTY) else None,
        _battery(question, state),
        more(question, state, extra),
        _practice(question, extra),
        change_last(extra.origin, extra.last)))


def change_last(origin, last):
    """The button for the last answer, or None."""
    return form(origin, "change-last", tag("button", "Change my last answer", class_="link"), send=(("last", last),)) if last else None


def box_number(state, name):
    """The number on the box that this question is about, as the check knows it, or ""."""
    title = split_name(name)[2]
    return next((pair.box for pair in state.findings.serials if pair.part == title and pair.box != "-"), "")


def _with_number(question, facts, state):
    """The second line. A number has the font where 0 and O look different."""
    number = facts if question.name in ("gpu.invoice_serial", "ram.part_number_label") else box_number(state, question.name)
    return join(tag("b", number, class_="num"), facts[len(number):]) if number and facts.startswith(number) else facts


def _mistake_note(question, extra):
    return note(tag("p", tag("b", "This cannot be right."), " Nothing is saved yet."), row(tag("a", "Go to the field", href="#" + question.name)),
                bad=True, role="alert") if extra.mistake else None


def _practice(question, extra):
    if extra.made_up is None:
        return None
    text = dict(buttons(question)).get(extra.made_up)
    return tag("p", "Practice: for this made-up PC, the answer is ", tag("b", text or extra.made_up, class_=None if text else "num"),
               ". You can also try another one.", class_="soft")


def _battery(question, state):
    steps = [text for label, text in question.hints if label != HELP] if question.name == "ups.battery_test" else []
    saved = "Your last answers are NOT saved: %s." % state.not_saved if state.not_saved else "All answers are saved."
    return join(lead("The PC can turn off now. " + saved), tag("div", tag("ol", *(tag("li", text) for text in steps)), class_="card")) if steps else None


# ------------------------------------------------------------ The answers

def _send(question):
    """The name and the text of the question go along: an answer counts only for the question that the user saw."""
    return ("question", question.name), ("text", question.text)


def _buttons(question, old):
    return [tag("button", text, name="answer", value=answer, class_="old" if answer == old else None) for answer, text in buttons(question)]


def _earlier(question, old):
    text = dict(buttons(question)).get(old)
    return tag("p", "Your answer was: ", tag("b", text), ". Choose again.") if text else None


def _yes_no(question, state, extra):
    old = state.old_answers.get(question.name)
    return join(_earlier(question, old), form(extra.origin, "answer", *_buttons(question, old), send=_send(question), class_="answers"))


def _look(question, state, extra):
    hints = dict(question.hints)
    pair = [tag("figure", tag("img", src=_drawing(question.name, word), alt=sentence(hints[word.upper()]), width=480, height=200),
                tag("figcaption", tag("b", word), sentence(hints[word.upper()]))) for word in ("New", "Used")]
    return join(lead(OFF_LOOK if question.pc_off else sentence(hints["Look"])), tag("div", *pair, class_="two pair"),
                _yes_no(question, state, extra))


def _drawing(name, word):
    """The drawing itself, not its address: the page loads nothing."""
    part, topic = name.split(".")
    file = "%s-%s.svg" % ("sealed-box" if topic == "sealed_box" else "%s-%s" % (part, topic.replace("_", "-")), word.lower())
    return "data:image/svg+xml;base64," + base64.b64encode((FOLDER / "drawings" / file).read_bytes()).decode("ascii")


def _field(question, state, extra, hint):
    """The only field of the page. In a second look at a box it is empty, so the user types every character again."""
    old = state.old_answers.get(question.name) or ""
    second_look = split_name(question.name)[1] in ("box_serial_again", "box_serial_last")
    earlier = "" if old in dict(buttons(question)) or second_look else old
    value = earlier if extra.typed is None else extra.typed
    return Form({question.name: value}, {question.name: extra.mistake} if extra.mistake else {}).field(question.name, hint)


def _field_page(question, state, extra):
    part, topic, title = split_name(question.name)
    old = state.old_answers.get(question.name)
    card = form(extra.origin, "answer", tag("label", LABELS[topic] % title, for_=question.name),
                _field(question, state, extra, sentence(dict(question.hints).get(HELP, ""))),
                _earlier(question, old), row(tag("button", "Save", class_="main"), *_buttons(question, old)), send=_send(question), class_="card")
    return tag("div", card, _label(state.labels[part], second=question.name.endswith("_2")), class_="two") if question.kind == SERIAL else card


def _label(label, second):
    """The drawn label, and what the order file says about it. The second RAM stick has two texts of its own."""
    start = "second_label_" if second else "label_"
    about = [text.strip() for text in (label[start + "looks_like"], label[start + "where"], label["label_how_sure"]) if text.strip()]
    return tag("div", box_label(label["label_brand"], label["label_lines"]), *(
        tag("p", text, class_="soft") for text in (" ".join(about), label["label_tip"].strip()) if text), class_="about")


# ------------------------------------------------------------ Warranty

def _warranty(question, state, extra):
    page, hints = state.warranty_pages[split_name(question.name)[0]], dict(question.hints)
    old, by_number = state.old_answers.get(question.name), "Type" in hints
    card = form(extra.origin, "answer", tag("h3", "3. What does the page say?" if by_number else "3. What does it say?"),
                tag("label", "End date", for_=question.name), _field(question, state, extra, DATE_HINT),
                row(tag("button", "Save the date", class_="main")), _earlier(question, old) or tag("p", "No date there? Choose one:"),
                tag("div", *_buttons(question, old), class_="answers choices"), send=_send(question), class_="card")
    left = _by_number(page, hints["Type"]) if by_number else _on_paper(page)
    return tag("div", tag("div", *left, *(tag("p", text, class_="soft") for text in (
        "Good: %s." % hints["Good"], page["note"].strip()) if text), class_="card"), card, class_="two")


def _by_number(page, number):
    known = number != FROM_THE_BOX
    return (tag("h3", "1. Open the official page"), tag("p", outside_link(page["link"], page["page"]), tag("span", NEEDS_INTERNET, class_="soft")),
            tag("h3", "2. Paste this number there" if known else "2. Type this number there"),
            tag("div", tag("span", number, class_="num"), class_="command") if known else tag("p", number))


def _on_paper(page):
    return (tag("h3", "1. Take the invoice or handover list."), tag("h3", "2. Find the end date or the warranty time of this part."),
            tag("p", outside_link(page["link"], "Rules of the maker"), tag("span", NEEDS_INTERNET, class_="soft")))
