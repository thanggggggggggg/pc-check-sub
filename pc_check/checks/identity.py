"""What changes when somebody replaces a part: the serial numbers inside the PC, and the models of GPU and CPU."""
from pc_check.checks.base import Check
from pc_check.checks.formats import ram_sticks
from pc_check.checks.questions import TITLES
from pc_check.checks.serials import readable
from pc_check.checks.ssd import ordered_drive

KINDS = {**{part: TITLES[part] for part in ("gpu", "ssd", "motherboard", "ram", "cpu")}, "gpu_model": "GPU"}      # and the name to show
LISTS = ("ram", "gpu_model")        # the others are one text


def parts_inside(inputs):
    """gpu, ssd, motherboard and ram are serial numbers. cpu and gpu_model are models, because a wrong part can have no number.

    A value that cannot be read is left out. The numbers of all sticks are one value. So a stick that is gone, or that
    hides its number, is a difference too.
    """
    c = Check(inputs)
    numbers = {"gpu": (c.value("gpu_values") or {}).get("serial"), "ssd": _drive_number(c),
               "motherboard": (c.value("board") or {}).get("board_serial")}
    found = {part: number for part, number in numbers.items() if readable(number)}
    sticks = [stick.get("Serial Number") for stick in ram_sticks(c.value("memory_table"))]
    if any(readable(number) for number in sticks):
        found["ram"] = sorted(number if readable(number) else "" for number in sticks)
    cards = [(card["vendor"], card["device"], card["class"]) for card in c.value("graphics_cards") or ()]
    if cards and all(all(card) for card in cards):
        found["gpu_model"] = sorted("%s:%s" % card[:2] for card in cards)
    if (c.value("cpu") or {}).get("model name"):
        found["cpu"] = c.value("cpu")["model name"]
    return found


def _drive_number(c):
    """The number of the ordered SSD. If a wrong one is inside, its number counts, so the right one is noticed later."""
    drives = [ordered_drive(c), *(c.value("nvme_drives") or ())]
    return next((drive["serial"] for drive in drives if drive and readable(drive["serial"])), None)


def replaced(before, now):
    """The names of the parts that are not the same any more. A value that is missing on one side is not compared."""
    return list(dict.fromkeys(KINDS[kind] for kind, value in before.items() if kind in now and now[kind] != value))
