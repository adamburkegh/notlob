"""Tests for the Python linter integration.

parse_source_map translates assembled-source line numbers to notlob
section addresses.  lint_python runs ruff and returns LintResult
objects.
"""

from __future__ import annotations

import sys

import pytest

from kitcalls import collecting, linting
from notlob import from_tree, parse
from notlob.bindings import LintResult
from notlob.bindings.python import kit as python_kit
from notlob.bindings.python import lint as python_lint
from notlob.bindings.python.assemble import Layout
from notlob.bindings.python.lint import parse_source_map

lint_python = collecting(python_lint.lint_python)
linted = linting(python_lint.lint_python, python_kit)


def _module(text: str):
    return from_tree(parse(text))


# ── parse_source_map ─────────────────────────────────────────

class TestParseSourceMap:
    def test_empty_string(self):
        assert parse_source_map("") == {}

    def test_single_section(self):
        src = "# roman/numerals\ndef to_roman(n):\n    return 'I'"
        m = parse_source_map(src)
        assert m[2] == "roman/numerals"
        assert m[3] == "roman/numerals"

    def test_location_comment_line_not_mapped(self):
        """The # <address> comment line itself is not in the map."""
        src = "# roman/numerals\nx = 1"
        m = parse_source_map(src)
        assert 1 not in m   # the comment line
        assert m[2] == "roman/numerals"

    def test_two_sections(self):
        src = (
            "# roman/numerals\n"
            "x = 1\n"
            "\n"
            "# roman/numerals#Decoding\n"
            "y = 2\n"
        )
        m = parse_source_map(src)
        assert m[2] == "roman/numerals"
        assert m[5] == "roman/numerals#Decoding"

    def test_pre_header_lines_assigned_to_first_section(self):
        """Lines before the first address marker (e.g. imports) go to
        the first section once it appears."""
        src = (
            "import re\n"
            "from collections import Counter\n"
            "\n"
            "# gutenberg/corpus\n"
            "def f(): pass\n"
        )
        m = parse_source_map(src)
        assert m[1] == "gutenberg/corpus"
        assert m[2] == "gutenberg/corpus"
        assert m[5] == "gutenberg/corpus"

    def test_subheading_address(self):
        src = (
            "# mymod\n"
            "x = 1\n"
            "\n"
            "# mymod#Loading\n"
            "y = 2\n"
        )
        m = parse_source_map(src)
        assert m[2] == "mymod"
        assert m[5] == "mymod#Loading"


# ── lint_python ───────────────────────────────────────────────

class TestLintPython:
    def test_empty_module_no_results(self):
        """A module with no code blocks produces no lint results.

        No source to check, so ruff is not invoked.
        """
        mod = _module("#Empty\nJust prose.\n")
        assert lint_python(mod) == []

    def test_missing_tool_raises(self, monkeypatch):
        """A non-empty module with ruff absent raises, never returns []."""
        from notlob.bindings import ToolUnavailable
        import notlob.bindings.python.lint as lint_mod
        monkeypatch.setattr(
            lint_mod.importlib.util, "find_spec", lambda name: None
        )
        src = "#M\n\n    x = 1\n"
        with pytest.raises(ToolUnavailable):
            lint_python(_module(src))

    def test_clean_code_no_results(self):
        """Clean, valid Python code produces no lint results."""
        src = (
            "#Clean Module\n"
            "\n"
            "    def greet(name: str) -> str:\n"
            "        return f'hello {name}'\n"
        )
        results = lint_python(_module(src))
        assert results == []

    def test_returns_lint_result_objects(self):
        """lint_python always returns LintResult instances."""
        src = (
            "#My Module\n"
            "\n"
            "    x = 1\n"
            "\n"
            "---\n"
            "#References\n"
            "    import os\n"
        )
        results = lint_python(_module(src))
        for r in results:
            assert isinstance(r, LintResult)

    def test_unused_import_flagged(self):
        """An unused import in #References is caught by ruff (F401)."""
        src = (
            "#My Module\n"
            "\n"
            "    x = 1\n"
            "\n"
            "---\n"
            "#References\n"
            "    import os\n"
        )
        results = lint_python(_module(src))
        codes = [r.code for r in results]
        assert "F401" in codes

    def test_lint_result_has_address(self):
        """Every LintResult has a non-empty address."""
        src = (
            "#My Module\n"
            "\n"
            "    x = 1\n"
            "\n"
            "---\n"
            "#References\n"
            "    import os\n"
        )
        results = lint_python(_module(src))
        assert all(r.address for r in results)

    def test_address_matches_module(self):
        """Lint results for module-level code are attributed to the
        module address."""
        src = (
            "#My Module\n"
            "\n"
            "    x = 1\n"
            "\n"
            "---\n"
            "#References\n"
            "    import os\n"
        )
        results = lint_python(_module(src))
        # F401 for unused import should map to the module address.
        # module_address("My Module") == "my/module"
        f401 = [r for r in results if r.code == "F401"]
        assert all(r.address == "my/module" for r in f401)


# ── F401 suppressed when a claim uses the import ───────────────

class TestClaimOnlyImportNotFlagged:
    """An import used only inside a claim (~example/#Tests/~property),
    never in the module's own body code, must not be flagged F401 --
    the claim really does use it, even though claims aren't part of
    what gets assembled and linted."""

    def test_example_only_use_suppresses_f401(self):
        src = (
            "#Alpha\n"
            "\n"
            "    def load(text):\n"
            "        return json.loads(text)\n"
            "\n"
            "~example\n"
            "    load('1') == 1\n"
            "    Path('x').name == 'x'\n"
            "\n"
            "---\n"
            "#References\n"
            "    import json\n"
            "    from pathlib import Path\n"
        )
        results = lint_python(_module(src))
        assert "F401" not in [r.code for r in results]

    def test_unused_with_no_claim_use_still_flagged(self):
        """Regression guard: an import unused everywhere, including in
        any claim, is still reported -- the suppression is specific to
        claim usage, not a blanket F401 disable."""
        src = (
            "#Alpha\n"
            "\n"
            "    def load(text):\n"
            "        return json.loads(text)\n"
            "\n"
            "~example\n"
            "    load('1') == 1\n"
            "\n"
            "---\n"
            "#References\n"
            "    import json\n"
            "    from pathlib import Path\n"
        )
        results = lint_python(_module(src))
        assert "F401" in [r.code for r in results]

    def test_tests_section_use_suppresses_f401(self):
        src = (
            "#Alpha\n"
            "\n"
            "    def load(text):\n"
            "        return json.loads(text)\n"
            "\n"
            "---\n"
            "#Tests\n"
            "    Path('x').name == 'x'\n"
            "\n"
            "#References\n"
            "    from pathlib import Path\n"
        )
        results = lint_python(_module(src))
        assert "F401" not in [r.code for r in results]

    def test_property_use_suppresses_f401(self):
        src = (
            "#Alpha\n"
            "\n"
            "    def load(text):\n"
            "        return json.loads(text)\n"
            "\n"
            "~property roundtrips\n"
            "    @given(x=st.text())\n"
            "    def _(x):\n"
            "        assert Path(x).name == x\n"
            "\n"
            "---\n"
            "#References\n"
            "    from pathlib import Path\n"
        )
        results = lint_python(_module(src))
        assert "F401" not in [r.code for r in results]


class TestRunBodyImportNotFlagged:
    """An import used only by a `~run` body must not be flagged F401
    either: `assemble()` leaves `~run` bodies out of the linted source
    (only a build appends them), so ruff can't see the use. See
    meta/bugs/2026-10-03-run-body-imports-flagged-unused."""

    _BODY = (
        "#Gamma\n\n"
        "Doubles a number.\n\n"
        "    def double(n):\n"
        "        return n * 2\n\n"
        "~example\n"
        "    double(2) == 4\n\n"
    )
    _REFS = "---\n#References\n    from pathlib import Path\n"

    def test_bare_run_use_suppresses_f401(self):
        src = (
            self._BODY
            + "~run\n    print(Path('x').name, double(2))\n\n"
            + self._REFS
        )
        assert "F401" not in [r.code for r in lint_python(_module(src))]

    def test_on_load_run_use_suppresses_f401(self):
        src = (
            self._BODY
            + "~run on-load\n    print(Path('x').name)\n\n"
            + self._REFS
        )
        assert "F401" not in [r.code for r in lint_python(_module(src))]

    def test_run_in_subheading_suppresses_f401(self):
        src = (
            self._BODY
            + "##Entry\n\nRuns it.\n\n"
            + "~run\n    print(Path('x').name)\n\n"
            + self._REFS
        )
        assert "F401" not in [r.code for r in lint_python(_module(src))]

    def test_unused_everywhere_still_flagged(self):
        """Guard: a `~run` that doesn't use the import doesn't silence it."""
        src = (
            self._BODY
            + "~run\n    print(double(2))\n\n"
            + self._REFS
        )
        assert "F401" in [r.code for r in lint_python(_module(src))]


class TestReferencesImportShapes:
    """`#References` language imports are passed through verbatim, so a
    blank line between import groups and a parenthesised multi-line
    import are both legal and produce no lint findings. Documented in
    LANGUAGE.md (meta/features/2026-10-03-docs-gaps-from-notlob-vids,
    item 7)."""

    _BODY = (
        "#Shapes\n\n"
        "Uses each import.\n\n"
        "    def f(x):\n"
        "        return json.dumps(Path(x).name), floor(1.5), ceil(1.5)\n\n"
        "    def g():\n"
        "        return st.integers()\n\n"
        "---\n"
    )

    def test_blank_line_between_groups(self):
        src = (
            self._BODY
            + "#References\n"
            "    import json\n"
            "    from math import ceil, floor\n"
            "    from pathlib import Path\n"
            "\n"
            "    from hypothesis import strategies as st\n"
        )
        assert lint_python(_module(src)) == []

    def test_parenthesised_multiline_import(self):
        src = (
            self._BODY
            + "#References\n"
            "    import json\n"
            "    from pathlib import Path\n"
            "    from math import (\n"
            "        ceil,\n"
            "        floor,\n"
            "    )\n"
            "\n"
            "    from hypothesis import strategies as st\n"
        )
        results = lint_python(_module(src))
        assert results == []


# ── Cross-module names: the listings' imports, nothing else ────

class TestCrossModuleReferences:
    """Only a module's own file is ever sent to ruff, as it runs: with
    the imports its listings bring, so a listed module's name is
    defined, and never with a dependency's source (see lint.py's module
    docstring for why an earlier version that prepended it was wrong).
    So a dependency's own findings are never misattributed to the
    module, and its imports never collide with the module's."""

    def _write_project(
        self, tmp_path, beta_body="return json.dumps(load(value))",
        beta_imports="    import json\n",
    ):
        (tmp_path / "binding.lob").write_text(
            "#Lint Repro\n\n---\n\n#Binding\n    ~language python\n"
        )
        (tmp_path / "alpha.lob").write_text(
            "#Alpha\n\n"
            "    def load(text):\n"
            "        return json.loads(text)\n\n"
            "~example\n"
            "    load('1') == 1\n"
            "    Path('x').name == 'x'\n\n"
            "---\n\n"
            "#References\n"
            "    import json\n"
            "    from pathlib import Path\n"
        )
        (tmp_path / "beta.lob").write_text(
            "#Beta\n\n"
            f"    def dump(value):\n        {beta_body}\n\n"
            "~example\n"
            "    dump('2') == '2'\n\n"
            "---\n\n"
            "#References\n"
            "    #Alpha\n"
            f"{beta_imports}"
        )
        return tmp_path

    def _beta(self, root):
        return _module((root / "beta.lob").read_text())

    def test_cross_module_call_is_defined_by_the_listing(self, tmp_path):
        """beta's own body calls alpha's load() directly (not only in a
        claim, which is not linted): the listing's import defines it."""
        root = self._write_project(tmp_path)
        results = linted(self._beta(root), root)
        assert "F821" not in [r.code for r in results]

    def test_cross_module_call_flagged_without_a_project(self, tmp_path):
        """Regression guard: the same call, with nothing loaded from a
        project, is a genuine F821 -- confirming the listing's import is
        what defines it, not that `load` could never be flagged."""
        root = self._write_project(tmp_path)
        results = linted(self._beta(root))
        assert "F821" in [r.code for r in results]

    def test_unrelated_typo_still_flagged_with_root(self, tmp_path):
        """A real typo, unrelated to any dependency, must still be
        reported even when dependency context is available -- this
        isn't a blanket F821 disable."""
        root = self._write_project(
            tmp_path, beta_body="return load(totally_undefined_name())",
        )
        results = linted(self._beta(root), root)
        undefined = [r for r in results if r.code == "F821"]
        assert len(undefined) == 1
        assert "totally_undefined_name" in undefined[0].message

    def test_dependency_f401_not_reported_against_referencing_module(
        self, tmp_path,
    ):
        """The exact bug-report repro: beta references alpha (whose
        own claim-only Path import would be F401) and re-imports json
        itself. Neither alpha's F401 nor an F811 for json should ever
        reach beta's results, since alpha's source is never part of
        what beta's lint call sees."""
        root = self._write_project(tmp_path)
        assert linted(self._beta(root), root) == []

    def test_dependency_itself_has_no_findings(self, tmp_path):
        """Sanity check: alpha alone (its own claim uses Path) is clean,
        confirming the F401 above really would belong to alpha, not to
        some other cause."""
        root = self._write_project(tmp_path)
        alpha = _module((root / "alpha.lob").read_text())
        assert linted(alpha, root) == []

    def test_a_listing_rebinding_an_import_is_reported(self, tmp_path):
        """A name bound in #References to one thing and by a listing to
        another: Python lets the listing's win silently."""
        root = self._write_project(
            tmp_path, beta_body="return load(value)",
            beta_imports="    from json import loads as load\n")
        assert [(r.code, r.message) for r in
                linted(self._beta(root), root)] == [(
            "F811", "`load` from a #References import is bound again, "
                    "to alpha's own `load`, by its listing")]

    def test_one_symbol_imported_twice_is_fine(self, tmp_path):
        """The same symbol, by #References and by the listing. Pins
        ruff's offering a fix for this F811 and none for the one
        above, which is how lint tells them apart."""
        root = self._write_project(
            tmp_path, beta_body="return load(value)",
            beta_imports="    from lint_repro.alpha import load\n")
        assert linted(self._beta(root), root) == []

    def test_a_listed_name_the_code_does_not_use_is_not_reported(
            self, tmp_path):
        root = self._write_project(tmp_path)
        (root / "alpha.lob").write_text(
            "#Alpha\n\n"
            "    def load(text):\n        return text\n\n"
            "    def other():\n        return 1\n")
        assert linted(self._beta(root), root) == []


# ── The project package ───────────────────────────────────────

class TestTheProjectPackage:
    """What Python makes of the project package, said by every module's
    lint: why the binding refuses it, or that it shadows a package
    installed on the interpreter tests run under."""

    _SRC = "#M\n\n    x = 1\n"

    # The project's modules: board, and tools with tools/dice below it.
    _MODULES = frozenset({"board", "tools", "tools/dice"})
    _PARENTS = frozenset({"tools"})

    def _findings(self, package: str) -> list[tuple[str, str]]:
        return [(r.code, r.message) for r in lint_python(
            _module(self._SRC), layout=Layout(
                package, self._PARENTS, self._MODULES))]

    @pytest.fixture
    def interpreter(self, monkeypatch):
        """notlob's own interpreter as the one tests run under, so what
        is installed is what this suite has."""
        monkeypatch.setattr(python_lint, "_resolve_python_interpreter",
                            lambda: sys.executable)
        python_lint._shadowed_on.cache_clear()
        yield sys.executable
        python_lint._shadowed_on.cache_clear()

    @pytest.fixture
    def installed(self, interpreter, tmp_path, monkeypatch):
        """A directory whose packages count as installed on the
        interpreter, as ``PYTHONPATH`` puts them on its path."""
        site = tmp_path / "site"
        site.mkdir()
        monkeypatch.setenv("PYTHONPATH", str(site))
        return site

    @staticmethod
    def _install(site, files):
        for name in files:
            (site / name).parent.mkdir(parents=True, exist_ok=True)
            (site / name).write_text("")

    def test_the_projects_own_build_installed_is_no_finding(
            self, installed):
        self._install(installed, [
            "lint_own/__init__.py", "lint_own/board.py",
            "lint_own/tools/__init__.py", "lint_own/tools/dice.py"])
        assert self._findings("lint/own") == []

    def test_a_build_without_a_module_is_shadowed(self, installed):
        """An older build, before tools/dice: the project shadows it."""
        self._install(installed, [
            "lint_own/__init__.py", "lint_own/board.py",
            "lint_own/tools/__init__.py"])
        assert [code for code, _ in self._findings("lint/own")] == [
            "root-installed"]

    def test_an_installed_module_of_the_name_is_shadowed(self, installed):
        self._install(installed, ["lint_own.py"])
        assert [code for code, _ in self._findings("lint/own")] == [
            "root-installed"]

    def test_a_standard_library_name_is_refused(self):
        assert self._findings("math") == [(
            "root-refused",
            "the project package cannot be spelt in Python: `math` is a "
            "standard-library module's name; retitle the heading that "
            "names it")]

    def test_a_name_python_cannot_import_is_refused(self):
        assert [code for code, _ in self._findings("3d/tools")] == [
            "root-refused"]

    def test_an_installed_package_is_shadowed(self, interpreter):
        assert self._findings("pytest") == [(
            "root-installed",
            f"the project package `pytest` shadows the `pytest` installed "
            f"on {interpreter}, for anything in the process that imports "
            f"it")]

    def test_a_package_nothing_installs_is_no_finding(self, interpreter):
        assert self._findings("notlob/lint/no/such/package") == []

    def test_the_working_directory_is_not_installed(
            self, interpreter, tmp_path, monkeypatch):
        (tmp_path / "here_only").mkdir()
        (tmp_path / "here_only" / "__init__.py").write_text("")
        monkeypatch.chdir(tmp_path)
        assert self._findings("here/only") == []

    def test_without_a_package_there_is_none(self):
        assert lint_python(_module(self._SRC)) == []
