"""The rules of the heat test: cooling, the graphics card at full load, and hardware errors.

A heat test is one record: planned_minutes, samples, and system_log, which is read after the last sample.
Without a complete record, its results count as not checked. While the test runs, warnings() uses the same rules and
limits for the measurements until now. A warning never changes a result.
"""
import re
from typing import NamedTuple

from pc_check.checks.base import FAIL, NOT_EVALUATED, PASS, WARN, Check, Inputs
from pc_check.checks.formats import number

AREAS = ("Cooling", "GPU load", "PCIe", "Stability")      # their results belong to the heat test
NEED_THE_TEST = ("Cooling", "GPU load")     # without a heat test, these two are not checked. The PC can still tell the others
BAD_LINE = re.compile(r"\[Hardware Error\]|NVRM: Xid|AER: .*(Uncorrect|Fatal)")
MOST_SHOWN_LINES = 5
POWER_REASONS = ("hw_thermal_slowdown", "hw_power_brake_slowdown")
HEAT_REASON = "sw_thermal_slowdown"
REASONS = (*POWER_REASONS, HEAT_REASON)
ACTIVE = "Active"


class Measured(NamedTuple):
    """One sample in numbers. None: it could not be read."""
    cpu_c: float | None
    gpu_c: float | None
    watts: float | None


def check(inputs):
    c = Check(inputs)
    if c.heat_test is None:
        c.add(NOT_EVALUATED, "Cooling", "Heat test was not done", "Do the heat test.")
    else:
        minutes, samples = c.heat_test["planned_minutes"], c.heat_test["samples"]
        _check_cooling(c, samples, minutes)
        _check_length(c, minutes)
        if _check_gpu_load(c, samples):
            _check_link_under_load(c, samples)
    _check_errors(c)
    c.close("GPU load")
    return c.found


def can_be_kept(order, record, accepted, today):
    """After a stop: was the heat test long enough, and is nothing in it bad or open?

    Only the record counts here, not the system log of today. 'accepted' holds pairs of an area and a text.
    """
    alone = Inputs(order, {"system_log": {"value": record["system_log"]}}, record, {}, today)
    return record["planned_minutes"] >= order["heat_test"]["full_minutes"] and all(
        result.status in (PASS, WARN) or result.status == NOT_EVALUATED and (result.area, result.text) in accepted
        for result in check(alone).results)


def error_lines(log):
    """The hardware errors in a system log. The log can be missing."""
    return [line for line in (log or "").splitlines() if BAD_LINE.search(line)]


def with_errors(log, seen):
    """The log with each hardware error that was 'seen' during the test and is gone now, for example because somebody cleared the log."""
    there = error_lines(log)
    gone = [line for line in seen if line not in there]
    return "\n".join([log] * bool(log) + gone) if gone else log


def _values(samples, name):
    return [number(sample[name]) for sample in samples]


def _cpu_degrees(samples):
    return [value / 1000 if value else None for value in _values(samples, "cpu_temperature")]


def _full_load_percent(order, watts):
    """In how much of the test the graphics card had full load. A value that is missing had not."""
    return 100 * sum((value or 0) >= order["gpu"]["full_load_watts"] for value in watts) // max(1, len(watts))


def _check_cooling(c, samples, minutes):
    """A temperature equal to a limit already counts. A missing one could have been too high."""
    limit, close = c.order["cpu"]["max_temp_c"], c.order["cpu"]["warn_temp_c"]
    degrees = _cpu_degrees(samples)
    top = max((value for value in degrees if value), default=0)
    if top >= limit:
        c.add(FAIL, "Cooling", "CPU reached %d C (limit %s C)" % (top, limit),
              "Seller must check the cooler: pump connected, fans on, plastic film removed, thermal paste.")
    elif not degrees or None in degrees:
        c.add(NOT_EVALUATED, "Cooling", "CPU temperature could not be read in %d of %d measurements" % (
            degrees.count(None), len(degrees)), "Use a newer Ubuntu version, or repeat the heat test.")
    elif top >= close:
        c.add(WARN, "Cooling", "CPU reached %d C, close to the %s C limit" % (top, limit),
              "Ask the seller to check the pump, the fans and the thermal paste.")
    else:
        c.add(PASS, "Cooling", "CPU stayed at or below %d C for %g minutes (limit %s C)" % (top, minutes, limit))


def _check_length(c, minutes):
    full = c.order["heat_test"]["full_minutes"]
    if minutes < full:
        c.add(WARN, "Cooling", "Short heat test: %g minutes instead of %s" % (minutes, full), "Repeat the heat test with its full time.")


def _check_gpu_load(c, samples):
    """True if the card was under full load for long enough, and did not slow down because of a problem."""
    ordered, watts = c.order["gpu"], [value or 0 for value in _values(samples, "power.draw")]
    top, celsius = max(watts, default=0), [value for value in _values(samples, "temperature.gpu") if value is not None]
    heat = "%d C" % max(celsius) if celsius else "temperature not known"
    full = _full_load_percent(c.order, watts)
    reasons = {name: {sample[name] for sample in samples} for name in REASONS}
    if any(ACTIVE in reasons[name] for name in POWER_REASONS):
        c.add(FAIL, "GPU load", "GPU slowed itself down because of heat or a power problem",
              "Seller must check the GPU power cable, the PSU and the case airflow.")
    elif top < ordered["full_load_watts"]:
        c.add(NOT_EVALUATED, "GPU load", "GPU was not under full load (highest %d W of %s W)" % (top, ordered["power_watts"]),
              "Repeat the heat test while a GPU stress program is running.")
    elif full < ordered["min_full_load_percent"]:
        c.add(NOT_EVALUATED, "GPU load", "GPU was under full load for only %d%% of the test" % full,
              "The stress program stopped or started late. Start it first, and keep it running.")
    elif None in set().union(*reasons.values()):
        c.add(NOT_EVALUATED, "GPU load", "The driver does not say if the GPU slowed down", "Update the NVIDIA driver.")
    elif ACTIVE in reasons[HEAT_REASON]:
        c.add(WARN, "GPU load", "GPU ran at up to %d W, but it lowered its speed to stay cool (%s)" % (top, heat),
              "Ask the seller to check the case fans and the space around the GPU.")
        return True
    else:
        c.add(PASS, "GPU load", "GPU ran at up to %d W without slowing down (%s)" % (top, heat))
        return True
    return False


def _check_link_under_load(c, samples):
    """One sample with full speed is proof, so the best one counts."""
    wanted = c.order["gpu"]["min_load_pcie_gen"]
    known = [value for value in _values(samples, "pcie.link.gen.gpucurrent") if value is not None]
    if not known:
        c.add(NOT_EVALUATED, "PCIe", "The PCIe speed under load could not be read", "Update the NVIDIA driver.")
    else:
        c.add(PASS if max(known) >= wanted else FAIL, "PCIe", "PCIe Gen%d under load (expected Gen%s)" % (max(known), wanted),
              "Set the GPU slot to its full speed or Auto in BIOS and reseat the card.")


def _check_errors(c):
    """The log in the record and the log of now: the worse one counts, because a restart clears the log."""
    logs = [c.value("system_log")] + ([c.heat_test["system_log"]] if c.heat_test else [])
    lines = list(dict.fromkeys(line for log in logs for line in error_lines(log)))      # the same line can be in both logs
    if lines:
        c.add(FAIL, "Stability", "%d hardware errors in the system log" % len(lines),
              "Show these lines to the seller: " + " | ".join(lines[:MOST_SHOWN_LINES]))
    elif None in logs:
        c.add(NOT_EVALUATED, "Stability", "System error log could not be read", "It needs full rights. Check again.")
    elif any(not log.strip() for log in logs):
        c.add(NOT_EVALUATED, "Stability", "The system error log is empty. Perhaps somebody cleared it",
              "Restart the PC, repeat the heat test, then check again.")
    else:
        c.add(PASS, "Stability", "0 hardware errors in the system log")


# ------------------------------------------------------------ While the heat test runs

def measured(sample):
    return Measured(_cpu_degrees([sample])[0], number(sample["temperature.gpu"]), number(sample["power.draw"]))


def warnings(order, record, results):
    """What is wrong in the measurements until now, one text for each line, or [] if nothing is.

    'record' is the heat test until now, and 'results' are the results of AREAS that it would give. "is" belongs to the last
    measurement, and "was" to an earlier one. The table is in the list "Live heat test" of the plan. All numbers are rounded down.
    """
    cooling, load = _cooling_warnings(order, record["samples"]), _load_warnings(order, record["samples"])
    named = ["Cooling"] * bool(cooling) + ["GPU load"] * bool(load)
    others = dict.fromkeys(result.text for result in results if result.status != PASS and result.area not in named)
    return ["WARNING: " + text for text in (*cooling, *load, *others)]


def _cooling_warnings(order, samples):
    limit, close, degrees = order["cpu"]["max_temp_c"], order["cpu"]["warn_temp_c"], _cpu_degrees(samples)
    now, top, missing, found = degrees[-1], max((value for value in degrees if value), default=0), degrees.count(None), []
    if top >= limit:
        found.append("the CPU %s too hot: %d °C. The limit is %s °C." % (*_is_or_was(now, top, limit), limit))
    elif top >= close:
        found.append("the CPU %s hot: %d °C. At %s °C it is NOT OK." % (*_is_or_was(now, top, close), limit))
    if now is None:
        found.append("the CPU temperature cannot be read. This counts as not checked.")
    elif missing:
        found.append("the CPU temperature could not be read in %d of %d measurements. This counts as not checked." % (missing, len(samples)))
    return found


def _is_or_was(now, top, limit):
    """The word, and the temperature that belongs to it: the one of now, or the highest one."""
    return ("is", now) if (now or 0) >= limit else ("was", top)


def _load_warnings(order, samples):
    ordered, watts, found = order["gpu"], _values(samples, "power.draw"), []
    for names, now, before in ((POWER_REASONS, "slows itself down because of heat or a power problem", "slowed itself down because of heat or a power problem"),
                               ((HEAT_REASON,), "lowers its speed to stay cool", "lowered its speed to stay cool")):
        active = [any(sample[name] == ACTIVE for name in names) for sample in samples]
        if any(active):
            found.append("the GPU %s." % (now if active[-1] else before))
    unknown = [any(sample[name] is None for name in REASONS) for sample in samples]
    if unknown[-1]:
        found.append("the driver does not say if the GPU slows down. This counts as not checked.")
    elif any(unknown):
        found.append("the driver did not say in %d of %d measurements if the GPU slowed down. This counts as not checked." % (sum(unknown), len(samples)))
    full = _full_load_percent(order, watts)
    if watts[-1] is None:
        found.append("the power of the GPU cannot be read. This counts as not at full load.")
    elif watts[-1] < ordered["full_load_watts"]:
        found.append("the GPU is not at full load: %d W. It needs %s W or more. Start the GPU stress program." % (watts[-1], ordered["full_load_watts"]))
    elif full < ordered["min_full_load_percent"]:
        found.append("the GPU was at full load for %d%% of the test. It needs %s%%. Keep the stress program running." % (full, ordered["min_full_load_percent"]))
    return found
