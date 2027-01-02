"""Where the Python binding puts each module's file, and the kit's
``init``, which hands it the project to work that out from.

A module with another below it is its package's ``__init__.py``: Python
cannot have ``lib.py`` beside ``lib/``. Whether there is a ``lib/`` is a
fact about the whole project, so a run or build of a module that loads
none of the modules below it must still put it where the others do.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from notlob import from_tree, parse_file
from notlob.bindings.haskell import kit as haskell_kit
from notlob.bindings.python import kit
from notlob.bindings.python.assemble import Layout
from notlob.project import build_package

_BINDING = "#Test Project\n\n---\n\n#Binding\n    ~language python\n"


def _project(tmp_path: Path, files: dict[str, str]) -> Path:
    (tmp_path / "binding.lob").write_text(_BINDING, encoding="utf-8")
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def _graph(root: Path):
    return build_package(root, kit.extract_symbols,
                         call_extractor=kit.extract_calls,
                         qualifier=kit.qualifier)


class TestLayout:
    def test_of_a_project(self, tmp_path):
        root = _project(tmp_path, {
            "lib.lob": "#Lib\n\n    x = 1\n",
            "lib/app/main.lob": "#Lib App Main\n\n    y = 2\n",
        })
        assert Layout.of(_graph(root)) == Layout(
            package="test/project",
            parents=frozenset({"lib", "lib/app"}),
            modules=frozenset({"lib", "lib/app/main"}))

    def test_the_binding_heading_is_no_module_of_the_layout(self, tmp_path):
        """``#Test Project`` names the root package; it puts no module
        under ``test/``."""
        root = _project(tmp_path, {"lib.lob": "#Lib\n\n    x = 1\n"})
        assert Layout.of(_graph(root)).parents == frozenset()


class TestInit:
    def test_a_module_with_one_below_it_is_a_package_in_its_own_build(
        self, tmp_path,
    ):
        """lib's build loads nothing below it, and still writes lib as
        the package ``lib/app`` needs."""
        root = _project(tmp_path, {
            "lib.lob": "#Lib\n\n    x = 1\n",
            "lib/app.lob": "#Lib App\n\n    y = 2\n",
        })
        module = from_tree(parse_file(root / "lib.lob"))
        files = kit.init(_graph(root)).build(module, [], root / "lib.lob")
        assert [f.path for f in files if f.module == "lib"] == [
            PurePosixPath("test_project/lib/__init__.py")]

    def test_a_binding_with_no_init_is_its_own_kit(self, tmp_path):
        root = _project(tmp_path, {"lib.lob": "#Lib\n\n    x = 1\n"})
        assert haskell_kit.init(_graph(root)) is haskell_kit
