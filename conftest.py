from pathlib import Path

import pytest

pytest_plugins = ["typeguard._pytest_plugin"]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Only the package is checked with strict mypy. Tests include intentionally
    # invalid code and have separate positive and negative typing fixtures.
    try:
        from pytest_mypy import MypyFileItem
    except ImportError:
        return

    src = Path(__file__).parent / "src"
    items[:] = [
        item
        for item in items
        if not (isinstance(item, MypyFileItem) and src not in item.path.parents)
    ]
