"""The verdict, the points that are not OK, and the points that the user accepted without a check."""
from typing import NamedTuple

from pc_check.checks.base import ACCEPTED, FAIL, NOT_EVALUATED, PASS, PENDING, WARN, WORST_FIRST, worst

NOT_CHECKED = (NOT_EVALUATED, PENDING)      # only a result with one of these can be accepted
OK, NOT_OK, NOT_COMPLETE = "OK", "NOT OK", "NOT COMPLETE"


class OpenPoint(NamedTuple):
    """One line in the list of what is not OK. The same text for several areas is one point."""
    status: str
    text: str
    results: tuple


def mark(result):
    """What an accepted point is remembered by."""
    return result.area, result.text


def with_accepted(results, accepted, open_names):
    """The results, with ACCEPTED for each one that the user accepted. Not while one of its questions is open."""
    return [result._replace(status=ACCEPTED) if result.status in NOT_CHECKED and mark(result) in accepted
            and not open_names.intersection(result.questions) else result for result in results]


def open_points(results):
    """What is not OK, the worst first."""
    found = {}
    for result in sorted((result for result in results if result.status != PASS), key=lambda one: WORST_FIRST.index(one.status)):
        area = "" if result.status in (PENDING, ACCEPTED) and result.questions else result.area
        found.setdefault((result.status, area, result.text), []).append(result)
    return [OpenPoint(status, text, tuple(same)) for (status, _, text), same in found.items()]


def verdict(results, open_questions=()):
    """The answer in the words of the old tool, for all results or for a group of them."""
    status = worst([result.status for result in results])
    if status == FAIL:
        return NOT_OK
    if status in NOT_CHECKED or open_questions:
        return NOT_COMPLETE
    warnings, unchecked = (len({mark(result) for result in results if result.status == wanted}) for wanted in (WARN, ACCEPTED))
    notes = ["%d WARNING%s" % (warnings, "S" * (warnings > 1))] if warnings else []
    if unchecked:
        notes.append("%d ITEM%s YOU ACCEPTED UNCHECKED" % (unchecked, "S" * (unchecked > 1)))
    return "OK, WITH " + " AND ".join(notes) if notes else OK
