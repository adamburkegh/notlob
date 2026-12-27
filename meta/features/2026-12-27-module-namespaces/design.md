# Module namespaces: the import made consistent

**Status:** design (Adam, 2026-12-27). Not started. Cut 0.6.1 first:
this changes what a listing does and what `notlob build` writes.
**Origin:** `meta/features/2026-12-24-prose-as-data/`, which needs it
before code can reach another module's sections.

## The problem

The listing in `#References` is the import. Today it works like Python's
`from corpus import *`: a listed module's top-level names arrive bare
(LANGUAGE.md, *Lob-ref*), and each binding inlines what a module needs
into one namespace. That is notlob's quirk, and it has two faults:

* **Silent clashes.** No check was found for a bare name that two listed
  modules both define. In Python the later definition silently wins.
* **Hijacking.** If a module and one it lists both define `parse`, the
  listed module's own code that calls `parse` gets the local one, since
  Python looks a global up when it is called. A qualified name alone
  does not cure this. (Reasoned from the assembly, not yet shown by a
  test.)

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
* So is a bare use of a name the module defines itself and a listed
  module also defines: ambiguous, as Haskell makes it, where Python
  would let the later binding win. Qualifying reaches the listed one.

**Each module gets a namespace of its own** (Adam: putting everything in
one namespace was probably the easy way for early versions, an
implementation detail that won't scale).

**The ambiguity check is the graph's.** It knows each module's
top-level names, its listings, and which name a use resolves to; none of
that depends on the binding.

## The likely shape

A binding translates a listing into its language's own import, and each
notlob module becomes a module of that language:

* **Python:** listing `#Gutenberg Corpus` is both `import
  gutenberg.corpus` and `from gutenberg.corpus import *`.
* **TypeScript:** an ES module with its exports.
* **Haskell:** a real module and a plain `import`, whose own ambiguity
  rule is the one decided above.

The language then gives qualified access and separate namespaces for
free, and the graph's check covers the languages that would let a clash
pass (Python's `import *` does).

What it changes for users:

* **`notlob build`** writes modules that import each other, rather than
  one file per module with its dependencies inlined.
* **An `~on-build` hook** receives those modules. Curtain's bundling is
  the first to feel it; the manifest schema (`build_manifest.json`) may
  need a version bump.
* **Claims** run against real modules too, so a harness imports the
  module under test rather than inlining it.

## Open

### The qualifier

The full module path (`gutenberg.corpus.load_play`), the only form that
cannot itself clash. A shorter alias, as Haskell's `import qualified M
as P`, would need syntax on the listing line, a grammar change; leave it
for later.

### Per binding

How each binding makes its modules real: where Python's modules live so
that `gutenberg.corpus` imports (a package tree in the build output, an
import hook in a harness), what TypeScript's `tsc` and esbuild need to
see, and how `runghc` finds Haskell's. Each is that binding's design.

## Slices

Each slice leaves the suite green and is useful alone.

1. **Show the hijack.** A test in each binding of a listed module whose
   code calls a name the listing module redefines. It fails today, or
   the faults above are wrong.
2. **The graph's ambiguity check.** Run it over `examples/` first: a
   project that relies on a silent override today will now fail.
3. **Python modules**, with qualified access; the hijack test passes.
4. **TypeScript**, then Curtain's hook against the new build output.
5. **Haskell.**
