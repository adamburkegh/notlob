"""notlob.bindings.python.assemble — Python code assembler.

Lays out a project's modules as files under its root package
(:class:`Layout`, :func:`module_files`), each importing what its
listings bring it. A module's own file is assembled from its code
blocks in order, after its #References imports, with source-location
comments for debugging.

Assembly order
--------------
  1. #References lines  (import preamble; no location comment)
  2. Module-level code blocks  (preceded by "# <module_address>")
  3. Subheading code blocks in document order
     (each group preceded by "# <the subheading's address>")
  4. #Appendix code blocks, if any -- same status as main-body code,
     not test-only or build-only.  #Appendix isn't structurally
     mandated to be test-support: an author might move a supporting
     helper there just to keep the main argument's pacing tight, and
     that helper needs to work in `notlob build`/`notlob run` too, not
     only during `notlob test` -- so there's no special-casing here,
     it's included exactly like a main-body subheading would be.

All top-level chunks -- and all code blocks within one chunk -- are
separated by two blank lines, matching PEP8/isort's convention for
top-level definitions (verified against a real ruff run with `I`
rules enabled: a single blank line there is reported as ``I001``,
"Import block is un-sorted or un-formatted", with isort's own
suggested fix being to add the second blank line). A location comment
is joined directly to its first code block with no intervening blank
line.

The one exception is the gap right after the `#References` import
block: isort's default `lines_after_imports = -1` is itself dynamic
there -- two blank lines before a following `def`/`class` (skipping
any decorator lines), but only *one* before a plain top-level
statement. Hard-coding two blank lines there too (as an earlier
version of this module did) is itself flagged `I001`, wanting the gap
*reduced* back to one, whenever the first assembled chunk opens with
something other than a definition -- e.g. a module-level constant
assignment. So `assemble()` inspects that one boundary and matches
isort's own rule; every other boundary is unconditionally two blank
lines, which isort/pycodestyle never object to regardless of what
follows (only the position immediately after imports is special).
"""

from __future__ import annotations

import keyword
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Sequence

from notlob.bindings import (
    Listing, ModuleToLoad, SourceFile, assemble_section, collect_blocks,
)
from notlob.graph import (
    NameGraph, NodeKind, module_address, named_address, package_address,
)
from notlob.model import (
    AppendixSection, Module, ReferencesSection, Subheading,
)


def root_package(package: str) -> str | None:
    """The one top-level Python name of the project whose package is at
    *package* (the address of its ``binding.lob`` heading): its words
    joined by ``_``. None where :func:`root_refusal` refuses it.

    >>> root_package("notlob/vids")
    'notlob_vids'
    >>> root_package("notlob-vids")
    'notlob_vids'
    >>> root_package("math") is None
    True
    """
    return None if root_refusal(package) else _spelt(package)


def _spelt(package: str) -> str:
    """*package*'s words joined by ``_``, whether Python can take it
    or not."""
    return "_".join(package.replace("-", "/").split("/"))


def root_refusal(package: str) -> str | None:
    """Why Python cannot take the root spelt from *package*
    (:func:`root_package`), or None when it can.

    >>> root_refusal("math")
    "`math` is a standard-library module's name"
    >>> root_refusal("notlob/vids") is None
    True
    """
    name = _spelt(package)
    if not name.isidentifier() or keyword.iskeyword(name):
        return f"`{name}` is not a name Python can import"
    if name in sys.stdlib_module_names:
        return f"`{name}` is a standard-library module's name"
    return None


def qualifier(package: str, address: str) -> tuple[str, ...] | None:
    """The names that spell the module at *address* in Python code, under
    its project's *package* (:func:`root_package`), as its import and a
    qualified use write them; None where Python cannot import it: the
    package is no root, or a part of the address is not an identifier or
    is a keyword.

    >>> qualifier("gutenberg", "gutenberg/corpus")
    ('gutenberg', 'gutenberg', 'corpus')
    >>> qualifier("notlob/vids", "board")
    ('notlob_vids', 'board')
    >>> qualifier("ts/media", "media-attributes/render") is None
    True
    """
    root = root_package(package)
    names = tuple(address.split("/"))
    if root is not None and all(
            name.isidentifier() and not keyword.iskeyword(name)
            for name in names):
        return (root, *names)
    return None


@dataclass(frozen=True)
class Layout:
    """Where the modules of a project go as Python files: under the root
    package spelt from *package*, the project's package address (see
    :func:`root_package`), each at its address. A module with another
    below it in the project, one of the *parents*, is its package's
    ``__init__.py``: Python cannot have ``lib.py`` beside ``lib/``, and
    whether there is a ``lib/`` is a fact about the whole project, not
    about the modules one run or build loads. *modules* are all of
    them."""
    package: str | None    = None
    parents: frozenset[str] = frozenset()  # addresses
    modules: frozenset[str] = frozenset()  # addresses

    @classmethod
    def of(cls, graph: NameGraph) -> Layout:
        """The layout of the project whose package graph is *graph*."""
        addresses = [node.address
                     for node in graph.nodes(kind=NodeKind.MODULE)
                     if node.file != "binding.lob"]
        return cls(package=package_address(graph), parents=frozenset(
            address.rsplit("/", i)[0]
            for address in addresses
            for i in range(1, address.count("/") + 1)),
            modules=frozenset(addresses))

    def root_files(self) -> tuple[str, ...]:
        """The file of each of the project's *modules* that Python can
        name, as a path below the root package's directory.

        >>> Layout("notlob/vids", frozenset({"tools"}),
        ...        frozenset({"board", "tools", "tools/dice"})).root_files()
        ('board.py', 'tools/__init__.py', 'tools/dice.py')
        """
        if self.package is None:
            return ()
        paths = [(address, qualifier(self.package, address))
                 for address in self.modules]
        return tuple(sorted(
            str(_file_at(path[1:], address in self.parents))
            for address, path in paths if path is not None))


def _file_at(path: tuple[str, ...], parent: bool) -> PurePosixPath:
    """The file of the module whose import is *path*: its package's
    ``__init__.py`` when it is a *parent*, else a ``.py`` of its own."""
    if parent:
        return PurePosixPath(*path, "__init__.py")
    return PurePosixPath(*path[:-1], f"{path[-1]}.py")


def _module_path(package: str | None, address: str) -> tuple[str, ...]:
    """:func:`qualifier`, for a module that must be imported."""
    if package is None:
        raise ValueError(f"{address} cannot be imported: there is no "
                         f"project package to import it from")
    names = qualifier(package, address)
    if names is None:
        raise ValueError(f"{address} cannot be imported: Python cannot "
                         f"name it under the package {package}")
    return names


# ── A file for each module ──────────────────────────────────────

def listing_imports(listing: Listing, package: str | None) -> list[str]:
    """The import statements that bring *listing* to the module that
    lists it, in the project whose package is *package*: the module, for
    a qualified use, and the names that arrive bare.

    >>> for line in listing_imports(
    ...         Listing("board", ("height",)), "notlob/vids"):
    ...     print(line)
    import notlob_vids.board
    from notlob_vids.board import height
    """
    path = ".".join(_module_path(package, listing.address))
    lines = [f"import {path}"]
    if listing.names:
        line = f"from {path} import {', '.join(listing.names)}"
        if len(line) > 79:
            names = "".join(f"    {name},\n" for name in listing.names)
            line = f"from {path} import (\n{names})"
        lines.append(line)
    return lines


def module_file(
    module:   Module,
    listings: Sequence[Listing],
    package:  str | None,
    lob_path: Path | None = None,
) -> str:
    """The text of *module*'s own file: its code, with the imports its
    *listings* bring (under *package*, which there must be if there are
    any) joined to its ``#References`` imports and, given its ``.lob``
    file, ``__file__`` set to that file."""
    prelude = (f"__file__ = {str(Path(lob_path).resolve())!r}"
               if lob_path is not None else "")
    imports = [line for listing in listings
               for line in listing_imports(listing, package)]
    return assemble(module, imports=imports, after_imports=prelude)


def module_files(
    deps: Sequence[ModuleToLoad], layout: Layout, *, set_file: bool,
) -> list[SourceFile]:
    """A file for each module of *deps*, where *layout* puts it: in a
    project whose package is ``gutenberg``, ``gutenberg/corpus`` is
    ``gutenberg/gutenberg/corpus.py``, or ``.../corpus/__init__.py`` when
    a module is below it. Every package these files are in, the root
    included, has an ``__init__.py``, empty where no module is, so that
    none is a namespace package that could merge with another on
    ``sys.path``. There must be a package if there are *deps*.

    With *set_file*, each module's ``__file__`` is its ``.lob`` file, as
    in a test run."""
    paths = {module_address(dep.module.title):
             _module_path(layout.package, module_address(dep.module.title))
             for dep in deps}
    # A module below another in *deps* makes it a parent even when the
    # layout was not worked out from a graph.
    packages = {path[:i] for path in paths.values()
                for i in range(1, len(path))}
    files: list[SourceFile] = []
    for dep in deps:
        address = module_address(dep.module.title)
        path = paths[address]
        where = _file_at(path, path in packages
                         or address in layout.parents)
        text = module_file(dep.module, dep.listings, layout.package,
                           dep.lob_path if set_file else None)
        files.append(SourceFile(where, text + "\n", address))
    for package in sorted(packages - set(paths.values())):
        files.append(SourceFile(PurePosixPath(*package, "__init__.py"), ""))
    return files


def _opens_with_definition(chunk: str) -> bool:
    """Whether *chunk* -- a location comment glued to code -- opens
    with a class/function definition once decorator lines are
    skipped. Determines how many blank lines isort wants right after
    an import block: two before a definition, one otherwise.
    """
    for line in chunk.splitlines()[1:]:  # [0] is the location comment
        stripped = line.strip()
        if not stripped or stripped.startswith("@"):
            continue
        return stripped.startswith(("def ", "async def ", "class "))
    return False


def references_imports(module: Module) -> str:
    """The import lines of *module*'s ``#References`` as an assembled
    file begins with them: dedented, without the blank lines around
    them. Empty when there are none."""
    if module.post_text is None:
        return ""
    for section in module.post_text.sections:
        if isinstance(section, ReferencesSection):
            return textwrap.dedent("\n".join(
                line.text for line in section.imports)).strip()
    return ""


def assemble(
    module: Module,
    *,
    imports: Sequence[str] = (),
    after_imports: str = "",
) -> str:
    """Assemble module code blocks into one executable Python string.

    *imports* are lines joined to the end of the ``#References`` import
    block (what the module's listings bring it, see :func:`module_file`)
    and *after_imports* is a statement placed between the imports and
    the code.

    Returns an empty string if the module contains no code.
    """
    chunks: list[str] = []
    has_references = False

    # ── 1. #References ──────────────────────────────────────────
    text = "\n".join(
        part for part in (references_imports(module), *imports) if part)
    if text:
        chunks.append(text)
        has_references = True
    if after_imports:
        chunks.append(after_imports)

    # ── 2. Module-level code blocks ──────────────────────────────
    mod_addr = module_address(module.title)
    mod_blocks = collect_blocks(module.body)
    if mod_blocks:
        chunks.append(
            assemble_section(f"# {mod_addr}", mod_blocks, blank_lines=2)
        )

    # ── 3. Subheading code blocks ────────────────────────────────
    for item in module.body:
        if isinstance(item, Subheading):
            sub_addr = named_address(mod_addr, item.title)
            sub_blocks = collect_blocks(item.body)
            if sub_blocks:
                chunks.append(assemble_section(
                    f"# {sub_addr}", sub_blocks, blank_lines=2,
                ))

    # ── 4. #Appendix code blocks ─────────────────────────────────
    if module.post_text is not None:
        for section in module.post_text.sections:
            if not isinstance(section, AppendixSection):
                continue
            appendix_blocks = collect_blocks(section.body)
            if appendix_blocks:
                chunks.append(assemble_section(
                    f"# {mod_addr}#Appendix", appendix_blocks,
                    blank_lines=2,
                ))
            for item in section.body:
                if isinstance(item, Subheading):
                    # Same address scheme graph.py's build() already
                    # uses for appendix subheadings (via
                    # _add_subheading) -- mod_addr#Title, not nested
                    # under #Appendix, so a ##Name reference from the
                    # main body resolves to the same address this
                    # location comment names.
                    sub_addr = named_address(mod_addr, item.title)
                    sub_blocks = collect_blocks(item.body)
                    if sub_blocks:
                        chunks.append(assemble_section(
                            f"# {sub_addr}", sub_blocks, blank_lines=2,
                        ))

    if not chunks:
        return ""
    result = chunks[0]
    for i, chunk in enumerate(chunks[1:], start=1):
        if i == 1 and has_references:
            blank_lines = 2 if _opens_with_definition(chunk) else 1
        else:
            blank_lines = 2
        result += "\n" * (blank_lines + 1) + chunk
    return result


