# Audit: comments and docstrings

**Status:** bookmarked 2026-12-31, not started.
**Origin:** Adam, during slice 4 of module namespaces
(`2026-12-27-module-namespaces`).

## What to look for

A comment says only what the code and its tests cannot show, in a line
or two. Candidates:

* **Stale statements** about the code. Slice 4 found one: the Python
  runner's module docstring still said dependencies were inlined, after
  they became files. Refactors leave these behind wherever a docstring
  describes how a neighbour works.
* **History** that belongs in `meta/` (bugs, features, retrospectives)
  or the CHANGELOG: "this used to...", "an earlier version...". Some is
  load-bearing (why the obvious way was not taken); that stays, short.
* **Essays to the next reader**: long explanations of reasoning that a
  test, a name, or a design doc would carry better.
* **Restatements** of what the code plainly says.

## How to work it

By module, smallest change first: a stale statement is fixed; history
moves to `meta/` with a pointer only where the code needs one; an essay
becomes a line plus the test or doc it points at. Anything that turns
out to be a design question (a comment explaining a workaround for a
missing concept) goes to Adam rather than being trimmed.
