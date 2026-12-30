"""Every question of the check, with a name that never changes.

The texts take the names and numbers of the order file: {gpu[power_plug]} is the entry power_plug in [gpu].
The names are in the list of readings and questions of the plan. The texts can change, the names cannot.
"""
from typing import NamedTuple

from pc_check.checks.signs import SIGNS, sign_text

CANNOT_CHECK = "cannot check"
TITLES = {"gpu": "GPU", "ssd": "SSD", "cpu": "CPU", "motherboard": "Motherboard", "ram": "RAM", "psu": "PSU",
          "cooler": "Cooler", "case": "Case", "ups": "UPS"}

YES_NO, LOOK, SERIAL, TEXT, WEEK, WARRANTY = "yes_no", "look", "serial", "text", "week", "warranty"
CHOICES = {YES_NO: ("yes", "no"), LOOK: ("new", "used", "not sure"), WARRANTY: ("VALID", "EXPIRED", "NOT FOUND")}


class Question(NamedTuple):
    name: str
    area: str
    kind: str
    text: str
    choices: tuple
    hints: tuple            # pairs of a short label and a text
    pc_off: bool | None     # must the PC be off, or is there a photo? The session decides it. None: not decided


# Each text has a large first line. The second line has the facts that the answer is about, and it can be empty.
# The last value is a hint. It explains, and holds no fact that the answer depends on.

# The questions that each part has. {title} is the name of the part, for example "RAM 1".
EVERY_PART = {
    "box_serial": (" serial", SERIAL, "What is the serial number (S/N) on the {title} box?", "",
                   "Do not copy P/N, Model or EAN. They are the same on every box"),
    "box_serial_again": (" serial", SERIAL, "{title}: read the box again", "{box} is not the number inside the part.",
                         "Type every character again"),
    "box_serial_last": (" serial", SERIAL, "{title}: read the box one last time", "{box} is still not the number inside the part.",
                        "Type every character again"),
    "sticker": (" serial", YES_NO, "Does the sticker on the {title} itself show this serial number?", "{box}{other_style}",
                "Look at the part, not at its box"),
    "sticker_serial": (" serial", SERIAL, "Which number is on the {title} itself?", "", ""),
    "warranty": (" warranty", WARRANTY, "When does the {title} warranty end?", "", ""),
    "warranty_again": (" warranty", WARRANTY, "{title}: read the end date again", "{value} is later than the usual {usual}.",
                       "Read the date on the official page or the invoice again"),
}

# All other questions: the area, the kind, the two lines of the text, and the hint.
OTHERS = {
    "gpu.box_part_number": ("GPU", YES_NO, "Does the P/N on the GPU box start with {gpu[board_number_start]}?", "",
                            "The driver does not report this number"),
    "gpu.invoice_serial": ("Invoice", YES_NO, "Does the invoice or warranty card show this GPU serial number?", "{serial}", ""),
    "gpu.power_cable": ("GPU cable", YES_NO, "Is the GPU power cable right?",
                        "Yes means: it is the {gpu[power_plug]} cable of the PSU itself, it is pushed fully in, and there is no gap.", ""),
    "gpu.slot": ("GPU slot", YES_NO, "Is the GPU in the slot {motherboard[gpu_slot]}?", "",
                 "Look for this name on the motherboard, or in its manual"),
    "cpu.date_code": ("CPU new", WEEK, "Which 4 digits are before the letters on the metal top of the CPU?", "",
                      "{cpu[date_code_hint]}"),
    "motherboard.power_sockets": ("Board power", YES_NO, "Is a cable in each of these power sockets?", "{sockets}", ""),
    "ram.quotation_model": ("RAM", TEXT, "What is the RAM part number (P/N) on your quotation?", "", "{ram[quotation_model_hint]}"),
    "ram.maker_label": ("RAM", YES_NO, "Do both RAM stickers show all of this?",
                        "V-Color, {sizes}, {ram[memory_type]}-{ram[min_rated_speed_mts]}, {ram[module_word]}. "
                        "The sticks report this maker: {makers}.", ""),
    "ram.part_number_label": ("RAM", YES_NO, "Do both RAM stickers show this part number?", "{model}", ""),
    "ram.date_code": ("RAM new", WEEK, "Which year and week are on the RAM stickers?", "",
                      "4 digits, for example 2641. This PC cannot read the date of each stick"),
    "psu.quotation_model": ("PSU", TEXT, "What are the PSU brand and model on your quotation?", "", "{psu[quotation_model_hint]}"),
    "psu.label": ("PSU", YES_NO, "Does the label of the power supply (PSU) show all of this?",
                  "{model}{psu[power_watts]}W, {psu[efficiency]}", ""),
    "cooler.model": ("Cooler", YES_NO, "Is the CPU cooler right, and do its fans turn?",
                     "Yes means: it is a {cooler[name]}, and all {cooler[fans]} fans on the radiator turn.", ""),
    "case.model": ("Case", YES_NO, "Is the case a {case[name]}?", "", ""),
    "ups.arrived": ("UPS", YES_NO, "Has the UPS arrived?", "", "The answer adds or removes questions, so it comes first"),
    "ups.label": ("UPS", YES_NO, "Does the UPS label show exactly this?",
                  "{ups[model_name]}, {ups[power_va]}VA / {ups[power_watts]}W, {ups[voltage_volts]}V", ""),
    "ups.plugged_in": ("UPS power", YES_NO, "Is the PC plugged into the UPS, and the UPS into the wall?", "", ""),
    "ups.battery_test": ("UPS power", YES_NO, "Did the PC stay on without wall power?", "", ""),
    "pc.new_promise": ("Promise", YES_NO, "Does the signed contract or invoice say that all parts are new?", "",
                       "For example: Hang hoa moi 100%"),
}

# A look at a part, and the sign of use that it tells.
LOOKS = {
    "gpu.sealed_box": "gpu_box", "gpu.contacts": "gpu_look", "cpu.sealed_box": "cpu_box", "motherboard.marks": "mb_look",
    "ram.contacts": "ram_look", "psu.marks": "psu_look", "cooler.marks": "cooler_look", "case.marks": "case_look",
    "ups.event_log": "ups_log", "ups.marks": "ups_look",
}
LOOK_TEXTS = {
    "gpu.sealed_box": "GPU: what does the box look like?",
    "gpu.contacts": "GPU: what do the contacts and the power socket look like?",
    "cpu.sealed_box": "CPU: what does the box look like?",
    "motherboard.marks": "Motherboard: what do the screw holes, slots and sockets look like?",
    "ram.contacts": "RAM: what do the gold contacts look like?",
    "psu.marks": "PSU: what do the sockets and the fan look like?",
    "cooler.marks": "Cooler: what do the radiator and fans look like?",
    "case.marks": "Case: what do the panels and screws look like?",
    "ups.event_log": "UPS: what does its event log show?",
    "ups.marks": "UPS: what does the outside look like?",
}

# The steps of the battery test come before its question.
STEPS = {
    "ups.battery_test": (
        ("First", "Charge the UPS. Stop the GPU stress program and save your work."),
        ("Then", "Switch off the wall power for {ups[battery_test_seconds]} seconds, and switch it on again.")),
}
HELP = "Help"       # the label of the hint in the tables above


def split_name(name):
    """ram.sticker_1 -> the part ram, the topic sticker, and the title RAM 1."""
    part, topic = name.split(".")
    if part == "ram" and topic.endswith(("_1", "_2")):
        return part, topic[:-2], "RAM " + topic[-1]
    return part, topic, TITLES.get(part, "")


def question(order, name, hints=(), words=None):
    """The question with this name. 'words' are the values that the order file does not have."""
    part, topic, title = split_name(name)
    if name in LOOKS:
        sign = SIGNS[LOOKS[name]]
        area, kind, text = TITLES[part] + " new", LOOK, LOOK_TEXTS[name]
        hints = tuple((label, sign_text(order, value))
                      for label, value in (("Look", sign.check), ("NEW", sign.fresh), ("USED", sign.used)))
    else:
        area, kind, *lines, help_text = OTHERS[name] if name in OTHERS else EVERY_PART[topic]
        area = area if name in OTHERS else TITLES[part] + area
        words = {**order, "title": title, **(words or {})}
        text = "\n".join(line for line in (line.format(**words) for line in lines) if line.strip())
        fixed = ((HELP, help_text), *STEPS.get(name, ()))
        hints = (*((label, value.format(**words)) for label, value in fixed if value.format(**words).strip()), *hints)
    return Question(name, area, kind, text, (*CHOICES.get(kind, ()), CANNOT_CHECK), hints, None)


def in_one_line(question):
    """The text of a question, for a result that quotes it."""
    return question.text.replace("\n", " ")
