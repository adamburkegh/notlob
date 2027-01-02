# Prose as data: code that reads its project's sections

**Status:** design (Adam, 2026-12-24). Not started. Decisions still
open are marked **Open**, each with a recommendation; they are Adam's.
**Supersedes** the bookmark
`meta/features/2026-10-27-claims-about-own-structure/`, whose claims
over a project's own structure become the internal level below.

## The aim

Today prose points at code (`CITES`) and code points at code (`USES`).
Nothing points from code to prose. On content-heavy projects the text
is data, and code wants to read it:

* **Curtain**: the setting and description text of a scene are plain
  prose sections, which the page's code shows.
* **A technical paper**: some text blocks live in the literate code,
  and the code that builds the paper includes them.

Claims read the same values, since they are assembled with the module.

## Decided

* **The values are generated, not the graph exposed.** At assembly
  the binding writes a section's content as plain values in its own
  language. A built artefact needs no notlob at run time, which matters
  for an esbuild page and for Haskell and TypeScript, where
  `import notlob` was never possible.
* **Two levels.** A *supported* level: a few curated types with their
  own versioned schema, a projection of the graph's types rather than
  the types themselves, so an internal rename (as `CITES` was) does not
  break user code. An *internal* level: the full graph document, under
  a name that says so, with no compatibility promise; for notlob's own
  drift tests, notlob-vids, and claims about a project's structure.
* **A section is the unit.** Paragraphs and lists are positional
  (`paddock#Setting#prose#1`) and would break when one is added above;
  a heading has a name the author chose. Every section is readable:
  there is no export marker.
* **Prose only.** A section's code blocks are not exposed as text
  (Adam: leave code reflection out of the first version, possibly all
  versions). The symbols they define are reached as symbols, as now.
* **Words are levels.** A heading maps to a path the way a module
  title maps to its file: lowercased, each word a level.
* **The graph holds the neutral path; the binding spells it.** A code
  name is binding-dependent, so it is not in the graph.
* **A use is an edge.** Code that uses a section gets a `USES` edge to
  the section node, so the graph knows which code depends on which
  prose, and renaming the heading breaks `notlob test`, not the page.

## The supported level

A section's value, in Python:

```python
setting.title     # "Setting"
setting.address   # "curtain/paddock#Setting"
setting.prose     # one string per paragraph
setting.bullets   # each list, one string per bullet
```

TypeScript gets the same as a readonly object, Haskell as a record. The
shape is specified by a schema, `notlob/schema/section.json`, with a
`version`, as `build_manifest.json` specifies the hook's manifest. The
schema is the contract; each binding's generated values are tested
against it.

## The neutral path

`module_address` already turns a title into a path:

```python
def module_address(title: str) -> str:
    return title.lower().replace(" ", "/")
```

The same rule applied to a heading, below its module:

```
pricing/discounts  ##Stacking Discounts
    ->  pricing/discounts/stacking/discounts
```

The function sits beside `module_address` and `named_address` in
`graph.py`. It names no language.

### Clashes the graph checks

Heading and module addresses are spelled apart today (`pricing#Discounts`,
`pricing/discounts`), so the one-namespace check cannot see these. On
the neutral path it can, and reports each naming both lines, as the
one-namespace check does now:

1. **A heading against a module.** `##Discounts` in `pricing` and the
   module `pricing/discounts` are both `pricing.discounts` when
   qualified.
2. **A heading inside another, against a content field.** `##Stacking`
   and `##Stacking Discounts` are a natural parent and child, and are
   allowed: the parent's value carries the child as an attribute. A
   child word that is a content field (`##Stacking Title` beside
   `##Stacking`) clashes.
3. **Case.** `##Setting` and a function `setting` are distinct names in
   the graph and one name in code.

### What the binding does

The binding spells the neutral path in its language and owns what only
it knows. Python joins levels with `.`; Haskell capitalises module
levels. Keywords are the binding's alone: `##For Loops`, `##In
Practice` and `##Class Design` all hit Python keywords. The keyword rule
sits in the binding kit beside `split_imports` and `extract_symbols`. If
spelling makes a clash of its own, the binding reports it when it lints
or assembles.

## How code reaches a section: the import made consistent

Adam's first sketch used a language import:

```python
from curtain.paddock import cards
```

The listing in `#References` is the import, and it is being made
consistent first, in `meta/features/2026-12-27-module-namespaces/`:
each module a namespace of its own, a listed module's names usable
qualified or unqualified, and a conflict requiring qualification. A
section is one more name a listing brings, under the same rule:
`setting` and `curtain.paddock.setting` both reach it, as `load_play`
and `gutenberg.corpus.load_play` both reach a function. That matters
more for sections than for symbols, since headings repeat across
modules (`##Overview`, `##Examples`, a `##Setting` in every scene).
Section names are ordinary words that parameters and locals share
(`setting`, `examples`), so the namespaces slice that resolves uses
through scope, a local shadowing a listed name, is what keeps those
from being reported as ambiguous.

## Open

### The form of the text

Prose holds `#References`, `*emphasis*` and backticks. Choices: as
written; as Markdown, as weave renders it; plain, with markup stripped.
**Recommended:** as written, with the references resolved alongside,
each with its address and display text. That is enough for Curtain to
make links and for a paper to make `\ref`s, and notlob does not pick a
renderer for either.

### Keywords

* **Escape (recommended):** each binding's own convention, for Python a
  trailing underscore (`for_.loops`, as PEP 8's `class_`). Headings are
  prose first; the code bends to them.
* **Report:** a heading that spells a keyword is an error, and the
  author renames it. Simpler, but rules out ordinary titles.

### The internal level's name and shape

Under what name the full graph document reaches code (`notlob.internal`
was the working name), and whether it is the `full` graph document or a
narrower view. Not needed for the first slices.

## Out of scope

* Code blocks as text (see *Decided*).
* Writing to prose: the values are read-only.
* A single paragraph or list as the unit.

## Slices

Each slice leaves the suite green and is useful alone. None starts
until module namespaces are bedded down in every binding (Adam,
2026-12-27): only slice 2 strictly needs them and slice 1 could go
first, but interleaving the two would overcomplicate it.

1. **The neutral path and its clash check.** The function in `graph.py`
   and clashes 1 to 3.
   No code sees a section yet. Run the check over `examples/` first:
   existing projects may clash (`##Parser` beside `parser`), which says
   whether it starts as an error or as advisory.
2. **The schema and Python.** `section.json`; the Python binding writes
   the values of the sections a module uses, links the use as a `USES`
   edge, and loads the listed module as for any other use. Claims see
   the values.
3. **TypeScript**, against the same schema. Curtain is the first user.
4. **Haskell.**
5. **The internal level**, taking up the bookmark's claims about a
   project's own structure.
