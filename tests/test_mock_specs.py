from contextvars import Context
from dataclasses import dataclass
from typing import Any, Generic, TypeVar
from unittest.mock import MagicMock, Mock, NonCallableMock, create_autospec

import pytest

from typeguard import (
    TypeCheckError,
    check_mock_specs,
    check_type,
    suppress_type_checks,
    typechecked,
)

T = TypeVar("T")


class Base:
    pass


class Sub(Base):
    pass


class Other:
    pass


class Stub:
    def __init__(self, spec: type | None) -> None:
        self.spec = spec


@pytest.mark.parametrize("factory", [Mock, MagicMock, NonCallableMock])
def test_unittest_mock_specs(factory) -> None:
    with check_mock_specs():
        for spec in (Sub, Sub()):
            mock = factory(spec=spec)
            assert check_type(mock, Base) is mock
            assert check_type(mock, Sub) is mock
            with pytest.raises(TypeCheckError, match="mock spec"):
                check_type(mock, Other)
        check_type(factory(), Base)
        check_type(factory(spec_set=Sub), Base | str)


def test_nested_and_autospec() -> None:
    value = create_autospec(Sub, instance=True)
    with check_mock_specs():
        check_type([(value,)], list[tuple[Base | str]])
        with pytest.raises(TypeCheckError, match="item 0"):
            check_type((value,), tuple[Other | str])
        check_type(value, Any)
        with suppress_type_checks():
            check_type(value, Other)


def test_third_party_mocks() -> None:
    with check_mock_specs({Stub: lambda mock: mock.spec}):
        check_type(Stub(Base), Base)
        check_type(Stub(None), Base)
        check_type(Mock(spec=Sub), Base)
        with pytest.raises(TypeCheckError):
            check_type(Stub(Base), Sub)
        with check_mock_specs({Stub: lambda mock: Other}):
            check_type(Stub(Base), Other)
        with pytest.raises(TypeCheckError):
            check_type(Stub(Base), Other)

    with pytest.raises(TypeCheckError):
        check_type(Stub(Base), Base)


def test_exit_on_failure_and_context_isolation() -> None:
    mock = Mock(spec=str)
    check_type(mock, int)
    with pytest.raises(TypeCheckError), check_mock_specs():
        Context().run(check_type, mock, int)
        check_type(mock, int)
    check_type(mock, int)


def test_decorated_functions_and_plain_values() -> None:
    @typechecked
    def validate(items: list[Base]) -> None:
        pass

    with check_mock_specs():
        validate([Sub()])
        validate([Mock(spec=Sub)])
        with pytest.raises(TypeCheckError, match="mock spec"):
            validate([Mock(spec=Other)])
        with pytest.raises(TypeCheckError):
            validate([Other()])


def test_invalid_extractor() -> None:
    with (
        check_mock_specs({Stub: lambda mock: 42}),
        pytest.raises(TypeError, match="extractor"),
    ):
        check_type(Stub(None), int)


def test_unrelated_unhashable_class() -> None:
    class Meta(type):
        __hash__ = None

    class Unrelated(metaclass=Meta):
        pass

    with check_mock_specs():
        check_type(Unrelated(), object)


def test_matching_the_actual_mock_type() -> None:
    # A standard mock of Stub must be checked against its spec without
    # accidentally calling the handler for real Stub instances.
    with check_mock_specs({Stub: lambda mock: mock.spec}):
        check_type(Mock(spec=Stub), Stub)


def test_callback() -> None:
    errors = []

    with check_mock_specs():
        check_type(
            Mock(spec=str),
            int,
            typecheck_fail_callback=lambda exc, memo: errors.append(exc),
        )

    assert len(errors) == 1
    assert "mock spec" in str(errors[0])


@pytest.mark.parametrize("factory", [Mock, MagicMock, NonCallableMock])
def test_mock_in_generic_dataclass(factory) -> None:
    @typechecked(check_generic_bases=True, check_dataclass_init=True)
    @dataclass
    class Box(Generic[T]):
        item: T
        optional: T | None

    class IntBox(Box[int]):
        pass

    good = factory(spec=int)
    wrong = factory(spec=str)
    with check_mock_specs():
        assert IntBox(good, None).item is good
        assert IntBox(good, good).optional is good
        assert Box(wrong, wrong).item is wrong
        with pytest.raises(TypeCheckError, match="mock spec"):
            IntBox(wrong, None)
        with pytest.raises(TypeCheckError, match="mock spec"):
            IntBox(good, wrong)
