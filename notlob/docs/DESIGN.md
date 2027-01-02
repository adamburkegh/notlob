# Notlob — Implementation Design

> **Language reference for users and agents:** see `LANGUAGE.md` in
> this repository, or run `notlob docs` to write it to `notlob-docs/`
> in any project.  This document covers internal architecture and
> design rationale.

---

## The organising abstraction

* A document is a tree of nodes. A written node has a name and may have
  a body; a derived node is inferred from a body.
* Edges are verbs: what a node does to another.
* Every node, edge and body has a rank, on one scale.
* A view is a start, a depth and a rank over that tree.
* A named level is a view with a name.
* A formatter writes a view, and decides nothing.

```
rank : Node ∪ Edge ∪ Body → ℕ
view(r) = { x ∈ Node ∪ Edge ∪ Body | rank(x) ≤ r }
```

A view also takes a start and a depth, and an edge needs both its ends
in the view. Rank is not the tree's: a block of low rank may hold a
symbol of high. A `CONTAINS` edge is always one of the tree's; where a
view hides what holds a node, it writes a `CONTAINS_INDIRECTLY` edge
from the nearest node above that it shows. This is clear, though it may
not be final. A line is in the body of the written node that holds it;
where a view does not show that node, the line is in the body of the
deepest node it shows that covers it. So a view shows each of its lines
once, and one started at a symbol gives the symbol its own: references
move up to what a view shows, and lines to where it starts.

Any change is tested against these lines. One that does not fit them
is a design question, not a trade-off for its author to settle: a
field that holds written things is a missing node, a flag on a kind is a
missing rank, and a level checked in a formatter is a broken rule. The
code does not yet match them (see
`meta/features/2026-10-29-external-outputs/design.md`).

---

## Philosophy

The intellectual lineage is Knuth's literate programming, Naur's
theory-building view of programming, and Dominic Fox's observation that
LLMs are good at following theory-traces in a codebase but lack the
overarching theory that would let them extend it non-aberrantly. The
Confucian rectification of names (正名) is also in the background: names
should fit the shape of things, be community-owned, and be continuously
rectified.

The key moves away from Knuth:

- The document structure is the primary innovation, not the
  tangling/weaving mechanism
- Claims (examples, properties, proofs) are a distinct syntactic layer
  between prose and code
- Tests live in a post-text appendix, as a different genre — assertional
  rather than discursive — bound into the same volume
- References (imports) live at the end as a bibliography, not at the top
  as preamble
- The module name is the document title, and translates deterministically
  to a filesystem path

**Single artifact, multiple renderings.** A `.lob` file is the primary
artifact — not a meta-language from which separate outputs are extracted.
The same source is read as structured text in an editor, rendered as a
typeset document, executed by the runtime, traversed as a name-graph, and
consumed as self-contained context by an LLM. These are renderings, not
extractions; the `.lob` file does not change between them.

The LLM collaboration story: a `.lob` file is self-contained context.
Prose establishes the concept. Claims make it checkable. Examples make it
palpable. Tests nail it to the executable surface. An LLM reading a
well-structured `.lob` file has the theory, not just the code.

**Aesthetic goal.** A `.lob` file should feel like a well-written
technical book chapter — the kind where an argument is made in prose,
illuminated by examples, and nailed to executable ground. This aesthetic
is not decorative; it is the hypothesis. If the format does not feel like
that, the format is wrong. The binding layer is responsible for honouring
this aesthetic in its own idiom: a good binding chooses test and property
tools whose syntax reads as claims, not as boilerplate.

**Definition of done for cross-binding features.** A claim type, sigil,
or runtime feature is not done until every supported binding either
implements it fully or explicitly documents why it cannot (with a tracked
gap, not a deferred TODO). The Python binding must not be treated as the
canonical "done" state for features that belong to the claim model, not
to Python. When adding a new claim type, the implementation task includes
all bindings from the start — not Python now, others later.

---

## Syntax Decisions

**Headings as module addresses.** `#Pricing Discount Strategies` is both
the document title and the module address. It translates deterministically
to `pricing/discount/strategies/` — lowercase, spaces to slashes. The
author maintains the title; the tooling derives the path. The `.`
namespace separator is a machine convention that should not leak into the
human-facing layer. The tooling enforces consistency: `notlob test`
reports an address mismatch as a build error if a module's title-derived
address does not match its file path, before running any claims.

**`---` as post-text boundary.** Everything after `---` is post-text. The
compiler treats `#Tests`, `#Binding`, and `#References` as reserved
headings with special behaviour. `#Appendix` is available as an open
extension point for domain-specific appendices.

**Claims as a distinct layer.** Claims (`~example`, `~property`, `~proof`)
are not comments and not code. They have one face pointing at the prose
(they are part of the explanation, attached to a section) and another
face pointing at the formal layer (they make checkable assertions). The
claim layer is not a gradient between prose and code; it is a separate
layer with its own syntax.

**Examples are curated witnesses.** An `~example` is chosen to make a
specific design decision palpable, not to provide coverage. Coverage is
the `#Tests` appendix's job. The inline example illuminates; the appendix
exhausts.

**`~run` is the program entry point.** A `~run` claim marks code that
executes only when the module is *run* (`notlob run` / `lob` / a build
artifact executed directly), not when it is *tested* (`notlob test`).
Bare `~run` means `~run on-invocation` — the notlob equivalent of
`if __name__ == "__main__"` — expressed as a claim, keeping the entry
point visible in the document structure rather than buried in a guard.

Side-effecting code (printing, writing files, making requests) belongs
in a function defined in the essay body; the `~run` claim calls it.
This keeps the function testable — its behaviour can be verified with
`~example` or `#Tests` — while confining the side effects to the run
path.

**`~run`'s optional mode: `on-load` vs `on-invocation`.** `~run` takes
an optional trailing mode, a closed pair rather than free text — unlike
`~property`'s name, `on-load`/`on-invocation` are a fixed vocabulary,
not something an author invents, so a typo fails to lex the same way
an unrecognised sigil would, instead of silently misparsing.

`on-invocation` (the default for bare `~run`) fires only when the
artifact is actually being executed, not when something else merely
imports it. `on-load` fires unconditionally, the moment the artifact
is loaded at all — the natural fit for browser-target code, where
being loaded by the page *is* the deliberate execution moment. Both
can appear in the same module: a module can wire up unconditionally on
load and still have a heavier entry point that only fires when
directly invoked — the two triggers nest, they don't conflict.

Support for the distinction is binding-dependent: it's only fully
meaningful where a runtime actually has both an import mechanism and a
direct-execution mechanism that behave differently, so each binding
makes its own call about what the two modes mean there, or whether
`on-load` is representable at all. See
`notlob.bindings.collect_run_bodies`'s docstring for the exact
default/grouping/ordering rules, and each binding's own `build_*()`
docstring or `BINDING.md` for what that binding specifically does —
Python, TypeScript, and Haskell each answer differently.

**`~property` syntax is binding-determined.** The body of a `~property`
block uses the real syntax of whichever property-testing library the
binding provides. For the Python binding, that's Hypothesis, so this is
a `@given`-decorated function body. The literate processor does not
invent a property mini-language; the binding owns the syntax entirely.

**`~property` naming.** A `~property` claim may optionally carry a name
(`~property commutativity`), which creates a named node in the name-graph.
The name belongs to the module's namespace, since sections are not
scopes, so a named property's address is `roman/numerals#commutativity`
wherever in the module it is written. Named properties are like named
theorems in a formal paper — some properties are significant enough to
deserve a name that can be cross-referenced in prose (`#commutativity`);
others are anonymous lemmas, identified only by their position in the
argument.

The `_` convention for the function name inside a named property is a
deliberate signal: the meaningful name is on the sigil line, not in the
code. Authors may use any function name — the name-graph address comes
from the sigil parameter, not the function — but `_` communicates that
this is an anonymous witness whose identity is its location in the
argument.

Functions defined inside a named `~property` (other than `_`) become
`NodeKind.SYMBOL` nodes in the name-graph, contained by the property node.
A property opens a scope, so a function's address is the property's
address and its name:

```
roman/numerals#commutativity        ← property node
roman/numerals#commutativity#prop   ← named function within
```

Its names are in scope within the property alone: there they shadow a
name the module's listings bring, and neither the module's own code nor
a module that lists it reaches them (`notlob.graph.Scope`).

An unnamed `~property` is a node too, addressed by position: its
section's address, `property` and its ordinal within the section
(`roman/numerals#Round-Trip#property#1`).

**Test names are navigational.** In a large test appendix, `##` heading
groups provide navigation. Unnamed tests are anonymous witnesses —
epistemically humble, just facts. Individual assertions can also be
named with `~test <name>`, for the same reason a `~property` is named:
to be significant enough to cite. The whole block gets one address,
shared by every assertion line within it rather than a per-line ordinal,
as an `~example` or `~property` block does. A `#Tests` group opens a
scope, so that address is the group's address and the test's name
(`roman/numerals#Tests#encoding#mcmxciv`), where a named property's is
its module's. Unlike `~property`, `~test` has no bare (nameless) form;
naming is the entire reason to reach for it over a plain assertion line.

`~test` is its own grammar terminal (`_TEST_MARK`), illegal outside a
`#Tests` `##group` by construction, not by a semantic check in
`parser.py` — see `grammar.lark`'s own comments on `_TEST_MARK` and
`tests_section` for the exact mechanism, including why prose commentary
is allowed to interleave freely with assertions there (a
literate-programming appendix that couldn't explain itself would be a
strange exception to the rest of the format) and why it doubles as the
grammar's separator between adjacent bare/named blocks.

**References as bibliography.** Imports at the end acknowledge what the
argument depends on, after the argument has been made. Code blocks in the
essay body do not contain imports; `#References` is the authoritative
import list.

**Two kinds of `#References` entry.** A `#References` section contains
two interleaved kinds of line:

- *Lob module references* — lines whose stripped content begins with `#`,
  e.g. `    #Gutenberg Corpus`. The label is resolved to a module in the
  same project by title; the module's names are loaded into the importing
  module's namespace before assembly.
- *Language imports* — all other non-blank lines, e.g.
  `    from pathlib import Path`. These are passed through verbatim to
  the language runtime.

The `#` prefix is unambiguous in the `.lob` line grammar — no new syntax
is required; the existing dereference operator doubles as the import
sigil.

**Lob-to-lob imports must be declared explicitly.** Each module declares
exactly which other lob modules it depends on. There is no implicit
package import (as in Java, where all classes in a package are available
to any other class in that package without declaration). If module A uses
names from C, A must list `#C` in its own `#References`, even if B
(which A already imports) also imports C.

This explicitness is intentional. The small friction it creates is a
design pressure: if two modules are routinely needed together, that is a
signal they belong in one module. Explicit imports make the dependency
graph readable directly from source; the `#References` list is a true
bibliography.

**Listing, citing and loading.** A `#References` entry records one
fact, that this module is in conversation with that one, and the tooling
reads it three ways. Keeping the three apart is what lets modules list
each other.

*Terms.* A module A *lists* B when A's `#References` contains `#B`: an
`IMPORTS` edge from A to B. A *cites* B when A's prose mentions `#B`. A
*needs* B when A lists B and the name-graph has a `USES` edge from a node
in A's tree (its code, its claims, its tests) to a symbol that B's own
code defines. B's own code is what is written in its code blocks (body,
subheadings, `#Appendix`), not a function one of its `~property` claims
defines. The `USES` edges come from the binding's call extraction, which
reports only the names free in their scope (not a parameter or a local),
so a name in a string or a comment does not count either; the graph then
resolves each in A's scope: A's own name if A defines it, which shadows
a listed one, otherwise the names of the modules A lists, where two
definitions are ambiguous. So a module A lists only to cite it is not
needed for a name A defines itself. notlob reads need from those
edges; a binding does not decide it.

1. **Citing needs listing.** A prose `#B` that names a module resolves
   only if A lists B. The scope of a citation is authored, never ambient:
   not the package, not the project. A bare name resolved project-wide
   would collide as projects, and chains of libraries, grow, and
   traceability is the point: which modules is this argument in
   conversation with, and why. That is a scholarly paper's bibliography,
   and like one it is written by the author, not discovered. This is
   also why there is no implicit sibling scope (the Java package rule
   rejected above): siblings list each other to cite, as to use.
2. **Listing is free.** Any module may list any other, including two that
   list each other: an overview that lists the parts it explains, parts
   that list the overview or anything above it, siblings that cite one
   another. Listing creates an `IMPORTS` edge and nothing else.
3. **Loading follows need.** A's code is loaded after the code of every
   module A needs, and of what those need, each once, in listing order.
   A listing that A needs nothing from is a citation and loads nothing.
   `notlob test`, `run` and `build` load the same set: notlob works it
   out from the package graph and hands those modules to the binding,
   which writes each as a file of its own under the project package
   (Python) or inlines them (TypeScript and Haskell, for now).
4. **Visibility.** A may use only names from modules it lists. Lint
   enforces it where the binding can. A's own name shadows a listed
   one. A bare name that more than one listed module defines, and A
   does not, is ambiguous, as in Haskell; the graph's `ambiguity` check
   finds a use of one from the `USES` edges, whatever the binding.
5. **A cycle of need is an error.** It is reported with the cycle named
   (`a -> b -> a`), wherever the modules sit in the address tree. Each
   module's code runs after what it needs, so no order exists. A cycle
   of citations is not a cycle.
6. **When use cannot be determined**, because the binding's reference
   extraction is not complete, the address tree decides: a listing of a
   descendant is a citation, and any other listing is treated as a need.
   The tree is a fallback, never a rule for resolving references. A
   binding says whether its extraction is complete
   (`BindingKit.complete_references`). Python's is: every name the code
   refers to. TypeScript's sees only calls and Haskell's only lowercase
   names, so today they load every listing except one of a descendant,
   and two sibling modules that list each other are a cycle there until
   their extraction is widened.
7. **Listing is not a request for side effects.** A module the listing
   module does not need is not loaded, so its top-level effects do not
   run. To depend on a module's code, use it.

The scale this is for: an overview module that explains the structure of
a part of the project and lists the parts; parts that list their overview
or the shared modules above them; a library chain in which the label
namespace is large and a reader needs to see why one module mentions
another. The Gutenberg example is the small case: `corpus` cites `hamlet`
in prose (a second text "would be a module of the same shape") and lists
it; `hamlet` lists `corpus` and uses its code. Only the second listing
loads anything.

**Python-level imports are transitive across lob boundaries — by binding
design, not by notlob rule.** When module B declares
`from decimal import Decimal`, that name is visible to any lob module
that imports B. This follows from the Python binding's exec-chain
implementation: dependency namespaces are merged before the importing
module is executed, so Python names travel with their enclosing namespace.
It is not a notlob design decision; it is Python behaving Pythonically.
Other bindings — Haskell, compiled languages — will enforce their own
module boundaries and will not exhibit this behaviour. The take-away: lob
module boundaries govern notlob theory (explicit, declared, navigable);
language-level name visibility is governed by the language binding.

**Node addresses and names are distinct.** Every node in the name-graph
has an address, and a node written with a name has that name too:

- *Address* — the globally unique machine identifier, derived
  deterministically from the node's position in the package hierarchy.
  A module address is its path: `pricing/discounts`. A subheading
  address appends a fragment: `pricing/discounts#Stacking Discounts`.
  Addresses are not written by authors; they are computed by tooling.

- *Name* — the name as written in the source file, which the address is
  built from: a module's title, a heading, a symbol, an appendix's
  title, a named claim or test (`Stacking Discounts`). A name is unique
  within its scope (below): a second node with the same name in the same
  scope is an error, since the address would name two nodes. The same
  name in different scopes is legal. A node addressed by position (a
  paragraph, a code block, an unnamed claim) has no name, and nor does a
  keyword section (`#Tests`, `#References`, `#Binding`), whose address
  holds its keyword.

The two are mechanically related. A named node's address is its scope's
address, `#`, and its name: `roman/numerals#from_roman`. The scope is the
nearest enclosing node, along `CONTAINS`, whose kind opens one: `MODULE`,
`PROPERTY`, `TESTS` or a `#Tests` group. Sections do not. A node with no
name is addressed by position instead: its parent's address, its kind and
its ordinal, as in `roman/numerals#Decoding#example#1` and
`roman/numerals#Decoding#prose#1`.
This mirrors the URI fragment convention and is isomorphic to an RDF URI,
enabling the mechanical export to RDF/Turtle (`notlob graph --format
turtle`).

**Cross-references use heading sigil syntax and are scope-resolved.**
A reference in prose reuses the heading sigils but in reference
position:

- `##Name` refers to a subheading node — resolved against the current
  module's subheadings. Mirrors the `##` definition syntax.
- `#Name` refers to any other named node — resolved in order:
  1. A symbol defined in the current module (function, class,
     constant extracted from code blocks).
  2. A subheading of the current module (fallback for bare `#`).
  3. An imported module declared in the current `#References`
     section.

`#` is the universal dereference operator for the name-graph.
NodeKind distinguishes what kind of thing was found; the reference
syntax does not need to encode it. This means `#NUMERALS` in prose
is a live cross-reference to the constant definition, with the same
hyperlink semantics as a subheading or module reference. All named
things are first-class in prose.

`#References` is both a bibliography (acknowledging what the argument
depends on or mentions) and a scope declaration (bringing module labels
into reference resolution context); see "Listing, citing and loading"
above for what each reading means to the tooling. An unresolved
reference is an error; the name-graph is closed-world. Cross-references
are machine-validated against the name-graph.

**`binding.lob` is a reserved structural filename.** Each project root
contains a `binding.lob` that declares the execution substrate and
tooling libraries for all modules in that project. It is the one file
whose title names its *parent* address rather than its own — `binding.lob`
at the root of the `roman` project carries the title `#Roman`. The
filename is a tooling convention, not a module address; it is not subject
to the title-as-path rule. The name is a pun: it binds the package in the
bibliographic sense and declares the technical binding in the execution
sense.

`binding.lob` is **purely declarative**: it contains only a `#Binding`
section with `~sigil` declarations. It does not contain `#References`
with shared imports. Shared imports are a module concern — each module
imports what it uses in its own `#References`. The binding declares which
libraries are *available* to the project (a dependency declaration); the
module declares which names are *used* in that module (an import). This
mirrors the package-vs-import distinction in any language: `pyproject.toml`
lists dependencies, each `.py` file imports what it needs.

**`#Binding` is inherited from the package.** A module file that lacks a
`#Binding` section inherits its binding from the project's `binding.lob`.
A standalone `.lob` file not in a named package may include `#Binding`
directly in its own post-text. Any file in a directory structure or
multi-file package without a `binding.lob` is an error.

**Block termination.** All indented blocks (code, `~example`, `~property`,
`#Tests` assertions) use the same rule: dedent terminates. A block body
is the contiguous region following the opener where every non-blank line
is indented. Blank lines within the region are part of the block. The
block ends at the first non-blank line with less indentation than the
body. There are no special-case terminators; headings and `~sigils`
terminate blocks only because they start at column zero.

**Cross-references use `##Name` syntax.** A cross-reference to a section
in prose uses the same `##Name` sigil as a subheading. A `##` at the
start of a line is a heading; `##` mid-prose is a reference. The tooling
validates references against the name-graph.

---

## Tooling Architecture

The literate layer (parser, name-graph, claim runner, diagnostics) is
independent of the execution substrate. Three language bindings exist
today — Python (the original target, ecosystem access via Hypothesis
and the rest of PyPI), Haskell (the type safety exploration this
architecture was built to eventually support), and TypeScript (browser-
and Node-targeted code) — each realizing the same claim model through
its own toolchain. See each binding's own `BINDING.md` for what it
supports and how.

**Parser:** Lark grammar (`notlob/grammar.lark`) for the `.lob` format,
using Lark's own native lexer — every structural line-type is a real
terminal in the grammar file, disambiguated by explicit priority and
line-start anchoring (see "The grammar is the specification" below for
the mechanism and rationale). Headings, code blocks, claim
sigils, post-text boundary, and reserved post-text sections all become
first-class AST nodes. The grammar file is the canonical syntax
specification; `notlob/parser.py` hands a Lark `Tree` serialisable to
JSON for use by tooling and LLM context. Parse tree access will also be
exposed via MCP.

**The parse tree is the whole source.** Every character of a `.lob` file
is in exactly one token of its parse tree, in order, so a tool can
colour or rewrite a file from its tree alone.

**Name-graph:** The central data structure of the tooling layer: the
parse tree, with cross-references. Every element of a `.lob` file is a
node: modules, sections, prose paragraphs, code blocks, bullet lists,
claims, tests, the modules `#References` lists and the import statements
it holds, the declarations of `#Binding`, and the names code defines.
Nodes and `CONTAINS` edges are a forest, one tree per file: `CONTAINS` is
position, where each node is written. `USES`, `CITES`, `IMPORTS` and
`USES_EXTERNAL` are a directed graph over the forest: what each call,
citation, listing and external declaration resolves to, each starting at
the line that makes it (an `IMPORTS` edge at its listing, a
`USES_EXTERNAL` edge at the declaration that names the file). Who owns
the syntax makes the node: a listing and a declaration are notlob's, and
`build` makes them; an import statement is the bound language's, so the
binding says where one ends (`BindingKit.split_imports`) and `enrich`
makes one node for each. What a node is (a claim, a paragraph,
a symbol) is its kind; which scope a name belongs to is derived from the
tree. Each node has its file and its first and last line. Text is held
once, on the leaf it was written in; a symbol's text is the lines of its
code block. What a consumer wants as one string is derived. An element of
the document that is missing from the graph is a bug.

The graph is exported as a view (a start, a depth and a rank; see the top
of this document), most often at one of the four named levels (`outline`,
`index`, `block`, `full`, or the ranks `1` to `4`). What a view holds is
decided once, in `notlob/view.py`, and three writers that decide nothing
write it as text, JSON or Turtle (`notlob/writers.py`); the in-memory
layout is not the wire format.

The name-graph accumulates in layers, each adding richer information:

- *Structure.* Every element of a file is a node, in one tree per file
  (`CONTAINS`), derived from the `.lob` parser alone. No language binding
  required. Sufficient for cross-reference validation, navigating the
  document, and LLM context. This layer is binding-agnostic and always
  available.

- *Symbols.* Code-level names extracted from code blocks and named
  `~property` claims by a language-specific analyser. Code block names
  (functions, classes, top-level assignments) become `NodeKind.SYMBOL`
  nodes, contained by the `CODE` leaf they are written in; any named
  functions defined within a `~property` claim are `SYMBOL` children of
  the `PROPERTY` node. A symbol holds its lines, not a copy of its text.
  The `_` convention marks anonymous witness functions and they are not
  extracted. This layer is where the binding earns its keep.

- *Cross-references.* Prose `#Label` and `##Label` mentions are
  first-class `Ref` objects extracted by the lexer. The tooling validates
  them against the name-graph using a three-step resolution order: symbol
  or subheading in the current module, then module reached via a declared
  `IMPORTS` edge. Unresolved references are build errors, reported
  alongside address mismatches before any claim runs. Successfully resolved
  mentions become `CITES` edges, from the `PROSE` leaf that holds the
  mention to the target node, emitted by `build_package` once the
  modules and their imports are known, enabling navigation and
  cross-reference analysis via `notlob query cites` and `notlob
  query cited-by`. The leaf also holds the references as written
  (`refs`); an unresolved one has a `refs` entry and no edge.

- *Package graph.* Module addresses resolved across a package, with
  `binding.lob` providing the project root. IMPORTS edges connect
  modules via their declared `#References`; the name-graph spans the
  full package.

- *Call graph.* A build pass after symbol extraction, `add_uses_edges`,
  uses each binding's `extract_calls` to scan the code of symbols, claims
  and tests for references to other symbols and emits `USES` edges.  The
  edges are intra- and cross-module; the distinction is derivable from the
  tree (a node's module is the root of its tree), not from address
  strings.
  Absence of a `USES` edge means the reference was not found by static
  analysis, not that the call does not exist — see each binding's
  "Static call analysis" section for fidelity ceilings.  `USES_EXTERNAL`
  is a separate edge kind, from a `~external` declaration (a leaf of
  `binding.lob`'s tree) to the file it declares.

The seam between the structural and symbolic layers is the binding
boundary. The structural layer is the common vocabulary across all
languages; the symbolic layer is language-specific richness.

**Binding kit architecture:** A binding is not a single function; it is a
kit of cooperating tools that share a language substrate. The binding
layer is organised language-first: each binding lives in its own
`notlob/bindings/<language>/` directory, with an `__init__.py` that
assembles the kit and exposes `kit: BindingKit` plus `extract_symbols`.
The three built-in bindings broadly share a shape — `assemble.py`,
`symbols.py`, `runner.py`, `lint.py` — with binding-specific extras
where a language's toolchain needs them (TypeScript's `tokenizer.py`
for claim-completion scanning, and `typecheck.py` in place of
`lint.py`). See each directory directly for its
current file layout, rather than a listing here that only one of us
remembers to update.

Each binding directory carries a `BINDING.md` documenting its toolchain,
linter, and supported claims — the binding is the unit that determines
how a language is realized, so it documents itself there rather than in
the language reference. `notlob docs` writes the `BINDING.md` of every
registered binding, third-party ones included, as `BINDING-<language>.md`
beside `LANGUAGE.md`; a binding opts in by shipping a `BINDING.md` in its
package directory (and listing it in its package data).

**Binding registry.** Bindings are discovered at runtime via Python
entry points under the `"notlob.bindings"` group, keyed by the language
identifier that appears in `~language` declarations — see `BindingKit`'s
own docstring (just below) for the exact mechanism, including a
third-party example and where the three built-in bindings register
themselves. An unknown `~language` value is an error at command
invocation time, not at parse time — the grammar accepts any string;
the registry rejects unregistered names when the binding kit is
actually loaded.

`BindingKit` (`notlob.bindings.BindingKit`) is a dataclass that
composes callables — one per tooling concern (symbol/call extraction,
assembly, the three claim runners, compiling, linting, build) — so the
name-graph and claim runner can ask for exactly the capability they
need without coupling to a particular language. See the class's own
docstring for the full field list and each callable's signature;
duplicating that list here would just be a second copy to keep in sync
with the actual dataclass.

The declarations in a `#Binding` section (`~language python`,
`~external`, `~on-build`, `~keep-generated-src`) map to submodule
choices within the language package. `~language` is the primary axis;
everything else is secondary configuration. A package that declares
`~language python` gets the full Python kit from `bindings.python` —
including its property-testing and unit-testing tools, described below.

**Claim runner:**
- `~example` claims run as inline assertions in the assembled namespace
- `~run` claims execute only during `notlob run`; they are ignored by
  `notlob test`.  `~run` bodies of the same mode (`on-load` /
  `on-invocation`, see "`~run`'s optional mode" above) execute in
  document order, in the assembled namespace, after the module code
  has run.
- `~property` claims are executed using whichever property-testing
  library the binding provides. The binding assembles the module into a
  namespace, then exec's each `~property` block into a *fresh copy* of
  that namespace (isolating the ephemeral witness function from the
  module's permanent state). The binding then calls the decorated
  function; the property-testing library (e.g. Hypothesis) drives the
  execution.
- `~proof` claims are reserved for future formal verification integration

**The binding — not a per-project declaration — selects the
property-testing and unit-testing library.** An earlier design had
authors write `~property-testing hypothesis` / `~unit-testing pytest`
in `binding.lob`; this was never actually part of the grammar
(`#Binding` only ever accepted `~language`, `~external`, `~on-build`,
`~keep-generated-src`) and was removed as a documented breaking change
in 0.5.2. Each binding now provides one fixed choice, unconditionally,
as part of its toolchain:

- The Python binding injects a Hypothesis namespace into every
  `~property` claim, and pytest helpers into `#Tests` assertion
  namespaces — see `_build_property_ns`/`_build_test_ns` in
  `notlob/bindings/python/runner.py` for the exact names. Authors do
  not import either; the binding provides them, and no `binding.lob`
  declaration is needed beyond `~language python`.
- The Haskell binding runs `~property` claims through QuickCheck, again
  with no separate declaration beyond `~language haskell`.

Wanting a *different* property-testing or unit-testing library for a
language is not a per-project configuration choice — it means writing
an alternative binding (a hypothetical `haskell-2` using a different
property-testing library, say), since the binding is the thing that
owns the choice of tooling and how it wires into claim namespaces. The
`~property` sigil itself stays language- and library-agnostic; only the
binding's implementation is tied to a specific library.

**CLI commands.** The notlob command surface:

- `notlob run` / `lob` — assemble and execute a module.  Runs `~run`
  claims in document order after the module code.  For compiled
  languages (Haskell) this invokes the compiler and runtime; for
  interpreted languages it exec's directly.
- `notlob test` — run all claims (examples, properties, #Tests) and
  report results by address.  First runs the binding's compile step
  when it declares one (`kit.compile`, for a runner that does not
  compile the code itself: TypeScript's `tsx` does not type-check, so
  `tsc` does); a compile error (`ERROR <compile>`) stops the module's
  claims and counts as a failure, whatever `--only` asks for.  Runs the
  linter when the binding declares one (`kit.lint is not None`).  If a
  declared tool is missing the run fails (`ERROR <compile>` or
  `ERROR <lint>`) rather than silently skipping — a missing checker is
  never reported as a pass.  Exit 1 on any failure or lint diagnostic.
  `--only lint|examples|props|tests` restricts which check types run.
- `notlob build` — write the files the binding builds of a module (or
  of all project modules, each file once) to an output directory
  (default: `dist/`): for Python, a file for each module under the
  project package; for TypeScript and Haskell, one file per module with
  what it needs inlined.  Claims run first, module by module; the
  build stops at the first module with a failed claim, but not on
  lint.  After assembly,
  runs the `~on-build` hook if declared in `binding.lob`.  The last line
  is the verdict (`BUILT ...` or `ERROR <build> ...`).  The primary
  entry point for browser-target languages.
- `notlob weave` — render a `.lob` file (or project) as Markdown.
- `notlob graph` — the package name-graph, as a view at one of four
  levels (`outline`, `index`, `block`, `full`): as text for a reader
  (each file and its outline, or at `full` its lines), or as JSON or
  Turtle for a program.
- `notlob query` — navigate the name-graph from the command line
  (`children`, `resolve`, `search`, `imports`, `imported-by`, `callers`,
  `callees`, `cites`, `cited-by`, and `content`, the view started at an
  address).
- `notlob docs` — write the language reference to `notlob-docs/`.
- `notlob init` — initialise a new notlob project in the current directory.
- `notlob new` — create a new `.lob` module in the current project.

All file-targeting commands accept either a filesystem path or a module
address via `-m` (resolved from CWD against the nearest `binding.lob`).

**Document output (weave).** The runtime can render a `.lob` file or
package as a human-readable document — the complement of execution.
Target formats:

- *Markdown* — implemented (`notlob weave`).  Module heading becomes
  `# Title`; subheadings become `## Subheading`; prose blocks become
  paragraphs; code blocks become fenced code blocks tagged with the
  binding's language; inline `##Label` refs become local anchor links.
  Claims render as labelled blocks (`~example` as `**Example:**`,
  `~property`/named `~test` as `**Property:**`) distinct from plain
  code; `~run` claims are omitted.  A package weave (no path given)
  prints every module in the project, in sorted path order, to
  stdout, separated by `---` dividers — not separate `.md` files.

- *Typst* — medium-term target for typeset PDF output.  Typst is chosen
  over LaTeX because notlob source uses `#` heavily; generating LaTeX
  would require escaping a minefield of special characters.  Typst has
  no such conflict and produces comparable output with far less
  ceremony.  Claims map naturally to Typst theorem/example environments;
  cross-references become typed `@label` citations backed by the
  name-graph.

The weave operation exposes the same validated cross-reference structure
that the runtime uses — a rendered document cannot contain a dead link
to a node that does not exist.

**Diagnostics:** Failures report by node address, not line number. A
failing claim in `##Stacking Discounts` says so. The node has a prose
face, a claim face, and an executable face; all three are candidates for
being wrong.

**LLM harness:** Feed a `.lob` file as context; ask for extension or
modification; evaluate whether the linked structure produces less aberrant
output than equivalent unstructured code. This is an early experiment
worth running before the claim runner is complete.

---

## The grammar is the specification

`grammar.lark` is the canonical, declarative definition of `.lob` syntax —
not a thin shell over hand-written Python. Every structural line-type
(`MOD_MARK`, `SUB_MARK`, `SIGIL`, `TEST_MARK`, `INDENT`, `BLANK`,
`BULLET_MARK`, `SEPARATOR`, the reserved post-text heads) is a native Lark
terminal, matched by Lark's own contextual lexer directly against
source text. `notlob/parser.py` is a thin adapter around that parse —
normalising raw token values (stripping the newline each line-terminal
consumes) — not a second parsing pass in disguise.

The grammar file carries its own detailed comments, right beside the
terminals they describe, covering: the disambiguation mechanism (why
column-zero structural lines like `##Title` and identical text
occurring inline mid-prose need explicit terminal **priority** as a
tie-break, not just contextual lexing — the same category of thing as
"longest match, first rule wins" or a dangling-`else` convention); the
closed sigil vocabulary (why `SIGIL`, `_PROPERTY_MARK` and `_TEST_MARK`
together make an unrecognised `~word` fail to lex entirely rather than
silently misparsing as prose, and why `~test` is its own terminal rather than
part of `SIGIL`); and why flat per-line `INDENT`/`BLANK` terminals are
sufficient for notlob's binary indentation, with no nested indent-stack
problem to solve. That's the authoritative account, kept current by
necessity — restating it here would just be a second copy for the two
documents to quietly disagree about, which is exactly the trap a
section titled "the grammar is the specification" shouldn't fall into.

---

## What tools can build on

Notlob is meant to be built on: editors, weavers, visualisers, CI
summaries, agents. For a language whose premise is that the document is
the program, the parse tree and the name-graph are the tooling API, in
the way `go/ast` and Python's `ast` are for those languages, not
incidental internals. But not everything a tool can reach is meant to
be built on. The two layers below are a way to think about where notlob
will settle, not a contract: the outer one is what tools are meant to
use and changes with care, and the inner one is how notlob gets there
and moves when notlob needs it to.

**The outer layer.** The commands and their machine-readable output
(`--format json`, `graph --format`), the model types exported from
`notlob`, the name-graph and the JSON schemas under `notlob/schema/`,
and the `BindingKit` contract that language bindings register against.
Changes here are additive where they can be, and a breaking change is
called out in the CHANGELOG.

**Structured output has a schema.** Every structured output in the
outer layer is specified by a JSON Schema under `notlob/schema/`, not by
whatever the code happens to print. A schema ships in the package and is
written out by `notlob docs`, so an agent working in another project can
read it. A test validates real output against it, so the schema and the
code cannot drift. An output that may change carries a `version` field,
bumped on a breaking change. A new `--format json` output, or any other
structured output meant for a program to read, is not finished until its
schema is.
This is the same premise as the rest of notlob: an agent does better
against a hard formal check than against prose that describes one, and a
shape that grew organically is a shape every consumer has to guess.
Outputs that predate the rule are being brought into line;
`meta/features/2026-10-18-output-schemas` lists them.

**The inner layer.** The grammar and the Lark parse tree: its rule and
terminal names, and which position data survives. Also the runners' wire
protocols, and the human-readable text output of commands (that is for
people, not parsers; use the JSON output). A tool that reaches in here
moves when notlob does, as tools built on a compiler's internals do.

When a tool genuinely needs something from the inner layer, the answer
is to promote a narrow, specified wrapper into the outer layer, as
`go/scanner` gives Go tools a stable way to lex without freezing the
compiler's own lexer, rather than to freeze the internals. That keeps
the coupling to grammar names inside notlob, where a test can guard it,
instead of spread across every consumer.

---

## External files and build hooks

Some projects need to coordinate with files that are part of the
project but outside the `.lob` world — HTML templates, C extensions,
static assets.  Two declarations in `binding.lob` handle this:

**`~external <filename>`** — declares a file relative to the project
root that `notlob build` should be aware of.  The file is not
assembled, tested, or owned by notlob; it is passed to the build hook
and appears as a `NodeKind.EXTERNAL` node in the name-graph, outside the
module trees (connected from its declaration, a leaf of `binding.lob`'s
tree, by a `USES_EXTERNAL` edge, visible via `notlob query`). The node's
identity is the declared string, verbatim; notlob does not normalise or
resolve it.

**`~on-build <script>`** — a hook script in the binding's own language
(TypeScript for TypeScript projects, Python for Python projects).
`notlob build` runs this script after assembling artifacts, and only
when every module built (a hook may deploy, so it never sees a partial
build), passing
a JSON manifest as the path of a temporary file (first argument). Its
shape is specified by `schema/build_manifest.json` (the hook is code
written against it, so it is structured output with a schema and a
`version`):

```json
{
  "version":      1,
  "artifacts":    ["/abs/path/to/dist/module_name.ts"],
  "entry_points": ["/abs/path/to/dist/module_name.ts"],
  "externals":    ["/abs/path/to/index.html"],
  "language":     "typescript",
  "project_root": "/abs/path/to/project",
  "output_dir":   "/abs/path/to/dist"
}
```

`entry_points` is the subset of `artifacts` whose modules have `~run`
claims. A single-module build (`notlob build <file>`) runs the hook too,
with a manifest listing just that module, so a hook written for the whole
set should check what it was given.

The script owns the integration logic — injecting a bundle into an
HTML template, compiling a C extension, whatever the project needs.
notlob runs it and forwards its stdout/stderr to the terminal.

The design goal is **visibility, not friction**.  When a project
reaches outside the notlob abstraction, it should be obvious where and
why.  `binding.lob` is the right place for this declaration: it is
already the project's configuration document, and its prose body can
explain the intent.  A developer or agent doing a cold read sees both
the declaration and the explanation in one file.

The hook is "slightly discouraged" by the requirement to write a script,
but deliberately not more than that — determined developers will break
abstractions regardless.  The seam should be explicit, not painful.

`~external` and `~on-build` are only valid in `binding.lob`, never in
individual `.lob` modules.  Module-level `#References` remains
homogeneous: lob-module references and language package imports only.
Mixing external file references into `#References` would risk the
anti-pattern of thin `.lob` wrappers over collections of external
source files.

---

## Later Features

**TypeScript style linting.** The TypeScript binding has no linter.
Its `tsc --noEmit` type check is its compile step, not lint: `tsx`
skips type errors at runtime, so `tsc` is what refuses code that does
not compile. A *style* linter — Biome (fast, zero-config,
ruff-equivalent) or ESLint — would be the binding's lint; this is not
yet implemented.

**TypeScript build output.** `notlob build` for TypeScript currently
produces a `.ts` source file.  The natural next step is to invoke
esbuild (a transitive dependency of tsx) to produce a bundled `.js`
file directly, so the build artifact is browser-runnable without a
separate bundling step.  The `~on-build` hook mechanism handles this
today (see `examples/ts-media/inject-script.ts`); native bundling in
`build_typescript` would make it the default.

**Cross-reference aliasing.** Cross-references use `##Name` syntax in
prose, validated against the name-graph. A future extension would
allow aliasing long reference names — display text separate from the
node address, as in LaTeX `\ref` with custom text or named imports in
programming languages.

**Kit bindings.** A `#Binding` section should eventually be able to
import a named `.lob` package defining a standard toolset —
`import notlob/bindings/python-hypothesis` — making the binding itself a
literate document inspectable in the same format.

**Typst weave.** A Typst backend for `notlob weave` producing PDF.
Claims become typed environments (example, property/invariant);
cross-references become `@label` citations.  Typst is preferred over
direct LaTeX generation because the notlob `#` syntax conflicts with
LaTeX comment characters.

**Multi-language projects and scoped bindings.** Today `binding.lob`
declares a single `~language` that applies to the whole project.  The
natural extension is `~language` as a sigil at section or code-block
level, overriding the project default for that scope — a `##` subheading
could declare `~language typescript` and have its code blocks dispatched
to the TypeScript runner while the rest of the file runs Python.  This
keeps single-language projects unchanged and makes full-stack
colocations expressible without a new file format or filesystem
discovery mechanism.  The grammar already distinguishes sigils by
position, and a language declared on a section would apply to that
section's subtree of the name-graph: a language scope, separate from the
name scopes that modules and properties open.  How full-stack projects
will naturally organise themselves — colocated concepts in one file, or
separate subtrees — is an open question best answered by real usage
before the scoped-binding dispatch is extended.  (The registry that makes
third-party bindings possible is already implemented; see the Binding
registry section above.)

**Tree-sitter grammar.** A `grammar.js` living in this repository
(not a separate package — `grammar.js` *is* the canonical notlob
grammar, not a reimplementation of one).  The primary motivation is
editor tooling: syntax highlighting, language injection of Python into
code blocks, and navigation queries.  The compiled C parser is
generated by CI and committed; users never run `tree-sitter generate`.

---

## What This Is Not

Not a full executable language compiler. Cautious about grand claims. The
name is not a palindrome and the project is not finished. It is an
ongoing exploration of whether the document structure is the right place to put
the theory that Naur says lives in programmers' heads and Fox says should
be transmissible.
