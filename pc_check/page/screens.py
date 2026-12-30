"""The screens before the first question. Each function gets values and returns a Screen. None of them changes anything."""
from pc_check.examples import EXAMPLES
from pc_check.html import join, lead, note, row, tag
from pc_check.page.frame import NO_STOP, START_AGAIN, Screen, action, command_line, form, go

RELOAD_SECONDS = 2
ALL_SAVED, NO_ANSWERS = "All answers are saved.", "You gave no answers since the start."
NO_HEAT_RESULT = "The heat test has no result and must run again."
WORDS = {"MISSING": ("NEEDED", "word bad"), "CHECK": ("LOOK AT THIS", "word warn")}      # of a readiness point


def practice_start(command):
    rows = [row(tag("button", one.title, name="example", value=one.name), tag("span", one.text)) for one in EXAMPLES]
    return Screen("Practice", "Choose a practice PC", join(
        lead("Practice works like the real check, but the app plays a made-up PC. It does not read this PC and needs no password."),
        tag("form", tag("div", *rows, class_="card"), method="post", action="practice"),
        tag("p", "For the real check, stop the app and type ", tag("span", command, class_="num"))))


def reading(slow, again=False):
    """'again': the user pressed "Read again" in the middle of a check."""
    return Screen("Reading the parts", "Reading the parts of this PC", join(
        lead("Wait a moment. The app only reads. It changes nothing on this PC and sends nothing."),
        note(tag("p", "This takes longer than normal. You can wait, or stop the app and start it again.")) if slow else None,
        tag("div", tag("p", tag("b", "Next: numbers, then the heat test.")),
            tag("p", "Get the handover list and a light. Ask the seller to stay with you."), class_="card") if not again else None),
        refresh=RELOAD_SECONDS)


def cannot_read(reason, command, not_saved=""):
    saved = "Your last answers are NOT saved: %s." % not_saved if not_saved else "Your answers are saved."
    return Screen("The app cannot read the parts", "The app cannot read the parts of this PC", join(
        note(tag("p", tag("b", reason + ".")), tag("p", saved + " Press Stop, then type the start command again."), bad=True),
        command_line(command)))


def welcome_back(saved, notes):
    """'saved' is date and time of the saved check, for example 2026-12-31T14:05:10."""
    return Screen("Welcome back", "Welcome back", join(
        lead("Your check from %s is saved." % saved.replace("T", ", ")[:17]),
        list_notes(notes),
        row(action("Go on", "go-on", "main")),
        tag("p", "Start again if any part was changed."),
        row(go("Start again from zero", START_AGAIN, None), tag("span", "This forgets all answers and the heat test."))))


def start_again(what_stays, origin):
    return Screen("Start again?", "Start again from zero?", join(
        note(tag("p", "The app forgets all answers, all accepted points and the heat test. " + what_stays), bad=True),
        row(go("Keep my answers", look="button main"), form(origin, "start-again", tag("button", "Forget them and start again")))))


def missing(points, reason):
    """'points' are the readiness points about the PC. 'reason' says why all questions start again, or it is empty."""
    wrong = sorted((point for point in points if point.wrong), key=lambda point: list(WORDS).index(point.word))
    good = [tag("li", point.text) for point in points if not point.wrong]
    heading = "1 thing is missing" if len(wrong) == 1 else "%d things are missing" % len(wrong)
    return Screen("Before you start", heading, join(
        reason_note(reason),
        lead("The app never installs anything. Copy the commands, stop the app, and run them in the terminal. "
             "Then type the start command again."),
        *map(_card, wrong),
        tag("details", tag("summary", "1 point is OK" if len(good) == 1 else "%d points are OK" % len(good)), tag("ul", *good)) if good else None,
        row(action("Stop the app", "stop", "main"), action("Go on without them", "missing"))))


def _card(point):
    word, look = WORDS[point.word]
    return tag("div", tag("p", tag("span", word, class_=look), " ", tag("b", point.wrong)), tag("p", point.why),
               tag("div", tag("span", point.command, class_="num"), class_="command") if point.command else None,
               tag("p", tag("b", "Restart the PC after this: %s." % ("yes" if point.restart else "no"))), class_="card")


def numbers_not_taken():
    return note(tag("p", tag("b", "The numbers that you just sent are NOT saved."), " The numbers of this check are already confirmed, perhaps in "
                    "another tab. To change one, open Result so far and press Answer again."), bad=True, role="alert")


def reason_note(reason):
    """Why all questions start again."""
    return note(tag("p", tag("b", reason + "."))) if reason else None


def list_notes(notes):
    """What the user must know about serials.txt."""
    return note(*(tag("p", tag("b", one.about + ":"), " " + one.text) for one in notes)) if notes else None


# ------------------------------------------------------------ The end

def stop_first(unsaved, typed):
    """'unsaved': why the last answers are not saved, or "". 'typed': the user changed numbers and did not save them."""
    reasons = [tag("p", tag("b", "Your last answers are not saved: %s." % unsaved)) if unsaved else None,
               tag("p", tag("b", "You changed numbers that are not saved.")) if typed else None]
    lost = "these answers" if not typed else "these numbers" if not unsaved else "these answers and numbers"
    return Screen("Stop?", "Stop the app?", join(
        note(*reasons, bad=True),
        row(go("Go back", look="button main"), action("Stop and lose " + lost, "stop", name="lose", value="yes"))), stop=NO_STOP)


def stopped(command, first, files):
    """'first' says if everything is saved, or what is lost. 'files' says what the files of the result hold, or it is empty."""
    return Screen("Stopped", "The app has stopped", join(
        lead(first + " You can close this page and switch the PC off."),
        tag("p", files) if files else None,
        tag("div", tag("p", "To go on, type this in a terminal, in the project folder:"), command_line(command), class_="card")), stop=NO_STOP)


def old_link(command):
    return Screen("This link is old", "This link is old", join(
        lead("The app gets a new address at each start. Type the start command again: it opens the right page."),
        tag("div", command_line(command), class_="card")), stop=NO_STOP)


def app_mistake(what, command):
    return Screen("The app made a mistake", "The app made a mistake", join(
        note(tag("p", tag("b", "This page cannot be shown (%s)." % what)),
             tag("p", "Your saved answers are still there. Press Stop, then type the start command again."), bad=True),
        command_line(command)))
