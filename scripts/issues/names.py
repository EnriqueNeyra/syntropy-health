"""What a Python file uses, by its full name, whatever the file calls it. Read from how the code is built. None of it is run.

A name stands for everything it's imported as anywhere in the file, and what can't be followed (a module or `getattr` that's
passed around as a value) is a use of its own, for guard.py to judge.
"""
from __future__ import annotations

import ast
from collections.abc import Iterator

# The builtins that matter to guard.py. Any other name that isn't imported is a value, and only what's asked of it is known.
_BUILTINS = {"eval", "exec", "compile", "__import__", "breakpoint", "getattr", "setattr", "delattr", "hasattr", "globals", "locals", "vars", "open",
             "exit", "quit", "SystemExit", "__builtins__", "__loader__", "__spec__"}
_BY_NAME = {"getattr", "setattr", "delattr", "hasattr"}
# Modules that other modules have inside them, so `shutil.os` is os. The names mean nothing else.
_INSIDE = {"os", "sys", "subprocess", "importlib", "builtins", "ctypes", "pickle", "marshal", "runpy", "pty", "posix", "multiprocessing", "asyncio"}


def _short(name: str) -> str:
    parts = name.split(".")
    for i in range(len(parts) - 1, 0, -1):
        if parts[i].lstrip("_") in _INSIDE:
            return ".".join([parts[i].lstrip("_"), *parts[i + 1:]])
    return name


class _File:
    def __init__(self, tree: ast.Module):
        self.tree, self.known = tree, {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    self.known.setdefault(a.asname or top, set()).add(a.name if a.asname else top)
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    self.known.setdefault(a.asname or a.name, set()).add(f"{node.module or ''}.{a.name}".lstrip("."))

    def by_name(self, node: ast.AST) -> tuple[ast.expr, str] | None:
        """For getattr(x, "y") and its like, monkeypatch's and mock's too: x and "y"."""
        if not isinstance(node, ast.Call) or len(node.args) < 2 or not isinstance(node.args[1], ast.Constant) or not isinstance(node.args[1].value, str):
            return None
        plain = isinstance(node.func, ast.Name) and node.func.id in _BY_NAME
        return (node.args[0], node.args[1].value) if plain or isinstance(node.func, ast.Attribute) and node.func.attr in ("setattr", "delattr", "object") else None

    def full(self, node: ast.AST) -> set[str]:
        """What an expression may be. Of a value nothing is known, so what's asked of it starts with a dot."""
        if isinstance(node, ast.Name):
            return self.known.get(node.id, set()) | ({f"builtins.{node.id}"} if node.id in _BUILTINS else set()) or {""}
        if isinstance(node, ast.Attribute):
            return {_short(f"{of}.{node.attr}") for of in self.full(node.value)}
        if isinstance(node, ast.NamedExpr):
            return self.full(node.value)
        if asked := self.by_name(node):
            return {_short(f"{of}.{asked[1]}") for of in self.full(asked[0])}
        return {""}

    def rest(self, node: ast.AST) -> list[ast.AST]:
        """What else is in an expression, once `full` has named it: x.y.z is one use, and not also one of x."""
        if isinstance(node, ast.Name):
            return []
        if isinstance(node, ast.Attribute):
            return self.rest(node.value)
        if asked := self.by_name(node):
            return [*([node.func.value] if isinstance(node.func, ast.Attribute) else []), *self.rest(asked[0]), *node.args[2:], *node.keywords]
        return [node]

    def uses(self, node: ast.AST, lines: tuple[int, int] | None = None) -> Iterator[tuple[str, int, int]]:
        if isinstance(node, (ast.stmt, ast.ExceptHandler, ast.match_case)) and hasattr(node, "body"):
            lines = None      # each statement in it counts for itself
        elif lines is None and hasattr(node, "lineno"):
            lines = node.lineno, node.end_lineno or node.lineno
        names, inside = set(), list(ast.iter_child_nodes(node))
        if isinstance(node, ast.Import):
            names = {f"import {a.name}" for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names = {"import " + _short(f"{node.module or ''}.{a.name}".lstrip(".")) for a in node.names}
        elif isinstance(node, ast.Call) and not self.by_name(node) and isinstance(node.func, (ast.Name, ast.Attribute)):
            names, inside = {f"{name}(" for name in self.full(node.func) if name}, [*self.rest(node.func), *node.args, *node.keywords]
        elif isinstance(node, ast.Attribute) or isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) or self.by_name(node):
            names, inside = self.full(node) - {""}, self.rest(node)
        for name in sorted(names):
            yield name, *(lines or (0, 0))
        for child in inside:
            yield from self.uses(child, lines)


def uses(source: str) -> list[tuple[str, int, int]]:
    """Each use, with the first and last line of the statement it's in: "os.system(" when it's called there, "os.system" when
    it's only named, and "import os". Raises ValueError for what isn't Python."""
    try:
        tree = ast.parse(source)
        return list(_File(tree).uses(tree))
    except (SyntaxError, RecursionError, MemoryError) as problem:
        raise ValueError("it can't be read") from problem
