"""The motherboard: the right model and BIOS, its serial number, traces of another PC, and warranty."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import FAIL, NOT_EVALUATED, PASS, WARN, Check, Command
from pc_check.checks.formats import bios_rank, raw_bytes, start_entry, tpm_clock


def check(inputs):
    c = Check(inputs)
    board = c.value("board") or {}
    if _check_model(c, board):
        _check_bios(c, board)
    sockets = c.order["motherboard"]["power_sockets"]
    c.yes_no("motherboard.power_sockets", "The GIGABYTE manual asks for %s with one PSU." % ", ".join(sockets),
             sockets=", ".join(sockets))
    from_box = serials.compare_inside(c, "motherboard", board.get("board_serial"))
    looks.date_in_serial(c, "mb_made", measured=serials.readable(board.get("board_serial")), questions=from_box)
    _check_start_list(c)
    _check_powered_on(c)
    looks.look(c, "motherboard.marks")
    warranty.check_warranty(c, "motherboard")
    c.close("BIOS")
    return c.found


def _check_model(c, board):
    """True if this is the ordered motherboard. Only then the BIOS version has a meaning."""
    ordered, maker, name = c.order["motherboard"], board.get("board_vendor"), board.get("board_name")
    if not name:
        c.add(NOT_EVALUATED, "Motherboard", "Motherboard name could not be read", "Read the name on the board or in the BIOS.")
        return False
    wrong = not name.startswith(ordered["model_start"]) or any(word in name for word in ordered["wrong_model_words"]) or \
        bool(maker) and "gigabyte" not in maker.lower()
    status = FAIL if wrong else PASS if maker else NOT_EVALUATED
    c.add(status, "Motherboard", "%s / %s" % (maker or "maker not known", name),
          "You ordered: %s." % ordered["name"] if wrong else "Read the maker on the board or in the BIOS.")
    return status == PASS


def _check_bios(c, board):
    version, oldest = board["bios_version"], c.order["motherboard"]["min_bios"]
    if not version:
        c.add(NOT_EVALUATED, "BIOS", "BIOS version could not be read", "Read the version in the BIOS.")
        return
    shown, rank = "BIOS %s (%s)" % (version, board["bios_date"] or "date not known"), bios_rank(version)
    if rank is None:
        c.add(WARN, "BIOS", shown + ": version style not known to this app",
              "Ask the seller to show on GIGABYTE's CPU support page that this BIOS supports the CPU: %s." % c.order["cpu"]["name"])
    elif rank >= bios_rank(oldest):
        c.add(PASS, "BIOS", "%s, %s or newer is needed" % (shown, oldest))
    else:
        c.add(FAIL, "BIOS", "%s is older than %s" % (shown, oldest), "Ask the seller to update the BIOS.")


def _check_start_list(c):
    """The motherboard remembers drives that it started from. A drive that is not here comes from another PC."""
    entries, here = c.value("start_list"), c.value("partitions")
    if not entries or here is None or None in here:
        looks.add_sign(c, "mb_start", NOT_EVALUATED, "not readable", "The start list of the motherboard could not be read",
                       "Start Linux in UEFI mode, not in the old BIOS mode (CSM). Then check again.")
        return
    raws = [raw_bytes(entry["data"]) for entry in entries]
    disks = [(name, disk) for name, disk in (start_entry(raw) for raw in raws if raw is not None) if disk]
    here = {partition.lower() for partition in here}
    old = [name or "no name" for name, disk in disks if disk not in here]
    if None in raws and not old:
        looks.add_sign(c, "mb_start", NOT_EVALUATED, "not all readable", "An entry in the start list of the motherboard could not be read",
                       "Run: efibootmgr -v, and look for a line with HD( that belongs to another PC.")
        return
    drives = "%d drive%s not in this PC" % (len(old), " that is" if len(old) == 1 else "s that are")
    looks.add_sign(c, "mb_start", WARN if old else PASS, ", ".join(old) or "none",
                   "Motherboard remembers %s: %s" % (drives, ", ".join(old)) if old else
                   "Motherboard remembers no drive from another PC",
                   "Ask the seller: was it a test drive, or an earlier setup of this SSD? If not, the board was used in another PC.")
    c.found.commands.append(Command("Start list", "efibootmgr -v", "%d line%s with HD(" % (len(disks), "" if len(disks) == 1 else "s")))


def _check_powered_on(c):
    clock = tpm_clock(c.value("tpm_clock"))
    if clock is None:
        looks.add_sign(c, "mb_time", NOT_EVALUATED, "not readable", "The powered-on time of the motherboard (TPM) could not be read",
                       "Turn on the TPM (AMD fTPM) in the BIOS, then check again. Or accept this point at the end.")
        return
    hours, starts = clock
    looks.add_sign(c, "mb_time", WARN if hours > c.order["new_or_used"]["warn_over_hours"] else PASS, "%d hours, %d starts" % clock,
                   "Motherboard and CPU had power for %.1f days (%d hours, %d starts) since the TPM was cleared" % (hours / 24, hours, starts),
                   "This is more than a normal setup. Ask the seller if the motherboard or CPU was used before.")
