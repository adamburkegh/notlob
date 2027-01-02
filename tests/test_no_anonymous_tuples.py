"""No new anonymous tuple types in notlob's code.

A fixed-length tuple type, such as ``tuple[str, int]``, carries a concept
without its name; a frozen dataclass names it. ``tuple[X, ...]`` is a
sequence and is fine.

A new one: draft the data structure that names it, and flag the draft
in the conversation. One of the sites listed here, which predate the
rule: a design conversation, not a name found locally. Its concept
likely runs beyond the one function, and naming it needs that theory.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "notlob"

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

#: ``path::scope`` for each site that predates the rule. Each comes off
#: by a design conversation, not in passing.
KNOWN: frozenset[str] = frozenset({
    "notlob/bindings/__init__.py::iter_assertions",
    "notlob/bindings/__init__.py::run_bodies",
    "notlob/bindings/haskell/assemble.py::_assemble_body",
    "notlob/bindings/haskell/assemble.py::_merge_modules",
    "notlob/bindings/haskell/runner.py::_run_harness",
    "notlob/bindings/python/runner.py::_run_harness",
    "notlob/bindings/typescript/runner.py::_claim_calls",
    "notlob/bindings/typescript/runner.py::_iter_assertions",
    "notlob/bindings/typescript/runner.py::_property_calls",
    "notlob/bindings/typescript/runner.py::_run_harness",
    "notlob/bindings/typescript/tokenizer.py::find_split",
    "notlob/bindings/typescript/typecheck.py::_prepend_deps",
    "notlob/check.py::check_conventions",
    "notlob/check.py::check_titles",
    "notlob/check.py::check_typos",
    "notlob/check.py::run_checks",
    "notlob/commands.py::_answer",
    "notlob/commands.py::_binding_docs",
    "notlob/commands.py::_columns",
    "notlob/commands.py::_require_root",
    "notlob/commands.py::_scaffold_files",
    "notlob/commands.py::_test_module",
    "notlob/commands.py::cmd_docs",
    "notlob/graph.py::_claim_identity",
    "notlob/mcp_server.py::<module>",
    "notlob/mcp_server.py::_capture",
    "notlob/parser.py::load_file",
    "notlob/project.py::build_package",
    "notlob/project.py::parse_project",
    "notlob/util/gen_grammar_latex.py::<module>",
    "notlob/util/gen_grammar_latex.py::parse_grammar",
    "notlob/util/gen_grammar_latex.py::render_bnf_block",
    "notlob/util/gen_listings_lang.py::extract_keywords",
    "notlob/util/gen_listings_lang.py::extract_markers",
    "notlob/util/gen_listings_lang.py::render_listings_language",
    "notlob/view.py::_references",
    "notlob/view.py::view",
    "notlob/writers.py::_file_lines",
    "notlob/writers.py::_laid_out",
})


def _is_tuple(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in {"tuple", "Tuple"}
    return isinstance(node, ast.Attribute) and node.attr == "Tuple"


def _is_anonymous(node: ast.Subscript) -> bool:
    """Whether a ``tuple[...]`` is a fixed-length one: anything but
    ``tuple[X, ...]`` and ``tuple[()]``."""
    held = node.slice
    if not isinstance(held, ast.Tuple):
        return True
    if not held.elts:
        return False
    return not (len(held.elts) == 2
                and isinstance(held.elts[1], ast.Constant)
                and held.elts[1].value is Ellipsis)


def sites(source: str, where: str) -> set[str]:
    """``where::scope`` for each function, class or module of *source*
    that writes an anonymous tuple type."""
    found: set[str] = set()

    def visit(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = scope
            if isinstance(child, _SCOPES):
                inner = f"{scope}.{child.name}" if scope else child.name
            elif (isinstance(child, ast.Subscript)
                    and _is_tuple(child.value) and _is_anonymous(child)):
                found.add(f"{where}::{scope or '<module>'}")
            visit(child, inner)

    visit(ast.parse(source), "")
    return found


def _package_sites() -> set[str]:
    found: set[str] = set()
    for path in sorted(PACKAGE.rglob("*.py")):
        where = path.relative_to(PACKAGE.parent).as_posix()
        found |= sites(path.read_text(encoding="utf-8"), where)
    return found


def test_no_new_anonymous_tuple_type():
    new = sorted(_package_sites() - KNOWN)
    assert not new, (
        "a new tuple type with no name: draft a data structure (a "
        "frozen dataclass) that names its concept, and flag the draft "
        "in the conversation\n" + "\n".join(new))


def test_a_site_that_is_fixed_comes_off_the_list():
    fixed = sorted(KNOWN - _package_sites())
    assert not fixed, "fixed, so off the list:\n" + "\n".join(fixed)


class TestSites:
    def test_a_return_type(self):
        assert sites("def f() -> tuple[str, int]: ...", "m.py") == {
            "m.py::f"}

    def test_a_dict_key_in_a_method(self):
        src = "class C:\n    def m(self):\n" \
              "        seen: dict[tuple[str, str], int] = {}\n"
        assert sites(src, "m.py") == {"m.py::C.m"}

    def test_a_type_alias_at_module_level(self):
        src = "F = Callable[[str], list[Tuple[str, int]]]"
        assert sites(src, "m.py") == {"m.py::<module>"}

    def test_a_sequence_is_not_one(self):
        assert sites("def f() -> tuple[str, ...]: ...", "m.py") == set()

    def test_the_empty_tuple_is_not_one(self):
        assert sites("def f() -> tuple[()]: ...", "m.py") == set()

    def test_a_named_type_is_not_one(self):
        assert sites("def f() -> NameUse: ...", "m.py") == set()
