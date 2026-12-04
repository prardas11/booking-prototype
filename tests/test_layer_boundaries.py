"""Enforces docs/06_refactor_guide.md: frontend -> endpoints -> features -> repositories."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

LAYERS = ("frontend", "endpoints", "features", "repositories")
KERNEL = ("models", "config")
ALLOWED = {
    "frontend": {"frontend", "endpoints", *KERNEL},
    "endpoints": {"endpoints", "features", *KERNEL},
    "features": {"features", "repositories", *KERNEL},
    "repositories": {"repositories", *KERNEL},
    "models": {"models", "config"},
    "config": set(),
}
# A feature may import another feature's public classes only along these edges.
FEATURE_DEPENDENCIES = {
    "auth": set(),
    "bookings": {"auth"},
    "suggestions": {"auth", "bookings"},
    "analytics": {"auth", "bookings"},
    "setup": set(),
    "retention": {"auth"},
}


def _modules(package: str):
    root = SRC / package
    paths = [root] if root.is_file() else sorted(root.rglob("*.py"))
    return [p for p in paths if p.name != "__init__.py" or p.stat().st_size]


def _imported(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.append((node.lineno, node.module))
    return found


def _top(module: str) -> str:
    return module.split(".")[0]

# def test_old_package_is_gone():
#     assert not (SRC / "booking_app").exists()


def test_imports_follow_the_layer_chain_without_skipping():
    violations = []
    for package, allowed in ALLOWED.items():
        for path in _modules(package if package != "config" else "config.py"):
            for lineno, module in _imported(path):
                if _top(module) in set(LAYERS) | set(KERNEL) and _top(module) not in allowed:
                    violations.append(f"{path.relative_to(SRC)}:{lineno} imports {module}")
    assert violations == []


def test_features_only_depend_on_each_other_along_declared_edges():
    violations = []
    for feature, allowed in FEATURE_DEPENDENCIES.items():
        for path in _modules(f"features/{feature}"):
            for lineno, module in _imported(path):
                parts = module.split(".")
                if parts[0] == "features" and len(parts) > 1:
                    if parts[1] != feature and parts[1] not in allowed:
                        violations.append(f"{path.relative_to(SRC)}:{lineno} imports {module}")
    assert violations == []


def test_only_repositories_import_sqlite3():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        if path.relative_to(SRC).parts[0] == "repositories":
            continue
        if any(_top(m) == "sqlite3" for _, m in _imported(path)):
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_only_frontend_imports_streamlit():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        if path.relative_to(SRC).parts[0] == "frontend":
            continue
        if any(_top(m) == "streamlit" for _, m in _imported(path)):
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_viewmodels_do_not_import_streamlit():
    offenders = [
        str(p.relative_to(SRC))
        for p in _modules("frontend/viewmodels")
        if any(_top(m) == "streamlit" for _, m in _imported(p))
    ]
    assert offenders == []


def test_each_module_defines_the_class_named_after_its_file():
    missing = []
    for package in LAYERS:
        for path in _modules(package):
            if path.name == "__init__.py":
                continue
            expected = "".join(part.capitalize() for part in path.stem.split("_"))
            tree = ast.parse(path.read_text(encoding="utf-8"))
            classes = {n.name for n in tree.body if isinstance(n, ast.ClassDef)}
            if expected not in classes:
                missing.append(f"{path.relative_to(SRC)} should define {expected}")
    assert missing == []


def test_tests_mirror_the_source_tree():
    tests = Path(__file__).resolve().parent
    missing = []
    for package in LAYERS:
        for path in _modules(package):
            if path.name == "__init__.py":
                continue
            relative = path.relative_to(SRC).parent
            if not any((tests / relative).glob(f"**/test_{path.stem}*.py")) and not any(
                (tests / relative).glob("test_*.py")
            ):
                missing.append(str(relative))
    assert sorted(set(missing)) == []


def test_unused_cli_module_is_not_shipped():
    assert not list(SRC.rglob("cli.py"))
