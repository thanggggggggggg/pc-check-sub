"""The start command: it looks if the app can start, asks for the password with sudo, and opens the page.

The order of the steps and the texts are in the list "Start and numbers" of the plan.
"""
import argparse
import datetime
import os
import pathlib
import shlex
import signal
import sys
from typing import NamedTuple

from pc_check.order import OrderError, load_order
from pc_check.page import App, Server
from pc_check.page.screens import ALL_SAVED
from pc_check.session import COMMAND, ReaderGone, ReaderLink, Session
from pc_check.session.reader_link import LONGEST_ANSWER_SECONDS
from pc_check.session.serial_list import read_list
from pc_check.start.browser import open_page
from pc_check.start.lock import AlreadyRuns, Lock, running_page

START, OWN_ORDER, OWN_LIST = "python3.12 check_pc.py", "order.toml", "serials.txt"
LONGEST_PASSWORD_SECONDS = 20 * 24 * 3600       # as long as the user needs. The system cannot wait for more than 24 days
PASSWORD = "The app reads the parts of this PC with full rights. It changes nothing. Type the password of your account: "
NO_PARTS = "The app cannot read the parts: %s. Check the password, and that your account may use sudo."
ONLY_OWN_ORDER = "The practice check always uses order.toml. Leave out --order."
OTHER_NAME = "Give this order file another name. order.toml is the order of this project."
RUNS = "The app already runs. Its page opens in your browser: %s"
RUNS_BUT_WAITS = "The app already runs in another terminal. Look there: type the password, or type fg if it is paused."
OPEN = "The check is open in your browser: %s. Keep this window open. To stop, press Ctrl-C."
OPEN_IT_YOURSELF = "Open this address in the browser of this PC: %s\nKeep this window open. To stop, press Ctrl-C."
STOPPED_EARLY = "The app has stopped before it started."


class Refused(Exception):
    """The app cannot start. The text has the reason and the next step."""


class Plan(NamedTuple):
    """What the user wants to start."""
    order: dict
    command: str        # to start it again, in the project folder
    folder: pathlib.Path
    practice: bool
    list_path: pathlib.Path | None      # another order file has no list
    root: pathlib.Path      # the project folder


def main(arguments, root):
    """Run the app until the user stops it. 'root' is the project folder. It returns the exit code."""
    sys.stdout.reconfigure(errors="backslashreplace")       # for a terminal that is not UTF-8
    try:
        plan = _plan(arguments, root)
        try:
            lock = Lock(plan.folder)
        except AlreadyRuns:
            return _show_running(plan.folder)
        try:
            return _run(plan, lock)
        finally:
            lock.release()
    except Refused as reason:
        _say(reason)
    except KeyboardInterrupt:
        _say(STOPPED_EARLY)
    return 1


def _say(text):
    print(text, flush=True)


def _plan(arguments, root):
    parser = argparse.ArgumentParser(prog=START, description="Check if this PC is the one that was ordered.")
    parser.add_argument("--practice", action="store_true", help="play a made-up PC. This PC is not checked")
    parser.add_argument("--order", metavar="FILE", type=pathlib.Path, help="another order file (default: order.toml of this project)")
    options = parser.parse_args(arguments)
    if options.practice and options.order:
        raise Refused(ONLY_OWN_ORDER)
    own = root / OWN_ORDER
    path = options.order or own
    try:
        order = load_order(path)
    except OrderError as error:
        raise Refused("The order file %s is refused. %s" % (path if options.order else OWN_ORDER, error)) from None
    if options.practice:
        return Plan(order, START + " --practice", root / "data" / "practice", True, None, root)
    if options.order is None or own.exists() and path.samefile(own):
        return Plan(order, START, root / "data" / "orders" / own.stem, False, root / OWN_LIST, root)
    name = path.name.removesuffix(".toml") or path.name
    if name == own.stem:
        raise Refused(OTHER_NAME)
    return Plan(order, "%s --order %s" % (START, shlex.quote(_from_root(path, root))), root / "data" / "orders" / name, False, None, root)


def _from_root(path, root):
    """The user types the command again in the project folder. So the place of the file must be right there."""
    path = pathlib.Path(os.path.abspath(path))
    return str(path.relative_to(root) if path.is_relative_to(root) else path)


def _show_running(folder):
    address = running_page(folder)
    if not address:
        _say(RUNS_BUT_WAITS)
    else:
        _say(RUNS % address if open_page(address) else OPEN_IT_YOURSELF.splitlines()[0] % address)
    return 0


def _run(plan, lock):
    app = pc = server = None
    try:
        if plan.practice:
            app = App(plan.order, plan.command, practice_folder=plan.folder, root=plan.root)
        else:
            pc = _start_reader()
            listed = read_list(plan.list_path, plan.order, datetime.date.today()) if plan.list_path else None
            app = App(plan.order, plan.command, notes=listed.notes if listed else (), list_name=OWN_LIST if listed else "", root=plan.root)
            values = listed.values if listed else {}
            app.start_reading(lambda: Session(plan.order, pc, plan.folder, values, os.cpu_count() or 1))
        server = Server(app)
        server.start()
        lock.write(server.address)
        _say((OPEN if open_page(server.address) else OPEN_IT_YOURSELF) % server.address)
        server.ended.wait()
    except KeyboardInterrupt:
        pass
    signal.signal(signal.SIGINT, signal.SIG_IGN)        # a second Ctrl-C must not stop the end
    heat = app.end_heat_test() if app else ""       # before the next line: it saves the answers again
    files = app.end_files() if app else ""      # after the heat test: without it, the result is another one
    lost, unsaved = (app.lost(), app.unsaved()) if app else ("", "")
    _close(app, pc, server)
    _say(" ".join(text for text in ("The app has stopped.", lost or ALL_SAVED, heat, files, "" if unsaved else "To go on, type: " + plan.command) if text))
    return 0


def _close(app, pc, server):
    if server:
        server.close()
    if app and app.session:
        app.session.close()
    elif pc:
        pc.close()


def _start_reader():
    """The reader with full rights. sudo asks for the password in the terminal, so the app never sees it."""
    try:
        reader = ReaderLink(("sudo", "-p", PASSWORD, "--", *COMMAND), LONGEST_PASSWORD_SECONDS)
    except ReaderGone:
        raise Refused(NO_PARTS % "the program sudo cannot be started") from None
    try:
        reader.ask("full_rights")       # the first answer comes after the password
    except ReaderGone:
        reader.close()
        raise Refused(NO_PARTS % "sudo did not start the reader") from None
    except KeyboardInterrupt:
        reader.close()
        raise
    reader.longest_seconds = LONGEST_ANSWER_SECONDS
    return reader
