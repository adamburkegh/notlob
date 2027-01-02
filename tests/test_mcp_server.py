"""The MCP server is a thin layer over the commands.

No tool lists an argument its command does not take; the commands'
options are read from the parser in ``cli.py``. What the server answers
over the protocol is in ``tests/functional/test_mcp_server_protocol.py``.
"""

from __future__ import annotations

import argparse
import sys

import pytest

import notlob.cli
from notlob.mcp_server import TOOLS

#: A tool's argument, where the command calls it something else: the
#: command's file is a positional.
_ARGUMENT_OF_COMMAND = {"path": "file"}


class TestStderrOnASuccessIsCarriedNotAnError:
    def _with(self, monkeypatch, run):
        from notlob import mcp_server
        tool = mcp_server._BY_NAME["notlob_check"]
        monkeypatch.setitem(
            mcp_server._BY_NAME, tool.name, tool._replace(run=run))
        return mcp_server._dispatch("notlob_check", {})

    def test_a_warning_beside_the_answer(self, monkeypatch):
        def run(**_):
            print("answer")
            print("WARN  <check>  careful", file=sys.stderr)
            return 0
        result = self._with(monkeypatch, run)
        assert result == {
            "content": [{"type": "text", "text": "answer"},
                        {"type": "text", "text": "WARN  <check>  careful"}],
            "isError": False,
        }

    def test_only_a_reason_is_the_only_block(self, monkeypatch):
        def run(**_):
            print("ERROR  <check>  no", file=sys.stderr)
            return 1
        result = self._with(monkeypatch, run)
        assert result["content"] == [
            {"type": "text", "text": "ERROR  <check>  no"}]
        assert result["isError"] is True


# ── Every tool is held to its command's options ──────────────

def _parser() -> argparse.ArgumentParser:
    """The parser ``main`` builds in ``cli.py``, taken as it is about to
    parse, so that what is tested is what a person types against."""

    class Taken(Exception):
        pass

    def take(self, *args, **kwargs):
        raise Taken(self)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(argparse.ArgumentParser, "parse_args", take)
        patch.setattr(sys, "argv", ["notlob"])
        with pytest.raises(Taken) as taken:
            notlob.cli.main()
    return taken.value.args[0]


def _subcommands(parser: argparse.ArgumentParser) -> dict:
    action = next(a for a in parser._actions
                  if isinstance(a, argparse._SubParsersAction))
    return action.choices


def _command_parser(command: tuple[str, ...]) -> argparse.ArgumentParser:
    found = _parser()
    for word in command:
        found = _subcommands(found)[word]
    return found


def _command_of(tool: str) -> tuple[str, ...]:
    """The command line a tool is named for: ``notlob_query_cited_by`` is
    ``query cited-by``."""
    name = tool.removeprefix("notlob_")
    if name.startswith("query_"):
        return ("query", name.removeprefix("query_").replace("_", "-"))
    return (name,)


def _options(parser: argparse.ArgumentParser) -> dict[str, argparse.Action]:
    """What a command takes, by the name a tool gives it: its positionals,
    and its options without the dashes."""
    options = {}
    for action in parser._actions:
        if isinstance(action, argparse._HelpAction):
            continue
        if action.option_strings:
            name = max(action.option_strings, key=len).removeprefix("--")
        else:
            name = action.dest
        options[name] = action
    return options


def _names() -> list[str]:
    return [t["name"] for t in TOOLS]


class TestEveryToolIsHeldToItsCommand:
    @pytest.mark.parametrize("tool", _names())
    def test_the_command_exists(self, tool):
        assert _command_parser(_command_of(tool)) is not None

    @pytest.mark.parametrize("tool", _names())
    def test_it_lists_only_arguments_the_command_takes(self, tool):
        schema = next(t for t in TOOLS if t["name"] == tool)["inputSchema"]
        taken = _options(_command_parser(_command_of(tool)))
        for name in schema["properties"]:
            assert _ARGUMENT_OF_COMMAND.get(name, name) in taken, name

    @pytest.mark.parametrize("tool", _names())
    def test_it_requires_what_the_command_requires(self, tool):
        schema = next(t for t in TOOLS if t["name"] == tool)["inputSchema"]
        taken = _options(_command_parser(_command_of(tool)))
        required = {name for name, action in taken.items()
                    if not action.option_strings and action.nargs is None}
        asked = {_ARGUMENT_OF_COMMAND.get(n, n)
                 for n in schema.get("required", [])}
        assert asked == required

    @pytest.mark.parametrize("tool", _names())
    def test_it_offers_the_choices_the_command_has(self, tool):
        schema = next(t for t in TOOLS if t["name"] == tool)["inputSchema"]
        taken = _options(_command_parser(_command_of(tool)))
        for name, prop in schema["properties"].items():
            action = taken[_ARGUMENT_OF_COMMAND.get(name, name)]
            choices = prop.get("enum") or prop.get("items", {}).get("enum")
            if action.choices is not None and choices is not None:
                assert list(choices) == list(action.choices), name

    @pytest.mark.parametrize("tool", _names())
    def test_it_takes_a_format_if_the_command_does(self, tool):
        schema = next(t for t in TOOLS if t["name"] == tool)["inputSchema"]
        taken = _options(_command_parser(_command_of(tool)))
        assert ("format" in taken) == ("format" in schema["properties"])
        if "format" in taken:
            assert (schema["properties"]["format"]["enum"]
                    == list(taken["format"].choices))

    def test_graph_keeps_its_level(self):
        schema = next(t for t in TOOLS
                      if t["name"] == "notlob_graph")["inputSchema"]
        assert "level" in schema["properties"]


class TestEveryQueryButResolveIsATool:
    def test_each_has_one(self):
        queries = set(_subcommands(_command_parser(("query",))))
        offered = {_command_of(t)[1] for t in _names()
                   if _command_of(t)[0] == "query"}
        assert queries - {"resolve"} == offered

    def test_resolve_is_not_offered(self):
        assert "notlob_query_resolve" not in _names()

    def test_the_names_are_unique(self):
        assert len(set(_names())) == len(_names())


# ── What a description says ──────────────────────────────────

class TestDescriptionsSayWhatComesBack:
    @pytest.mark.parametrize("tool", _names())
    def test_it_says_text_and_json(self, tool):
        description = next(
            t for t in TOOLS if t["name"] == tool)["description"].lower()
        assert "text" in description
        assert "json" in description

    @pytest.mark.parametrize("tool", _names())
    def test_it_does_not_promise_what_it_no_longer_does(self, tool):
        description = next(
            t for t in TOOLS if t["name"] == tool)["description"].lower()
        assert "structured results" not in description
        assert not description.startswith("export")

    def test_graph_says_outline_is_the_default(self):
        description = next(
            t for t in TOOLS if t["name"] == "notlob_graph")["description"]
        words = " ".join(description.split())
        assert "outline" in words and "default" in words
        for reference in ("uses", "cites", "imports"):
            assert reference in words
        assert "index" in words

    def test_the_nodes_come_one_a_line(self):
        description = next(
            t for t in TOOLS
            if t["name"] == "notlob_query_callers")["description"]
        assert "line" in description
