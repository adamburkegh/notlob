"""Calls to a binding kit the way notlob makes them.

notlob collects the claims of a module from its graph and hands each
binding the ones it runs: ``run_examples(module, claims, ...)``. These
helpers let a test call a kit callable with only the module, as a test of
the binding itself wants to, and have the claims collected the way notlob
collects them.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import Callable

from notlob import build, build_package, from_tree, parse
from notlob.bindings import ClaimToRun, Loading
from notlob.graph import claims_to_run, module_address
from notlob.project import (
    find_project_root, load_dependencies, loading_for,
)


def claims_of(module, *kinds: str) -> list[ClaimToRun]:
    """The claims of *module* as notlob collects them, only those of the
    given *kinds* (``"EXAMPLE"``, ``"PROPERTY"``, ``"RUN"``, ``"TEST"``,
    ``"TEST_LINES"``) when there are any."""
    graph = build(module)
    return [c for c in claims_to_run(graph, module_address(module.title))
            if not kinds or c.kind in kinds]


def claims_in(source: str, *kinds: str) -> list[ClaimToRun]:
    """The claims of the module written in *source*."""
    return claims_of(from_tree(parse(source)), *kinds)


def references_section(lines: list[str]):
    """The `#References` section whose lines are *lines*, as the grammar
    makes it (listings told from import lines), for a test that builds a
    module by hand."""
    from notlob.model import ReferencesSection
    text = "#T\n\n---\n\n#References\n" + "".join(f"{x}\n" for x in lines)
    module = from_tree(parse(text))
    (section,) = [s for s in module.post_text.sections
                  if isinstance(s, ReferencesSection)]
    return section


def _package_graph(root: Path, kit=None):
    return build_package(
        root, kit.extract_symbols if kit else None,
        call_extractor=kit.extract_calls if kit else None,
        qualifier=kit.qualifier if kit else None)


def dependency_modules(module, root: Path, kit=None) -> list:
    """The modules whose code *module* needs, parsed and in load order,
    as a command works them out from the package graph of the project at
    *root* and hands them to a binding as ``deps``. Without a *kit* use
    cannot be told from the graph, and the address tree decides."""
    return load_dependencies(_package_graph(root, kit),
                             module_address(module.title), root, kit)


@dataclass(frozen=True)
class ProjectCall:
    """A kit callable as a command calls it for one module."""
    function: Callable
    loading:  Loading


def _for_project(function, kit, module, root: Path | None) -> ProjectCall:
    """*function*, a callable of *kit*, as the kit a command inits for
    the project at *root* has it (for the module's own graph, with no
    project), with what the module loads from the project."""
    graph = _package_graph(root, kit) if root else build(module)
    loading = (loading_for(graph, module_address(module.title), root, kit)
               if root else Loading())
    name = next((f.name for f in fields(kit)
                 if getattr(kit, f.name) is function), None)
    project_kit = kit.init(graph)
    return ProjectCall(
        getattr(project_kit, name) if name else function, loading)


def in_project(function, kit, *kinds: str):
    """*function*, a kit callable taking ``(module, claims, *, file_path,
    loading, ...)``, as a callable taking ``(module, file_path=...,
    ...)`` that collects the claims of the given *kinds* from the
    module, and what it loads from the project the file is in, as a
    command does."""
    def call(module, *args, file_path=None, **kwargs):
        root = find_project_root(file_path) if file_path else None
        project = _for_project(function, kit, module, root)
        return project.function(module, claims_of(module, *kinds), *args,
                                file_path=file_path,
                                loading=project.loading, **kwargs)
    call.__name__ = function.__name__
    call.__doc__ = function.__doc__
    return call


def building(function, kit):
    """*function*, a kit ``build`` taking ``(module, claims, file_path, *,
    loading)``, as a callable taking ``(module, file_path)`` that
    collects the ``~run`` claims and what the module loads from its
    project as a command does."""
    def call(module, file_path):
        root = find_project_root(file_path)
        project = _for_project(function, kit, module, root)
        return project.function(module, claims_of(module, "RUN"),
                                file_path, loading=project.loading)
    call.__name__ = function.__name__
    call.__doc__ = function.__doc__
    return call


def linting(function, kit):
    """*function*, a kit ``lint`` taking ``(module, claims, *, root,
    loading)``, as a callable taking ``(module, root=None)`` that
    collects every claim and what the module loads from the project at
    *root* as a command does."""
    def call(module, root: Path | None = None):
        project = _for_project(function, kit, module, root)
        return project.function(module, claims_of(module), root=root,
                                loading=project.loading)
    call.__name__ = function.__name__
    call.__doc__ = function.__doc__
    return call


def built_text(files, address: str) -> str:
    """The text of the file of *files*, a build, holding the code of the
    module at *address*."""
    return next(f.text for f in files if f.module == address)


def collecting(function, *kinds: str):
    """*function*, a kit callable taking ``(module, claims, ...)``, as a
    callable taking ``(module, ...)`` that collects the claims of the given
    *kinds* (all, when none are given) from the module itself."""
    def call(module, *args, **kwargs):
        return function(module, claims_of(module, *kinds), *args, **kwargs)
    call.__name__ = function.__name__
    call.__doc__ = function.__doc__
    return call
