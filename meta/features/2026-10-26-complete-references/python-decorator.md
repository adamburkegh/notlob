# Python code misses decorator USES edges 

**Status:** for Adam's review, 2026-11-29. Not started.
**Ruling:** "Code should result in USES edges" (Adam, 2026-11-29).

## The defect

Loading follows need, and need is read from `USES` edges. The edges are
made by scanning symbols, claims and tests, as if the symbols of a code
block were its code. They are only the names some of it defines. So in
0.6.0:

```
#Lib                             #User
    def deco(g): return g            @deco
                                     def h(): return 1
                                 #References
                                     #Lib
```

`notlob test` on User: `NameError: name 'deco' is not defined`.
`var/test_need_probe.py` and `var/test_need_probe_e2e.py` hold the cases:
decorators, bare statements, `for`, `if`, `assert`, tuple targets,
`X += N`, `C.x = 1`.

The same mistake, seen elsewhere (`var/test_symbol_body_probe.py`):

* `def h()` under `@functools.cache` has the body `def h(): ...`. The
  decorator is in no symbol, so `query content m#h` leaves it out.
* `a, b = 1, 2` and a `def` inside an `if` define no symbol, so nothing
  can be seen to use them.
* A block with one line Python cannot parse gives no symbols and no
  uses, silently. Its module's listings then look like citations.

## What to do

1. **Every line of a `CODE` node is scanned.** A use's edge starts at the
   node whose body holds the line at full depth: the symbol, or the
   `CODE` node where no symbol covers it. That is the line rule, and no
   second rule is to be written for it.
2. **A Python symbol's lines begin at its first decorator.** Its body
   then holds them.
3. **Nothing is subtracted that a module defines.** `extract_calls` drops
   Python's builtins, so a use of a lob module's own `compile` is missed.
   A name that resolves to no symbol makes no edge already, so the
   subtraction is not needed.

Keep `extract_calls` reading the whole block where it can: parse once,
and give each use to a node by its line. Do not add a scan of "what is
left over"; that keeps the wrong idea with a patch on it.

## Decisions

| | Decision | Whose |
|---|---|---|
| 1 | Code makes `USES` edges | Adam: ruled |
| 2 | The edge starts at the deepest node holding the line, `CODE` where that is all there is | proposed; Adam to confirm |
| 3 | Decorators are in the symbol's body | plain defect: fix |
| 4 | Builtins are not subtracted | plain defect: fix |
| 5 | Which names are symbols (`a, b = ...`; in `if`, `try`, `for`, `with`) | **Adam: open** |
| 6 | What code that does not parse means for need | **Adam: open** |

**5.** A symbol's address is its module and its name, so a second
definition of a name may collide:

```
try:
    import tomllib
    def load(p): ...
except ImportError:
    def load(p): ...
```

Two ways: every name the code binds at top level is a symbol, the first
definition being its node; or a tuple's names are symbols and a compound
statement's are not, and a module that needs them is not supported.
Recommended: the first, as the second leaves the same NameError. Check
what a name defined twice in one block comes to today, and do not change
that without asking.

**6.** Recommended: use cannot be told for a module whose code does not
parse, so rule 6 (the address tree) decides for that module alone. The
module fails its own tests in any case; this keeps the failure pointing
at the code and not at a NameError in a module that lists it.

## Tests

* The probes' cases, as tests.
* **An independent check.** For every module of every example project:
  assemble it alone, run `ruff check --select F821` on it, and every name
  ruff calls undefined that a listed module's code binds must be a need.
  Ruff is already a dependency. Generated projects
  (`tests/test_reference_rules.py`) get the same check.
* The graph's existing `USES` edges are kept: what changes is added
  edges, and a symbol's start line where it is decorated. List what
  changed in the digests before regenerating any.

## Not in this slice

* TypeScript and Haskell: next, on the same composition. For TypeScript
  the scan must see `[...xs]` and `` `${f()}` ``, which option 1 of
  `design.md` misses, and the symbols must include destructuring,
  `let a, b` and names with `$`. `tsc` (TS2304) is its independent check.
* A rule for modules with no code: it follows from complete extraction.
* The cycle message under the address-tree fallback: a small fix, on its
  own.
* References in bullets: a grammar change, for discussion on its own.

## If it does not fit

Stop and ask. In particular: a new collision in any example, an `USES`
edge that goes away, or any need to touch `grammar.lark`.
