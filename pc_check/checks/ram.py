"""The RAM: the right sticks and speed, their serial numbers, the dates they were made, and warranty."""
import re

from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import FAIL, LOOKED, MEASURED, NOT_EVALUATED, PASS, WARN, Check
from pc_check.checks.formats import known, number, ram_sticks, raw_bytes, stick_date, week_name, week_start

SHOW_STICKERS = "Ask the seller to show the RAM stickers with the PC switched off."


def check(inputs):
    c = Check(inputs)
    table = c.value("memory_table")
    sticks = ram_sticks(table)
    if not table:
        c.add(NOT_EVALUATED, "RAM", "RAM details could not be read", "Run: sudo apt install dmidecode")
    else:
        _check_sizes(c, sticks)
    if sticks:
        _check_type(c, sticks)
        _check_error_correction(c, table)
        _check_speeds(c, sticks)
        _check_channels(c, sticks)
        _check_maker(c, sticks)
        _check_model(c, sorted({stick.get("Part Number") or "" for stick in sticks}))
    serials.compare_ram(c, [stick.get("Serial Number") for stick in sticks])
    _check_dates(c, len(sticks) if table else len(c.order["ram"]["stick_sizes_gb"]))
    looks.look(c, "ram.contacts")
    warranty.check_warranty(c, "ram")
    c.close("RAM setup")
    return c.found


def _check_sizes(c, sticks):
    ordered = c.order["ram"]["stick_sizes_gb"]
    sizes, missing = [stick["GB"] for stick in sticks], list(ordered)
    for size in sizes:
        if size is not None and int(size) in missing:
            missing.remove(int(size))
    unknown = sizes.count(None)
    # Each stick with an unknown size can still be one of the ordered sticks that are missing.
    status = FAIL if len(sizes) != len(ordered) or len(missing) != unknown else NOT_EVALUATED if unknown else PASS
    found = ", ".join("%s in %s" % ("unknown size" if size is None else "%d GB" % size, stick.get("Locator") or "a slot not known")
                      for size, stick in zip(sizes, sticks))
    c.add(status, "RAM", "Sticks found: %s (expected %s GB)" % (found or "none", " and ".join(map(str, ordered))),
          "Read the size on the RAM stickers." if status == NOT_EVALUATED else
          "Reseat the RAM, or the seller installed the wrong sticks.")


def _check_type(c, sticks):
    ordered = c.order["ram"]
    types = [(stick.get("Type"), stick.get("Type Detail")) for stick in sticks]
    shown = ", ".join("%s %s" % (kind or "unknown", detail or "unknown") for kind, detail in types)
    if any(None in both for both in types):
        c.add(NOT_EVALUATED, "RAM", "RAM type could not be read: " + shown, "Read it on the RAM stickers.")
    else:
        good = all(kind == ordered["memory_type"] and ordered["memory_kind"] in detail.split() for kind, detail in types)
        c.add(PASS if good else FAIL, "RAM", "Type: " + shown, "This motherboard needs %s %s (%s) memory." % (
            ordered["memory_type"], ordered["memory_kind"], ordered["module_word"]))


def _check_error_correction(c, table):
    found = re.search(r"Error Correction Type: (.+)", table)
    kind = known(found[1]) if found else None
    if kind is None:
        c.add(NOT_EVALUATED, "RAM", "Error correction (ECC) could not be read", "Look for ECC in the BIOS.")
    else:
        c.add(PASS if c.order["ram"]["error_correction"] in kind else FAIL, "RAM", "Error correction: " + kind,
              "Turn on ECC in BIOS, or the sticks are not ECC.")


def _check_speeds(c, sticks):
    rated, wanted = [number(stick.get("Speed")) for stick in sticks], c.order["ram"]["min_rated_speed_mts"]
    if None in rated:
        c.add(NOT_EVALUATED, "RAM", "Rated RAM speed could not be read", "Read the speed on the RAM stickers.")
    else:
        c.add(PASS if min(rated) >= wanted else FAIL, "RAM", "Rated speed %d MT/s (expected %s)" % (min(rated), wanted),
              "Wrong RAM sticks.")
    names = "Configured Memory Speed", "Configured Clock Speed"     # the second one is from an older dmidecode
    running = [number(stick.get(names[0]) or stick.get(names[1])) for stick in sticks]
    wanted = c.order["ram"]["min_running_speed_mts"]
    if None in running:
        c.add(NOT_EVALUATED, "RAM setup", "The speed the RAM runs at could not be read", "Look for it in the BIOS.")
    else:
        c.add(PASS if min(running) >= wanted else WARN, "RAM setup", "RAM is running at %d MT/s" % min(running),
              "Set the memory speed to %s in BIOS." % wanted)


def _check_channels(c, sticks):
    """Two sticks must be on two memory channels. There is only a result if that is not sure."""
    channels = [stick.get("Bank Locator") for stick in sticks]
    todo = "Ask the seller to show which slots GIGABYTE recommends for 2 sticks."
    if len(sticks) > 1 and None in channels:
        c.add(NOT_EVALUATED, "RAM setup", "The memory channel of each stick could not be read", todo)
    elif len(set(channels)) < len(channels):
        c.add(WARN, "RAM setup", "Could not confirm that each stick is on its own memory channel", todo)


def _check_maker(c, sticks):
    makers = sorted({stick.get("Manufacturer") or "not reported" for stick in sticks})
    if not all("vcolor" in re.sub("[^a-z]", "", maker.lower()) for maker in makers):
        sizes = " and ".join("%sGB" % size for size in sorted(set(c.order["ram"]["stick_sizes_gb"])))
        c.yes_no("ram.maker_label", SHOW_STICKERS, makers=", ".join(makers), sizes=sizes)


def _check_model(c, inside):
    """Compare the part number stored in the sticks with the quotation."""
    def plain(text):
        return re.sub("[^0-9A-Z]", "", text.upper())
    def fits(name):
        return plain(ordered) in plain(name) or plain(name) in plain(ordered)
    ordered, asked = c.quotation_model("ram")
    names = " and ".join(name or "not reported" for name in inside)
    text = "RAM part number is %s, " % names
    if not ordered:
        c.add(NOT_EVALUATED, "RAM", text + "but the one on your quotation is not known",
              "Write it in the order file, or ask the seller for it.", questions=asked)
    elif not all(fits(name) for name in inside):        # a stick that reports nothing fits, a wrong one still counts
        c.add(FAIL, "RAM", text + "but your quotation says %s" % ordered,
              "Ask the seller to explain. A kit of 2 sticks can have its own number: get that in writing.", questions=asked)
    elif "" in inside:
        c.yes_no("ram.part_number_label", SHOW_STICKERS, also=asked, model=ordered)
    elif all(plain(name) == plain(ordered) for name in inside):
        c.add(PASS, "RAM", text + "the same as your quotation", questions=asked)
    else:
        c.add(NOT_EVALUATED, "RAM", text + "your quotation shows only a part of it: %s" % ordered,
              "Get the full part number from the seller.", questions=asked)


def _check_dates(c, expected):
    """'expected' is the number of sticks. Without the memory table, it is the ordered number."""
    dates = [stick_date(raw_bytes(memory), c.today) for memory in c.value("ram_memory") or ()]
    dates = [date for date in dates if date]
    how, asked, unknown = MEASURED, (), not dates or len(dates) < expected
    if unknown:
        how, asked = LOOKED, ("ram.date_code",)
        if c.ask("ram.date_code") is None:
            looks.add_sign(c, "ram_made", NOT_EVALUATED, "not readable", "The date of each RAM stick is not known yet",
                           "Read the week on the RAM stickers.", how, asked)
            return
        typed = week_start(c.text_answer("ram.date_code"), c.today)
        dates, unknown = dates + [typed] if typed else dates, not typed
    _judge_dates(c, dates, unknown, how, asked)


def _judge_dates(c, dates, unknown, how, asked):
    weeks = " and ".join(sorted({week_name(date) for date in dates}))
    most = c.order["ram"]["warn_over_date_gap_days"]
    if dates and (looks.is_old(c, min(dates)) or (max(dates) - min(dates)).days > most):
        looks.add_sign(c, "ram_made", WARN, weeks, "RAM was made in " + weeks,
                       "Old, or two very different dates, for new sticks. Ask the seller if they were used or returned.", how, asked)
    elif unknown:
        looks.add_sign(c, "ram_made", NOT_EVALUATED, weeks + ", other stick not readable" if dates else "not readable",
                       "One RAM stick was made in %s, the date of the other is not known" % weeks if dates else
                       "The date the RAM was made is not known",
                       "It needs Linux 6.11 or newer. Try: sudo modprobe spd5118, then check again. Or accept this point at the end.",
                       how, asked)
    else:
        looks.add_sign(c, "ram_made", PASS, weeks, "RAM was made in " + weeks, how=how, questions=asked)
