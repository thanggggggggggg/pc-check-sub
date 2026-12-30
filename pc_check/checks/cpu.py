"""The CPU: the right model, its serial number, its date code, and warranty. Its temperature is in heat.py."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import FAIL, LOOKED, NOT_EVALUATED, PASS, WARN, Check
from pc_check.checks.formats import number, week_name, week_start


def check(inputs):
    c = Check(inputs)
    _check_model(c)
    serials.compare_sticker(serials.Label(c, "cpu"))
    _check_date(c)
    looks.look(c, "cpu.sealed_box", used=WARN)
    warranty.check_warranty(c, "cpu")
    return c.found


def _check_model(c):
    ordered, cpu = c.order["cpu"], c.value("cpu") or {}
    name = cpu.get("model name")
    if not name:
        c.add(NOT_EVALUATED, "CPU", "CPU name could not be read", "Try a newer Ubuntu version.")
        return
    good = ordered["model_name"] in name and not any(word in name for word in ordered["wrong_model_words"])
    c.add(PASS if good else FAIL, "CPU", name, "You ordered: %s." % ordered["name"])
    found, wanted = (number(cpu["cpu cores"]), number(cpu["siblings"])), (ordered["cores"], ordered["threads"])
    wrong = any(count not in (None, right) for count, right in zip(found, wanted))
    c.add(FAIL if wrong else NOT_EVALUATED if None in found else PASS, "CPU", "%s cores / %s threads (expected %s / %s)" % (
        cpu["cpu cores"] or "unknown", cpu["siblings"] or "unknown", *wanted),
        "Load BIOS default settings; all cores and their second threads (SMT) must be on." if wrong else "Run: lscpu")


def _check_date(c):
    made, asked = week_start(c.text_answer("cpu.date_code"), c.today), ("cpu.date_code",)
    if not made:
        looks.add_sign(c, "cpu_date", NOT_EVALUATED, "not known", "The date code of the CPU is not known",
                       "Ask the seller for a photo of the CPU from the build. No photo? Accept this point at the end. "
                       "Do not remove the cooler for this.", LOOKED, asked)
        return
    looks.add_sign(c, "cpu_date", WARN if looks.is_old(c, made) else PASS, week_name(made),
                   "CPU was made in %s, %d days ago" % (week_name(made), (c.today - made).days),
                   "It is old for a new part. Ask the seller if it was used or returned.", LOOKED, asked)
