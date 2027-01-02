"""notlob.bindings.python.lint — ruff-based linter for Python modules.

Assembles a Module into executable Python and pipes the result through
``ruff check``.  Diagnostic line numbers are translated back to notlob
section addresses using the ``# <address>`` location comments that the
assembler emits at the start of each section.

Source-map format
-----------------
The assembler prefixes each section with a comment of the form::

    # roman/numerals
    def to_roman(n: int) -> str:
        ...

    # roman/numerals#Decoding
    def from_roman(s: str) -> str:
        ...

``parse_source_map`` reads these markers and builds a ``{line: address}``
mapping.  Lines that precede the first marker (i.e. the #References
import block) are assigned to the first section found once it appears.

Listing imports
---------------
Ruff sees the module's own file as it runs: its ``#References``
imports, then the imports its listings bring it, then its code. Those
listing imports are the binding's, not the author's, and ruff's
findings on them are dropped (an unused one is notlob's doing) but
one: ``F811``, a listing's import rebinding a name a ``#References``
import bound to something else, which Python would let pass silently.
Ruff offers a fix for ``F811`` when the two are one symbol imported
twice, which is fine, so only an ``F811`` with no fix is reported
(``tests/test_lint.py`` pins that ruff behaviour).

Claims aren't part of what gets linted -- ``assemble()`` only ever
collects real body code, not ``~example``/``#Tests``/``~property``/
``~run`` bodies -- so an import used solely by one of them looks unused
to ruff.
``_claim_text`` collects every claim's raw source (a flat blob, not
parsed) so an ``F401`` finding can be suppressed when the reported
name is referenced anywhere in it. This is a textual, best-effort
check (consistent with how e.g. ``extract_calls`` is documented as
best-effort elsewhere in this codebase) rather than real static
analysis -- a name that only coincidentally appears in a claim (inside
a string literal, say) would wrongly suppress a genuine finding, but
that's judged the safer failure mode than the status quo of *always*
flagging an import a claim genuinely uses.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

from typing import Sequence

from notlob.bindings import (
    ClaimToRun, Listing, Loading, LintResult, ToolUnavailable,
    parse_source_map,
)
from notlob.bindings.python.assemble import (
    Layout, assemble, listing_imports, references_imports, root_package,
    root_refusal,
)
from notlob.bindings.python.runner import _resolve_python_interpreter
from notlob.graph import module_address
from notlob.model import Module


def lint_python(
    module: Module,
    claims: Sequence[ClaimToRun],
    *,
    root: Path | None = None,
    loading: Loading = Loading(),
    layout: Layout = Layout(),
) -> list[LintResult]:
    """Assemble *module*'s own file and run ruff; return a list of
    LintResults.

    *claims* are every claim and test of the module, which the assembled
    source leaves out: a name only one of them uses is not reported as an
    unused import.

    The file holds the imports *loading*'s listings bring, under the
    package of the project's *layout* (see module docstring). *root* is
    accepted for the kit's call shape.

    The findings begin with what Python makes of the project package
    itself (:func:`_root_findings`): the project's, not the module's,
    so every module of the project reports them.

    Raises ``ToolUnavailable`` when ruff cannot be found (ruff is a
    core notlob dependency, so this should not happen in a correct
    install).  Returns an empty list when the module produces no
    assembler output (nothing to check, so the tool is not needed).
    """
    generated = [line for listing in loading.listings
                 for line in listing_imports(listing, layout.package)]
    source = assemble(module, imports=generated)
    if not source:
        return []
    address = module_address(module.title)
    return [*_root_findings(layout, address), *_run_ruff(
        source, parse_source_map(source), address, _claim_text(claims),
        _listing_rows(module, loading.listings, layout.package))]


# ── Internals ─────────────────────────────────────────────────

def _root_findings(layout: Layout, address: str) -> list[LintResult]:
    """What lint says of the project package *layout* names (its
    heading's address), for the module at *address*: why Python refuses
    it (``root-refused``), or that it shadows a package installed on the
    interpreter tests run under (``root-installed``), which breaks only
    what imports that package."""
    if layout.package is None:
        return []
    refusal = root_refusal(layout.package)
    if refusal is not None:
        return [LintResult(
            address, "root-refused",
            f"the project package cannot be spelt in Python: {refusal}; "
            f"retitle the heading that names it")]
    name = root_package(layout.package)
    interpreter = _shadowed_on(name, layout.root_files())
    if interpreter is None:
        return []
    return [LintResult(
        address, "root-installed",
        f"the project package `{name}` shadows the `{name}` installed on "
        f"{interpreter}, for anything in the process that imports it")]


# argv: the root's name, then Layout.root_files(). See _shadowed_on.
_SHADOWS = ("import importlib.util, os, sys; "
            "sys.path = [p for p in sys.path if p]; "
            "spec = importlib.util.find_spec(sys.argv[1]); "
            "places = (spec and spec.submodule_search_locations) or []; "
            "own = bool(places) and all(any(os.path.isfile("
            "os.path.join(place, path)) for place in places) "
            "for path in sys.argv[2:]); "
            "print(spec is not None and not own)")


@functools.lru_cache(maxsize=None)
def _shadowed_on(name: str, files: tuple[str, ...]) -> str | None:
    """The interpreter tests run under, when a top-level *name* other
    than the working directory's is importable there and is not the
    project's own build, which would have all its *files* (paths below
    the root); None otherwise, or with no interpreter to ask. Asked
    once a process."""
    interpreter = _resolve_python_interpreter()
    if interpreter is None:
        return None
    try:
        proc = subprocess.run(
            [interpreter, "-c", _SHADOWS, name, *files],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return interpreter if proc.stdout.strip() == "True" else None


def _listing_rows(
    module: Module, listings: Sequence[Listing], package: str | None,
) -> dict[int, Listing]:
    """The rows of the assembled file the imports of *listings* are on,
    each with the listing it brings: they follow the ``#References``
    imports, as :func:`~notlob.bindings.python.assemble.assemble` puts
    them."""
    rows: dict[int, Listing] = {}
    row = len(references_imports(module).splitlines()) + 1
    for listing in listings:
        for line in listing_imports(listing, package):
            for _ in line.split("\n"):
                rows[row] = listing
                row += 1
    return rows


def _claim_text(claims: Sequence[ClaimToRun]) -> str:
    """Concatenated raw source of every one of *claims*: ``~example``,
    ``#Tests`` (bare assertions and named ``~test`` blocks),
    ``~property`` and ``~run`` (any mode) -- every claim-like block
    whose code ``assemble()`` leaves out of the linted source. Used only
    to check whether a name ruff considers unused is in fact used by
    one of them; see the module docstring.
    """
    return "\n".join("\n".join(claim.lines) for claim in claims)


_UNUSED_IMPORT_RE = re.compile(r"^`([\w.]+)` imported but unused")
_REDEFINED_RE = re.compile(r"^Redefinition of unused `(\w+)`")


def _is_unused_import_used_by_claim(message: str, claim_text: str) -> bool:
    """Whether an F401 *message*'s reported name appears in *claim_text*."""
    if not claim_text:
        return False
    m = _UNUSED_IMPORT_RE.match(message)
    if not m:
        return False
    local_name = m.group(1).rsplit(".", 1)[-1]
    return re.search(rf"\b{re.escape(local_name)}\b", claim_text) is not None


def _rebinding(diagnostic: dict, listing: Listing) -> str | None:
    """The message for *diagnostic*, on an import of *listing*, when it
    is the author's to fix (see module docstring); None for any other."""
    if diagnostic.get("code") != "F811" or diagnostic.get("fix"):
        return None
    m = _REDEFINED_RE.match(diagnostic.get("message") or "")
    name = m.group(1) if m else "a name"
    return (f"`{name}` from a #References import is bound again, to "
            f"{listing.address}'s own `{name}`, by its listing")


def _run_ruff(
    source:       str,
    source_map:   dict[int, str],
    fallback:     str,
    claim_text:   str = "",
    listing_rows: dict[int, Listing] | None = None,
) -> list[LintResult]:
    """Pipe *source* through ``ruff check`` and translate diagnostics.

    *fallback* is the address used when a finding's line isn't in
    *source_map*. An ``F401`` finding is dropped when the reported name
    is used by a claim in *claim_text*. A finding on one of
    *listing_rows*, a listing's import, is dropped unless it rebinds a
    ``#References`` import (see module docstring).

    Raises ``ToolUnavailable`` if ruff is not importable.  Returns an
    empty list when ruff runs but produces no diagnostics.
    """
    if importlib.util.find_spec("ruff") is None:
        raise ToolUnavailable(
            "ruff not found. Install ruff (a core notlob dependency)."
        )

    try:
        proc = subprocess.run(
            [
                sys.executable, "-m", "ruff",
                "check",
                "--output-format=json",
                "--stdin-filename=module.py",
                "-",
            ],
            input=source,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        raise ToolUnavailable(
            "ruff not found. Install ruff (a core notlob dependency)."
        )

    try:
        diagnostics: list[dict] = json.loads(proc.stdout)
    except (json.JSONDecodeError, ValueError):
        return []

    results: list[LintResult] = []
    for d in diagnostics:
        location = d.get("location", {})
        row = location.get("row", 1)
        col = location.get("column", 1)
        code    = d.get("code") or ""
        message = d.get("message") or ""

        if code == "F401" and _is_unused_import_used_by_claim(
            message, claim_text,
        ):
            continue
        listing = (listing_rows or {}).get(row)
        if listing is not None:
            message = _rebinding(d, listing)
            if message is None:
                continue
        addr = source_map.get(row, fallback)

        results.append(LintResult(
            address=addr,
            code=code,
            message=message,
            col=col,
        ))

    return results
