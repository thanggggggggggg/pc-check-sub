"""Checks if the new PC is the one that was ordered. The page opens in the browser.

    python3.12 check_pc.py                  check this PC with order.toml and serials.txt
    python3.12 check_pc.py --practice       try it with a made-up PC
    python3.12 check_pc.py --order FILE     check this PC with another order file

Do not write sudo in front. The app asks for the password itself, and only its small reader gets full rights.
"""
import os
import sys

sys.dont_write_bytecode = True      # the app leaves no files of Python


def why_not():
    """Why the app cannot start with this Python or as this user, or "". An old Python must be able to read this file."""
    if not sys.platform.startswith("linux"):
        return "This app needs Linux. Copy it to the new PC, and start it there."
    if sys.version_info < (3, 12):
        return "This app needs Python 3.12. Type: python3.12 check_pc.py"
    if os.geteuid() == 0:
        import shlex
        return "Start the app without sudo: " + " ".join(["python3.12 check_pc.py"] + [shlex.quote(word) for word in sys.argv[1:]])
    return ""


if __name__ == "__main__":
    REASON = why_not()
    if REASON:
        print(REASON)
        sys.exit(1)
    import pathlib

    from pc_check.start import main
    sys.exit(main(sys.argv[1:], pathlib.Path(__file__).resolve().parent))
