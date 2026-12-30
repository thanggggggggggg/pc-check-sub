"""The case. The PC knows nothing about it, so the user looks."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import Check


def check(inputs):
    c = Check(inputs)
    c.yes_no("case.model", "You ordered: %s." % c.order["case"]["name"])
    serials.compare_sticker(serials.Label(c, "case"))
    looks.look(c, "case.marks")
    warranty.check_warranty(c, "case")
    return c.found
