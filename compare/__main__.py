"""Runs the old tool and the new session on every simulated PC, and lists every difference.

    python3.12 -m compare                with the order file order.toml
    python3.12 -m compare FILE           with another order file
    python3.12 -m compare --save         also save the simulated PCs and the old answers for the new tests
    python3.12 -m compare --check data/orders/order          compare one saved check of a real PC
    python3.12 -m compare --check data/orders/order FILE     the same with another order file

It writes the report compare/report.html, and fails while a difference is open. Without verify_pc.py and its
tests, it uses the saved answers. The report of a saved check is comparison.html in the folder of the check.
"""
import argparse
import json
import pathlib
import sys

from compare import differences, old_tool, one_check, page, simulated
from pc_check.order import OrderError, load_order

DEFAULT = pathlib.Path(__file__).resolve().parents[1] / "order.toml"


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="python3.12 -m compare", description="Compare the old tool with the new app.")
    parser.add_argument("file", nargs="?", default=DEFAULT, help="the order file (default: order.toml of this project)")
    parser.add_argument("--save", action="store_true", help="save the simulated PCs with the answers of the old tool")
    parser.add_argument("--check", metavar="FOLDER", type=pathlib.Path, help="compare the saved check of a real PC in this folder")
    options = parser.parse_args(arguments)
    if options.save and options.check:
        parser.error("--save and --check do not work together")
    try:
        order = load_order(options.file)
    except OrderError as error:
        print("The order file %s is refused.\n%s" % (options.file, error), file=sys.stderr)
        return 1
    name = pathlib.Path(options.file).name
    return one_check.main(order, name, options.check) if options.check else report(order, options.save, name)


def report(order, save, order_name, path=page.REPORT):
    pcs, about, problems = _pcs(save)
    compared = differences.compare_all(order, pcs)
    judged = differences.judge(compared, differences.load_approved())
    about = [("Order file", order_name), ("Compared", _count(compared)), *about, *(("Problem", problem) for problem in problems)]
    for name, value in about:
        print("%s: %s" % (name, value))
    print("\n".join(_lines(judged)))
    opened = sum(len(found) for _, found in judged.opened) + len(judged.unseen)
    print("Report: %s" % page.write(compared, judged, about, len(problems), path))
    print(page.summary(judged, len(problems)))
    return 1 if opened or problems else 0


def _pcs(save):
    """The simulated PCs, pairs of a name and a value for the report, and the problems."""
    if not old_tool.is_there():
        pcs = simulated.load_all()
        return pcs, [("Old tool", "not there, so its saved answers for %d simulated PCs are used" % len(pcs)),
                     ("Not compared", "the proof data and the old texts, because they are not in the saved answers")], []
    pcs, left_out, problems = old_tool.simulated_pcs()
    if save:
        _save(pcs)
    return pcs, [("Old tool", "ran on %d simulated PCs" % len(pcs)), (
        "Compared by tests/ only", "%d runs with a mistake in the user's list, %d examples" % (
            left_out[old_tool.WRONG_LIST], left_out[old_tool.EXAMPLE]))], problems + _old_answers_changed(pcs)


def _count(compared):
    old = [one for one in compared if "." in one.pc["name"]]     # the name of an old test has a dot
    ready = sum(one.played is None for one in old)
    session = sum(one.played is not None and _needs_session(one.run) for one in old)
    return "%d check runs (%d of them with a stop, a correction, an accepted point or a saved check) and %d readiness runs of the old " \
        "tests, and %d more cases" % (len(old) - ready, session, ready, len(compared) - len(old))


def _needs_session(run):
    return "start" in run or "steps" in run or run["expected"]["verdict"] is None


def _lines(judged):
    for name, (line, one) in judged.approved.items():
        yield from ("  approved %-4s %s: old %s, new %s" % (name, *found) for found in one.found)
        yield "                on %s: %s" % (line["date"], line["reason"])
        with_it = {found.where for found in one.proof if "how it is known" not in found.where}
        yield from ("                with it: " + where for where in sorted(with_it))
    for one, found in judged.opened:
        yield from ("  OPEN %s, run %d, %s: old %s, new %s" % (one.pc["name"], one.number, *difference) for difference in found)
    yield from ("  OPEN %s: the approved difference is not there" % name for name in judged.unseen)


def _save(pcs):
    simulated.FOLDER.mkdir(parents=True, exist_ok=True)
    for path in simulated.FOLDER.glob("*.json"):
        path.unlink()
    for pc in pcs:
        simulated.save(pc)
    print("Saved %d simulated PCs in %s" % (len(pcs), simulated.FOLDER))


def _old_answers_changed(pcs):
    now, saved = ({pc["name"]: _comparable(simulated.as_saved(pc)) for pc in some} for some in (pcs, simulated.load_all()))
    return ["The saved PC %s is not the one of the old tool and of the reader. Save them with --save" % name
            for name in sorted(now.keys() | saved.keys()) if now.get(name) != saved.get(name)]


def _comparable(value):
    """The number of samples depends on the speed of this computer. So only the different samples count, without their number."""
    if isinstance(value, dict):
        same = {name: _comparable(one) for name, one in value.items() if name != "samples"}
        return {**same, "samples": {json.dumps(one, sort_keys=True) for one in value["samples"]}} if "samples" in value else same
    return [_comparable(one) for one in value] if isinstance(value, list) else value


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")       # for a terminal that is not UTF-8
    sys.exit(main())
