import importlib
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from typeguard import TypeCheckError, install_import_hook


@pytest.fixture(params=["decorator", "importhook"])
def deferred_module(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[ModuleType]:
    # Similar to pandas.Series, Series is generic in stubs only.
    name = f"deferred_{request.param}"
    source = """\
from __future__ import annotations

import sys
from typeguard import typechecked

this_module = sys.modules[__name__]


class Series:
    pass


class Reject:
    def __class_getitem__(cls, key):
        raise TypeError("invalid type argument")


class Meta(type):
    def __getitem__(cls, key):
        raise TypeError("metaclass rejected the key")


class RejectMeta(metaclass=Meta):
    pass


@typechecked
def identity(value: this_module.Series[float]) -> Series[float]:
    return value


@typechecked
def nested(value: list[Series[float]]) -> None:
    pass


@typechecked
def invalid_return() -> Series[int]:
    return object()


@typechecked
def rejecting(value: Reject[int]) -> None:
    pass


@typechecked
def rejecting_meta(value: RejectMeta[int]) -> None:
    pass


@typechecked
def bad_builtin(value: int[str]) -> None:
    pass
"""
    if request.param == "importhook":
        source = source.replace("@typechecked\n", "")

    (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        if request.param == "importhook":
            with install_import_hook(name):
                module = importlib.import_module(name)
        else:
            module = importlib.import_module(name)

        yield module
    finally:
        sys.modules.pop(name, None)


def test_stub_only_generic(deferred_module: ModuleType) -> None:
    mod = deferred_module
    value = mod.Series()
    assert mod.identity(value) is value
    mod.nested([value])
    with pytest.raises(TypeCheckError, match="Series"):
        mod.identity([])
    with pytest.raises(TypeCheckError, match="item 0.*Series"):
        mod.nested([None])
    with pytest.raises(TypeCheckError, match="return value.*Series"):
        mod.invalid_return()

    assert not hasattr(mod.Series, "__class_getitem__")


def test_subscription_errors_propagate(deferred_module: ModuleType) -> None:
    with pytest.raises(TypeError, match="invalid type argument"):
        deferred_module.rejecting(1)
    with pytest.raises(TypeError, match="metaclass rejected the key"):
        deferred_module.rejecting_meta(1)
    with pytest.raises(TypeError):
        deferred_module.bad_builtin(1)
