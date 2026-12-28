from typing import Generic, TypeVar

import pytest

from typeguard import TypeCheckError, typechecked

T = TypeVar("T")
U = TypeVar("U")


class Container(Generic[T]):
    @typechecked(check_generic_bases=True)
    def __init__(self, value: T) -> None:
        self.value = value

    @typechecked(check_generic_bases=True)
    def values(self, values: list[T]) -> list[T]:
        return values

    @typechecked(check_generic_bases=True)
    def read(self) -> T:
        return self.value

    @classmethod
    @typechecked(check_generic_bases=True)
    def accepts_class(cls, kind: type[T]) -> None:
        pass


class Integers(Container[int]):
    pass


class Child(Integers):
    pass


class Forwarding(Container[U]):
    pass


class Strings(Forwarding[str]):
    pass


@pytest.mark.parametrize("cls", [Integers, Child])
def test_concrete_base(cls) -> None:
    instance = cls(7)
    assert instance.read() == 7
    assert instance.values([1]) == [1]
    cls.accepts_class(bool)
    with pytest.raises(TypeCheckError, match="int"):
        cls("wrong")
    with pytest.raises(TypeCheckError, match="int"):
        instance.values(["wrong"])
    with pytest.raises(TypeCheckError, match="int"):
        cls.accepts_class(str)
    instance.value = "wrong"
    with pytest.raises(TypeCheckError, match="int"):
        instance.read()


def test_forwarded_type_variable() -> None:
    assert Strings("ok").read() == "ok"
    with pytest.raises(TypeCheckError, match="str"):
        Strings(1)


def test_open_and_unrelated_bases() -> None:
    assert Container(123).read() == 123
    assert Container("hello").read() == "hello"
    assert Forwarding(7).read() == 7


def test_default_is_unchanged() -> None:
    class Base(Generic[T]):
        @typechecked
        def accepts(self, item: T) -> None:
            pass

    class Specialized(Base[int]):
        pass

    Specialized().accepts("still unchecked")


def test_ambiguous_bindings() -> None:
    class Other(Generic[T]):
        pass

    class Mixed(Container[int], Other[str]):
        pass

    # Without a unique binding, keep the existing TypeVar checks.
    Mixed(42)
    Mixed("text")


def test_parameterized_base_argument() -> None:
    class Lists(Container[list[int]]):
        pass

    assert Lists([2]).read() == [2]
    with pytest.raises(TypeCheckError, match="int"):
        Lists(["bad"])


def test_open_forward_reference_cannot_recurse() -> None:
    class Deferred(Container["T"]):
        pass

    assert Deferred("ok").read() == "ok"


def test_scope_and_overrides(monkeypatch) -> None:
    from typeguard import config

    class Legacy(Generic[T]):
        @typechecked
        def enabled(self, value: T) -> None:
            pass

        @typechecked(check_generic_bases=False)
        def disabled(self, value: T) -> None:
            pass

    class Concrete(Legacy[int]):
        pass

    item = Concrete()
    item.enabled("legacy")
    monkeypatch.setattr(config, "check_generic_bases", True)
    with pytest.raises(TypeCheckError, match="int"):
        item.enabled("invalid")

    item.disabled("legacy")
