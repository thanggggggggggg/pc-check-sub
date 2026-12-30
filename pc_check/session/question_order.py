"""The order of the questions, and which ones need the PC to be off.

The groups are in the list "Session and progress" of the plan, with the reasons. A follow-up comes directly
after its cause.
"""
from pc_check.checks.questions import TITLES, split_name

GROUPS = {
    "first": """
        ups.arrived""",
    "numbers": """
        gpu.box_serial gpu.box_serial_again gpu.box_serial_last gpu.box_part_number
        ssd.box_serial ssd.box_serial_again ssd.box_serial_last cpu.box_serial cpu.date_code
        motherboard.box_serial motherboard.box_serial_again motherboard.box_serial_last
        ram.box_serial_1 ram.box_serial_2 ram.quotation_model psu.box_serial psu.quotation_model
        cooler.box_serial case.box_serial ups.box_serial""",
    "look, PC on": """
        gpu.sealed_box gpu.slot gpu.power_cable cpu.sealed_box cpu.sticker cpu.sticker_serial
        motherboard.power_sockets psu.label psu.marks cooler.model cooler.marks
        case.model case.sticker case.sticker_serial case.marks
        ups.label ups.sticker ups.sticker_serial ups.event_log ups.marks ups.plugged_in""",
    "papers": "gpu.invoice_serial pc.new_promise " + " ".join(
        "%s.warranty %s.warranty_again" % (part, part) for part in TITLES),
    "battery test": """
        ups.battery_test""",
    "PC off": """
        gpu.contacts gpu.sticker gpu.sticker_serial ssd.sticker ssd.sticker_serial
        motherboard.marks motherboard.sticker motherboard.sticker_serial
        ram.contacts ram.sticker_1 ram.sticker_serial_1 ram.sticker_2 ram.sticker_serial_2
        ram.maker_label ram.part_number_label ram.date_code
        psu.sticker psu.sticker_serial cooler.sticker cooler.sticker_serial""",
}
ORDER = tuple(name for names in GROUPS.values() for name in names.split())
PLACE = {name: number for number, name in enumerate(ORDER)}
PC_OFF = frozenset(GROUPS["PC off"].split())
BATTERY_TEST = "ups.battery_test"

# These questions exist only because of the answer to another one.
FOLLOW_UPS = {"box_serial": ("box_serial_again", "box_serial_last"), "box_serial_again": ("box_serial_last",),
              "sticker": ("sticker_serial",), "warranty": ("warranty_again",)}

# The PC knows the number inside these parts, and compares it with the one on the box. These pages can show it.
COMPARED = ("gpu", "ssd", "motherboard")
SHOW_NUMBER_INSIDE = {"gpu.invoice_serial": "gpu",
                      **{"%s.%s" % (part, topic): part for part in COMPARED for topic in ("warranty", "warranty_again")}}


def in_order(questions):
    """The questions in their order, each one with the mark if the PC must be off."""
    return [question._replace(pc_off=question.name in PC_OFF) for question in sorted(questions, key=lambda one: PLACE[one.name])]


def follow_ups(name):
    """ram.sticker_1 -> ram.sticker_serial_1"""
    part, topic, _ = split_name(name)
    end = name.removeprefix("%s.%s" % (part, topic))
    return ["%s.%s%s" % (part, other, end) for other in FOLLOW_UPS.get(topic, ())]


def open_box_question(questions, part):
    """The open question about the number on the box of this part, or None."""
    return next((question for question in questions if question.name.startswith(part + ".box_serial")), None)


def next_question(questions, saved):
    """The question that comes now: the saved one if it is still open, or else the first one.

    While the number on the box is open, no page may show the number inside: the user could copy it. So the question
    about the box comes before such a page.
    """
    now = next((one for one in questions if one.name == saved), questions[0] if questions else None)
    part = SHOW_NUMBER_INSIDE.get(now.name) if now else None
    return part and open_box_question(questions, part) or now
