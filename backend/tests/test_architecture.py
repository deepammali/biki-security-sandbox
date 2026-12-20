"""The layering rules (DESIGN_DECISIONS 3.2), checked on every test run.

api/          may not query the database or use repositories directly
services/     may not use FastAPI (HTTP) or build SQL
repositories/ may not use FastAPI, services or api
"""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"

# layer -> imports it must never use
FORBIDDEN = {
    "api": ("app.repositories", "sqlalchemy.select", "sqlalchemy.text", "sqlalchemy.func"),
    "services": ("fastapi", "starlette", "sqlalchemy.select", "sqlalchemy.text",
                 "sqlalchemy.func", "app.api"),
    "repositories": ("fastapi", "starlette", "app.services", "app.api"),
}


def imported_names(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_layer_imports(layer):
    for path in (APP / layer).glob("*.py"):
        for name in imported_names(path):
            for banned in FORBIDDEN[layer]:
                assert not (name == banned or name.startswith(banned + ".")), \
                    f"{path.name} ({layer}) imports {name}"
