"""notlob.bindings.python — Python binding kit.

Assembles the Python BindingKit from its component submodules and
exposes `kit` as the canonical Python binding instance.

Usage::

    from notlob.bindings.python import kit
    enrich(graph, module, kit.extract_symbols)
    source = kit.assemble(module)
    project_kit = kit.init(package_graph)
    results = project_kit.run_examples(module, examples, file_path=path,
                                       loading=loading)

where *examples* are the ``~example`` claims notlob collected from the
module's graph (``notlob.graph.claims_to_run``).
"""

import textwrap
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Sequence

from notlob.bindings import (
    BindingKit, ClaimResult, ClaimToRun, Loading, ModuleToLoad,
    SourceFile, Status, run_bodies,
)
from notlob.bindings.python.assemble import (
    Layout, assemble, module_file, module_files, qualifier,
)
from notlob.graph import NameGraph, module_address
from notlob.bindings.python.lint import lint_python
from notlob.bindings.python.runner import (
    run_examples, run_tests, run_properties,
)
from notlob.bindings.python.symbols import (
    extract_calls, extract_symbols, split_imports,
)
from notlob.model import Module


def build_python(
    module: Module,
    claims: Sequence[ClaimToRun],
    file_path: Path | None = None,
    *,
    loading: Loading = Loading(),
    layout: Layout = Layout(),
) -> list[SourceFile]:
    """The files of *module*'s build: a file for it and for each module
    of *loading* its code needs, where the project's *layout* puts them,
    each importing what its listings bring it (see ``module_files``).
    Empty when the module has no code. *file_path* is accepted for the
    shared ``BindingKit`` call site.

    Only the module's own ``~run`` *claims* are in its file, never a
    dependency's. ``~run on-load`` bodies are appended unconditionally,
    at module scope. ``~run`` (bare) and ``~run on-invocation`` bodies --
    Python treats these as equivalent, since there's only ever one
    meaningful choice for a Python process -- are appended together
    afterwards, wrapped in ``if __name__ == "__main__":`` so those side
    effects fire when the file is run directly but not when it's merely
    imported as a module.
    """
    address = module_address(module.title)
    own = module_file(module, loading.listings, layout.package)
    on_load, on_invocation = run_bodies(claims)
    if not own and not on_load and not on_invocation:
        return []
    if on_load:
        own = own + "\n\n" + "\n\n".join(on_load)
    if on_invocation:
        run_body = textwrap.indent("\n\n".join(on_invocation), "    ")
        own = own + '\n\n\nif __name__ == "__main__":\n' + run_body
    files = module_files(
        (*loading.deps, ModuleToLoad(module, None, loading.listings)),
        layout, set_file=False)
    return [replace(f, text=own.lstrip("\n") + "\n")
            if f.module == address else f
            for f in files]


def init_python(kit: BindingKit, graph: NameGraph) -> BindingKit:
    """*kit* for the project whose package graph is *graph*: its own
    runners, build and lint, each handed the project's :class:`Layout`,
    by which they lay modules out and know the root package's name."""
    layout = Layout.of(graph)
    return replace(
        kit,
        lint=partial(kit.lint, layout=layout),
        run_examples=partial(kit.run_examples, layout=layout),
        run_properties=partial(kit.run_properties, layout=layout),
        run_tests=partial(kit.run_tests, layout=layout),
        build=partial(kit.build, layout=layout),
    )


#: The assembled Python binding kit.
kit = BindingKit(
    extract_symbols=extract_symbols,
    extract_calls=extract_calls,
    assemble=assemble,
    run_examples=run_examples,
    run_properties=run_properties,
    run_tests=run_tests,
    lint=lint_python,
    build=build_python,
    comment_prefix="#",
    complete_references=True,   # every ast.Name load, not only calls
    split_imports=split_imports,
    qualifier=qualifier,
    init_project=init_python,
)

__all__ = [
    "kit", "extract_symbols", "assemble",
    "run_examples", "run_tests", "run_properties", "ClaimResult", "Status",
]
