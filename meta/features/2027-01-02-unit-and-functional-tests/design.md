# Unit and functional tests apart

**Status:** partly done (2027-01-02); the rest waits until the suite
is too slow again (Adam).
**Origin:** Adam, during slice 4 of module namespaces: "we need to
distinguish unit tests from out of process tests".

## The terms

A *functional* test runs something outside the test process: an
interpreter (the Python harness, `runghc`/`stack`, `tsx`), a compiler
(`tsc`), a linter (ruff, hlint), or `notlob` itself as a subprocess. A
*unit* test stays in the process. The full suite stays the default run;
someone working routinely would run the unit tests first for fast
feedback (Adam).

## Done

The six files whose every test is functional moved to
`tests/functional/`, which finds the repository through
`tests/paths.py`; `pyproject.toml` puts `tests/` on the path
(`pythonpath`) so `kitcalls` and `paths` import from both.

Then the two slowest mixed files (about 120 s between them):
`test_format_and_paths` moved whole, and `test_mcp_server` split, its
protocol half now `tests/functional/test_mcp_server_protocol.py` (a
test file's name must be unique across directories in pytest's default
import mode).

The survey undercounts where a helper caches a subprocess's result
(`@cache` on `_run`, `_notlob`): a test reusing an earlier test's
answer starts no process itself, so the hook calls it unit. Every test
in `test_format_and_paths` was functional, not the 31 of 55 reported.
Read a file's helpers before splitting by the report.

## What the survey found

A temporary root `conftest.py` with an audit hook
(`sys.addaudithook`, the `subprocess.Popen` and `os.system` events)
recorded every test that started a process, over one full run (3537
tests, 2027-01-02):

- 633 functional tests took about 505 of the suite's seconds; the
  2904 unit tests, the doctests under `notlob/` among them, took about
  25.
- 56 files were wholly unit, 6 wholly functional (now moved), and 34
  mixed: nearly every runner, integration and command-line file holds
  pure parser and harness-builder tests too (`TestBuildExamplesHarness`
  beside `TestPassFail`, `TestParseSourceMap` beside ruff's).
- 54 classes were mixed themselves, commonly an `...Integration` class
  with one test of the missing-tool path.
- Most functional tests in the mixed files start `python.exe` for
  `notlob` as a subprocess (`test_mcp_server`, `test_swap`,
  `test_query_text`, `test_names_no_hash`, `test_graph_document`).
  Some are end-to-end by intent; others may only be convenient and
  could call the command in process, becoming unit tests.

So moving the six saves little (about 26 seconds): the time is in the
mixed files.

## Set aside

Splitting the 34 mixed files now, and an interim table of their
functional classes held by an enforcing hook and a ratchet test, were
judged overcomplicated for now (Adam). Learned on the way: pytest's
default import mode cannot hold two test files of one name in two
directories (`--import-mode=importlib` can); `--durations` hides tests
under 5 ms, so a survey must start from `--collect-only`; and a
reporting hook must be switched on by a command-line option, not an
environment variable (AGENTS.md).

When this is picked up again: split by class where a class is wholly
one kind, and ask first whether the `notlob`-as-subprocess tests should
become in-process calls, which would shrink the functional set before
anything moves.
