"""Packaging consistency checks.

These read files only; they never import telepathy.py, so they run offline
and do not depend on the main module compiling.
"""

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _canon(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _setup_requirements():
    tree = ast.parse((ROOT / "setup.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "install_requires":
            return [ast.literal_eval(e) for e in node.value.elts]
    raise AssertionError("install_requires not found in setup.py")


def _split(spec):
    m = re.match(r"\s*([A-Za-z0-9_.\-]+)\s*(.*)", spec)
    return _canon(m.group(1)), m.group(2).replace(" ", "")


def _requirements_txt():
    out = {}
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, spec = _split(line)
            out[name] = spec
    return out


def _version_in(path, pattern):
    m = re.search(pattern, path.read_text())
    assert m, f"no version found in {path}"
    return m.group(1)


def test_version_strings_agree():
    setup_v = _version_in(ROOT / "setup.py", r"version\s*=\s*['\"]([^'\"]+)['\"]")
    const_v = _version_in(SRC / "telepathy" / "const.py", r"__version__\s*=\s*['\"]([^'\"]+)['\"]")
    readme_v = _version_in(ROOT / "README.md", r"Version (\d+\.\d+\.\d+)\.")
    assert setup_v == const_v == readme_v


def test_pinned_requirements_agree():
    setup_reqs = dict(_split(s) for s in _setup_requirements())
    txt_reqs = _requirements_txt()
    shared = set(setup_reqs) & set(txt_reqs)
    assert "telethon" in shared
    for name in sorted(shared):
        s, t = setup_reqs[name], txt_reqs[name]
        if s.startswith("==") or t.startswith("=="):
            assert s.lstrip("=~") == t.lstrip("=~"), (
                f"{name}: setup.py has {s!r}, requirements.txt has {t!r}"
            )


def test_telethon_pin_is_identical():
    assert (
        _split(next(s for s in _setup_requirements() if "telethon" in s.lower()))[1]
        == _requirements_txt()["telethon"]
    )


def test_package_directories_have_init():
    for d in (SRC, SRC / "telepathy"):
        assert (d / "__init__.py").is_file(), f"{d} lacks __init__.py"
    misnamed = list(SRC.rglob("__init.py__"))
    assert not misnamed, f"misnamed package markers: {misnamed}"


def test_generated_output_is_ignored_and_untracked():
    ignore = (ROOT / ".gitignore").read_text().splitlines()
    for entry in ("build/", "dist/", "*.egg-info/", "__pycache__/"):
        assert entry in ignore
    tracked = subprocess.run(
        ["git", "ls-files", "build", "dist", "src/telepathy.egg-info"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert not tracked, f"generated files are tracked: {tracked}"
    pyc = subprocess.run(
        ["git", "ls-files", "*.pyc"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert not pyc, f"bytecode is tracked: {pyc}"
