"""Compares the serial number on the box with the one of the part."""
import re

from pc_check.checks.base import FAIL, LOOKED, MEASURED, NOT_EVALUATED, PASS, WARN, SerialPair
from pc_check.checks.questions import CANNOT_CHECK, TITLES

HELP = ("First look for a second S/N on the box: some brands print their own number too. "
        "If none matches, ask the seller to explain before you pay.")
NO_STICKER = "If the part has no number you can see, you can accept it unchecked at the end."
TYPE_ALL = "Type every character from the box."
OTHER_STYLE = "other: "     # before a number inside the stick that has another style than the one on the box
FILLER = re.compile("NONE|UNKNOWN|NOTSPEC|NOTAVAIL|NOTSUPP|NOTAPPL|INSUFF|DEFAULT|TOBEFILLED|SYSTEMSERIAL|SERIALNUM|0?123456789")


def without_label(text):
    """The number alone, if the user also copied 'S/N:'."""
    return re.sub(r"^\s*(S/N\s*[:#]?|SN\s*[:#]|SERIAL[^:]*:)", "", text.upper()).strip()


def clean(text):
    """Ignore 'S/N:', spaces and dashes, and treat the letters O and I as 0 and 1."""
    return re.sub("[^0-9A-Z]", "", without_label(text)).replace("O", "0").replace("I", "1")


def is_number(text):
    """False for a word like 'none', which the user writes if there is no number. Zeros alone are no number either."""
    return any(digit in without_label(text) for digit in "123456789")


def readable(serial):
    """False for the filler texts that some parts report instead of a serial number."""
    text = re.sub("[^0-9A-Z]", "", (serial or "").upper())
    return len(text) >= 4 and bool(text.strip("0")) and bool(text.strip("F")) and not FILLER.match(text)


def match(part, box, inside):
    """PASS, FAIL, or NOT_EVALUATED if one number is only a piece of the other."""
    got, wanted = clean(box), clean(inside)
    if part == "motherboard":       # the label starts with SN, the board may leave it out
        got, wanted = got.removeprefix("SN"), wanted.removeprefix("SN")
    if part == "ups":               # some lists and barcodes put one more S before an APC number
        got, wanted = (re.sub("^S(?=[0-9A-Z]{2}[0-9]{4})", "", text) for text in (got, wanted))
    if part == "ram" and re.fullmatch("[0-9]{9,10}", got) and re.fullmatch("[0-9A-F]{8}", wanted):
        got = "%08X" % int(got)     # the label can show the stored number in decimal
    # Owners report that Samsung boxes leave out the last character.
    if got == wanted or (part == "ssd" and len(got) == 14 and wanted[:-1] == got):
        return PASS
    return NOT_EVALUATED if got and (got in wanted or wanted in got) else FAIL


class Label:
    """The serial number of one part. 'stick' is 1 or 2 for the RAM, and 0 for all other parts."""

    def __init__(self, check, part, stick=0):
        self.check, self.part, self.end = check, part, "_%d" % stick if stick else ""
        self.title = TITLES[part] + (" %d" % stick if stick else "")
        self.asked = [self.name("box_serial")]

    def name(self, topic):
        return "%s.%s%s" % (self.part, topic, self.end)

    def ask_box(self, topic="box_serial", **words):
        """The number on the box, CANNOT_CHECK, or None if the question is open."""
        return self.check.ask(self.name(topic), **words)

    def add(self, status, text, todo="", box="", inside="not checked", how=MEASURED):
        text = "%s %s" % (self.title, text)
        self.check.found.serials.append(SerialPair(self.title, box or "-", inside, status, text))
        self.check.add(status, TITLES[self.part] + " serial", text, todo, how, self.asked)


def compare_inside(check, part, inside):
    """GPU, SSD and motherboard: the PC knows their number. Return the questions about the number on the box."""
    label = Label(check, part)
    _compare_inside(label, inside)
    return tuple(name for name in label.asked if name.startswith(part + ".box_serial"))


def _compare_inside(label, inside):
    """Ask for up to two more looks at the box, if its number is another one."""
    part, box = label.part, label.ask_box()
    if not readable(inside):
        compare_sticker(label)
        return
    if box in (None, CANNOT_CHECK):
        label.add(NOT_EVALUATED, "serial is %s, but the number on the box is not known" % inside,
                  "Ask the seller for the %s box and compare this number." % label.title, inside=inside)
        return
    for topic in ("box_serial_again", "box_serial_last"):
        if match(part, box, inside) == PASS:
            break
        again = label.ask_box(topic, box=box)
        label.asked.append(label.name(topic))
        if again is None:
            label.add(NOT_EVALUATED, "serial does not match yet: inside %s, box or list %s" % (inside, box),
                      "Look at the box again.", box, inside)
            return
        if again == CANNOT_CHECK:       # it is really like this
            break
        box = again
    _add_comparison(label, box, inside)


def _add_comparison(label, box, inside):
    status = match(label.part, box, inside)
    both = "inside %s, box or list %s" % (inside, box)
    if status == PASS:
        short = clean(box) != clean(inside) and label.part == "ssd"
        label.add(PASS, "serial MATCHES: %s%s" % (inside, " (the box leaves out the last character)" if short else ""),
                  box=box, inside=inside)
    elif status == FAIL:
        label.add(FAIL, "serial does NOT MATCH: " + both, HELP, box, inside)
    else:
        label.add(NOT_EVALUATED, "serial matches only in part: " + both,
                  TYPE_ALL + " If the box really shows less, compare the sticker on the part.", box, inside)


def compare_sticker(label, inside="", yes=PASS):
    """Software cannot compare this number, so the user compares the sticker with the box.

    'inside' is a number in another style that the stick reports. Then "yes" is only a warning.
    """
    box = label.ask_box()
    if box in (None, CANNOT_CHECK) or not is_number(box):
        wrote = "" if box in (None, CANNOT_CHECK) else ", because '%s' is no number" % box
        label.add(NOT_EVALUATED, "serial: the number on the box is not known" + wrote,
                  "Find the S/N on the box, then compare it with the sticker on the part. " + NO_STICKER, how=LOOKED)
        return
    other_style = "The stick reports %s, which is another style of number." % inside if inside else ""
    answer = label.check.ask(label.name("sticker"), other_style=". " + other_style if inside else "", box=box)
    label.asked.insert(0, label.name("sticker"))
    by_eye = OTHER_STYLE + inside if inside else "checked by eye"
    question = "serial: %sdoes the sticker on the part show %s? -> " % (other_style + " " if inside else "", box)
    if answer == "yes":
        label.add(yes, question + "yes", "Keep a photo of the sticker, and ask the seller why the numbers are different.",
                  box, by_eye, LOOKED)
    elif answer == "no":
        _compare_other_sticker(label, box, by_eye)
    else:
        label.add(NOT_EVALUATED, question + "not checked",
                  "Look at the sticker with the PC switched off, or at a photo of it. " + NO_STICKER, box, how=LOOKED)


def _compare_other_sticker(label, box, by_eye):
    """The sticker shows another number. Perhaps it is the same number in another form."""
    sticker = label.check.ask(label.name("sticker_serial"))
    label.asked.append(label.name("sticker_serial"))
    if sticker is None:
        label.add(NOT_EVALUATED, "serial: the sticker shows another number than %s" % box, "Type the number on the sticker.",
                  box, how=LOOKED)
    elif sticker != CANNOT_CHECK and match(label.part, box, sticker) == PASS:
        label.add(PASS, "serial MATCHES: %s" % sticker, "", box, sticker, LOOKED)
    else:
        other = "" if sticker == CANNOT_CHECK else sticker
        label.add(FAIL, "serial does NOT MATCH: on the part %s, box or list %s" % (other or "another number", box),
                  HELP, box, other or by_eye, LOOKED)


# ------------------------------------------------------------ RAM

def compare_ram(check, inside):
    """Match two box numbers with the sticks. One stick can only match one number."""
    labels = [Label(check, "ram", stick) for stick in (1, 2)]
    answers = [label.ask_box() for label in labels]
    if None in answers:
        both = [name for label in labels for name in label.asked]
        for label, box in zip(labels, answers):
            label.asked = both
            label.add(NOT_EVALUATED, "serial: the numbers of both boxes are compared together, and one is not known yet",
                      "Type the S/N of both sticks.", box if box != CANNOT_CHECK else "", how=LOOKED)
        return
    boxes = ["" if box == CANNOT_CHECK else box for box in answers]
    left = [serial for serial in inside if readable(serial)]
    hidden = len(inside) - len(left)        # sticks that do not tell their number
    same = bool(boxes[0]) and clean(boxes[0]) == clean(boxes[1])
    parts = list(zip(labels, boxes))[:1 if same else 2]
    pairs = _best_pairs(parts, left, hidden)
    one_fits = any(status == PASS for status, _ in pairs.values())
    for label, box in parts:
        status, stick = pairs.get(label, (None, ""))
        _add_stick(label, box, status, stick, one_fits, no_stick=not (hidden or not inside or not box))
    if same:
        labels[1].add(NOT_EVALUATED, "serial: the same number %s is written for both RAM sticks, so one stick is not checked" % boxes[1],
                      "Write the S/N of each stick. Only one S/N for the kit? Accept this point at the end.",
                      boxes[1], left[0] if left else "not checked")


def _best_pairs(parts, left, hidden):
    """label -> (status, number of the stick). 'left' loses each stick that got a pair."""
    pairs = {}
    for wanted in (PASS, NOT_EVALUATED, FAIL):      # the best pairs first
        for label, box in parts:
            stick = next((serial for serial in left if box and match("ram", box, serial) == wanted), None)
            # A number that fits no stick can still belong to a stick that hides its number.
            waiting = [other for other, number in parts if number and other not in pairs]
            if label not in pairs and stick and (wanted != FAIL or len(waiting) > hidden):
                pairs[label] = (wanted, stick)
                left.remove(stick)
    return pairs


def _add_stick(label, box, status, stick, one_fits, no_stick):
    both = "inside %s, box or list %s" % (stick, box)
    if status == PASS:
        other = "" if clean(box) == clean(stick) else " (the same number as %s)" % box
        label.add(PASS, "serial MATCHES: %s%s" % (stick, other), "", box, stick)
    elif status == NOT_EVALUATED:
        label.add(NOT_EVALUATED, "serial matches only in part: " + both, TYPE_ALL, box, stick)
    elif status == FAIL and (len(clean(stick)) == len(clean(box)) or one_fits):     # the other stick shows the same style
        label.add(FAIL, "serial does NOT MATCH: " + both, HELP, box, stick)
    elif status == FAIL:
        compare_sticker(label, stick, yes=WARN)
    elif no_stick:
        label.add(FAIL, "serial %s: there is no second stick" % box, "Ask the seller to show both sticks.", box, "no stick")
    else:
        compare_sticker(label)


def best_number(check, part):
    """The number inside the part, or the one from the box if it is longer or the only one. Can be empty."""
    for pair in check.found.serials:
        if pair.part == TITLES[part]:
            numbers = [without_label(text) for text in (pair.inside, pair.box) if text != "-"]
            # A text with a space, like 'checked by eye', is not a number from the part.
            return max([text for text in numbers if " " not in text] or numbers[1:] or [""], key=lambda text: len(clean(text)))
    return ""
