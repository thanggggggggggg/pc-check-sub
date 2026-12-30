"""The frame around every screen: the practice strip, the steps, "Stop", the note "NOT SAVED", the heading, and the heat bar.

All addresses in a page are relative, so no page holds the secret of the address.
"""
import pathlib
from typing import NamedTuple

from pc_check.html import FOLDER, Html, document, fingerprint, join, note, own_file, sentence, tag
from pc_check.result.words import PRACTICE

STYLES, SCRIPT = own_file(FOLDER / "pc-check.css"), join(*(own_file(pathlib.Path(__file__).with_name(name)) for name in ("copy.js", "heat.js")))
# The page loads nothing: its drawings are inside it (data:). Only its script asks this app for new values of the heat test.
RULES = ("default-src 'none'; connect-src 'self'; img-src data:; style-src %s; script-src %s; form-action 'self'; base-uri 'none'; "
         "frame-ancestors 'none'" % (fingerprint(STYLES), fingerprint(SCRIPT)))
HOME, SO_FAR, START_AGAIN = "./", "result-so-far", "start-again"       # the addresses of the pages
NUMBERS_FORM = "numbers"


class StartPages(NamedTuple):
    """The addresses of "Start the heat test" for the links of one page."""
    from_bar: str
    from_point: str     # this one reads all parts again before the test


class HeatPage(NamedTuple):
    back: str           # the page with the link
    reads_first: bool


START_PAGES = {HOME: StartPages("start-heat-test", "repeat-heat-test"), SO_FAR: StartPages("start-heat-test-so-far", "repeat-heat-test-so-far")}
HEAT_PAGES = {address: HeatPage(back, address == pages.from_point) for back, pages in START_PAGES.items() for address in pages}
BARS = {HOME: "heat-bar", SO_FAR: "heat-bar-so-far"}       # a new bar for the script of this page

NO_STOP, STOP, STOP_WITH_NUMBERS = "no stop", "stop", "stop with numbers"


class Screen(NamedTuple):
    title: str                  # of the tab in the browser
    heading: str                # or a part of the page that holds the heading, see h1()
    content: Html
    stop: str = STOP            # the button at the top. With the numbers, it also sends the typed texts
    refresh: int | None = None  # the page loads itself again after so many seconds
    refresh_without_script: int | None = None       # the same, but not if the script of the page runs
    steps: Html | None = None   # how much of the check is left
    links: Html | None = None   # beside "Stop"
    bar: Html | None = None     # the heat test, at the bottom


class Origin(NamedTuple):
    """Where a button is: the address of its page, and when the app sent this page. The button sends both back."""
    page: str
    sent: float     # in seconds, from a clock that cannot jump


def frame(screen, practice, not_saved="", refused=""):
    """The whole page. 'not_saved' says why the last answers are not saved, and 'refused' why the last button did nothing."""
    unsaved = note(tag("p", tag("b", "NOT SAVED: %s." % not_saved), " Your answers stay only while the app runs."), bad=True)
    return document(screen.title + " - PC check", join(
        tag("div", PRACTICE, class_="practice") if practice else None,
        _top(screen),
        tag("main", unsaved if not_saved else None, note(tag("p", sentence(refused)), role="alert") if refused else None,
            screen.heading if isinstance(screen.heading, Html) else h1(screen.heading), screen.content), screen.bar),
        STYLES, SCRIPT, screen.refresh, screen.refresh_without_script)


def h1(text):
    """The heading. The focus is on it when the page opens, so Enter alone never gives an answer."""
    return tag("h1", text, tabindex="-1", autofocus=True)


def _top(screen):
    if screen.stop == NO_STOP:
        return None
    if screen.stop == STOP:
        return tag("header", screen.steps, tag("nav", screen.links, action("Stop", "stop", "link")), class_="top")
    # Enter in a field presses the first button of its form. This one does nothing, so Enter does nothing.
    nothing = tag("button", form=NUMBERS_FORM, disabled=True, hidden=True)
    return join(nothing, tag("header", screen.steps, tag("nav", screen.links, tag(
        "button", "Stop", class_="link", form=NUMBERS_FORM, formaction="stop")), class_="top"))


def action(text, address, look=None, **attributes):
    """A button that does something. Only a button can: a link never changes anything."""
    return tag("form", tag("button", text, class_=look, **attributes), method="post", action=address)


def form(origin, address, *content, send=(), **attributes):
    """A form whose buttons do not count in the first second of the page. 'send': pairs of a name and a value that go along."""
    hidden = [tag("input", type="hidden", name=name, value=value)
              for name, value in (("page", origin.page), ("sent", "%.3f" % origin.sent), *send)]
    return tag("form", *hidden, *content, method="post", action=address, **attributes)


def go(text, address=HOME, look="button"):
    """A link that looks like a button. It only opens a page."""
    return tag("a", text, href=address, class_=look)


def command_line(command):
    return tag("p", command, class_="num big")
