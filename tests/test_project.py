"""Tests for notlob.project — foundation utilities for import support."""

from pathlib import Path

import pytest

from kitcalls import dependency_modules
from notlob.bindings import Listing
from notlob.project import (
    find_project_root,
    resolve_module_path,
)


# ── find_project_root ─────────────────────────────────────────

class TestFindProjectRoot:
    def test_binding_in_same_directory(self, tmp_path):
        (tmp_path / "binding.lob").touch()
        target = tmp_path / "module.lob"
        target.touch()
        assert find_project_root(target) == tmp_path

    def test_binding_one_level_up(self, tmp_path):
        (tmp_path / "binding.lob").touch()
        pkg = tmp_path / "mypkg"
        pkg.mkdir()
        target = pkg / "module.lob"
        target.touch()
        assert find_project_root(target) == tmp_path

    def test_binding_several_levels_up(self, tmp_path):
        (tmp_path / "binding.lob").touch()
        deep = tmp_path / "a" / "b" / "c"
        deep.mkdir(parents=True)
        target = deep / "module.lob"
        target.touch()
        assert find_project_root(target) == tmp_path

    def test_no_binding_returns_none(self, tmp_path):
        target = tmp_path / "module.lob"
        target.touch()
        assert find_project_root(target) is None

    def test_stops_at_nearest_binding_lob(self, tmp_path):
        (tmp_path / "binding.lob").touch()
        pkg = tmp_path / "pkg"
        pkg.mkdir()
        (pkg / "binding.lob").touch()
        target = pkg / "module.lob"
        target.touch()
        assert find_project_root(target) == pkg

    def test_real_roman_example(self):
        numerals = (
            Path(__file__).parent.parent
            / "examples" / "roman" / "roman" / "numerals.lob"
        )
        if not numerals.exists():
            pytest.skip("roman example not present")
        root = find_project_root(numerals)
        assert root is not None
        assert (root / "binding.lob").exists()
        assert root.name == "roman"


# ── resolve_module_path ───────────────────────────────────────

class TestResolveModulePath:
    def test_single_segment(self, tmp_path):
        assert resolve_module_path("pricing", tmp_path) == (
            tmp_path / "pricing.lob"
        )

    def test_two_segments(self, tmp_path):
        assert resolve_module_path("roman/numerals", tmp_path) == (
            tmp_path / "roman" / "numerals.lob"
        )

    def test_three_segments(self, tmp_path):
        assert resolve_module_path("a/b/c", tmp_path) == (
            tmp_path / "a" / "b" / "c.lob"
        )


# ── load_dependencies ─────────────────────────────────────────

def _write(tmp_path: Path, name: str, content: str) -> None:
    (tmp_path / name).write_text(content, encoding="utf-8")


def _binding(tmp_path: Path) -> None:
    _write(tmp_path, "binding.lob",
           "#P\n\n---\n\n#Binding\n    ~language python\n")


def _load(tmp_path: Path, name: str):
    from notlob import from_tree, parse_file
    return from_tree(parse_file(tmp_path / name))


class TestLoadDependencyModules:
    """The one place that says which modules a module's code needs in
    order to run: its lob-refs, and theirs, transitively, each once,
    dependencies first. Python, Haskell and TypeScript all load through
    it (it was three private loops, two of them direct-only)."""

    def _titles(self, tmp_path, name):
        deps = dependency_modules(_load(tmp_path, name), tmp_path)
        return [dep.module.title for dep in deps]

    def test_returns_parsed_modules_not_addresses(self, tmp_path):
        from notlob.model import Module
        _binding(tmp_path)
        _write(tmp_path, "util.lob", "#Util\n\n    x = 1\n")
        _write(tmp_path, "main.lob",
               "#Main\n\n    y = 2\n---\n\n#References\n    #Util\n")
        deps = dependency_modules(_load(tmp_path, "main.lob"), tmp_path)
        assert all(isinstance(dep.module, Module) for dep in deps)
        assert [dep.module.title for dep in deps] == ["Util"]

    def test_each_comes_with_its_lob_file(self, tmp_path):
        _binding(tmp_path)
        _write(tmp_path, "util.lob", "#Util\n\n    x = 1\n")
        _write(tmp_path, "main.lob",
               "#Main\n\n    y = x\n---\n\n#References\n    #Util\n")
        (dep,) = dependency_modules(_load(tmp_path, "main.lob"), tmp_path)
        assert dep.lob_path == tmp_path / "util.lob"

    def test_follows_references_of_references(self, tmp_path):
        _binding(tmp_path)
        _write(tmp_path, "base.lob", "#Base\n\n    b = 0\n")
        _write(tmp_path, "mid.lob",
               "#Mid\n\n    m = 1\n---\n\n#References\n    #Base\n")
        _write(tmp_path, "top.lob",
               "#Top\n\n    t = 2\n---\n\n#References\n    #Mid\n")
        assert self._titles(tmp_path, "top.lob") == ["Base", "Mid"]

    def test_dependencies_come_before_their_dependents(self, tmp_path):
        """Whatever order the references are listed in."""
        _binding(tmp_path)
        _write(tmp_path, "base.lob", "#Base\n\n    b = 0\n")
        _write(tmp_path, "mid.lob",
               "#Mid\n\n    m = 1\n---\n\n#References\n    #Base\n")
        _write(tmp_path, "listed_wrong.lob",
               "#Listed Wrong\n\n    t = 2\n---\n\n"
               "#References\n    #Mid\n    #Base\n")
        assert self._titles(tmp_path, "listed_wrong.lob") == ["Base", "Mid"]

    def test_a_diamond_loads_the_shared_module_once(self, tmp_path):
        _binding(tmp_path)
        _write(tmp_path, "d.lob", "#D\n\n    d = 0\n")
        _write(tmp_path, "b.lob",
               "#B\n\n    b = 1\n---\n\n#References\n    #D\n")
        _write(tmp_path, "c.lob",
               "#C\n\n    c = 2\n---\n\n#References\n    #D\n")
        _write(tmp_path, "a.lob",
               "#A\n\n    a = 3\n---\n\n#References\n    #B\n    #C\n")
        titles = self._titles(tmp_path, "a.lob")
        assert titles.count("D") == 1
        assert titles.index("D") < titles.index("B")
        assert titles.index("D") < titles.index("C")

    def test_listings_that_cite_each_other_terminate_and_load_nothing(
        self, tmp_path,
    ):
        """With a binding that can tell use (the Python kit), two modules
        that list each other but whose code uses neither are citations."""
        from notlob.bindings.python import kit
        _binding(tmp_path)
        _write(tmp_path, "x.lob",
               "#X\n\n    x = 1\n---\n\n#References\n    #Y\n")
        _write(tmp_path, "y.lob",
               "#Y\n\n    y = 2\n---\n\n#References\n    #X\n")
        assert dependency_modules(
            _load(tmp_path, "x.lob"), tmp_path, kit) == []

    def test_without_a_kit_mutual_listings_are_a_cycle(self, tmp_path):
        """Use cannot be determined, so the tree decides (neither module
        is below the other): each listing is followed, and that is a
        cycle, reported rather than looped on."""
        from notlob.project import LobRefCycleError
        _binding(tmp_path)
        _write(tmp_path, "x.lob",
               "#X\n\n    x = 1\n---\n\n#References\n    #Y\n")
        _write(tmp_path, "y.lob",
               "#Y\n\n    y = 2\n---\n\n#References\n    #X\n")
        with pytest.raises(LobRefCycleError) as caught:
            dependency_modules(_load(tmp_path, "x.lob"), tmp_path)
        assert caught.value.cycle == ["x", "y", "x"]

    def test_a_missing_dependency_is_skipped_not_fatal(self, tmp_path):
        """Its absence surfaces where it is used, as a NameError or a
        compile error, in the usual claim-result machinery."""
        _binding(tmp_path)
        _write(tmp_path, "main.lob",
               "#Main\n\n    y = 2\n---\n\n#References\n    #Nowhere\n")
        assert self._titles(tmp_path, "main.lob") == []

    def test_no_references_no_modules(self, tmp_path):
        _binding(tmp_path)
        _write(tmp_path, "main.lob", "#Main\n\n    x = 1\n")
        assert self._titles(tmp_path, "main.lob") == []

    def test_the_module_itself_is_not_included(self, tmp_path):
        _binding(tmp_path)
        _write(tmp_path, "util.lob", "#Util\n\n    x = 1\n")
        _write(tmp_path, "main.lob",
               "#Main\n\n    y = 2\n---\n\n#References\n    #Util\n")
        assert "Main" not in self._titles(tmp_path, "main.lob")


class TestListings:
    """What each needed listing brings a module: the names the listed
    module's code defines, less the lister's own and less those two of
    its listings define. A citation brings nothing."""

    def _project(self, tmp_path, **modules: str):
        from notlob.bindings.python import kit
        from notlob.project import build_package
        _binding(tmp_path)
        for name, text in modules.items():
            _write(tmp_path, f"{name}.lob", text)
        return build_package(
            tmp_path, kit.extract_symbols, call_extractor=kit.extract_calls,
            qualifier=kit.qualifier)

    def _listings(self, tmp_path, address, **modules: str):
        from notlob.bindings.python import kit
        from notlob.project import listings_of
        graph = self._project(tmp_path, **modules)
        return {listing.address: listing.names
                for listing in listings_of(graph, address, kit)}

    _LIB = "#Lib\n\n    def parse():\n        return 1\n\n    _hidden = 2\n"
    _REFS = "\n---\n\n#References\n"

    def test_a_listing_brings_every_name_its_code_defines(self, tmp_path):
        assert self._listings(
            tmp_path, "user", lib=self._LIB,
            user="#User\n\n    y = parse()\n" + self._REFS + "    #Lib\n",
        ) == {"lib": ("_hidden", "parse")}

    def test_the_listers_own_name_is_left_out(self, tmp_path):
        assert self._listings(
            tmp_path, "user", lib=self._LIB,
            user=("#User\n\n    _hidden = 3\n    y = parse()\n"
                  + self._REFS + "    #Lib\n"),
        ) == {"lib": ("parse",)}

    def test_a_name_two_listings_define_is_left_out(self, tmp_path):
        assert self._listings(
            tmp_path, "user", lib=self._LIB,
            other="#Other\n\n    def parse():\n        return 3\n",
            user=("#User\n\n    y = _hidden\n"
                  + self._REFS + "    #Lib\n    #Other\n"),
        ) == {"lib": ("_hidden",)}

    def test_a_propertys_name_does_not_keep_a_listing_out(self, tmp_path):
        """The lister's ~property defines ``parse`` for itself alone, so
        the code's ``parse`` is still Lib's."""
        assert self._listings(
            tmp_path, "user", lib=self._LIB,
            user=("#User\n\n    y = parse()\n\n~property p\n"
                  "    def parse():\n        return 2\n\n"
                  "    @given()\n    def _():\n        assert parse() == 2\n"
                  + self._REFS + "    #Lib\n"),
        ) == {"lib": ("_hidden", "parse")}

    def test_a_citation_brings_nothing(self, tmp_path):
        assert self._listings(
            tmp_path, "user", lib=self._LIB,
            user="#User\n\n    y = 1\n" + self._REFS + "    #Lib\n",
        ) == {}

    def test_a_dependency_comes_with_its_own_listings(self, tmp_path):
        from notlob.bindings.python import kit
        from notlob.project import load_dependencies
        graph = self._project(
            tmp_path, lib=self._LIB,
            mid="#Mid\n\n    def go():\n        return parse()\n"
                + self._REFS + "    #Lib\n",
            top="#Top\n\n    y = go()\n" + self._REFS + "    #Mid\n")
        deps = load_dependencies(graph, "top", tmp_path, kit)
        assert [(dep.module.title, dep.listings) for dep in deps] == [
            ("Lib", ()),
            ("Mid", (Listing("lib", ("_hidden", "parse")),)),
        ]

    def test_loading_holds_the_deps_and_own_listings(self, tmp_path):
        from notlob.bindings.python import kit
        from notlob.project import loading_for
        graph = self._project(
            tmp_path, lib=self._LIB,
            mid="#Mid\n\n    def go():\n        return parse()\n"
                + self._REFS + "    #Lib\n",
            top="#Top\n\n    y = go()\n" + self._REFS + "    #Mid\n")
        loading = loading_for(graph, "top", tmp_path, kit)
        assert [dep.module.title for dep in loading.deps] == ["Lib", "Mid"]
        assert loading.listings == (Listing("mid", ("go",)),)
