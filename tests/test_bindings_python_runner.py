"""Tests for the ~example claim runner.

run_examples() assembles a module, executes it, then evaluates each
~example claim assertion and returns a list of ClaimResults.
"""

from pathlib import Path

from kitcalls import collecting
from notlob import (
    NodeKind, parse, parse_file, from_tree, positional_address,
)
from notlob.bindings import Submitted
from notlob.bindings.python.harness import build_examples_harness
from notlob.bindings.python.runner import (
    ClaimResult, Status, run_examples as _run_examples,
    run_tests as _run_tests,
)

run_examples = collecting(_run_examples, "EXAMPLE")
run_tests = collecting(_run_tests, "TEST", "TEST_LINES")

EXAMPLES = Path(__file__).parent.parent / "examples"


def ran(source: str) -> list[ClaimResult]:
    return run_examples(from_tree(parse(source)))


# ── a claim's address ─────────────────────────────────────────

class TestClaimAddress:
    def test_module_level(self):
        assert (
            positional_address("roman/numerals", NodeKind.EXAMPLE, 1)
            == "roman/numerals#example#1"
        )

    def test_subheading(self):
        assert (
            positional_address(
                "roman/numerals#Decoding", NodeKind.EXAMPLE, 2)
            == "roman/numerals#Decoding#example#2"
        )

    def test_property_kind(self):
        assert (
            positional_address("pricing/discounts", NodeKind.PROPERTY, 1)
            == "pricing/discounts#property#1"
        )


# ── Basic pass/fail ───────────────────────────────────────────

class TestPassFail:
    def test_passing_claim(self):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        results = ran(src)
        assert len(results) == 1
        assert results[0].status == Status.PASS

    def test_failing_claim(self):
        src = "#T\n    def f(): return 2\n~example\n    f() == 1\n"
        results = ran(src)
        assert len(results) == 1
        assert results[0].status == Status.FAIL

    def test_error_claim(self):
        # g is not defined
        src = "#T\n    def f(): return 1\n~example\n    g() == 1\n"
        results = ran(src)
        assert results[0].status == Status.ERROR
        assert isinstance(results[0].error, Exception)

    def test_no_claims_returns_empty(self):
        assert ran("#T\n    x = 1\n") == []

    def test_property_claims_not_run(self):
        src = "#T\n~property\n    x = 1\n"
        assert ran(src) == []


# ── pytest helpers in scope, as in #Tests ─────────────────────

class TestPytestHelpersInScope:
    """`approx`, `raises` and `pytest` are in scope for `~example`, as
    they are for `#Tests`: same assertion line, same environment (see
    meta/bugs/2026-10-18-example-lacks-pytest-helpers). A name the
    module defines itself is not overwritten."""

    _FLOAT = "#T\n\n    total = 0.1 + 0.2\n\n"

    def test_approx(self):
        results = ran(self._FLOAT + "~example\n    total == approx(0.3)\n")
        assert [r.status for r in results] == [Status.PASS]

    def test_approx_failure_is_a_failure_not_an_error(self):
        results = ran(self._FLOAT + "~example\n    total == approx(0.4)\n")
        assert [r.status for r in results] == [Status.FAIL]

    def test_raises(self):
        src = (
            "#T\n\n    def boom():\n        raise ValueError('x')\n\n"
            "~example\n"
            "    raises(ValueError, boom) is not None\n"
        )
        assert [r.status for r in ran(src)] == [Status.PASS]

    def test_pytest_module(self):
        results = ran(
            self._FLOAT + "~example\n    pytest.approx(0.3) == total\n"
        )
        assert [r.status for r in results] == [Status.PASS]

    def test_same_line_same_verdict_as_tests_section(self):
        src = (
            self._FLOAT
            + "~example\n    total == approx(0.3)\n\n"
            "---\n\n#Tests\n    total == approx(0.3)\n"
        )
        module = from_tree(parse(src))
        assert run_examples(module)[0].status == Status.PASS
        assert run_tests(module)[0].status == Status.PASS

    def test_module_defined_name_is_not_overwritten(self):
        src = (
            "#T\n\n    def approx(x):\n        return x\n\n"
            "~example\n    approx(5) == 5\n"
        )
        assert [r.status for r in ran(src)] == [Status.PASS]


# ── #Tests lines after commentary ─────────────────────────────

class TestTestsLinesAfterCommentary:
    """Each assertion in #Tests is reported at its own line, with
    commentary between it and the assertions before it. See
    meta/bugs/2026-10-25-tests-commentary-line-drift."""

    def test_an_assertion_after_commentary_reports_its_own_line(self):
        src = (
            "#T\n"                      # 1
            "\n"                        # 2
            "    def f():\n"            # 3
            "        return 1\n"        # 4
            "\n"                        # 5
            "---\n"                     # 6
            "\n"                        # 7
            "#Tests\n"                  # 8
            "\n"                        # 9
            "##g\n"                     # 10
            "    f() == 1\n"            # 11
            "\n"                        # 12
            "Commentary.\n"             # 13
            "\n"                        # 14
            "    f() == 1\n"            # 15
        )
        results = run_tests(from_tree(parse(src)))
        assert [r.source_line for r in results] == [11, 15]


# ── Code swallowed into a claim body ──────────────────────────

class TestSwallowedCodeHint:
    """A claim body ends only at the first non-indented, non-blank line,
    so an indented code block straight after an ~example is absorbed
    into it. The absorbed line fails as an assertion with an opaque
    "invalid syntax"; the error should say what actually happened."""

    HINT = "absorbed into the claim"

    def _error_for(self, body: str) -> str:
        src = (
            "#T\n    def f(): return 1\n"
            "~example\n    f() == 1\n\n" + body
        )
        results = ran(src)
        errors = [r for r in results if r.status == Status.ERROR]
        assert errors, f"expected an ERROR result, got {results}"
        return str(errors[0].error)

    def test_definition_after_claim_gets_hint(self):
        msg = self._error_for("    def g():\n        return 2\n")
        assert self.HINT in msg

    def test_class_after_claim_gets_hint(self):
        assert self.HINT in self._error_for("    class C:\n        pass\n")

    def test_import_after_claim_gets_hint(self):
        assert self.HINT in self._error_for("    import os\n")

    def test_assignment_after_claim_gets_hint(self):
        assert self.HINT in self._error_for("    X = 1\n")

    def test_original_syntax_error_text_is_kept(self):
        msg = self._error_for("    def g():\n        return 2\n")
        assert "invalid syntax" in msg

    def test_ordinary_syntax_error_gets_no_hint(self):
        # A malformed assertion that is not a statement: no hint.
        msg = self._error_for("    f() ==\n")
        assert self.HINT not in msg

    def test_ordinary_runtime_error_gets_no_hint(self):
        msg = self._error_for("    undefined_name == 1\n")
        assert self.HINT not in msg


# ── Left/right extraction on failure ─────────────────────────

class TestFailureValues:
    def test_left_right_populated(self):
        src = "#T\n    x = 2\n~example\n    x == 1\n"
        result = ran(src)[0]
        assert result.status == Status.FAIL
        assert result.left == 2
        assert result.right == 1

    def test_left_right_none_for_complex_expression(self):
        # Not a simple == comparison; falls back gracefully.
        src = "#T\n    x = 2\n~example\n    x > 5\n"
        result = ran(src)[0]
        assert result.status == Status.FAIL
        assert result.left is None
        assert result.right is None

    def test_source_line_preserved(self):
        src = "#T\n    x = 1\n~example\n    x == 1\n"
        assert ran(src)[0].line == "x == 1"


# ── Addresses ─────────────────────────────────────────────────

class TestAddresses:
    def test_module_level_address(self):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        assert ran(src)[0].address == "t#example#1"

    def test_subheading_address(self):
        src = "#T\n##S\n    def f(): return 1\n~example\n    f() == 1\n"
        assert ran(src)[0].address == "t#S#example#1"

    def test_multiword_module_address(self):
        src = (
            "#Roman Numerals\n"
            "    def f(): return 1\n"
            "~example\n"
            "    f() == 1\n"
        )
        assert ran(src)[0].address == "roman/numerals#example#1"

    def test_ordinals_count_per_containing_node(self):
        src = (
            "#T\n"
            "    def f(): return 1\n"
            "~example\n    f() == 1\n"
            "~example\n    f() == 1\n"
        )
        results = ran(src)
        assert results[0].address == "t#example#1"
        assert results[1].address == "t#example#2"

    def test_ordinals_reset_per_subheading(self):
        src = (
            "#T\n"
            "    def f(): return 1\n"
            "~example\n    f() == 1\n"
            "##S\n"
            "~example\n    f() == 1\n"
        )
        results = ran(src)
        assert results[0].address == "t#example#1"
        assert results[1].address == "t#S#example#1"


# ── Multiple lines per claim ──────────────────────────────────

class TestMultiLineClaims:
    def test_each_line_is_a_result(self):
        src = (
            "#T\n"
            "    def f(n): return n * 2\n"
            "~example\n"
            "    f(1) == 2\n"
            "    f(2) == 4\n"
        )
        results = ran(src)
        assert len(results) == 2
        assert all(r.status == Status.PASS for r in results)

    def test_multiline_expression_joined(self):
        # A single expression split across lines is one assertion.
        src = (
            "#T\n"
            "    def f(a, b): return a + b\n"
            "~example\n"
            "    f(1,\n"
            "      2) == 3\n"
        )
        results = ran(src)
        assert len(results) == 1
        assert results[0].status == Status.PASS

    def test_blank_lines_between_assertions_skipped(self):
        # Blank lines between complete expressions within a claim
        # are ignored; each complete expression is one assertion.
        src = (
            "#T\n"
            "    def f(): return 1\n"
            "~example\n"
            "    f() == 1\n"
            "\n"
            "    f() == 1\n"
        )
        results = ran(src)
        assert len(results) == 2


# ── References and assembly ───────────────────────────────────

class TestReferencesInScope:
    def test_references_available_to_claims(self):
        src = (
            "#T\n"
            "    result = Path('.')\n"
            "~example\n"
            "    result is not None\n"
            "---\n"
            "#References\n"
            "    from pathlib import Path\n"
        )
        assert ran(src)[0].status == Status.PASS

    def test_assembly_error_reported(self):
        # Force an exec-time error: reference to undefined name at
        # module level (not inside a function).
        src = "#T\n    x = undefined_name\n~example\n    x == 1\n"
        results = ran(src)
        assert len(results) == 1
        assert results[0].status == Status.ERROR
        assert results[0].line == "<assembly>"


# ── Integration: example files ────────────────────────────────

class TestExampleFiles:
    def _run(self, path):
        return run_examples(from_tree(parse_file(path)))

    def test_pricing_discounts_all_pass(self):
        results = self._run(EXAMPLES / "retail/pricing/discounts.lob")
        assert results, "expected at least one ~example claim"
        failures = [r for r in results if r.status != Status.PASS]
        assert failures == [], failures

    def test_roman_numerals_all_pass(self):
        results = self._run(EXAMPLES / "roman/roman/numerals.lob")
        assert results, "expected at least one ~example claim"
        # roman/numerals#example#2 is a deliberate failure in the file
        failures = [
            r for r in results
            if r.status != Status.PASS
            and r.address != "roman/numerals#example#2"
        ]
        assert failures == [], failures

    def test_roman_deliberate_failure(self):
        # The file contains a known-wrong claim to exercise the
        # runner's failure path.  to_roman(8) is 'VIII', not 'IIX'.
        results = self._run(EXAMPLES / "roman/roman/numerals.lob")
        bad = [r for r in results
               if r.address == "roman/numerals#example#2"]
        assert len(bad) == 1
        assert bad[0].status == Status.FAIL
        assert bad[0].left  == 'VIII'
        assert bad[0].right == 'IIX'


# ── Keep-dir: _examples.py contains assert statements ─────────

class TestKeepDirExamples:
    def test_examples_py_contains_check_call(self, tmp_path):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        module = from_tree(parse(src))
        run_examples(module, keep_dir=tmp_path)
        content = (tmp_path / "_examples.py").read_text(encoding="utf-8")
        assert "'f() == 1'" in content

    def test_examples_py_contains_module_code(self, tmp_path):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        module = from_tree(parse(src))
        run_examples(module, keep_dir=tmp_path)
        content = (tmp_path / "_examples.py").read_text(encoding="utf-8")
        assert "def f()" in content

    def test_examples_py_address_in_check_call(self, tmp_path):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        module = from_tree(parse(src))
        run_examples(module, keep_dir=tmp_path)
        content = (tmp_path / "_examples.py").read_text(encoding="utf-8")
        assert "'t#example#1'" in content

    def test_examples_py_subheading_address(self, tmp_path):
        src = "#T\n##S\n    def f(): return 1\n~example\n    f() == 1\n"
        module = from_tree(parse(src))
        run_examples(module, keep_dir=tmp_path)
        content = (tmp_path / "_examples.py").read_text(encoding="utf-8")
        assert "'t#S#example#1'" in content

    def test_examples_py_is_executable(self, tmp_path):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        module = from_tree(parse(src))
        run_examples(module, keep_dir=tmp_path)
        kept = (tmp_path / "_examples.py").read_text(encoding="utf-8")
        exec(compile(kept, "_examples.py", "exec"), {})

    def test_no_keep_dir_no_file_written(self, tmp_path):
        src = "#T\n    def f(): return 1\n~example\n    f() == 1\n"
        module = from_tree(parse(src))
        run_examples(module, keep_dir=None)
        assert not list(tmp_path.iterdir())


# ── build_examples_harness unit tests ──────────────────────────

class TestBuildExamplesHarness:
    def test_no_assertions_no_check_calls(self):
        result = build_examples_harness("x = 1", [])
        assert "x = 1" in result
        # _notlob_check's own def is always present; only a *call* to
        # it (recognisable by the leading string-literal address arg)
        # should be absent when there are no assertions.
        assert "_notlob_check('" not in result

    def test_single_example(self):
        result = build_examples_harness(
            "def f(): return 1", [Submitted("t#example#1", "f() == 1", 1)],
        )
        assert "_notlob_check('t#example#1', 1, 'f() == 1')" in result

    def test_multiple_assertions_multiple_check_calls(self):
        result = build_examples_harness(
            "def f(): return 1",
            [
                Submitted("t#example#1", "f() == 1", 1),
                Submitted("t#example#2", "f() == 1", 2),
            ],
        )
        assert "_notlob_check('t#example#1', 1, 'f() == 1')" in result
        assert "_notlob_check('t#example#2', 2, 'f() == 1')" in result

    def test_harness_is_syntactically_valid(self):
        result = build_examples_harness(
            "def f(): return 1", [Submitted("t#example#1", "f() == 1", 1)],
        )
        compile(result, "_examples.py", "exec")  # must not raise

    def test_pytest_helpers_bound_after_module_code(self):
        result = build_examples_harness("x = 1", [])
        assert "approx" in result and "raises" in result
        assert result.index("x = 1") < result.index("approx")

    def test_site_packages_fallback_precedes_the_pytest_import(self):
        result = build_examples_harness("x = 1", [], "/some/site-packages")
        assert "/some/site-packages" in result
        assert result.index("/some/site-packages") < result.index(
            "import pytest")


# ── Claims in an #Appendix ────────────────────────────────────

class TestClaimsInAnAppendix:
    SRC = (
        "#T\n"                          # 1
        "\n"                            # 2
        "    def f():\n"                # 3
        "        return 1\n"            # 4
        "\n"                            # 5
        "---\n"                         # 6
        "\n"                            # 7
        "#Appendix Notes\n"             # 8
        "\n"                            # 9
        "~example\n"                    # 10
        "    f() == 1\n"                # 11
        "    f() == 2\n"                # 12
    )

    def test_an_example_written_there_runs_at_its_own_address(self):
        results = ran(self.SRC)
        assert [(r.address, r.status, r.source_line) for r in results] == [
            ("t#Notes#example#1", Status.PASS, 11),
            ("t#Notes#example#1", Status.FAIL, 12),
        ]
