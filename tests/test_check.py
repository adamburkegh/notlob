"""Tests for notlob.check — semantic consistency checker."""

from __future__ import annotations

import inspect

from hypothesis import given
from hypothesis import strategies as st

from notlob.graph import Edge, EdgeKind, NameGraph, Node, NodeKind
from notlob.check import (
    Finding, run_checks, has_errors,
    check_ambiguity, check_imports, check_typos, check_conventions,
    check_titles, check_references, check_style, check_quantifier,
    _levenshtein,
)
from notlob import from_tree, parse
from notlob.project import build_package
from notlob.bindings.python import kit as python_kit
from notlob.bindings.python.symbols import extract_symbols, extract_calls


def _sym(module: str, name: str) -> tuple[Node, Edge]:
    """Create a SYMBOL node and the CONTAINS edge from its module."""
    addr = f"{module}#{name}"
    node = Node(address=addr, kind=NodeKind.SYMBOL, name=name)
    edge = Edge(source=module, target=addr, kind=EdgeKind.CONTAINS)
    return node, edge


def _mod(address: str, name: str) -> Node:
    return Node(address=address, kind=NodeKind.MODULE, name=name)


def _sub(module: str, name: str) -> Node:
    return Node(
        address=f"{module}#{name}",
        kind=NodeKind.SUBHEADING,
        name=name,
    )


# ── _levenshtein ─────────────────────────────────────────────

class TestLevenshtein:
    def test_identical(self):
        assert _levenshtein("abc", "abc") == 0

    def test_empty(self):
        assert _levenshtein("", "abc") == 3
        assert _levenshtein("abc", "") == 3

    def test_both_empty(self):
        assert _levenshtein("", "") == 0

    def test_single_substitution(self):
        assert _levenshtein("kitten", "sitten") == 1

    def test_single_deletion(self):
        assert _levenshtein("abc", "ab") == 1

    def test_single_insertion(self):
        assert _levenshtein("ab", "abc") == 1

    def test_classic_example(self):
        assert _levenshtein("kitten", "sitting") == 3

    @given(st.text(max_size=30))
    def test_identity(self, s):
        assert _levenshtein(s, s) == 0

    @given(st.text(max_size=30), st.text(max_size=30))
    def test_symmetry(self, a, b):
        assert _levenshtein(a, b) == _levenshtein(b, a)

    @given(st.text(max_size=20), st.text(max_size=20), st.text(max_size=20))
    def test_triangle_inequality(self, a, b, c):
        assert _levenshtein(a, c) <= _levenshtein(a, b) + _levenshtein(b, c)

    @given(st.text(max_size=30), st.text(max_size=30))
    def test_upper_bound(self, a, b):
        assert _levenshtein(a, b) <= max(len(a), len(b))

    @given(st.text(min_size=1, max_size=30))
    def test_empty_vs_nonempty(self, s):
        assert _levenshtein("", s) == len(s)


# ── check_typos ──────────────────────────────────────────────

class TestCheckTypos:
    def test_near_duplicate_in_same_module(self):
        g = NameGraph()
        g.add_node(_mod("pricing/discounts", "Pricing Discounts"))
        n1, e1 = _sym("pricing/discounts", "calculate_discount")
        n2, e2 = _sym("pricing/discounts", "calcualte_discount")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        findings = check_typos(g)
        assert len(findings) == 1
        assert findings[0].check == "typos"
        assert "distance" in findings[0].message

    def test_distant_names_no_finding(self):
        g = NameGraph()
        g.add_node(_mod("m", "M"))
        n1, e1 = _sym("m", "apply_discount")
        n2, e2 = _sym("m", "total_price")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        assert check_typos(g) == []

    def test_short_names_ignored(self):
        g = NameGraph()
        g.add_node(_mod("m", "M"))
        n1, e1 = _sym("m", "foo")
        n2, e2 = _sym("m", "bar")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        assert check_typos(g) == []

    def test_sibling_modules(self):
        g = NameGraph()
        g.add_node(_mod("pricing/discounts", "Discounts"))
        g.add_node(_mod("pricing/margins", "Margins"))
        n1, e1 = _sym("pricing/discounts", "apply_rate")
        n2, e2 = _sym("pricing/margins", "apply_ratte")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        findings = check_typos(g)
        assert len(findings) == 1

    def test_identical_names_no_finding(self):
        g = NameGraph()
        g.add_node(_mod("a", "A"))
        g.add_node(_mod("b", "B"))
        n1, e1 = _sym("a", "apply_discount")
        n2, e2 = _sym("b", "apply_discount")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        assert check_typos(g) == []

    def test_empty_graph(self):
        assert check_typos(NameGraph()) == []


def _typos_among(*names: str) -> list[str]:
    g = NameGraph()
    g.add_node(_mod("m", "M"))
    for name in names:
        node, edge = _sym("m", name)
        g.add_node(node)
        g.add_edge(edge)
    return [f.message for f in check_typos(g)]


class TestANumberedSeriesIsNotATypo:
    def test_a_series(self):
        assert _typos_among("thing1", "thing2", "thing3") == []

    def test_one_without_a_number(self):
        assert _typos_among("thing", "thing2") == []

    def test_numbers_of_different_lengths(self):
        assert _typos_among("step_1", "step_10") == []

    def test_a_typo_in_what_comes_before_the_number_is(self):
        assert _typos_among("thing1", "thng2") == [
            "near-duplicate: thing1 / thng2 (distance 2)"]


# ── check_conventions ────────────────────────────────────────

class TestCheckConventions:
    def test_synonym_verbs_flagged(self):
        g = NameGraph()
        g.add_node(_mod("a", "A"))
        g.add_node(_mod("b", "B"))
        n1, e1 = _sym("a", "get_price")
        n2, e2 = _sym("b", "fetch_price")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        findings = check_conventions(g)
        assert len(findings) == 1
        assert "price" in findings[0].message

    def test_same_verb_no_finding(self):
        g = NameGraph()
        g.add_node(_mod("a", "A"))
        g.add_node(_mod("b", "B"))
        n1, e1 = _sym("a", "get_price")
        n2, e2 = _sym("b", "get_name")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        assert check_conventions(g) == []

    def test_non_synonym_verbs_no_finding(self):
        g = NameGraph()
        g.add_node(_mod("a", "A"))
        g.add_node(_mod("b", "B"))
        n1, e1 = _sym("a", "get_price")
        n2, e2 = _sym("b", "set_price")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        assert check_conventions(g) == []

    def test_single_word_names_skipped(self):
        g = NameGraph()
        g.add_node(_mod("m", "M"))
        n1, e1 = _sym("m", "discount")
        g.add_node(n1)
        g.add_edge(e1)
        assert check_conventions(g) == []

    def test_unknown_verb_skipped(self):
        g = NameGraph()
        g.add_node(_mod("a", "A"))
        g.add_node(_mod("b", "B"))
        n1, e1 = _sym("a", "run_task")
        n2, e2 = _sym("b", "start_task")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        assert check_conventions(g) == []

    def test_empty_graph(self):
        assert check_conventions(NameGraph()) == []


# ── check_titles ─────────────────────────────────────────────

class TestCheckTitles:
    def test_similar_titles_flagged(self):
        g = NameGraph()
        g.add_node(_mod("a", "Price Calculation"))
        g.add_node(_mod("b", "Calculation Price"))
        findings = check_titles(g)
        assert len(findings) == 1
        assert "similar" in findings[0].message

    def test_identical_titles_not_flagged(self):
        g = NameGraph()
        g.add_node(_mod("a", "Pricing"))
        g.add_node(_mod("b", "Pricing"))
        assert check_titles(g) == []

    def test_unrelated_titles_no_finding(self):
        g = NameGraph()
        g.add_node(_mod("a", "Price Calculation"))
        g.add_node(_mod("b", "Roman Numerals"))
        assert check_titles(g) == []

    def test_single_word_titles_skipped(self):
        g = NameGraph()
        g.add_node(_mod("a", "Pricing"))
        g.add_node(_mod("b", "Prices"))
        assert check_titles(g) == []

    def test_subheading_titles_checked(self):
        g = NameGraph()
        g.add_node(_mod("a", "Module A"))
        g.add_node(_sub("a", "Discount Rules"))
        g.add_node(_mod("b", "Module B"))
        g.add_node(_sub("b", "Rules Discount"))
        findings = check_titles(g)
        assert len(findings) == 1

    def test_empty_graph(self):
        assert check_titles(NameGraph()) == []


# ── run_checks ───────────────────────────────────────────────

class TestRunChecks:
    def _graph_with_typo(self):
        g = NameGraph()
        g.add_node(_mod("m", "M"))
        n1, e1 = _sym("m", "calculate_discount")
        n2, e2 = _sym("m", "calcualte_discount")
        g.add_node(n1)
        g.add_edge(e1)
        g.add_node(n2)
        g.add_edge(e2)
        return g

    def test_all_checks_run_by_default(self):
        g = self._graph_with_typo()
        findings, counts = run_checks(g)
        checks_run = {f.check for f in findings}
        assert "typos" in checks_run
        assert set(counts) == {
            "imports", "ambiguity", "typos", "conventions", "titles",
            "references", "style", "quantifier",
        }

    def test_filter_by_name(self):
        g = self._graph_with_typo()
        findings, counts = run_checks(g, enabled={"conventions"})
        assert all(f.check == "conventions" for f in findings)
        assert set(counts) == {"conventions"}

    def test_empty_graph_no_findings(self):
        findings, counts = run_checks(NameGraph())
        assert findings == []
        assert all(n == 0 for n in counts.values())

    def test_counts_include_zero_checks(self):
        g = NameGraph()
        g.add_node(_mod("m", "M"))
        _, counts = run_checks(g)
        assert counts["imports"] == 0
        assert counts["typos"] == 0
        assert counts["conventions"] == 0
        assert counts["titles"] == 0
        assert counts["references"] == 0


# ── check_references ─────────────────────────────────────────

class TestCheckReferences:
    def _graph(self, lob_src):
        """Build an enriched graph from a .lob source string."""
        from notlob.graph import build, enrich
        module = from_tree(parse(lob_src))
        graph = build(module)
        enrich(graph, module, extract_symbols)
        return graph

    def test_unreferenced_symbol_in_prose(self):
        g = self._graph(
            "#Test\n\n"
            "The NUMERALS table maps values.\n\n"
            "    NUMERALS = [(1000, 'M'), (900, 'CM')]\n"
        )
        findings = check_references(g)
        assert len(findings) == 1
        assert findings[0].check == "references"
        assert "NUMERALS" in findings[0].message

    def test_referenced_symbol_no_finding(self):
        g = self._graph(
            "#Test\n\n"
            "The #NUMERALS table maps values.\n\n"
            "    NUMERALS = [(1000, 'M'), (900, 'CM')]\n"
        )
        findings = check_references(g)
        assert findings == []

    def test_referenced_once_used_many_times(self):
        g = self._graph(
            "#Test\n\n"
            "The #NUMERALS table maps values.\n\n"
            "    NUMERALS = [(1000, 'M'), (900, 'CM')]\n\n"
            "We look up NUMERALS for encoding.\n"
            "Each entry in NUMERALS has a value.\n"
        )
        findings = check_references(g)
        assert findings == []

    def test_symbol_not_in_prose_no_finding(self):
        g = self._graph(
            "#Test\n\n"
            "This module handles roman numeral conversion.\n\n"
            "    NUMERALS = [(1000, 'M'), (900, 'CM')]\n"
        )
        findings = check_references(g)
        assert findings == []

    def test_lowercase_symbols_skipped(self):
        g = self._graph(
            "#Test\n\n"
            "We use apply_discount to calculate prices.\n\n"
            "    def apply_discount(rate, price):\n"
            "        return rate * price\n"
        )
        findings = check_references(g)
        assert findings == []

    def test_short_names_skipped(self):
        g = self._graph(
            "#Test\n\n"
            "Set Max to the value.\n\n"
            "    Max = 42\n"
        )
        findings = check_references(g)
        assert findings == []

    def test_empty_graph_returns_empty(self):
        assert check_references(NameGraph()) == []

    def test_substring_not_matched(self):
        g = self._graph(
            "#Test\n\n"
            "We use the Discounter class.\n\n"
            "    class Discount:\n"
            "        pass\n"
        )
        findings = check_references(g)
        assert findings == []

    def test_a_word_of_a_cited_heading_is_not_a_bare_mention(self):
        """`#Reading The Entries` is a reference, to a heading: the
        `Entries` in it is part of that, not a mention of the class."""
        g = self._graph(
            "#Test\n\n"
            "See #Reading The Entries for how they are read.\n\n"
            "    class Entries:\n"
            "        pass\n\n"
            "##Reading The Entries\n\n"
            "Nothing else here.\n"
        )
        assert check_references(g) == []


# ── check_imports ────────────────────────────────────────────

class TestCheckImports:
    def test_unused_import_flagged(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): return 1\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    x = 42\n"
                    "---\n\n#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_imports(graph)
        assert len(findings) == 1
        assert findings[0].severity == "error"
        assert "unused import" in findings[0].message

    def test_used_import_no_finding(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): return 1\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    x = helper()\n"
                    "---\n\n#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols, call_extractor=extract_calls)
        findings = check_imports(graph)
        assert findings == []

    def test_no_imports_no_finding(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    x = 42\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_imports(graph)
        assert findings == []

    def test_import_with_no_symbols_flagged_if_unreferenced(self, tmp_path):
        # Importing a prose-only module with no #Label reference is unused.
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "notes.lob",
                    "#Notes\n\nJust prose, no code.\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    x = 42\n"
                    "---\n\n#References\n    #Notes\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_imports(graph)
        assert len(findings) == 1
        assert "unused import" in findings[0].message

    def test_import_with_no_symbols_prose_ref_satisfies(self, tmp_path):
        # A #Label prose reference to the dep is sufficient even if it has no symbols.
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "notes.lob",
                    "#Notes\n\nJust prose, no code.\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\nSee #Notes for background.\n\n    x = 42\n"
                    "---\n\n#References\n    #Notes\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_imports(graph)
        assert findings == []

    def test_symbol_used_in_run_block_not_flagged(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): pass\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n~run\n    helper()\n"
                    "---\n\n#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols, call_extractor=extract_calls)
        findings = check_imports(graph)
        assert findings == []

    def test_symbol_mentioned_in_prose_flagged(self, tmp_path):
        # Plain text mention of a symbol name is not semantic usage;
        # only a USES edge (code call) or CITES edge (#Label) counts.
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): pass\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\nThis module delegates to helper.\n\n"
                    "    x = 42\n"
                    "---\n\n#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_imports(graph)
        assert len(findings) == 1
        assert "unused import" in findings[0].message

    def test_symbol_used_in_tests_not_flagged(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): return 1\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    def main_fn(): return 0\n\n"
                    "---\n\n#Tests\n\n    helper() == 1\n\n"
                    "#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols, call_extractor=extract_calls)
        findings = check_imports(graph)
        assert findings == []

    def test_symbol_used_in_example_not_flagged(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): return 1\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    def main_fn(): return 0\n\n"
                    "~example\n    helper() == 1\n\n"
                    "---\n\n#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols, call_extractor=extract_calls)
        findings = check_imports(graph)
        assert findings == []

    def test_symbol_used_only_in_an_appendix_not_flagged(self, tmp_path):
        # A function written in an #Appendix is code like any other: an
        # import that only it uses is used.
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "util.lob",
                    "#Util\n\n    def helper(): return 1\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\n    x = 42\n\n"
                    "---\n\n#Appendix Notes\n\n"
                    "    def later():\n        return helper()\n\n"
                    "#References\n    #Util\n")
        graph = build_package(tmp_path, extract_symbols, call_extractor=extract_calls)
        findings = check_imports(graph)
        assert findings == []

    def test_hash_ref_in_prose_not_flagged(self, tmp_path):
        # #Name notation in prose is explicit module usage — should satisfy
        # the unused import checker even when no symbol names appear in text.
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")
        self._write(tmp_path, "game_map.lob",
                    "#Game Map\n\n    class GameMap: pass\n")
        self._write(tmp_path, "main.lob",
                    "#Main\n\nThis module uses the #Game Map module.\n\n"
                    "    x = 42\n"
                    "---\n\n#References\n    #Game Map\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_imports(graph)
        assert findings == []

    def test_empty_graph(self):
        assert check_imports(NameGraph()) == []

    def _write(self, tmp_path, name, content):
        (tmp_path / name).write_text(content, encoding="utf-8")


def _imports_findings(tmp_path, **modules: str) -> list[Finding]:
    """The imports findings of a Python project ``#P`` of *modules*, each
    a file name (without ``.lob``) and its text."""
    (tmp_path / "binding.lob").write_text(
        "#P\n\n---\n\n#Binding\n    ~language python\n", encoding="utf-8")
    for name, text in modules.items():
        (tmp_path / f"{name}.lob").write_text(text, encoding="utf-8")
    return check_imports(build_package(
        tmp_path, extract_symbols, call_extractor=extract_calls,
        qualifier=python_kit.qualifier))


_BOARD = "#Board\n\n    def height(): return 1\n"


class TestAnImportNeedsItsListing:
    """An import of a project module whose module does not list it is an
    ``imports`` error that says to list the heading."""

    def test_an_unlisted_import_in_references(self, tmp_path):
        findings = _imports_findings(
            tmp_path, board=_BOARD,
            top="#Top\n\n    X = 1\n\n---\n\n#References\n"
                "    import p.board as b\n")
        assert [(f.addresses, f.severity, f.message) for f in findings] == [(
            ("top#References#import#1", "board"), "error",
            "unlisted import: Top imports Board without listing it; "
            "list #Board in #References")]

    def test_an_unlisted_import_in_code(self, tmp_path):
        findings = _imports_findings(
            tmp_path, board=_BOARD,
            top="#Top\n\n    def f():\n        from p.board import height\n"
                "        return height()\n")
        assert [f.addresses for f in findings] == [("top#f", "board")]

    def test_a_listed_import_is_no_finding(self, tmp_path):
        findings = _imports_findings(
            tmp_path, board=_BOARD,
            top="#Top\n\n    X = 1\n\n---\n\n#References\n"
                "    #Board\n    import p.board as b\n")
        assert findings == []

    def test_an_import_from_outside_the_project_is_no_finding(
            self, tmp_path):
        findings = _imports_findings(
            tmp_path, board=_BOARD,
            top="#Top\n\n    X = 1\n\n---\n\n#References\n"
                "    import json\n")
        assert findings == []

    def test_an_unlisted_module_imported_twice_is_one_finding(
            self, tmp_path):
        findings = _imports_findings(
            tmp_path, board=_BOARD,
            top="#Top\n\n    X = 1\n\n---\n\n#References\n"
                "    import p.board\n    from p.board import height\n")
        assert len(findings) == 1


# ── check_ambiguity ──────────────────────────────────────────

def _ambiguity(tmp_path, **modules: str) -> list[Finding]:
    """The ambiguity findings of a Python project of *modules*, each a
    file name (without ``.lob``) and its text."""
    (tmp_path / "binding.lob").write_text(
        "#P\n\n---\n\n#Binding\n    ~language python\n", encoding="utf-8")
    for name, text in modules.items():
        (tmp_path / f"{name}.lob").write_text(text, encoding="utf-8")
    return check_ambiguity(build_package(
        tmp_path, extract_symbols, call_extractor=extract_calls))


def _lists(*titles: str) -> str:
    return "\n---\n\n#References\n" + "".join(
        f"    #{title}\n" for title in titles)


_BASE = "#Base\n\n    def parse(): return 'base'\n"
_OTHER = "#Other\n\n    def parse(): return 'other'\n"


class TestCheckAmbiguity:
    def test_a_name_two_listed_modules_define(self, tmp_path):
        findings = _ambiguity(
            tmp_path, base=_BASE, other=_OTHER,
            top="#Top\n\n    X = parse()\n" + _lists("Base", "Other"))
        assert [(f.addresses, f.severity, f.message) for f in findings] == [
            (("top", "base", "other"), "error",
             "ambiguous name: Top uses parse, which Base and Other define;"
             " qualify it with its module")]

    def test_the_modules_own_name_shadows_a_listed_one(self, tmp_path):
        # A module listed only to cite it does not constrain the
        # lister's names (Adam, 2026-12-27).
        assert _ambiguity(
            tmp_path, base=_BASE,
            top="#Top\n\n    def parse(): return 'top'\n\n"
                "    X = parse()\n" + _lists("Base")) == []

    def test_its_own_name_shadows_two_listed_ones(self, tmp_path):
        assert _ambiguity(
            tmp_path, base=_BASE, other=_OTHER,
            top="#Top\n\n    def parse(): return 'top'\n\n"
                "    X = parse()\n" + _lists("Base", "Other")) == []

    def test_a_claims_use_counts(self, tmp_path):
        findings = _ambiguity(
            tmp_path, base=_BASE, other=_OTHER,
            top="#Top\n\n~example\n    parse() == 'base'\n"
                + _lists("Base", "Other"))
        assert [f.addresses for f in findings] == [
            ("top", "base", "other")]

    def test_one_finding_for_a_name_used_often(self, tmp_path):
        findings = _ambiguity(
            tmp_path, base=_BASE, other=_OTHER,
            top="#Top\n\n    X = parse()\n\n##More\n    Y = parse()\n"
                "\n~example\n    parse() == 'base'\n"
                + _lists("Base", "Other"))
        assert len(findings) == 1

    def test_a_definition_alone_is_not_a_use(self, tmp_path):
        # The hijack of tests/test_module_namespaces.py: one namespace
        # gives Base's use() Top's parse, but nothing here is ambiguous.
        assert _ambiguity(
            tmp_path,
            base=_BASE + "\n    def use(): return parse()\n",
            top="#Top\n\n    def parse(): return 'top'\n\n"
                "~example\n    use() == 'base'\n" + _lists("Base")) == []

    def test_one_listed_definition_is_not_ambiguous(self, tmp_path):
        assert _ambiguity(
            tmp_path, base=_BASE,
            top="#Top\n\n    X = parse()\n" + _lists("Base")) == []

    def test_a_module_not_listed_does_not_count(self, tmp_path):
        assert _ambiguity(
            tmp_path, base=_BASE, other=_OTHER,
            top="#Top\n\n    X = parse()\n" + _lists("Base")) == []

    def test_what_a_listed_module_lists_does_not_count(self, tmp_path):
        assert _ambiguity(
            tmp_path, base=_BASE,
            middle="#Middle\n\n    def mid(): return parse()\n"
                   + _lists("Base"),
            top="#Top\n\n    def parse(): return 'top'\n\n"
                "    X = parse() + mid()\n" + _lists("Middle")) == []

    def test_a_parameter_is_not_a_use(self, tmp_path):
        assert _ambiguity(
            tmp_path, base=_BASE, other=_OTHER,
            top="#Top\n\n    def apply(parse): return parse()\n\n"
                "~example\n    apply(lambda: 1) == 1\n"
                + _lists("Base", "Other")) == []


# ── has_errors ───────────────────────────────────────────────

class TestHasErrors:
    def test_no_findings(self):
        assert has_errors([]) is False

    def test_advisory_only(self):
        f = Finding("typos", "msg", ("a",), severity="advisory")
        assert has_errors([f]) is False

    def test_error_present(self):
        f = Finding("imports", "msg", ("a",), severity="error")
        assert has_errors([f]) is True

    def test_mixed(self):
        f1 = Finding("typos", "msg", ("a",), severity="advisory")
        f2 = Finding("imports", "msg", ("b",), severity="error")
        assert has_errors([f1, f2]) is True


# ── check_style ───────────────────────────────────────────────

class TestCheckStyle:
    def _write(self, tmp_path, name, content):
        (tmp_path / name).write_text(content, encoding="utf-8")

    def _binding(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")

    def test_single_bullet_block_no_finding(self, tmp_path):
        self._binding(tmp_path)
        self._write(tmp_path, "main.lob",
                    "#Main\n\n* item one\n* item two\n\n    x = 1\n")
        graph = build_package(tmp_path, extract_symbols)
        assert check_style(graph) == []

    def test_two_bullet_blocks_triggers_advisory(self, tmp_path):
        self._binding(tmp_path)
        self._write(tmp_path, "main.lob",
                    "#Main\n\n* item one\n* item two\n\n* item three\n\n    x = 1\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_style(graph)
        assert len(findings) == 1
        assert findings[0].severity == "advisory"
        assert findings[0].check == "style"
        assert "2" in findings[0].message

    def test_no_bullets_no_finding(self, tmp_path):
        self._binding(tmp_path)
        self._write(tmp_path, "main.lob",
                    "#Main\n\nJust flowing prose here.\n\n    x = 1\n")
        graph = build_package(tmp_path, extract_symbols)
        assert check_style(graph) == []

    def test_style_in_run_checks(self, tmp_path):
        self._binding(tmp_path)
        self._write(tmp_path, "main.lob",
                    "#Main\n\n* a\n\n* b\n\n* c\n\n    x = 1\n")
        graph = build_package(tmp_path, extract_symbols)
        _, counts = run_checks(graph)
        assert "style" in counts

    def test_advisory_not_error(self, tmp_path):
        self._binding(tmp_path)
        self._write(tmp_path, "main.lob",
                    "#Main\n\n* a\n\n* b\n\n    x = 1\n")
        graph = build_package(tmp_path, extract_symbols)
        findings = check_style(graph)
        assert not has_errors(findings)


# ── check_quantifier ─────────────────────────────────────────

class TestCheckQuantifier:
    def _write(self, tmp_path, name, content):
        (tmp_path / name).write_text(content, encoding="utf-8")

    def _binding(self, tmp_path):
        self._write(tmp_path, "binding.lob",
                    "#P\n\n---\n\n#Binding\n    ~language python\n")

    def test_ghost_turn_style_sentence_fires(self, tmp_path):
        """The design's own motivating case: a universal quantifier
        governing a behavioural verb, with nothing in the section
        checking it."""
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\n"
            "On the turn, each token fires a randomly chosen "
            "transition.\n\n"
            "    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        findings = check_quantifier(graph)
        assert len(findings) == 1
        assert findings[0].check == "quantifier"
        assert findings[0].severity == "advisory"
        assert "each token fires" in findings[0].message

    def test_message_does_not_run_paragraphs_together(self, tmp_path):
        """The advisory quotes the sentence. A sentence at the start of
        a paragraph must not be prefixed with the end of the previous
        paragraph ("...three.Each token fires...")."""
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\n"
            "A short introduction to the module.\n\n"
            "Each token fires a randomly chosen transition.\n\n"
            "    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        findings = check_quantifier(graph)
        assert len(findings) == 1
        assert "introduction to the module.Each" not in findings[0].message
        assert findings[0].message.count("Each token fires") == 1
        assert "introduction" not in findings[0].message

    def test_structural_quantifier_no_behavioural_verb_silent(
        self, tmp_path,
    ):
        """A quantifier governing a static description, not an
        action, must not fire -- "all arcs are bipartite" has no
        behavioural verb."""
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\nAll arcs in this graph are bipartite.\n\n"
            "    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        assert check_quantifier(graph) == []

    def test_no_quantifier_silent(self, tmp_path):
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\nThe function returns a value.\n\n    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        assert check_quantifier(graph) == []

    def test_coverage_blind_spot_is_deliberate(self, tmp_path):
        """Documented limit, tested as a guarantee, not just a
        disclaimer: any ~example in the section silences the check,
        even one that tests something else entirely. The check finds
        "no claim present," not "the claim present doesn't cover
        this.\""""
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\n"
            "On the turn, each token fires a randomly chosen "
            "transition.\n\n"
            "    def unrelated():\n"
            "        return 1\n\n"
            "~example\n"
            "    unrelated() == 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        assert check_quantifier(graph) == []

    def test_scoped_to_subheading_not_whole_module(self, tmp_path):
        """A subheading with its own unpinned quantified claim fires
        even though a *different* subheading/the module body has an
        example -- "co-located" means this section, not anywhere in
        the module."""
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\n"
            "    def f():\n        return 1\n\n"
            "~example\n"
            "    f() == 1\n\n"
            "##Ghost Turn\n\n"
            "Each token fires a randomly chosen transition.\n\n"
            "    def g():\n        return 2\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        findings = check_quantifier(graph)
        assert len(findings) == 1
        assert findings[0].addresses == ("main#Ghost Turn",)

    def test_phrase_quantifier_at_least(self, tmp_path):
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\nAt least one worker always retries the job.\n\n"
            "    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        assert len(check_quantifier(graph)) == 1

    def test_quantifier_in_run_checks(self, tmp_path):
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\nEach item always triggers a callback.\n\n"
            "    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        _, counts = run_checks(graph)
        assert "quantifier" in counts
        assert counts["quantifier"] == 1

    def test_advisory_not_error(self, tmp_path):
        self._binding(tmp_path)
        self._write(
            tmp_path, "main.lob",
            "#Main\n\nEvery call never fails silently.\n\n    x = 1\n",
        )
        graph = build_package(tmp_path, extract_symbols)
        assert not has_errors(check_quantifier(graph))


# ── The checks read the graph through its methods ─────────────

class TestChecksReadTheGraphOnlyThroughItsMethods:
    """How the graph holds a document is its own business; the checks ask
    it questions. A check that reaches into node content, an edge kind
    used for structure, the edge list or an address string breaks when
    the representation changes, so none may."""

    FORBIDDEN = (
        ".content", "EdgeKind.DEFINES", "EdgeKind.CONTAINS",
        "._edges", 'split("#"', '+ "#"',
    )

    def test_check_py_does_not_read_the_representation(self):
        import notlob.check as check_module
        source = inspect.getsource(check_module)
        found = [text for text in self.FORBIDDEN if text in source]
        assert not found, f"notlob.check reads the representation: {found}"
