"""Simulated PCs: the saved form.

A simulated PC is one JSON file: form, name, today, quotation_models (PSU and RAM), and runs. A run has the
snapshot, the values of the user's list, the answers, the heat test, data_folder_ok, and what the old tool said.
A run can also have:
  start             how the check begins: "continue" or "start again", if the user chose that. "new": the saved
                    check was refused, because another part is inside. "not readable": the saved check is damaged.
                    "no choice": the user stopped before the choice. Without it, there is no saved check.
  steps             what the user did before the result: action, point, answers, snapshot, heat_test, quotation_models
  quotation_models  they replace the ones of the simulated PC. In a step: the user corrected the order file
  damaged_answers   answers that somebody changed in the saved check
"""
import copy
import datetime
import json
import pathlib

from pc_check.checks import Inputs, readiness, worst

FORM = 1
FOLDER = pathlib.Path(__file__).resolve().parents[1] / "tests" / "old_answers"
COUNTS_ONCE = "Stability"       # the old tool lists it twice after a stop
NOT_SAVED = ("proof", "old_texts")      # only there if the old tool just ran


def with_models(order, models):
    """The order with the PSU and RAM model of the simulated PC."""
    order = copy.deepcopy(order)
    for part, model in models.items():
        order[part]["quotation_model"] = model
    return order


def order_of(order, pc, run):
    return with_models(order, run.get("quotation_models", pc["quotation_models"]))


def inputs_of(order, pc, run, answers):
    return Inputs(order_of(order, pc, run), run["snapshot"]["readings"], run["heat_test"], answers,
                  datetime.date.fromisoformat(pc["today"]))


def asked_by_old_tool(run):
    """The names of all questions that the old tool asked in this run."""
    return set(run["answers"]).union(*(step.get("answers", ()) for step in run.get("steps", ())))


def points(order, pc, run):
    """The words of the 12 readiness points."""
    return [point.word for point in readiness(inputs_of(order, pc, run, run["list"]), run["data_folder_ok"])]


def as_pairs(results):
    """Area and status of each result, sorted. Stability counts once, with its worst status."""
    results = [tuple(result) for result in results]
    pairs = [pair for pair in results if pair[0] != COUNTS_ONCE]
    stability = [status for area, status in results if area == COUNTS_ONCE]
    return sorted(pairs + ([(COUNTS_ONCE, worst(stability))] if stability else []))


def pairs_of(results):
    return as_pairs((result.area, result.status) for result in results)


def as_saved(pc):
    """The simulated PC without the values that the old tool gives only while it runs."""
    return {**pc, "runs": [{key: value for key, value in run.items() if key not in NOT_SAVED} for run in pc["runs"]]}


def save(pc, folder=FOLDER):
    path = folder / (pc["name"] + ".json")
    path.write_text(json.dumps(as_saved(pc), indent=1, ensure_ascii=True) + "\n", encoding="utf-8")


def load(name, folder=FOLDER):
    return json.loads((folder / (name + ".json")).read_text(encoding="utf-8"))


def load_all(folder=FOLDER):
    return [load(path.stem, folder) for path in sorted(folder.glob("*.json"))]
