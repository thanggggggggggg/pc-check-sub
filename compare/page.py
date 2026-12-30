"""Builds the report: one page that opens in a browser without internet. It has no script and loads nothing."""
import datetime
import html
import pathlib

from compare.differences import STARTS

REPORT = pathlib.Path(__file__).with_name("report.html")
STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; color: #1d2430; background: #f6f7f9; margin: 0 auto; max-width: 1100px; padding: 24px }
h1 { font-size: 26px; margin: 0 0 4px } h2 { font-size: 20px; margin: 36px 0 8px } p { margin: 6px 0 }
table { border-collapse: collapse; width: 100%; background: #fff }
th, td { text-align: left; vertical-align: top; padding: 6px 10px; border: 1px solid #d9dde4 }
th { background: #eceff3 } details { background: #fff; border: 1px solid #d9dde4; margin: 4px 0 } summary { padding: 6px 10px; cursor: pointer }
details > div { padding: 4px 10px 12px } .big { font-size: 20px; font-weight: 600; padding: 12px 16px; border-left: 6px solid }
.good { border-color: #1c7c4a; background: #e8f5ee } .bad { border-color: #b3261e; background: #fdecea }
.result { margin: 0 0 4px } .result b { font-size: 12px; padding: 1px 6px; border-radius: 3px; background: #e4e7ec; white-space: nowrap }
.result b.PASS { background: #d8efe1 } .result b.FAIL { background: #f8d2cf } .result b.WARN { background: #fbe8b8 }
tr.other td { background: #fff6d6 } .quiet { color: #5a6472 } td a { overflow-wrap: anywhere }
"""
PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Comparison report</title><style>%s</style></head>
<body>
%s
</body></html>
"""
RUN = """<details class="pc" id="%s"%s><summary><strong>%s</strong>: old tool %s, new app %s <span class="quiet">(%s)</span></summary>
<div>%s</div></details>"""
ACTIONS = {"accept": "accepts the point", "correct": "corrects the point", "check again": "checks the point again",
           "start the heat test": "starts a new heat test"}


def escaped(value):
    return html.escape(str(value))


def table(head, rows):
    return "<table><tr>%s</tr>%s</table>" % ("".join("<th>%s</th>" % escaped(name) for name in head), "".join(rows))


def table_row(*cells, kind=""):
    return "<tr%s>%s</tr>" % (' class="%s"' % kind if kind else "", "".join("<td>%s</td>" % cell for cell in cells))


def summary(judged, problems):
    """The line that decides: is something open?"""
    opened = sum(len(found) for _, found in judged.opened) + len(judged.unseen)
    return count_line(len(judged.approved), opened) + (", %d PROBLEMS" % problems if problems else "")


def count_line(approved, opened):
    return "%d approved differences, %d open differences" % (approved, opened)


def verdict_box(is_bad, line):
    return '<p class="big %s">%s</p>' % ("bad" if is_bad else "good", escaped(line))


def write(compared, judged, about, problems=0, path=REPORT):
    """'about' are pairs of a name and a value for the first table, 'problems' is their number. Return the path."""
    is_bad = bool(judged.opened or judged.unseen or problems)
    parts = [
        "<h1>Old tool and new app: the same answers?</h1>",
        '<p class="quiet">%s. Every simulated PC has made-up serial numbers.</p>' % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        verdict_box(is_bad, summary(judged, problems)),
        table(("What", "Value"), [table_row(escaped(name), escaped(value)) for name, value in about]),
        "<h2>Open differences</h2>", _open(judged), "<h2>Differences that you approved</h2>", _approved(judged),
        "<h2>Every simulated PC</h2>",
        "<p>Open a line to see all results of both tools. A yellow row is a difference.</p>",
        *(_run(one, _names(one, judged), any(other is one for other, _ in judged.opened)) for one in compared)]
    path.write_text(PAGE % (STYLE, "\n".join(parts)), encoding="utf-8")
    return path


def _names(one, judged):
    return [name for name, (_, other) in judged.approved.items() if other is one]


def _open(judged):
    if not judged.opened and not judged.unseen:
        return "<p>None.</p>"
    rows = [table_row(_link(one), escaped(where), escaped(old), escaped(new)) for one, found in judged.opened for where, old, new in found]
    rows += [table_row(escaped(name), "the approved difference is not there", "-", "-") for name in judged.unseen]
    return table(("Simulated PC", "Where", "Old tool", "New app"), rows)


def _approved(judged):
    rows = []
    for name, (line, one) in sorted(judged.approved.items(), key=lambda item: (item[0][0], int(item[0][1:]) if item[0][1:].isdigit() else 0)):
        what = "".join("<p>%s: %s &rarr; %s</p>" % tuple(map(escaped, found)) for found in one.found) + _with_it(one)
        rows.append(table_row(escaped(name), escaped(line["date"]), what, escaped(line["reason"]), _link(one)))
    return table(("No.", "Approved on", "Old tool and new app", "Reason", "Simulated PC"), rows)


def _with_it(one):
    """The proof data that differs together with an approved difference. It does not count, but it is shown."""
    places = sorted({found.where for found in one.proof})
    return '<p class="quiet">With it: %s</p>' % escaped("; ".join(places)) if places else ""


def _title(one):
    runs = len(one.pc["runs"])
    return one.pc["name"] + (", run %d of %d" % (one.number, runs) if runs > 1 else "")


def _link(one):
    return '<a href="#%s">%s</a>' % (_id(one), escaped(_title(one)))


def _id(one):
    return escaped("%s-run-%d" % (one.pc["name"], one.number))


def _run(one, names, is_open):
    old, new = (one.run["expected"].get("verdict"), one.played.state.verdict) if one.played else ("readiness", "readiness")
    if one.played and old is None:
        old = new = "stopped before the result"
    words = (["approved difference " + ", ".join(names)] if names else []) + (["open difference"] if is_open else [])
    content = table(("Point", "Old tool", "New app"), _points(one)) if not one.played else \
        "<p>%s</p>%s%s" % (_story(one.run), _found(one), table(("Area", "Old tool", "New app"), _results(one)))
    return RUN % (_id(one), " open" if is_open else "", escaped(_title(one)), escaped(old), escaped(new), " and ".join(words) or "the same", content)


def _found(one):
    return "".join("<p>Difference: %s: %s &rarr; %s</p>" % tuple(map(escaped, found)) for found in one.found + one.proof)


def _points(one):
    other = {found.where: found.new for found in one.found}
    return [table_row(str(number), escaped(old), escaped(other.get("point %d" % number, old)), kind="other" if "point %d" % number in other else "")
            for number, old in enumerate(one.run["expected"]["readiness"], 1)]


def _results(one):
    """One row for each area, with every result of both tools. The new app puts a stopped run together too, but it does not count."""
    if one.run["expected"]["verdict"] is None:
        return []
    old = one.run.get("old_texts") or [[*pair, ""] for pair in one.run["expected"]["results"]]
    new = [(result.area, result.status, result.text) for result in one.played.state.results]
    other = {found.where for found in one.found}
    return [table_row(escaped(area), *("".join(result_line(*rest) for where, *rest in rows if where == area) for rows in (old, new)),
                 kind="other" if area in other else "") for area in dict.fromkeys(row[0] for row in [*new, *old])]


def result_line(status, text):
    return '<p class="result"><b class="%s">%s</b> %s</p>' % (status, status, escaped(text))


def _story(run):
    """What the user does in this run, in words."""
    start = run.get("start")
    words = ["Start: %s." % STARTS.get(start, start), "Heat test at the start: %s." % (run["expected"]["heat_test"] or "not reached")]
    for step in run.get("steps", ()):
        point = step.get("point")
        what = " %s (%s)" % (" and ".join(point["areas"]), point["status"]) if point else ""
        models = ", corrects the quotation model in the order file and starts the app again" if step.get("quotation_models") else ""
        words.append("Then the user %s%s%s." % (ACTIONS[step["action"]], what, models))
    if run["expected"]["verdict"] is None:
        words.append("Then the user stops, so there is no result to compare.")
    return escaped(" ".join(words))
