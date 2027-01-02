# Python Binding

Realizes notlob for Python. The default binding.

## Toolchain

`ruff`, `pytest`, and `hypothesis` are core dependencies of notlob, so
`pip install notlob` provides them all — but *where* each one actually
runs differs, and it's worth being precise about it:

- `ruff` runs under notlob's own interpreter (`sys.executable`) — it's
  static analysis, not execution, so it doesn't need the target
  project's environment.
- The module's own code — including whatever third-party libraries it
  imports (`pandas`, etc.) — runs under an interpreter resolved from
  `PATH` (an activated venv, an asdf/mise shim, ...), *not* notlob's
  own. Notlob is meant to be used as an external tool (pipx, uvx),
  the same way you'd use `ghc`/`javac`/`tsc` against a project without
  installing them into it, so the project's own dependencies need to
  come from the project's own environment — that's what makes plain
  `import pandas` in a `.lob` module work at all.
- `pytest`/`hypothesis` specifically are notlob's own tooling, not the
  target project's concern, so they're guaranteed available regardless
  of what's on `PATH` — see "Property & unit testing" below for how.

A `ModuleNotFoundError` for a library you know is installed usually
means the `python` on `PATH` is not your project's: activate its
environment first.

If your code depends on notlob as a library, installing it into that
environment also installs a `notlob` command, which shadows a separately
installed one (for example from `pipx`) while the environment is active.
`notlob --version` shows which you are running.

## Linting

`ruff check` (run as `python -m ruff`) — style and correctness.
Diagnostics map back to `.lob` section addresses. If `ruff` is somehow
absent, `notlob test` fails rather than silently skipping.

Only the module's own file is linted, as it runs: `#References`
imports, the imports its listings bring after them, body code,
subheadings and `#Appendix`. Claim bodies (including `~run`) and
referenced modules' code are not. So a name a listed module defines is
defined, and:

- `F401` (unused import) is dropped when the name appears in a claim
  body.
- A finding on a listing's import is dropped (an unused one is
  notlob's doing), except `F811`: a `#References` import binding a
  name the listing then binds to something else, which Python would
  let pass silently. `from math import sqrt` beside a listing of a
  module that defines its own `sqrt` is one. The same symbol imported
  by both is fine.

**`#References`:** language imports are passed through verbatim, so
ordinary conventions apply (a blank line between import groups, a
parenthesised multi-line import). A lob-ref brings in the referenced
module's own top-level names, including its `#Appendix`, but not what it
imports: import `json` yourself even if the dependency does.

## Modules and the root package

Each module is a Python module of its own, under one package named by
the project's `binding.lob` heading: its words joined with `_`, so
`#Notlob Vids` is `notlob_vids`. Below it, the path follows the address.
A project whose `binding.lob` is headed `#Notlob Vids` builds as:

```
notlob_vids/
    __init__.py          empty
    board.py             #Board
    score/
        __init__.py      #Score, which has a module below it
        history.py       #Score History
```

A module listed in `#References` whose code is used is imported: the
names it defines arrive bare (`height()`), and it can be named in full
(`notlob_vids.board.height()`). Shorter forms are Python's own aliasing,
written in `#References` (`from notlob_vids import board`), beside the
module's listing, which is required. A name the module defines itself
shadows a listed one; a name two listed modules both define must be
written in full.

An import in `#References` of a listed module makes it needed, so its
file is written and its top-level code runs, whether or not the code
uses its names. `#References` imports keep the order they are written
in, and the listings' imports come after them. That is enough to shadow
a library for the whole process, the Python way:

```
#Pandas Fixes

    from pandas import *
    import sys

    def read_csv(path, **kw):
        ...the workaround, then _real.read_csv(...)

    sys.modules["pandas"] = sys.modules[__name__]

---
#References
    import pandas as _real
```

and a module that wants the fixes in place imports them first:

```
#References
    #Pandas Fixes
    import notlob_vids.pandas_fixes
    import seaborn
```

It has Python's usual fragility: whatever imported pandas before the
fixes keeps the real one, and pandas' submodules stay real. To decorate
pandas for the project's own modules alone, none of this is needed: a
`#Pandas Fixes` its listers list and use finds the real pandas with its
own `import pandas`, because its name is `notlob_vids.pandas_fixes`.

A file in no project is its own package, named by its heading.

The root package cannot be a standard-library module's name (a project
headed `#Json` is an `<imports>` error once one module imports another):
it would shadow the library or fail to import. Lint says why, in every
module, as `root-refused`, which it also reports for a root that is not
a Python name (`#3D Tools`). A root that is a package installed on the
interpreter tests run under (`#Pandas`) is lint's `root-installed`,
naming that interpreter: it breaks only what in the process imports
the real one. The project's own build installed there (`pip install -e`
of the build output, or a copy) is no finding, told apart by having a
file for every module of the project.

`notlob test`, `notlob run` and `notlob build` all lay the files out the
same way: a test run in a temporary directory beside its harness, a
build in the output directory, a run in a temporary directory with the
module run as `__main__`.

## Static call analysis

`extract_calls` compiles each symbol's, claim's or test's text and
returns the names its code looks up in the module's globals, minus
Python builtins: the compiler decides scope, so a parameter, a local, a
comprehension variable or a name of an enclosing function is not one,
nor is a class body's own name read in that body.  `add_uses_edges`
resolves each in the module's scope (its own names, then those of the
modules it lists) and adds the `USES` edges.  Each absolute import, in
the code or in `#References`, is a use too: the path it names, which
resolves against every module of the project, listed or not. The names
an import binds are not followed, so `b.height()` after
`import notlob_vids.board as b` has no edge.

Fidelity ceiling: dynamic dispatch (`getattr`, `eval`, string-based
calls) is invisible to static analysis and produces no USES edge.

## Property & unit testing

Hypothesis and pytest are always available — no `binding.lob`
declaration beyond `~language python` is needed (an earlier
`~property-testing hypothesis` / `~unit-testing pytest` declaration
syntax existed briefly but was never actually part of the grammar and
was removed in 0.5.2). Wanting a different property-testing or
unit-testing library means writing an alternative Python-targeting
binding, not declaring one in `binding.lob`.

Since claims execute under the *target* interpreter (see Toolchain),
"always available" needs its own mechanism: the `#Tests`/`~property`
harness scripts append notlob's own site-packages directory to
`sys.path` as a fallback — Python searches the target interpreter's
own locations first, so a project with its own pinned `pytest`/
`hypothesis` keeps using it unchanged, and notlob's bundled copies
only fill the gap when the target has neither at all. Verified against
a target venv with neither installed: both `@given` and `approx`
resolved correctly, while a target-only third-party import in the same
module also resolved correctly.

- `~property` claims receive `@given` decoration automatically; authors
  do not import Hypothesis directly. These names are in scope in a
  `~property` block without an import: `given`, `settings`, `assume`,
  `note`, `target`, `HealthCheck`, `Phase`, `Verbosity`, `st`,
  `strategies`. They are injected after the module's own code runs, so
  module-level code does not see them.
- `~example` claims and `#Tests` assertions both get `pytest`, `approx`,
  and `raises` in scope. In `#Tests` the pytest helper replaces a module's
  own name of the same spelling; in `~example` the module's own name is
  kept.

## Claims

| Claim       | Support                                               |
|-------------|-------------------------------------------------------|
| `~example`  | yes — boolean expressions, `==` for equality          |
| `~property` | yes — Hypothesis, always available                    |
| `#Tests`    | yes — pytest helpers always enrich the namespace      |
| `~run`      | yes — bare/`on-invocation` wrapped in `if __name__ == "__main__":`; `on-load` unconditional (legal, unusual) |

Equality assertions use `==`; the runner reports concrete left/right
values on failure for `a == b`.

## Runner

`~example` claims, `#Tests` assertions and `~property` blocks run as
three separate batches, each in its own subprocess, so module-level work
(reading a file, an expensive import) runs once per batch.

Each claim batch is assembled into a harness script, with the files of
the modules it needs beside it under the root package, as `notlob
build` writes them, and run as a subprocess under a `PATH`-resolved
interpreter; results are
parsed back from a `CLAIM`/`PASS`/`FAIL`/`ERROR` line protocol — the
same shape as the Haskell and TypeScript runners, for the same reason
(claims need to run under the target project's own toolchain, not
notlob's). See `notlob.bindings.python.runner`'s module docstring and
`notlob.bindings.python.harness` for the exact mechanism and protocol.
