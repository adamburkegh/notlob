"""A module's code runs with everything it depends on, transitively.

kamtrinia's report (2026-10-19): `Top` lists only `Middle`; `Middle` lists
`Base` and uses it at module level. `notlob test` on `Middle` passed (Base
is its direct dependency), but on `Top` Middle's own code failed with a
NameError, because the Python and Haskell runners inlined only a module's
direct references. Listing Base in Top made it run but made `[imports]`
call the import unused: no way to satisfy both.

Loading and visibility are different questions. Loading must be
transitive: a module that works on its own must work when something else
uses it. Visibility is the module's own business: it should use only what
it lists, which Python lint enforces (F821) and which this change leaves
alone. TypeScript already loaded transitively; Python and Haskell now do,
through one shared function (`project.load_dependencies`).

meta/bugs/2026-10-21-transitive-lob-refs/bug.md
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from kitcalls import building, dependency_modules, in_project, linting
from notlob import from_tree, parse_file
from notlob.bindings import Status
from notlob.bindings.haskell import kit as haskell_kit
from notlob.bindings.python import (
    build_python as _build_python, extract_calls, extract_symbols, kit,
)
from notlob.bindings.python.lint import lint_python as _lint_python
from notlob.bindings.python.runner import (
    run_examples as _run_examples, run_properties as _run_properties,
    run_tests as _run_tests,
)
from notlob.bindings.typescript import kit as typescript_kit
from notlob.check import check_imports
from notlob.commands import cmd_test
from notlob.project import build_package

run_examples = in_project(_run_examples, kit, "EXAMPLE")
run_properties = in_project(_run_properties, kit, "PROPERTY")
run_tests = in_project(_run_tests, kit, "TEST", "TEST_LINES")
build_python = building(_build_python, kit)
lint_python = linting(_lint_python, kit)

_PYTHON = "#B\n\n---\n\n#Binding\n    ~language python\n"
_HASKELL = "#B\n\n---\n\n#Binding\n    ~language haskell\n"

_BASE = (
    "#Base\n\nThe bottom of the chain.\n\n"
    "    def base_value() -> int:\n        return 1\n\n"
    "~example\n    base_value() == 1\n"
)
# Uses Base at module level: it cannot even be loaded without it.
_MIDDLE = (
    "#Middle\n\nThe middle uses #Base when it is loaded.\n\n"
    "    MIDDLE_VALUE = base_value() + 1\n\n"
    "~example\n    MIDDLE_VALUE == 2\n\n"
    "---\n\n#References\n    #Base\n"
)
# Lists only Middle and never names anything from Base.
_TOP = (
    "#Top\n\nThe top uses only #Middle.\n\n"
    "    TOP_VALUE = MIDDLE_VALUE + 1\n\n"
    "~example\n    TOP_VALUE == 3\n\n"
    "~property\n"
    "    @given(n=st.integers(min_value=0, max_value=3))\n"
    "    def _(n):\n        assert TOP_VALUE == 3\n\n"
    "---\n\n#Tests\n    TOP_VALUE == 3\n\n"
    "#References\n    #Middle\n"
)
# Lists both, deepest last: the order that used to fail.
_SUMMIT = (
    "#Summit\n\nUses both #Middle and #Base.\n\n"
    "    SUMMIT_VALUE = MIDDLE_VALUE + base_value()\n\n"
    "~example\n    SUMMIT_VALUE == 3\n\n"
    "---\n\n#References\n    #Middle\n    #Base\n"
)
# Lists only Middle but uses a name that only Base defines.
_UNDECLARED = (
    "#Undeclared\n\nCalls into #Base without listing it.\n\n"
    "    UNDECLARED = base_value()\n\n"
    "~example\n    UNDECLARED == 1\n\n"
    "---\n\n#References\n    #Middle\n"
)


def _project(tmp_path: Path, files: dict[str, str], binding=_PYTHON) -> Path:
    (tmp_path / "binding.lob").write_text(binding, encoding="utf-8")
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture
def chain(tmp_path):
    return _project(tmp_path, {
        "base.lob": _BASE, "middle.lob": _MIDDLE, "top.lob": _TOP,
        "summit.lob": _SUMMIT, "undeclared.lob": _UNDECLARED,
    })


def _module(root: Path, name: str):
    return from_tree(parse_file(root / name))


def _statuses(results):
    return [r.status for r in results]


# ── Python: claims ────────────────────────────────────────────

class TestPythonClaimsLoadTransitively:
    def test_middle_alone_passes(self, chain):
        """Control: the direct dependency was always loaded."""
        path = chain / "middle.lob"
        results = run_examples(_module(chain, "middle.lob"), file_path=path)
        assert _statuses(results) == [Status.PASS]

    def test_examples_of_a_module_whose_dependency_has_dependencies(
        self, chain,
    ):
        path = chain / "top.lob"
        results = run_examples(_module(chain, "top.lob"), file_path=path)
        assert [(r.address, r.status) for r in results] == [
            ("top#example#1", Status.PASS)]

    def test_tests_section(self, chain):
        path = chain / "top.lob"
        results = run_tests(_module(chain, "top.lob"), file_path=path)
        assert _statuses(results) == [Status.PASS]

    def test_properties(self, chain):
        path = chain / "top.lob"
        results = run_properties(_module(chain, "top.lob"), file_path=path)
        assert _statuses(results) == [Status.PASS]

    def test_listing_order_does_not_matter(self, chain):
        """`#Middle` listed before `#Base` used to be a NameError."""
        path = chain / "summit.lob"
        results = run_examples(_module(chain, "summit.lob"), file_path=path)
        assert _statuses(results) == [Status.PASS]

    def test_the_whole_command_passes(self, chain, monkeypatch, capsys):
        """`notlob test top.lob`: claims, lint and cross-reference checks
        together, as a user runs it."""
        monkeypatch.chdir(chain)
        assert cmd_test(chain / "top.lob") == 0
        out = capsys.readouterr().out
        assert "ERROR" not in out and "LINT" not in out


# ── Python: build ─────────────────────────────────────────────

class TestPythonBuildLoadsTransitively:
    def _modules(self, chain, name) -> list[str]:
        files = build_python(_module(chain, name), chain / name)
        return [f.module for f in files if f.module]

    def test_a_dependency_of_a_dependency_is_built(self, chain):
        assert sorted(self._modules(chain, "top.lob")) == [
            "base", "middle", "top"]

    def test_each_module_appears_once(self, chain):
        modules = self._modules(chain, "summit.lob")  # lists Middle, Base
        assert sorted(modules) == ["base", "middle", "summit"]

    def test_the_build_runs(self, chain, tmp_path):
        out = tmp_path / "out"
        for file in build_python(_module(chain, "top.lob"),
                                 chain / "top.lob"):
            path = out.joinpath(*file.path.parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(file.text, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-c",
             "import b.top as top; print(top.TOP_VALUE)"],
            cwd=out, capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "3"


# ── Python: lint and [imports] ────────────────────────────────

class TestPythonLintAndImports:
    def test_a_module_using_only_what_it_lists_is_clean(self, chain):
        top = _module(chain, "top.lob")
        findings = lint_python(top, chain)
        assert findings == []

    def test_using_an_unlisted_modules_name_is_still_reported(self, chain):
        """Visibility is the module's business, and lint flags the name it
        did not declare: this is how 'each module lists exactly what it
        uses' is enforced. Loading follows use, so `Undeclared`, which
        lists `Middle` but uses nothing `Middle` defines, does not load
        `Middle`, and so not `Base` either: it fails at run time too. (It
        used to run, because everything listed was loaded.)"""
        results = run_examples(
            _module(chain, "undeclared.lob"),
            file_path=chain / "undeclared.lob")
        assert _statuses(results) == [Status.ERROR]
        undeclared = _module(chain, "undeclared.lob")
        findings = lint_python(undeclared, chain)
        assert [(f.code, f.message) for f in findings] == [
            ("F821", "Undefined name `base_value`")]

    def test_imports_check_needs_no_workaround(self, chain):
        """Top lists only Middle, uses it, and is not flagged; the
        catch-22 (list Base to run, flagged for listing Base) is gone."""
        graph = build_package(chain, extract_symbols,
                              call_extractor=extract_calls)
        flagged = [f for f in check_imports(graph)
                   if "Top" in f.message]
        assert flagged == []


# ── Haskell ───────────────────────────────────────────────────

_HAS_HASKELL = (shutil.which("runghc") is not None
                or shutil.which("stack") is not None)


@pytest.mark.skipif(not _HAS_HASKELL, reason="runghc or stack not found")
class TestHaskellClaimsLoadTransitively:
    def test_examples_of_a_module_whose_dependency_has_dependencies(
        self, tmp_path,
    ):
        from notlob.bindings.haskell.runner import (
            run_examples as _run_hs,
        )
        run_hs = in_project(_run_hs, haskell_kit, "EXAMPLE")
        root = _project(tmp_path, {
            "base.lob": "#Base\n\n    baseValue :: Int\n    baseValue = 1\n",
            "middle.lob": (
                "#Middle\n\n    middleValue :: Int\n"
                "    middleValue = baseValue + 1\n\n"
                "---\n\n#References\n    #Base\n"),
            "top.lob": (
                "#Top\n\n    topValue :: Int\n"
                "    topValue = middleValue + 1\n\n"
                "~example\n    topValue == 3\n\n"
                "---\n\n#References\n    #Middle\n"),
        }, binding=_HASKELL)
        results = run_hs(_module(root, "top.lob"),
                         file_path=root / "top.lob")
        assert _statuses(results) == [Status.PASS], results


# ── TypeScript (already transitive; the regression) ───────────

class TestTypeScriptSourceLoadsTransitively:
    def test_dependencies_are_in_dependency_order_once_each(self, tmp_path):
        from notlob.bindings.typescript.runner import _build_module_source
        root = _project(tmp_path, {
            "base.lob": "#Base\n\n    const baseValue = 1;\n",
            "middle.lob": (
                "#Middle\n\n    const middleValue = baseValue + 1;\n\n"
                "---\n\n#References\n    #Base\n"),
            "top.lob": (
                "#Top\n\n    const topValue = middleValue + 1;\n\n"
                "---\n\n#References\n    #Middle\n    #Base\n"),
        }, binding="#B\n\n---\n\n#Binding\n    ~language typescript\n")
        top = _module(root, "top.lob")
        src = _build_module_source(
            top, dependency_modules(top, root, typescript_kit))
        assert (src.index("const baseValue")
                < src.index("const middleValue")
                < src.index("const topValue"))
        assert src.count("const baseValue") == 1
