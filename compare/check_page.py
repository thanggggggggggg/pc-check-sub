"""Builds the report for one saved check of a real PC. It has no script and loads nothing."""
import datetime
import difflib

from compare.page import PAGE, STYLE, count_line, escaped, result_line, table, table_row, verdict_box
from pc_check.result.files import REPORT

PRIVATE = "This page holds the real serial numbers of this PC. Only you can read the file. Do not send it to anybody."
HOW_TO_APPROVE = "Only you approve a difference. Copy its line to the file comparison-approved.toml in the folder of the check, and write " \
    "the date and the reason. If the reason is a rule that you approved before, write its name, for example S15."
WHY_ANOTHER_REPORT = (
    "The answers, the readings or the order file were changed after the check.",
    "The order file of that day was another one. Then write its name at the end of the command.",
    "A heat test that was stopped saw a hardware error (rule S17). Only the running app knew this error, so no saved file has it. "
    "Then the result on this page looks better than it was: the one in %s counts." % REPORT)
NO_REPORT = "%s is not there: NOT_EVALUATED. The check had not ended, or somebody removed the file. So nobody can say if the result on this " \
    "page is the one of that day." % REPORT


def build(compared, judged, about, lines):
    """'about' are pairs of a name and a value. 'lines' are the finished lines for the open differences."""
    opened = len(judged.opened) + len(judged.unseen)
    parts = [
        "<h1>Old tool and new app: the same answers for this PC?</h1>",
        '<p class="quiet">%s. %s</p>' % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), PRIVATE),
        verdict_box(opened, count_line(len(judged.approved), opened)),
        table(("What", "Value"), [table_row(escaped(name), escaped(value)) for name, value in about]),
        "<h2>Open differences</h2>", _open(judged, lines), "<h2>Differences that you approved</h2>", _approved(judged),
        *_about_report(compared), *_questions(compared), *_not_accepted(compared.old),
        "<h2>All results of both tools</h2>", "<p>A yellow row is a difference. The texts do not count.</p>",
        table(("Area", "Old tool", "New app"), _results(compared))]
    return PAGE % (STYLE, "\n".join(parts))


def _open(judged, lines):
    if not judged.opened and not judged.unseen:
        return "<p>None.</p>"
    rows = [table_row(escaped(one.where), escaped(one.old), escaped(one.new), "<code>%s</code>%s" % (
        escaped(line), "<p>%s</p>" % escaped(wrong) if wrong else "")) for (one, wrong), line in zip(judged.opened, lines, strict=True)]
    rows += [table_row(escaped(name), "-", "-", "The approved difference is not there. Remove its line.") for name in judged.unseen]
    return "<p>%s</p>%s" % (HOW_TO_APPROVE, table(("Where", "Old tool", "New app", "The line for it"), rows))


def _approved(judged):
    if not judged.approved:
        return "<p>None.</p>"
    return table(("Where", "Approved on", "Old tool", "New app", "Reason"), [
        table_row(escaped(one.where), escaped(line["date"]), escaped(one.old), escaped(one.new), escaped(line["reason"])) for one, line in judged.approved])


def _about_report(compared):
    """Is this the result of that day? If not: why perhaps, and each line that is another one."""
    saved, again = compared.check.report, compared.again
    if saved == again:
        return []
    if saved is None:
        return ["<h2>%s</h2>" % REPORT, "<p>%s</p>" % NO_REPORT]
    changed = [line for line in difflib.ndiff(saved.splitlines(), again.splitlines()) if line[0] in "+-"]
    return ["<h2>%s is not the result on this page</h2>" % REPORT, "<p>Possible reasons:</p>",
            "<ul>%s</ul>" % "".join("<li>%s</li>" % escaped(reason) for reason in WHY_ANOTHER_REPORT),
            table(("Line", "In"), [table_row(escaped(line[2:]), REPORT if line[0] == "-" else "the result on this page") for line in changed])]


def _questions(compared):
    """The questions that count as a difference, with their texts."""
    state, old = compared.state, compared.old
    new = {question.name: question.text for question in [*state.findings.answered, *state.questions]}
    names = [one.where.removeprefix("question ") for one in compared.found if one.where.startswith("question ")]
    rows = [table_row(escaped(name), escaped(old.asked.get(name, "-")), escaped(new.get(name, "-"))) for name in names if name in old.asked or name in new]
    rows += [table_row("without a name %d" % number, escaped(text), "The comparison does not know this question.") for number, text in enumerate(old.unknown, 1)]
    if not rows:
        return []
    return ["<h2>Questions that only one tool asked, or that have no answer</h2>",
            "<p>The old tool got no answer to a question that the app did not ask.</p>", table(("Name", "Old tool", "New app"), rows)]


def _not_accepted(old):
    if not old.not_accepted:
        return []
    return ["<h2>Accepted points that the old tool does not have</h2>", "<ul>%s</ul>" % "".join("<li>%s</li>" % escaped(area) for area in old.not_accepted)]


def _results(compared):
    """One row for each area, with every result of both tools."""
    old, new = compared.old.results, [(result.area, result.status, result.text) for result in compared.state.results]
    other = {one.where for one in compared.found}
    return [table_row(escaped(area), *("".join(result_line(*rest) for where, *rest in rows if where == area) for rows in (old, new)),
                      kind="other" if area in other else "") for area in dict.fromkeys(row[0] for row in [*new, *old])]
