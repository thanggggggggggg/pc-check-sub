"""The parts of the result as HTML. The page and the saved page use the same ones.

The page gives a function for its buttons. The saved page gives none, so it has no button.
"""
import itertools

from pc_check.checks.base import ACCEPTED, FAIL
from pc_check.checks.questions import TITLES
from pc_check.checks.signs import SIGNS, sign_text
from pc_check.checks.verdict import NOT_OK, OK
from pc_check.checks.warranty import usual_time
from pc_check.html import join, lead, outside_link, tag
from pc_check.result.by_hand import RUN, model_steps, serial_steps
from pc_check.result.tables import (COLUMNS, MODEL, NEW, SERIAL, WARRANTY, WHY_SO_STRONG, count_line, differences, numbers_of, ordered,
                                    papers, part_table, pc_table, result_of, strength)
from pc_check.result.words import (BOX_FIRST, ONLY_ACCEPTED, WORDS, YOU_ACCEPTED, is_secret, name_of, said, verdict_sentence,
                                   waits_for_test)

SELLER, PAPERS = "Show this list to the seller", "Keep these papers"
EVERY_PART, WHOLE_PC, YOURSELF, MEANING = ("Every part, four questions", "Installed and working?", "Check this app yourself",
                                           "What the words mean")
BY_HAND = "Check it yourself"
MADE_UP = "Practice: these values are made up, so the commands show other ones on this PC."
MEANINGS = (
    ("Measured:", "the app read it from the part. The strongest proof."),
    ("You looked:", "you answered by eye. It is as good as the look."),
    ("Looks new:", "no sign of use was found. Nobody can prove more."),
    ("Strong, medium or weak proof:", "the part counts its own use, keeps some traces, or shows only a date or your look."))


def no_buttons(_):
    """For the saved page."""


def part(heading, *content):
    return join(tag("h2", heading), *content)


def panel(view, heading, points, when, *more):
    """The verdict. 'heading' is it as a heading, and 'when' is the date and the time of the files, or ""."""
    look = {OK: "verdict pass", NOT_OK: "verdict fail"}.get(view.state.verdict, "verdict")
    count = " ".join(text for text in (count_line(view, points), when and when + ".") if text)
    return tag("section", heading, lead(verdict_sentence(view.state)), tag("p", count), *more, class_=look)


def seller_list(view, points, buttons=no_buttons):
    """What is not OK, the worst first. buttons(results) are the ones of a point."""
    return part(SELLER, tag("ol", *(_point(view, point, buttons) for point in points), class_="points")) if points else None


def _point(view, point, buttons):
    (word, look), results = WORDS[point.status], point.results
    text, todo = said(view, results[0]), todo_of(view, results)
    secret = any(is_secret(view, result) for result in results)
    controls = None if secret else buttons(results)
    return tag("li", tag("div", tag("b", word, class_=look), tag("small", ONLY_ACCEPTED) if point.status == ACCEPTED else None),
               tag("div", tag("b", name_of(results)), tag("p", BOX_FIRST if secret else text),
                   tag("p", YOU_ACCEPTED) if point.status == ACCEPTED else None,
                   tag("p", "What to do: " + todo, class_="soft") if todo else None),
               tag("div", controls, class_="row") if controls else None)


def todo_of(view, results):
    """What would fix this point. Nothing, while it waits for the heat test or while nobody may see its text."""
    if waits_for_test(view.state, results[0]) or any(is_secret(view, result) for result in results):
        return ""
    return " ".join(dict.fromkeys(result.todo for result in results if result.todo))


def papers_to_keep(order):
    return part(PAPERS, tag("div", *(tag("p", tag("b", name), " " + why) for name, why in papers(order)), class_="card"))


# ------------------------------------------------------------ The table of the parts

def every_part(view, buttons=no_buttons, above=None):
    """One row for each part. 'above' comes before the table."""
    names = tag("div", *(tag("span", text) for text in ("Part", *COLUMNS.values(), "")), class_="names", aria_hidden="true")
    rows = (_part_row(view, name, cells, buttons) for name, cells in part_table(view).items())
    return part(EVERY_PART, tag("p", "Open a part to see the proof."), above, tag("div", names, *rows, class_="grid"))


def _part_row(view, name, cells, buttons):
    boxes = {MODEL: _model, SERIAL: _serial, NEW: _signs, WARRANTY: _warranty}
    return tag("details", tag("summary", tag("b", TITLES[name]), *(_cell(cells[end], question) for end, question in COLUMNS.items())),
               tag("div", *(boxes[end](view, name, cells[end], buttons) for end in COLUMNS), class_="proof"),
               open=any(cell.status == FAIL for cell in cells.values()))


def _cell(cell, question=""):
    """'question' is only read out, or shown in a narrow window: the names of the columns are above the table."""
    return tag("span", tag("span", question + " ", class_="unseen") if question else None, tag("b", cell.word, class_=cell.look), " ",
               tag("small", cell.small))


def _results(view, results, buttons):
    """Each result with its word, its text and its button."""
    return tag("ul", *(_line(view, result, buttons) for result in results), class_="found") if results else None


def _line(view, result, buttons, *before):
    word, look = WORDS[result.status]
    return tag("li", *before, tag("p", tag("b", word, class_=look), " ", said(view, result)), _button(view, result, buttons))


def _button(view, result, buttons):
    return None if is_secret(view, result) else buttons((result,))


def _facts(*pairs):
    return tag("dl", *(join(tag("dt", name), tag("dd", value)) for name, value in pairs if value))


def _steps(steps):
    return tag("ul", *(tag("li", RUN, tag("span", step.removeprefix(RUN), class_="num")) if step.startswith(RUN) else tag("li", step) for step in steps))


def _model(view, name, cell, buttons):
    return tag("div", tag("h3", COLUMNS[MODEL]), _facts(("Ordered", ordered(view, name)), ("Found", _results(view, cell.results, buttons)),
                                                        (BY_HAND, _steps(model_steps(view.order, name)))))


def _serial(view, name, _, buttons):
    lines = [_line(view, result, buttons, _numbers(view, pair)) for pair, result in numbers_of(view, name)]
    return tag("div", tag("h3", COLUMNS[SERIAL]), tag("ul", *lines, class_="found"), _facts((BY_HAND, _steps(serial_steps(name)))))


def _numbers(view, pair):
    """Both numbers below each other. The one inside waits until the user has read the box."""
    title = pair.part + ": " if pair.part not in TITLES.values() else ""      # the RAM has two sticks
    marks = differences(pair)
    inside = tag("p", BOX_FIRST) if pair.inside in view.hidden else _number(pair.inside, marks)
    return _facts((title + "S/N on the box", _number("not known" if pair.box == "-" else pair.box, [] if pair.inside in view.hidden else marks)),
                  (title + "S/N on the part", inside))


def _number(text, marks):
    """The number, with the marker on the characters that are different."""
    pieces = [("".join(sign for sign, _ in group), is_other) for is_other, group in
              itertools.groupby(zip(text, marks or [False] * len(text)), key=lambda one: one[1])]
    return tag("p", *(tag("mark", piece) if is_other else piece for piece, is_other in pieces), class_="num")


def _signs(view, name, cell, buttons):
    """Each sign of use. A result without a sign is there as a text."""
    area, proof = TITLES[name] + NEW, strength(name)
    signs = [sign for sign in view.state.findings.signs if SIGNS[sign.name].part == name]
    texts = {sign.text for sign in signs}
    heads = ("Sign of use", "Found", "New looks like", "Used looks like", BY_HAND)
    rows = [tag("tr", *(tag("td", content, data_name=head) for head, content in zip(heads, _sign_row(view, result_of(view, area, sign), sign, buttons))))
            for sign in signs]
    return tag("div", tag("h3", COLUMNS[NEW]), tag("p", tag("b", proof + " proof."), " " + WHY_SO_STRONG[proof]),
               tag("table", tag("thead", tag("tr", *(tag("th", head, scope="col") for head in heads))), tag("tbody", *rows)) if rows else None,
               _results(view, [result for result in cell.results if result.text not in texts], buttons), class_="wide")


def _sign_row(view, result, found, buttons):
    sign, (word, look), text = SIGNS[found.name], WORDS[result.status], said(view, result)
    return (tag("b", sign.name), join(tag("p", tag("b", word, class_=look), " ", _capital(found.found) if text == result.text else text),
                                      _button(view, result, buttons)),
            *(_capital(sign_text(view.order, text)) for text in (sign.fresh, sign.used, sign.check)))


def _capital(text):
    return text[:1].upper() + text[1:]


def _warranty(view, name, cell, buttons):
    page = view.state.warranty_pages[name]
    return tag("div", tag("h3", COLUMNS[WARRANTY]), _facts(
        ("Usual full time", usual_time(view.order[name])), ("Found", _results(view, cell.results, buttons)),
        ("Page of the maker", join(outside_link(page["link"], page["page"]), " (new tab, needs internet)")), ("Note", page["note"].strip() and tag("p", page["note"].strip()))),
        class_="wide")


# ------------------------------------------------------------ The whole PC, the commands, and the words

def whole_pc(view, buttons=no_buttons):
    rows = (tag("details", tag("summary", tag("span", name), _cell(cell)), tag("div", _results(view, cell.results, buttons), class_="proof"),
                open=cell.status == FAIL) for name, cell in pc_table(view).items())
    return part(WHOLE_PC, tag("div", *rows, class_="grid pc"))


def check_yourself(view, practice):
    """Commands of other programs that show the same values."""
    commands = view.state.findings.commands
    if not commands:
        return None
    cards = [tag("div", tag("p", tag("b", one.what + "."), " It must show: " + one.shows), tag("div", tag("span", one.command, class_="num"), class_="command"),
                 class_="card") for one in commands]
    return part(YOURSELF, tag("p", "Type the command in a terminal. Another program shows the same value. If it does not, stop and ask."),
                tag("p", tag("b", MADE_UP)) if practice else None, *cards)


def meaning():
    return part(MEANING, tag("div", *(tag("p", tag("b", word), " " + text) for word, text in MEANINGS), class_="card"))
