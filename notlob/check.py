"""notlob.check — semantic consistency checker.

Analyses the name graph for naming inconsistencies and structural
issues.  Findings have a severity:

- ``advisory`` — informational, never fails a build.
- ``error`` — fails ``notlob check`` and blocks the build.

The architecture is extensible: future checks (embedding-based
similarity, LLM judgment) register as new entries in the checker
registry without changing the public interface.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from notlob.graph import (
    KINDS, EdgeKind, NameGraph, Node, NodeKind, named_address,
)


def _is_module_or_section(node: Node) -> bool:
    """Whether *node* is a module or a section of one, an ``#Appendix``
    included: what holds prose of its own to check."""
    return node.kind == NodeKind.MODULE or KINDS[node.kind].section


@dataclass(frozen=True)
class Finding:
    check: str
    message: str
    addresses: tuple[str, ...]
    severity: str = "advisory"


#: Registered check names, in run order. The single source of truth for
#: what ``run_checks`` runs and what ``--only`` accepts (``notlob/cli.py``
#: imports this rather than keeping its own ``choices=`` list, which
#: otherwise drifts the moment a check is added here and not there).
CHECK_NAMES: tuple[str, ...] = (
    "imports", "ambiguity", "typos", "conventions", "titles",
    "references", "style", "quantifier",
)


def run_checks(
    graph: NameGraph,
    enabled: set[str] | None = None,
) -> tuple[list[Finding], dict[str, int]]:
    """Run all (or selected) checks and return (findings, counts).

    *counts* maps each check name to the number of findings it produced,
    including checks that found nothing (count 0).
    """
    checkers: dict[str, object] = {
        "imports": lambda: check_imports(graph),
        "ambiguity": lambda: check_ambiguity(graph),
        "typos": lambda: check_typos(graph),
        "conventions": lambda: check_conventions(graph),
        "titles": lambda: check_titles(graph),
        "references": lambda: check_references(graph),
        "style": lambda: check_style(graph),
        "quantifier": lambda: check_quantifier(graph),
    }
    assert set(checkers) == set(CHECK_NAMES), (
        "CHECK_NAMES has drifted from run_checks's own registry"
    )
    if enabled is not None:
        checkers = {k: v for k, v in checkers.items() if k in enabled}
    findings: list[Finding] = []
    counts: dict[str, int] = {}
    for name, checker in checkers.items():
        batch = checker()
        counts[name] = len(batch)
        findings.extend(batch)
    return findings, counts


def has_errors(findings: list[Finding]) -> bool:
    """Return True if any finding has error severity."""
    return any(f.severity == "error" for f in findings)


def coverage_summary(graph: NameGraph) -> str:
    """Return a one-line coverage summary for ``--verbose`` output."""
    n_modules = sum(1 for _ in graph.nodes(kind=NodeKind.MODULE))
    n_symbols = sum(1 for _ in graph.nodes(kind=NodeKind.SYMBOL))
    n_props = sum(1 for _ in graph.nodes(kind=NodeKind.PROPERTY))
    n_examples = sum(1 for _ in graph.nodes(kind=NodeKind.EXAMPLE))
    tests = [n for n in graph.nodes()
             if n.kind in (NodeKind.TEST, NodeKind.TEST_LINES)]
    n_tests = len(tests)

    mods_with_examples: set[str] = set()
    mods_with_tests: set[str] = set()
    for node in graph.nodes(kind=NodeKind.EXAMPLE):
        mods_with_examples.add(graph.module_of(node.address))
    for node in tests:
        mods_with_tests.add(graph.module_of(node.address))

    parts = [
        f"{n_modules} module{'s' if n_modules != 1 else ''}",
        f"{n_symbols} symbol{'s' if n_symbols != 1 else ''}",
        f"{n_examples} example{'s' if n_examples != 1 else ''}",
        f"{n_props} propert{'ies' if n_props != 1 else 'y'}",
        f"{n_tests} test group{'s' if n_tests != 1 else ''}",
        f"{len(mods_with_examples)}/{n_modules} with ~example",
        f"{len(mods_with_tests)}/{n_modules} with #Tests",
    ]

    return f"CHECK  coverage: {', '.join(parts)}"


# ── Check: typos ─────────────────────────────────────────────

_MIN_NAME_LENGTH = 4
_MAX_EDIT_DISTANCE = 2


def check_typos(graph: NameGraph) -> list[Finding]:
    """Flag near-duplicate symbol names (likely typos). Names that differ
    only in a number at the end (``thing1``, ``thing2``) are a series,
    not a typo."""
    symbols = list(graph.nodes(kind=NodeKind.SYMBOL))
    if len(symbols) < 2:
        return []

    by_module: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for node in symbols:
        mod = graph.module_of(node.address)
        by_module[mod].append((node.name, node.address))

    siblings: dict[str, list[str]] = defaultdict(list)
    for mod in by_module:
        parent = mod.rsplit("/", 1)[0] if "/" in mod else ""
        siblings[parent].append(mod)

    seen: set[tuple[str, str]] = set()
    findings: list[Finding] = []

    for parent, mods in siblings.items():
        all_symbols: list[tuple[str, str]] = []
        for mod in mods:
            all_symbols.extend(by_module[mod])

        all_symbols.sort(key=lambda x: x[0])

        for i, (name_a, addr_a) in enumerate(all_symbols):
            if len(name_a) < _MIN_NAME_LENGTH:
                continue
            for j in range(i + 1, len(all_symbols)):
                name_b, addr_b = all_symbols[j]
                if len(name_b) < _MIN_NAME_LENGTH:
                    continue
                if abs(len(name_a) - len(name_b)) > _MAX_EDIT_DISTANCE:
                    if name_b[0] != name_a[0]:
                        break
                    continue
                if _unnumbered(name_a) == _unnumbered(name_b):
                    continue
                dist = _levenshtein(name_a, name_b)
                if 0 < dist <= _MAX_EDIT_DISTANCE:
                    pair = (min(addr_a, addr_b), max(addr_a, addr_b))
                    if pair not in seen:
                        seen.add(pair)
                        findings.append(Finding(
                            check="typos",
                            message=(
                                f"near-duplicate: {name_a} / {name_b} "
                                f"(distance {dist})"
                            ),
                            addresses=(addr_a, addr_b),
                        ))

    return findings


def _unnumbered(name: str) -> str:
    """*name* without the digits it ends in."""
    return name.rstrip("0123456789")


def _levenshtein(a: str, b: str) -> int:
    """Compute the Levenshtein edit distance between two strings."""
    if len(a) < len(b):
        return _levenshtein(b, a)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(
                prev[j + 1] + 1,
                curr[j] + 1,
                prev[j] + (0 if ca == cb else 1),
            ))
        prev = curr
    return prev[-1]


# ── Check: conventions ───────────────────────────────────────

_SYNONYM_GROUPS: list[set[str]] = [
    {"get", "fetch", "retrieve"},
    {"set", "update", "modify"},
    {"calculate", "compute"},
    {"check", "validate", "verify"},
    {"create", "make", "build"},
    {"delete", "remove"},
    {"parse", "extract"},
    {"send", "emit", "dispatch"},
]

_VERB_TO_GROUP: dict[str, int] = {}
for _i, _group in enumerate(_SYNONYM_GROUPS):
    for _verb in _group:
        _VERB_TO_GROUP[_verb] = _i


def check_conventions(graph: NameGraph) -> list[Finding]:
    """Flag symbols with inconsistent verb prefixes for the same noun."""
    by_noun: dict[str, list[tuple[str, int, str]]] = defaultdict(list)

    for node in graph.nodes(kind=NodeKind.SYMBOL):
        parts = node.name.split("_", 1)
        if len(parts) < 2:
            continue
        verb, noun = parts
        group_id = _VERB_TO_GROUP.get(verb)
        if group_id is None:
            continue
        by_noun[noun].append((verb, group_id, node.address))

    findings: list[Finding] = []
    for noun, entries in by_noun.items():
        groups_used: dict[int, list[tuple[str, str]]] = defaultdict(list)
        for verb, group_id, addr in entries:
            groups_used[group_id].append((verb, addr))

        for group_id, members in groups_used.items():
            verbs = {v for v, _ in members}
            if len(verbs) < 2:
                continue
            addrs = tuple(addr for _, addr in members)
            verb_list = " vs ".join(sorted(verbs))
            findings.append(Finding(
                check="conventions",
                message=(
                    f"verb inconsistency for '{noun}': {verb_list}"
                ),
                addresses=addrs,
            ))

    return findings


# ── Check: titles ────────────────────────────────────────────

_MIN_JACCARD = 0.6
_MIN_TITLE_WORDS = 2


def check_titles(graph: NameGraph) -> list[Finding]:
    """Flag similar but non-identical module/subheading titles."""
    titles: list[tuple[str, str, frozenset[str]]] = []
    for node in graph.nodes():
        if not _is_module_or_section(node):
            continue
        words = frozenset(node.name.lower().split())
        if len(words) < _MIN_TITLE_WORDS:
            continue
        titles.append((node.address, node.name, words))

    if len(titles) < 2:
        return []

    index: dict[str, list[int]] = defaultdict(list)
    for i, (_, _, words) in enumerate(titles):
        for w in words:
            index[w].append(i)

    seen: set[tuple[int, int]] = set()
    findings: list[Finding] = []

    for indices in index.values():
        for x in range(len(indices)):
            for y in range(x + 1, len(indices)):
                i, j = indices[x], indices[y]
                pair = (min(i, j), max(i, j))
                if pair in seen:
                    continue
                seen.add(pair)

                addr_a, label_a, words_a = titles[i]
                addr_b, label_b, words_b = titles[j]

                if label_a.lower() == label_b.lower():
                    continue

                intersection = len(words_a & words_b)
                union = len(words_a | words_b)
                jaccard = intersection / union if union else 0.0

                if jaccard >= _MIN_JACCARD:
                    findings.append(Finding(
                        check="titles",
                        message=(
                            f"similar titles: '{label_a}' / '{label_b}' "
                            f"(similarity {jaccard:.0%})"
                        ),
                        addresses=(addr_a, addr_b),
                    ))

    return findings


# ── Check: references ────────────────────────────────────────

_MIN_REF_NAME_LENGTH = 4
_REFABLE = re.compile(r'^[A-Z][A-Za-z0-9_]*$')


def _outside_references(graph: NameGraph, address: str) -> str:
    """The prose written in the module or section at *address*, less each
    reference it holds."""
    blocks = []
    for node in graph.children(address):
        if node.kind not in (NodeKind.PROSE, NodeKind.BULLETS):
            continue
        text = node.text or ""
        # The longest first, so `#Foo Bar` goes whole before `#Foo`.
        for ref in sorted(node.refs, key=lambda r: -len(r.label)):
            text = text.replace(("##" if ref.sub else "#") + ref.label, " ")
        blocks.append(text)
    return " ".join(blocks)


def check_references(
    graph: NameGraph,
    root: Path | None = None,
) -> list[Finding]:
    """Flag symbols mentioned in prose but never #-referenced.

    Only considers symbols whose names can be ``#``-referenced (start
    with an uppercase letter).  Uses the prose content already stored
    on graph nodes — ``#Label`` refs are serialised with their ``#``
    prefix, so a bare mention (no ``#``) is distinguishable from a
    formal cross-reference.

    Applies the first-mention rule: a symbol only needs to be
    ``#``-referenced once per module.
    """
    mod_symbols: dict[str, set[str]] = defaultdict(set)
    for node in graph.nodes(kind=NodeKind.SYMBOL):
        mod = graph.module_of(node.address)
        if (len(node.name) >= _MIN_REF_NAME_LENGTH
                and _REFABLE.match(node.name)):
            mod_symbols[mod].add(node.name)

    findings: list[Finding] = []

    for mod_node in graph.nodes(kind=NodeKind.MODULE):
        symbols = mod_symbols.get(mod_node.address, set())
        if not symbols:
            continue

        addresses = [mod_node.address]
        addresses += [s.address for s in graph.sections(mod_node.address)]
        prose = " ".join(p for a in addresses if (p := graph.prose(a)))
        if not prose:
            continue
        # A word inside a reference (`#Reading The Entries`) belongs to
        # the reference, not to a mention of a symbol of that name.
        mentions = " ".join(_outside_references(graph, a) for a in addresses)

        for sym in symbols:
            ref_pat = re.compile(r"#" + re.escape(sym) + r"\b")
            if ref_pat.search(prose):
                continue
            bare_pat = re.compile(r"(?<!#)\b" + re.escape(sym) + r"\b")
            if bare_pat.search(mentions):
                findings.append(Finding(
                    check="references",
                    message=(
                        f"'{sym}' appears in prose but is never "
                        f"#-referenced"
                    ),
                    addresses=(named_address(mod_node.address, sym),),
                ))

    return findings


# ── Check: style ─────────────────────────────────────────────

def check_style(graph: NameGraph) -> list[Finding]:
    """Flag modules or sections with excessive bullet-point use."""
    findings: list[Finding] = []
    for node in graph.nodes():
        if not _is_module_or_section(node):
            continue
        n = graph.bullet_list_count(node.address)
        if n > 1:
            findings.append(Finding(
                check="style",
                message=(
                    f"Found {n} separate bullet point blocks. "
                    "This suggests concepts need more articulation, "
                    "or structure lacking from code or headings is "
                    "being sought in prose."
                ),
                addresses=(node.address,),
                severity="advisory",
            ))
    return findings


# ── Check: quantifier ────────────────────────────────────────
#
# Design: meta/features/2026-10-02-quantifier-check/design.md
#
# A structural proxy for a semantic smell, not a semantic judgment:
# this notices that prose makes a checkable-shaped promise ("each X
# fires Y") with nothing adjacent checking it, never whether the
# promise is *true*. It does not check coverage -- any ~example or
# ~property in the section silences it, even one testing something
# unrelated to the quantified claim. Closing that gap would mean
# judging whether a claim's assertions actually relate to the
# sentence, which is semantic, not structural -- out of scope here by
# design, same as evaluating whether prose correctly describes code.
#
# Deliberately narrower than the design's own trigger definition in
# one way: the design's verb-gate also widens to "any verb within N
# tokens of a symbol reference," not just the curated lexicon below.
# That clause needs something that can tell an arbitrary word is a
# verb at all, which means reaching for real POS tagging -- exactly
# the "parser-of-English" the design's own Risks section says this
# check must not become. Starting with the lexicon-only gate (the
# narrower, safer half) and widening later only if real cases are
# missed, per the design's own "prefer false negatives at first"
# rollout guidance.

_QUANTIFIER_WORDS = frozenset({
    "each", "every", "all", "any", "always", "never", "no", "none",
    "only", "exactly", "whenever",
})
_QUANTIFIER_PHRASES = (
    "at least", "at most", "for all",
)

# Third-person singular ("each token fires") and bare/plural ("all
# tokens fire") forms both included -- a quantifier can govern either
# depending on subject number, and this is inflection coverage, not
# lexicon widening.
_BEHAVIOURAL_VERBS = frozenset({
    "fires", "fire", "moves", "move", "returns", "return",
    "produces", "produce", "consumes", "consume", "advances", "advance",
    "emits", "emit", "sends", "send", "writes", "write",
    "updates", "update", "fails", "fail", "throws", "throw",
    "retries", "retry", "resets", "reset", "increments", "increment",
    "flushes", "flush", "blocks", "block", "enables", "enable",
    "triggers", "trigger", "calls", "call", "yields", "yield",
})

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-z']+")


def _sentences(text: str) -> list[str]:
    """Split *text* into sentences. Crude on purpose -- see module
    comment above check_quantifier: deterministic and cheap beats
    accurate-but-complex for this check specifically.

    ``ProseBlock`` preserves original whitespace (hand-wrapped line
    breaks within a paragraph included), so each sentence is also
    whitespace-normalised -- this is purely a display concern, not a
    matching one: _has_quantifier/_has_behavioural_verb tokenise on
    word characters either way, so a hard-wrapped newline inside a
    sentence is already invisible to them.
    """
    return [
        _WHITESPACE_RE.sub(" ", s).strip()
        for s in _SENTENCE_SPLIT_RE.split(text)
        if s.strip()
    ]


def _has_quantifier(sentence: str) -> bool:
    lowered = sentence.lower()
    if any(phrase in lowered for phrase in _QUANTIFIER_PHRASES):
        return True
    words = _WORD_RE.findall(lowered)
    return any(w in _QUANTIFIER_WORDS for w in words)


def _has_behavioural_verb(sentence: str) -> bool:
    words = _WORD_RE.findall(sentence.lower())
    return any(w in _BEHAVIOURAL_VERBS for w in words)


def check_quantifier(graph: NameGraph) -> list[Finding]:
    """Flag a quantified behavioural claim with no co-located claim.

    Fires when a module or subheading's prose has a sentence
    containing both a quantifier ("each", "every", "all", ...) and a
    behavioural verb ("fires", "returns", ...), and that section
    defines no ``~example``/``~property`` of its own. See the module
    comment above for what this deliberately does not attempt.
    """
    findings: list[Finding] = []
    for node in graph.nodes():
        if not _is_module_or_section(node):
            continue
        prose = graph.prose(node.address)
        if not prose:
            continue
        has_claim = any(
            claim.kind in (NodeKind.EXAMPLE, NodeKind.PROPERTY)
            for claim in graph.claims(node.address)
        )
        if has_claim:
            continue
        for sentence in _sentences(prose):
            if _has_quantifier(sentence) and _has_behavioural_verb(sentence):
                findings.append(Finding(
                    check="quantifier",
                    message=(
                        f'"{sentence}" -- quantified claim about '
                        f"behaviour with no ~example or ~property in "
                        f"this section to pin it down. This check "
                        f"verifies presence, not coverage: it cannot "
                        f"tell whether a claim that is present "
                        f"actually covers this statement."
                    ),
                    addresses=(node.address,),
                    severity="advisory",
                ))
    return findings


# ── Check: imports ───────────────────────────────────────────

def check_imports(graph: NameGraph) -> list[Finding]:
    """Flag modules that import another module but make no use of it,
    and code that imports a module of the project its module does not
    list.

    "Use" means a ``USES`` edge (code call) or ``CITES`` edge (prose
    ``#Label`` mention) whose source is within the importing module's subtree
    and whose target is within the imported module's subtree.

    A use resolves only through the module's listings, except a path an
    import names (see :func:`notlob.graph.add_uses_edges`), so a ``USES``
    edge into a module not listed is an import of it. The listing is
    required: the notlob module is primary, the import says only how
    the code spells it.

    Findings have ``severity="error"`` — they block the build.
    """
    findings: list[Finding] = _unlisted_imports(graph)

    for mod_node in graph.nodes(kind=NodeKind.MODULE):
        mod_root = mod_node.address
        for dep in graph.imports_of(mod_root):
            dep_root = dep.address
            used = any(
                graph.module_of(e.source) == mod_root
                and graph.module_of(e.target) == dep_root
                for e in graph.edges()
                if e.kind in (EdgeKind.USES, EdgeKind.CITES)
            )
            if not used:
                findings.append(Finding(
                    check="imports",
                    message=(
                        f"unused import: {mod_node.name} imports "
                        f"{dep.name} but uses none of its symbols"
                    ),
                    addresses=(mod_node.address, dep.address),
                    severity="error",
                ))

    return findings


def _unlisted_imports(graph: NameGraph) -> list[Finding]:
    """An error for each module whose code imports a module of the
    project it does not list, once for each such module."""
    # user → imported → the first node that imports it
    unlisted: dict[str, dict[str, str]] = {}
    for edge in graph.edges(EdgeKind.USES):
        user = graph.module_of(edge.source)
        imported = graph.module_of(edge.target)
        if user is None or imported is None or user == imported:
            continue
        if imported in {dep.address for dep in graph.imports_of(user)}:
            continue
        unlisted.setdefault(user, {}).setdefault(imported, edge.source)
    findings: list[Finding] = []
    for user, imports in unlisted.items():
        for imported, source in imports.items():
            user_name = graph.node(user).name
            imported_name = graph.node(imported).name
            findings.append(Finding(
                check="imports",
                message=(
                    f"unlisted import: {user_name} imports "
                    f"{imported_name} without listing it; list "
                    f"#{imported_name} in #References"
                ),
                addresses=(source, imported),
                severity="error",
            ))
    return findings


# ── Check: ambiguity ─────────────────────────────────────────

def check_ambiguity(graph: NameGraph) -> list[Finding]:
    """Flag a bare name that a module uses and that more than one of the
    modules it lists define in code, with no own name to shadow them
    (:class:`notlob.graph.Scope`). It is ambiguous, as Haskell makes it,
    where one namespace would let one definition silently win; the
    author qualifies it. Such a use has a ``USES`` edge to each
    definition, so the check counts the modules those edges reach.
    """
    # using module → name → the modules whose code its uses reach
    reached: dict[str, dict[str, set[str]]] = {}
    for edge in graph.edges(EdgeKind.USES):
        target = graph.node(edge.target)
        holder = graph.parent_of(edge.target)
        user = graph.module_of(edge.source)
        if (target is None or user is None or holder is None
                or holder.kind != NodeKind.CODE):
            continue
        reached.setdefault(user, {}).setdefault(target.name, set()).add(
            graph.module_of(edge.target))
    findings: list[Finding] = []
    for user, names_reached in reached.items():
        scope = [user, *(dep.address for dep in graph.imports_of(user))]
        for name, modules in names_reached.items():
            if len(modules) < 2:
                continue
            definers = [m for m in scope if m in modules]
            names = [graph.node(m).name for m in definers]
            findings.append(Finding(
                check="ambiguity",
                message=(
                    f"ambiguous name: {graph.node(user).name} uses "
                    f"{name}, which {', '.join(names[:-1])} and "
                    f"{names[-1]} define; qualify it with its module"
                ),
                addresses=tuple(dict.fromkeys([user, *definers])),
                severity="error",
            ))
    return sorted(findings, key=lambda f: (f.addresses[0], f.message))
