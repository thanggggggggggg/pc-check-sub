"""The app behind the page: which screen comes now, and what each button does.

The user always sees the screen that comes next, at the same address. So the Back button of the browser or a
second tab never shows an old one. The rules are in the design and in the lists "Start and numbers", "Questions and
result" and "Live heat test" of the plan. asking.py has everything from the first question to the result.
"""
import datetime
import math
import pathlib
import threading
import time
import traceback
from typing import NamedTuple

from pc_check.checks.heat import NEED_THE_TEST
from pc_check.examples import EXAMPLES, load_example
from pc_check.html import join, tag
from pc_check.page import asking, heat_screen, screens
from pc_check.page.asking import Asking
from pc_check.page.frame import HEAT_PAGES, HOME, SO_FAR, START_AGAIN, Origin, frame
from pc_check.page.numbers_screen import numbers
from pc_check.page.result_screen import one_to_read
from pc_check.page.steps import PREPARE, with_steps
from pc_check.result import ResultFiles
from pc_check.result.words import is_heat
from pc_check.session import Clock, ReaderGone, Reply, Session, SimulatedPC
from pc_check.session.session import HEAT_TEST_RUNS
from pc_check.session.views import RUNS

SLOW_SECONDS = 60           # then the page says that reading takes longer than normal
DOUBLE_CLICK_SECONDS = 1    # a button does not count in the first second of its page
TOO_FAST = "That was too fast, so it did not count. Perhaps it was a double click. Choose again."
NO_BUTTON = "This result belongs to the heat test, so nothing changed."
PRACTICE_SPEED = 5          # a practice check plays the 10 minutes of the heat test in 2. A real check never does this
POINTS_ABOUT_THE_PC = 9     # of the 12 readiness points. The others are about the list, and "Numbers" shows them

MISTAKE = "The app made a mistake (%s)"

PRACTICE_START, READING, CANNOT_READ, WELCOME_BACK, MISSING, NUMBERS = (
    "practice start", "reading", "cannot read", "welcome back", "missing", "numbers")


class GoTo(str):
    """The address of the page that opens after a button."""

    __slots__ = ()


class Notice(NamedTuple):
    """Why the last button did nothing. It stays on its page until the next button, or until a heat test starts or ends."""
    page: str
    text: str
    changes: int        # of the heat tests: the page can be another one after such a change


class App:
    """One run of the app. The web server calls show() and the actions, one at a time.

    'command' is the start command that the user typed. 'notes' are the ones of serials.txt. 'clock' is in seconds.
    'root' is the project folder: the page shows the path of a saved file from there.
    """

    def __init__(self, order, command, practice_folder=None, notes=(), list_name="", clock=time.monotonic, root=None):
        self.order, self.command, self.practice_folder, self.root = order, command, practice_folder, root
        self.notes, self.list_name, self.clock = notes, list_name, clock
        self.lock, self.session, self.cannot_read = threading.RLock(), None, ""
        self.asking, self.files, self.notice = None, None, None
        self.is_reading, self.reading_since = False, time.monotonic()
        self.goes_on, self.saw_missing = False, False       # a saved check goes on. The user went on without what is missing
        self.gave_answers, self.changed_result = False, False       # in this run. "Go on" alone changes nothing
        self.typed, self.mistakes, self.changed = {}, {}, False     # of "Numbers", while they are not saved
        self.made_mistake, self.lost_heat_test = False, False       # 'lost': it ran when the app ended
        self.last_page = None                   # after "Stop"
        self.actions = {"practice": self.choose_example, "go-on": self.go_on, "missing": self.go_on_without,
                        "numbers": self.save_numbers, "stop": self.stop}
        # These ones do not count in the first second of their page.
        self.slow_actions = {
            "start-again": self.start_again, "answer": lambda fields: self._ask(Asking.answer, fields, HOME),
            "change-last": lambda fields: self._ask(Asking.change_last, fields, HOME),
            "answer-again": lambda fields: self._ask(Asking.answer_again, fields, HOME),
            "accept": lambda fields: self._ask(Asking.accept, fields), "answer-now": self.answer_now, "read-again": self.read_again,
            "read-all": self.read_all, "save-again": lambda fields: GoTo(page_of(fields)),      # do() saves after each button
            "heat-start": self.start_heat_test, "heat-stop": self.stop_heat_test, "questions-first": self.leave_start_page,
            "without-heat-test": self.go_on_without_test}

    # ------------------------------------------------------------ Reading the parts

    def start_reading(self, open_session):
        """Read the parts in the background. open_session() returns the session after the first measurement."""
        self.is_reading, self.reading_since = True, time.monotonic()
        threading.Thread(target=self._read, args=[open_session], name="reading", daemon=True).start()

    def _read(self, open_session):
        session, reason = None, ""
        try:
            session = open_session()
        except ReaderGone as error:
            reason = str(error)
        except Exception as error:      # the page must say it, or it waits for ever
            reason = MISTAKE % place_of(error)
        with self.lock:
            self.cannot_read, self.is_reading = reason, False
            if session:
                self._open(session)

    def _open(self, session, made_up=None):
        self.session, self.files = session, ResultFiles(self.order, session.folder, bool(self.practice_folder), self.root)
        self.asking = Asking(session, self.files, made_up)
        session.when_heat_test_ended = self.heat_test_ended

    def read_again(self, fields):
        """Read all parts again in the background. Until then the session cannot answer, so no page asks it."""
        page, area, text = page_of(fields), fields.get("area", ""), fields.get("text", "")
        step, state = self._now()
        if step not in asking.STEPS:
            return GoTo(page)
        refused = NO_BUTTON if is_heat(area) else HEAT_TEST_RUNS if state.heat.state == RUNS else ""
        if refused:     # a point of the heat test has its own page before the new test
            self._note(page, refused)
            return GoTo(page)
        return self._start_reading_again(area, text, page)

    def read_all(self, fields):
        """ "Read all parts again", above the table. It keeps each accepted point."""
        step, state = self._now()
        result = one_to_read(state) if step in asking.STEPS else None
        return self.read_again({**fields, "area": result.area, "text": result.text}) if result else GoTo(page_of(fields))

    def _start_reading_again(self, area, text, page):
        self.is_reading, self.reading_since = True, time.monotonic()
        threading.Thread(target=self._read_again, args=[area, text, page], name="reading again", daemon=True).start()
        return GoTo(page)

    def _read_again(self, area, text, page):
        """For a result of the heat test, the session starts a new test after the parts are read."""
        reply, reason = Reply(), ""
        try:
            reply = self.session.check_again(area, text)
        except Exception as error:      # the page must say it, or it waits for ever
            reason = MISTAKE % place_of(error)
        with self.lock:
            self.cannot_read, self.is_reading = reason, False
            self._note(page, "" if self.session.reader_gone else reply.refused)
            if reply.started_again:     # another part is inside
                self._forget()
            elif is_heat(area) and not reply.refused:
                self.asking.heat_test_started()
            if not reason:
                self._did(reply)
            self._save_result()

    def _forget(self):
        """All questions start again, so the screens come as in a new check."""
        self.goes_on, self.saw_missing, self.typed, self.mistakes, self.changed = False, False, {}, {}, False
        self.asking = Asking(self.session, self.files, self.asking.made_up)

    # ------------------------------------------------------------ Which screen comes now

    def show(self):
        """The page that comes now."""
        with self.lock:
            return self.last_page or self._page(self._screen(*self._now(), HOME), HOME)

    def show_so_far(self):
        """The result so far. Before the user confirmed the numbers, the page that comes now."""
        with self.lock:
            if self.last_page:
                return self.last_page
            step, state = self._now()
            origin = Origin(SO_FAR, self.clock())
            return self._page(self.asking.result(state, origin, bool(self.practice_folder)) if step in asking.STEPS else self._screen(step, state, SO_FAR), SO_FAR)

    def ask_start_again(self):
        """The page "Start again from zero?", if there is a saved check."""
        with self.lock:
            if self.last_page or self._now()[0] != WELCOME_BACK:
                return self.show()
            stays = "The values of %s stay." % self.list_name if self.list_name else "The numbers of the example stay." if self.practice_folder else ""
            return self._page(screens.start_again(stays, Origin(START_AGAIN, self.clock())), START_AGAIN)

    def show_start_page(self, page):
        """The page "Start the heat test", after a link in the bar or at a point. While a test runs, the page that comes now."""
        with self.lock:
            if self.last_page:
                return self.last_page
            step, state = self._now()
            if step not in asking.STEPS or state.heat.state == RUNS:
                return GoTo(HOME)
            return self._page(self.asking.start_page(state, Origin(page, self.clock()), bool(self.practice_folder), by_link=True), page)

    def show_bar(self, page):
        """A new heat bar for the script of this page. While the parts are read, there is none: the session cannot answer."""
        with self.lock:
            state = None if self.last_page else self._now()[1]
            return heat_screen.bar(state, Origin(page, self.clock())) if state else tag("p", "There are no new values.")

    def old_link(self):
        return frame(screens.old_link(self.command), bool(self.practice_folder))

    def mistake(self, error):
        self.made_mistake = True
        return frame(screens.app_mistake(place_of(error), self.command), bool(self.practice_folder))

    def _changes(self):
        return self.session.heat_changes if self.session else 0

    def _note(self, page, text):
        """Say it on this page. An empty text says nothing."""
        self.notice = Notice(page, text, self._changes()) if text else None

    def _page(self, screen, page=""):
        """'page' is its address, for the note about the last button."""
        refused = self.notice.text if self.notice and self.notice[::2] == (page, self._changes()) else ""
        return frame(screen, bool(self.practice_folder), self.session.not_saved if self.session else "", refused)

    def _now(self):
        """The name of the screen that comes now, and what the session returns. While the parts are read, that is None."""
        if self.is_reading or self.cannot_read:
            return READING if self.is_reading else CANNOT_READ, None
        if not self.session:
            return PRACTICE_START if self.practice_folder else READING, None
        state = self.session.state()
        words = {point.word for point in state.readiness[:POINTS_ABOUT_THE_PC]}
        if state.start.must_choose:
            return WELCOME_BACK, state
        if state.reader_gone:
            return CANNOT_READ, state
        if not self.saw_missing and ("MISSING" in words or "CHECK" in words and not self.goes_on):
            return MISSING, state
        self.saw_missing = True     # it does not open in the middle of a check, for example when the disk is full
        return self.asking.step(state) if state.numbers.confirmed else NUMBERS, state

    def _screen(self, step, state, page):
        practice = bool(self.practice_folder)
        if step == PRACTICE_START:
            return screens.practice_start(self.command.removesuffix(" --practice"))
        if step == CANNOT_READ:
            return screens.cannot_read(self.cannot_read or state.reader_gone, self.command, self.session.not_saved if self.session else "")
        if step == READING:
            return screens.reading(time.monotonic() - self.reading_since > SLOW_SECONDS, again=bool(self.session))
        if step == WELCOME_BACK:
            return screens.welcome_back(state.start.saved, self.notes)
        if step == MISSING:
            return with_steps(screens.missing(state.readiness[:POINTS_ABOUT_THE_PC], state.start.reason), state, PREPARE)
        if step == NUMBERS:
            return with_steps(numbers(self.order, state.numbers.fields, self.typed, self.mistakes, self.notes, state.start.reason, practice),
                              state, PREPARE)
        return self.asking.screen(state, Origin(page, self.clock()), self.command, self.goes_on, practice)

    # ------------------------------------------------------------ The buttons
    # Each one counts only while its own screen is open, so an old tab changes nothing.

    def do(self, name, fields):
        """The action with this name. 'fields' is what the form sent. It returns a page, or where to go. None: to the next screen."""
        pressed = self.clock()      # before the lock: an action that waits is still too fast
        with self.lock:
            if self.last_page:
                return self.last_page
            self.notice, fields = None, {field: text.replace("\r\n", "\n") for field, text in fields.items()}     # a browser changes line breaks
            is_slow_enough = pressed - sent_at(fields) >= DOUBLE_CLICK_SECONDS      # never, if the form sent no real time
            if name in self.slow_actions and not is_slow_enough:
                self._note(page_of(fields), TOO_FAST)
                return GoTo(page_of(fields))
            page = {**self.actions, **self.slow_actions}[name](fields)
            self._save_result()
            return page

    # ------------------------------------------------------------ The saved files

    def _save_result(self):
        """After each button, after the parts are read, and after each heat test. It does something only if the check has ended."""
        if not self.session or self.is_reading or self.last_page:
            return
        try:
            self.files.save(self.session.state())
        except Exception as error:      # the answer itself is saved already
            self.files.failed(MISTAKE % place_of(error))

    def heat_test_ended(self):
        """The session calls this from the background. No page needs to be open."""
        with self.lock:
            self._save_result()

    def end_files(self):
        """The app ends. Save the result if the check has ended, and return what the files hold, or ""."""
        with self.lock:
            if not self.session:
                return ""
            if self.lost_heat_test:     # it only starts after the parts are read, also if the page does not know that yet
                self.is_reading = False
            self._save_result()
            try:
                state = None if self.is_reading else self.session.state()
            except Exception:
                state, self.made_mistake = None, True
            return self.files.at_the_end(state, self.changed_result)

    def _ask(self, action, fields, after=None):
        """A button on a page from the first question to the result. 'after': where to go, or None for the same page."""
        page, (step, state) = page_of(fields), self._now()
        lost_reader = step == CANNOT_READ and state is not None and action is Asking.answer     # this question was still on the screen
        if step not in asking.STEPS and not lost_reader:
            return GoTo(page)
        reply = action(self.asking, state, fields)
        self._did(reply)
        if reply.refused and (lost_reader or not reply.mistakes):
            self._note(page, reply.refused)
        return GoTo(page if reply.refused else after or page)

    def answer_now(self, _):
        """The user looked at everything that needs the PC off, and has photos."""
        self.asking.left_list = self.asking.left_list or self._now()[0] == asking.PC_OFF

    # ------------------------------------------------------------ The heat test

    def start_heat_test(self, fields):
        """The main button of "Start the heat test". It deletes the last test, so it does not count if this page is old."""
        step, state = self._now()
        if step not in asking.STEPS:
            return None
        if fields.get("changes") != str(state.heat.changes):
            self._note(HOME, asking.OLD_PAGE)
            return None
        page = page_of(fields)
        if page in HEAT_PAGES and HEAT_PAGES[page].reads_first:
            point = next(result for result in state.results if result.area in NEED_THE_TEST)
            return self._start_reading_again(point.area, point.text, HOME)
        reply = self.session.start_heat_test()
        self._did(reply)
        self._note(HOME, reply.refused)
        if not reply.refused:
            self.asking.heat_test_started()
        return None

    def stop_heat_test(self, fields):
        page = page_of(fields)
        if self._now()[0] in asking.STEPS:
            reply = self.session.stop_heat_test()
            self._did(reply)
            self._note(page, reply.refused)
        return GoTo(page)

    def leave_start_page(self, _):
        """ "Answer questions first", after the numbers."""
        self.asking.left_start = self.asking.left_start or self._now()[0] == asking.HEAT_START

    def go_on_without_test(self, _):
        self.asking.without_test = self.asking.without_test or self._now()[0] == asking.HEAT_START

    def end_heat_test(self):
        """The app ends. What to say about a heat test that ran until now, or "". It works also if the session makes a mistake."""
        runs = bool(self.session and self.session.heat_run)
        try:
            lost = bool(self.session) and self.session.end_heat_test()
        except Exception:
            lost, self.made_mistake = runs, True
        self.lost_heat_test = self.lost_heat_test or lost
        return screens.NO_HEAT_RESULT if self.lost_heat_test else ""

    # ------------------------------------------------------------ Start, numbers and stop

    def choose_example(self, fields):
        name = fields.get("example")
        if self.practice_folder and not self.session and name in {one.name for one in EXAMPLES}:
            self._open(*open_example(self.order, name, self.practice_folder))

    def go_on(self, _):
        if self._now()[0] == WELCOME_BACK:
            self.goes_on = True
            self._did(self.session.continue_check(), changed=False)

    def start_again(self, _):
        if self._now()[0] == WELCOME_BACK:
            self._did(self.session.start_again())
            self._forget()

    def go_on_without(self, _):
        self.saw_missing = self.saw_missing or self._now()[0] == MISSING

    def save_numbers(self, fields):
        if self._now()[0] != NUMBERS:
            return self._not_taken(fields)
        self._take_typed(fields)
        reply = self.session.save_numbers(self.typed)
        self.mistakes = reply.mistakes or {}
        if not reply.refused:
            self.typed, self.changed, self.asking.confirmed = {}, False, True
            self._did(reply)
        return None

    def _take_typed(self, fields):
        """Remember the typed texts, so the page can show them again. Has the user changed one?"""
        self.typed, self.mistakes, self.changed = self._fields_of_numbers(fields), {}, self._differ(fields)

    def _fields_of_numbers(self, fields):
        return {name: fields[name] for name in self.session.state().numbers.fields if name in fields}

    def _differ(self, fields):
        saved = self.session.state().numbers.fields
        return any(text.strip() != saved[name] for name, text in self._fields_of_numbers(fields).items())

    def _not_taken(self, fields):
        """The numbers come from an old tab, after the user confirmed them in another one. Say it, if one of them is lost."""
        step, state = self._now()
        if step in asking.STEPS and self._differ(fields):
            screen = self._screen(step, state, HOME)
            return self._page(screen._replace(content=join(screens.numbers_not_taken(), screen.content)))
        return None

    def _did(self, reply, changed=True):
        if not reply.refused:
            self.gave_answers, self.made_mistake, self.changed_result = True, False, self.changed_result or changed

    def stop(self, fields):
        """Stop, or ask first if something would be lost."""
        try:
            page = self._before_stop(fields)
        except Exception:       # also if the session makes a mistake, this button must end the app
            page, self.made_mistake = None, True
        if page:
            return page
        heat, files = self.end_heat_test(), self.end_files()
        not_saved = self.session.not_saved if self.session else ""
        first = self.lost() or (screens.NO_ANSWERS if not_saved else screens.ALL_SAVED)
        self.last_page = frame(screens.stopped(self.command, " ".join([first] + [heat] * bool(heat)), files), bool(self.practice_folder), not_saved)
        return self.last_page

    def _before_stop(self, fields):
        """The page that comes before the end, or None."""
        if "lose" in fields:
            return None
        if self._now()[0] == NUMBERS:
            self._take_typed(fields)
        unsaved, not_taken = self.unsaved(), self._not_taken(fields)
        if not_taken:
            return not_taken
        return self._page(screens.stop_first(unsaved, self.changed)) if unsaved or self.changed else None

    def unsaved(self):
        """Why answers of this run are not saved, or ""."""
        return self.session.not_saved if self.session and self.gave_answers else ""

    def lost(self):
        """What is lost if the app ends now, for the last page and for the terminal, or ""."""
        unsaved = self.unsaved()
        return " ".join(text for text, is_so in (
            ("Your last answers are NOT saved: %s." % unsaved, unsaved), ("The numbers that you changed are NOT saved.", self.changed),
            ("The app made a mistake, so perhaps your last answer is NOT saved.", self.made_mistake)) if is_so)


def open_example(order, name, folder):
    """The session of a practice check, and the right answers. The date of the made-up PC counts as today."""
    pc = load_example(name)
    run, day, limits = pc["runs"][0], datetime.date.fromisoformat(pc["today"]), order["heat_test"]
    simulated = SimulatedPC(run["snapshot"]["readings"], run["heat_test"], math.ceil(limits["full_minutes"] * 60 / limits["sample_seconds"]))
    session = Session(order, simulated, pathlib.Path(folder, name), run["list"], 0, practice=True,
                      now=lambda: datetime.datetime.combine(day, datetime.datetime.now().time()), clock=Clock(PRACTICE_SPEED))
    return session, {**run["list"], **run["answers"]}


def sent_at(fields):
    """When the app sent the page of this button. A form that does not say it is always too fast."""
    try:
        return float(fields.get("sent", "inf"))
    except ValueError:
        return float("inf")


def page_of(fields):
    """The address of the page of this button."""
    page = fields.get("page")
    return page if page in (SO_FAR, START_AGAIN, *HEAT_PAGES) else HOME


def place_of(error):
    """Where a mistake of the app is, for its developer. It holds no value of the PC."""
    last = traceback.extract_tb(error.__traceback__)[-1]
    return "%s in %s, line %d" % (type(error).__name__, pathlib.Path(last.filename).name, last.lineno)
