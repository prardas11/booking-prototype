import ast
from pathlib import Path


def test_only_data_modules_import_sqlite3():
    source_root = Path(__file__).resolve().parents[1] / "src" / "booking_app"
    allowed = {"db.py", "repositories.py", "seed.py"}
    importing_modules = []

    for path in source_root.rglob("*.py"):
        if path.name in allowed:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imports_sqlite = any(
            (
                isinstance(node, ast.Import)
                and any(alias.name == "sqlite3" for alias in node.names)
            )
            or (
                isinstance(node, ast.ImportFrom)
                and node.module == "sqlite3"
            )
            for node in ast.walk(tree)
        )
        if imports_sqlite:
            importing_modules.append(str(path.relative_to(source_root)))

    assert importing_modules == []


def test_unused_cli_module_is_not_shipped():
    source_root = Path(__file__).resolve().parents[1] / "src" / "booking_app"

    assert not (source_root / "cli.py").exists()
