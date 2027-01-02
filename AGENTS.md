# Notlob — developer guide for agents

Notlob is an environment for literate programming. Source files
(`.lob`) combine prose, executable code, and verifiable claims in a
single document. 

## Key documentation

- `notlob/docs/LANGUAGE.md` — language reference (syntax, claims,
  project structure). This is what `notlob docs` emits to new projects.
- `notlob/docs/DESIGN.md` — internal architecture and design rationale.
- `meta/origin.md` — founding conversation and intellectual background.
- `meta/bugs/` — one directory per investigated bug report, named
  `YYYY-MM-DD-slug` (dated by when filed, not resolved). Holds the
  investigation narrative and any MRE fixture files — the detail that
  doesn't belong in `CHANGELOG.md` (which stays a terse, user-facing
  summary) or in code comments (which shouldn't carry historical
  narrative). Always a directory, even for a bug that's just prose
  today. Once fixed, add a `**Resolved:** <date>, commit <sha>` note rather 
  than deleting the report — the history is the point.
- `meta/features/` — same convention, for queued feature proposals
  (`YYYY-MM-DD-slug/`, dated by when filed) that aren't being
  implemented yet. A design doc that arrives for later work goes here
  rather than being lost between conversations.
- `meta/retrospectives/` — same convention (`YYYY-MM-DD-slug/`), for a
  look back at *why* something went wrong when the fix alone doesn't
  answer that: what happened, how it was found, what let it through, and
  what changes so the class of problem is caught next time. Written for
  the bugs that point at a missing property of the project, not for every
  bug. Each author writes their own file in the directory (an agent's account 
  in `retrospective.md`, a person's commentary in a file of their own);
  don't add sections to someone else's file.

  `notlob/docs/` ships with the installed package
  (`pyproject.toml` package-data) and is aimed at notlob *users*.
  Top-level `meta/` is project background for notlob-lab
  *contributors* and is never packaged. The name is deliberately not
  `docs/`, to avoid exactly this confusion with `notlob/docs/`.


## Development setup

The project venv is `notlobenv/`. Never install into the global
interpreter.

```
python -m venv notlobenv                  create venv (if missing)
notlobenv/Scripts/pip install -e .        install in editable mode
notlobenv/Scripts/pytest                  run the full test suite
npm install                               install TypeScript toolchain (tsx, tsc, fast-check)
```

## Conventions

- 80-character line width.
- Follow Python conventions in `notlob/`; Haskell conventions in
  Haskell binding code.
- Avoid anonymous types, especially anonymous tuples:  正名
- Environment variables behave like undeclared globals. Translate one
  at the edge (reading it, or setting it for a child process) into
  arguments and data structures, and use those thereafter. No
  notlob-specific variables unless the design really forces one; a
  command-line option or a file the project declares is the usual
  alternative.
- Keep other technologies boring — this is an experiment in document
  structure, not build tooling.

