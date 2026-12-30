"""The heat test on the page: "Start the heat test", "Wait for the heat test", and the bar at the bottom.

The texts are in the design and in the list "Live heat test" of the plan. The warnings come from the heat rules, and
nothing here knows a limit. The script heat.js asks for a new bar and puts its parts into the page.
"""
from pc_check.checks.base import PASS, worst
from pc_check.checks.heat import AREAS
from pc_check.html import join, lead, note, sentence, tag
from pc_check.page.frame import BARS, HEAT_PAGES, HOME, SO_FAR, START_PAGES, Screen, form, go
from pc_check.page.question_screen import change_last
from pc_check.result.words import WORDS
from pc_check.session.views import DONE, NOT_DONE, RUNS

START = "Start the heat test"
AFTER_NUMBERS, BEFORE_THE_END = ("Answer questions first", "questions-first"), ("Go on without it", "without-heat-test")    # the second button
WITHOUT_IT = "Without the heat test, Cooling and GPU load are not checked, and the result is NOT COMPLETE."
DELETES = "The app deletes the last test when the new one starts."
SAVE_WORK = "Save your work in other programs."
AT_THE_END, AT_EACH_CHANGE = "at the end", "at each change"     # when the script opens the page again
WITHOUT_SCRIPT_SECONDS = 5


def start_page(state, origin, second, practice):
    """'second' is the second button, or None if the user opened this page with a link: then it goes back."""
    heat = state.heat
    back = tag("button", second[0], formaction=second[1]) if second else go("Go back", HEAT_PAGES[origin.page].back)
    return Screen("Heat test", START, join(
        lead("All CPU cores work hard for %g minutes. The fans get louder. This is normal. You answer questions while it runs." % heat.minutes),
        tag("p", tag("b", "Practice: nothing gets hot. The app plays saved values faster.")) if practice else None,
        note(tag("p", tag("b", sentence(heat.problem)))) if heat.problem else None,
        note(tag("p", DELETES)) if heat.state == DONE else None,
        tag("div", tag("ol", tag("li", "Ask the seller to start a GPU stress program, for example FurMark."),
                       tag("li", "Look at its window: the picture must move."),
                       tag("li", "Keep the program running until the app says that the test is done."),
                       tag("li", "Leave the terminal alone. Ctrl-Z there pauses the app, and then the test has no result.")), class_="card"),
        tag("p", WITHOUT_IT) if second == BEFORE_THE_END else None,
        form(origin, "heat-start", tag("button", START, class_="main"), back, send=(("changes", heat.changes),), class_="row")))


def wait_page(question, origin, last):
    """'question' is the next one: the battery test, or one that needs the PC off."""
    why, do = ("The next questions need the PC off", "Get a phone or a camera, and a light.") if question.pc_off else (
        "The next question switches the wall power off", "Look at the UPS: is the battery full?")
    return Screen("Wait for the heat test", "Wait for the heat test", join(
        lead(why + ", so the test must end first. The bar below shows the time left."),
        tag("div", tag("p", tag("b", "Do this now:")), tag("ul", tag("li", do), tag("li", SAVE_WORK)), class_="card"),
        change_last(origin, last)), refresh_without_script=WITHOUT_SCRIPT_SECONDS)


# ------------------------------------------------------------ The bar

def bar(state, origin, opens=None):
    """'opens' says when the script opens this page again: AT_THE_END of the test, AT_EACH_CHANGE of it, or never."""
    lines, values, control = {RUNS: _running, DONE: _done, NOT_DONE: _not_done}[state.heat.state](state, origin)
    is_yellow = bool(lines) or state.heat.state == DONE and _worst(state) != PASS
    return tag("footer",
               tag("p", role="status", class_="unseen"),        # the script writes only new warnings here, so they are read out once
               tag("div", *(tag("p", line) for line in lines), class_="lines"),
               tag("div", *values, class_="values"),
               tag("div", control, class_="control"),
               class_="heat warning" if is_yellow else "heat", aria_label="Heat test", data_runs=state.heat.state == RUNS,
               data_changes=state.heat.changes, data_opens=opens, data_page=origin.page, data_bar=BARS[origin.page])


def _link(text, state, origin):
    """It only opens "Start the heat test". Without the reader, no test can start."""
    return None if state.reader_gone else go(text, START_PAGES[origin.page].from_bar, "link")


def _not_done(state, origin):
    reason = state.heat.problem or state.reader_gone
    values = [] if reason else [tag("b", "Heat test: not started")]
    return [sentence(reason)] if reason else [], values, _link("Start it", state, origin)


def _done(state, origin):
    day, _, time = state.heat.done.partition("T")
    word, look = WORDS[_worst(state)]
    return [], [tag("b", "Heat test: done, %s%s" % ("" if state.heat.today else day + ", ", time[:5])),
                tag("b", word, class_=look)], _link("Run it again", state, origin)


def _worst(state):
    return worst([result.status for result in state.results if result.area in AREAS])


def _running(state, origin):
    heat, stop = state.heat, form(origin, "heat-stop", tag("button", "Stop the test", class_="link"))
    left = "Heat test: %d:%02d left" % divmod(int(heat.seconds_left), 60)
    if not heat.measured:
        return [], [tag("b", left + ". The first values come in %g seconds." % heat.sample_seconds)], stop
    cpu, gpu, watts = heat.measured
    card = [text % value for text, value in (("%d °C", gpu), ("%d W", watts)) if value is not None]
    is_ok = not heat.warnings and heat.so_far and all(result.status == PASS for result in heat.so_far)
    return heat.warnings, [tag("b", left), tag("span", "CPU: not known" if cpu is None else "CPU %d °C" % cpu),
                           tag("span", "GPU " + ", ".join(card) if card else "GPU: not known"),
                           tag("b", "OK so far", class_="good") if is_ok else None], stop
