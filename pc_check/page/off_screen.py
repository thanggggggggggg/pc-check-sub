"""The PC off list: all looks inside the PC on one page, for a photo. So the PC is off only once."""
from pc_check.checks.questions import LOOK, LOOKS, split_name
from pc_check.checks.signs import SIGNS
from pc_check.html import join, note, row, sentence, tag
from pc_check.page.frame import Screen, action, command_line, form
from pc_check.page.question_screen import box_number, change_last
from pc_check.result.words import NOT_COMPARED
from pc_check.session.question_order import ORDER, PC_OFF, open_box_question

STICKER = "Sticker"


def screen(state, origin, again, practice, command, last):
    """'again': the user perhaps looked already, before a restart. 'last': see change_last()."""
    lines = _lines(state)
    points = "this point" if len(lines) == 1 else "these %d points" % len(lines)
    heading = "Did you look at %s?" % points if again else "Take a photo of this page. Then switch the PC off."
    stop_first = not (again or practice)
    answer_now = form(origin, "answer-now", tag("button", "Yes, answer now" if again else "I have photos, answer now",
                                                class_=None if stop_first else "main"))
    stop = action("Not yet, stop the app" if again else "Stop the app", "stop", "main" if stop_first else None)
    return Screen("PC off", heading, join(
        note(tag("p", tag("b", "Practice: leave this PC on."))) if practice else None,
        tag("p", "Use your photos. The next pages ask about one point at a time." if again else
            "Is the page longer than the screen? Take two photos."),
        tag("ol", *lines, class_="off"),
        None if again else _what_to_do(command),
        row(stop, answer_now) if stop_first else row(answer_now, stop),
        change_last(origin, last)))


def _what_to_do(command):
    return tag("div", tag("div", tag("h3", "While the PC is off"), tag("p", "Pull the power plug first. Let the seller take the parts out. "
                                                                      "Use a light, and take a photo of each part."), class_="card"),
               tag("div", tag("h3", "After the restart"), tag("p", "Type this. The app shows this list again, and asks:"),
                   command_line(command), class_="card"), class_="two")


def _lines(state):
    """One line for each open question that needs the PC off, and for each one that can still come after an answer."""
    questions = {question.name: question for question in state.questions}
    lines = [_line(questions[name], state) if name in questions else _later_line(name, state) for name in ORDER if name in PC_OFF]
    return [line for line in lines if line]


def _later_line(name, state):
    """This question is not open now. Can it come when the user knows more after the restart? Then the PC must not go off again."""
    part, topic, title = split_name(name)
    if name == "ram.part_number_label" and state.numbers.fields.get("ram.quotation_model") == "":
        return _wide(title, STICKER, tag("b", "Take a photo of the part number (P/N) on both stickers."))
    if topic != "sticker" or all((pair.part, pair.inside) != (title, NOT_COMPARED) for pair in state.findings.serials):
        return None
    if not box_number(state, name):
        return _wide(title, STICKER, tag("b", "Take a photo of the number on the sticker."))
    # While the number of one RAM stick is open, no stick is compared. So the question about the other sticker waits.
    return _sticker_line(name, state) if open_box_question(state.questions, part) else None


def _line(question, state):
    topic, title = split_name(question.name)[1:]
    if question.kind == LOOK:
        hints = dict(question.hints)
        return tag("li", _part(title, SIGNS[LOOKS[question.name]].name),
                   *(tag("div", tag("small", word), sentence(hints[word.upper()])) for word in ("New", "Used")))
    if topic == "sticker":
        return _sticker_line(question.name, state)
    first, _, facts = question.text.partition("\n")
    return _wide(title, STICKER, tag("b", first), " " + facts if facts else None, tag("small", "Write it down, or take a photo."))


def _sticker_line(name, state):
    return _wide(split_name(name)[2], STICKER, tag("small", "Must show this number. Another number? Take a photo of it."),
                 tag("b", box_number(state, name), class_="num"))


def _wide(title, about, *content):
    return tag("li", _part(title, about), tag("div", *content, class_="wide"))


def _part(title, about):
    return tag("div", tag("b", title), tag("small", about))
