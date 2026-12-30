"""The power supply. The PC knows nothing about it, so the user looks."""
from pc_check.checks import looks, serials, warranty
from pc_check.checks.base import LOOKED, NOT_EVALUATED, Check


def check(inputs):
    c = Check(inputs)
    _check_model(c)
    serials.compare_sticker(serials.Label(c, "psu"))
    looks.look(c, "psu.marks")
    warranty.check_warranty(c, "psu")
    return c.found


def _check_model(c):
    """The question about the label holds the model. So it waits until the model on the quotation is answered."""
    model, asked = c.quotation_model("psu")
    if not model:
        c.add(NOT_EVALUATED, "PSU", "The PSU brand and model on your quotation are not known",
              "Write them in the order file, or ask the seller for them.", LOOKED, asked)
    if all(name in c.answers for name in asked):
        c.yes_no("psu.label", "Ask for the PSU box or label.", also=asked, model=model + ", " if model else "")
