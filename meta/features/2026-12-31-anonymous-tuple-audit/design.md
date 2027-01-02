# Audit: the anonymous tuples that predate the rule

**Status:** bookmarked 2026-12-31, not started.
**Origin:** Adam, during slice 4 of module namespaces
(`2026-12-27-module-namespaces`). A fixed-length tuple type carries a
concept without its name (AGENTS.md: 正名). New ones are stopped by
`tests/test_no_anonymous_tuples.py`; the 39 sites in its `KNOWN` list
predate the rule.

## How to work it

Each site comes off by a design conversation, not a name found locally
(the test's own docstring): its concept likely runs beyond the one
function, and naming it needs that theory. So the audit groups the
sites by the concept they carry before naming anything, and brings each
group to Adam with a drafted type. Where one site's tuple turns out to
be another's (a result threaded through several functions), the group
is the unit, and its sites come off together.

A fixed site comes off `KNOWN`; the second test there says so.

## Starting points

The list in `KNOWN`, by area:

* **Runners' harness results** (`_run_harness` in each binding, three
  sites): likely one concept, what a subprocess gave back.
* **Assertion splitting** (`iter_assertions`, TypeScript's
  `_iter_assertions`): an expression and its line offset.
* **Commands** (`_answer`, `_columns`, `_require_root`, `_test_module`,
  ...), **check** (`check_conventions`, `check_titles`, `check_typos`,
  `run_checks`) and **project** (`build_package`'s collisions,
  `parse_project`'s `(path, module)` pairs).
* **The writers and the view** (`_file_lines`, `_laid_out`, `view`,
  `_references`).
* **notlob/util/**, the paper's LaTeX generators: likely the lowest
  stakes.
