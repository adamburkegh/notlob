"""notlob.bindings.python.symbols — Python symbol extractor.

Extracts top-level defined names from Python code block lines using
the standard-library ast module.  No additional dependencies required.

Extracted kinds
---------------
  Functions   def f(...) / async def f(...)
  Classes     class C:
  Assignments NUMERALS = [...] / x: int = 1

Local variables inside functions and class bodies are not extracted;
they are not part of the module's public name surface.

Syntax errors in a code block are silently ignored — the block may
be a fragment (e.g. a continuation of a previous block) and partial
extraction is not attempted.  The caller receives an empty list.
"""

from __future__ import annotations

import ast
import builtins as _builtins_mod
import dis
import textwrap
from types import CodeType
from typing import Sequence

from notlob.bindings import (
    NameUse, SourceSlice, SymbolInfo, default_split_imports,
)
from notlob.model import ImportLine

_PYTHON_BUILTINS = frozenset(dir(_builtins_mod))


def extract_symbols(lines: Sequence[str]) -> list[SymbolInfo]:
    """Return the top-level symbols defined in a Python code block.

    Each :class:`~notlob.bindings.SymbolInfo` carries the symbol name,
    its dedented source text (the exact lines for that definition) and
    the first and last of those lines within *lines*.

    lines  The lines of an INDENT block as stored in CodeBlock.lines,
           including leading whitespace and any embedded blank lines.

    >>> [s.name for s in extract_symbols(["    def f(): pass"])]
    ['f']
    >>> [s.name for s in extract_symbols(["    NUMERALS = [1, 2, 3]"])]
    ['NUMERALS']
    >>> [s.name for s in extract_symbols(["    class C: pass", "    def g(): pass"])]
    ['C', 'g']
    >>> extract_symbols(["    x = ("])   # syntax error fragment
    []
    """
    source       = textwrap.dedent("\n".join(lines))
    source_lines = source.splitlines()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    result: list[SymbolInfo] = []
    for node in tree.body:
        node_src = "\n".join(
            source_lines[node.lineno - 1 : node.end_lineno]
        )
        def symbol(name: str) -> SymbolInfo:
            return SymbolInfo(
                name=name, source=node_src,
                first_relative_line=node.lineno,
                last_relative_line=node.end_lineno,
            )

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            result.append(symbol(node.name))
        elif isinstance(node, ast.ClassDef):
            result.append(symbol(node.name))
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    result.append(symbol(target.id))
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name):
                result.append(symbol(node.target.id))
    return result


#: The loads the interpreter resolves against a module's globals.
#: ``LOAD_FROM_DICT_OR_GLOBALS`` is 3.12's, for an annotation scope.
_GLOBAL_LOADS = frozenset({
    "LOAD_NAME", "LOAD_GLOBAL", "LOAD_FROM_DICT_OR_GLOBALS",
})


def extract_calls(source: str) -> list[NameUse]:
    """Return the uses of the names *source* refers to at module level,
    less Python builtins.

    Python's compiler decides which they are: the names its code looks
    up in the module's globals. A parameter, a local, a comprehension
    variable or a name of an enclosing function is not one, nor is a
    name a class body assigns, where that body reads it. A name has a
    use for every line it is on, once for each line and run of
    attributes the code takes of it in turn, which a qualified use
    (``gutenberg.corpus.load_play``) reads as a module path.  Each path
    an absolute import names is a use too, marked ``imported``.  Dynamic
    calls (eval, getattr, __getattr__) are invisible by design.  Returns
    an empty list when *source* does not compile.

    >>> [use.name for use in
    ...  extract_calls("def f(x):\\n    return g(x) + h(x)")]
    ['g', 'h']
    >>> [use.relative_line for use in
    ...  extract_calls("def f():\\n    g()\\n    return g() + g()")]
    [2, 3]
    >>> [use.attributes for use in extract_calls("a.b.c()")]
    [('b', 'c')]
    >>> extract_calls("def f():\\n    return len([1, 2, 3])")
    []
    >>> [(use.name, use.attributes) for use in
    ...  extract_calls("from a.b import c, d as e")]
    [('a', ('b', 'c')), ('a', ('b', 'd'))]
    """
    try:
        code = compile(source, "<lob>", "exec", dont_inherit=True,
                       flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    except (SyntaxError, ValueError):
        return []
    found: set[NameUse] = set()
    _global_loads(code, found)
    _imports(ast.parse(source), found)
    return sorted(use for use in found
                  if use.imported or use.name not in _PYTHON_BUILTINS)


def _imports(tree: ast.AST, found: set[NameUse]) -> None:
    """Add to *found* the path each absolute import in *tree* names, at
    any depth: the module, and each name a ``from`` imports under it. A
    relative import names nothing."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            paths = [alias.name.split(".") for alias in node.names]
        elif (isinstance(node, ast.ImportFrom) and node.level == 0
                and node.module is not None):
            module = node.module.split(".")
            paths = [module if alias.name == "*" else [*module, alias.name]
                     for alias in node.names]
        else:
            continue
        for first, *rest in paths:
            found.add(NameUse(name=first, relative_line=node.lineno,
                              attributes=tuple(rest), imported=True))


def _global_loads(code: CodeType, found: set[NameUse]) -> None:
    """Add to *found* the global loads of *code* and of the code nested
    in it. A class body's own names are the class's, not the module's."""
    instructions = list(dis.get_instructions(code))
    # Only a module and a class body store by name.
    own = (frozenset() if code.co_name == "<module>" else
           frozenset(ins.argval for ins in instructions
                     if ins.opname == "STORE_NAME"))
    for i, ins in enumerate(instructions):
        line = ins.positions.lineno if ins.positions else None
        if (ins.opname in _GLOBAL_LOADS and line is not None
                and ins.argval not in own):
            found.add(NameUse(
                name=ins.argval, relative_line=line,
                attributes=_attributes_after(instructions, i)))
    for const in code.co_consts:
        if isinstance(const, CodeType):
            _global_loads(const, found)


#: The loads of an attribute. 3.11 loads a method to call as
#: ``LOAD_METHOD``; 3.12 folds it into ``LOAD_ATTR``.
_ATTRIBUTE_LOADS = frozenset({"LOAD_ATTR", "LOAD_METHOD"})


def _attributes_after(
    instructions: list[dis.Instruction], i: int,
) -> tuple[str, ...]:
    """The attributes loaded in turn straight after instruction *i*."""
    names: list[str] = []
    for ins in instructions[i + 1:]:
        if ins.opname not in _ATTRIBUTE_LOADS:
            break
        names.append(ins.argval)
    return tuple(names)


def split_imports(
    lines: Sequence[ImportLine],
) -> list[SourceSlice]:
    """Split the import lines of ``#References`` into Python statements.

    The compiler decides where a statement ends, so an import in
    parentheses over several lines, or one continued by a backslash at
    the end of a line, is one statement. A comment line is no
    statement. Lines that do not compile as a whole fall back to one
    statement for each non-blank line.
    """
    block = textwrap.dedent("\n".join(line.text for line in lines))
    try:
        tree = ast.parse(block)
    except SyntaxError:
        return default_split_imports(lines)
    rows = block.split("\n")
    return [
        SourceSlice(
            "\n".join(rows[node.lineno - 1:node.end_lineno]).rstrip(),
            lines[node.lineno - 1].line)
        for node in tree.body
    ]
