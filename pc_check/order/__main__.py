"""Shows every part and limit of an order file, or the mistake in it.

    python3.12 -m pc_check.order          the file order.toml of this project
    python3.12 -m pc_check.order FILE     another file
"""
import argparse
import json
import pathlib
import sys

from pc_check.order import OrderError, load_order

DEFAULT = pathlib.Path(__file__).resolve().parents[2] / "order.toml"


def as_text(order):
    """One line for each entry, with the value written as in the file."""
    lines = []
    for section, entries in order.items():
        lines += ["", "[%s]" % section]
        lines += ["  %-27s %s" % (name, json.dumps(value, ensure_ascii=False)) for name, value in entries.items()]
    return "\n".join(lines)


def main(arguments=None):
    parser = argparse.ArgumentParser(
        prog="python3.12 -m pc_check.order",
        description="Show every part and limit of an order file, or the mistake in it.")
    parser.add_argument("file", nargs="?", default=DEFAULT, help="the order file (default: order.toml of this project)")
    path = parser.parse_args(arguments).file
    try:
        order = load_order(path)
    except OrderError as error:
        print("The order file %s is refused.\n%s" % (path, error), file=sys.stderr)
        return 1
    print("Order file: %s\n%s" % (path, as_text(order)))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")       # for a terminal that is not UTF-8
    sys.exit(main())
