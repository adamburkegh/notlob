# Notlob Language Reference

Notlob is a literate programming format. Source files (`.lob`) combine
prose, executable code, and verifiable claims in a single document.
A `.lob` file is read as structured text,
executed as a program, rendered as a document, and traversed as a
name-graph — all from the same source.

---

## File structure

A `.lob` file is UTF-8 text with this shape:

```
#Module Title

Body — prose and code, organised into subheadings.

---

Post-text — reserved sections (#Tests, #Binding, #References, #Appendix).
```

The title line is required. The `---` separator and post-text are
optional. Everything before `---` is the **body**; everything after
is the **post-text**.

The formal syntax is `grammar.lark`, written beside this file by
`notlob docs`. Where this reference is unclear at an edge, the grammar
decides.

---

## Module title

The first line must be a `#Title` heading. The title is the module's
human-facing name and determines its address in the project graph.

Address derivation:

- `#Roman Numerals`         → `roman/numerals`
- `#Pricing Discounts`      → `pricing/discounts`
- `#HTTP Client`            → `http/client`

Words are lowercased and separated by `/`. The tooling enforces
consistency: `notlob test` reports an address mismatch if the
title-derived address does not match the file path.

---

## Names

A name is the text of a module's title line, of a `##heading` or `##group`,
of a `~property` or a `~test` line, or of an `#Appendix` title. `#`, `##`
and the `~` word are the marker, not the name, so `###Notes` is a name
(`#Notes`) that holds a `#`.

A name holds no `#`, because `#` is notlob's address separator and its
reference sigil: a name that held one could not be cited, and would make
an address that reads as two. It is an error, from parsing, with the file
and line:

```
ERROR  <parse>  sharp.lob:5: a name may not hold '#': 'Calling C# from Python'
```

A name has at least one character that is not a space, so a bare `##` is
an error too. The spaces between the marker and the name, and after it, are
not part of it; the spaces inside it are kept. A `~property` may have no
name, and an `#Appendix` no title; with one, `#Appendix` is followed by a
space (`#AppendixNotes` and `#Appendix: Notes` are errors).

Only these are names. A `#` is fine in prose (`C# and issue #5`), in code,
in an assertion, in a `~external` value (`index.html#top`, a URL with a
fragment) and, as the address of a positional node, in `prose#1`.

In a project, a `.lob` file that does not parse stops the command: nothing
goes to stdout, the exit code is 1, and each such file is reported on stderr
with its line, the file relative to the project root:

```
ERROR  <parse>  pricing/discounts.lob:17: a name may not hold '#': 'C#'
```

---

## Body

The body contains prose paragraphs and indented code blocks, optionally
organised into subheadings.

**Prose** — ordinary paragraphs at column 0.

**Code** — indented 4 spaces. Contiguous indented lines (blank lines
permitted within) form one code block.

**Claims** — `~sigil` lines at column 0, followed by indented content.
See the Claims section below.

**Subheadings** — `##Name` at column 0, introducing a named section.

**Bullet lists** — lines beginning with `* ` (or a bare `*`) at column 0.
Consecutive bullet lines form one list. Only `*` is a bullet; an
indented `*` line is code, not a bullet. A bullet's text is prose, so
`#Name` cross-references in it are live. Prefer prose for explanation:
`notlob check` flags more than one bullet list in a single section as a
style smell (see Linting and checks).

```
#Fibonacci

Computes Fibonacci numbers recursively.

    def fib(n: int) -> int:
        if n <= 1:
            return n
        return fib(n - 1) + fib(n - 2)

~example
    fib(10) == 55
    fib(0)  == 0

##Memoised variant

    from functools import lru_cache

    @lru_cache
    def fib_fast(n: int) -> int:
        if n <= 1:
            return n
        return fib_fast(n - 1) + fib_fast(n - 2)
```

---

## Claims

Claims are verifiable statements attached to the module. Each begins
with a `~sigil` line at column 0 and is followed by indented content.

The sigil vocabulary is closed: `~example`, `~run`, and `~property` are
the only recognised claim sigils. An unrecognised `~word` is a parse
error, not a silent no-op. (`~test` is a related but separate sigil,
legal only inside a `#Tests` `##group` — see [#Tests](#tests) below.)

A claim's body ends at the first line that is neither indented nor
blank. An indented code block that follows a claim directly, even
across blank lines, is therefore part of the claim, not a code block of
its own. Always put at least a line of prose between a claim and the
code that comes next; it keeps the claim and the code apart, and it is
better literate style anyway, since prose should introduce code. When a
definition does get absorbed this way, `notlob test` reports the line as
a statement where an assertion was expected and says why.

### ~example

One or more boolean expressions, each expected to be true.

```
~example
    fib(10) == 55
    fib(1)  == 1
```

Run during `notlob test`. Not included in `notlob build` output.

### ~property

A property-based test using whichever property-testing library the
binding provides — Hypothesis for Python, QuickCheck for Haskell,
fast-check for TypeScript. No declaration needed beyond `~language`;
this example is the Python binding's Hypothesis syntax. Receives
`@given` decoration automatically; authors do not import the library
directly.

```
~property
    @given(n=st.integers(min_value=0, max_value=50))
    def _(n):
        assert fib(n) >= 0
```

Named properties (`~property commutativity`) create a navigable node
in the name-graph.

### ~run

Code that executes during `notlob run` (and in `notlob build` output)
only — never during `notlob test`. Side-effecting code (printing, I/O)
belongs here or in a function called from here.

```
~run
    print(fib(10))
```

`~run` takes an optional mode — a closed pair, not free text:

- `~run on-invocation` (the default for bare `~run`) fires only when
  the built artifact is the thing actually being executed, not when
  something else merely imports it. The notlob equivalent of
  `if __name__ == "__main__":`.
- `~run on-load` fires unconditionally, the moment the artifact is
  loaded at all — the natural fit for browser-target code (DOM wiring,
  event listeners), where being loaded by the page *is* the deliberate
  execution moment.

Both can appear in the same module — code that should always wire up
on load, plus a heavier entry point that only fires when directly
invoked, are not mutually exclusive.

```
~run on-load
    document.getElementById('run').addEventListener('click', runAll);

~run on-invocation
    console.log('running standalone');
```

Support is binding-dependent:

- **Python** — `on-invocation` is the normal case; `on-load` is legal
  but unusual.
- **TypeScript** — both are meaningful: `on-invocation` for
  Node-targeted code, `on-load` for browser-targeted code.
- **Haskell** — `on-load` is a build-time error (Haskell's `import`
  never runs `IO` actions merely by loading a module, so it has no
  meaningful translation there). Bare `~run` and `~run on-invocation`
  are equivalent.

---

## Post-text sections

After the `---` separator, the post-text contains named sections
(`#SectionName`). Four have reserved meaning:

### #Tests

Assertion blocks — epistemically humble, exhaustive, grouped by `##`
subheadings. Bare assertions have the same syntax as `~example` but
belong to the appendix rather than the argument. Prose commentary may
be freely interleaved with assertions, both directly under `#Tests`
and within a `##group` — the same literate-programming style as the
rest of the document.

```
#Tests

Basic identities, checked directly against the closed-form values.

##base cases
    fib(0) == 0
    fib(1) == 1

##larger values
    fib(10) == 55
    fib(20) == 6765
```

An individual assertion can be named with `~test <name>`, so it is
addressable the way `def test_specific_thing():` names a pytest
test — unlike a bare line, which is only addressable through its block
(`roman/numerals#Tests#larger values#test#1`). `~test` has no bare
(nameless) form; naming is the point of using it over a plain assertion
line.

```
##larger values
    fib(10) == 55

~test known_large_value
    fib(50) == 12586269025
```

Bare assertions, `~test <name>` blocks, and prose commentary can repeat
and interleave in any order within one group. All assertion lines
sharing one block of bare lines or one `~test` block share a single
address — `roman/numerals#Tests#larger values#test#1` for the bare block
above (a block is numbered within its group, and prose commentary ends
it), or `roman/numerals#Tests#larger values#known_large_value` for the
named one — and the runner reports each assertion under it with its own
source line, not a separate address per line.

### #Binding

Project-level configuration. Appears in `binding.lob` only.

```
#Binding
    ~language python
```

Available declarations:

| Sigil                  | Values                                                    |
|------------------------|------------------------------------------------------------|
| `~language`            | `python`, `haskell`, `typescript`                          |
| `~external`            | a filename, relative to the project root, that `notlob build` should be aware of but not assemble |
| `~on-build`            | a script path, in the project's own language, run after `notlob build` assembles artifacts; not run if any module fails to build |
| `~keep-generated-src`  | a directory path for writing generated source alongside the normal build output, for debugging |

Property-testing (Hypothesis, QuickCheck, fast-check) and unit-testing
(pytest) tools are provided by the binding itself, not declared here —
see [Toolchains](#toolchains).

### #References

Declares this module's dependencies.

```
#References
    #Fibonacci          ← lob module reference (resolved by title)
    from decimal import Decimal   ← language import (passed through)
```

Two kinds of entry:
- **Lob-ref** — a line beginning with `#`. Resolved to a module in the
  same project by title; that module's names are available in this
  module's namespace.
- **Language import** — any other non-blank line. Passed through
  verbatim to the language runtime.

Lob module imports must be declared explicitly. There is no implicit
package import (not for siblings, not for the project); each module lists
exactly what it uses or cites.

**Listing, citing and loading.** A listing says this module is in
conversation with that one. It does three separate things:

- **Citing.** A prose `#Name` that names a module resolves only if the
  module is listed. Siblings list each other to cite one another.
- **Using.** A module may use only names from modules it lists. The
  Python linter reports a name from an unlisted module as undefined. A
  name the module defines itself shadows a listed module's name, so
  listing a module only to cite it constrains nothing. A bare name that
  more than one listed module defines, and the module itself does not,
  is ambiguous, as in Haskell: using it is an `[ambiguity]` error naming
  them all. A parameter or a local shadows them all, as in Python.
- **Loading.** A module runs with the code of the modules it *needs*: those
  it lists whose names its code uses (calls, references, in the body or in
  its claims; a name inside a string or comment does not count), and what
  those need, each once and before it. A listing that the code does not
  use is a *citation*: it loads nothing.

So if `Top` lists `Middle` and `Middle` lists `Base`, `Middle`'s code can
use `Base` whether it is loaded by itself or by `Top`: a module that works
on its own works when another module uses it, and `Top` need not list
`Base` just to make `Middle` run.

**Listings may be circular.** An overview module can list the parts it
explains and cite them in prose; the parts can list the overview, or
anything above them. Only a cycle of *need* is an error: if `A`'s code
uses names `B` defines and `B`'s code uses names `A` defines, no load order
exists, and `notlob test` reports `circular code dependency: a -> b -> a`.
Cycles made of citations are fine.

A listing you neither use in code nor mention in prose is an `[imports]`
error. A module is not loaded just because it is listed, so do not list
one in the hope of running its top-level code: use it, or import it in
`#References` as well (`import notlob_vids.pandas_fixes`), which needs
it whether or not the code uses its names. Where a binding
cannot tell what a module uses, the address tree decides: a listing of a
descendant is a citation and any other listing is loaded. Anything else a
lob-ref does or does not bring into scope depends on the binding; see
[Toolchains](#toolchains).

### #Appendix

An open extension point for content that doesn't belong in the main
narrative — a glossary, supporting helper code, supplementary notes —
without being test-support specifically. `#Appendix` optionally
carries a title (`#Appendix Glossary`); its body is a regular body
(prose, code, subheadings, claims), so `##Subheading` inside it works
exactly like a body subheading, including being cross-referenceable by
`##Name` from the main module body.

An appendix is addressed by its title: `#Appendix Glossary` is
`module#Glossary`, and a bare `#Appendix` is `module#Appendix`. What is
written in it is addressed from there (`module#Glossary#prose#1`). A title
is a name like a heading's, so writing one twice in a file, two bare
`#Appendix` sections, or an `#Appendix Glossary` beside a `##Glossary` is an
address collision. An `#Appendix Glossary` and a bare `#Appendix` together
are not.

Code blocks in `#Appendix` are assembled exactly like main-body code —
in scope for `~example`/`#Tests`/`~property` claims, and included in
`notlob build`/`notlob run` output. There's no test-only special case:
an author might move a shared test fixture there, or just as easily a
supporting helper that the main argument's code genuinely calls at
runtime — both need to actually work, not just parse.

```
---

#Appendix Glossary

##Discount Strategy

A multiplier in [0,1] representing the fraction of the price to retain.
```

```
See ##Discount Strategy for the definition.
```

---

## Project structure

A notlob project is a directory tree rooted at `binding.lob`.

```
my-project/
  AGENTS.md              agent orientation (checked in)
  binding.lob            project manifest
  hello.lob              a module  (address: hello)
  pricing/
    discounts.lob        address: pricing/discounts
  notlob-docs/           generated reference docs (not checked in)
    LANGUAGE.md
```

`binding.lob` is the project root marker. It is not a regular module —
it carries only the `#Binding` post-text section.

**Module address** — the file path relative to the project root,
without the `.lob` extension. Forward slashes on all platforms.

**Discovery** — whole-project commands (`test`, `check`, `build`,
`graph`) take every `**/*.lob` under the project root, including any
nested project's modules. There is no ignore mechanism yet.

**One namespace per module** — a subheading and a symbol in the same
module cannot share a name. The collision is reported as an error naming
both lines.

**The project package** — every module is under one package, named by
the heading of `binding.lob` (a file in no project is its own package,
named by its own heading). Below it a module's path follows its address.
Code can name a listed module in full through the package, as well as
use the names it brings bare; a name two listed modules define must be
named in full. Each binding spells the package in its own language's
convention: Python's for `#Notlob Vids` is `notlob_vids`, so
`notlob_vids.board.height()`. Python writes each module as a file of
its own; the other bindings still inline what a module needs into one
file. See [Toolchains](#toolchains).

Shorter forms are the language's own imports, written in `#References`
beside the listing:

```
#References
    #Board
    import notlob_vids.board as board
```

The listing is required: an import of a project module that the
importing module does not list is an `[imports]` error saying which
heading to list. The listing names the module; the import says only
how the code spells it. What names an import binds is the binding's
business, not the graph's, so `notlob graph` shows the import reaching
`#Board` but not each use of `board.height()`.

---

## Cross-references in prose

`#Name` and `##Name` in prose are live cross-references validated
against the name-graph.

- `##Name` — refers to a subheading in the current module.
- `#Name` — resolves in order: symbol in current module, subheading in
  current module, module listed in `#References`. A module that is not
  listed does not resolve, however near it is: the scope of a citation is
  what the author lists, as in a paper's bibliography.

A reference's first letter must be uppercase (or, for scripts with no
case distinction at all — CJK, Arabic, Hebrew, Thai, Devanagari, etc.
— any letter). This is what tells `#pricing` (lowercase, stays
ordinary prose — a casual mention, not a link) apart from `#Pricing`
(a real cross-reference); `#日本語` needs no capitalisation to count,
since Japanese has no case to require. Every word in a multi-word
reference (`#Pricing Discounts`) is checked the same way.

An unresolved reference is a build error. References are
machine-validated; rendered output cannot contain dead links.

---

## Worked example

```
#Pricing Discounts

A discount strategy is a multiplier in [0,1] representing the fraction
of the price to retain. See ##Stacking Discounts.

    def apply_discount(strategy: Decimal, price: Decimal) -> Decimal:
        return price * strategy

~example
    apply_discount(Decimal('0.8'), Decimal('100')) == Decimal('80')

##Stacking Discounts

Strategies compose multiplicatively. Two successive discounts of 20%
and 10% yield 72% of the original — not 70%.

~example
    (apply_discount(Decimal('0.8'),
                    apply_discount(Decimal('0.9'), Decimal('100')))
     == Decimal('72'))

~property
    @given(
        s1=st.decimals(min_value=0, max_value=1, allow_nan=False),
        s2=st.decimals(min_value=0, max_value=1, allow_nan=False),
        price=st.decimals(min_value=Decimal('0'), allow_nan=False),
    )
    def _(s1, s2, price):
        assert (apply_discount(s1, apply_discount(s2, price))
                == apply_discount(s1 * s2, price))

---

#Tests

##boundary conditions
    apply_discount(Decimal('1'), Decimal('100')) == Decimal('100')
    apply_discount(Decimal('0'), Decimal('100')) == Decimal('0')

#Binding
    ~language python

#References
    #Pricing Base
    from decimal import Decimal
```

---

## Linting and checks

Notlob enforces quality at two levels, both run automatically during
`notlob test` (and `notlob build`). Before either, code that does not
compile is an error: where a binding's runner does not compile the code
itself (TypeScript's `tsx` does not type-check), the binding compiles
it first (`tsc`). A compile error is reported as `ERROR  <compile>`; the
module runs no claims, fails `notlob test` and stops `notlob build`.

**Linting** — each language binding may define a linter. When it does,
that linter is part of the test contract: a lint finding fails
`notlob test`. It does not stop `notlob build`, which names the modules
with lint on its last line. If a binding declares a linter but its tool is not
installed, `notlob test` fails with an error rather than silently
skipping the check — a missing checker is never reported as a pass. A
binding may also declare no linter at all, which is fine.

**Semantic checks** (`notlob check`) — analyse the name-graph for
consistency. Two are errors; the rest are advisory nudges:

| Check         | Severity  | Flags                                            |
|---------------|-----------|--------------------------------------------------|
| `imports`     | error     | a module imports another but uses none of its symbols |
| `ambiguity`   | error     | a bare name used that more than one listed module defines, and the module itself does not |
| `typos`       | advisory  | near-duplicate symbol names (likely misspellings), not a numbered series (`thing1`, `thing2`) |
| `conventions` | advisory  | inconsistent verb prefixes for one concept (`get_` vs `fetch_`) |
| `titles`      | advisory  | near-duplicate module / subheading titles         |
| `references`  | advisory  | a symbol named in prose without a `#` cross-reference |
| `style`       | advisory  | more than one bullet list in a section            |
| `quantifier`  | advisory  | a quantified claim about behaviour ("each token fires...") with no `~example`/`~property` in that section |

`notlob check -v` adds a coverage summary; `--only <names>` runs a
subset. Advisory findings never fail the build; only error-severity
findings (and a missing linter) do.

---

## Toolchains

Each language binding needs its tools available; how they are provided
differs by ecosystem. Binding-specific behaviour (how claims run, what
the linter sees) is in each binding's doc, written beside this file as
`BINDING-<language>.md` by `notlob docs`.

- **Python** — `ruff`, `pytest`, and `hypothesis` ship with notlob and
  are always available, regardless of your project's own environment.
  Everything else — the module's own code, and any third-party
  libraries it imports — runs under whatever `python` your shell's
  `PATH` resolves (an activated venv, an asdf/mise shim, ...), the same
  way `ghc`/`tsc`/other external toolchains work: install your own
  dependencies the normal way (venv, `requirements.txt`,
  `pyproject.toml`) and notlob picks them up from there.
- **TypeScript** — `tsx` (runs claims) and `typescript`/`tsc`
  (type-checks) come from npm. `notlob init --language typescript`
  scaffolds `package.json` and `tsconfig.json`; run `npm install` to
  fetch them (the npm analog of `pip install`).
- **Haskell** — `runghc` and `hlint` must be on `PATH` (e.g. via Stack).

---

## Commands

```
notlob init [--language LANG]    scaffold a new project in the current dir
notlob test [file] [--format text|json]  run all claims (project or one file)
notlob check [--only ...] [-v] [--format text|json]  run semantic checks
notlob build [file]             assemble to source artifacts in dist/
notlob run <file>               execute a module
notlob weave [file]             render as Markdown
notlob new <name>               create a new module
notlob docs [--output DIR]      write this reference to notlob-docs/
notlob query search <pattern> [--format text|json]  find nodes by label (bare word = substring)
notlob query content <address> [--format json] [--depth N]  the source at an address
notlob query children <address> list child nodes
notlob query imports <address>  modules imported by an address
notlob query imported-by <addr> modules that import an address
notlob graph [file] [--level LEVEL] [--format text|json|turtle]  the name-graph at a level
notlob mcp                      start the MCP tool server (stdin/stdout)
```

File arguments accept either a filesystem path or a module address via
`-m` (e.g. `notlob test -m pricing/discounts`).

`notlob -C DIR <command>` runs the command as if notlob had been started
in `DIR`, as `git -C` does (`notlob -C examples/retail test`). Paths after
it are relative to `DIR`, and `notlob -C DIR mcp` serves the project in
`DIR`. `DIR` itself is relative to where notlob was started; it must be an
existing directory, or notlob exits with an error before running anything.
`-C` is given once only.

`notlob mcp` offers the commands as tools, each named for its command
(`notlob_test`, `notlob_check`, `notlob_graph`, and `notlob_query_search`,
`_content`, `_children`, `_imports`, `_imported_by`, `_callers`,
`_callees`, `_cites` and `_cited_by`; `query resolve` is not offered). A
tool takes the options of its command, `format` among them, and answers as
the command does: in text unless `format` says `json` (or, for
`notlob_graph`, `turtle`). A result is what the command printed, then what
it said on stderr as a second text block when it said anything, so the
reason for a failure reaches the client and `format: json` still answers
`null` in the first block; `isError` is whether the command failed.

`notlob build` (`--output DIR`) and `notlob docs` write relative to the
current directory, not the project root.

Every `file:line` notlob prints is written `path/to/file.lob:LINE`, with
the path relative to the project root and `/` separators (outside a
project, the path as it was given). `notlob test` prints a claim written
over several lines on one, joined by single spaces.

`--format json` prints a machine-readable document to stdout (diagnostics
go to stderr) and leaves the exit code unchanged; `text` is the default.
(`--json` was this flag's old spelling, and is gone.)
`notlob test --format json` prints
`{version, summary, claims, lint, compile}`, plus `checks` for a
whole-project run.
Each claim has `address`, `kind` (`EXAMPLE`, `PROPERTY`, `TEST` for a
`~test`, `TEST_LINES` for a run of bare assertions), `status`, `source`
(the assertion text), `file` (relative to the project root) and `line`,
plus `left`/`right` on a failed equality; claims, lint findings, compile
errors and check findings are separate lists. The shape is specified by
`schema/test_result.json`, written beside this file by `notlob docs`, and
`version` changes on a breaking change. `notlob check --format json` prints
`{version, findings, counts}` (`schema/check_result.json`); a finding has
`check`, `message`, `addresses` and `severity` (`error` or `advisory`),
and is the same shape as an entry in `checks` above. The `notlob query`
commands that list nodes (`search`, `children`, `imports`, `imported-by`,
`callers`, `callees`, `cites`, `cited-by`) answer a reader by default
(`--format text`): a line a node, in three columns aligned within the
answer. The first is the node's sigil (`~example`, `~property`, `~run`,
`~test`), blank for what has none. The
second is its address, as the next query takes it. The third is `file:line`
relative to the project root, which for `callers`, `callees`, `cites`,
`cited-by`, `imports` and `imported-by` is where the edge is written (the
use, the citation, the listing) and for `search` and `children` is where
the node starts. A node with no file (an external file) has none. An empty
answer prints nothing, and an address that is not a node is an error on
stderr with exit code 1.
```
~example   pricing/discounts#example#1   pricing/discounts.lob:15
```
`--format json` prints the nodes as `notlob graph` does at `outline`
(`address`, `name` where the node has one, `kind`, and `mode`, `declares`,
`value` and `start_line` where they apply), and a `file` on every node, as
an answer stands on its own, as an array (`[]` when there is nothing to
list), and `resolve` a single node. An address or label that is not a node
prints `null` with exit code 1, and the error on stderr, as in text.
`resolve` is deprecated: it prints as it did and says so on stderr; use
`search`. `children` follows any edge kind the graph holds (`CONTAINS` by
default, and a section's paragraphs and code blocks are among its
children; a graph holds no `CONTAINS_INDIRECTLY`, which only `notlob graph`
writes); `search` finds the nodes whose label matches, of the `--kind`
asked for (any kind) or, without one, those an `outline` shows; `cites` and
`cited-by` give a section for a paragraph. The shapes are specified by
`schema/query_result.json`.
`content` prints the source at an address, as written: the view of the
graph started at that address, at `full`. As text, the file on a line, with
the line the node starts at when that is not the first
(`roman/numerals.lob:40`), and then the node's lines from there, which the
`.lob` syntax already labels (a heading, an indented code block, a sigil).
An address with no lines (an external file) is an error. With `--format
json` it prints the graph document of that view (`schema/name_graph.json`,
below), its root carrying the `file`. `--depth N` stops N steps down,
counting those the view shows (0 is the node alone).
`notlob graph` prints the whole project, for a reader as text by default,
and for a program as the graph itself with `--format json` or `turtle`; a
`.lob` file with no `binding.lob` above it is a project of one file, whose
`file` is the path given. A level (`--level`) says how much, by name or by
its rank, `1` to `4`, and means the same content in each form; each level
holds the one before:

* `outline` (1, the default) is the structure of each file: its headings,
  symbols, claims, tests and sections, and what is written in what.
* `index` (2) adds the references (`uses`, `cites`, `imports`), each under
  the node an `outline` shows that holds it, and the `#Binding`
  declarations.
* `block` (3) adds the blocks of each file: paragraphs, code blocks, bullet
  lists, listings, import statements, runs of bare assertions, and the
  region after the `---`.
* `full` (4) adds each node's own written lines, its `body`: the files
  themselves.

As text, each module is its file on a line alone, relative to the project
root, and then a line for what is written in it: the name first, and the
line it is written on in a column on the right, indented two spaces a step
by what is written in what. A reference says every line it is written on,
a run of consecutive lines as a range.
```
pricing/discounts.lob
Pricing Discounts                                  1
  cites Stacking Discounts                         9
  apply_discount                                  11
  ~example                                        14
    uses apply_discount                           15
  Stacking Discounts                              17
    ~example                                      26
      uses apply_discount                      27-28
```
A heading, group, module or symbol says its name (no hashes), a claim or a
named test its sigil and then its name, if it has one, a declaration what
it declares (`~language python`), an `#Appendix` its heading and then its
name (`Appendix Glossary`; a bare one is `Appendix`), and a node with only
a positional address the end of it (`prose#1`, `test#1`). At `full` as
text, each file is its path and then its lines (starting from the first it
has, `path.lob:65` when that is not the first), the bodies of its nodes each
at its line.

With `--format json` (`schema/name_graph.json`) it prints
`{version, level, nodes, edges}`: one tree of nodes for each file, joined by
`CONTAINS` edges, and `CONTAINS_INDIRECTLY` edges where the level does not
show what lies between a node and what is written in it (an `outline`'s
section holds the symbols its code blocks define, through the code blocks).
Only `CONTAINS` is the tree's. From `index` on there are `CITES`, `USES`,
`IMPORTS` and `USES_EXTERNAL` edges, one for each source, target and kind,
with the `lines` they are written on: a reference starts at the nearest node
an `outline` shows to where it is written (a paragraph's citation is its
section's, a call is its symbol's), at every level. An edge is in the
document only if both its ends are. A node says once what it is: its
`address`, its `name` where it has one, its `kind`, the line it begins on
(`start_line`; no line where it ends), and a `file` on the root of each tree
(a module) only. At `full` it has its `body` too: its own lines as written,
less blank lines at either end, so the bodies of a file, each placed at its
`start_line`, are the file. A `SYMBOL` and an `EXTERNAL` have none: a
symbol's lines are the code block's. `nodes` is in the order the files are
written, and the edges that make the tree come in that order too, so a
node's children are in the order they are written. `#References` and
`#Binding` are nodes like the other sections (`REFERENCES`, `BINDING`): a
listing is a `LISTING` (`#Title`), each import statement of the bound
language one `IMPORT` (a statement over several lines is one node), and each
`#Binding` line a `DECLARATION`, with `declares` (`language`, `external`,
`on-build` or `keep-generated-src`) and `value`. An `IMPORTS` edge starts at
the `#References` that lists the module, and a `USES_EXTERNAL` edge at the
`#Binding` that declares the file.

`notlob graph --format turtle` writes the same nodes and edges as RDF, at
the same `--level`: a node's kind is its class, and its other fields are
literals named as in the JSON, in camelCase (`notlob:startLine`,
`notlob:body`); every edge is a triple, its kind in camelCase the predicate
(`notlob:contains`, `notlob:usesExternal`), and an edge with lines also has
an `rdf:Statement` about that triple carrying them as `notlob:lines`, one
value a line. Its vocabulary is declared in `schema/notlob.ttl` (informal
namespace `urn:notlob:ns:`), and node IRIs are relative references, so they
resolve against wherever the file is loaded.
