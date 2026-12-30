"""Translates what the old tool asked, heard and measured into the names and forms of the new app."""
import base64
import re
import struct

from pc_check.checks import CANNOT_CHECK
from pc_check.checks.formats import week_start
from pc_check.checks.warranty import warranty_answer
from pc_check.reader.graphics import HEAT_VALUES

PARTS = {"GPU": "gpu", "SSD": "ssd", "CPU": "cpu", "MOTHERBOARD": "motherboard", "RAM": "ram", "PSU": "psu", "COOLER": "cooler",
         "CASE": "case", "UPS": "ups"}
SCALE = 10 / 0.0005     # the old tests shorten the full heat test of 10 minutes to 0.0005 minutes
MODELS = {"PSU MODEL": "psu", "RAM MODEL": "ram"}

# A part of the old question -> the new name. {part} is the name of the part in the question.
SERIAL_QUESTIONS = (
    (r"printed on the (.+) BOX\.", "box_serial"),
    (r"every character of the S/N on the (.+) BOX\.", "box_serial_again"),
    (r"Does the sticker on the (.+) itself show", "sticker"),
    (r"number that is on the (.+) itself\.", "sticker_serial"),
    (r"([A-Z]+) warranty: end date", "warranty"),
    (r"([A-Z]+) warranty: type the end date again", "warranty_again"),
)
QUESTIONS = {
    "does not report the board part number": "gpu.box_part_number", "also show GPU serial": "gpu.invoice_serial",
    "GPU, sealed box": "gpu.sealed_box", "GPU, contacts": "gpu.contacts", "GPU power cable the PSU's own": "gpu.power_cable",
    "Is the GPU in the slot": "gpu.slot", "CPU, sealed box": "cpu.sealed_box", "CPU: type the 4 digits": "cpu.date_code",
    "Motherboard, screw holes": "motherboard.marks", "Are motherboard power sockets": "motherboard.power_sockets",
    "RAM part number (P/N) from your": "ram.quotation_model", "The sticks report this maker": "ram.maker_label",
    "Do both RAM stickers show part number": "ram.part_number_label", "cannot read the date of each RAM": "ram.date_code",
    "RAM, gold contacts": "ram.contacts", "PSU brand and model from your": "psu.quotation_model",
    "Does the power supply (PSU) label": "psu.label", "PSU, sockets and fan": "psu.marks", "Is the CPU cooler a": "cooler.model",
    "Cooler, radiator": "cooler.marks", "Is the case a": "case.model", "Case, panels": "case.marks",
    "Has the UPS arrived": "ups.arrived", "Does the UPS label": "ups.label", "UPS, its own event log": "ups.event_log",
    "UPS, outside": "ups.marks", "Is the PC plugged into the UPS": "ups.plugged_in",
    "Did the PC stay on while": "ups.battery_test", "say that all parts are new": "pc.new_promise",
}
KEYS = (        # what an old result depends on, if it is no question
    (r"S/N on the (.+) box", "box_serial"), (r"S/N on the (.+) sticker", "sticker_serial"), (r"quotation (.+) MODEL", "quotation_model"),
    (r"(.+) WARRANTY", "warranty"), (r"(CPU|RAM) DATE", "date_code"))
NO_QUESTION = ("Press Enter when it is running", "Your choice:", "Enter = continue", "Repeat the heat test?")
YES_NO = {"y": "yes", "yes": "yes", "n": "no", "no": "no"}
LOOK = {"n": "new", "new": "new", "u": "used", "used": "used", "?": "not sure", "not sure": "not sure"}
KEYS_TO_PRESS = {"yes": "y", "no": "n", "new": "n", "used": "u", "not sure": "?"}


class UnknownQuestion(ValueError):
    """The comparison does not know this old question. The text can hold a serial number, so nobody prints it."""


def part_name(old, topic):
    """RAM 1 and box_serial -> ram.box_serial_1."""
    part, _, stick = old.partition(" ")
    return "%s.%s%s" % (PARTS[part], topic, "_" + stick if stick else "")


def question_name(text):
    """The new name of an old question. None for the prompts that belong to the session and the page."""
    for pattern, topic in SERIAL_QUESTIONS:
        found = re.search(pattern, text)
        if found:
            return part_name(found[1], topic)
    for part, name in QUESTIONS.items():
        if part in text:
            return name
    if any(prompt in text for prompt in NO_QUESTION):
        return None
    raise UnknownQuestion("The comparison does not know this old question: " + text)


def key_name(key):
    """The new name of something that an old result depends on: a question, or a value that the user typed."""
    for pattern, topic in KEYS:
        found = re.fullmatch(pattern, key)
        if found:
            return part_name(found[1], topic)
    return question_name(key)


def old_reply(text, answer):
    """What a user of the old tool types for this answer of the new app. Enter is "cannot check"."""
    if answer in (None, CANNOT_CHECK):
        return ""
    return KEYS_TO_PRESS.get(answer, "") if "y = yes" in text or "n = new" in text else answer


def answers(replies, today):
    """The answer that counted for each question. The old tool asks again after a wrong key."""
    given = {}
    for text, reply in replies:
        name = question_name(text)
        if name and name.endswith("box_serial_again") and name in given:
            name = name.replace("_again", "_last")
        value = _answer(name, text, reply.strip(), today) if name else None
        if value:
            given[name] = value
    return given


def _answer(name, text, reply, today):
    """None if the old tool did not take it."""
    if not reply:
        kept = re.search(r"Enter = keep (.+): $", text)     # the user corrects a point, but keeps this value of the list
        return kept[1] if kept else CANNOT_CHECK
    if "y = yes" in text:
        return YES_NO.get(reply.lower())
    if "n = new" in text:
        return LOOK.get(reply.lower())
    if ".warranty" in name:
        return warranty_answer(reply)
    if name.endswith(".date_code"):
        return reply if week_start(reply, today) else None
    return reply.encode("utf-8", "replace").decode("utf-8")


def user_list(serial_list):
    """The values of the user's list with their new names, and the two models of the quotation."""
    values, models = {}, {part: "" for part in MODELS.values()}
    for name, value in serial_list.items():
        if name in MODELS:
            models[MODELS[name]] = value
        elif name == "CPU DATE":
            values["cpu.date_code"] = value
        elif name.endswith(" WARRANTY"):
            values[part_name(name.removesuffix(" WARRANTY"), "warranty")] = value
        else:
            values[part_name(name, "box_serial")] = value
    return values, models


# ------------------------------------------------------------ Measurements

def _base64(raw):
    return base64.b64encode(raw).decode("ascii")


def health_log(use):
    """The finished SSD counters of an old test, as the log that an SSD gives. None: not readable."""
    if use is None:
        return None
    raw = bytearray(512)
    raw[5] = use["worn"]
    for place, value in ((32, round(use["read"] * 1e12 / 512000)), (48, round(use["tb"] * 1e12 / 512000)), (112, use["starts"]),
                         (128, use["hours"]), (144, use["cuts"]), (160, use["faults"])):
        raw[place:place + 16] = value.to_bytes(16, "little")
    return {"log": _base64(raw)}


def test_log(hours):
    """The finished list of self-tests of an old test, as the log that an SSD gives."""
    if hours is None:
        return None
    raw = bytearray(b"\x0f" * 564)      # 0xF in the first half byte: an empty place
    for n, hour in enumerate(hours):
        raw[4 + 28 * n:32 + 28 * n] = struct.pack("<B3xQ16x", 0x10, hour)
    return _base64(raw)


def tpm_answer(raw):
    return {"value": _base64(raw)} if raw else {"missing": "The security chip (TPM) gave no answer"}


def heat_test(calls, cpu_temperature, arguments):
    """The heat test as the old tool saw it. 'calls' are its commands with the answers and the CPU temperature."""
    minutes = float(arguments[arguments.index("--minutes") + 1])
    if minutes <= 0:
        return None
    samples, log = [], None
    names = {spelling: name for name, spellings in HEAT_VALUES.items() for spelling in spellings}
    for command, answer, temperature in calls:
        asked = command[3].partition("=")[2] if command[0] == "nvidia-smi" and len(command) > 3 else None
        if asked == "temperature.gpu":
            samples.append({"cpu_temperature": temperature, **dict.fromkeys(HEAT_VALUES)})
        if asked in names and samples and samples[-1][names[asked]] is None and answer and not answer.startswith("["):
            samples[-1][names[asked]] = answer
        if command[0] == "dmesg":
            log = answer
    samples = samples or [{"cpu_temperature": cpu_temperature, **dict.fromkeys(HEAT_VALUES)}] * 4      # no driver, so no commands
    return {"planned_minutes": round(minutes * SCALE, 3), "samples": samples, "system_log": log}
