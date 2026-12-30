"""Answers the app: one line of JSON with a name comes in, one line of JSON with the answer goes out."""
import json
import select

from .computer import AppIsGone
from .readings import read


def is_open(requests):
    """False as soon as the app closed its end."""
    poll = select.poll()
    poll.register(requests, 0)      # a closed end is reported in every case
    return not poll.poll(0)


def answer_line(computer, line):
    try:
        name = json.loads(line)
    except (ValueError, RecursionError):
        return {"missing": "The reader cannot read this request"}
    return read(computer, name)


def serve(computer, requests, answers):
    """Answer until the app closes its end. 'requests' and 'answers' are open files for bytes, without a buffer for the answers."""
    try:
        for line in requests:
            _write_all(answers, json.dumps(answer_line(computer, line)).encode("ascii") + b"\n")
    except (BrokenPipeError, AppIsGone):
        pass        # nobody needs the answer


def _write_all(file, data):
    """One write can stop in the middle, for example after Ctrl-Z."""
    rest = memoryview(data)
    while rest:
        rest = rest[file.write(rest):]
