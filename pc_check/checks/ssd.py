"""The SSD: the right model and speed, its serial number, its own counters, and warranty."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import FAIL, NOT_EVALUATED, PASS, WARN, Check, Command, worst
from pc_check.checks.formats import drive_tb, number, ssd_counters, ssd_test_hours

ASK_WHY = "This is more than a normal setup. Ask the seller why."
REPLACE = "This SSD was used before. Ask the seller for a new one."


def check(inputs):
    c = Check(inputs)
    drive = ordered_drive(c)
    if drive:
        _check_size(c, drive)
        _check_link(c, drive)
    else:
        _say_not_found(c)
    serials.compare_inside(c, "ssd", drive and drive["serial"])
    _check_counters(c, drive)
    warranty.check_warranty(c, "ssd")
    c.close("SSD link")
    return c.found


def ordered_drive(c):
    """The first drive with the ordered model name, or None."""
    ordered = c.order["ssd"]
    return next((drive for drive in c.value("nvme_drives") or () if ordered["model_name"] in (drive["model"] or "")
                 and not any(word in drive["model"] for word in ordered["wrong_model_words"])), None)


def _say_not_found(c):
    drives = c.value("nvme_drives")
    if drives is None or any(drive["model"] is None for drive in drives):
        c.add(NOT_EVALUATED, "SSD", "The model name of the SSD could not be read", "Run: lsblk -d -o MODEL,SIZE")
        return
    models = ", ".join(drive["model"] for drive in drives) or "no NVMe drive"
    c.add(FAIL, "SSD", "No %s found. Found: %s" % (c.order["ssd"]["model_name"], models),
          "You ordered a %s." % c.order["ssd"]["name"])


def _check_size(c, drive):
    ordered, tb = c.order["ssd"], drive_tb(drive["size"])
    if not tb:
        c.add(NOT_EVALUATED, "SSD", "%s: the size could not be read" % drive["model"], "Run: lsblk -d -o MODEL,SIZE")
    else:       # a size equal to a limit is already wrong
        c.add(PASS if ordered["min_size_tb"] < tb < ordered["max_size_tb"] else FAIL, "SSD", "%s, %.2f TB" % (drive["model"], tb),
              "This is not the size you ordered: %s." % ordered["name"])


def _check_link(c, drive):
    wanted, lanes = c.order["ssd"]["min_link_speed_gts"], c.order["ssd"]["link_width_lanes"]
    speed, width = number(drive["current_link_speed"]), number(drive["current_link_width"])
    if speed is None or width is None:
        c.add(NOT_EVALUATED, "SSD link", "SSD link speed could not be read", "Try a newer Ubuntu version.")
    else:
        c.add(PASS if speed >= wanted and width == lanes else FAIL, "SSD link",
              "SSD link %g GT/s x%d (expected %s GT/s x%s)" % (speed, width, wanted, lanes),
              "Move the SSD to an M.2 slot on the motherboard and set it to its full speed or Auto in BIOS.")


def _over(value, warn, fail):
    return FAIL if value > fail else WARN if value > warn else PASS


def _check_counters(c, drive):
    """What the SSD counts about its own use."""
    use = ssd_counters((c.value("ssd_health") or {}).get(drive["name"])) if drive else None
    if use is None:
        for name in ("ssd_hours", "ssd_data", "ssd_fit", "ssd_faults"):
            looks.add_sign(c, name, NOT_EVALUATED, "not readable", "The counters of the SSD could not be read",
                           "Run: sudo apt install smartmontools, then check again.")
        return
    ordered, hours = c.order["ssd"], c.order["new_or_used"]
    status = _over(use["hours"], hours["warn_over_hours"], hours["fail_over_hours"])
    looks.add_sign(c, "ssd_hours", status, "{:,} hours".format(use["hours"]),
                   "SSD was on for %.1f days (%d hours)" % (use["hours"] / 24, use["hours"]), REPLACE if status == FAIL else ASK_WHY)
    data = ordered["warn_over_data_tb"], ordered["fail_over_data_tb"]
    status = worst([_over(use["written"], *data), _over(use["read"], *data),
                    _over(use["worn"], ordered["warn_over_worn_percent"], ordered["fail_over_worn_percent"])])
    amounts = use["written"], use["read"], use["worn"]
    looks.add_sign(c, "ssd_data", status, "%.2f TB and %.2f TB, %d%% worn" % amounts,
                   "SSD: %.2f TB written, %.2f TB read, %d%% worn" % amounts, REPLACE if status == FAIL else ASK_WHY)
    _check_fit(c, drive["name"], use)
    looks.add_sign(c, "ssd_faults", WARN if use["faults"] or use["cuts"] > ordered["warn_over_power_cuts"] else PASS,
                   "%d faults, %d power cuts" % (use["faults"], use["cuts"]), "",
                   "A new SSD should have 0 faults and few power cuts. Ask the seller why.")
    c.found.commands.append(Command("SSD hours", "sudo smartctl -A /dev/" + drive["name"],
                                    "Power On Hours: {:,} (or a little more: it keeps counting)".format(use["hours"])))


def _check_fit(c, name, use):
    """Do the counters fit together? If not, somebody perhaps set them back."""
    hours, starts, cuts = use["hours"], use["starts"], use["cuts"]
    tests = ssd_test_hours((c.value("ssd_test_log") or {}).get(name))
    log = "it keeps no test log" if tests is None else "its test log is empty" if not tests else \
        "its last test was at %d hours" % max(tests)
    fact = "%d starts in %d hours, %s" % (starts, hours, log)
    if tests and max(tests) > hours:
        looks.add_sign(c, "ssd_fit", FAIL, fact, "SSD: a test was made at %d hours, but the counter says only %d hours" % (
            max(tests), hours), "Somebody set the counter back. Do not accept this SSD.")
    elif starts == 0 or starts > max(c.order["ssd"]["warn_over_starts"], hours) or cuts > starts:
        looks.add_sign(c, "ssd_fit", WARN, fact, "SSD: the counters do not fit together: %d starts, %d hours, %d power cuts" % (
            starts, hours, cuts), "The counters may be wrong or set back. Ask the seller, and check the warranty start.")
    else:
        looks.add_sign(c, "ssd_fit", PASS, fact)
