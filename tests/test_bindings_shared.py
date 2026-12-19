"""Tests for shared binding utilities in notlob.bindings."""

from notlob.bindings import (
    ClaimResult, Status, Submitted, assemble_section, collect_blocks,
    iter_assertions, parse_source_map, reconcile, stop_reason,
)
from notlob.model import CodeBlock, Claim, ProseBlock


# ── collect_blocks ───────────────────────────────────────────

class TestCollectBlocks:
    def test_extracts_code_blocks(self):
        body = [
            CodeBlock(lines=["    x = 1"]),
            CodeBlock(lines=["    y = 2"]),
        ]
        result = collect_blocks(body)
        assert result == ["x = 1", "y = 2"]

    def test_skips_non_code(self):
        body = [
            ProseBlock(spans=["some prose"]),
            CodeBlock(lines=["    x = 1"]),
            Claim(kind="example", lines=["    x == 1"]),
        ]
        result = collect_blocks(body)
        assert result == ["x = 1"]

    def test_skips_empty_blocks(self):
        body = [CodeBlock(lines=["    ", ""])]
        assert collect_blocks(body) == []

    def test_empty_body(self):
        assert collect_blocks([]) == []

    def test_dedents(self):
        body = [CodeBlock(lines=["    def f():", "        return 1"])]
        result = collect_blocks(body)
        assert "def f():" in result[0]
        assert "    return 1" in result[0]


# ── assemble_section ────────────────────────────────────────

class TestAssembleSection:
    def test_single_block(self):
        result = assemble_section("# mod", ["x = 1"])
        assert result == "# mod\nx = 1"

    def test_multiple_blocks(self):
        result = assemble_section("-- mod", ["x = 1", "y = 2"])
        assert result == "-- mod\nx = 1\n\ny = 2"

    def test_comment_prefix_preserved(self):
        result = assemble_section("// addr", ["code"])
        assert result.startswith("// addr\n")


# ── iter_assertions ──────────────────────────────────────────

class TestIterAssertions:
    def test_simple_mode_yields_per_line(self):
        lines = ["    a == 1", "", "    b == 2"]
        result = list(iter_assertions(lines))
        assert result == [("a == 1", 0), ("b == 2", 2)]

    def test_simple_mode_skips_blanks(self):
        result = list(iter_assertions(["", "  ", "    x"]))
        assert result == [("x", 2)]

    def test_simple_mode_empty(self):
        assert list(iter_assertions([])) == []

    def test_multiline_mode_joins(self):
        def always_complete(text):
            return True
        lines = ["    a", "    b"]
        result = list(iter_assertions(lines, is_complete=always_complete))
        assert [e for e, _ in result] == ["a", "b"]

    def test_multiline_mode_buffers_incomplete(self):
        calls = []
        def complete_on_close(text):
            calls.append(text)
            return text.count("(") == text.count(")")
        lines = ["    f(", "      1)", "    g()"]
        result = list(iter_assertions(lines, is_complete=complete_on_close))
        assert len(result) == 2
        assert result[0] == ("f(\n1)", 0)
        assert result[1] == ("g()", 2)

    def test_multiline_mode_yields_incomplete_at_end(self):
        def never_complete(text):
            return False
        lines = ["    orphan"]
        result = list(iter_assertions(lines, is_complete=never_complete))
        assert result == [("orphan", 0)]


# ── parse_source_map ─────────────────────────────────────────

class TestParseSourceMap:
    def test_python_comments(self):
        src = "import os\n\n# my/mod\nx = 1\ny = 2\n"
        m = parse_source_map(src, comment_prefix="#")
        assert m[4] == "my/mod"
        assert m[5] == "my/mod"
        assert m[1] == "my/mod"

    def test_haskell_comments(self):
        src = "module F where\n\n-- my/mod\nx = 1\n"
        m = parse_source_map(src, comment_prefix="--")
        assert m[4] == "my/mod"
        assert m[1] == "my/mod"


# ── reconcile ────────────────────────────────────────────────

EXPECTED = [
    Submitted("t#Tests#test#1", "1 == 1", 5),
    Submitted("t#Tests#test#2", "2 == 2", 6),
    Submitted("t#Tests#test#3", "3 == 3", 7),
    Submitted("t#Tests#test#4", "4 == 4", 8),
]


def passed(n: int) -> list[ClaimResult]:
    """The results of the first *n* of EXPECTED, all passing."""
    return [ClaimResult(c.address, c.line, Status.PASS,
                        source_line=c.source_line)
            for c in EXPECTED[:n]]


def statuses(results):
    return [r.status for r in results]


class TestStopReason:
    def test_a_signal_is_named(self):
        assert stop_reason("", -15) == "killed by signal SIGTERM"

    def test_a_signal_with_no_name_gives_its_number(self):
        assert stop_reason("", -250) == "killed by signal 250"

    def test_an_exit_code(self):
        assert stop_reason("", 3) == "exited with code 3"

    def test_the_childs_own_words_follow_the_status(self):
        assert stop_reason("Traceback\nboom\n", 1) == (
            "exited with code 1\nTraceback\nboom")

    def test_stderr_noise_does_not_hide_a_signal(self):
        assert stop_reason("UserWarning: x", -9).startswith(
            "killed by signal")


class TestReconcile:
    """The results a harness gave, set against the claims it was given:
    every claim ends up with a result, and a harness that did not exit
    cleanly is never a pass."""

    def test_a_complete_clean_run_adds_nothing(self):
        got = reconcile(passed(4), EXPECTED, "", 0, None)
        assert got == passed(4)

    def test_a_clean_cut_gives_each_unreported_claim_an_error(self):
        got = reconcile(passed(2), EXPECTED, "", -9, None)
        assert statuses(got) == [Status.PASS] * 2 + [Status.ERROR] * 2
        for r, claim in zip(got[2:], EXPECTED[2:]):
            assert r.address == claim.address
            assert r.line == claim.line
            assert r.source_line == claim.source_line
            assert str(r.error).startswith(
                "not run: the harness stopped after t#Tests#test#2, "
                "line 6")
            assert "killed by signal" in str(r.error)

    def test_the_running_claim_carries_the_reason_in_full(self):
        got = reconcile(
            passed(1), EXPECTED, "Traceback\nSystemExit: 0", 1, None,
            running=True,
        )
        assert statuses(got) == [Status.PASS] + [Status.ERROR] * 3
        assert got[1].line == "2 == 2"
        assert "SystemExit: 0" in str(got[1].error)
        assert "Traceback" in str(got[1].error)

    def test_claims_after_the_running_one_name_it(self):
        got = reconcile(
            passed(1), EXPECTED, "Traceback\nSystemExit: 0", 1, None,
            running=True,
        )
        for r in got[2:]:
            assert str(r.error).startswith(
                "not run: the harness stopped at t#Tests#test#2, line 6")
            assert "SystemExit: 0" in str(r.error)

    def test_the_first_claim_can_be_the_one_running(self):
        got = reconcile([], EXPECTED, "", 1, None, running=True)
        assert statuses(got) == [Status.ERROR] * 4
        assert "not run" not in str(got[0].error)
        assert "not run" in str(got[1].error)

    def test_nonzero_exit_after_every_claim_is_one_more_error(self):
        got = reconcile(passed(4), EXPECTED, "boom\n", 3, None)
        assert statuses(got) == [Status.PASS] * 4 + [Status.ERROR]
        extra = got[-1]
        assert extra.address == "t#Tests#test#4"
        assert extra.line == "<harness>"
        assert "every claim" in str(extra.error)
        assert "exited with code 3" in str(extra.error)
        assert "boom" in str(extra.error)

    def test_a_claim_running_when_it_stopped_is_the_only_error_for_it(self):
        # The last claim is the one that was running: its error already
        # says why, so the exit code is not reported a second time.
        got = reconcile(passed(3), EXPECTED, "boom", 1, None, running=True)
        assert statuses(got) == [Status.PASS] * 3 + [Status.ERROR]

    def test_a_missing_source_line_is_left_out_of_the_message(self):
        expected = [Submitted(c.address, c.line, None) for c in EXPECTED]
        results = [ClaimResult(expected[0].address, expected[0].line,
                               Status.PASS)]
        got = reconcile(results, expected, "", -9, None)
        assert "line" not in str(got[1].error)

    def test_the_file_path_is_carried(self):
        got = reconcile(passed(1), EXPECTED, "", -9, "m.lob")
        assert {r.file_path for r in got[1:]} == {"m.lob"}

    def test_the_results_given_are_not_changed(self):
        given = passed(2)
        reconcile(given, EXPECTED, "", -9, None)
        assert given == passed(2)

    def test_nothing_expected_is_nothing_reported(self):
        assert reconcile([], [], "", 0, None) == []

    def test_default_is_hash(self):
        src = "# addr\nx = 1\n"
        m = parse_source_map(src)
        assert m[2] == "addr"

    def test_empty_source(self):
        assert parse_source_map("") == {}

    def test_multiple_sections(self):
        src = "# a\nx = 1\n\n# b\ny = 2\n"
        m = parse_source_map(src)
        assert m[2] == "a"
        assert m[5] == "b"
