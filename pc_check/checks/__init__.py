"""The checks: every rule that gives a status, the verdict, and the readiness points.

    judged = judge(Inputs(order, readings, heat_test, answers, today), accepted)

It holds all results, the open questions, the points that are not OK, the verdict, and the proof data.
Each module in PARTS checks one part.
"""
from typing import NamedTuple

from pc_check.checks import case, cooler, cpu, gpu, heat, motherboard, psu, ram, ssd, ups, whole_pc
from pc_check.checks.base import Check, Findings, Inputs, Result, no_findings, worst
from pc_check.checks.questions import CANNOT_CHECK, Question
from pc_check.checks.readiness import Point, readiness
from pc_check.checks.verdict import OpenPoint, open_points, verdict, with_accepted

__all__ = ["CANNOT_CHECK", "PARTS", "Findings", "Inputs", "Judged", "OpenPoint", "Point", "Question", "Result", "check_all", "judge",
           "open_points", "readiness", "verdict", "worst"]

PARTS = {"gpu": gpu, "ssd": ssd, "cpu": cpu, "motherboard": motherboard, "ram": ram, "psu": psu, "cooler": cooler,
         "case": case, "ups": ups}


class Judged(NamedTuple):
    results: list           # with the status ACCEPTED for each accepted one
    questions: list         # the open ones
    points: list            # what is not OK, the worst first
    verdict: str
    findings: Findings      # what the checks found, before the user accepted something


def judge(inputs, accepted=()):
    """Everything that the app says about one PC. 'accepted' holds pairs of an area and a text."""
    findings = check_all(inputs)
    results = with_accepted(findings.results, accepted, {question.name for question in findings.questions})
    return Judged(results, findings.questions, open_points(results), verdict(results, findings.questions), findings)


def check_all(inputs):
    """All findings of one PC. Every area gets a result, except one that has nothing to check."""
    findings = no_findings()
    for module in (*PARTS.values(), heat, whole_pc):
        _put_together(findings, module.check(inputs))
    if all(result.area != "PCIe" for result in findings.results):       # the GPU and the heat test share this area
        last = Check(inputs)
        last.close("PCIe")
        _put_together(findings, last.found)
    return findings


def _put_together(findings, more):
    for mine, new in zip(findings, more):
        mine.extend(new)
