"""What the PC and the user's list still need before the check."""
from typing import NamedTuple

from pc_check.checks import gpu
from pc_check.checks.base import Check
from pc_check.checks.formats import number, raw_bytes, ssd_counters, stick_date, tpm_clock
from pc_check.checks.questions import TITLES
from pc_check.checks.ssd import ordered_drive

OK, LOOK_AT, MISSING = "OK", "CHECK", "MISSING"
STRESS_PROGRAMS = ("furmark", "FurMark", "gpu_burn", "gpu-burn", "glmark2", "vkmark")
OWN_CHECK_PROGRAMS = {"smartctl": "smartmontools", "efibootmgr": "efibootmgr", "tpm2_readclock": "tpm2-tools"}      # and their packages
BOX_NUMBERS = {part + ".box_serial": title for part, title in TITLES.items() if part != "ram"} | {
    "ram.box_serial_1": "RAM 1", "ram.box_serial_2": "RAM 2"}


class Point(NamedTuple):
    """One point. The last 4 values are only there if it is not OK. The points about the list never have them."""
    word: str       # OK, CHECK or MISSING
    text: str       # what is good
    todo: str
    wrong: str = ""         # what is wrong
    why: str = ""           # why it matters, and what to do
    command: str = ""       # what the user can type in a terminal. The app never does it
    restart: bool = False   # must the PC restart after that?


def readiness(inputs, data_folder_ok):
    """The 12 points. 'data_folder_ok' says if the data folder can be written: a check does not look itself."""
    c = Check(inputs)
    return [*_program_points(c, c.value("programs") or ()), *_pc_points(c, data_folder_ok), *_sign_points(inputs, c), *_list_points(c)]


def _point(good, text, todo, word=MISSING, **wrong):
    return Point(OK, text, "") if good else Point(word, text, todo, **wrong)


def _program_points(c, programs):
    driver, hint = (c.value("gpu_values") or {}).get("name"), c.order["gpu"]["driver_hint"]
    return [
        _point(c.value("full_rights") is True, "Started with sudo", "Start the check again, and type the password of your account.",
               wrong="The app reads the parts without full rights",
               why="Without them, the app cannot read many values, and the PC cannot be OK. Stop the app and start it again."),
        _point(driver, "NVIDIA driver works", ("Run: sudo ubuntu-drivers install, then restart. " + hint).strip(),
               wrong="The NVIDIA driver does not work",
               why=("Without it, the app cannot check the GPU, and the PC cannot be OK. " + hint).strip(),
               command="sudo ubuntu-drivers install", restart=True),
        _point("dmidecode" in programs, "dmidecode is installed (reads the RAM)", "Run: sudo apt install dmidecode",
               wrong="The program dmidecode is missing", why="Without it, the app cannot check the RAM, and the PC cannot be OK.",
               command="sudo apt install dmidecode")]


def _pc_points(c, data_folder_ok):
    programs, stress = c.value("programs") or (), "The heat test needs one, for example FurMark. If you have another program, ignore this."
    return [
        _point(number(c.value("cpu_temperature")), "CPU temperature can be read", "Use a newer Ubuntu version.",
               wrong="The CPU temperature cannot be read",
               why="Without it, the heat test cannot show that the CPU stays cool. A newer Ubuntu version can solve this.", restart=True),
        _linux_point((c.value("boot_options") or "").split()),
        _point(data_folder_ok, "Reports can be saved in this folder", "Go to a folder where you can write.",
               wrong="The app cannot save files in its folder",
               why="Your answers stay only while the app runs. Copy the project folder to a place where you can write, "
                   "for example your home folder."),
        _point(any(name in programs for name in STRESS_PROGRAMS), "A GPU stress program is installed", stress, LOOK_AT,
               wrong="No GPU stress program was found", why=stress)]


def _linux_point(options):
    good = "Linux is installed, not a live USB stick"
    if any("casper" in word for word in options) and "persistent" not in options:
        return _point(False, good, "A live USB stick forgets the NVIDIA driver after a restart. Install Ubuntu, or use a stick with persistence.",
                      wrong="Linux runs from a USB stick",
                      why="It forgets the NVIDIA driver after a restart. Ask the seller to install Ubuntu, or use a stick with persistence.",
                      restart=True)
    return _point(options, good, "The app could not read how Linux was started. Check that it did not start from a USB stick.", LOOK_AT,
                  wrong="The app cannot see how Linux was started", why="Check that it did not start from a USB stick.")


def _sign_points(inputs, c):
    """Which signs of use can this PC report? And can the user check them with other programs?"""
    drive, entries = ordered_drive(c), c.value("start_list")
    counters = ssd_counters((c.value("ssd_health") or {}).get(drive["name"])) if drive else None
    errors = (c.value("gpu_values") or {}).get("ecc.errors.uncorrected.aggregate.total")
    dates = [stick_date(raw_bytes(memory), c.today) for memory in c.value("ram_memory") or ()]
    sources = {
        "SSD counters": counters is not None, "GPU memory repairs": gpu.can_read_repairs(inputs),
        **({"GPU memory errors": errors is not None} if c.order["gpu"]["ecc_memory"] or errors is not None else {}),
        "start list of the motherboard": bool(entries) and c.value("partitions") is not None,
        "powered-on time (TPM)": tpm_clock(c.value("tpm_clock")) is not None, "RAM dates": any(dates)}
    unread = [name for name, good in sources.items() if not good]
    absent = [name for name in OWN_CHECK_PROGRAMS if name not in (c.value("programs") or ())]
    unread_now = "Not readable now: %s. The check says what to do for each one." % ", ".join(unread)
    return [
        _point(not unread, "Signs of use can be read (%d of %d)" % (len(sources) - len(unread), len(sources)), unread_now, LOOK_AT,
               wrong="%d of %d signs of use cannot be read" % (len(unread), len(sources)), why=unread_now),
        _point(not absent, "Programs to check this app yourself are installed",
               "Missing: %s. Run: sudo apt install smartmontools efibootmgr tpm2-tools" % ", ".join(absent), LOOK_AT,
               wrong=", ".join(absent) + ": not installed",
               why="The app works without them. You need them only to compare a value yourself.",
               command="sudo apt install " + " ".join(OWN_CHECK_PROGRAMS[name] for name in absent))]


def _list_points(c):
    def empty(names):
        return ", ".join(title for name, title in names.items() if not c.given(name))
    boxes = empty(BOX_NUMBERS)
    models = empty({part + ".quotation_model": TITLES[part] for part in ("psu", "ram") if not c.order[part]["quotation_model"].strip()})
    warranties = empty({part + ".warranty": title for part, title in TITLES.items()})
    return [
        _point(not boxes, "Serial numbers from the boxes are in the list", "Still empty: %s." % boxes),
        _point(not models, "PSU and RAM models from the quotation are in the list", "Still empty: %s." % models),
        _point(not warranties, "Warranty answers are in the list",
               "Still empty: %s. You can also answer during the check." % warranties, LOOK_AT)]
