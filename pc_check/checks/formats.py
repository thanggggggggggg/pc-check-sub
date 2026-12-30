"""How the parts and helper programs write their values. Every function returns None for a value that is not there."""
import base64
import datetime
import json
import re
import struct
import uuid

HEALTH_BYTES, TEST_BYTES = 512, 564
TB = 1e12
DATA_UNIT_BYTES = 512000        # the unit of the counters for written and read data
SECTOR_BYTES = 512


def number(text):
    """The first number in a text, for example 32.0 in "32.0 GT/s PCIe"."""
    found = re.search(r"[0-9]+(\.[0-9]+)?", text or "")
    return float(found[0]) if found else None


def known(text):
    """The text, or None if it is one of the words that dmidecode writes instead of a value."""
    text = (text or "").strip()
    return None if text.lower() in ("", "unknown", "not specified", "other", "<out of spec>") else text


def raw_bytes(text):
    """The bytes behind a Base64 text."""
    try:
        return None if text is None else base64.b64decode(text, validate=True)
    except ValueError:
        return None


# ------------------------------------------------------------ Dates

def week_start(code, today):
    """2620 -> the Monday of week 20 of 2026. None if it is not a week, or in the future."""
    if not re.fullmatch("[0-9]{4}", code or ""):
        return None
    try:
        date = datetime.date.fromisocalendar(2000 + int(code[:2]), int(code[2:]), 1)
    except ValueError:
        return None
    return date if date <= today else None


def week_name(date):
    year, week, _ = date.isocalendar()
    return "week %d of %d" % (week, year)


# ------------------------------------------------------------ RAM

def ram_sticks(table):
    """The sticks in the memory table of dmidecode: name -> value. GB is the size, or None if it is not known."""
    sticks = []
    for block in (table or "").split("\n\n"):
        if "\nMemory Device\n" in block:
            stick = {name: known(value) for name, value in re.findall(r"^\s+([^:\n]+): (.+)$", block, re.M)}
            size = stick.get("Size")
            stick["GB"] = number(size) / (1024 if "MB" in size else 1) if number(size) is not None else None
            if size != "No Module Installed" and stick["GB"] != 0:
                sticks.append(stick)
    return sticks


def stick_date(raw, today):
    """The date that a DDR5 stick stores about itself. Each half byte is one digit."""
    if raw is None or len(raw) <= 516 or raw[2] != 0x12:
        return None
    return week_start("%02x%02x" % (raw[515], raw[516]), today)


# ------------------------------------------------------------ SSD

def drive_tb(size):
    return (number(size) or 0) * SECTOR_BYTES / TB


def ssd_counters(health):
    """The counters of one drive as a dict, from its own log or from the text of smartctl."""
    health = health or {}
    raw = raw_bytes(health.get("log"))
    if raw is not None:
        return _counters_in_log(raw) if len(raw) >= HEALTH_BYTES else None
    try:
        log = json.loads(health.get("smartctl") or "")["nvme_smart_health_information_log"]
        return _counters(log["power_on_hours"], log["power_cycles"], log["data_units_written"], log["data_units_read"],
                         log["percentage_used"], log["unsafe_shutdowns"], log["media_errors"])
    except (ValueError, KeyError, TypeError):
        return None


def _counters_in_log(raw):
    def big(place):
        return int.from_bytes(raw[place:place + 16], "little")
    return _counters(big(128), big(112), big(48), big(32), raw[5], big(144), big(160))


def _counters(hours, starts, written, read, worn, cuts, faults):
    return {"hours": int(hours), "starts": int(starts), "written": written * DATA_UNIT_BYTES / TB,
            "read": read * DATA_UNIT_BYTES / TB, "worn": int(worn), "cuts": int(cuts), "faults": int(faults)}


def ssd_test_hours(log):
    """The hour of each self-test that the SSD remembers. None if this SSD does not keep that log."""
    raw = raw_bytes(log)
    if raw is None or len(raw) < TEST_BYTES:
        return None
    tests = [raw[place:place + 28] for place in range(4, TEST_BYTES, 28)]
    return [int.from_bytes(test[4:12], "little") for test in tests if test[0] & 15 != 15]     # 15 = empty place


# ------------------------------------------------------------ Motherboard

def start_entry(raw):
    """One entry of the start list: its name, and the ID of its disk partition or "". Damaged entries are normal."""
    raw = raw[4:]       # the first 4 bytes are flags of the file
    end = 6
    while raw[end:end + 2] not in (b"\0\0", b""):
        end += 2
    name = "".join(c if " " <= c <= "~" else "?" for c in raw[6:end].decode("utf-16-le", "replace"))
    path, disk = raw[end + 2:end + 2 + int.from_bytes(raw[4:6], "little")], ""
    while len(path) >= 4:
        size = int.from_bytes(path[2:4], "little")
        if size < 4:
            break
        if path[:2] == b"\4\1" and size >= 42 and len(path) >= 42:     # a hard drive
            disk = _partition_id(path) or disk
        path = path[size:]
    return name, disk


def _partition_id(path):
    if path[41] == 2:
        return str(uuid.UUID(bytes_le=path[24:40]))
    if path[41] == 1:       # the old partition style
        return "%08x-%02x" % struct.unpack("<II", path[24:28] + path[4:8])
    return None


def tpm_clock(answer):
    """(hours with power, number of starts) since the TPM was last cleared."""
    raw = raw_bytes(answer) or b""
    if len(raw) < 35 or raw[6:10] != b"\0\0\0\0":
        return None
    clock, starts = struct.unpack(">QI", raw[18:30])
    return clock / 3600000, starts


def bios_rank(version):
    """F10a and F10b are test versions released before F10, so they rank lower. None: another style."""
    found = re.fullmatch("F([0-9]+)([a-z]?)", version)
    return (int(found[1]), found[2] or "~") if found else None      # ~ comes after every letter
