"""Where the tests find the repository, wherever under ``tests/`` they
are."""

from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
EXAMPLES = ROOT / "examples"
SCHEMAS = ROOT / "notlob" / "schema"
