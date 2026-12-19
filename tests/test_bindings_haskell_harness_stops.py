"""A Haskell harness that stops early still accounts for every claim.

The examples and tests of a module run in one runghc process, and an
exception in one claim ends it: the claims after it never run. Each
claim handed to the runner gets a result, and a non-zero exit is never a
pass. See notlob.bindings.reconcile. A property runs in a process of its
own, and is held to the same rule for its one claim.
"""

import shutil
import subprocess

import pytest

from kitcalls import collecting
from notlob import from_tree, parse
from notlob.bindings import Status, Submitted
from notlob.bindings.haskell import runner

run_tests = collecting(runner.run_tests, "TEST", "TEST_LINES")

needs_runner = pytest.mark.skipif(
    shutil.which("runghc") is None and shutil.which("stack") is None,
    reason="runghc or stack not found",
)

PASS, FAIL, ERROR = Status.PASS, Status.FAIL, Status.ERROR

ASSERTIONS = [
    Submitted("t#Tests#test#1", "1 == 1", 5),
    Submitted("t#Tests#test#1", "2 == 2", 6),
    Submitted("t#Tests#test#1", "3 == 3", 7),
]


def statuses(results):
    return [r.status for r in results]


def said(n: int) -> str:
    """The output of a harness that passed the first *n* assertions."""
    return "".join(
        f"CLAIM\t{c.address}\t{c.line}\nPASS\n" for c in ASSERTIONS[:n])


@needs_runner
class TestEveryClaimIsReported:
    def test_an_exception_does_not_hide_the_claims_after_it(self):
        results = run_tests(from_tree(parse(
            "#T\n\n"
            "    f x = x\n\n"
            "---\n\n"
            "#Tests\n"
            "    f 1 == 1\n"
            '    (error "boom" :: Bool)\n'
            "    f 2 == 2\n"
            "    f 3 == 4\n"
        )))
        assert statuses(results) == [PASS, ERROR, ERROR, ERROR]
        assert "boom" in str(results[1].error)
        assert str(results[2].error).startswith(
            "not run: the harness stopped")
        assert [r.source_line for r in results] == [8, 9, 10, 11]


class TestParseOutput:
    def parse(self, stdout, stderr="", rc=0):
        return runner._parse_output(stdout, stderr, rc, ASSERTIONS)

    def test_claims_after_a_claim_with_no_result_are_errors(self):
        results = self.parse(said(1) + "CLAIM\tt#Tests#test#1\t2 == 2\n",
                             stderr="Main.hs: boom", rc=1)
        assert statuses(results) == [PASS, ERROR, ERROR]
        assert "boom" in str(results[1].error)
        assert "not run" in str(results[2].error)

    def test_a_clean_cut_between_claims_is_not_a_pass(self):
        results = self.parse(said(2), rc=-9)
        assert statuses(results) == [PASS, PASS, ERROR]
        assert "killed by signal" in str(results[2].error)

    def test_nonzero_exit_after_every_claim_is_an_error(self):
        results = self.parse(said(3), stderr="late", rc=2)
        assert statuses(results) == [PASS, PASS, PASS, ERROR]
        assert "exited with code 2" in str(results[3].error)

    def test_a_complete_clean_run_adds_nothing(self):
        assert statuses(self.parse(said(3))) == [PASS] * 3


class TestParsePropertyOutput:
    def parse(self, stdout, stderr="", rc=0):
        return runner._parse_property_output(
            stdout, stderr, rc, "t#prop", "~property p", source_line=4)

    def test_a_pass(self):
        results = self.parse("CLAIM\tt#prop\tp\nPASS\n")
        assert statuses(results) == [PASS]

    def test_a_property_that_crashed_is_not_a_compile_error(self):
        results = self.parse("CLAIM\tt#prop\tp\n", stderr="boom", rc=1)
        assert statuses(results) == [ERROR]
        assert results[0].line == "~property p"
        assert "boom" in str(results[0].error)

    def test_nonzero_exit_after_a_pass_is_an_error(self):
        results = self.parse("CLAIM\tt#prop\tp\nPASS\n", rc=3)
        assert statuses(results) == [PASS, ERROR]

    def test_nothing_printed_is_a_compile_error(self):
        results = self.parse("", stderr="parse error", rc=1)
        assert [r.line for r in results] == ["<compile>"]


class TestWhatTheChildSaidBeforeItWasStopped:
    def test_a_timeout_keeps_the_output_so_far(self, monkeypatch):
        def times_out(*args, **kwargs):
            raise subprocess.TimeoutExpired(
                args[0], 2, output=said(2).encode())

        monkeypatch.setattr(runner, "_make_runghc_cmd",
                            lambda path, pkgs=None: ["runghc", path])
        monkeypatch.setattr(runner.subprocess, "run", times_out)
        out, err, _rc = runner._run_harness("main = pure ()", timeout=2)
        assert out == said(2)
        assert "timeout after 2s" in err

    def test_output_is_written_a_line_at_a_time(self):
        module = from_tree(parse("#T\n\n    f x = x\n"))
        harness = runner._build_examples_harness(module, ASSERTIONS)
        assert "LineBuffering" in harness

    def test_a_property_is_written_a_line_at_a_time_too(self):
        module = from_tree(parse("#T\n\n    f x = x\n"))
        harness = runner._build_property_harness(
            module, ["p :: Bool", "p = True"], "t#p", "p")
        assert "LineBuffering" in harness
