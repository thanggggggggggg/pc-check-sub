"""The graphics card: the right model, its slot and cable, its serial number, signs of use, and warranty."""
import re

from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import FAIL, NOT_EVALUATED, PASS, WARN, Check, Command
from pc_check.checks.formats import number

NVIDIA, GRAPHICS_CLASS = "0x10de", "0x03"
NVIDIA_CARDS = {
    "2bb1": "RTX PRO 6000 Blackwell Workstation Edition (600W)",
    "2bb2": "RTX PRO 6000D Blackwell (reduced version)",
    "2bb4": "RTX PRO 6000 Blackwell Max-Q (300W version)",
    "2bb5": "RTX PRO 6000 Blackwell Server Edition (no fans)",
    "2bb9": "RTX 6000D",
    "2bbc": "RTX PRO 6000D Blackwell Max-Q",
    "26b1": "RTX 6000 Ada (older, 48GB)",
    "2230": "RTX A6000 (older, 48GB)",
    "1e30": "Quadro RTX 6000/8000 (much older)",
    "2b85": "GeForce RTX 5090 (gaming card, 32GB)",
    "2684": "GeForce RTX 4090 (gaming card, 24GB)",
}
# Cards with these maker IDs were made for another PC brand.
PC_BRANDS = {"0x17aa": "Lenovo", "0x103c": "HP", "0x1590": "HPE", "0x1028": "Dell"}
UPDATE_DRIVER = "Update the NVIDIA driver."


def check(inputs):
    c = Check(inputs)
    card = _find_card(c)
    if card:
        _check_model(c, card)
        _check_maker(c, card["subsystem_vendor"])
        _check_driver(c)
        _check_slot_speed(c, card)
    _check_by_eye(c)
    _check_serial(c)
    _check_memory_history(c)
    looks.look(c, "gpu.sealed_box", used=WARN)
    looks.look(c, "gpu.contacts")
    warranty.check_warranty(c, "gpu")
    c.close("GPU", "Invoice", *(["GPU settings"] if c.order["gpu"]["ecc_memory"] else []))
    return c.found


def _driver_value(c, name):
    return (c.value("gpu_values") or {}).get(name)


def _find_card(c):
    """The first NVIDIA card. A device that does not say what it is can be another one."""
    devices = c.value("graphics_cards")
    cards = [device for device in devices or () if device["vendor"] == NVIDIA
             and (device["class"] or "").startswith(GRAPHICS_CLASS)]
    unknown = devices is None or any(device["vendor"] is None or device["class"] is None for device in devices)
    if unknown:
        c.add(NOT_EVALUATED, "GPU", "A device in this PC does not say if it is a graphics card" if devices else
              "The list of graphics cards could not be read", "Try a newer Ubuntu version.")
    if not cards and unknown:       # the heat test uses this area too, so its result alone would hide that nobody saw the slot
        c.add(NOT_EVALUATED, "PCIe", "The width and the speed of the GPU slot were not checked, because the app could not find the graphics card",
              "Try a newer Ubuntu version.")
    elif not cards:
        c.add(FAIL, "GPU", "No NVIDIA graphics card found",
              "Ask the seller to check that the card is seated and its power cable is connected.")
    if len(cards) > 1:
        c.add(FAIL, "GPU", "%d NVIDIA cards found, expected 1" % len(cards), "Ask the seller why there is more than one card.")
    return cards[0] if cards else None


def _check_model(c, card):
    ordered = c.order["gpu"]
    if card["device"] is None:
        c.add(NOT_EVALUATED, "GPU", "The hardware ID of the card could not be read", "Try a newer Ubuntu version.")
        return
    found = card["device"].removeprefix("0x")
    if found == ordered["hardware_id"]:
        c.add(PASS, "GPU", "Hardware ID 10de:%s is the card you ordered" % found)
    else:
        c.add(FAIL, "GPU", "Hardware ID 10de:%s = %s" % (found, NVIDIA_CARDS.get(found, "an NVIDIA card this app does not know")),
              "WRONG CARD. You ordered 10de:%s, %s." % (ordered["hardware_id"], ordered["name"]))


def _check_maker(c, maker):
    if maker is None:
        c.add(NOT_EVALUATED, "GPU", "Card maker ID could not be read", "Try a newer Ubuntu version.")
    elif maker == NVIDIA:
        c.add(PASS, "GPU", "Card maker ID is NVIDIA's own")
    elif maker in PC_BRANDS:
        c.add(WARN, "GPU", "This card was made for %s computers" % PC_BRANDS[maker],
              "Ask the seller who gives the warranty, and get it in writing.")
    else:
        c.add(WARN, "GPU", "Card maker ID %s is not known to this app" % maker,
              "Ask the seller which company made this card and who gives the warranty.")


def _check_driver(c):
    ordered, name = c.order["gpu"], _driver_value(c, "name")
    if name is None:
        c.add(NOT_EVALUATED, "GPU", "Memory, power limit and core count: NVIDIA driver is not working",
              ("Install the driver (Ubuntu: sudo ubuntu-drivers install), restart, then check again. " + ordered["driver_hint"]).strip())
        return
    good = ordered["driver_name"] in name and not any(word in name for word in ordered["wrong_driver_words"])
    c.add(PASS if good else FAIL, "GPU", "Driver calls it: %s (driver %s, VBIOS %s)" % (
        name, _driver_value(c, "driver_version") or "not known", _driver_value(c, "vbios_version") or "not known"),
        "The name is not the one of the card you ordered. Do not accept before this is explained.")
    _check_board_number(c)
    _check_memory(c)
    _check_cores(c)
    _check_power_limit(c)
    _check_ecc(c)


def _check_board_number(c):
    """The board part number is also printed on the box, as P/N."""
    ordered, board = c.order["gpu"], c.value("gpu_board_number") or ""
    if any(board.startswith(start) for start in ordered["wrong_board_number_starts"]):
        c.add(FAIL, "GPU", "Board part number %s is another card" % board, "WRONG CARD. Do not accept it.")
    elif board.startswith(ordered["board_number_start"]):
        c.add(PASS, "GPU", "Board part number %s is the card you ordered" % board)
    elif re.search("[0-9]", board):
        c.add(WARN, "GPU", "Board part number %s does not start with %s" % (board, ordered["board_number_start"]),
              "Compare it with P/N on the box, and ask the seller to explain.")
    else:
        c.yes_no("gpu.box_part_number", "Send a photo of the box label to the seller, and ask which version of the card it is.", no=WARN)


def _check_memory(c):
    low, high = c.order["gpu"]["min_memory_mib"], c.order["gpu"]["max_memory_mib"]
    mib = number(_driver_value(c, "memory.total"))
    if mib is None:
        c.add(NOT_EVALUATED, "GPU", "GPU memory size could not be read", "Reinstall the NVIDIA driver.")
    else:
        c.add(PASS if low <= mib <= high else FAIL, "GPU", "Memory %d MiB (the ordered card shows %s to %s)" % (mib, low, high),
              "This is not the memory size you ordered.")


def _check_cores(c):
    ordered, cores = c.order["gpu"]["cores"], c.value("gpu_cores")
    if cores is None:
        c.add(NOT_EVALUATED, "GPU", "Core count could not be read", UPDATE_DRIVER)
    else:
        c.add(PASS if cores == ordered else FAIL, "GPU", "%s CUDA cores (expected %s)" % (cores, ordered), "Wrong or modified card.")


def _check_power_limit(c):
    ordered, watts = c.order["gpu"], number(_driver_value(c, "power.default_limit"))
    if watts is None:
        c.add(NOT_EVALUATED, "GPU", "Power limit could not be read", UPDATE_DRIVER)
    else:
        c.add(PASS if watts >= ordered["min_power_limit_watts"] else FAIL, "GPU",
              "Default power limit %d W (expected %s)" % (watts, ordered["power_watts"]),
              ("%s Ask the seller to explain." % ordered["wrong_model_hint"]).strip())


def _check_ecc(c):
    if not c.order["gpu"]["ecc_memory"]:
        return      # this card has no ECC memory, so there is nothing to judge
    ecc = _driver_value(c, "ecc.mode.current")
    if ecc == "Enabled":
        c.add(PASS, "GPU settings", "ECC memory protection is on")
    elif ecc == "Disabled":
        c.add(WARN, "GPU settings", "ECC memory protection is off", "Turn it on: sudo nvidia-smi -e 1, then restart.")
    else:
        c.add(NOT_EVALUATED, "GPU settings", "ECC memory protection: %s" % (ecc or "not reported"), UPDATE_DRIVER)


def _check_slot_speed(c, card):
    """The connection to the motherboard. The card and the slot must both be fast enough."""
    lanes, speed = c.order["gpu"]["link_width_lanes"], c.order["gpu"]["min_link_speed_gts"]
    width = number(card["current_link_width"])
    speeds = [number(card["max_link_speed"]), number(card["slot_max_link_speed"])]
    if width is None or None in speeds:
        c.add(NOT_EVALUATED, "PCIe", "GPU slot speed could not be read", "Try a newer Ubuntu version.")
    else:
        c.add(PASS if width == lanes and min(speeds) >= speed else FAIL, "PCIe",
              "GPU link is x%d, max %g GT/s (expected x%s, %s GT/s)" % (width, min(speeds), lanes, speed),
              "Reseat the card in slot %s, use no riser cable, set the slot to its full speed or Auto in BIOS."
              % c.order["motherboard"]["gpu_slot"])


def _check_by_eye(c):
    ordered, slot = c.order["gpu"], c.order["motherboard"]["gpu_slot"]
    if ordered["power_plug"].strip():
        c.yes_no("gpu.power_cable", "A loose %s cable can melt at %sW. Ask the seller to fix it." % (
            ordered["power_plug"], ordered["power_watts"]))
    c.yes_no("gpu.slot", "The GIGABYTE manual says a single graphics card goes in %s." % slot)


def _check_serial(c):
    inside = _driver_value(c, "serial")
    from_box = serials.compare_inside(c, "gpu", inside)
    shown, also = (inside, ()) if serials.readable(inside) else (c.found.serials[-1].box, from_box)
    if shown != "-":
        c.yes_no("gpu.invoice_serial", "Ask the seller to write this number on the invoice. You may need it for the warranty.",
                 also=also, serial=shown)


def _check_memory_history(c):
    rows, errors = _repaired_rows(c), number(_driver_value(c, "ecc.errors.uncorrected.aggregate.total"))
    nothing = "The driver does not report the memory history of the GPU"
    todo = ("Update the NVIDIA driver. Some cards never report it: then accept this point at the end, "
            "and get the GPU warranty in writing.")
    if rows is None:
        looks.add_sign(c, "gpu_rows", NOT_EVALUATED, "not reported", nothing if errors is None else
                       "The driver does not report if GPU memory was repaired", todo)
    else:
        small, big, failed = rows
        looks.add_sign(c, "gpu_rows", FAIL if failed else WARN if small or big else PASS, "%d" % (small + big),
                       "GPU: %d repaired memory rows%s" % (small + big, ", and a repair FAILED" if failed else ""),
                       "NVIDIA says a card with a failed repair can be returned. Do not accept it." if failed else
                       "A new card should have 0. The repairs stay for the life of the card. Ask the seller to explain.")
        c.found.commands.append(Command("GPU repairs", "nvidia-smi -q -d ROW_REMAPPER",
                                        "Correctable Error: %d, Uncorrectable Error: %d" % (small, big)))
    if errors is None and not c.order["gpu"]["ecc_memory"]:
        return      # a card without ECC memory cannot count errors
    if errors is None:
        looks.add_sign(c, "gpu_errors", NOT_EVALUATED, "not reported", nothing if rows is None else
                       "The driver does not report the memory errors of the GPU", todo)
        return
    corrected = number(_driver_value(c, "ecc.errors.corrected.aggregate.total"))
    text = "%d, and %s corrected" % (errors, "an unknown number" if corrected is None else "%d" % corrected)
    many = (corrected or 0) > c.order["gpu"]["warn_over_corrected_errors"]
    looks.add_sign(c, "gpu_errors", WARN if errors or many else PASS, text, "GPU memory errors since it was made: " + text,
                   "A new card should have 0. Ask the seller to explain.")


def _repaired_rows(c):
    """(after small errors, after big errors, did a repair fail?), or None."""
    found = re.fullmatch(r"\s*([0-9]+)\s*,\s*([0-9]+)\s*,\s*(yes|no|[01])\s*", c.value("gpu_repaired_rows") or "", re.I)
    return (int(found[1]), int(found[2]), found[3].lower() in ("yes", "1")) if found else None


def can_read_repairs(inputs):
    """For the readiness: does the driver report repaired memory rows?"""
    return _repaired_rows(Check(inputs)) is not None
