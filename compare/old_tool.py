"""Runs the old tool with the simulated PCs of its own tests, and writes down what it measured, asked and said.

The old tool and its tests stay unchanged. Their class Run gets a recorder around it.
"""
import collections
import concurrent.futures
import importlib.util
import os
import pathlib
import unittest

from compare import cases, simulated
from compare.recorder import CHECK, EXAMPLE, READY, WRONG_LIST, recorder

ROOT = pathlib.Path(__file__).resolve().parents[1]
OLD_TOOL, OLD_TESTS = ROOT / "verify_pc.py", ROOT / "tests" / "test_verify_pc.py"
MOST_PROCESSES = 16

__all__ = ["EXAMPLE", "MOST_PROCESSES", "WRONG_LIST", "is_there", "load", "simulated_pcs"]


def is_there():
    return OLD_TOOL.exists() and OLD_TESTS.exists()


def load_old_tests():
    return load("old_tests", OLD_TESTS)


def load(name, path):
    """A fresh copy of this file as a module, so nothing stays from another run."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _names(module):
    """The name of each old test, for example WrongParts.test_cpu."""
    return ["%s.%s" % (name, method) for name, value in vars(module).items()
            if isinstance(value, type) and issubclass(value, unittest.TestCase)
            for method in unittest.defaultTestLoader.getTestCaseNames(value)]


def _run_test(name):
    """All records of one old test: (name of the test, number of the PC in it, record)."""
    module, records, pcs, result = load_old_tests(), [], [], unittest.TestResult()

    def keep(pc, record):
        if all(pc is not other for other in pcs):
            pcs.append(pc)
        records.append((name, next(n for n, other in enumerate(pcs, 1) if other is pc), record))
    module.Run = recorder(module.Run, keep)
    class_name, _, method = name.partition(".")
    getattr(module, class_name)(method).run(result)
    problems = ["The old test %s failed: %s" % (test, text.strip().splitlines()[-1]) for test, text in result.failures + result.errors]
    return records, problems


def _run_cases():
    """The records of the cases that the old tests do not have."""
    module, records = load_old_tests(), []
    module.Run = recorder(module.Run, lambda pc, record: records.append((pc.case, 1, record)))
    cases.run_all(module)
    return records, []


def simulated_pcs():
    """Every check and readiness run of the old tests and of the other cases, the number of the runs that are left out
    for each kind, and the old tests that failed."""
    names = _names(load_old_tests())        # each one is on its own, so many can run at the same time
    with concurrent.futures.ProcessPoolExecutor(min(MOST_PROCESSES, os.cpu_count() or 1)) as pool:
        others = pool.submit(_run_cases)
        parts = [*pool.map(_run_test, names), others.result()]
    records = [record for records, _ in parts for record in records]
    left_out = collections.Counter(record["kind"] for *_, record in records if record["kind"] not in (CHECK, READY))
    return _by_pc(records), left_out, [problem for _, problems in parts for problem in problems]


def _by_pc(records):
    """One simulated PC for each PC of a test. Its runs keep their order, because a run can continue the one before."""
    pcs = {}
    for test, number, record in records:
        if record["kind"] in (CHECK, READY):
            pc = pcs.setdefault((test, number), {"form": simulated.FORM, "name": "", "today": record["today"],
                                                 "quotation_models": record["quotation_models"], "runs": []})
            run = {**record["run"], "proof": record["proof"], "old_texts": record["old_texts"]}
            if record["quotation_models"] != pc["quotation_models"]:
                run["quotation_models"] = record["quotation_models"]
            pc["runs"].append(run)
    tests, count = [test for test, _ in pcs], collections.Counter()
    for (test, _), pc in pcs.items():
        count[test] += 1
        pc["name"] = test if tests.count(test) == 1 else "%s-%d" % (test, count[test])
    return list(pcs.values())
