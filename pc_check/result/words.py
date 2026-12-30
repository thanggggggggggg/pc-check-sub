"""The words of the result: for each status, for the verdict, for the name of a point, and for what is still open.

The page and both saved files use them, so all three say the same.
"""
from typing import NamedTuple

from pc_check.checks.base import ACCEPTED, FAIL, NOT_EVALUATED, PASS, PENDING, WARN
from pc_check.checks.heat import AREAS as HEAT_AREAS
from pc_check.checks.questions import TITLES, split_name
from pc_check.checks.verdict import NOT_CHECKED, NOT_COMPLETE, NOT_OK, OK
from pc_check.checks.whole_pc import EXTRA_DRIVE
from pc_check.session.question_order import COMPARED, open_box_question
from pc_check.session.views import RUNS, State

PRACTICE = "PRACTICE: this PC is not being checked. All values are made up."
WORDS = {PASS: ("OK", "word good"), FAIL: ("NOT OK", "word bad"), NOT_EVALUATED: ("NOT CHECKED", "word warn"),
         PENDING: ("LATER", "word warn"), WARN: ("WARNING", "word warn"), ACCEPTED: ("ACCEPTED", "word warn")}
SENTENCES = {
    OK: 'Every answer has proof. For "Looks new?", look how strong the proof is.',
    NOT_OK: "Do not accept or pay for the PC yet. Show this list to the seller."}
WITH_NOTES = "No problem was found. Read the notes first."
ONLY_UPS = "Only the UPS is left. Start the app again when it is here."
NO_PROOF = "Some answers have no proof yet. Do the open steps, or accept a point that nobody can check."
BOX_FIRST, STILL_OPEN = "Read the box first.", "The question is still open."
TEST_RUNS = "The heat test runs. Its result comes at the end."
NOT_COMPARED = "not checked"        # in place of the number inside, if the PC did not tell it
YOU_ACCEPTED, ONLY_ACCEPTED = "You accepted this without a check.", "Not checked"


class View(NamedTuple):
    """What the page and the files show: one state of the session, and what nobody may see yet."""
    order: dict
    state: State
    hidden: frozenset       # see texts_to_hide()
    open_names: frozenset   # of the questions


def view_of(order, state):
    return View(order, state, texts_to_hide(state), frozenset(question.name for question in state.questions))


def verdict_sentence(state):
    if state.verdict != NOT_COMPLETE:
        return SENTENCES.get(state.verdict, WITH_NOTES)
    if state.questions:
        return "1 question is open." if state.questions_left == 1 else "%d questions are open." % state.questions_left
    return ONLY_UPS if {result.status for result in state.results if result.status in NOT_CHECKED} == {PENDING} else NO_PROOF


def texts_to_hide(state):
    """The numbers inside the parts whose number on the box is still a question. Nobody may copy them from a page.

    A wrong SSD is an extra drive. So while the number on the SSD box is open, no line about an extra drive is shown.
    """
    titles = {TITLES[part] for part in COMPARED if open_box_question(state.questions, part)}
    numbers = {pair.inside for pair in state.findings.serials if pair.part in titles and pair.inside != NOT_COMPARED}
    return frozenset(numbers | ({EXTRA_DRIVE} if TITLES["ssd"] in titles else set()))


def is_heat(area):
    """A result of the heat test. Only a new heat test can check it again."""
    return area in HEAT_AREAS


def name_of(results):
    """The name of a point. Only the points of the UPS have several areas."""
    area = results[0].area
    if len({result.area for result in results}) > 1:
        return TITLES["ups"]
    part = area.removesuffix(" new")
    return area if part not in TITLES.values() else part + (" new or used" if part != area else " model")


def questions_of(results):
    return {name for result in results for name in result.questions}


def open_text(names):
    """What a result says while these questions of it are open. The box comes first: then the page can show the number inside."""
    return BOX_FIRST if any(split_name(name)[0] in COMPARED and ".box_serial" in name for name in names) else STILL_OPEN


def waits_for_test(state, result):
    """The heat test runs, and this result is not known before its end."""
    return state.heat.state == RUNS and is_heat(result.area) and result.status in NOT_CHECKED


def is_secret(view, result):
    """Does it hold a number that nobody may see yet? Then it also has no button: the button would send the text."""
    return any(secret in text for secret in view.hidden for text in (result.text, result.todo))


def said(view, result):
    """The text of this result. While it waits for an answer or for the heat test, it says only that."""
    if waits_for_test(view.state, result):
        return TEST_RUNS
    waits_for = view.open_names.intersection(result.questions) if result.status in NOT_CHECKED else ()
    if waits_for:
        return open_text(waits_for)
    return BOX_FIRST if is_secret(view, result) else result.text
