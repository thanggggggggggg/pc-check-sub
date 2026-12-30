"""The result, and the result so far: the parts of the result with their buttons, and what is still open."""
from pc_check.checks.base import ACCEPTED, MEASURED, PASS
from pc_check.checks.verdict import NOT_CHECKED
from pc_check.html import join, tag
from pc_check.page.frame import START_PAGES, Screen, form, go, h1
from pc_check.page.question_screen import change_last
from pc_check.result import parts
from pc_check.result.files import FAILED, REPORT, SAVED, has_ended
from pc_check.result.words import is_heat, is_secret, name_of, open_text, questions_of, view_of
from pc_check.session.views import DONE, RUNS

READ_LATER, READ_ALL_LATER = "You can read it again after the heat test.", "You can read the parts again after the heat test."
ANSWER_AGAIN, READ_AGAIN, ACCEPT = ("Answer again", "answer-again"), ("Read again", "read-again"), ("Accept unchecked", "accept")
READ_ALL, SAVE_AGAIN = ("Read all parts again", "read-all"), ("Save again", "save-again")


def screen(state, origin, last, files, practice):
    """'last': see change_last(). 'files' are the saved ones, see ResultFiles."""
    view = view_of(files.order, state)
    still_open = [point for point in state.points if point.status in NOT_CHECKED and questions_of(point.results) & view.open_names]
    points = [point for point in state.points if point not in still_open]

    def answer_again(results):
        return _form(origin, results[0], [ANSWER_AGAIN]) if _has_answer(state, results) else None

    heading = h1(state.verdict)
    return Screen("Result", parts.panel(view, heading, points, files.time if has_ended(state) else "", _about_files(files.about(state), origin)), join(
        tag("p", go("Go on with the questions", look="button main")) if state.questions else None,
        parts.seller_list(view, points, lambda results: _controls(state, origin, results)),
        parts.part("Still open", tag("ul", *(_open_line(view, point, answer_again) for point in still_open), class_="points short")) if still_open else None,
        parts.papers_to_keep(view.order),
        change_last(origin, last),
        parts.every_part(view, answer_again, _read_all(state, origin)),
        parts.whole_pc(view, answer_again),
        parts.check_yourself(view, practice),
        parts.meaning()))


def _about_files(about, origin):
    """The line about the saved files, with "Save again" if that can help."""
    if about.kind == SAVED:
        return tag("p", "Saved: ", tag("span", about.page, class_="num"), " and ", tag("span", REPORT, class_="num"), class_="soft")
    lines = [tag("p", line, class_="error" if about.kind == FAILED else "older") for line in about.lines]
    return join(*lines, _button(origin, SAVE_AGAIN) if about.save_again else None)


def _button(origin, button):
    text, address = button
    return form(origin, address, tag("button", text), class_="row")


def _read_all(state, origin):
    """One button for all parts: the app always reads all of them."""
    return tag("p", READ_ALL_LATER) if state.heat.state == RUNS else _button(origin, READ_ALL)


def one_to_read(state):
    """A result for "Read all parts again": the session wants one. It ends the mark of an accepted one, so an OK one comes first."""
    return min((result for result in state.results if not is_heat(result.area)),
               key=lambda one: (one.status == ACCEPTED, one.status != PASS, one.how != MEASURED))


def _has_answer(state, results):
    return bool(questions_of(results) & {question.name for question in state.findings.answered})


def _buttons(state, results):
    """The buttons of a point without an open question, as in the list "Questions and result" of the plan."""
    found = [ANSWER_AGAIN] if _has_answer(state, results) else []
    if any(result.how == MEASURED or "then check again" in result.todo for result in results):
        found.append(READ_AGAIN)
    return found + [ACCEPT] if results[0].status in NOT_CHECKED else found


def _controls(state, origin, results):
    """What the user can do with this point. While the heat test runs, nothing can be measured."""
    runs = state.heat.state == RUNS
    if not is_heat(results[0].area):
        buttons = _buttons(state, results)
        later = tag("p", READ_LATER) if runs and READ_AGAIN in buttons else None
        return join(later, _form(origin, results[0], [button for button in buttons if not (later and button == READ_AGAIN)]))
    if runs:
        return None
    text = "Run the heat test again" if state.heat.state == DONE else "Start the heat test"
    return join(go(text, START_PAGES[origin.page].from_point), _form(origin, results[0], [ACCEPT] if results[0].status in NOT_CHECKED else []))


def _form(origin, result, buttons):
    """The area and the text say which result the user means."""
    return form(origin, buttons[0][1], *(tag("button", text, formaction=address) for text, address in buttons),
                send=(("area", result.area), ("text", result.text)), class_="row") if buttons else None


def _open_line(view, point, answer_again):
    secret = any(is_secret(view, result) for result in point.results)
    return tag("li", tag("div", tag("b", name_of(point.results)), " ", open_text(questions_of(point.results) & view.open_names)),
               None if secret else answer_again(point.results))
