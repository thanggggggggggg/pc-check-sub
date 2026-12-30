"""Writes down what the old tool measured, asked and said in one run, in the form of a simulated PC.

A run has a main part. Before the result, the user can choose more steps: correct a point, check it again or
accept it. The list "Session and progress" of the plan has the fields of a run and of a step.
"""
import json
import os
import re
import sys

from compare import simulated, translate
from pc_check.reader.computer import Computer
from pc_check.reader.readings import read, snapshot
from pc_check.reader.sensors import cpu_temperature_or_none

CHECK, READY, EXAMPLE, WRONG_LIST = "check", "ready", "example", "wrong list"
PROGRESS = "verify_pc_progress.json"
SHORT_TEST = ["--minutes", "0.0005"]        # what the old tests use if they do not say it


class OldPC(Computer):
    """The simulated PC of an old test, for the new reader."""

    def __init__(self, pc):
        super().__init__(pc.root)
        self.pc = pc

    def has_program(self, name):
        return name in self.pc.programs

    def run(self, *command):
        answer = self.pc.run_command(*command)
        return answer() if callable(answer) else answer


def take_snapshot(pc):
    """All readings of a simulated PC. The old tests give the values of 4 devices in a finished form."""
    computer = OldPC(pc)
    taken = snapshot(lambda name: read(computer, name), "2026-12-28T12:00")
    readings = taken["readings"]
    names = [drive["name"] for drive in readings["nvme_drives"].get("value") or ()]
    readings["ssd_health"] = {"value": {name: translate.health_log(pc.use) for name in names}}
    readings["ssd_test_log"] = {"value": {name: translate.test_log(pc.ssd_tests) for name in names}}
    readings["tpm_clock"] = translate.tpm_answer(pc.tpm)
    readings["gpu_cores"] = {"value": 24064}
    readings["full_rights"] = {"value": True}
    return taken


class Listener:
    """Stands between the old tool and a simulated PC, and keeps each command with its answer."""

    def __init__(self, pc):
        self.pc, self.calls = pc, []

    def __getattr__(self, name):
        return getattr(self.pc, name)

    def run_command(self, *command):
        temperature = cpu_temperature_or_none(OldPC(self.pc))
        answer = self.pc.run_command(*command)
        self.calls.append((command, answer, temperature))
        return answer


class Part:
    """The main part of a run, or one step that the user chose. It begins at these places in the calls and the loads."""

    def __init__(self, taken, calls=0, loads=0, chosen=None):
        self.taken, self.calls, self.loads, self.chosen, self.replies = taken, calls, loads, chosen, []


def recorder(run_class, keep):
    """The class Run of the old tests, with a record of each run. keep(pc, record) takes the record."""
    saved = {}      # the progress of each simulated PC after its last run

    class RecordedRun(run_class):
        def __init__(self, pc, answer=None, args=(), stop_at=None):
            self.is_saved, self.found = _progress(pc)
            self.was_saved = saved.get(id(pc))
            self.listener, self.parts = Listener(pc), [Part(take_snapshot(pc))]
            self.start_choice, self.repeats_heat_test = None, False
            super().__init__(self.listener, answer, args, stop_at)
            saved[id(pc)] = _progress(pc)[1]
            keep(pc, _record(self, list(args or SHORT_TEST)))

        def reply(self, question=""):
            reply = super().reply(question)
            if "Your choice:" in question:
                self._choose(reply.strip().lower())
            elif "Enter = continue" in question:
                self.start_choice = "start again" if reply.strip().lower() in ("n", "no") else "continue"
            elif "Repeat the heat test?" in question:
                self.repeats_heat_test = reply.strip().lower() in ("y", "yes")
            else:
                self.parts[-1].replies.append((question, reply))
            return reply

        def _choose(self, reply):
            chosen = re.fullmatch(r"(a(?:ccept)?\s*)?(\d+)", reply)
            if chosen:
                points = _points_on_the_screen()
                point = points[int(chosen[2]) - 1]
                before = [[row.area, row.status] for row in _all_results()]
                self.parts.append(Part(take_snapshot(self.listener.pc), len(self.listener.calls), len(self.loads),
                                       (bool(chosen[1]), point, _place(point, points), before)))
    return RecordedRun


def _progress(pc):
    """Is there a progress file? And its answers and its heat test, if it can be read."""
    path = os.path.join(pc.cwd, PROGRESS)
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
            return True, {"answers": dict(data["answers"]), "heat_minutes": float(dict(data["heat"]).get("minutes", 0))}
    except (OSError, ValueError, KeyError, TypeError):
        return os.path.lexists(path), {"answers": {}, "heat_minutes": 0}


def _review():
    """The function of the old tool in which the user chooses."""
    frame = sys._getframe(1)
    while frame.f_code.co_name != "review":
        frame = frame.f_back
    return frame


def _points_on_the_screen():
    return _review().f_locals["points"]


def _all_results():
    return _review().f_globals["final_results"]()


def _place(point, points):
    """A point in words that both tools know: its status, its areas, and its place among the points of the same kind."""
    def kind(one):
        return {"status": one[0].status, "areas": sorted({row.area for row in one})}
    same = [one for one in points if kind(one) == kind(point)]
    return {**kind(point), "place": next(n for n, one in enumerate(same) if one is point)}


# ------------------------------------------------------------ The record of one run

def _record(run, arguments):
    record = {"kind": _kind(run, arguments)}
    if record["kind"] not in (CHECK, READY):
        return record
    today = run.vp.datetime.date.today()
    values, models = translate.user_list(run.vp.serial_list)
    saved = {"snapshot": run.parts[0].taken, "list": values, "answers": {}, "heat_test": None, "data_folder_ok": True}
    if record["kind"] == READY:
        saved["expected"] = {"readiness": re.findall(r"^  (OK|CHECK|MISSING) +\S", run.text, re.M)}
    else:
        saved.update(_check(run, arguments, today, models))
        models = _models_in_use(run, saved, models)
    record.update(today=today.isoformat(), quotation_models=models, run=saved, proof=_proof(run),
                  old_texts=[[row.area, row.status, row.text] for row in run.rows])
    return record


def _kind(run, arguments):
    if "--demo" in arguments:
        return EXAMPLE
    if "Please fix your serial number list" in run.text:
        return WRONG_LIST
    return READY if "--ready" in arguments else CHECK


def _check(run, arguments, today, models):
    """What the user did in a check run, and what the old tool said at its end."""
    answers = translate.answers(run.parts[0].replies, today)
    heat_test, steps = _heat_test(run, 0, arguments), [_step(run, n, arguments, today, models) for n in range(1, len(run.parts))]
    # None: the user stopped before the old tool thought about the heat test.
    old_says = "runs" if heat_test else "skipped" if "Heat test was skipped" in run.text else \
        "kept" if "Using the heat test from" in run.text or run.repeats_heat_test else None
    if heat_test and (run.repeats_heat_test or _wants_a_longer_one(run, arguments)):
        heat_test, old_says = None, "kept"
        steps.insert(0, {"action": "start the heat test", "heat_test": _heat_test(run, 0, arguments)})
    more = {"start": _start(run), "steps": steps, "damaged_answers": _damaged(run)}
    return {"answers": answers, "heat_test": heat_test, **{name: value for name, value in more.items() if value}, "expected": {
        "verdict": run.result, "heat_test": old_says, "results": [[row.area, row.status] for row in run.rows] if run.result else []}}


def _start(run):
    """None: there was no saved check. "new": the old tool refused the saved check, because another part is inside."""
    if not run.is_saved:
        return None
    if "The saved progress cannot be read" in run.text:
        return "not readable"
    if "Not the same" in run.text:
        return "new"
    return run.start_choice or "no choice"      # the user stopped before the choice


def _damaged(run):
    """Answers in the progress file that an old test changed by hand."""
    before = run.was_saved["answers"] if run.was_saved else run.found["answers"]
    return translate.user_list({name: value for name, value in run.found["answers"].items() if value != before.get(name)})[0]


def _step(run, number, arguments, today, models):
    part = run.parts[number]
    accepts, point, place, before = part.chosen
    asked = any(row.keys for row in point)
    step = {"action": "accept" if accepts else "correct" if asked else "check again", "point": place, "before": before}
    if part.replies:
        step["answers"] = translate.answers(part.replies, today)
        # The order file has the model of the quotation. So the user corrects it there.
        typed = {name: step["answers"].get(name + ".quotation_model") for name, model in models.items() if model}
        typed = {name: model for name, model in typed.items() if model and model != models[name]}
        if typed:
            step["quotation_models"] = typed
    if part.taken != run.parts[number - 1].taken:
        step["snapshot"] = part.taken
    heat_test = _heat_test(run, number, arguments)
    return {**step, "heat_test": heat_test} if heat_test else step


def _heat_test(run, number, arguments):
    """The heat test of this part of the run, or None if none ran in it."""
    ends = [(part.calls, part.loads) for part in run.parts] + [(len(run.listener.calls), len(run.loads))]
    (first, loads), (last, loads_after) = ends[number], ends[number + 1]
    if loads == loads_after:
        return None
    temperature = run.parts[number].taken["readings"]["cpu_temperature"].get("value")
    return translate.heat_test(run.listener.calls[first:last], temperature, arguments)


def _wants_a_longer_one(run, arguments):
    """The kept heat test was long enough, but the user asked for a longer one."""
    return float(SHORT_TEST[-1]) <= run.found["heat_minutes"] < float(arguments[-1])


def _models_in_use(run, saved, models):
    """The models of the quotation. The old tool remembers a corrected one, although the list still has the wrong one."""
    used = {part: run.vp.answers.get("quotation %s MODEL" % part.upper()) for part in models}
    asked = simulated.asked_by_old_tool(saved)
    return {part: used[part] if model and used[part] and part + ".quotation_model" not in asked else model
            for part, model in models.items()}


def _proof(run):
    """The proof data in the form of the new checks. The part names are compared without upper and lower case."""
    found = run.vp.found
    return {"serials": sorted([part.upper(), box, inside, status] for part, box, inside, status, _ in found("serials")),
            "signs": sorted([name, fact, status] for name, fact, status, _ in found("signs")),
            "warranties": sorted([part.upper(), ends, started, status] for part, ends, started, status, _ in found("warranties")),
            "commands": sorted(list(row) for row in found("proofs")),
            "how it is known": sorted([row.area, row.status, row.how] for row in run.rows if row.area != simulated.COUNTS_ONCE)}
