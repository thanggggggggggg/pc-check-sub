"""The text report: the result as plain text, for a text editor or a printer. No line is longer than 78 characters."""
import itertools
import textwrap

from pc_check.checks.base import ACCEPTED
from pc_check.checks.questions import TITLES
from pc_check.checks.signs import SIGNS
from pc_check.result.parts import EVERY_PART, PAPERS, SELLER, WHOLE_PC, todo_of
from pc_check.result.tables import COLUMNS, NEW, WARRANTY, count_line, differences, numbers_of, papers, part_table, pc_table, result_of
from pc_check.result.words import PRACTICE, WORDS, YOU_ACCEPTED, name_of, said, verdict_sentence

WIDTH = 78
ON_THE_BOX, ON_THE_PART = "   On the box:  ", "   On the part: "


def report(view, when, practice):
    """'when' is the date and the time of the save."""
    points = view.state.points
    lines = ["PC check of " + when, "", view.state.verdict, *_wrap(verdict_sentence(view.state)), count_line(view, points),
             *_part(SELLER, _points(view, points)), *_part(PAPERS, _papers(view)), *_part(EVERY_PART, _parts(view)),
             *_part(WHOLE_PC, _table((38, 14, 26), [((name,), (cell.word,), (cell.small,)) for name, cell in pc_table(view).items()])),
             *_part("Serial numbers", _numbers(view)), *_part("Signs of use", _signs(view)), *_part("Warranties", _warranties(view)),
             *_part("Accepted without a check", _accepted(view, points))]
    return "\n".join([PRACTICE, "", *lines, "", PRACTICE] if practice else lines) + "\n"


def _part(heading, lines):
    lines = list(lines)
    return ["", "", heading, "-" * WIDTH, *lines] if lines else []


def _plain(text):
    """A text from outside never starts a line of its own, so nobody can write a line of the report with it."""
    return "".join(sign if sign.isprintable() else " " for sign in text)


def _wrap(text, first="", rest=""):
    return textwrap.wrap(_plain(text), WIDTH, initial_indent=first, subsequent_indent=rest, break_on_hyphens=False)


def _table(widths, rows):
    """Each row has one tuple of texts for each column. They come below each other, and a long one goes on below."""
    for row in rows:
        columns = [[line for text in texts for line in textwrap.wrap(_plain(text), width - 1, break_on_hyphens=False)] for texts, width in zip(row, widths)]
        for line in itertools.zip_longest(*columns, fillvalue=""):
            yield "".join(piece.ljust(width) for piece, width in zip(line, widths)).rstrip()


def _word(result):
    return WORDS[result.status][0]


def _points(view, points):
    for number, point in enumerate(points, 1):
        yield from _wrap("%s - %s" % (WORDS[point.status][0], name_of(point.results)), "%2d. " % number, " " * 4)
        yield from _wrap("Found: " + said(view, point.results[0]), " " * 4, " " * 8)
        if point.status == ACCEPTED:
            yield " " * 4 + YOU_ACCEPTED
        todo = todo_of(view, point.results)
        if todo:
            yield from _wrap("What to do: " + todo, " " * 4, " " * 8)


def _papers(view):
    for name, why in papers(view.order):
        yield from _wrap(name + " " + why, " - ", "   ")


def _parts(view):
    heads = [("Part",), *((question,) for question in COLUMNS.values())]
    rows = [((TITLES[part],), *((cell.word, cell.small) for cell in cells.values())) for part, cells in part_table(view).items()]
    return _table((14, 16, 16, 16, 16), [heads, *rows])


def _numbers(view):
    for pair, result in (one for part in TITLES for one in numbers_of(view, part)):
        yield from _wrap("%s: %s" % (pair.part, _word(result)))
        yield from _number(ON_THE_BOX, "not known" if pair.box == "-" else pair.box, [])
        yield from _number(ON_THE_PART, pair.inside, differences(pair))


def _number(label, number, marks):
    """A long number goes on in the next line. Below the different characters is a ^."""
    number, size = _plain(number), WIDTH - len(label)
    for start in range(0, len(number), size):
        yield (" " * len(label) if start else label) + number[start:start + size]
        below = "".join("^" if is_other else " " for is_other in marks[start:start + size]).rstrip()
        if below:
            yield " " * len(label) + below


def _signs(view):
    return _table((13, 25, 13, 27), [((TITLES[sign.part],), (sign.name,), (_word(result_of(view, TITLES[sign.part] + NEW, found)),), (found.found,))
                                     for found in view.state.findings.signs for sign in (SIGNS[found.name],)])


def _warranties(view):
    return _table((13, 13, 18, 34), [((found.part,), (_word(result_of(view, found.part + WARRANTY, found)),), (found.ends.strip("-"),), (found.started,))
                                     for found in view.state.findings.warranties])


def _accepted(view, points):
    for point in points:
        if point.status == ACCEPTED:
            yield from _wrap("%s: %s" % (name_of(point.results), said(view, point.results[0])), " - ", "   ")
