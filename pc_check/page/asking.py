"""From the first question to the result: which page comes next, and what the buttons on these pages do.

The rules are in the lists "Questions and result" and "Live heat test" of the plan. The session keeps the answers. This
part remembers only what belongs to this run of the app.
"""
from typing import NamedTuple

from pc_check.checks.base import ACCEPTED
from pc_check.checks.heat import NEED_THE_TEST
from pc_check.page import heat_screen, off_screen, question_screen, result_screen
from pc_check.page.steps import PREPARE, step_of, with_steps
from pc_check.session import Reply
from pc_check.session.question_order import BATTERY_TEST, follow_ups
from pc_check.session.session import HEAT_TEST_RUNS
from pc_check.session.views import NOT_DONE, RUNS

QUESTION, PC_OFF, RESULT, HEAT_START, HEAT_WAIT = "question", "PC off", "result", "start the heat test", "wait for the heat test"
STEPS = (QUESTION, PC_OFF, RESULT, HEAT_START, HEAT_WAIT)

ANSWERED = "You already answered this. To change it, "
IS_LAST, IS_OLDER = "press Change my last answer.", "open Result so far and press Answer again."
NOT_NEEDED = "This question is not open any more, so your answer did not count."
OLD_PAGE = "This page was old, so nothing changed."


class Refused(NamedTuple):
    """A typed text that cannot be right. The page shows it again with the reason."""
    name: str
    typed: str
    reason: str


class Asking:
    """'files' are the saved ones of the result. 'made_up' are the answers of the made-up PC, in a practice check.

    When all questions start again, a new object starts.
    """

    def __init__(self, session, files=None, made_up=None):
        self.session, self.files, self.made_up = session, files, made_up or {}
        self.last = ""              # the last question that the user answered in this run
        self.left_list = False      # the user left the PC off list with "answer now"
        self.opened = frozenset()   # what the user opened again with a button. The PC off list does not come before it
        self.refused = None
        self.confirmed = False      # the user confirmed the numbers in this run
        self.left_start = False     # the user pressed a button on "Start the heat test", which opened after the numbers
        self.without_test = False   # "Go on without it". It ends when a heat test starts

    # ------------------------------------------------------------ Which page comes now

    def step(self, state):
        question, missing = question_now(state), heat_test_is_missing(state)
        if self._asks_after_numbers(missing):
            return HEAT_START
        if question and _waits_for_the_test(question):
            if state.heat.state == RUNS:
                return HEAT_WAIT
            if missing and not self.without_test:
                return HEAT_START
        if not question:
            return RESULT
        return PC_OFF if question.pc_off and not self.left_list and question.name not in self.opened else QUESTION

    def _asks_after_numbers(self, missing):
        return missing and self.confirmed and not self.left_start

    def screen(self, state, origin, command, goes_on, practice):
        """The page that comes now. 'goes_on': this run started with "Go on"."""
        step, question, last = self.step(state), question_now(state), self.last if self.last_result(state) else ""
        if step == RESULT:
            return self.result(state, origin, practice)
        if step == HEAT_START:
            return self.start_page(state, origin, practice)
        if step == HEAT_WAIT:
            screen = heat_screen.wait_page(question, origin, last)
        elif step == PC_OFF:
            screen = off_screen.screen(state, origin, goes_on and not self.last, practice, command, last)
        else:
            refused = self.refused if self.refused and self.refused.name == question.name else Refused(question.name, None, "")
            screen = question_screen.screen(question, state, question_screen.Extra(
                origin, last, refused.typed, refused.reason, self.made_up.get(question.name)))
        opens = heat_screen.AT_THE_END if step == HEAT_WAIT else None
        return with_steps(screen, state, step_of(question), so_far=True)._replace(bar=heat_screen.bar(state, origin, opens))

    def result(self, state, origin, practice):
        """The result, or the result so far."""
        screen = result_screen.screen(state, origin, self.last if self.last_result(state) else "", self.files, practice)
        return with_steps(screen, state, step_of(question_now(state)))._replace(bar=heat_screen.bar(state, origin, heat_screen.AT_EACH_CHANGE))

    def start_page(self, state, origin, practice, by_link=False):
        """The page "Start the heat test". 'by_link': the user opened it from the bar or from a point."""
        after_numbers = self._asks_after_numbers(heat_test_is_missing(state))
        second = None if by_link else heat_screen.AFTER_NUMBERS if after_numbers else heat_screen.BEFORE_THE_END
        marked = PREPARE if after_numbers and not by_link else step_of(question_now(state))
        return with_steps(heat_screen.start_page(state, origin, second, practice), state, marked, so_far=True)

    def last_result(self, state):
        """The result that "Change my last answer" corrects. It has the same area as the question.

        None: nothing was answered in this run, the question is open now, or no result depends on it any more.
        """
        area = next((one.area for one in state.findings.answered if one.name == self.last), None)
        return next((result for result in state.results if result.area == area and self.last in result.questions), None)

    # ------------------------------------------------------------ The buttons. Each one returns what the session said

    def answer(self, state, fields):
        name, text = fields.get("question", ""), fields.get("text", "")
        question = next((one for one in state.questions if one.name == name), None)
        if not question:
            return Reply(refused=self._not_open(state, name))
        if state.heat.state == RUNS and _waits_for_the_test(question):      # it comes from an old tab
            return Reply(refused=HEAT_TEST_RUNS)
        typed = fields.get(name, "")
        value, same = fields.get("answer", typed), text == question.text
        reason = question_screen.why_not(question, value, "answer" not in fields) if same else ""
        reply = Reply(refused=reason) if reason else self.session.answer(name, value, text)
        if not reply.refused:
            self.last, self.refused = name, None
            if name in self.opened:     # for example the number on a sticker: the user has it in front of them
                self.opened = self.opened - {name} | set(follow_ups(name))
        elif same and "answer" not in fields and question_screen.has_field(question):
            self.refused = Refused(name, typed, question_screen.for_page(question, reply.refused))
            return reply._replace(mistakes={name: self.refused.reason})
        return reply

    def _not_open(self, state, name):
        if all(name != one.name for one in state.findings.answered):
            return NOT_NEEDED
        return ANSWERED + (IS_LAST if name == self.last and self.last_result(state) else IS_OLDER)

    def change_last(self, state, fields):
        result = self.last_result(state)
        if not result or fields.get("last") != self.last:
            return Reply(refused=OLD_PAGE)
        return self._open(result.area, result.text)

    def answer_again(self, _, fields):
        return self._open(fields.get("area", ""), fields.get("text", ""))

    def _open(self, area, text):
        reply = self.session.correct(area, text)
        if not reply.refused:
            self.opened = self.opened | set(reply.old_answers)
        return reply

    def accept(self, _, fields):
        return self.session.accept(fields.get("area", ""), fields.get("text", ""))

    # ------------------------------------------------------------ The heat test

    def heat_test_started(self):
        self.left_start, self.without_test = True, False


def _waits_for_the_test(question):
    """The PC can turn off for these questions, so they never come while the heat test runs."""
    return question.pc_off or question.name == BATTERY_TEST


def question_now(state):
    """The next question. While the heat test runs, one that must wait for its end comes last, and stays the saved one."""
    if state.heat.state != RUNS or not state.current or not _waits_for_the_test(state.current):
        return state.current
    return next((question for question in state.questions if not _waits_for_the_test(question)), state.current)


def heat_test_is_missing(state):
    """No heat test runs, none is done, and the user did not accept that."""
    return state.heat.state == NOT_DONE and any(result.area in NEED_THE_TEST and result.status != ACCEPTED for result in state.results)
