"""The MCP server answers over the protocol as its commands do.

A tool answers as its command does: the same defaults, so ``test``,
``check`` and ``graph`` answer in text unless asked, and the same
``format`` choices. These run the server as a subprocess, over the
protocol, as a client does, beside the command it stands for.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
from functools import cache
from pathlib import Path

import pytest

import notlob
from paths import EXAMPLES, ROOT

RETAIL = EXAMPLES / "retail"
GUTENBERG = EXAMPLES / "gutenberg"

DISCOUNTS = "pricing/discounts"
HAMLET = "gutenberg/hamlet"
CORPUS = "gutenberg/corpus"


@cache
def _notlob(directory: Path, *args: str, stdin: str = "") -> tuple[
        int, str, str]:
    """``(exit code, stdout, stderr)`` of ``notlob -C directory *args``
    from the repository root."""
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    proc = subprocess.run(
        [sys.executable, "-m", "notlob.cli", "-C", str(directory), *args],
        cwd=ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", input=stdin)
    return proc.returncode, proc.stdout, proc.stderr


def _request(method: str, **params) -> str:
    return json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
    }) + "\n"


def _serve(directory: Path, tool: str, **arguments) -> tuple[
        list[str], bool, str]:
    """The text blocks and the error flag a client gets from *tool*, over
    the protocol from the server started in *directory*, and what the
    server itself wrote to stderr."""
    code, out, err = _notlob(
        directory, "mcp",
        stdin=_request("tools/call", name=tool, arguments=arguments))
    assert code == 0, err
    result = json.loads(out)["result"]
    assert {c["type"] for c in result["content"]} == {"text"}
    return [c["text"] for c in result["content"]], result["isError"], err


def _blocks(directory: Path, tool: str, **arguments) -> tuple[
        list[str], bool]:
    """Every text block a client gets from *tool*, and the error flag."""
    blocks, failed, _ = _serve(directory, tool, **arguments)
    return blocks, failed


def _call(directory: Path, tool: str, **arguments) -> tuple[str, bool]:
    """The text and the error flag a client gets from *tool*, when it
    answers in one block."""
    blocks, failed = _blocks(directory, tool, **arguments)
    assert len(blocks) == 1, blocks
    return blocks[0], failed


def _command(directory: Path, *args: str) -> tuple[str, bool]:
    """What the command prints, less its final newline as the server
    gives it, and whether it failed."""
    code, out, _ = _notlob(directory, *args)
    return out.rstrip(), code != 0


#: (tool, its arguments, the command line it stands for, the project):
#: each tool, over an example where it has something to say.
CASES = [
    ("notlob_test", {}, ["test"], RETAIL),
    ("notlob_test", {"path": "pricing/discounts.lob"},
     ["test", "pricing/discounts.lob"], RETAIL),
    ("notlob_test", {"only": ["examples", "props"]},
     ["test", "--only", "examples", "props"], RETAIL),
    ("notlob_check", {}, ["check"], RETAIL),
    ("notlob_check", {"only": ["imports"]},
     ["check", "--only", "imports"], GUTENBERG),
    ("notlob_graph", {}, ["graph"], RETAIL),
    ("notlob_graph", {"level": "index"},
     ["graph", "--level", "index"], GUTENBERG),
    ("notlob_graph", {"level": "block"},
     ["graph", "--level", "block"], RETAIL),
    ("notlob_graph", {"level": 3}, ["graph", "--level", "3"], RETAIL),
    ("notlob_graph", {"level": 4}, ["graph", "--level", "4"], RETAIL),
    ("notlob_query_search", {"pattern": "apply_*"},
     ["query", "search", "apply_*"], RETAIL),
    ("notlob_query_search", {"pattern": "load", "kind": "SYMBOL"},
     ["query", "search", "load", "--kind", "SYMBOL"], GUTENBERG),
    ("notlob_query_content", {"address": f"{DISCOUNTS}#apply_discount"},
     ["query", "content", f"{DISCOUNTS}#apply_discount"], RETAIL),
    ("notlob_query_children", {"address": f"{DISCOUNTS}#Stacking Discounts"},
     ["query", "children", f"{DISCOUNTS}#Stacking Discounts"], RETAIL),
    ("notlob_query_children",
     {"address": f"{DISCOUNTS}#Stacking Discounts", "kind": "USES"},
     ["query", "children", f"{DISCOUNTS}#Stacking Discounts",
      "--kind", "USES"], RETAIL),
    ("notlob_query_imports", {"address": HAMLET},
     ["query", "imports", HAMLET], GUTENBERG),
    ("notlob_query_imported_by", {"address": CORPUS},
     ["query", "imported-by", CORPUS], GUTENBERG),
    ("notlob_query_callers", {"address": f"{DISCOUNTS}#apply_discount"},
     ["query", "callers", f"{DISCOUNTS}#apply_discount"], RETAIL),
    ("notlob_query_callees", {"address": f"{HAMLET}#report"},
     ["query", "callees", f"{HAMLET}#report"], GUTENBERG),
    ("notlob_query_cites", {"address": DISCOUNTS},
     ["query", "cites", DISCOUNTS], RETAIL),
    ("notlob_query_cited_by", {"address": f"{DISCOUNTS}#Stacking Discounts"},
     ["query", "cited-by", f"{DISCOUNTS}#Stacking Discounts"], RETAIL),
]


def _id(case) -> str:
    tool, arguments, _, project = case
    return f"{project.name}-{tool}-{'-'.join(map(str, arguments.values()))}"


# ── A tool answers as its command does ───────────────────────

@pytest.mark.parametrize("case", CASES, ids=_id)
class TestAnswersAsTheCommandDoes:
    def test_by_default_in_text(self, case):
        tool, arguments, argv, project = case
        assert _call(project, tool, **arguments) == _command(project, *argv)

    def test_with_format_json_in_json(self, case):
        tool, arguments, argv, project = case
        got = _call(project, tool, **arguments, format="json")
        assert got == _command(project, *argv, "--format", "json")
        json.loads(got[0])


def _said(fn, *args, **kwargs) -> str:
    """What the command function *fn* writes to stderr, run from the
    retail project, less its final newline."""
    errors = io.StringIO()
    here = os.getcwd()
    os.chdir(RETAIL)
    try:
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(errors):
            fn(*args, **kwargs)
    finally:
        os.chdir(here)
    return errors.getvalue().rstrip()


NO_SUCH = f"{DISCOUNTS}#no_such"


class TestAToolLosesNothingItsCommandSays:
    def test_an_unknown_address_gives_the_reason(self):
        reason = _notlob(RETAIL, "query", "callers", NO_SUCH)[2].rstrip()
        assert reason.startswith("ERROR  <query>  ")
        assert _blocks(RETAIL, "notlob_query_callers", address=NO_SUCH) == (
            [reason], True)

    def test_in_json_the_answer_is_still_null_and_the_reason_beside(self):
        reason = _notlob(
            RETAIL, "query", "callers", NO_SUCH, "--format", "json")[
            2].rstrip()
        blocks, failed = _blocks(
            RETAIL, "notlob_query_callers", address=NO_SUCH, format="json")
        assert (blocks, failed) == (["null", reason], True)
        assert json.loads(blocks[0]) is None

    def test_the_reason_is_not_left_on_the_servers_stderr(self):
        _, _, err = _serve(RETAIL, "notlob_query_callers", address=NO_SUCH)
        assert err == ""

    def test_an_unknown_level_says_so(self):
        from notlob.commands import cmd_graph
        reason = _said(cmd_graph, level="bogus")
        assert reason.startswith("ERROR  <graph>  ")
        assert _blocks(RETAIL, "notlob_graph", level="bogus") == (
            [reason], True)

    def test_an_unknown_kind_says_so(self):
        from notlob.commands import cmd_query_search
        reason = _said(cmd_query_search, "x", "BOGUS")
        assert "BOGUS" in reason
        assert _blocks(
            RETAIL, "notlob_query_search", pattern="x", kind="BOGUS") == (
            [reason], True)

    def test_a_missing_file_is_stdout_then_the_reason(self):
        _, out, _ = _notlob(RETAIL, "test", "no/such.lob")
        blocks, failed = _blocks(
            RETAIL, "notlob_test", path="no/such.lob")
        assert failed
        assert len(blocks) == 2
        assert blocks[0] == out.rstrip() == "\n0 passed, 1 failed"
        assert blocks[1].startswith("ERROR  <parse>  ")
        assert "such.lob" in blocks[1]

    def test_an_empty_answer_is_one_empty_block(self):
        assert _blocks(
            GUTENBERG, "notlob_query_cited_by",
            address=f"{CORPUS}#Word Frequencies") == ([""], False)


class TestTheFirstLineKeepsItsColumns:
    def test_a_blank_sigil_column_is_kept(self):
        """The first row of this answer has no sigil: its address starts
        after the blank column, as the command prints it."""
        text, _ = _call(RETAIL, "notlob_query_search", pattern="*")
        first = text.splitlines()[0]
        assert first.startswith(" ")
        assert text == _command(RETAIL, "query", "search", "*")[0]
        assert first == _notlob(
            RETAIL, "query", "search", "*")[1].splitlines()[0]


class TestTheDefaultsAreTheCommandsOwn:
    @pytest.mark.parametrize("tool, argv", [
        ("notlob_test", ["test"]),
        ("notlob_check", ["check"]),
        ("notlob_graph", ["graph"]),
    ])
    def test_a_reader_is_not_given_json(self, tool, argv):
        text, _ = _call(RETAIL, tool)
        with pytest.raises(ValueError):
            json.loads(text)
        assert text == _command(RETAIL, *argv)[0]

    def test_graph_asks_for_turtle(self):
        got = _call(RETAIL, "notlob_graph", format="turtle")
        assert got == _command(RETAIL, "graph", "--format", "turtle")
        assert "@prefix" in got[0]


class TestTheToolsListedOverTheProtocol:
    @pytest.mark.parametrize("tool", [
        "notlob_query_callers", "notlob_query_callees",
        "notlob_query_cites", "notlob_query_cited_by",
    ])
    def test_the_new_queries_are_there(self, tool):
        code, out, _ = _notlob(RETAIL, "mcp", stdin=_request("tools/list"))
        assert code == 0
        listed = [t["name"] for t in json.loads(out)["result"]["tools"]]
        assert tool in listed


# ── The server is notlob's ───────────────────────────────────

class TestTheServerVersion:
    def test_it_is_notlobs(self):
        code, out, _ = _notlob(RETAIL, "mcp", stdin=_request("initialize"))
        assert code == 0
        info = json.loads(out)["result"]["serverInfo"]
        assert info == {"name": "notlob", "version": notlob.__version__}
