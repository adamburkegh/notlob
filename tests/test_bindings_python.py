"""Tests for the Python symbol extractor.

extract_symbols maps a list of indented code lines (as stored in
CodeBlock.lines) to a list of SymbolInfo objects.  Each carries the
top-level defined name and its dedented source text.
"""

from notlob.bindings import NameUse
from notlob.bindings.python import extract_symbols
from notlob.bindings.python.symbols import extract_calls


def _names(lines):
    """Helper: extract just the names from extract_symbols output."""
    return [s.name for s in extract_symbols(lines)]


# ── Functions ────────────────────────────────────────────────

def test_function_def():
    assert _names(["    def f(): pass"]) == ["f"]


def test_async_function_def():
    assert _names(["    async def f(): pass"]) == ["f"]


def test_function_with_body():
    lines = [
        "    def apply_discount(strategy, price):",
        "        return price * strategy",
    ]
    assert _names(lines) == ["apply_discount"]


def test_two_functions():
    lines = [
        "    def to_roman(n): pass",
        "    def from_roman(s): pass",
    ]
    assert _names(lines) == ["to_roman", "from_roman"]


# ── Classes ──────────────────────────────────────────────────

def test_class_def():
    assert _names(["    class Discount: pass"]) == ["Discount"]


def test_class_with_methods():
    # Methods are not extracted — only the class name.
    lines = [
        "    class Discount:",
        "        def apply(self): pass",
    ]
    assert _names(lines) == ["Discount"]


# ── Assignments ──────────────────────────────────────────────

def test_simple_assignment():
    assert _names(["    NUMERALS = [1, 2, 3]"]) == ["NUMERALS"]


def test_annotated_assignment():
    assert _names(["    x: int = 1"]) == ["x"]


def test_multi_target_assignment():
    assert _names(["    a = b = 1"]) == ["a", "b"]


# ── Mixed content ────────────────────────────────────────────

def test_mixed_block():
    lines = [
        "    NUMERALS = [(1000, 'M')]",
        "",
        "    def to_roman(n): pass",
        "    class Codec: pass",
    ]
    assert _names(lines) == ["NUMERALS", "to_roman", "Codec"]


# ── Blank lines and dedenting ────────────────────────────────

def test_blank_lines_ignored():
    lines = ["    def f(): pass", "", "    def g(): pass"]
    assert _names(lines) == ["f", "g"]


def test_dedents_before_parsing():
    # Lines have 4 spaces of leading indent; ast.parse requires
    # top-level code at column 0.
    lines = ["    def f():", "        return 1"]
    assert _names(lines) == ["f"]


def test_deeply_indented():
    lines = ["        def f(): pass"]   # 8 spaces
    assert _names(lines) == ["f"]


# ── Error handling ───────────────────────────────────────────

def test_syntax_error_returns_empty():
    # An incomplete expression is a common case for code fragments.
    assert extract_symbols(["    x = ("]) == []


def test_empty_lines_returns_empty():
    assert extract_symbols([]) == []
    assert extract_symbols([""]) == []


# ── Not extracted ────────────────────────────────────────────

def test_local_variables_not_extracted():
    lines = [
        "    def f():",
        "        local = 1",
        "        return local",
    ]
    assert _names(lines) == ["f"]


def test_imports_not_extracted():
    # Imports live in #References, not code blocks.
    lines = ["    import os", "    from pathlib import Path"]
    assert _names(lines) == []


# ── Source extraction ────────────────────────────────────────

def test_function_source():
    lines = [
        "    def to_roman(n):",
        "        return str(n)",
    ]
    result = extract_symbols(lines)
    assert len(result) == 1
    assert result[0].name == "to_roman"
    assert "def to_roman" in result[0].source
    assert "return str(n)" in result[0].source


def test_two_functions_have_separate_source():
    lines = [
        "    def f(): pass",
        "    def g(): pass",
    ]
    result = extract_symbols(lines)
    assert result[0].name == "f"
    assert result[1].name == "g"
    assert "def f" in result[0].source
    assert "def g" in result[1].source
    # Each function's source should not bleed into the other's.
    assert "def g" not in result[0].source
    assert "def f" not in result[1].source


def test_assignment_source():
    result = extract_symbols(["    NUMERALS = [1, 2, 3]"])
    assert result[0].source == "NUMERALS = [1, 2, 3]"


def test_class_source_includes_methods():
    lines = [
        "    class Codec:",
        "        def encode(self): pass",
    ]
    result = extract_symbols(lines)
    assert result[0].name == "Codec"
    assert "encode" in result[0].source


# ── extract_calls ────────────────────────────────────────────

def _call_names(calls):
    return [use.name for use in calls]


class TestExtractCalls:
    def test_returns_called_names(self):
        src = "def f():\n    return g() + h()"
        names = _call_names(extract_calls(src))
        assert "g" in names
        assert "h" in names

    def test_excludes_builtins(self):
        src = "def f(xs):\n    return len(xs)"
        assert "len" not in _call_names(extract_calls(src))

    def test_excludes_print(self):
        assert "print" not in _call_names(extract_calls("def f():\n    print('hi')"))

    def test_a_parameter_is_not_a_module_name(self):
        src = "def f(x):\n    return g(x)"
        assert _call_names(extract_calls(src)) == ["g"]


class TestExtractCallsFollowsPythonsScopes:
    """Only names the code looks up at module level are its uses; the
    compiler decides which they are."""

    def test_a_local(self):
        assert extract_calls("def f():\n    g = 1\n    return g") == []

    def test_a_lambda_parameter(self):
        assert extract_calls("h = lambda g: g()") == []

    def test_a_comprehension_variable(self):
        assert _call_names(extract_calls("xs = [g for g in items]")) == [
            "items"]

    def test_a_generator_variable(self):
        assert _call_names(extract_calls("xs = list(g for g in items)")) \
            == ["items"]

    def test_a_name_of_an_enclosing_function(self):
        src = ("def f(g):\n    def inner():\n        return g()\n"
               "    return inner\n")
        assert extract_calls(src) == []

    def test_a_declared_global(self):
        assert extract_calls("def f():\n    global n\n    n = n + 1\n") \
            == [NameUse("n", 3)]

    def test_a_default_and_a_decorator_are_the_modules(self):
        src = "@deco\ndef f(a=g):\n    return a\n"
        assert extract_calls(src) == [NameUse("deco", 1), NameUse("g", 2)]

    def test_a_class_bodys_own_name_is_not_a_module_name(self):
        src = ("class C:\n    x = 1\n    y = x + n\n"
               "    def m(self):\n        return x\n")
        # The method's x is the module's: a method does not see the
        # class body's names.
        assert extract_calls(src) == [NameUse("n", 3), NameUse("x", 5)]

    def test_a_name_the_module_level_text_assigns_is_still_used(self):
        assert extract_calls("X = g()\nX == 1\n") == [
            NameUse("X", 2), NameUse("g", 1)]

    def test_top_level_await_compiles(self):
        assert extract_calls("await g()") == [NameUse("g", 1)]

    def test_cross_function_refs(self):
        src = "def pipeline(x):\n    return encode(decode(x))"
        names = _call_names(extract_calls(src))
        assert "encode" in names
        assert "decode" in names

    def test_syntax_error_returns_empty(self):
        assert extract_calls("def f(") == []

    def test_empty_source_returns_empty(self):
        assert extract_calls("") == []

    def test_defined_name_still_included_if_called_recursively(self):
        src = "def fact(n):\n    return n * fact(n - 1)"
        assert "fact" in _call_names(extract_calls(src))

    def test_returns_line_numbers(self):
        src = "def f():\n    return g()\ndef f2():\n    return h()"
        lines = {use.name: use.relative_line for use in extract_calls(src)}
        assert lines["g"] == 2
        assert lines["h"] == 4

    def test_every_line_a_name_is_on_is_given(self):
        src = "def f():\n    g()\ndef f2():\n    g()"
        assert extract_calls(src) == [NameUse("g", 2), NameUse("g", 4)]

    def test_a_name_twice_on_one_line_is_that_line_once(self):
        assert extract_calls("def f():\n    return g() + g()") == [
            NameUse("g", 2)]


class TestExtractCallsReportsAttributes:
    """A use carries the attributes taken of the name in turn, which the
    graph reads as a module path when one is listed."""

    def test_a_qualified_call(self):
        assert extract_calls("gutenberg.corpus.load_play()") == [
            NameUse("gutenberg", 1, ("corpus", "load_play"))]

    def test_a_qualified_call_in_a_function(self):
        src = "def f():\n    return gutenberg.corpus.load_play()\n"
        assert extract_calls(src) == [
            NameUse("gutenberg", 2, ("corpus", "load_play"))]

    def test_a_qualified_value(self):
        assert extract_calls("x = gutenberg.corpus.PLAYS") == [
            NameUse("gutenberg", 1, ("corpus", "PLAYS"))]

    def test_a_bare_use_has_none(self):
        assert extract_calls("g()") == [NameUse("g", 1)]

    def test_an_attribute_stored_to_is_not_taken(self):
        assert extract_calls("gutenberg.corpus.x = 1") == [
            NameUse("gutenberg", 1, ("corpus",))]

    def test_an_attribute_of_a_call_is_not_taken(self):
        assert extract_calls("g().h") == [NameUse("g", 1)]

    def test_two_runs_on_one_line_are_two_uses(self):
        assert extract_calls("a.b() + a.c()") == [
            NameUse("a", 1, ("b",)), NameUse("a", 1, ("c",))]


class TestExtractCallsReportsImports:
    """Each path an absolute import names is a use, marked as imported,
    whatever name it binds: the names it binds are the binding's."""

    def test_an_import(self):
        assert extract_calls("import a.b") == [
            NameUse("a", 1, ("b",), imported=True)]

    def test_an_import_as(self):
        assert extract_calls("import a.b as x") == [
            NameUse("a", 1, ("b",), imported=True)]

    def test_each_name_from_a_module(self):
        assert extract_calls("from a.b import c, d as e") == [
            NameUse("a", 1, ("b", "c"), imported=True),
            NameUse("a", 1, ("b", "d"), imported=True)]

    def test_star_names_the_module(self):
        assert extract_calls("from a.b import *") == [
            NameUse("a", 1, ("b",), imported=True)]

    def test_a_relative_import_names_nothing(self):
        assert extract_calls("from . import c") == []

    def test_an_import_in_a_function(self):
        assert extract_calls("def f():\n    import a.b\n") == [
            NameUse("a", 2, ("b",), imported=True)]

    def test_a_module_named_as_a_builtin_is_kept(self):
        assert extract_calls("import copyright") == [
            NameUse("copyright", 1, imported=True)]


def test_syntax_error_source_is_not_present():
    result = extract_symbols(["    x = ("])
    assert result == []


def _span(info):
    return (info.name, info.first_relative_line, info.last_relative_line)


class TestSymbolLines:
    """The lines a symbol occupies, 1-based within the lines given."""

    def test_several_definitions_a_multi_line_one_and_a_trailing_blank(self):
        lines = [
            "    X = 1",            # 1
            "",                     # 2
            "    def f(a):",        # 3
            "        return a",     # 4
            "",                     # 5
            "    class C:",         # 6
            "        pass",         # 7
            "",                     # 8
        ]
        assert [_span(s) for s in extract_symbols(lines)] == [
            ("X", 1, 1), ("f", 3, 4), ("C", 6, 7)]

    def test_a_decorated_function_starts_at_its_def(self):
        lines = ["    @dec", "    def f():", "        pass"]
        (info,) = extract_symbols(lines)
        assert _span(info) == ("f", 2, 3)
        assert info.source.startswith("def f")

    def test_every_target_of_an_assignment_has_its_lines(self):
        lines = ["    pass_through = 1", "    a = b = (", "        2)"]
        spans = [_span(s) for s in extract_symbols(lines)]
        assert spans == [("pass_through", 1, 1), ("a", 2, 3), ("b", 2, 3)]

    def test_the_lines_are_those_of_the_source(self):
        lines = ["    def f():", "        return 1", "", "    X = 2"]
        for info in extract_symbols(lines):
            dedented = [ln[4:] for ln in lines]
            held = dedented[
                info.first_relative_line - 1:info.last_relative_line]
            assert "\n".join(held) == info.source
