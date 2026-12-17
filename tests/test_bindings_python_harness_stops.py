"""A harness that stops early still accounts for every claim.

Claims run in a child process, and the child can stop part-way: a claim
raises something ``Exception`` doesn't cover (``SystemExit``, pytest's
``Skipped``), calls ``os._exit``, is killed outright (the OOM killer, a
segfault), or runs past the timeout. Whatever the child manages to say,
the parent was given the claims and must report on every one: the claim
that was running is an ERROR, and each claim after it is an ERROR saying
it never ran. Before this, the later claims vanished from the report,
and a run cut cleanly between two claims came out green.
"""

import sys

import pytest

from kitcalls import collecting
from notlob import from_tree, parse
from notlob.bindings.python import runner
from notlob.bindings.python.runner import (
    Status, run_properties as _run_properties, run_tests as _run_tests,
)

run_tests = collecting(_run_tests, "TEST", "TEST_LINES")
run_properties = collecting(_run_properties, "PROPERTY")

posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="signals are POSIX",
)


def module_whose_second_test(stops: str) -> str:
    """Four #Tests assertions; the second calls ``stop()``, whose body
    is *stops*."""
    return (
        "#T\n"
        "\n"
        "    import os\n"
        "    import signal\n"
        "    import sys\n"
        "    import time\n"
        "\n"
        "    import pytest\n"
        "\n"
        "    def stop():\n"
        f"        {stops}\n"
        "        return True\n"
        "\n"
        "---\n"
        "\n"
        "#Tests\n"
        "    1 == 1\n"
        "    stop()\n"
        "    2 == 2\n"
        "    3 == 3\n"
    )


def statuses(results):
    return [r.status for r in results]


# ── The child stops part-way ─────────────────────────────────

class TestEveryClaimIsReported:
    def test_an_ordinary_exception_stops_only_its_own_claim(self):
        results = run_tests(from_tree(parse(
            module_whose_second_test('raise RuntimeError("boom")'))))
        assert statuses(results) == [
            Status.PASS, Status.ERROR, Status.PASS, Status.PASS]

    @pytest.mark.parametrize("stops, reason", [
        ("raise SystemExit(0)", "exited with code 0"),
        ('pytest.skip("no puzzle input")', "no puzzle input"),
        ("os._exit(0)", "exited with code 0"),
        pytest.param("os.kill(os.getpid(), signal.SIGKILL)",
                     "killed by signal SIGKILL", marks=posix_only),
    ])
    def test_claims_after_a_stop_are_errors_not_gaps(self, stops, reason):
        results = run_tests(from_tree(parse(
            module_whose_second_test(stops))))
        assert statuses(results) == [
            Status.PASS, Status.ERROR, Status.ERROR, Status.ERROR]
        stopped, *never_ran = results[1:]
        assert reason in str(stopped.error)
        for r in never_ran:
            assert str(r.error).startswith("not run: the harness stopped")
            assert reason in str(r.error)

    def test_the_claims_that_never_ran_keep_their_own_lines(self):
        results = run_tests(from_tree(parse(
            module_whose_second_test("raise SystemExit(0)"))))
        assert [r.source_line for r in results] == [17, 18, 19, 20]
        assert [r.line for r in results[2:]] == ["2 == 2", "3 == 3"]

    def test_a_timeout_keeps_what_ran_and_names_the_slow_claim(
        self, monkeypatch,
    ):
        real = runner._run_harness
        monkeypatch.setattr(
            runner, "_run_harness",
            lambda *a, **k: real(*a, **{**k, "timeout": 2}),
        )
        results = run_tests(from_tree(parse(
            module_whose_second_test("time.sleep(30)"))))
        assert statuses(results) == [
            Status.PASS, Status.ERROR, Status.ERROR, Status.ERROR]
        assert results[1].line == "stop()"
        assert "timeout after 2s" in str(results[1].error)
        assert "not run" in str(results[2].error)

    def test_a_nonzero_exit_after_every_claim_is_not_a_pass(self):
        results = run_tests(from_tree(parse(
            "#T\n\n"
            "    import atexit\n"
            "    import os\n\n"
            "    atexit.register(lambda: os._exit(3))\n\n"
            "---\n\n"
            "#Tests\n"
            "    1 == 1\n"
            "    2 == 2\n"
        )))
        assert statuses(results) == [Status.PASS, Status.PASS, Status.ERROR]
        assert "exited with code 3" in str(results[2].error)

    def test_a_property_that_exits_does_not_hide_the_next(self):
        src = (
            "#T\n"
            "\n"
            "    def double(x):\n"
            "        return 2 * x\n"
            "\n"
            "~property\n"
            "    @given(st.integers())\n"
            "    def _(x):\n"
            "        raise SystemExit(0)\n"
            "\n"
            "Prose between the two.\n"
            "\n"
            "~property\n"
            "    @given(st.integers())\n"
            "    def _(x):\n"
            "        assert double(x) == x + x\n"
        )
        results = run_properties(from_tree(parse(src)))
        assert statuses(results) == [Status.ERROR, Status.ERROR]
        assert "not run" in str(results[1].error)


# ── The parent never trusts the child's output to be complete ─

class TestReconciliation:
    """The parser on its own, given output a killed child could leave:
    complete records, then nothing."""

    ASSERTIONS = [
        ("t#Tests#test#1", "1 == 1", 5),
        ("t#Tests#test#1", "2 == 2", 6),
        ("t#Tests#test#1", "3 == 3", 7),
        ("t#Tests#test#1", "4 == 4", 8),
    ]

    def cut_after(self, n: int) -> str:
        return "".join(
            f"CLAIM\t{a}\t{sl}\t{expr!r}\nPASS\n"
            for a, expr, sl in self.ASSERTIONS[:n]
        )

    def test_a_clean_cut_between_claims_is_not_green(self):
        # Two records, cut exactly between them: before, this was
        # "2 passed" and nothing else.
        results = runner._parse_protocol(
            self.cut_after(2), "", self.ASSERTIONS, None, returncode=-9)
        assert statuses(results) == [
            Status.PASS, Status.PASS, Status.ERROR, Status.ERROR]
        assert "line 6" in str(results[2].error)
        assert "killed by signal" in str(results[2].error)

    def test_a_complete_run_adds_nothing(self):
        results = runner._parse_protocol(
            self.cut_after(4), "", self.ASSERTIONS, None, returncode=0)
        assert statuses(results) == [Status.PASS] * 4

    def test_nothing_printed_is_still_one_assembly_error(self):
        results = runner._parse_protocol(
            "", "SyntaxError: bad", self.ASSERTIONS, None, returncode=1)
        assert len(results) == 1
        assert results[0].line == "<assembly>"
