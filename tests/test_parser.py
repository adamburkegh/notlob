"""Tests for the notlob parser.

Parse trees are Lark Tree/Token objects.  Helper functions below keep
assertions readable without depending on pretty-print output.
"""

from pathlib import Path

import pytest
from lark import Token, Tree
from lark.exceptions import UnexpectedCharacters, UnexpectedToken

from notlob import parse, parse_file

# ── Helpers ──────────────────────────────────────────────────

def module(tree: Tree) -> Tree:
    """Return the module node from a start tree."""
    return tree.children[0]


def name_of(head: Tree) -> str:
    """The NAME token of a head node (module_head, sub_head...)."""
    (name,) = [c for c in head.children if c.type == "NAME"]
    return str(name)


def tokens_of(node: Tree, token_type: str) -> list[Token]:
    """The tokens of *token_type* anywhere under *node*, in order."""
    return list(node.scan_values(
        lambda t: isinstance(t, Token) and t.type == token_type))


def title(tree: Tree) -> str:
    """Return the module title string."""
    return name_of(module(tree).children[0])


def body(tree: Tree) -> Tree:
    """Return the body node from a start tree."""
    return module(tree).children[1]


def meaningful(body_node: Tree) -> list[Tree]:
    """Body items that are not bare BLANK tokens."""
    result = []
    for item in body_node.children:
        # body_item wraps either a Tree or a BLANK Token
        if item.children and isinstance(item.children[0], Tree):
            result.append(item.children[0])
    return result


def ref_tokens(tree: Tree) -> list[str]:
    """Return the text of every REF token found anywhere in *tree*."""
    return [
        str(t) for t in tree.scan_values(
            lambda t: isinstance(t, Token) and t.type == "REF"
        )
    ]


def post_text(tree: Tree) -> Tree | None:
    """Return the post_text node, or None."""
    m = module(tree)
    if len(m.children) > 2:
        return m.children[2]
    return None


def post_sections(tree: Tree) -> list[Tree]:
    """Return the list of post_section child Trees."""
    pt = post_text(tree)
    if pt is None:
        return []
    return [c for c in pt.children if isinstance(c, Tree)]


# ── Module head ──────────────────────────────────────────────

class TestModuleHead:
    def test_title_captured(self):
        tree = parse("#Pricing Discounts\n")
        assert title(tree) == "Pricing Discounts"

    def test_no_post_text(self):
        tree = parse("#Title\n")
        assert post_text(tree) is None

    def test_empty_body(self):
        tree = parse("#Title\n")
        assert meaningful(body(tree)) == []


# ── Prose blocks ─────────────────────────────────────────────

class TestProseBlock:
    def test_single_line(self):
        tree = parse("#T\nSome prose.\n")
        items = meaningful(body(tree))
        assert len(items) == 1
        assert items[0].data == "prose_block"

    def test_consecutive_lines_form_one_block(self):
        tree = parse("#T\nLine one.\nLine two.\nLine three.\n")
        items = meaningful(body(tree))
        assert len(items) == 1
        assert len(items[0].children) == 3

    def test_blank_separates_blocks(self):
        tree = parse("#T\nFirst para.\n\nSecond para.\n")
        items = meaningful(body(tree))
        assert len(items) == 2
        assert all(i.data == "prose_block" for i in items)


class TestCrossReferenceUnicode:
    """REF's first character must be Unicode category Lu (uppercase),
    Lt (titlecase), or Lo (a letter from a script with no case
    distinction at all -- CJK, Arabic, Hebrew, Thai, Devanagari, etc.)
    -- see grammar.lark's own comment on REF for the rationale: Title
    Case discipline is preserved for scripts where it's meaningful,
    without being imposed on scripts where it isn't."""

    def test_ascii_titlecase_still_matches(self):
        tree = parse("#T\nSee #Pricing and ##Discounts here.\n")
        assert ref_tokens(tree) == ["#Pricing", "##Discounts"]

    def test_ascii_lowercase_stays_prose(self):
        tree = parse("#T\nSee #pricing here.\n")
        assert ref_tokens(tree) == []

    def test_digit_leading_stays_prose(self):
        tree = parse("#T\nSee #5 here.\n")
        assert ref_tokens(tree) == []

    def test_accented_latin_uppercase_matches(self):
        tree = parse("#T\nSee #Café here.\n")
        assert ref_tokens(tree) == ["#Café"]

    def test_accented_latin_lowercase_stays_prose(self):
        tree = parse("#T\nSee #café here.\n")
        assert ref_tokens(tree) == []

    def test_cyrillic_uppercase_matches(self):
        tree = parse("#T\nSee #Кириллица here.\n")
        assert ref_tokens(tree) == ["#Кириллица"]

    def test_cyrillic_lowercase_stays_prose(self):
        tree = parse("#T\nSee #кириллица here.\n")
        assert ref_tokens(tree) == []

    def test_japanese_matches_without_case(self):
        # CJK ideographs are Unicode category Lo (no case distinction),
        # so no capitalisation requirement applies.
        tree = parse("#T\nSee #日本語 here.\n")
        assert ref_tokens(tree) == ["#日本語"]

    def test_arabic_matches_without_case(self):
        tree = parse("#T\nSee #العربية here.\n")
        assert ref_tokens(tree) == ["#العربية"]

    def test_multiword_mixed_script_label(self):
        tree = parse("#T\nSee #Pricing Café here.\n")
        assert ref_tokens(tree) == ["#Pricing Café"]

    def test_heading_definition_unrestricted_by_ref_rule(self):
        # NAME accepts any character but # -- only the *reference* to a
        # heading is Lu/Lt/Lo-gated, not the heading's own title.
        tree = parse("#日本語\n\n    x = 1\n")
        assert title(tree) == "日本語"


# ── Code blocks ──────────────────────────────────────────────

class TestCodeBlock:
    def test_single_line(self):
        tree = parse("#T\n    x = 1\n")
        items = meaningful(body(tree))
        assert len(items) == 1
        assert items[0].data == "code_block"

    def test_multiple_lines(self):
        tree = parse("#T\n    x = 1\n    y = 2\n")
        items = meaningful(body(tree))
        assert items[0].data == "code_block"
        assert len(tokens_of(items[0], "INDENTED_LINE")) == 2

    def test_internal_blank_stays_in_block(self):
        src = "#T\n    x = 1\n\n    y = 2\n"
        tree = parse(src)
        items = meaningful(body(tree))
        # The blank between the two indented lines should not split
        # the block into two separate code_block nodes.
        assert len(items) == 1
        assert items[0].data == "code_block"

    def test_prose_after_code_is_separate(self):
        src = "#T\n    x = 1\nSome prose.\n"
        tree = parse(src)
        items = meaningful(body(tree))
        assert len(items) == 2
        assert items[0].data == "code_block"
        assert items[1].data == "prose_block"


# ── Claims ───────────────────────────────────────────────────

class TestClaim:
    def test_example_claim(self):
        src = "#T\n~example\n    x == 1\n"
        tree = parse(src)
        items = meaningful(body(tree))
        assert len(items) == 1
        assert items[0].data == "claim"

    def test_sigil_is_first_child(self):
        src = "#T\n~property\n    x > 0\n"
        tree = parse(src)
        claim = meaningful(body(tree))[0]
        assert isinstance(claim.children[0], Token)
        assert claim.children[0].type == "SIGIL"

    def test_multiline_body_stays_in_claim(self):
        # Regression: Earley resolved ambiguity by splitting claim body
        # after the first line.  LALR greedy shift keeps all lines.
        src = (
            "#T\n"
            "~example\n"
            "    a == 1\n"
            "    b == 2\n"
            "    c == 3\n"
        )
        tree = parse(src)
        claim = meaningful(body(tree))[0]
        assert len(tokens_of(claim, "INDENTED_LINE")) == 3


# ── Closed sigil vocabulary ────────────────────────────────────

class TestUnknownSigils:
    def test_test_sigil_illegal_in_body(self):
        # ~test is TEST_MARK, a terminal only reachable from
        # named_test inside a #Tests group -- grammar-enforced, not a
        # semantic reservation check, so this is a generic lex/parse
        # failure like any other sigil that doesn't belong here.
        src = "#T\n~test foo\n    x == 1\n"
        with pytest.raises((UnexpectedCharacters, UnexpectedToken)):
            parse(src)

    def test_unknown_sigil_raises(self):
        # Not in the grammar's closed SIGIL vocabulary, so it fails at
        # the lexer with a generic message -- there's nothing more
        # specific to say about a word we've never heard of. Contrast
        # with ~test above: a *known, reserved* word gets a specific
        # semantic-layer message instead.
        src = "#T\n~foo\n    x == 1\n"
        with pytest.raises((UnexpectedCharacters, UnexpectedToken)):
            parse(src)

    def test_typo_sigil_raises(self):
        # A plausible-looking typo must not silently misparse.
        src = "#T\n~propety\n    x == 1\n"
        with pytest.raises((UnexpectedCharacters, UnexpectedToken)):
            parse(src)

    def test_known_sigils_still_parse(self):
        for src in (
            "#T\n~example\n    x == 1\n",
            "#T\n~run\n    x = 1\n",
            "#T\n~run on-load\n    x = 1\n",
            "#T\n~run on-invocation\n    x = 1\n",
            "#T\n~property\n    x > 0\n",
            "#T\n~property named\n    x > 0\n",
        ):
            parse(src)   # must not raise

    def test_run_bogus_mode_raises(self):
        # Only on-load / on-invocation are legal -- this is a closed
        # vocabulary, not free text like ~property's name.
        src = "#T\n~run on-bogus\n    x = 1\n"
        with pytest.raises((UnexpectedCharacters, UnexpectedToken)):
            parse(src)

    def test_test_sigil_legal_inside_tests_section(self):
        src = "#T\n---\n#Tests\n##group\n~test named\n    x == 1\n"
        parse(src)   # must not raise

    def test_test_sigil_requires_a_name(self):
        # Unlike ~property, ~test has no bare (nameless) form.
        src = "#T\n---\n#Tests\n##group\n~test \n    x == 1\n"
        with pytest.raises((UnexpectedCharacters, UnexpectedToken)):
            parse(src)


# ── Subheadings ──────────────────────────────────────────────

class TestSubheading:
    def test_subhead_token(self):
        src = "#T\n##Section\n    code\n"
        tree = parse(src)
        items = meaningful(body(tree))
        assert items[0].data == "subheading"
        assert items[0].children[0].data == "sub_head"
        assert name_of(items[0].children[0]) == "Section"

    def test_subheading_groups_content(self):
        src = (
            "#T\n"
            "##Section\n"
            "Prose.\n"
            "    code\n"
            "~example\n"
            "    x == 1\n"
        )
        tree = parse(src)
        items = meaningful(body(tree))
        assert len(items) == 1
        sub = items[0]
        assert sub.data == "subheading"
        sub_content = [
            c.children[0] for c in sub.children[1:]   # each a sub_item
            if isinstance(c.children[0], Tree)
        ]
        kinds = [c.data for c in sub_content]
        assert "prose_block" in kinds
        assert "code_block" in kinds
        assert "claim" in kinds

    def test_new_subheading_starts_fresh(self):
        src = "#T\n##A\n    a\n##B\n    b\n"
        tree = parse(src)
        items = meaningful(body(tree))
        assert len(items) == 2
        assert name_of(items[0].children[0]) == "A"
        assert name_of(items[1].children[0]) == "B"


# ── Post-text sections ───────────────────────────────────────

class TestPostText:
    def test_separator_opens_post_text(self):
        src = "#T\n---\n"
        tree = parse(src)
        assert post_text(tree) is not None

    def test_tests_section(self):
        src = "#T\n---\n#Tests\n##group\n    x == 1\n"
        tree = parse(src)
        sections = post_sections(tree)
        assert sections[0].children[0].data == "tests_section"

    def test_binding_section(self):
        src = "#T\n---\n#Binding\n    ~language python\n"
        tree = parse(src)
        sections = post_sections(tree)
        assert sections[0].children[0].data == "binding_section"

    def test_references_section(self):
        src = "#T\n---\n#References\n    import x\n"
        tree = parse(src)
        sections = post_sections(tree)
        assert sections[0].children[0].data == "references_section"

    def test_blank_after_separator_allowed(self):
        src = "#T\n---\n\n#References\n    import x\n"
        tree = parse(src)
        assert post_text(tree) is not None

    def test_multiple_sections(self):
        src = "#T\n---\n#Tests\n##g\n    x\n#References\n    import x\n"
        tree = parse(src)
        sections = post_sections(tree)
        assert len(sections) == 2


# ── BulletBlock ──────────────────────────────────────────────

class TestBulletBlock:
    def test_single_bullet_parsed(self):
        src = "#T\n* item one\n"
        items = meaningful(body(parse(src)))
        assert len(items) == 1
        assert items[0].data == "bullet_block"

    def test_consecutive_bullets_one_block(self):
        src = "#T\n* item one\n* item two\n* item three\n"
        items = meaningful(body(parse(src)))
        assert len(items) == 1
        assert items[0].data == "bullet_block"
        assert len(items[0].children) == 3

    def test_blank_separates_bullet_blocks(self):
        src = "#T\n* item one\n\n* item two\n"
        items = meaningful(body(parse(src)))
        assert len(items) == 2
        assert all(i.data == "bullet_block" for i in items)

    def test_indented_bullet_is_code_not_bullet(self):
        src = "#T\n    * indented item\n"
        items = meaningful(body(parse(src)))
        assert items[0].data == "code_block"

    def test_prose_and_bullets_separate_items(self):
        src = "#T\nSome prose.\n\n* item\n"
        items = meaningful(body(parse(src)))
        assert items[0].data == "prose_block"
        assert items[1].data == "bullet_block"

    def test_lone_asterisk_is_bullet(self):
        src = "#T\n*\n"
        items = meaningful(body(parse(src)))
        assert items[0].data == "bullet_block"

    def test_a_bullet_is_a_mark_and_a_line_of_prose(self):
        (block,) = meaningful(body(parse("#T\n* see #Pricing\n")))
        (line,) = block.children
        mark, text = line.children
        assert (mark.type, str(mark)) == ("BULLET_MARK", "* ")
        assert text.data == "prose_line"
        assert [t.type for t in text.children] == [
            "PROSE_TEXT", "REF", "BLANK"]

    def test_a_lone_asterisk_is_a_mark_and_a_blank(self):
        (block,) = meaningful(body(parse("#T\n*\n")))
        assert [t.type for t in block.children[0].children] == [
            "BULLET_MARK", "BLANK"]


# ── Integration: example files ───────────────────────────────

EXAMPLES = Path(__file__).parent.parent / "examples"


class TestExampleFiles:
    def test_roman_numerals(self):
        tree = parse_file(EXAMPLES / "roman/roman/numerals.lob")
        assert title(tree) == "Roman Numerals"
        items = meaningful(body(tree))
        kinds = {i.data for i in items}
        assert "code_block" in kinds
        assert "claim" in kinds
        assert "subheading" in kinds

    def test_pricing_discounts(self):
        tree = parse_file(EXAMPLES / "retail/pricing/discounts.lob")
        assert title(tree) == "Pricing Discounts"

    def test_roman_binding(self):
        tree = parse_file(EXAMPLES / "roman/binding.lob")
        assert title(tree) == "Roman"
        sections = post_sections(tree)
        assert sections[0].children[0].data == "binding_section"

    def test_pricing_binding(self):
        tree = parse_file(EXAMPLES / "retail/binding.lob")
        assert title(tree) == "Pricing"
        sections = post_sections(tree)
        assert sections[0].children[0].data == "binding_section"
