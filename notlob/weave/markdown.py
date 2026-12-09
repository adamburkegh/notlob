"""notlob.weave.markdown — Markdown rendering for .lob modules.

Converts a parsed Module to GitHub-flavoured Markdown.

Design decisions
----------------
- The ``---`` separator and post-text machinery sections (#Binding,
  #References) are omitted: they are runtime infrastructure, not
  documentation.
- ``#Tests`` sections are included as a ``## Tests`` heading with
  fenced code blocks for each group, keeping the document
  self-contained. Prose commentary interspersed with assertions (at
  either the section or group level) renders as ordinary prose;
  ``~test <name>`` blocks render like a named ``~property`` claim (bold
  label + fenced code).
- ``#Appendix`` sections are rendered as second-level headings.
- ``~example``, ``~property`` and ``~run`` claims are rendered with a
  bold label followed by a fenced code block.
- Inline ``##Label`` cross-references become local anchor links
  (GitHub-style slug); ``#Label`` references become inline code
  because the target may live in another document.
"""

from __future__ import annotations

import textwrap
from typing import Union

from notlob.model import (
    AppendixSection,
    BindingSection,
    BulletBlock,
    Claim,
    CodeBlock,
    Module,
    NamedTest,
    ProseBlock,
    Ref,
    ReferencesSection,
    Span,
    Subheading,
    TestGroup,
    TestsSection,
)


# ── Ref rendering ─────────────────────────────────────────────

def _anchor(label: str) -> str:
    """Return a GitHub-style heading anchor slug from *label*."""
    return label.lower().replace(" ", "-")


def _render_ref(ref: Ref) -> str:
    """Render an inline cross-reference as Markdown."""
    if ref.sub:
        # ##Label — local subheading; use an anchor link
        return f"[{ref.label}](#{_anchor(ref.label)})"
    # #Label — module or symbol reference; render as inline code
    return f"`{ref.label}`"


# ── Prose rendering ───────────────────────────────────────────

def _spans(spans: list[Span]) -> str:
    """Render prose spans: text as written (a "\n" span is a line
    boundary), each reference as Markdown."""
    return "".join(
        _render_ref(span) if isinstance(span, Ref) else span
        for span in spans
    )


def _prose(block: ProseBlock) -> str:
    """Render a prose block as a Markdown paragraph."""
    return _spans(block.spans)


# ── Bullet rendering ─────────────────────────────────────────

def _bullets(block: BulletBlock) -> str:
    """Render a bullet block as a Markdown unordered list."""
    return "\n".join(f"* {_spans(item)}" for item in block.items)


# ── Code rendering ────────────────────────────────────────────

def _fenced(lines: list[str], language: str) -> str:
    """Render *lines* as a fenced Markdown code block.

    Common leading indentation is stripped by ``textwrap.dedent``
    so that the output is flush-left inside the fence.  Trailing
    blank lines are removed: the grammar may absorb a following
    blank line into the block, but it serves no purpose in output.
    """
    raw  = "\n".join(lines)
    body = textwrap.dedent(raw).rstrip("\n")
    return f"```{language}\n{body}\n```"


def _code(block: CodeBlock, language: str) -> str:
    return _fenced(block.lines, language)


# ── Claim rendering ───────────────────────────────────────────

def _claim_label(claim: Claim) -> str:
    """A bold Markdown label: ``**Example:**``, ``**Property:**``,
    ``**Property commutativity:**`` for a named property, and
    ``**Run on-load:**`` for a ``~run`` with a mode."""
    words = filter(None, (claim.kind.capitalize(), claim.mode, claim.name))
    return f"**{' '.join(words)}:**"


def _claim(claim: Claim, language: str) -> str:
    """Render a claim as Markdown: its label, then its lines."""
    label = _claim_label(claim)
    code  = _fenced(claim.lines, language)
    return f"{label}\n\n{code}"


# ── Subheading rendering ──────────────────────────────────────

def _subheading(sub: Subheading, language: str) -> str:
    parts: list[str] = [f"## {sub.title}"]
    for item in sub.body:
        rendered = _body_item(item, language)
        if rendered is not None:
            parts.append(rendered)
    return "\n\n".join(parts)


# ── Body dispatch ─────────────────────────────────────────────

def _body_item(
    item: Union[Subheading, CodeBlock, Claim, ProseBlock, BulletBlock],
    language: str,
) -> str | None:
    """Dispatch a body item to its renderer; return ``None`` to omit."""
    if isinstance(item, ProseBlock):
        return _prose(item)
    if isinstance(item, BulletBlock):
        return _bullets(item)
    if isinstance(item, CodeBlock):
        return _code(item, language)
    if isinstance(item, Claim):
        return _claim(item, language)
    if isinstance(item, Subheading):
        return _subheading(item, language)
    return None


# ── Post-text rendering ───────────────────────────────────────

def _named_test(test: NamedTest, language: str) -> str:
    """Render a ``~test <name>`` block: a bold label + fenced code,
    the same style as a named ``~property`` claim (see _claim_label)."""
    label = f"**Test {test.name}:**"
    code = _fenced(test.lines, language)
    return f"{label}\n\n{code}"


def _test_group_items(items: list, language: str) -> list[str]:
    """Render a TestGroup's (or bare top-level) items: bare assertion
    strings, ProseBlock commentary, and NamedTest blocks, in source
    order. Consecutive bare strings are batched into one fenced block
    so they read as a unified assertion list rather than many fences."""
    parts: list[str] = []
    pending: list[str] = []

    def _flush() -> None:
        if pending:
            parts.append(_fenced(pending[:], language))
            pending.clear()

    for item in items:
        if isinstance(item, str):
            pending.append(item)
        elif isinstance(item, ProseBlock):
            _flush()
            parts.append(_prose(item))
        elif isinstance(item, NamedTest):
            _flush()
            parts.append(_named_test(item, language))

    _flush()
    return parts


def _tests_section(section: TestsSection, language: str) -> str | None:
    """Render a #Tests section, or ``None`` when empty."""
    if not section.items:
        return None
    parts: list[str] = ["## Tests"]
    pending: list[str] = []

    def _flush() -> None:
        if pending:
            parts.append(_fenced(pending[:], language))
            pending.clear()

    for item in section.items:
        if isinstance(item, TestGroup):
            _flush()
            parts.append(f"### {item.title}")
            parts.extend(_test_group_items(item.items, language))
        elif isinstance(item, ProseBlock):
            _flush()
            parts.append(_prose(item))
        else:
            pending.append(item)    # bare INDENT assertion string

    _flush()
    return "\n\n".join(parts)


def _appendix_section(
    section: AppendixSection, language: str
) -> str:
    """Render a #Appendix … section as a second-level heading."""
    parts: list[str] = [f"## {section.name or 'Appendix'}"]
    for item in section.body:
        rendered = _body_item(item, language)
        if rendered is not None:
            parts.append(rendered)
    return "\n\n".join(parts)


def _post_section(section, language: str) -> str | None:
    """Dispatch a post-text section; return ``None`` to omit."""
    if isinstance(section, (BindingSection, ReferencesSection)):
        return None         # runtime machinery — omit from document
    if isinstance(section, TestsSection):
        return _tests_section(section, language)
    if isinstance(section, AppendixSection):
        return _appendix_section(section, language)
    return None


# ── Public API ────────────────────────────────────────────────

def weave_markdown(module: Module, language: str = "python") -> str:
    """Render *module* as a GitHub-flavoured Markdown document.

    Parameters
    ----------
    module:
        A parsed and modelled ``.lob`` module.
    language:
        Language tag for fenced code blocks (default: ``"python"``).
        Typically derived from the project's ``binding.lob``.

    Returns
    -------
    str
        The full Markdown document, terminated by a single newline.
    """
    parts: list[str] = [f"# {module.title}"]

    for item in module.body:
        rendered = _body_item(item, language)
        if rendered is not None:
            parts.append(rendered)

    if module.post_text:
        for section in module.post_text.sections:
            rendered = _post_section(section, language)
            if rendered is not None:
                parts.append(rendered)

    return "\n\n".join(parts) + "\n"
