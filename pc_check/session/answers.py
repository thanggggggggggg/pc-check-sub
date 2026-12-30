"""When an answer counts, and when an accepted point stays accepted. These functions change a Progress."""
from pc_check.checks import CANNOT_CHECK
from pc_check.checks.base import FAIL, PASS, WARN
from pc_check.checks.formats import week_start
from pc_check.checks.questions import LOOK, SERIAL, TITLES, WARRANTY, WEEK, YES_NO, split_name
from pc_check.checks.serials import match
from pc_check.checks.verdict import NOT_CHECKED, mark
from pc_check.checks.warranty import FROM_THE_BOX, warranty_answer
from pc_check.session import box_numbers
from pc_check.session.progress import Answer


def seen_text(question):
    """What the user saw. The hints of the other kinds can change every day, for example the usual end of a warranty."""
    hints = [text for hint in question.hints for text in hint] if question.kind in (YES_NO, LOOK) else []
    return "\n".join([question.text, *hints])


def read_answer(order, question, value, today):
    """The answer in the form that the checks know, and "". Or None, and the reason why it does not fit."""
    if value.strip() == CANNOT_CHECK:
        return CANNOT_CHECK, ""
    if question.kind in (YES_NO, LOOK):
        value = value.strip()
        return (value, "") if value in question.choices else (None, "Choose one of these: %s" % ", ".join(question.choices))
    return typed_value(order, question, value, today, alone=True)


def typed_value(order, question, value, today, alone=False):
    """As read_answer(), for a text that the user typed into a field. 'alone': the page has only this field."""
    value = value.encode("utf-8", "replace").decode("utf-8").strip()
    if question.kind == WEEK:
        return (value, "") if week_start(value, today) else (
            None, "This is not a week that is over or has started. Write the year and the week as 4 digits, for example 2541")
    if question.kind == WARRANTY:
        answer = warranty_answer(value)
        return (answer, "") if answer else (None, "Write a date like 2029-12-28, or choose VALID, EXPIRED or NOT FOUND")
    if not value:
        return None, "Write the text, or choose: %s" % CANNOT_CHECK
    reason = box_numbers.mistake(order, question.name, value, alone) if question.kind == SERIAL and ".box_serial" in question.name else ""
    return (None, reason) if reason else (value, "")


def counting(progress):
    """The answers for the checks: the user's list, and what the user answered. An opened value of the list does not count."""
    answers = {**progress.listed, **{name: one.answer for name, one in progress.answers.items()}}
    return {name: answer for name, answer in answers.items() if answer is not None}


def opened(progress):
    """The questions that were opened again and have no new answer yet."""
    return frozenset(name for name, one in progress.answers.items() if one.answer is None)


def by_user(progress, findings):
    """The questions that the user answered, if the check still needs the answer."""
    return frozenset(one.name for one in findings.answered if progress.answers.get(one.name, Answer(None, "")).answer is not None)


def open_question(progress, name):
    """Remove an answer, so the question is open again. A value of the user's list does not come back by itself."""
    progress.answers[name] = Answer(None, "")


def _forget(progress, names):
    for name in names:
        progress.answers.pop(name, None)


def take_list(progress, listed, follow_ups):
    """A line of the user's list that changed since the last start replaces the answer. An empty line changes nothing."""
    for name, value in listed.items():
        if value != progress.listed.get(name):
            _forget(progress, [name, *follow_ups(name)])
            progress.looked_up.pop(split_name(name)[0], None)      # the user confirms the number and the warranty together
    progress.listed = {**progress.listed, **listed}


def ask_again(progress, findings):
    """After a stop: open the questions behind each result that is not OK or not checked, also an accepted one.

    If one of its questions is open anyway, its other answers stay. A value of the user's list stays too.
    """
    open_names = {question.name for question in findings.questions}
    for result in findings.results:
        if result.status not in (PASS, WARN) and not open_names.intersection(result.questions):
            for name in result.questions:
                if name in progress.answers:
                    open_question(progress, name)


def remove_old(progress, findings, follow_ups):
    """Remove each answer that belongs to another question than today's, and each one whose cause is open. True if there was one."""
    other = [question.name for question in findings.answered if question.name in progress.answers
             and progress.answers[question.name].text != seen_text(question)]
    for name in other:
        open_question(progress, name)
    ended = [name for question in findings.questions for name in follow_ups(question.name) if name in progress.answers]
    _forget(progress, ended)
    return bool(other or ended)


def other_lookups(progress, findings):
    """The warranty questions whose answer belongs to another serial number than the one to look up now.

    It remembers the number of each new answer. A number that is not known, or that does not match the part, waits.
    """
    not_ok = {pair.part for pair in findings.serials if pair.status == FAIL}
    hints = {split_name(one.name)[0]: dict(one.hints) for one in findings.answered if one.name.endswith(".warranty")}
    now = {part: hint["Type"] for part, hint in hints.items() if hint.get("Type", FROM_THE_BOX) != FROM_THE_BOX and TITLES[part] not in not_ok}
    before = {part: number for part, number in progress.looked_up.items() if part in hints}
    progress.looked_up = {**now, **before}
    return [part + ".warranty" for part, number in now.items() if match(part, before.get(part, number), number) != PASS]


def accept(progress, point):
    progress.accepted.update({mark(result): result.questions for result in point})


def end_marks(progress, point):
    for result in point:
        progress.accepted.pop(mark(result), None)


def remove_ended_marks(progress, findings):
    """An accepted point ends when it gets another result. While one of its own questions is open, that is not known."""
    there = {mark(result) for result in findings.results if result.status in NOT_CHECKED}
    open_names = {question.name for question in findings.questions}
    progress.accepted = {one: names for one, names in progress.accepted.items() if one in there or open_names.intersection(names)}
