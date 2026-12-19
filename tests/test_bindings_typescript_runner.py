"""Integration tests for the TypeScript claim runner.

These tests actually invoke tsx and are skipped when no runner is
available.  Pure unit tests (harness generation, output parsing) run
unconditionally.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kitcalls import collecting
from notlob import from_tree, parse
from notlob.bindings import Status, Submitted
from notlob.bindings.typescript import runner
from notlob.bindings.typescript.runner import (
    _claim_call,
    _fast_check_available,
    _iter_assertions,
    _parse_output,
    _tsx_cmd,
)

run_examples = collecting(runner.run_examples, "EXAMPLE")
run_properties = collecting(runner.run_properties, "PROPERTY")
run_tests = collecting(runner.run_tests, "TEST", "TEST_LINES")


# ── Skip guard ────────────────────────────────────────────────
#
# The repo-root node_modules holds the TypeScript toolchain (tsx, tsc),
# paralleling notlobenv for Python.  Integration tests discover the
# runner there by passing that root, so they run whenever
# the toolchain is installed (``npm install`` at the repo root) rather
# than requiring tsx on PATH.

_REPO_ROOT = Path(__file__).resolve().parent.parent
_HAS_TSX = _tsx_cmd(_REPO_ROOT) is not None
_RUNNER_SKIP = pytest.mark.skipif(
    not _HAS_TSX,
    reason='tsx not found (run `npm install` at the repo root)',
)


def _module(text: str):
    return from_tree(parse(text))


# The project root is what the runner finds its toolchain from.
# Synthetic test modules have no lob-ref deps, so none are handed over.

def _run_examples(mod):
    return run_examples(mod, root=_REPO_ROOT)


def _run_tests(mod):
    return run_tests(mod, root=_REPO_ROOT)


def _run_properties(mod, binding=None):
    return run_properties(mod, binding=binding, root=_REPO_ROOT)


# ── Unit: _claim_call ─────────────────────────────────────────

class TestClaimCall:
    def test_equality_split(self):
        call = _claim_call('mod#ex#1', 'x === 5')
        assert '() => (x)' in call
        assert '() => (5)' in call

    def test_boolean_no_split(self):
        call = _claim_call('mod#ex#1', 'arr.every(x => x > 0)')
        assert ', null)' in call

    def test_addr_escaped(self):
        call = _claim_call('mod#ex#1', 'x === 1')
        assert '"mod#ex#1"' in call

    def test_nested_eq_not_split(self):
        # fn(a === b) === c  — should split at the outer ===
        call = _claim_call('addr', 'fn(a === b) === c')
        assert '() => (fn(a === b))' in call
        assert '() => (c)' in call

    def test_conjunction_is_one_boolean_lambda(self):
        """`&&` binds looser than `===`: the line is not an equality, so
        it must not be split at the `===` (the dropped `&& false` was a
        false pass)."""
        call = _claim_call('addr', '0 === 0 && false')
        assert call.rstrip().endswith('() => (0 === 0 && false), null);')


# ── Unit: _iter_assertions ────────────────────────────────────

class TestIterAssertions:
    def test_single_line(self):
        result = list(_iter_assertions(['x === 1']))
        assert [e for e, _ in result] == ['x === 1']

    def test_blank_lines_skipped(self):
        result = list(_iter_assertions(['', 'x === 1', '']))
        assert [e for e, _ in result] == ['x === 1']

    def test_multiline_joined(self):
        lines = ['arr.every(', '  x => x > 0)']
        result = list(_iter_assertions(lines))
        assert len(result) == 1
        assert 'arr.every(' in result[0][0]
        assert 'x => x > 0)' in result[0][0]

    def test_two_assertions(self):
        lines = ['x === 1', 'y === 2']
        result = list(_iter_assertions(lines))
        assert [e for e, _ in result] == ['x === 1', 'y === 2']

    def test_line_offsets(self):
        lines = ['x === 1', '', 'y === 2']
        result = list(_iter_assertions(lines))
        assert result == [('x === 1', 0), ('y === 2', 2)]


# ── Unit: _parse_output ───────────────────────────────────────

def _parse(out, n=1, stderr='', rc=0):
    """*out* parsed as the output for *n* claims."""
    expected = [Submitted('mod', 'expr', None)] * n
    return _parse_output(out, stderr, rc, expected, 'mod')


class TestParseOutput:
    def test_pass(self):
        out = 'CLAIM\tmod\texpr\nPASS\n'
        results = _parse(out)
        assert len(results) == 1
        assert results[0].status == Status.PASS
        assert results[0].line == 'expr'

    def test_fail_with_sides(self):
        out = 'CLAIM\tmod\ta === b\nFAIL\t"actual"\t"expected"\n'
        results = _parse(out)
        assert results[0].status == Status.FAIL
        assert results[0].left == 'actual'
        assert results[0].right == 'expected'

    def test_fail_no_sides(self):
        out = 'CLAIM\tmod\texpr\nFAIL\n'
        results = _parse(out)
        assert results[0].status == Status.FAIL
        assert results[0].left is None

    def test_error(self):
        out = 'CLAIM\tmod\texpr\nERROR\tsome error\n'
        results = _parse(out)
        assert results[0].status == Status.ERROR
        assert 'some error' in str(results[0].error)

    def test_multiple_claims(self):
        out = (
            'CLAIM\tmod\tx === 1\nPASS\n'
            'CLAIM\tmod\ty === 2\nFAIL\t1\t2\n'
        )
        results = _parse(out, n=2)
        assert len(results) == 2
        assert results[0].status == Status.PASS
        assert results[1].status == Status.FAIL

    def test_a_claim_with_no_result_is_an_error(self):
        out = 'CLAIM\tmod\tx === 1\nPASS\nCLAIM\tmod\ty === 2\n'
        results = _parse(out, n=3, stderr='gone', rc=1)
        assert [r.status for r in results] == [
            Status.PASS, Status.ERROR, Status.ERROR]
        assert 'gone' in str(results[1].error)

    def test_claims_after_a_clean_cut_are_errors(self):
        out = 'CLAIM\tmod\tx === 1\nPASS\n'
        results = _parse(out, n=2, rc=-9)
        assert [r.status for r in results] == [Status.PASS, Status.ERROR]
        assert 'not run' in str(results[1].error)

    def test_nonzero_exit_after_every_claim_is_an_error(self):
        out = 'CLAIM\tmod\tx === 1\nPASS\n'
        results = _parse(out, stderr='rejected', rc=1)
        assert [r.status for r in results] == [Status.PASS, Status.ERROR]
        assert 'rejected' in str(results[1].error)

    def test_nothing_printed_is_one_assembly_error(self):
        results = _parse('', n=3, stderr='SyntaxError', rc=1)
        assert [r.line for r in results] == ['<assembly>']

    def test_nothing_printed_and_a_clean_exit_is_an_error_too(self):
        results = _parse('', n=3)
        assert [r.line for r in results] == ['<assembly>']
        assert 'no output' in str(results[0].error)


# ── Integration: run_examples ─────────────────────────────────

class TestRunExamplesIntegration:
    @_RUNNER_SKIP
    def test_passing_example(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n~example\n    x === 1\n'
        )
        results = _run_examples(mod)
        assert len(results) == 1
        assert results[0].status == Status.PASS

    @_RUNNER_SKIP
    def test_failing_example(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n~example\n    x === 2\n'
        )
        results = _run_examples(mod)
        assert results[0].status == Status.FAIL
        assert results[0].left == 1
        assert results[0].right == 2

    @_RUNNER_SKIP
    def test_two_assertions(self):
        mod = _module(
            '#T\n\n    const x = 1\n    const y = 2\n\n'
            '~example\n    x === 1\n    y === 2\n'
        )
        results = _run_examples(mod)
        assert len(results) == 2
        assert all(r.status == Status.PASS for r in results)

    @_RUNNER_SKIP
    def test_example_address_format(self):
        mod = _module(
            '#My Module\n\n    const x = 1\n\n~example\n    x === 1\n'
        )
        results = _run_examples(mod)
        assert results[0].address == 'my/module#example#1'

    @_RUNNER_SKIP
    def test_boolean_expression(self):
        mod = _module(
            '#T\n\n    const xs = [1, 2, 3]\n\n'
            '~example\n    xs.every(x => x > 0)\n'
        )
        results = _run_examples(mod)
        assert results[0].status == Status.PASS

    @_RUNNER_SKIP
    def test_equality_combined_with_and_is_one_boolean(self):
        """The pn-chomper report (meta/bugs/2026-10-12-claim-equality-
        precedence): a line mixing `===` with `&&` is a conjunction, not
        an equality. True conjunctions used to FAIL and `0 === 0 &&
        false` used to PASS."""
        lines = [
            ('1 === 1 && 2 === 2',      Status.PASS),
            ('a === 1 && b === 0',      Status.PASS),
            ('a === 1 && true',         Status.PASS),
            ('(a === 1) && (b === 0)',  Status.PASS),
            ('true && b === 0',         Status.PASS),
            ('0 === 0 && false',        Status.FAIL),
            ('(0 === 0) && false',      Status.FAIL),
            ('a === 1 || false',        Status.PASS),
            ('a === 2 || b === 0',      Status.PASS),
            ('a === 1 ? b === 0 : false', Status.PASS),
            ('a === 1 === true',        Status.PASS),
        ]
        body = '\n'.join(f'    {expr}' for expr, _ in lines)
        mod = _module(
            '#T\n\n    const a = 1;\n    const b = 0;\n\n'
            f'~example\n{body}\n'
        )
        results = _run_examples(mod)
        assert [r.line for r in results] == [e for e, _ in lines]
        assert [r.status for r in results] == [s for _, s in lines]

    @_RUNNER_SKIP
    @pytest.mark.parametrize("expr", [
        '0 === 0 && false',        # boolean: root is `&&`
        'xs.every(x => x > 5)',    # plain boolean
        'a !== 1',                 # `!==` is evaluated as a boolean
    ])
    def test_failing_boolean_has_no_sides(self, expr):
        """A failing boolean claim has no left/right: reporting
        `right: None` would read as a missing right-hand side."""
        mod = _module(
            '#T\n\n    const a = 1;\n    const xs = [1, 2, 3];\n\n'
            f'~example\n    {expr}\n'
        )
        results = _run_examples(mod)
        assert results[0].status == Status.FAIL
        assert results[0].left is None
        assert results[0].right is None

    @_RUNNER_SKIP
    def test_failing_equality_keeps_its_sides(self):
        """Guard: a real `===` failure, including a `null` right side,
        still reports both."""
        mod = _module(
            '#T\n\n    const x = 1;\n\n~example\n    x === null\n'
        )
        results = _run_examples(mod)
        assert results[0].status == Status.FAIL
        assert results[0].left == 1
        assert results[0].right is None

    @_RUNNER_SKIP
    def test_runtime_error_in_claim(self):
        mod = _module(
            '#T\n\n    const xs: number[] = []\n\n'
            '~example\n    (xs as any).noSuchMethod() === 1\n'
        )
        results = _run_examples(mod)
        assert results[0].status == Status.ERROR

    @_RUNNER_SKIP
    def test_no_examples_returns_empty(self):
        mod = _module('#T\n\n    const x = 1\n')
        assert _run_examples(mod) == []

    @_RUNNER_SKIP
    def test_subheading_example(self):
        mod = _module(
            '#T\n\n##Section\n\n    const x = 42\n\n'
            '~example\n    x === 42\n'
        )
        results = _run_examples(mod)
        assert results[0].status == Status.PASS
        assert '#Section#example#1' in results[0].address


# ── Integration: run_tests ────────────────────────────────────

class TestRunTestsIntegration:
    @_RUNNER_SKIP
    def test_passing_test(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n---\n\n#Tests\n    x === 1\n'
        )
        results = _run_tests(mod)
        assert results[0].status == Status.PASS

    @_RUNNER_SKIP
    def test_grouped_tests(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n---\n\n#Tests\n\n'
            '##my group\n    x === 1\n'
        )
        results = _run_tests(mod)
        assert results[0].status == Status.PASS
        assert '#Tests#my group' in results[0].address

    @_RUNNER_SKIP
    def test_no_tests_section(self):
        mod = _module('#T\n\n    const x = 1\n')
        assert _run_tests(mod) == []

    @_RUNNER_SKIP
    def test_named_test_in_group(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n---\n\n#Tests\n\n'
            '##my group\n    x === 1\n\n'
            '~test named_case\n    x === 1\n'
        )
        results = _run_tests(mod)
        assert len(results) == 2
        assert all(r.status == Status.PASS for r in results)
        addrs = {r.address for r in results}
        assert any(a.endswith('#Tests#my group#test#1') for a in addrs)
        assert any(a.endswith('#Tests#my group#named_case') for a in addrs)

    @_RUNNER_SKIP
    def test_named_test_failure_reported(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n---\n\n#Tests\n\n'
            '##my group\n~test broken\n    x === 99\n'
        )
        results = _run_tests(mod)
        assert len(results) == 1
        assert results[0].status == Status.FAIL
        assert results[0].address.endswith('#Tests#my group#broken')


class TestTestsLinesAfterCommentary:
    """Each assertion in #Tests is reported at its own line, with
    commentary between it and the assertions before it. See
    meta/bugs/2026-10-25-tests-commentary-line-drift. The runner is
    stood in for: the lines come from what it is handed to run."""

    def test_an_assertion_after_commentary_reports_its_own_line(
        self, monkeypatch,
    ):
        monkeypatch.setattr(runner, '_tsx_cmd', lambda root: ['tsx'])
        monkeypatch.setattr(runner, '_run_harness', lambda *a, **k: (
            'CLAIM\tt#Tests#g\tx === 1\nPASS\n'
            'CLAIM\tt#Tests#g\tx === 1\nPASS\n', '', 0))
        mod = _module(
            '#T\n'                      # 1
            '\n'                        # 2
            '    const x = 1\n'         # 3
            '\n'                        # 4
            '---\n'                     # 5
            '\n'                        # 6
            '#Tests\n'                  # 7
            '\n'                        # 8
            '##g\n'                     # 9
            '    x === 1\n'             # 10
            '\n'                        # 11
            'Commentary.\n'             # 12
            '\n'                        # 13
            '    x === 1\n'             # 14
        )
        results = run_tests(mod)
        assert [r.source_line for r in results] == [10, 14]


# ── Unit: _fast_check_available ──────────────────────────────

class TestFastCheckAvailable:
    def test_true_when_fast_check_in_node_modules(self):
        assert _fast_check_available(_REPO_ROOT) is True

    def test_false_when_root_is_none(self):
        assert _fast_check_available(None) is False

    def test_false_when_fast_check_absent(self, tmp_path):
        assert _fast_check_available(tmp_path) is False


# ── Integration: run_properties ──────────────────────────────

_FC_SKIP = pytest.mark.skipif(
    not _fast_check_available(_REPO_ROOT),
    reason='fast-check not installed (run `npm install` at repo root)',
)


class TestRunPropertiesIntegration:
    @_RUNNER_SKIP
    @_FC_SKIP
    def test_passing_property(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n'
            '~property\n'
            '    fc.assert(fc.property(fc.constant(x), v => v === 1))\n'
        )
        results = _run_properties(mod)
        assert len(results) == 1
        assert results[0].status == Status.PASS

    @_RUNNER_SKIP
    @_FC_SKIP
    def test_named_property_address(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n'
            '~property identity\n'
            '    fc.assert(fc.property(fc.constant(x), v => v === 1))\n'
        )
        results = _run_properties(mod)
        assert results[0].status == Status.PASS
        assert 'identity' in results[0].address

    @_RUNNER_SKIP
    @_FC_SKIP
    def test_failing_property(self):
        mod = _module(
            '#T\n\n    const x = 1\n\n'
            '~property\n'
            '    fc.assert(fc.property(fc.integer(), n => n === 0))\n'
        )
        results = _run_properties(mod)
        assert results[0].status == Status.ERROR  # fast-check raises on counterexample

    @_RUNNER_SKIP
    @_FC_SKIP
    def test_property_in_subheading(self):
        mod = _module(
            '#T\n\n##Section\n\n    const y = 42\n\n'
            '~property\n'
            '    fc.assert(fc.property(fc.constant(y), v => v === 42))\n'
        )
        results = _run_properties(mod)
        assert results[0].status == Status.PASS
        assert '#Section' in results[0].address

    @_RUNNER_SKIP
    @_FC_SKIP
    def test_no_properties_returns_empty(self):
        mod = _module('#T\n\n    const x = 1\n')
        assert _run_properties(mod) == []

    def test_fast_check_absent_returns_error(self, tmp_path):
        """Without fast-check, ~property claims error rather than skip."""
        mod = _module(
            '#T\n\n    const x = 1\n\n'
            '~property\n'
            '    fc.assert(fc.property(fc.constant(x), v => v === 1))\n'
        )

        # tmp_path has no node_modules
        results = run_properties(mod, root=tmp_path)
        assert len(results) == 1
        assert results[0].status == Status.ERROR
        assert 'fast-check' in str(results[0].error)
