"""The UPS. It can arrive later than the PC, and then all its other questions wait."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import LOOKED, PASS, PENDING, Check, SerialPair, WarrantyFound

ARRIVED = "ups.arrived"
LATE = "The UPS has not arrived yet"


def check(inputs):
    c = Check(inputs)
    if c.ask(ARRIVED) == "yes":
        c.add(PASS, "UPS", "The UPS has arrived", how=LOOKED, questions=(ARRIVED,))
        _check_here(c)
    else:
        _wait(c)
    return c.found


def _check_here(c):
    ordered = c.order["ups"]
    c.yes_no("ups.label", ("You ordered: %s. %s" % (ordered["name"], ordered["wrong_model_hint"])).strip())
    serials.compare_sticker(serials.Label(c, "ups"))
    looks.date_in_serial(c, "ups_made", measured=False, questions=("ups.box_serial",))
    if ordered["full_log_events"]:      # 0: this UPS has no event log
        looks.look(c, "ups.event_log")
    looks.look(c, "ups.marks")
    warranty.check_warranty(c, "ups")
    c.yes_no("ups.plugged_in", "The PC must get its power from the UPS. Ask the seller for the right cables.")
    c.yes_no("ups.battery_test",
             "Charge the UPS and test again. If the PC still turns off, the UPS or its cables have a problem.")


def _wait(c):
    """A warranty answer already counts. If the user opened it again, ask for it: a wrong one must not just disappear."""
    areas = ["UPS", "UPS serial", "UPS new", "UPS power"]
    if c.given("ups.warranty") or "ups.warranty" in c.opened:
        warranty.check_warranty(c, "ups")
    else:
        areas.append("UPS warranty")
        c.found.warranties.append(WarrantyFound("UPS", "-", "not here yet", PENDING, LATE))
    for area in areas:
        c.add(PENDING, area, LATE, "Check again when it is here. Your other answers are kept.", LOOKED, (ARRIVED,))
    c.found.serials.append(SerialPair("UPS", c.given("ups.box_serial") or "-", "not here yet", PENDING, LATE))
