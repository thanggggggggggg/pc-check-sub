"""The two files of the result: when they are saved, and what the page says about them. Only this part of the app saves them.

    files = ResultFiles(order, folder, practice, root)
    files.save(state)           # after each button and each heat test. It saves only if the check has ended
    files.about(state)          # what the page says
"""
import os
import pathlib
from typing import NamedTuple

from pc_check.result.report import report
from pc_check.result.saved_page import saved_page
from pc_check.result.words import view_of
from pc_check.session.files import save_file
from pc_check.session.views import RUNS

PAGE, REPORT = NAMES = ("result.html", "result.txt")
NOTHING, SAVED, FAILED, OLDER = "nothing", "saved", "not saved", "older"
OLDER_THAN_PAGE = "The saved files are older than this page."
OLDER_THAN_ANSWERS = "The saved result files are older than your last answers."
STILL_THERE = "The old %s is still there. It does not hold this result."


class About(NamedTuple):
    """What to say about the files."""
    kind: str
    lines: tuple = ()           # as plain text
    page: str = ""              # if both are saved: the path of the saved page, seen from the project folder
    save_again: bool = False    # the button


def has_ended(state):
    """Is there a result to save? A heat test that was never done does not matter: then the result is NOT COMPLETE."""
    return state.numbers.confirmed and not state.questions and state.heat.state != RUNS


class ResultFiles:
    """It compares what the files should hold now with what this run of the app saved last. It never reads them."""

    def __init__(self, order, folder, practice, root=None):
        self.order, self.folder, self.practice = order, pathlib.Path(folder), practice
        is_below = root and self.folder.is_relative_to(root)
        self.place = str(self.folder.relative_to(root) if is_below else self.folder)
        self.time = ""              # date and time of the last save, or of the last try
        self.held = {}              # name of a file -> what this run saved in it, without the time
        self.reasons = {}           # name of a file -> why the last try did not save it
        self.was_right = False      # after the last button, both files held the result

    def _texts(self, state, when=""):
        view = view_of(self.order, state)
        return {PAGE: saved_page(view, when, self.practice), REPORT: report(view, when, self.practice)}

    def _hold(self, texts):
        return self.held == texts and all(map(self._is_there, NAMES))

    def _is_there(self, name):
        return os.path.exists(self.folder / name)

    def save(self, state):
        """Save both files, if the check has ended and they do not hold this result."""
        self.was_right = has_ended(state)
        texts = self._texts(state) if self.was_right else {}
        if self.was_right and not self._hold(texts):
            self._try(state, texts)
            self.was_right = not self.reasons

    def _try(self, state, texts):
        self.time, self.held, self.reasons = state.now.strftime("%Y-%m-%d, %H:%M"), {}, {}
        for name, text in self._texts(state, self.time).items():
            reason = save_file(self.folder / name, text)
            if reason:
                self.reasons[name] = reason
            else:
                self.held[name] = texts[name]

    def failed(self, reason):
        """The app made a mistake, so nobody knows what the files should hold."""
        self.held, self.reasons, self.was_right = {}, dict.fromkeys(NAMES, reason), False

    def about(self, state):
        """The first of these that fits, as in the list "Result and files" of the plan."""
        ended = has_ended(state)
        if ended and self.reasons:
            lines = [line for name, reason in self.reasons.items() for line in (
                "NOT SAVED: %s." % reason, STILL_THERE % name if self._is_there(name) else "") if line]
            return About(FAILED, tuple(dict.fromkeys(lines)), save_again=True)
        if ended and self._hold(self._texts(state)):
            page = os.path.join(self.place, PAGE)
            return About(SAVED, ("Saved: %s and %s" % (page, REPORT),), page)
        if not any(map(self._is_there, NAMES)):
            return About(NOTHING)
        return About(OLDER, (OLDER_THAN_PAGE,), save_again=ended)

    def at_the_end(self, state, changed):
        """The same for the last page and the terminal, as one text. 'changed': the user changed something in this run.

        'state' is None while the parts are read again, or if the app made a mistake. Then only the last button counts.
        """
        if state is None:
            kind = NOTHING if self.was_right or not any(map(self._is_there, NAMES)) else OLDER
        else:
            kind, lines, *_ = self.about(state)
        if kind == OLDER:
            return OLDER_THAN_ANSWERS if changed else ""
        return "" if kind == NOTHING else " ".join(line if line.endswith(".") else line + "." for line in lines)
