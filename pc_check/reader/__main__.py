"""Starts the reader. The app does this with full rights: python3.12 -I -B <this folder>

With -I and -B, Python loads no foreign file and leaves no file behind. Then this folder is not a part of a
package. So the lines below load it as one from its own place, and look in no other folder for it.
"""
import importlib
import importlib.util
import pathlib
import signal
import sys

NAME = "pc_check_reader"

signal.signal(signal.SIGINT, signal.SIG_IGN)        # Ctrl-C is for the app. The reader ends with its input.
folder = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(NAME, folder / "__init__.py", submodule_search_locations=[str(folder)])
sys.modules[NAME] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sys.modules[NAME])
serve = importlib.import_module(NAME + ".serve")
computer = importlib.import_module(NAME + ".computer")

if __name__ == "__main__":
    with open(sys.stdout.fileno(), "wb", buffering=0, closefd=False) as answers:
        pc = computer.Computer(app_is_there=lambda: serve.is_open(sys.stdin))
        serve.serve(pc, sys.stdin.buffer, answers)
