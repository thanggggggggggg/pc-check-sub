"""Checks that belong to no single part: other drives inside the PC, and the promise that all parts are new."""
from pc_check.checks.base import NOT_EVALUATED, PASS, WARN, Check
from pc_check.checks.formats import drive_tb, ssd_counters
from pc_check.checks.ssd import ordered_drive

EXTRA_DRIVE = "Extra drive inside: "        # the text goes on with the model and the serial number of the drive


def check(inputs):
    c = Check(inputs)
    _check_other_drives(c)
    c.yes_no("pc.new_promise", "Ask the seller to write: all parts are new, not used and not returned.", no=WARN)
    return c.found


def _check_other_drives(c):
    """You ordered one SSD. Any other drive inside may be used, or belong to somebody else."""
    drives, others, ordered = c.value("nvme_drives"), c.value("other_drives"), ordered_drive(c)
    extra = [_nvme_text(c, drive) for drive in drives or () if drive is not ordered and (ordered or drive["model"])]
    extra += [_drive_text(drive) for drive in others or () if drive["usb"] is False]
    for text in extra:
        c.add(WARN, "Other drives", EXTRA_DRIVE + text, "You ordered one SSD. Ask the seller why this drive is inside.")
    if drives is None or others is None:
        c.add(NOT_EVALUATED, "Other drives", "The list of all drives could not be read", "Run: lsblk -d -o NAME,MODEL,SIZE")
    elif not ordered and any(drive["model"] is None for drive in drives) or any(drive["usb"] is None for drive in others):
        c.add(NOT_EVALUATED, "Other drives", "A drive does not say what it is", "Run: lsblk -d -o NAME,MODEL,SIZE")
    elif not extra:
        usb = ", ".join(_drive_text(drive) for drive in others)
        c.add(PASS, "Other drives", "No other drive inside" + (" (USB drives are not counted: %s)" % usb if usb else ""))


def _nvme_text(c, drive):
    use = ssd_counters((c.value("ssd_health") or {}).get(drive["name"]))
    return "%s, %s, serial %s%s" % (drive["model"] or "no name", _size(drive), drive["serial"] or "not known",
                                    ", was on for %d hours" % use["hours"] if use else ", hours not known")


def _drive_text(drive):
    return "%s (%s), %s" % (drive["model"] or "no name", drive["name"], _size(drive))


def _size(drive):
    return "%.2f TB" % drive_tb(drive["size"]) if drive["size"] else "size not known"
