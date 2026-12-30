"""The five made-up PCs of the practice check. Each file is a simulated PC with one run, as in the tests.

All serial numbers are made up. "expected" is what the example of the old tool says.
"""
import json
import pathlib
from typing import NamedTuple

FOLDER = pathlib.Path(__file__).resolve().parent


class Example(NamedTuple):
    name: str       # of the file, and of the folder for the answers
    title: str
    text: str


EXAMPLES = (
    Example("all-ok", "All OK", "Every part is right. Start with this one."),
    Example("wrong-part", "Wrong part", "The PC has another graphics card than the order."),
    Example("wrong-serial-number", "Wrong serial number", "The number on the GPU box is not the number inside."),
    Example("used-parts", "Used parts", "The SSD has run for 5,136 hours."),
    Example("not-complete", "Not complete", "The GPU is not at full load, and two answers are missing."),
)


def load_example(name):
    """The simulated PC with this name."""
    return json.loads((FOLDER / (name + ".json")).read_text(encoding="utf-8"))
