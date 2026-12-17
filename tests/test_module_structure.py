"""Structure checks for src/telepathy/telepathy.py that need no third-party imports.

The module once failed to parse (an IndentationError at `class PlaceholderClass:`),
with methods of Telepathy_cli dedented to module level. These tests parse the
source with `ast`, so they run without Telethon or pandas installed and without
network access.
"""

import ast
import pathlib

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "src" / "telepathy" / "telepathy.py"


def _tree():
    return ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))


def _classes(tree):
    return {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}


def _methods(cls):
    return {n.name for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_module_compiles():
    compile(SOURCE.read_text(encoding="utf-8"), str(SOURCE), "exec")


def test_telepathy_cli_methods_are_in_the_class():
    cli = _classes(_tree())["Telepathy_cli"]
    assert {
        "start_process",
        "analyze_location",
        "telepangulate",
        "analyze_user",
    } <= _methods(cli)


def test_no_module_level_function_takes_self():
    stray = [
        n.name
        for n in _tree().body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.args.args
        and n.args.args[0].arg == "self"
    ]
    assert stray == []


def test_placeholder_class_is_resolvable_where_used():
    tree = _tree()
    classes = _classes(tree)
    placeholder = classes["PlaceholderClass"]
    assert "__init__" in _methods(placeholder)
    init_attrs = {
        t.attr
        for n in ast.walk(placeholder)
        if isinstance(n, ast.Assign)
        for t in n.targets
        if isinstance(t, ast.Attribute)
    }
    assert {"d500", "d1000", "d2000", "d3000", "save_file", "total"} <= init_attrs
    # It is used by name inside a method, so it must be a module-level class
    # (a class nested in Telepathy_cli would not be visible from a method body).
    assert "PlaceholderClass" not in {
        n.name for n in classes["Telepathy_cli"].body if isinstance(n, ast.ClassDef)
    }
