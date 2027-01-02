"""notlob.bindings — Language binding kit infrastructure.

A binding kit composes the language-specific callables needed by the
name-graph and claim runner.  Language is the primary axis; tool
components (property testing, test runner) are submodules within each
language package.

``ClaimResult`` and ``Status`` live here — not inside any language
binding — so that all runners share a common result type.

Usage::

    from notlob.bindings.python import kit
    enrich(graph, module, kit.extract_symbols)
    source = kit.assemble(module)
    claims = claims_to_run(graph, module_address(module.title))
    examples = [c for c in claims if c.kind == "EXAMPLE"]
    results = kit.init(package_graph).run_examples(
        module, examples, file_path=path, loading=loading)
"""

from __future__ import annotations

import re
import signal
import textwrap
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path, PurePosixPath
from typing import (
    TYPE_CHECKING, Any, Callable, Generator, NamedTuple, Sequence,
)

from ..model import CodeBlock, ImportLine, Module

if TYPE_CHECKING:
    from ..graph import NameGraph


# ── What a binding is handed to run ──────────────────────────
#
# notlob works out which claims and tests a module has, from its graph;
# a binding runs what it is handed and keeps everything about its
# language: assembling, splitting assertions, running, reporting.

@dataclass(frozen=True)
class ClaimToRun:
    """A claim or test of a module, as notlob found it, for a binding to
    run.

    address     The address its results are reported at: its own, for
                every kind, a run of bare assertions included (its address
                is positional, in the ``##group`` or ``#Tests`` it is
                written in).
    kind        ``"EXAMPLE"``, ``"PROPERTY"``, ``"RUN"``, ``"TEST"`` (a
                ``~test <name>``) or ``"TEST_LINES"`` (a run of bare
                assertions): a ``NodeKind`` name, as ``notlob.graph``
                imports this module.
    lines       Its lines, one for each line of the file; blank ones are
                kept. A claim's are dedented.
    first_line  The line of the file that ``lines[0]`` is on, or ``None``
                when it is not known.
    sigil_line  The line of its ``~sigil``; ``None`` for a run of bare
                assertions, which has none.
    name        The name of a named ``~property`` or ``~test``.
    mode        When a ``~run`` runs: ``"on-load"`` or ``"on-invocation"``
                (what a bare ``~run`` means).
    """
    address:    str
    kind:       str
    lines:      list[str]
    first_line: int | None
    sigil_line: int | None
    name:       str | None = None
    mode:       str | None = None


@dataclass(frozen=True)
class Listing:
    """What a needed listing brings the module that lists it.

    address  The listed module.
    names    What arrives bare (:meth:`notlob.graph.Scope.bare`).
    """
    address: str
    names:   tuple[str, ...]


@dataclass(frozen=True)
class ModuleToLoad:
    """A module whose code another needs, for a binding to load.

    module    The module, parsed.
    lob_path  The ``.lob`` file it is written in, when known.
    listings  What each of its needed listings brings it, in the order
              they are listed. A listing made only to cite is not here.
    """
    module:   Module
    lob_path: Path | None
    listings: tuple[Listing, ...]


@dataclass(frozen=True)
class Loading:
    """What a module runs with from the rest of its project, worked out
    once from the package graph (``notlob.project.loading_for``). Empty
    for a module in no project, which loads nothing.

    deps      The modules whose code the module's code needs, and what
              those need, dependencies first, each once.
    listings  What each of the module's own needed listings brings it,
              in the order they are listed.
    """
    deps:     tuple[ModuleToLoad, ...] = ()
    listings: tuple[Listing, ...]      = ()


@dataclass(frozen=True)
class SourceFile:
    """A file a binding writes for the modules it loads or builds.

    path    Where it goes, relative to the directory the files are
            written in.
    text    What it holds.
    module  The address of the module whose code it holds; None for a
            file that holds none, such as a Python package's empty
            ``__init__.py``.
    """
    path:   PurePosixPath
    text:   str
    module: str | None = None


def modules_of(deps: Sequence[ModuleToLoad]) -> list[Module]:
    """The modules of *deps*, for a binding that inlines them."""
    return [dep.module for dep in deps]


def inlined_build(
    build: Callable[..., str], extension: str,
) -> Callable[..., list[SourceFile]]:
    """A kit's ``build`` for a binding that inlines what a module needs
    into one file: *build* takes ``(module, claims, file_path, *, deps)``
    and returns the file's text, which is written at the module's slug
    (``roman/numerals`` is ``roman_numerals.<extension>``)."""
    def built(
        module:    Module,
        claims:    Sequence[ClaimToRun],
        file_path: Path | None = None,
        *,
        loading:   Loading = Loading(),
    ) -> list[SourceFile]:
        from ..graph import module_address
        source = build(module, claims, file_path, deps=loading.deps)
        if not source:
            return []
        address = module_address(module.title)
        slug = address.replace("/", "_")
        return [SourceFile(PurePosixPath(f"{slug}.{extension}"), source,
                           address)]
    built.__doc__ = build.__doc__
    return built


# ── Claim result types ────────────────────────────────────────
#
# Shared by all language runners so that commands.py can handle
# results uniformly regardless of which binding produced them.

class Status(Enum):
    PASS  = auto()
    FAIL  = auto()
    ERROR = auto()
    SKIP  = auto()   # claim type not supported by this binding


class Submitted(NamedTuple):
    """One assertion, or one property, a runner gave its harness to run:
    what the harness is held to report on.

    address      where its result is reported
    line         what is reported for it: the assertion, or a property's
                 sigil
    source_line  the line of the file it is on, or ``None`` when unknown
    """
    address:     str
    line:        str
    source_line: int | None


class ToolUnavailable(Exception):
    """Raised when a binding declares a lint or compile step but its tool
    is absent.

    A binding may legitimately have neither (``BindingKit.lint`` or
    ``BindingKit.compile`` is ``None``) — that is not an error.  But when
    one *is* set, the underlying tool (ruff, hlint, tsc, ...) is part of
    the test contract: if it cannot be found, ``notlob test`` fails loudly
    rather than silently skipping the check and reporting a false pass.
    Mirrors how the claim runner errors when its runtime is missing.
    """


@dataclass(frozen=True)
class ClaimResult:
    """The outcome of evaluating one assertion line.

    address  Claim address: containing_addr#example#n
    line     The source assertion text (without leading 'assert ')
    status   PASS, FAIL, ERROR, or SKIP
    left     Evaluated left-hand side  (FAIL only; None otherwise)
    right    Evaluated right-hand side (FAIL only; None otherwise)
    error    Exception raised or message (ERROR/FAIL only; None
             otherwise)
    """
    address: str
    line:    str
    status:  Status
    left:    Any              = None
    right:   Any              = None
    error:   Exception | None = None
    source_line: int | None   = None
    file_path: str | None     = None


# ── A harness that stopped ────────────────────────────────────
#
# A runner puts the claims it is handed in one child process and reads
# its results back from the child's output. The child is the thing that
# can stop part-way, so what it managed to say is not the whole story:
# every runner sets the results it read against the claims it gave, and
# that is done here, once.

def stop_reason(stderr: str, returncode: int) -> str:
    """How a harness ended, then what it said on stderr. The harness
    cannot be relied on to say how: it may be killed, or exit without
    a word."""
    if returncode < 0:
        try:
            how = f"killed by signal {signal.Signals(-returncode).name}"
        except ValueError:
            how = f"killed by signal {-returncode}"
    else:
        how = f"exited with code {returncode}"
    text = stderr.strip()
    return f"{how}\n{text}" if text else how


def _at_line(source_line: int | None) -> str:
    return f", line {source_line}" if source_line is not None else ""


def reconcile(
    results: Sequence[ClaimResult],
    expected: Sequence[Submitted],
    stderr: str,
    returncode: int,
    file_path: str | None,
    *,
    running: bool = False,
) -> list[ClaimResult]:
    """*results*, the ones a harness reported, with an ERROR for every
    claim it did not, and one for a run that did not end cleanly.

    *expected* is each claim the harness was given, in order; *results*
    holds one result for each of the first of them. *running* says the
    harness began a claim and never gave its result: that claim is an
    ERROR with the reason the run ended, and each one after it, which
    never ran, is an ERROR saying so. A claim that vanished from the
    report would count as neither passing nor failing, and a run whose
    last reported claim passed would come out green.

    A harness exits 0 whether or not claims fail, so a run that
    reported every claim and still did not exit 0 is one more ERROR,
    at the last claim's address, line ``<harness>``.
    """
    got = list(results)
    unreported = list(expected[len(got):])
    reason = stop_reason(stderr, returncode)
    where = None
    if running and unreported:
        claim = unreported.pop(0)
        got.append(ClaimResult(
            address=claim.address, line=claim.line, status=Status.ERROR,
            error=RuntimeError(reason),
            source_line=claim.source_line, file_path=file_path,
        ))
        where = f"at {claim.address}{_at_line(claim.source_line)}"
    elif unreported and got:
        where = f"after {got[-1].address}{_at_line(got[-1].source_line)}"
    elif unreported:
        where = "before the first claim"

    lines = reason.splitlines()
    short = lines[0] if len(lines) == 1 else f"{lines[0]}: {lines[-1]}"
    for claim in unreported:
        got.append(ClaimResult(
            address=claim.address, line=claim.line, status=Status.ERROR,
            error=RuntimeError(
                f"not run: the harness stopped {where} ({short})"),
            source_line=claim.source_line, file_path=file_path,
        ))

    if expected and not unreported and not running and returncode != 0:
        last = expected[-1]
        got.append(ClaimResult(
            address=last.address, line="<harness>", status=Status.ERROR,
            error=RuntimeError(
                "every claim was reported, but the harness did not exit "
                f"cleanly: {reason}"),
            source_line=last.source_line, file_path=file_path,
        ))
    return got


# ── What a binding cuts from the source ──────────────────────
#
# A line in notlob is a line of the .lob file. An extractor never sees
# the file, so what it returns numbers lines relative to what it was
# given, 1-based, and says so in the field's name; the graph turns them
# into file lines.

@dataclass(frozen=True)
class SourceSlice:
    """A piece of a .lob file cut by a rule other than the grammar's,
    such as the bound language's: an import statement, a symbol's text.

    text        The text, dedented.
    first_line  The line of the file its first line is on, None when it
                is not known.
    """
    text:       str
    first_line: int | None

    @property
    def last_line(self) -> int | None:
        """The line of the file its last line is on."""
        return (None if self.first_line is None
                else self.first_line + self.text.count("\n"))

    def file_line(self, relative_line: int) -> int | None:
        """The line of the file that line *relative_line* of the text is
        on."""
        return (None if self.first_line is None
                else self.first_line + relative_line - 1)


@dataclass
class SymbolInfo:
    """A symbol extracted from a code block.

    name                 The top-level defined name (function, class,
                         variable).
    source               The dedented source text for that definition,
                         or None when the extractor cannot supply a
                         precise slice.
    first_relative_line  The first line of the definition, relative to
                         the lines the extractor was given; None when
                         not supplied.
    last_relative_line   Its last non-blank line, in the same terms.

    A binding that leaves the lines unset still works: the graph keeps
    *source* on the symbol's node, as it has no lines to read it by.
    """
    name:                str
    source:              str | None = None
    first_relative_line: int | None = None
    last_relative_line:  int | None = None


#: Callable that maps indented code lines to SymbolInfo objects.
Extractor = Callable[[Sequence[str]], list[SymbolInfo]]


@dataclass(frozen=True, order=True)
class NameUse:
    """A name some code refers to, on one line of it.

    name           The name as the code writes it.
    relative_line  The line it is on, relative to the text the extractor
                   was given.
    attributes     The attributes taken of it in turn, as a qualified
                   use takes them: ``("corpus", "load_play")`` for
                   ``gutenberg.corpus.load_play``. Empty for a bare use,
                   and for a binding that does not report them.
    imported       True for a path an import statement names, which
                   the name and attributes spell
                   (``from notlob_vids.board import height`` is
                   ``notlob_vids`` with ``("board", "height")``).
    """
    name:          str
    relative_line: int
    attributes:    tuple[str, ...] = ()
    imported:      bool            = False


#: Callable that returns statically visible symbol references from source text.
#: Takes dedented source text (a single definition or whole block); returns
#: a NameUse for every line a name is used on, once for each line and
#: run of attributes taken of it, and one for each path an import names.
#: Builtins and stdlib names should be excluded where detectable.
#: Returns an empty list when static analysis is not possible.
CallExtractor = Callable[[str], list[NameUse]]

#: Callable that spells a module's address, under its project's package,
#: as the language's code names it: the names a qualified use takes in
#: turn. The package is the address of the project's ``binding.lob``
#: heading (:func:`notlob.graph.package_address`), and the binding spells
#: it in its own convention: in Python, ``("notlob/vids",
#: "board")`` is ``("notlob_vids", "board")``. None where the language
#: cannot name the package or the address.
Qualifier = Callable[[str, str], tuple[str, ...] | None]

#: Callable that makes the kit for one project from a binding's kit and
#: the project's package graph (see ``BindingKit.init_project``).
ProjectInit = Callable[["BindingKit", "NameGraph"], "BindingKit"]

#: Callable that assembles a Module into one executable string.
Assembler = Callable[[Module], str]

#: Callable that splits the import lines of ``#References`` (the lines that
#: list no module, blank ones included) into statements: where one ends is
#: the bound language's rule. Gives each statement as a SourceSlice.
ImportSplitter = Callable[[Sequence[ImportLine]], list[SourceSlice]]


def default_split_imports(
    lines: Sequence[ImportLine],
) -> list[SourceSlice]:
    """One statement for each non-blank line: what a binding that does not
    say where a statement ends gets."""
    return [SourceSlice(line.text.strip(), line.line) for line in lines
            if line.text.strip()]


# ── Binding kit ───────────────────────────────────────────────

@dataclass
class BindingKit:
    """The extension contract for a notlob language binding.

    A binding is a Python package (or module) that exposes a ``kit``
    instance of this class and an ``extract_symbols`` callable.  It is
    registered under the ``"notlob.bindings"`` entry-point group, keyed
    by the language identifier that appears in ``~language`` declarations:

        [project.entry-points."notlob.bindings"]
        rust = "my_notlob_rust_binding"

    The three built-in bindings (``python``, ``haskell``,
    ``typescript``) are registered the same way in notlob's own
    ``pyproject.toml``.

    A binding documents itself in a ``BINDING.md`` in its package
    directory; ``notlob docs`` writes it out as ``BINDING-<language>.md``.
    This is optional and not part of the kit's fields.

    Fields
    ------
    extract_symbols  Symbol extraction: code lines → names.
    extract_calls    Call extraction: source text → a NameUse for every
                     line a name is used on, and for every path an
                     import names (``#References``' import lines are
                     read with it too).
                     Returns statically visible references only; dynamic
                     calls (eval, getattr, method dispatch) are invisible
                     by design.  ``None`` when the binding does not
                     implement static call analysis.
    assemble         Code assembly: Module → executable string.
    run_examples     (module, claims, *, file_path=None, root=None,
                     loading=Loading()) -> list[ClaimResult]
    run_properties   (module, claims, *, file_path=None, root=None,
                     loading=Loading()) -> list[ClaimResult]
    run_tests        (module, claims, *, file_path=None, root=None,
                     loading=Loading()) -> list[ClaimResult]
    lint             (module, claims, *, root=None, loading=Loading())
                     -> list[LintResult], or None when the binding does
                     not support static analysis.
    compile          (module, claims, *, root=None)
                     -> list[CompileError], the language's own check that
                     the code compiles, for a binding whose runner skips
                     it (TypeScript's tsx does not type-check). None when
                     the runner compiles the code itself, as Python's and
                     GHC's do. A module with compile errors runs no
                     claims and has failed.
    extension        File extension for build artifacts (e.g. ``"py"``,
                     ``"hs"``, ``"ts"``).
    comment_prefix   Location-comment prefix used in assembled/build
                     output (e.g. ``"#"``, ``"--"``, ``"//"``).
    build            (module, claims, file_path=None, *,
                     loading=Loading()) -> list[SourceFile], the files of
                     the module's build, used by ``notlob build`` and
                     ``notlob run``: its own and, for a binding that
                     writes a file per module, those of the modules it
                     needs. Empty when the module has no code. None when
                     the binding doesn't support it.
    complete_references
                     True when ``extract_calls`` reports every name the
                     code refers to (not only calls), outside strings and
                     comments.  Loading follows use only for a binding
                     that sets this: a listed module whose names the
                     code does not refer to is then a citation and is not
                     loaded.  False (the default) means use cannot be
                     determined, and every listing except one of a
                     descendant module is loaded.
    split_imports    (lines) -> list[SourceSlice]: the import
                     statements in the lines of ``#References`` that list
                     no module (see :data:`ImportSplitter`), by the
                     language's own rule for where a statement ends. The
                     default is one statement for each non-blank line, so
                     a binding that does not say keeps working.
    qualifier        (package, address) -> the names that spell it in
                     code (see :data:`Qualifier`), for resolving a
                     qualified use such as
                     ``notlob_vids.board.height``. None when
                     the binding has no qualified access yet: a use is
                     then resolved by its name alone.
    init_project     (kit, graph) -> BindingKit (see :data:`ProjectInit`):
                     the kit for one project, for a binding that needs to
                     know something of the whole project, worked out from
                     its package graph. notlob calls it through
                     :meth:`init` before running, testing, linting or
                     building a module, and uses the kit it returns. None
                     when the binding needs nothing of the project beyond
                     what each call is handed.

    ``claims`` is a list of :class:`ClaimToRun`: the claims and tests of
    *module* that notlob found, which the binding runs. notlob collects
    them from the module's graph, wherever they are written (the body,
    subheadings, an ``#Appendix``, ``#Tests``), and gives each callable
    only the kinds it runs: ``"EXAMPLE"`` claims to ``run_examples``,
    ``"PROPERTY"`` to ``run_properties``, ``"TEST"`` and ``"TEST_LINES"``
    to ``run_tests``, ``"RUN"`` to ``build``, and all of them to ``lint``.
    *module* stays for assembly. A binding keeps everything about its
    language: assembling code, splitting a claim into assertions, running,
    reporting.

    ``root`` is the project root (a ``Path``), or ``None`` without a
    project, given to ``run_examples``, ``run_properties`` and
    ``run_tests`` as ``lint`` has it: a binding that finds its toolchain
    in the project reads it (TypeScript's ``node_modules``), and the
    others accept it.

    ``loading`` is a :class:`Loading`: what *module* runs with from the
    rest of its project. notlob works it out from the package graph
    (``notlob.project.loading_for``); ``run_examples``,
    ``run_properties``, ``run_tests`` and ``build`` load its modules and
    load nothing else themselves. A binding that imports writes a file
    for each of its ``deps`` and imports the module's ``listings``; one
    that inlines reads only ``deps``. ``lint`` is given it too, to lint
    the module's file as it runs. It is empty when there is no project
    to load from.

    Runner, lint and compile callables are typed as Callable[..., list]
    to avoid a circular import; element types are ClaimResult,
    LintResult and CompileError respectively.
    """
    extract_symbols: Extractor
    assemble:        Assembler
    run_examples:    Callable[..., list]
    run_properties:  Callable[..., list]
    run_tests:       Callable[..., list]
    lint:            Callable[..., list] | None = None
    compile:         Callable[..., list] | None = None
    extract_calls:   CallExtractor       | None = None
    extension:       str                        = "py"
    comment_prefix:  str                        = "#"
    build:           Callable[..., list] | None = None
    complete_references: bool                   = False
    split_imports:   ImportSplitter             = default_split_imports
    qualifier:       Qualifier           | None = None
    init_project:    ProjectInit         | None = None

    def init(self, graph: NameGraph) -> BindingKit:
        """The kit to use for the project whose package graph is *graph*
        (the module's own graph, for a file in no project): what
        ``init_project`` makes of this kit, or this kit unchanged."""
        if self.init_project is None:
            return self
        return self.init_project(self, graph)


# ── Lint result type ──────────────────────────────────────────

@dataclass(frozen=True)
class LintResult:
    """A lint diagnostic from a static analysis tool.

    address  Section address, e.g. 'roman/numerals#Decoding'
    code     Rule code, e.g. 'E501' or 'F401'
    message  Human-readable diagnostic message
    col      Column number (1-based)
    """
    address: str
    code:    str
    message: str
    col:     int = 1


@dataclass(frozen=True)
class CompileError:
    """The language's refusal of the code, e.g. a tsc type error. Unlike a
    lint finding it stops the module: its claims are not run.

    address  Section address, e.g. 'roman/numerals#Decoding'
    code     The compiler's code, e.g. 'TS2322'
    message  Human-readable diagnostic message
    col      Column number (1-based)
    """
    address: str
    code:    str
    message: str
    col:     int = 1


# ── Shared assembler utilities ───────────────────────────────

def collect_blocks(body: list) -> list[str]:
    """Return dedented, stripped text for each CodeBlock in *body*."""
    result = []
    for item in body:
        if isinstance(item, CodeBlock):
            text = textwrap.dedent("\n".join(item.lines)).strip()
            if text:
                result.append(text)
    return result


def assemble_section(
    comment: str, blocks: list[str], blank_lines: int = 1,
) -> str:
    """Join a location comment and its code blocks.

    The comment is glued to the first block (no blank line between
    them); subsequent blocks are separated by *blank_lines* blank
    lines (default 1). Python's assembler passes 2 to match PEP8/
    isort's "two blank lines between top-level definitions"
    convention; Haskell and TypeScript have no equivalent convention
    and use the default.
    """
    first, *rest = blocks
    head = f"{comment}\n{first}"
    if rest:
        sep = "\n" * (blank_lines + 1)
        return head + sep + sep.join(rest)
    return head


# ── Shared ~run collection ───────────────────────────────────

def run_bodies(claims: Sequence[ClaimToRun]) -> tuple[list[str], list[str]]:
    """Return ``(on_load_bodies, on_invocation_bodies)`` -- dedented,
    stripped text for each ``~run`` in *claims*, grouped by its mode and
    preserving document order within each group.

    A bare ``~run`` is ``on-invocation`` -- the notlob equivalent of
    ``if __name__ == "__main__":`` (see DESIGN.md). ``~run on-load``
    fires unconditionally whenever the built artifact is loaded at all,
    not just when it's the entry point. What each binding's ``build()``
    does with that distinction -- or whether it supports ``on-load`` at
    all -- is entirely up to that binding.
    """
    on_load: list[str] = []
    on_invocation: list[str] = []
    for claim in claims:
        if claim.kind != "RUN":
            continue
        text = textwrap.dedent("\n".join(claim.lines)).strip()
        if not text:
            continue
        (on_load if claim.mode == "on-load" else on_invocation).append(text)
    return on_load, on_invocation


def iter_assertions(
    lines: list[str],
    is_complete: Callable[[str], bool] | None = None,
) -> Generator[tuple[str, int], None, None]:
    """Yield ``(expression, line_offset)`` from raw claim lines.

    *line_offset* is the 0-based index within *lines* where the
    assertion starts.

    When *is_complete* is provided, multi-line expressions (unclosed
    brackets spanning several lines) are buffered and joined before
    yielding.  When ``None``, each non-blank line is a separate
    assertion (suitable for languages without multi-line expressions).
    """
    if is_complete is None:
        for i, raw in enumerate(lines):
            stripped = raw.strip()
            if stripped:
                yield stripped, i
        return

    buffer: list[str] = []
    start_offset = 0
    for i, raw in enumerate(lines):
        stripped = raw.strip()
        if not stripped:
            continue
        if not buffer:
            start_offset = i
        buffer.append(stripped)
        joined = "\n".join(buffer)
        if is_complete(joined):
            yield joined, start_offset
            buffer = []
    if buffer:
        yield "\n".join(buffer), start_offset


def parse_source_map(
    assembled_src: str,
    comment_prefix: str = "#",
) -> dict[int, str]:
    """Map 1-based line numbers to section addresses.

    Scans *assembled_src* for location comments of the form
    ``<comment_prefix> <address>`` and returns a dict mapping each
    executable line to its containing section address.

    Lines before the first address marker are assigned to the first
    address seen, so import-level diagnostics are attributed to
    the module section.
    """
    pat = re.compile(
        r'^' + re.escape(comment_prefix)
        + r' ([a-z][a-z0-9/_-]*(?:#[^\n]*)?)$'
    )
    lines = assembled_src.splitlines()
    result: dict[int, str] = {}
    current: str | None = None
    pending: list[int] = []

    for lineno, line in enumerate(lines, 1):
        m = pat.match(line)
        if m:
            addr = m.group(1)
            if current is None:
                for pending_lineno in pending:
                    result[pending_lineno] = addr
                pending = []
            current = addr
        else:
            if current is not None:
                result[lineno] = current
            else:
                pending.append(lineno)

    return result
