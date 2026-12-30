"""Finds each difference between the old tool and the new session for one run, and looks if the user approved it."""
import collections
import concurrent.futures
import os
import pathlib
import tomllib
from typing import NamedTuple

from compare import simulated
from compare.play import Played, play_pc
from pc_check.checks import worst

APPROVED = pathlib.Path(__file__).with_name("approved.toml")
MOST_PROCESSES = 16
PROOF = "proof data"
STARTS = {None: "no saved check", "new": "another part is inside"}


class Difference(NamedTuple):
    where: str      # an area, "verdict", "point 5" of the readiness, "question gpu.slot", or a kind of proof data
    old: str
    new: str


class Compared(NamedTuple):
    pc: dict
    number: int             # of the run, from 1
    run: dict
    played: Played | None   # None for a readiness run
    found: list             # the differences that count
    proof: list             # the differences in the proof data. They count only without an approved difference


def load_approved(path=APPROVED):
    with open(path, "rb") as file:
        return tomllib.load(file)


def compare_all(order, pcs):
    """Every run of these simulated PCs. Each PC is on its own, so many can run at the same time."""
    with concurrent.futures.ProcessPoolExecutor(min(MOST_PROCESSES, os.cpu_count() or 1)) as pool:
        return [one for compared in pool.map(compare_pc, [order] * len(pcs), pcs, chunksize=4) for one in compared]


def compare_pc(order, pc):
    return [Compared(pc, number, run, played, *(_in_check(run, played) if played else (_in_readiness(order, pc, run), [])))
            for number, (run, played) in enumerate(zip(pc["runs"], play_pc(order, pc)), 1)]


def _in_readiness(order, pc, run):
    old, new = run["expected"]["readiness"], simulated.points(order, pc, run)
    return [Difference("point %d" % n, *pair) for n, pair in enumerate(_side_by_side(old, new), 1) if pair[0] != pair[1]]


def _in_check(run, played):
    """A run that ends with a stop has no result. Then only its start can be compared."""
    expected, start = run["expected"], run.get("start")
    found = [Difference("refused", "not refused", reason) for reason in played.refused]
    if start != played.start:
        found.append(Difference("start", STARTS.get(start, start), STARTS.get(played.start, played.start)))
    if expected["heat_test"] and (expected["heat_test"] != "kept") != played.needs_heat_test:
        found.append(Difference("heat test", expected["heat_test"], "needed" if played.needs_heat_test else "kept"))
    ran = sum(bool(part.get("heat_test")) for part in (run, *run.get("steps", ())))
    if ran != played.heat_tests:
        found.append(Difference("number of heat tests", str(ran), str(played.heat_tests)))
    found += _on_the_way(run, played)
    if expected["verdict"] is None:
        return found, []
    if expected["verdict"] != played.state.verdict:
        found.append(Difference("verdict", expected["verdict"], played.state.verdict))
    found += areas(simulated.as_pairs(expected["results"]), simulated.pairs_of(played.state.results))
    asked = simulated.asked_by_old_tool(run)
    found += [Difference("question " + name, "not asked", "asked") for name in sorted(played.asked - asked)]
    found += [Difference("question " + name, "asked", "not asked") for name in sorted(asked - played.asked)]
    return found, _proof(run["proof"], played.state) if "proof" in run else []


def _on_the_way(run, played):
    """The statuses before each step that the user chose. The same difference counts once."""
    olds = [step["before"] for step in run.get("steps", ()) if "before" in step]
    found = [one for old, new in zip(olds, played.before, strict=True) for one in areas(simulated.as_pairs(old), new)]
    return [one._replace(where="before a step: " + one.where) for one in dict.fromkeys(found)]


def _side_by_side(old, new):
    longest = max(len(old), len(new))
    return zip(*(words + ["nothing"] * (longest - len(words)) for words in (old, new)))


def areas(old, new):
    """The areas in which the two tools have other statuses. 'old' and 'new' are pairs of an area and a status."""
    found = []
    for area in sorted({area for area, _ in old + new}):
        before, after = ([status for where, status in pairs if where == area] for pairs in (old, new))
        if before != after:
            found.append(Difference(area, _worst_and_number(before), _worst_and_number(after)))
    return found


def _worst_and_number(statuses):
    if not statuses:
        return "no result"
    return "%s (%s)" % (worst(statuses), ", ".join("%d %s" % (n, s) for s, n in sorted(collections.Counter(statuses).items())))


def _proof(old, state):
    """It says only where proof data differs: the values can be serial numbers. The old tool does not have the text of the result."""
    findings = state.findings
    new = {"serials": [[pair.part.upper(), *pair[1:4]] for pair in findings.serials], "signs": [list(sign[:3]) for sign in findings.signs],
           "warranties": [[row.part.upper(), *row[1:4]] for row in findings.warranties],
           "commands": [list(command) for command in findings.commands],
           "how it is known": [[result.area, result.status, result.how] for result in state.results
                               if result.area != simulated.COUNTS_ONCE]}
    return [Difference("%s: %s of %s" % (PROOF, kind, row[0]), "yes" if row in old[kind] else "no", "yes" if row in new[kind] else "no")
            for kind in old for row in sorted(old[kind] + new[kind]) if old[kind].count(row) != new[kind].count(row)]


# ------------------------------------------------------------ What the user approved

def not_approved(line, found):
    """The differences that the line does not name. None: the line does not fit, because something that it names is not there."""
    allowed = {**line["areas"], **{"before a step: " + area: status for area, status in line.get("before_a_step", {}).items()}, **{"question " + name: "asked" for name in line.get("questions", ())},
               **{"question " + name: "not asked" for name in line.get("not_asked", ())},
               **({"verdict": line["verdict"]} if "verdict" in line else {})}
    rest = [one for one in found if allowed.get(one.where) != one.new]
    return rest if len(found) - len(rest) == len(allowed) else None


class Judged(NamedTuple):
    approved: dict          # name of the line -> (the line, Compared)
    opened: list            # pairs of Compared and the differences that the user did not approve
    unseen: list            # the names of the lines whose difference is not there any more


def judge(compared, lines):
    """Each line belongs to one simulated PC: the one in 'pc', or the one with the name of the line."""
    names = {line.get("pc", name): name for name, line in lines.items()}
    approved, opened = {}, []
    for one in compared:
        name = names.get(one.pc["name"])
        rest = not_approved(lines[name], one.found) if name and name not in approved and one.found else None
        if rest is not None:
            approved[name] = lines[name], one
        found = one.found + one.proof if rest is None else rest
        if found:
            opened.append((one, found))
    return Judged(approved, opened, sorted(set(lines) - set(approved)))
