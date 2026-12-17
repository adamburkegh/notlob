"""A TypeScript harness that stops early still accounts for every claim.

Claims run in one tsx process. It can stop part-way (``process.exit``, a
kill) or leave by a non-zero exit after reporting everything (an
unhandled promise rejection from a property that was not awaited). What
the process managed to say is not the whole story: each claim handed to
the runner gets a result, and a non-zero exit is never a pass. See
notlob.bindings.reconcile.

These run tsx, so they are skipped without the repo's toolchain
(``npm install`` at the repo root).
"""

from pathlib import Path

import pytest

from kitcalls import claims_in
from notlob import from_tree, parse
from notlob.bindings import Status
from notlob.bindings.typescript import runner

_REPO_ROOT = Path(__file__).resolve().parent.parent
_RUNS = runner._tsx_cmd(_REPO_ROOT) is not None
_HAS_FC = runner._fast_check_available(_REPO_ROOT)

needs_tsx = pytest.mark.skipif(not _RUNS, reason="tsx not found")
needs_fast_check = pytest.mark.skipif(
    not (_RUNS and _HAS_FC), reason="tsx or fast-check not found")


def module_with_second(second: str, first: str = "1 === 1") -> str:
    """Four #Tests assertions; the second is *second*. The first is
    *first*, and the last fails."""
    return (
        "#T\n"
        "\n"
        "    const ok = true;\n"
        "\n"
        "---\n"
        "\n"
        "#Tests\n"
        f"    {first}\n"
        f"    {second}\n"
        "    2 === 2\n"
        "    3 === 4\n"
    )


def run_tests(src: str):
    return runner.run_tests(
        from_tree(parse(src)), claims_in(src, "TEST", "TEST_LINES"),
        root=_REPO_ROOT)


def run_properties(src: str):
    return runner.run_properties(
        from_tree(parse(src)), claims_in(src, "PROPERTY"), root=_REPO_ROOT)


def statuses(results):
    return [r.status for r in results]


PASS, FAIL, ERROR = Status.PASS, Status.FAIL, Status.ERROR


@needs_tsx
class TestEveryClaimIsReported:
    def test_an_ordinary_throw_stops_only_its_own_claim(self):
        results = run_tests(module_with_second(
            "(() => { throw new Error('boom') })()"))
        assert statuses(results) == [PASS, ERROR, PASS, FAIL]

    @pytest.mark.parametrize("stops, reason", [
        ("process.exit(0)", "exited with code 0"),
        ("process.exit(1)", "exited with code 1"),
    ])
    def test_claims_after_a_stop_are_errors_not_gaps(self, stops, reason):
        results = run_tests(module_with_second(stops))
        assert statuses(results) == [PASS, ERROR, ERROR, ERROR]
        stopped, *never_ran = results[1:]
        assert reason in str(stopped.error)
        for r in never_ran:
            assert str(r.error).startswith("not run: the harness stopped")
            assert reason in str(r.error)

    def test_an_abort_that_flushes_nothing_loses_no_claim(self):
        results = run_tests(module_with_second("process.abort()"))
        assert statuses(results) == [PASS, ERROR, ERROR, ERROR]
        assert "process.abort()" in results[1].line

    def test_the_first_claim_can_be_the_one_that_stops(self):
        results = run_tests(
            module_with_second("2 === 2", first="process.exit(0)"))
        assert statuses(results) == [ERROR] * 4

    def test_the_claims_that_never_ran_keep_their_own_lines(self):
        results = run_tests(module_with_second("process.exit(0)"))
        assert [r.source_line for r in results] == [8, 9, 10, 11]
        assert [r.line for r in results[2:]] == ["2 === 2", "3 === 4"]

    def test_a_nonzero_exit_after_every_claim_is_not_a_pass(self):
        results = run_tests(module_with_second(
            "(() => { process.exitCode = 3; return true })()"))
        assert statuses(results) == [PASS, PASS, PASS, FAIL, ERROR]
        assert "exited with code 3" in str(results[-1].error)

    def test_nothing_printed_is_still_one_assembly_error(self):
        results = run_tests(
            module_with_second("2 === 2").replace(
                "const ok = true;", "process.exit(0);"))
        assert [r.line for r in results] == ["<assembly>"]


@needs_fast_check
class TestAsyncProperties:
    """A ~property body may be async: ``await`` and ``return`` work, and
    a property that is not awaited is not a pass."""

    ASYNC_FALSE = (
        "fc.assert(fc.asyncProperty(fc.integer(), async (n) => false))")
    ASYNC_TRUE = (
        "fc.assert(fc.asyncProperty(fc.integer(), async (n) => true))")

    def prop(self, body: str) -> str:
        return f"#T\n\n    const ok = true;\n\n~property\n    {body}\n"

    def test_an_awaited_property_that_holds_passes(self):
        results = run_properties(self.prop("await " + self.ASYNC_TRUE))
        assert statuses(results) == [PASS]

    def test_an_awaited_property_that_fails_is_an_error(self):
        results = run_properties(self.prop("await " + self.ASYNC_FALSE))
        assert statuses(results) == [ERROR]

    def test_a_returned_property_that_fails_is_an_error(self):
        results = run_properties(self.prop("return " + self.ASYNC_FALSE))
        assert statuses(results) == [ERROR]

    def test_a_property_that_is_not_awaited_is_not_a_pass(self):
        results = run_properties(self.prop(self.ASYNC_FALSE))
        assert ERROR in statuses(results)
        assert results[-1].line == "<harness>"

    def test_properties_run_in_order_when_the_first_is_async(self):
        src = (
            "#T\n\n    const ok = true;\n\n"
            f"~property first\n    await {self.ASYNC_TRUE}\n\n"
            "Between.\n\n"
            "~property second\n"
            "    fc.assert(fc.property(fc.integer(), n => n === 0))\n"
        )
        results = run_properties(src)
        assert statuses(results) == [PASS, ERROR]
        assert "first" in results[0].address
        assert "second" in results[1].address
