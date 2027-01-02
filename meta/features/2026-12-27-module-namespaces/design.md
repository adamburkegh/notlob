# Module namespaces: the import made consistent

**Status:** in progress (Adam, 2026-12-27): slices 1–3 done, slice 4
under way and redesigned for the root package (2026-12-31), to ship
as one piece. 0.6.1 was cut before it. Not necessarily breaking
for existing code (Adam), but the edges are subtle: see *What can change
for existing code*.
**Origin:** `meta/features/2026-12-24-prose-as-data/`, which needs it
before code can reach another module's sections, and waits until this
is bedded down in every binding.

## The problem

The listing in `#References` is the import. Today it works like Python's
`from corpus import *`: a listed module's top-level names arrive bare
(LANGUAGE.md, *Lob-ref*), and each binding inlines what a module needs
into one namespace. That is notlob's quirk, and it has two faults:

* **Silent clashes.** No check was found for a bare name that two listed
  modules both define. In Python the later definition silently wins.
* **Hijacking.** If a module and one it lists both define `parse`, the
  listed module's own code that calls `parse` gets the local one. A
  qualified name alone does not cure this. Shown by
  `tests/test_module_namespaces.py` (2026-12-27), whose `Base.use`
  calls `parse` and whose `Top` lists `Base` and defines its own:
  * **Python:** hijacked silently; `use()` gives `'top'`.
  * **TypeScript:** tsx alone, which runs without type checking,
    hijacks: `use()` gives `'top'`. `tsc` refuses the two `parse`
    (`TS2393 Duplicate function implementation`), which is a compile
    error, so no claim runs: loud, like Haskell, and blaming the wrong
    thing in the same way.
  * **Haskell:** GHC rejects the two `parse` in the one inlined module,
    so the claim is an `ERROR`: loud, but blaming the wrong thing.

Prose as data makes the first worse: headings repeat across modules far
more than symbols do (`##Overview`, `##Examples`, a `##Setting` in every
scene).

## Decided

**One mechanism for everything a listing brings**, symbols and (later)
sections alike, on the structure Python and Haskell already give
(Adam, 2026-12-27). A listed module's names can be used qualified or
unqualified, and a conflict requires qualification:

* `load_play` and `gutenberg.corpus.load_play` both reach the function.
* A bare use of a name that more than one listed module defines is an
  error naming them, and the author qualifies it.
* A name the module defines itself shadows a listed module's name of
  the same name; qualifying reaches the listed one. This was first
  decided the Haskell way, ambiguous (Adam, 2026-12-27), and reversed
  the same day (Adam, option B) when slice 3 met the rule of
  `meta/bugs/2026-10-22-mutual-references/`: need is "less names A
  defines itself", so that a module listed only to cite it constrains
  nothing in the lister (`tests/test_mutual_refs.py`, property 6).
  Listing is free; the Haskell rule would have made a citation cost.

**Each module gets a namespace of its own** (Adam: putting everything in
one namespace was probably the easy way for early versions, an
implementation detail that won't scale).

**Python: a file for each module** (Adam, 2026-12-28). The single-file
build was a convenience of early versions, a by-product of inlining.
Files are what a project grows into, and they make troubleshooting
(a traceback names `gutenberg/corpus.py`) and exporting a library
easier. Keeping one file with a namespace for each module inside it
would mean running each module's code from an embedded string, a loader
written to imitate Python's: rejected as overcomplicated (Adam). See
*Per binding*.

**The ambiguity check is the graph's.** It knows each module's
top-level names and its listings, and none of that depends on the
binding.

**Uses resolve through scope** (Adam, 2026-12-27). A use is looked up
level by level and stops at the first level that defines the name:

1. the local scope: parameters, locals, comprehension variables;
2. the module's own top-level names;
3. the names of the modules it lists, where two that meet are
   ambiguous.

Level 1 is the binding's: it reports a name only where the name is free
in its scope. For Python the compiler says so: the names its code loads
from the module's globals (`LOAD_NAME`, `LOAD_GLOBAL`). `symtable` was
the first thought, but on 3.12 it folds a list comprehension into its
enclosing scope, so a module-level `[parse for parse in xs]` reads as a
module name (probe, 2026-12-27). Levels 2 and 3 are the graph's
(`add_uses_edges`): it resolves each use to the one definition it
means, or to the ambiguity, and records that as `USES` edges, so the
ambiguity check, need, the `imports` check and the `uses` queries all
read one answer. A qualified use (`base.parse`) resolves in the same
place once qualification exists.

Before slice 3 neither was done: Python's `extract_calls` reported
every name load, so `def apply(parse): return parse()` used every
top-level `parse`, and `add_uses_edges` matched each name to every
symbol of that name in the project, listed or not, leaving each
consumer to filter by listing afterwards.

## The likely shape

A binding translates a listing into its language's own import, and each
notlob module becomes a module of that language:

* **Python:** in a project whose `binding.lob` is `#Gutenberg`, listing
  `#Gutenberg Corpus` is both `import gutenberg.gutenberg.corpus` and
  `from gutenberg.gutenberg.corpus import load_play, ...`, naming what
  the graph says the module defines (see *What arrives bare* below for
  why not `*`, and *The root package* for the first `gutenberg`).
* **TypeScript:** an ES module with its exports.
* **Haskell:** a real module and a plain `import`, whose own ambiguity
  rule is the one decided above for two listings.

Each binding imports, by name, only the names the lister does not
define itself, so the language agrees that the module's own name
shadows: Haskell and TypeScript would otherwise reject the clash
(GHC's "Ambiguous occurrence", TS2440), and Python would let whichever
binding came later win.

The language then gives qualified access and separate namespaces for
free, and the graph's check covers the languages that would let a clash
pass (Python does: a later import silently rebinds an earlier one).

## The root package

**Decided** (Adam, 2026-12-31), after stage 3 met the standard
library. Writing each module's file at its address made the first part
of every address a top-level Python name, in the one table Python does
not scope: the names in `sys.modules`, shared with the standard library
and everything installed. Two test fixtures sit at `math/` and could not
import (`'math' is not a package`); a module at `json/utils` replaced
the standard `json` for the whole process, silently
(`var/test_stdlib_root_probe.py`).

So every module goes under one package for the project, named by the
heading of `binding.lob`, and below it the Python path follows the
address, as Java and Python lay out a library:

```
 binding.lob: #Notlob Vids          root: notlob_vids

 source (project root)              Python
 ------------------------------     ----------------------------------
                                    notlob_vids/__init__.py   empty
 board.lob                          notlob_vids/board.py
 score.lob                          notlob_vids/score.py
 notlob/vids.lob                    notlob_vids/notlob/__init__.py
                                    notlob_vids/notlob/vids.py

 sys.modules
   pandas, json, ...                theirs: untouched
   notlob_vids                      the one name the project adds
   notlob_vids.board, ...           below it, the project's own
```

* **Only the root meets the outside.** The two fixtures would be
  `p.math.utils` under their test project's `#P`, and simply work.
* **Code qualifies with the root**: `notlob_vids.board.height()`. Bare
  uses are unchanged. The extra step of naming buys freedom from
  ambiguity, and it falls where an author qualifies, mostly to settle
  one. `board.height()` alone does not resolve.
* **Shorter forms are the language's own aliasing**, written in
  `#References`, with no notlob grammar (Adam):

  ```
  #References
      #Board
      from notlob_vids.board import height
      import notlob_vids.board as board
  ```

  So the graph reads import lines, but only as far as which module
  each names: the binding reports the dotted paths an import statement
  imports (Python: `ast`, over the lines `split_imports` already
  separates), the qualifier resolves them as it does a qualified use,
  and the `IMPORT` node gets a `USES` edge to each project module (and
  symbol) it names. That makes the module needed. Without it,
  `board.height()` leaves `#Board` unneeded, its file unwritten, and
  the author's import failing.

  The local names an import binds stay the binding's (Adam,
  2026-12-31: we had waded too deep into executable code). The graph
  holds no alias, and a use through one (`b.height()` after
  `import notlob_vids.board as b`) resolves to nothing: the import line
  has already made `#Board` needed, so only `notlob graph`'s detail is
  lost, not loading.
* **An import of a project module needs its listing** (Adam: it pushes
  developers back to treating the notlob modules as primary). Without
  one it is an `[imports]` error, whose message says to list the
  heading, the import saying only how to spell it in code. The pair
  will look redundant to a Python reader; the error explains it the
  first time. It appears only where an author aliases: where bare names
  do, the listing alone is enough, as now.
* **An import and a listing that bind one name to different things**
  are incoherent, a bug rather than a feature (Adam). They are two
  Python imports rebinding one name, so finding them is the binding's
  job, not the graph's (Adam, 2026-12-31, reversing a `check` error).
  The same symbol bound twice is fine. The listing imports come after
  the author's and bring every name the listed module defines, so the
  listing's binding would silently win: an author's
  `from math import sqrt` loses to a listed module's own `sqrt`. Python
  reports it as a lint rule, ruff's `F811`, not a parser of its own
  (Adam, 2027-01-01: avoid building gutter parsers in the binding). Lint
  is handed `loading` and lints the module's file as it runs, listing
  imports included (*Lint, aside*).
* **A qualified use of a listed module's path needs that module,**
  whatever name follows it. A wrapper that re-exports with `*` defines
  names the graph cannot see, and `pandas.DataFrame` through it still
  names the module.
* **An anonymous file** (no `binding.lob`) takes its root from its own
  heading. It loads nothing, so the root names only its build output.

**The root's spelling is the binding's** (Adam: it may have to vary by
binding). notlob owns the heading's words; each kit spells them in its
language's convention, so an exported library has a name in each:

```
 heading          Python          Haskell         TypeScript
 #Notlob Vids     notlob_vids     NotlobVids      notlob-vids
 #Gutenberg       gutenberg       Gutenberg       gutenberg
```

The kit's qualifier spells the root and the address together, and
returns nothing where its language cannot (`#3D Tools` in Python): an
error from the binding, as for an address that is not a Python path. A
root that is a standard-library name is the same error, decided
statically by `sys.stdlib_module_names`, built-ins included.

**The root's findings are Python's lint** (Adam, 2027-01-01, revising
2026-12-31's `notlob check`). They are facts about the language and the
interpreter, not about the document, the same line the import lines
drew: how a heading is spelt, the standard library, what is installed.
Only the target interpreter knows what is installed, so lint asks the
one tests run under (the binding's `PATH`-resolved interpreter) whether
`find_spec` finds the root, once a process for each root:

```
 binding.lob    lint (test, build)                 running code
 -----------    -------------------------------    --------------------
 #3D Tools      not a Python name                  binding error
 #Math          standard library                   binding error
 #Pandas        shadows the installed pandas       runs; the hazard is
                on this interpreter                what lint reported
```

For the first two lint says why the binding refuses the root, which
the error at run time does not. The third breaks nothing until
something in the process imports pandas, and a project of pandas
helpers might never do so; as with `~run on-load` in a dependency, it
is judged once it runs. Its answer depends on the machine rather than
the source, so the finding names the interpreter it asked.

The cost: lint runs for each module, and the root is the project's, so
every module reports it, and `notlob check` alone does not.

**The project's own build installed is no finding** (Adam,
2027-01-01): `pip install -e` of the build output is the usual way to
develop a library, and the use is not to be excluded. Lint cannot know
the build directory (each `notlob build -o` chooses it) and a copy
install is not there anyway, so the probe tells them apart by the
modules: the installed root is the project's when it has a file for
every module the project has (`board.py` or `board/__init__.py`, as
build lays them out), found without importing it. An older build
missing a newer module is still reported, fairly: the project shadows
it. Marking the build was the alternative, but it changes what build
emits, and a copy install can drop a file that is not Python.

**The alternative was `notlob check`**, through a kit hook
(`check_project(graph) -> list[Finding]`) registered as a `binding`
check, much as `init_project` is a hook. Not taken now, because lint is
already the binding's channel and needs no new interface, but such a
hook is not out of the question should a binding have findings about a
whole project that lint cannot make (Adam).

notlob's own output (errors, `notlob graph`, prose) speaks in headings,
never spellings. Haskell's acronyms (`TSMedia` or `TsMedia`) are slice
6's. TypeScript imports by relative path, so its root is a directory,
to confirm against Curtain in slice 5.

**Deliberate shadowing needs no language change** (Adam). A module that
wraps pandas for the whole process does it the Python way, under the
root like any other module:

```
#Pandas Fixes                          notlob_vids/pandas_fixes.py

    from pandas import *
    import sys

    def read_csv(path, **kw):
        ...the workaround, then _real.read_csv(...)

    sys.modules["pandas"] = sys.modules[__name__]

---
#References
    import pandas as _real
```

and a module that wants it in place imports it first:

```
#References
    #Pandas Fixes
    import notlob_vids.pandas_fixes
    import seaborn
```

Two things make that work, both following from the above:

* **An import line naming a listed project module makes it needed**, so
  its file is written. An explicit import is the way to run a module's
  top-level code, and LANGUAGE.md's "do not list one in the hope of
  running its top-level code; use it" changes to say so.
* **`#References` imports keep the author's order**, as they pass
  through verbatim, so seaborn gets the fixes. The listing imports come
  after them.

The rest is Python's usual fragility, for the Python `BINDING.md`: what
imported pandas first keeps the real one, and its submodules stay real.
Decorating pandas for the project's own modules alone needs none of
this: a `#Pandas Fixes` that its listers list and use, whose own
`import pandas` finds the real one, because its name is
`notlob_vids.pandas_fixes`.

**The cost.** A title prefixed with the project's own name stutters:
`#Gutenberg Corpus` under `#Gutenberg` is `gutenberg.gutenberg.corpus`,
in code as in paths. Three of the four example projects prefix. The
programmer controls it, by the heading or by the titles; notlob-vids's
unprefixed titles are the style this makes natural.

**Rejected on the way:**

* **Flat**, addresses as top-level names (the design before this):
  every address's first part meets the outside, and a parent namespace
  for a library means prefixing every title (`#Notlob-Vids Board`),
  which "sucks when using it as a library" (Adam).
* **Merged**, the heading taken as an address, so `#Gutenberg` over
  `gutenberg/corpus` gives `gutenberg.corpus` with no stutter. Two
  modules could land on one file (`board.lob`, and a
  `notlob/vids/board.lob` titled `#Notlob Vids Board`, both as
  `notlob/vids/board.py`, Adam's catch), and a traceback's path would
  no longer lead back to its `.lob` file.
* **A stand-in declaration** in `binding.lob` (`~shadows pandas`):
  unneeded once the alias turned out to be the author's own Python.

## What can change for existing code

Bare names keep working, so most code is untouched. The edges:

* **The hijack goes away.** Only code that relied on it changes, and
  that code depended on a bug.
* **New ambiguity errors**, where a used bare name is defined by two
  listed modules and not by the module itself. Slice 2 ran the check
  over `examples/` and notlob-vids and found none.
* **Need and `imports` follow resolved uses.** A listing "used" today
  only through a local of the same name stops being used: it is no
  longer loaded, and if nothing else uses or cites it, it is an
  `[imports]` error. A false cycle of need made the same way goes away.
* **What arrives bare.** Today a listing brings the listed module's own
  top-level names, underscored ones included, and not what it imports
  (Python BINDING.md). Python's `import *` would differ both ways: it
  brings the module's imports and drops `_` names. To keep today's set,
  a binding imports the names the graph says the module defines, by
  name, rather than `*`.
* **Rebinding a listed module's global.** In one namespace, a module
  that reassigns a name a listed module defines changes it for that
  module too. With separate namespaces it changes only its own copy,
  which is what shadowing says it reads. Rare.
* **Build output.** Python's build writes modules that import each
  other, each at its address under the root
  (`gutenberg/gutenberg/corpus.py`) rather than one file named by slug
  (`gutenberg_corpus.py`) with its dependencies inlined; a build of one
  module writes the modules it needs too.
  This changes what an `~on-build` hook receives, and may need a
  `build_manifest.json` version bump. TypeScript's and Haskell's are
  their slices' design (Curtain's bundling is TypeScript's).
* **`__file__`.** In a test run each module's `__file__` is its `.lob`
  file, a dependency's included; today a dependency sees the harness's
  path. A build's is the `.py` file's own.

## Open

### The qualifier

Decided (2026-12-31): the root and the full module path
(`notlob_vids.board.height`), the only form that cannot itself clash.
A shorter alias is the language's own import in `#References`, not
syntax on the listing line; see *The root package*.

### Per binding

How each binding makes its modules real: what TypeScript's `tsc` and
esbuild need to see, and how `runghc` finds Haskell's, are those
slices' design. Python's, for slice 4 (proposed 2026-12-28, for Adam to
review before code):

* **A module is a file at its address**, under the root package (added
  2026-12-31, *The root package*; the paths below leave it out):
  `Gutenberg Corpus` is `gutenberg/corpus.py`. A module whose address
  has others below it in the project is its package's `__init__.py`
  (`Gutenberg` beside `Gutenberg Corpus` is `gutenberg/__init__.py`),
  since Python cannot have `gutenberg.py` beside `gutenberg/` (which
  the binding learns through the kit's `init`, *The kit's init*).
  Every package directory has an `__init__.py`,
  empty where no module lives, so they are regular packages and not
  namespace packages that could merge with another on `sys.path`.
* **A listing is Python's own import**, written after the module's
  `#References` imports: `import gutenberg.corpus`, and `from
  gutenberg.corpus import ...` naming what that module defines, less
  the lister's own names and less a name two listed modules define. So
  Python agrees with the shadowing and the ambiguity rules. Only a
  module that is loaded (needed) is imported; a citation imports
  nothing.
* **The module under test stays the harness's own script**, so claims
  see its names, private ones included, as now. The modules it needs
  are written as files to a temporary directory on `sys.path`.
* **A qualified use resolves in the graph.** For
  `gutenberg.corpus.load_play` the extractor reports the name and the
  attributes taken of it in turn, and `add_uses_edges` resolves the
  longest listed module path among them to that module's symbol.
  Without it a qualified use would leave its module unneeded and
  unloaded. The module's own name still shadows (`gutenberg` defined by
  the lister is its own).
* **Lint:** a listed module's root (`gutenberg`) is not an undefined
  name.
* **A standard-library name.** A module whose address starts with one
  (`json/tools`) would shadow it, as a stray `json.py` does in any
  Python project. None does today (survey, 2026-12-28); a check can
  come later. Superseded (2026-12-31): two test fixtures did, which is
  how *The root package* came about.

**The build contract** (decided, Adam, 2026-12-30, accepting this
proposal). `BindingKit.build` returns one
string, and the command writes it to `<slug>.<extension>`. Python now
writes several files, at paths of its own. So `build` returns
the files it writes as a named type (a relative path and the text), one
for TypeScript and Haskell until their slices; the command writes each
with its header, once in a whole-project build, and lists them all in
the manifest, the `~run` ones as entry points. The manifest stays
version 1 (Adam, 2026-12-30: its schema does not change). Only its
descriptions do: an artifact is a file written, not one for each
module, and a single-module build lists the modules it needs too.

## Where slice 4 touches the code

Code goes through four stages on its way from a `.lob` file to running
Python, and slice 4 changes each of them. In order: the graph decides
what a use means; a command works out what to hand the binding; the
binding writes the modules; and the files go wherever the command
needs them. Lint sits to one side. Three things came up in tracing
this that the design above did not settle, each since decided.

```
 notlob core
 ====================================================================
  graph.py      add_uses_edges ---> USES edges ---> checks: ambiguity,
                      ^                  |          imports, uses
                      |                  v
  project.py          |             load_order
                      |                  |
                      |                  v
                      |          load_dependencies
                      |                  |
  commands.py         |          test, run, build   writes: temp (run)
                      |                  |      ^           dist/ (build)
 =====================|==================|======|==== BindingKit ====
              NameUse |     ModuleToLoad |      | the files
       (+ attributes) |                  |      |
  symbols.py    extract_calls            v      |
  assemble.py                 file text, layout |
                                  v         v   |
  runner.py         harness + dep files build_python
                    in a temp dir

  lint.py         own code only; a listed root is defined
 ====================================================================
 Python binding
```

What the files come to, for `Gutenberg Hamlet`, which lists
`Gutenberg Corpus`, under the root `gutenberg` from `binding.lob`'s
`#Gutenberg` (redrawn 2026-12-31):

```
 testing gutenberg/hamlet           building the project
 (a temporary directory)            (dist/)

   _harness.py   hamlet's code,       gutenberg/          the root
                 then its claims        __init__.py       empty
   gutenberg/          the root         gutenberg/
     __init__.py       empty              __init__.py     empty
     gutenberg/                           corpus.py
       __init__.py     empty              hamlet.py
       corpus.py
```

### 1. The graph: what a use means

Uses are resolved in one place, `add_uses_edges` in `notlob/graph.py`,
since slice 3. The Python extractor (`_global_loads` in
`bindings/python/symbols.py`) walks the compiled instructions and
reports a `NameUse` for each global load. A qualified use compiles to
a chain:

```
gutenberg.corpus.load_play()
    LOAD_NAME gutenberg
    LOAD_ATTR corpus
    LOAD_ATTR load_play        (3.11: LOAD_METHOD for a call)
```

So `NameUse` gains the attributes taken in turn, and `in_scope` tries
the longest prefix that is a listed module before the bare name. The
module's own `gutenberg` still shadows. Everything downstream already
reads the edges, so it follows without change: need
(`project.load_order`), the `ambiguity` and `imports` checks, and the
`uses` queries. This stage changes no output and can be tested alone.

How an address is spelt in code (`gutenberg/corpus` is
`gutenberg.corpus`) belongs to the binding, not the graph: Haskell's
would be `Gutenberg.Corpus`. Slice 4 uses the spelling three times (in
the qualified use, in the import line and in the file's path), so it
gets one home in the Python binding, and `add_uses_edges` is handed it
along with the extractor.

### 2. The command: what a binding is handed

Every command that runs code (`test`, `run`, and `build` with its test
pass) gets its dependencies from `_dependencies` in `commands.py`,
which calls `project.load_dependencies`. That returns the needed
modules in load order as bare `Module` values. The binding hands them
to `assemble_with_deps`, which concatenates their code. That was all
one namespace needed. A file for each module needs three more things
for every module it writes:

* **The names each loaded listing brings**: the listed module's
  top-level names, less the lister's own and less the ambiguous ones.
  Those are the graph's rules (`in_scope`, `check_ambiguity`), so the
  graph should apply them once rather than each binding working them
  out again. TypeScript and Haskell will import by name the same way.
* **Which listings are loaded**: a citation imports nothing.
* **The `.lob` path**, for `__file__`. `load_dependencies` looks the
  path up to parse the file, then drops it; `Module` has none.

The module under test needs its listings too, since the harness's
script imports them.

**The handover** (decided, Adam, 2026-12-30: drafted per the rule on
new tuples and accepted):

```python
@dataclass(frozen=True)
class Listing:
    """What a needed listing brings the module that lists it."""
    address: str
    names:   tuple[str, ...]     # what arrives bare

@dataclass(frozen=True)
class ModuleToLoad:
    module:   Module
    lob_path: Path | None
    listings: tuple[Listing, ...]
```

**`Loading`** (decided, Adam, 2026-12-31). With the root, the runners
took three parameters that always travel together, `deps`, `listings`
and `package`, so they are one value, worked out once by
`project.loading_for`:

```python
@dataclass(frozen=True)
class Loading:
    package:  str | None               = None
    deps:     tuple[ModuleToLoad, ...] = ()
    listings: tuple[Listing, ...]      = ()
```

The runners and `build` take `loading=Loading()`. `package` has since
left it (see *The kit's init*).

**The kit's init** (decided, Adam, 2026-12-31). Stage 4 found that
where Python puts a module's file depends on the whole project: a
module with another below it must be its package's `__init__.py`, since
Python cannot have `lib.py` beside `lib/`. One module's build loads
only what it needs, so lib's own build wrote `lib.py` and app's wrote
`lib/__init__.py`, and a whole-project build wrote both.

```
lib's own build          app's build              whole project wrote
  test_project/            test_project/            test_project/
    lib.py   (has ~run)      lib/                     lib.py
                               __init__.py            lib/
                               app.py                   __init__.py
                                                        app.py
```

Rejected: every module a package (every file in a traceback is
`__init__.py`); notlob working out the project's module addresses and
passing them in `Loading` (notlob precomputing, for one binding, a
detail of the shared interface); a module that sets its own `__path__`
(works at run time, confuses every static tool and reader).

Decided: the kit has an `init` hook, `kit.init(graph)`, which commands
call with the package graph (a lone file's own graph) before running,
testing, linting or building, and use the kit it returns. A binding
gives `init_project(kit, graph)`, or nothing, and the kit is its own.
Python's works out a `Layout` (the package address, and the addresses
with a module below them) from the graph's `MODULE` nodes and closes
its runners, build and lint over it. The package address is the same
sort of whole-project fact, so `Loading.package` went too (Adam):
`Loading` is `deps` and `listings`.

`load_dependencies` would return `ModuleToLoad` values, and each
runner's `deps` would change type to match. TypeScript and Haskell
read `.module` and keep inlining until their slices. The change is
mechanical but it is the kit's contract.

Lint has a second home for "what a listing brings": `_dependency_names`
in `bindings/python/lint.py` parses each listed file and extracts its
symbols again, outside the graph. It could read `Listing` instead.
That is a refactor for you to rule on, not part of slice 4 as it
stands.

### 3. The binding: writing modules

`assemble(module)` in `bindings/python/assemble.py` stays as it is:
the module's own code, with its `#References` imports first. A new
function beside it gives a module's file text: the listing imports
joined to the `#References` block, so that `assemble`'s isort rule for
the gap after imports still holds, then, in a test run, the `__file__`
line, then the code. Another gives the layout, address to path, with
the `__init__.py` rule and empty package files. The runner and the
build share both. `assemble_with_deps` goes, along with the limitation
its docstring records: one shared namespace.

### 4. Where the files go

**Tests** (`bindings/python/runner.py`). `_run_harness` writes the
harness to a fresh temporary directory as `_harness.py` and runs it as
a script. Python puts a script's own directory first on `sys.path`, so
dependency files written to that same directory import with no
`sys.path` line. `_run_harness` takes the files to write beside the
script. The harness builders (`harness.py`) don't change: they take
the module's source as text, which is now the module's own with its
import lines. `--keep-generated-src` keeps only the harness today. It
must keep the dependency files too, or a kept harness won't run.

**`notlob run`** (the Python branch of `cmd_run` in `commands.py`)
calls `kit.build` and writes one temporary `<stem>.py`. It will write
every file `build` returns and run the module's own.

**`notlob build`** (`_build_one` and `cmd_build`). `_build_one` writes
`<slug>.<ext>` under `_build_header` and returns
`Built(path, is_entry, failed)`. Under the proposed contract,
`kit.build` returns its files, each with a path relative to the output
directory, the text and the module it holds, so that `_build_one` can
write each under its own module's header (an empty package
`__init__.py` gets none). `Built.path` becomes the paths. The
whole-project loop builds every module with its dependencies, so it
would write a shared module once for each module that needs it.
Instead it collects files by path and writes each once. The manifest
(`_run_build_hook`, `_BUILD_MANIFEST_VERSION`,
`schema/build_manifest.json`) lists every file, the package files
included, because a hook that copies artifacts needs them to import.

**`~run on-load` in a dependency** (decided, Adam, 2026-12-30: try a
`check` warning, and judge it once it runs). Today a dependency is
inlined without its `~run` claims, because `build_python` appends only
the target's. With a file for each module, the whole-project build
writes one `corpus.py`, and it is corpus's own build, `~run`s
included. A bare or `on-invocation` run sits behind
`if __name__ == "__main__"` and stays quiet on import. An `on-load`
body is at module scope, so it runs whenever another module imports
corpus. Python and ES modules both translate `on-load` this way, as
top-level code. The difference is in "loaded": LANGUAGE.md says
`on-load` fires when the artifact is loaded, and an artifact was one
program until now. A `~run` makes a module an entry point, so a
module that has one and is needed by another is a program and a
library at once, which is the odd case. The translation stays natural,
and the graph, which has both the `RUN` claim's mode and the need,
flags the case as a `check` warning. No Python module in `examples/`
or notlob-vids has an `on-load`; one TypeScript module does,
`ts-media/media-attributes/render`, and nothing lists it.

**An address that is not a Python path** (`2nd-act`; decided, Adam,
2026-12-30): an error, raised by the binding when its module is loaded
or built. None exists today (survey, 2026-12-28). Nothing reports it
now, because inlining never needed the name.

### Lint, aside

`lint_python` lints the module's own assembled code alone and drops
`F821` for a name a listed module defines. A qualified use reports
`F821` on its root (`gutenberg`), so the roots of listed addresses
join that set. The generated import lines are never linted: ruff would
report an unused one as `F401`, and that would be notlob's fault, not
the author's.

*Revised* (2027-01-01), for the import that a listing rebinds: lint
takes `loading`, as the runners do, and lints the module's file as it
runs, listing imports included. Those define the listed names and the
root, so the `F821` filtering and lint's own reading of the project
(`_dependency_names`) are gone. A finding on a generated line is
dropped, but an `F811` ruff offers no fix for: ruff offers one when
the two bindings are one symbol, which is fine, and none when they
differ. That behaviour is ruff's, not documented, so
`tests/test_lint.py` pins it both ways.

### What the tests and docs follow

The tests that fix today's output: `test_cli_build.py` names slug
files (`pkg_utils.py`, `roman_numerals_app.py`), which move to
addresses; `test_build_manifest.py` checks the artifacts listed;
`test_transitive_refs.py` and `test_mutual_refs.py` check inlining;
`test_python_file_attribute.py` gains a dependency's `__file__`; and
`test_module_namespaces.py` loses its Python mark. The docs that
describe it: Python's `BINDING.md`, `LANGUAGE.md` (build output),
`DESIGN.md` (the manifest, the one-namespace notes) and `CHANGELOG.md`.

The stages also give an order of work: stage 1 alone, then stage 2,
then 3 with test runs (the expected failure passes there), then
`run` and `build`, then lint.

### The root, stage by stage

*The root package* came after stages 1 and 2 were done and stage 3 was
written (uncommitted). What it changes in each:

* **Stage 1, the graph.** The qualifier is handed the root as well as
  the address, so a qualified use is `notlob_vids.board.height` and
  `board.height` no longer resolves. A qualified use of a listed
  module's path needs it whatever follows. New: the kit reports the
  paths a module's `#References` import lines name, and each `IMPORT`
  node gets a `USES` edge to the project module or symbol a path
  resolves to. An import line naming a listed project module makes it
  needed.
* **Stage 2, the handover.** Unchanged in shape. The graph gains one
  check of its own: an import of a project module with no listing
  (`imports`).
* **Stage 3, test runs.** The layout writes under the root, with its
  empty `__init__.py`, and the listing imports spell it. Where the root
  comes from has to reach the binding: the command knows `binding.lob`,
  the kit spells it. The binding refuses a root it cannot spell or that
  is a standard-library name; lint says why, and warns of an installed
  package.
* **Stage 4, `run` and `build`.** Output paths gain the root, so
  `test_cli_build.py`'s paths change twice over, slug to address and
  address to root.
* **Docs.** LANGUAGE.md: the root, qualifying with it, aliasing by
  import, the required listing, and the changed "use it" sentence.
  Python `BINDING.md`: the shadowing example and its fragility.

## Slices

Each slice leaves the suite green and is useful alone.

1. **Show what happens today.** Done (2026-12-27):
   `tests/test_module_namespaces.py` asserts the behaviour wanted (the
   claim passes, no lint or compile error) and is a strict expected
   failure in each binding until its slice. TypeScript did not behave as
   predicted, and *The problem* was revised.
2. **The graph's ambiguity check.** Done (2026-12-27): `check_ambiguity`
   in `notlob/check.py`, an error, so the feature ships in one piece
   with the rule (Adam). It read the `USES` edges as they were, so it
   inherited their looseness until slice 3. Surveyed
   2026-12-27 (`var/test_namespace_survey.py`) over `examples/` and
   notlob-vids, 23 modules: no ambiguous use, and no name defined by
   two modules loaded together. Curtain, outside this repository, was
   not surveyed. The probe found that the rule does not catch the
   hijack: slice 1's `Top` never uses `parse` bare, so nothing in it is
   ambiguous, yet one namespace still hands Base's `use` Top's `parse`.
   Only the namespaces of slices 4–6 cure that.
3. **Uses resolve through scope.** Done (2026-12-27). Python's
   extraction reports the names its compiled code loads from the
   module's globals; `add_uses_edges` resolves each in the module's
   scope (its own symbol, else its listings' symbols, an edge to each
   where two are); the ambiguity check reads the edges, and `load_order`
   no longer subtracts the lister's own names, the edges having done
   it. The parameter's expected failure passes and the mark is off.
   TypeScript's and Haskell's extraction stay as they are, their limit
   written in their BINDING.md. Surveyed before and after
   (`var/test_resolution_survey.py`, the old extraction and matching
   rebuilt in the probe): need and the `imports` findings identical in
   every project of `examples/` and notlob-vids; notlob-vids loses 11 of
   567 `USES` edges, every one from a parameter, a loop variable or a
   generator variable (`pitch`, `colour`, `label`, `beat`).
4. **Python modules**, with qualified access; its expected failure
   passes and the mark comes off. Designed 2026-12-28 (*Per binding*),
   for review before code. Surveyed first (`var/test_transitive_survey.py`)
   over `examples/` and notlob-vids, 17 Python modules: no module uses
   a name it reaches only through a listed module's listing, or one a
   loaded module imports, so separate namespaces break nothing there;
   every address is a Python path and none starts with a
   standard-library name. Two test fixtures did (`math/utils`,
   `math/ops`), and stage 3 failed on them: hence *The root package*
   (2026-12-31), which stages 1 and 3 are revised for. Done so far
   (2026-12-31): stages 1–3 with the root (the package, a qualified
   use under it, one of a listed module's path needing it, test runs
   writing under it, a standard-library root refused); stage 4, `run`
   and `build` writing the same files, through the kit's `init` (see
   *The kit's init*); stage 5, lint taking the root as defined; the
   modules import lines name and the check for an unlisted one (2026-12-31);
   lint reporting a listing that rebinds an import, and the root's
   findings, the project's own installed build recognised by its
   modules (2027-01-01).

   Then, before slice 5, **scope in one home** (found 2027-01-02, in a
   review of the comments). The rule that a module's own names shadow
   its listings' and that two listings defining a name make it
   ambiguous is computed twice: `graph.add_uses_edges` (`in_scope`)
   resolves uses by it, and `project._listings` works it out again for
   the names that arrive bare. It is also explained in four docstrings.
   The two already disagree. The graph files a symbol a `~property`
   body defines (a helper `def`) under the module, so it shadows a
   listed name everywhere; `_defined_in_code` leaves it out. Decided
   (Adam, 2027-01-02): **a property's definitions are in scope within
   that property, not the module**, as their addresses
   (`m#prop#helper`) already say. So a scope is keyed by the scope an
   address gives (`graph.scope_of`): the module's, or a property's,
   which is the module's plus its own. One class, built from the graph
   before the `USES` edges, with `resolve` for the graph and `bare` for
   `Listing.names`; `check_ambiguity` keeps reading the edges. An
   import's path is no part of scope (it resolves against every module
   of the project), so it becomes a function beside it. Named `Scope`
   (Adam, 2027-01-02): what a module's code can reach, not what it
   defines.
5. **TypeScript.** If its build output changes, Curtain's hook is tried
   against it before the slice is done. Whether its extraction asks the
   compiler API (`getSymbolAtLocation`), a Node script run by the
   binding, is decided here.
6. **Haskell.**
7. **notlob-vids reviews the finished feature** (Adam), before it
   ships: its agent has the context to judge the `USES` edges and the
   resolution against its own views of the graph, which notlob's tests
   cannot.
