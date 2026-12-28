from __future__ import annotations

import inspect
import sys
from dataclasses import InitVar, dataclass, field
from importlib import import_module
from typing import ClassVar

import pytest

from typeguard import (
    CollectionCheckStrategy,
    TypeCheckError,
    install_import_hook,
    suppress_type_checks,
    typechecked,
)


@dataclass
class Base:
    label: str


@typechecked(check_dataclass_init=True)
@dataclass
class Record(Base):
    owner: ClassVar[str] = "root"
    version: InitVar[int] = 0
    values: list[int] = field(default_factory=list, kw_only=True)
    child: Record | None = None

    def summary(self) -> str:
        return self.label


def test_generated_initializer() -> None:
    assert Record("A", 2, values=[1]).summary() == "A"
    assert Record("A", child=Record("B")).child == Record("B")
    with pytest.raises(TypeCheckError, match="label"):
        Record(42)
    with pytest.raises(TypeCheckError, match="version"):
        Record("A", "not a version")
    with pytest.raises(TypeCheckError, match="values"):
        Record("A", values=["x"])
    with pytest.raises(TypeCheckError, match="child"):
        Record("A", child=object())
    with pytest.raises(TypeError):
        Record()
    with pytest.raises(TypeError):
        Record("a", 0, None, [])
    with suppress_type_checks():
        assert Record(42).label == 42


def test_slots_frozen_and_customized_checks() -> None:
    @typechecked(
        check_dataclass_init=True,
        collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
    )
    @dataclass(frozen=True, slots=True, kw_only=True)
    class Row:
        self: list[int]

    assert Row(self=[1]).self == [1]
    assert (
        inspect.signature(Row).parameters["self"].kind == inspect.Parameter.KEYWORD_ONLY
    )
    with pytest.raises(TypeCheckError, match="item 1"):
        Row(self=[1, "bad"])


def test_defaults_and_factories() -> None:
    calls = []

    def make_value():
        calls.append(True)
        return "bad"

    @typechecked(check_dataclass_init=True)
    @dataclass
    class Item:
        count: int = field(default_factory=make_value)

    assert Item(count=1).count == 1
    assert not calls
    with pytest.raises(TypeCheckError, match="count"):
        Item()

    assert calls == [True]

    @typechecked(check_dataclass_init=True)
    @dataclass
    class WrongDefault:
        count: int = "bad"

    with pytest.raises(TypeCheckError):
        WrongDefault()


def test_explicit_argument_checked_before_post_init() -> None:
    called = []

    @typechecked(check_dataclass_init=True)
    @dataclass
    class Example:
        code: int

        def __post_init__(self):
            called.append(True)

    with pytest.raises(TypeCheckError):
        Example("invalid")

    assert not called
    Example(1)
    assert called == [True]


def test_dataclass_default_unchanged() -> None:
    @typechecked
    @dataclass
    class Example:
        count: int

    assert Example("legacy").count == "legacy"


def test_dataclass_import_hook(tmp_path, monkeypatch) -> None:
    name = "dataclass_module"
    (tmp_path / f"{name}.py").write_text(
        """from dataclasses import dataclass
from typeguard import typechecked

@typechecked(check_dataclass_init=True)
@dataclass
class Example:
    count: int

    def double(self, number: int) -> int:
        return number * 2
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with install_import_hook(name):
        module = import_module(name)
    try:
        assert module.Example(1).double(2) == 4
        with pytest.raises(TypeCheckError):
            module.Example("bad")
        with pytest.raises(TypeCheckError):
            module.Example(1).double("bad")
    finally:
        del sys.modules[name]


def test_non_generated_init() -> None:
    @dataclass(init=False)
    class NoInit:
        pass

    @dataclass
    class Custom:
        def __init__(self) -> None:
            self.data = "custom"

    with pytest.raises(TypeError, match="generated initializer"):
        typechecked(check_dataclass_init=True)(NoInit)
    with pytest.raises(TypeError, match="generated initializer"):
        typechecked(check_dataclass_init=True)(Custom)
    with pytest.raises(TypeError, match="above @dataclass"):
        typechecked(check_dataclass_init=True)(object)
    with pytest.raises(TypeError, match="requires a dataclass"):
        typechecked(check_dataclass_init=True)(lambda: None)


def test_dataclass_callback() -> None:
    errors = []

    def fail(exc, memo):
        errors.append(str(exc))

    @typechecked(check_dataclass_init=True, typecheck_fail_callback=fail)
    @dataclass
    class Item:
        count: int

    assert Item("bad").count == "bad"
    assert len(errors) == 1
    assert "count" in errors[0]


def test_explicit_false_on_function() -> None:
    @typechecked(check_dataclass_init=False)
    def twice(value: int) -> int:
        return value * 2

    assert twice(2) == 4
    with pytest.raises(TypeCheckError):
        twice("bad")
