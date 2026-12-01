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


def test_auth_and_booking_views_use_viewmodels_not_domain_services():
    source_root = Path(__file__).resolve().parents[1] / "src" / "booking_app"
    view_paths = (
        "pages/bookings.py",
        "pages/booking_create.py",
        "pages/booking_manage.py",
        "pages/booking_search.py",
        "pages/home.py",
        "pages/registration.py",
        "pages/sign_in.py",
    )
    violations = []

    for relative_path in view_paths:
        path = source_root / relative_path
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imports_domain = (
                    node.module in {
                        "booking_app.auth",
                        "booking_app.repositories",
                    }
                    or bool(
                        node.module and node.module.startswith("booking_app.services")
                    )
                    or (
                        node.module == "booking_app"
                        and any(
                            alias.name in {"auth", "repositories"}
                            for alias in node.names
                        )
                    )
                )
                if imports_domain:
                    violations.append(
                        f"{relative_path}:{node.lineno} imports {node.module}"
                    )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if (
                        alias.name in {"booking_app.auth", "booking_app.repositories"}
                        or alias.name.startswith("booking_app.services")
                    ):
                        violations.append(
                            f"{relative_path}:{node.lineno} imports {alias.name}"
                        )

    assert violations == []


def test_viewmodels_do_not_depend_on_streamlit_or_page_modules():
    viewmodel_root = (
        Path(__file__).resolve().parents[1] / "src" / "booking_app" / "viewmodels"
    )
    violations = []

    for path in viewmodel_root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module == "streamlit" or (
                node.module and node.module.startswith("booking_app.pages")
            ):
                violations.append(
                    f"{path.relative_to(viewmodel_root)}:{node.lineno} imports {node.module}"
                )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(
                alias.name == "streamlit" for alias in node.names
            ):
                violations.append(f"{path.relative_to(viewmodel_root)} imports streamlit")

    assert violations == []
