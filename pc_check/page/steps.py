"""The six steps at the top of a page, with what is left in each one."""
from pc_check.html import join, tag
from pc_check.page.frame import SO_FAR
from pc_check.session.question_order import GROUPS

PREPARE, RESULT = "Prepare", "Result"
STEPS = {PREPARE: ("first", "numbers"), "Look": ("look, PC on",), "Papers": ("papers",), "Battery": ("battery test",),
         "PC off": ("PC off",), RESULT: ()}
NAMES = {step: frozenset(name for group in groups for name in GROUPS[group].split()) for step, groups in STEPS.items()}


def step_of(question):
    """The step of this question. Without a question, it is the result."""
    return next(step for step, names in NAMES.items() if question.name in names) if question else RESULT


def with_steps(screen, state, marked, so_far=False):
    """The screen with its steps. 'marked' is the step where the user is. 'so_far': with the link to the result so far."""
    link = tag("a", "Result so far", href=SO_FAR) if so_far else None
    return screen._replace(steps=tag("ol", *(_step(state, step, step == marked) for step in STEPS), class_="steps",
                                     aria_label="Steps of the check"),
                           links=join(tag("span", questions_left(state.questions_left), class_="left"), link))


def questions_left(number):
    return "No question left" if number == 0 else "1 question left" if number == 1 else "%d questions left" % number


def _step(state, step, marked):
    left, answered = sum(one.name in NAMES[step] for one in state.questions), len(NAMES[step] & state.answered)
    word = "%d left" % left if left else "done" if answered else ""
    part = 100 * answered // (answered + left) if answered else 0
    bar = tag("svg", tag("rect", width="%d%%" % part, height="100%"), aria_hidden="true")
    return tag("li", bar, step, tag("span", " " + word) if word else None, class_="now" if marked else None,
               aria_current="step" if marked else None)
