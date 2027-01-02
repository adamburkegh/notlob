"""Each module's code runs in a namespace of its own.

A listed module's code must see its own names, whatever the module that
lists it defines. A binding that inlines what a module needs into one
namespace gets this wrong: when `Top` lists `Base` and both define
`parse`, `Base`'s `use` may call `Top`'s `parse`. Python's modules are
files of their own (slice 4); TypeScript and Haskell still inline.

meta/features/2026-12-27-module-namespaces/design.md
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from notlob.commands import cmd_test

_REPO_ROOT = Path(__file__).resolve().parent.parent


class Project:
    """A binding's two modules: `Base` defines `parse` and `use`, which
    calls it; `Top` lists `Base`, defines a `parse` of its own and
    claims `use` still gives `Base`'s."""

    def __init__(self, language: str, base: str, top: str):
        self.language = language
        self.base = base
        self.top = top


_PYTHON = Project(
    "python",
    base=(
        "#Base\n\n"
        "    def parse():\n"
        "        return 'base'\n\n"
        "    def use():\n"
        "        return parse()\n"
    ),
    top=(
        "#Top\n\n"
        "    def parse():\n"
        "        return 'top'\n\n"
        "~example\n"
        "    use() == 'base'\n\n"
        "---\n\n#References\n    #Base\n"
    ),
)

_TYPESCRIPT = Project(
    "typescript",
    base=(
        "#Base\n\n"
        "    function parse(): string {\n"
        "      return 'base';\n"
        "    }\n\n"
        "    function use(): string {\n"
        "      return parse();\n"
        "    }\n"
    ),
    top=(
        "#Top\n\n"
        "    function parse(): string {\n"
        "      return 'top';\n"
        "    }\n\n"
        "~example\n"
        "    use() === 'base'\n\n"
        "---\n\n#References\n    #Base\n"
    ),
)

_HASKELL = Project(
    "haskell",
    base=(
        "#Base\n\n"
        "    parse :: String\n"
        "    parse = \"base\"\n\n"
        "    use :: String\n"
        "    use = parse\n"
    ),
    top=(
        "#Top\n\n"
        "    parse :: String\n"
        "    parse = \"top\"\n\n"
        "~example\n"
        "    use == \"base\"\n\n"
        "---\n\n#References\n    #Base\n"
    ),
)

_HAS_HASKELL = (shutil.which("runghc") is not None
                or shutil.which("stack") is not None)


@pytest.fixture(autouse=True)
def _tsx_on_path(monkeypatch):
    """tsx is installed under this repository's node_modules, not the
    test project's."""
    bin_dir = _REPO_ROOT / "node_modules" / ".bin"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def _report(tmp_path: Path, project: Project, capsys) -> dict:
    """`notlob test --format json` of `Top`."""
    (tmp_path / "binding.lob").write_text(
        f"#B\n\n---\n\n#Binding\n    ~language {project.language}\n",
        encoding="utf-8")
    (tmp_path / "base.lob").write_text(project.base, encoding="utf-8")
    (tmp_path / "top.lob").write_text(project.top, encoding="utf-8")
    capsys.readouterr()
    cmd_test(tmp_path / "top.lob", fmt="json")
    return json.loads(capsys.readouterr().out)


def _until_namespaces(today: str):
    """Expected to fail until the binding gives each module a namespace
    of its own; *today* is how it fails now."""
    return pytest.mark.xfail(strict=True, reason=today)


@pytest.mark.parametrize("project", [
    pytest.param(_PYTHON),
    pytest.param(_TYPESCRIPT, marks=_until_namespaces(
        "tsc refuses the two parse, TS2393 Duplicate function"
        " implementation, so no claim runs (tsx alone would call Top's)")),
    pytest.param(_HASKELL, marks=[
        pytest.mark.skipif(not _HAS_HASKELL,
                           reason="runghc or stack not found"),
        _until_namespaces(
            "GHC rejects the two parse: the claim is an ERROR"),
    ]),
], ids=lambda p: p.language)
def test_a_listed_modules_code_sees_its_own_names(
    tmp_path, capsys, project,
):
    report = _report(tmp_path, project, capsys)
    assert [c["status"] for c in report["claims"]] == ["PASS"], report
    assert report["lint"] == [] and report["compile"] == [], report
