"""The CPU cooler. The PC knows nothing about it, so the user looks."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import Check


def check(inputs):
    c = Check(inputs)
    c.yes_no("cooler.model", "You ordered: %s." % c.order["cooler"]["name"])
    serials.compare_sticker(serials.Label(c, "cooler"))
    looks.look(c, "cooler.marks")
    warranty.check_warranty(c, "cooler")
    return c.found
