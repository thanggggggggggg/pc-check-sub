"""One whole check of one PC: its answers, its accepted points, its heat test, and its progress file.

Only the session changes these, behind one lock. It never decides a status: the checks do that.
The rules are in the list "Session and progress" of the plan.
"""
import datetime
import json
import math
import pathlib
import threading

from pc_check.checks import Inputs, check_all, judge, readiness
from pc_check.checks.base import ACCEPTED, PASS, WARN
from pc_check.checks.heat import AREAS, can_be_kept, error_lines, measured, warnings, with_errors
from pc_check.checks.identity import parts_inside, replaced
from pc_check.checks.verdict import NOT_CHECKED, mark
from pc_check.reader.readings import snapshot
from pc_check.session import answers, numbers, views
from pc_check.session.files import can_write, free_name, save_file
from pc_check.session.heat_run import END_SECONDS, STOPPED, Clock, HeatRun
from pc_check.session.progress import Answer, NotReadable, Progress, as_text, load
from pc_check.session.question_order import PLACE, follow_ups, in_order, next_question
from pc_check.session.reader_link import ReaderGone
from pc_check.session.views import Reply

CHOOSE_FIRST = "First choose if you want to continue the saved check or start again"
NOTHING_TO_CHOOSE = "There is no saved check to continue"
NOT_THERE = "This point is not there any more"
NOT_OPEN = "This question is not open. To change its answer, correct its point"
OTHER_QUESTION = "The question changed in the meantime. Read it again"
NO_QUESTION = "This point has no question. You can check it again"
WAS_CHECKED = "You can only accept a point that was not checked. This one was checked"
ALREADY_ACCEPTED = "You already accepted this point"
ANSWER_FIRST = "This point still has an open question. Answer it first"
HEAT_TEST_RUNS = "The heat test runs. Wait until it is done, or stop it"
NO_HEAT_TEST_RUNS = "No heat test runs"
APP_ENDS = "The app ends, so nothing is checked again"
WRONG_LENGTH = "The heat test needs a length of more than 0 minutes"
WRONG_NUMBERS = "Nothing is saved, because a number cannot be right"


class Session:
    """'pc' answers for the PC: a ReaderLink or a SimulatedPC. 'listed' are the values of the user's list.

    'load_programs' is the number of programs that keep the CPU busy in the heat test: one for each CPU core of
    a real PC, and 0 for a practice check. The first measurement can raise ReaderGone.
    """

    def __init__(self, order, pc, folder, listed, load_programs, practice=False, now=datetime.datetime.now, clock=None):
        self.order, self.pc, self.folder, self.practice = order, pc, pathlib.Path(folder), practice
        self.listed = {name: value.strip() for name, value in listed.items() if value.strip()}
        self.load_programs, self.now, self.clock = load_programs, now, clock or Clock()
        self.lock, self.path = threading.RLock(), self.folder / "progress.json"
        self.unsaved_snapshots, self.not_saved, self.reader_gone = [], "", ""
        self.heat_run, self.last_run, self.heat_changes = None, None, 0     # the running heat test, and the last one that was started
        self.when_heat_test_ended = lambda: None    # the app puts its function here. It is called without the lock of the session
        self.ends = False       # the app ends, so no heat test starts any more
        self.readings, self.progress = {}, Progress({}, {})
        self._measure()
        self._start_from_beginning()
        self.waiting = self._saved_check()      # the saved progress, until the user chose
        self.saved_date = self.waiting.saved if self.waiting else ""

    # ------------------------------------------------------------ After a start

    def _saved_check(self):
        try:
            saved = load(self.path)
        except NotReadable as reason:
            self.start_reason = str(reason)
            return None
        if saved and self._other_part_inside(saved.parts, "in the check of " + saved.saved.replace("T", " ")):
            return None
        return saved

    def _other_part_inside(self, before, when):
        """Say it if a part is not the same as before."""
        other = replaced(before, parts_inside(self._inputs()))
        if other:
            self.start_reason = "Another part is inside (%s) than %s, so all questions start again" % (" and ".join(other), when)
        return bool(other)

    def _start_from_beginning(self):
        """Forget all answers, all accepted points and the heat test. The user's list stays."""
        if self.heat_run:
            self._end_heat_run()
        self.progress = Progress(parts=parts_inside(self._inputs()), listed=dict(self.listed))
        self.old_answers, self.start_reason = {}, ""
        self.heat_kept, self.heat_problem, self.heat_changes = False, "", self.heat_changes + 1

    def continue_check(self):
        """Go on with the saved check. Only what is open, not OK or not checked is asked again."""
        with self.lock:
            if not self.waiting:
                return Reply(refused=NOTHING_TO_CHOOSE)
            saved, self.waiting = self.waiting, None
            saved.parts = {**saved.parts, **self.progress.parts}
            self.progress = saved
            self._keep_heat_test()
            answers.take_list(saved, self.listed, follow_ups)
            if saved.confirmed != self.listed:      # a line of the list changed, or it cannot be used any more
                saved.confirmed = None
            answers.ask_again(saved, self._settle().findings)
            return self._done()

    def _keep_heat_test(self):
        record, self.heat_kept = self.progress.heat_test, True
        if record and not can_be_kept(self.order, record, self.progress.accepted, self._today()):
            self.heat_problem = "The heat test of %s is not used again: it was too short, or something in it was not OK" % (
                self.progress.heat_test_done.replace("T", " "))
            self._forget_heat_test()

    def start_again(self):
        """Forget everything and start from the beginning, also in the middle of a check."""
        with self.lock:
            self.waiting, self.saved_date = None, ""
            self._start_from_beginning()
            return self._done()

    # ------------------------------------------------------------ Questions

    def answer(self, name, value, text=None):
        """Take the answer to an open question. 'text' is the question that the user saw: if it changed, the answer does not count."""
        with self.lock:
            question = next((one for one in self._judged().questions if one.name == name), None)
            refused = self._must_choose() or ("" if question else NOT_OPEN)
            if not refused and text not in (None, question.text):
                refused = OTHER_QUESTION
            if not refused:
                value, refused = answers.read_answer(self.order, question, value, self._today())
            if refused:
                return Reply(refused=refused)
            self.progress.answers[name] = Answer(value, answers.seen_text(question))
            self.old_answers.pop(name, None)
            return self._done()

    def save_numbers(self, fields):
        """Take all numbers of the user at once, and remember that the user confirmed them. 'fields': name of a question -> text."""
        with self.lock:
            refused, reasons = self._must_choose(), None
            if not refused:
                values, reasons = numbers.read(self.order, fields, self._today())
                refused = WRONG_NUMBERS if reasons else ""
            if refused:
                return Reply(refused=refused, mistakes=reasons)
            numbers.save(self.order, self.progress, values)
            self.progress.looked_up = {}        # the user confirmed each number together with its warranty
            self.old_answers = {name: old for name, old in self.old_answers.items() if name not in values}
            self.progress.confirmed = dict(self.listed)
            return self._done()

    def correct(self, area, text):
        """Open all questions of this point or result again. The reply has the old answers."""
        with self.lock:
            point = self._point(area, text)
            names = sorted({name for result in point for name in result.questions}, key=PLACE.get)
            refused = self._must_choose() or ("" if point else NOT_THERE) or ("" if names else NO_QUESTION)
            if refused:
                return Reply(refused=refused)
            given = answers.counting(self.progress)
            texts = {one.name: answers.seen_text(one) for one in self._judged().findings.answered}
            old = {name: given[name] for name in names if name in given}
            self._open(names, given, texts)
            answers.end_marks(self.progress, point)
            self.progress.question = names[0]
            return self._done()._replace(old_answers=old)

    def _open(self, names, given, texts):
        """Open these questions again, and remember their answers, so the page can show them."""
        for name in names:
            answers.open_question(self.progress, name)
        self.old_answers.update({name: (given[name], texts[name]) for name in names if name in given})

    def accept(self, area, text):
        """Accept a point that nobody can check. All its areas count."""
        with self.lock:
            point = self._point(area, text)
            refused = self._must_choose() or ("" if point else NOT_THERE) or self._why_not_accepted(point)
            if refused:
                return Reply(refused=refused)
            answers.accept(self.progress, point)
            return self._done()

    def _why_not_accepted(self, point):
        open_names = {question.name for question in self._judged().questions}
        if point[0].status == ACCEPTED:
            return ALREADY_ACCEPTED
        if point[0].status not in NOT_CHECKED:
            return WAS_CHECKED
        if any(open_names.intersection(result.questions) for result in point):
            return ANSWER_FIRST
        return HEAT_TEST_RUNS if self.heat_run and _is_heat(point) else ""

    # ------------------------------------------------------------ Measurements and the heat test

    def check_again(self, area, text):
        """Measure all parts again. For a result of the heat test, start a new heat test too."""
        with self.lock:
            point = self._point(area, text)
            refused = self._must_choose() or (HEAT_TEST_RUNS if self.heat_run else "") or ("" if point else NOT_THERE)
            if refused:
                return Reply(refused=refused)
            before = self.progress.parts
            try:
                self._measure()
            except ReaderGone as reason:
                self.reader_gone = str(reason)
                return Reply(refused=self.reader_gone)
            if self.ends:       # nothing is deleted at the last moment. The next start measures again
                return Reply(refused=APP_ENDS)
            if self._other_part_inside(before, "before"):
                reason = self.start_reason
                self._start_from_beginning()
                self.start_reason = reason
                return self._done()._replace(started_again=reason)
            self.progress.parts = {**before, **parts_inside(self._inputs())}
            answers.end_marks(self.progress, point)
            return self.start_heat_test() if _is_heat(point) else self._done()

    def _measure(self):
        """Read every value of the PC. A real check keeps each snapshot."""
        now = self.now()
        taken = snapshot(self.pc.ask, now.isoformat(timespec="seconds"))
        self.readings = taken["readings"]
        if not self.practice:
            self.unsaved_snapshots.append((now, json.dumps(taken, indent=1) + "\n"))
        self._save_snapshots()

    def start_heat_test(self, minutes=None):
        """Start it in the background. The old record and the accepted points of the heat test are gone at once."""
        with self.lock:
            minutes = self.order["heat_test"]["full_minutes"] if minutes is None else minutes
            refused = self._must_choose() or (HEAT_TEST_RUNS if self.heat_run else "") or \
                ("" if 0 < minutes < math.inf else WRONG_LENGTH) or (APP_ENDS if self.ends else "")
            if refused:
                return Reply(refused=refused)
            self._forget_heat_test()
            self.heat_problem = ""
            self.pc.heat_test_starts()
            self.heat_run = HeatRun(self.pc, minutes, self.order["heat_test"]["sample_seconds"], self.load_programs,
                                    self.clock, self._heat_test_ended)
            reply, self.last_run = self._done(), self.heat_run
            self.heat_run.start()
            return reply

    def stop_heat_test(self):
        with self.lock:
            if not self.heat_run:
                return Reply(refused=NO_HEAT_TEST_RUNS)
            self._end_heat_run()
            self.heat_problem = STOPPED
            return self._done()

    def end_heat_test(self):
        """The app ends. True if a heat test ran until now, so it has no result. A good one from before stays."""
        self.ends = True        # without the lock: a measurement can hold it for a long time
        return bool(self.heat_run) and not self.stop_heat_test().refused

    def _end_heat_run(self):
        run, self.heat_run, self.heat_changes = self.heat_run, None, self.heat_changes + 1
        run.stop()
        self._keep_errors(run)

    def _keep_errors(self, run):
        """This test has no result, but a hardware error that it saw still counts, until the parts are read again."""
        seen = error_lines(run.so_far["system_log"]) if run.so_far else []
        if seen:
            self.readings = {**self.readings, "system_log": {"value": with_errors(self.readings["system_log"].get("value"), seen)}}

    def _heat_test_ended(self, run, record, reason):
        """The heat test calls this at its end, from the background."""
        with self.lock:
            if run.reader_gone:
                self.reader_gone = reason
            if run is not self.heat_run:
                return      # it was stopped, so its result does not count
            self.heat_run, self.heat_changes, self.heat_problem = None, self.heat_changes + 1, "" if record else reason
            if record:
                self.progress.heat_test, self.progress.heat_test_done = record, self.now().isoformat(timespec="seconds")
            else:
                self._keep_errors(run)
            self._done()
        # Not before the lock is free: the app takes its own lock first and then this one, so both could wait for ever.
        self.when_heat_test_ended()

    def _forget_heat_test(self):
        self.progress.heat_test, self.progress.heat_test_done, self.heat_kept, self.heat_changes = None, None, False, self.heat_changes + 1
        self.progress.accepted = {(area, text): names for (area, text), names in self.progress.accepted.items() if area not in AREAS}

    def close(self):
        """The app ends. The progress is already saved."""
        self.ends = True
        if not self.lock.acquire(timeout=1):
            self.pc.close()     # a measurement still waits for the reader. This ends it
            return
        try:
            run = self.last_run
            if self.heat_run:
                self._end_heat_run()
        finally:
            self.lock.release()
        if run:         # its load programs end with it, also if the user stopped the test just before
            run.thread.join(END_SECONDS)
        self.pc.close()

    # ------------------------------------------------------------ What the checks say, and saving

    def _today(self):
        return self.now().date()

    def _inputs(self):
        return Inputs(self.order, self.readings, self.progress.heat_test, answers.counting(self.progress), self._today(),
                      answers.opened(self.progress))

    def _judged(self):
        return judge(self._inputs(), self.progress.accepted)

    def _must_choose(self):
        return CHOOSE_FIRST if self.waiting else ""

    def _point(self, area, text):
        """The results of the point with this result. An OK result is alone."""
        judged = self._judged()
        point = next((point.results for point in judged.points if (area, text) in map(mark, point.results)), ())
        return point or tuple(result for result in judged.results if mark(result) == (area, text))

    def _settle(self):
        """Remove each answer and each accepted point that does not count any more."""
        while answers.remove_old(self.progress, self._judged().findings, follow_ups):
            pass
        judged = self._judged()
        lookups = answers.other_lookups(self.progress, judged.findings)
        if lookups:
            self._open(lookups, answers.counting(self.progress), {one.name: answers.seen_text(one) for one in judged.findings.answered})
            return self._settle()
        answers.remove_ended_marks(self.progress, judged.findings)
        names = [question.name for question in in_order(judged.questions)]
        if self.progress.question not in names:
            self.progress.question = names[0] if names else None
        return judged

    def _done(self):
        """The end of each action: save, before the user gets the next question."""
        self._settle()
        self.not_saved = save_file(self.path, as_text(self.progress, self.now()))
        self._save_snapshots()
        return Reply(not_saved=self.not_saved)

    def _save_snapshots(self):
        for now, text in list(self.unsaved_snapshots):
            reason = save_file(free_name(self.folder, now.strftime("readings-%Y-%m-%d-%H%M%S"), ".json"), text)
            if reason:
                self.not_saved = reason
                return
            self.unsaved_snapshots.remove((now, text))

    def state(self):
        """Everything that a page or a report can show now."""
        with self.lock:
            judged = self._judged()
            questions = in_order(judged.questions)
            current = next_question(questions, self.progress.question)
            old = {name: value for name, (value, text) in self.old_answers.items()     # not for a question that changed
                   if any(one.name == name and answers.seen_text(one) == text for one in questions)}
            points = readiness(self._inputs()._replace(answers=self.listed), can_write(self.folder))
            return views.State(
                views.Start(self.saved_date, bool(self.waiting), self.start_reason), questions, current, len(questions), old,
                judged.results, judged.points, judged.verdict, judged.findings, self._heat_state(judged), points,
                views.labels(self.order), views.warranty_pages(self.order), self.not_saved,
                views.Numbers(numbers.shown(self.order, self.progress), self.progress.confirmed is not None),
                answers.by_user(self.progress, judged.findings), self.reader_gone, self.now())

    def _heat_state(self, judged):
        run, done, limits = self.heat_run, self.progress.heat_test_done or "", self.order["heat_test"]
        kept = bool(done) and self.heat_kept
        notes = [one for one in judged.results if kept and one.area in AREAS and one.status in (WARN, ACCEPTED)]
        record = run.so_far if run else None
        results = check_all(self._inputs()._replace(heat_test=record)).results if record else []
        so_far = [one for one in results if one.area in AREAS]
        return views.HeatState(
            views.RUNS if run else views.DONE if done else views.NOT_DONE, done, kept, notes, record and record["samples"][-1],
            run.seconds_left() if run else 0, self.heat_problem, done.startswith(self._today().isoformat()), self.heat_changes,
            limits["full_minutes"], limits["sample_seconds"], so_far, warnings(self.order, record, so_far) if record else [],
            measured(record["samples"][-1]) if record else None)


def _is_heat(point):
    return any(result.area in AREAS for result in point)
