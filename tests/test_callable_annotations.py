import sys
from collections.abc import Callable as ABCCallable
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any, Callable, Coroutine

import pytest

from typeguard import CheckSignature, TypeCheckError, check_type, typechecked

if TYPE_CHECKING:
    _Unavailable = int


class Base:
    pass


class Sub(Base):
    pass


def general(value: Base) -> Sub:
    raise AssertionError("checker must not call this function")


def specific(value: Sub) -> Base:
    raise AssertionError("checker must not call this function")


@pytest.mark.parametrize("origin", [Callable, ABCCallable])
def test_argument_and_return_variance(origin) -> None:
    target = Annotated[origin[[Sub], Base], CheckSignature]
    assert check_type(general, target) is general
    assert check_type(specific, target) is specific
    with pytest.raises(TypeCheckError, match="argument"):
        check_type(specific, Annotated[origin[[Base], Base], CheckSignature])
    with pytest.raises(TypeCheckError, match="return"):
        check_type(specific, Annotated[origin[[Sub], Sub], CheckSignature])
    # The ordinary callable check still only checks the call shape.
    assert check_type(specific, origin[[Base], Sub]) is specific


def test_callable_shape_preserved() -> None:
    def variadic(x: int, *args: str) -> int:
        return x

    def keyword(*, n: int) -> int:
        return n

    check_type(variadic, Annotated[Callable[[bool, str, str], int], CheckSignature])
    with pytest.raises(TypeCheckError, match="argument"):
        check_type(variadic, Annotated[Callable[[int, str, int], int], CheckSignature])
    with pytest.raises(TypeCheckError, match="keyword-only"):
        check_type(keyword, Annotated[Callable[[], int], CheckSignature])
    with pytest.raises(TypeCheckError, match="return"):
        check_type(keyword, Annotated[Callable[..., str], CheckSignature()])


def test_methods_instances_and_decorator() -> None:
    class Doubler:
        def __call__(self, value: int) -> int:
            return value * 2

    @typechecked
    def accept(f: Annotated[Callable[[int], int], CheckSignature]) -> None:
        pass

    accept(Doubler())
    accept(Doubler().__call__)
    with pytest.raises(TypeCheckError, match="argument"):
        accept(specific)


def test_postponed_simple_names() -> None:
    def callback(x: "Base") -> "Sub":
        return Sub()

    check_type(callback, Annotated[Callable[[Sub], Base], CheckSignature])
    with pytest.raises(TypeCheckError, match="argument"):
        check_type(callback, Annotated[Callable[[str], Base], CheckSignature])


def test_async_result() -> None:
    async def get() -> int:
        return 1

    check_type(get, Annotated[Callable[[], Coroutine[Any, Any, int]], CheckSignature])
    with pytest.raises(TypeCheckError, match="return"):
        check_type(get, Annotated[Callable[[], int], CheckSignature])


def test_missing_annotations() -> None:
    with pytest.raises(TypeCheckError, match="annotation"):
        check_type(lambda x: x, Annotated[Callable[[int], int], CheckSignature])
    with pytest.raises(TypeCheckError, match="annotation"):
        check_type(lambda: 0, Annotated[Callable[[], int], CheckSignature])


def test_unresolved_annotations_are_not_executed() -> None:
    def callback(value) -> int:
        return 0

    callback.__annotations__["value"] = "unknown()"
    with pytest.raises(TypeCheckError, match="annotation"):
        check_type(callback, Annotated[Callable[[int], int], CheckSignature])


def test_positional_only_and_default() -> None:
    def callback(x: Base, /, optional: str = "") -> Sub:
        return Sub()

    check_type(callback, Annotated[Callable[[Sub], Base], CheckSignature])


def test_class_and_uninspectable() -> None:
    class Item:
        def __init__(self, value: int):
            pass

    check_type(Item, Annotated[Callable[[int], Item], CheckSignature])

    def broken():
        pass

    broken.__signature__ = "not a signature"
    check_type(broken, Callable[[], int])
    with pytest.raises(TypeCheckError, match="signature"):
        check_type(broken, Annotated[Callable[[], int], CheckSignature])


def test_partial_async_callable_and_constructor() -> None:
    async def compute(n: int, name: str) -> str:
        raise AssertionError

    fn = partial(compute, 3)
    check_type(fn, Annotated[Callable[[str], Coroutine[Any, Any, str]], CheckSignature])
    with pytest.raises(TypeCheckError, match="return"):
        check_type(fn, Annotated[Callable[[str], str], CheckSignature])

    class Item:
        def __init__(self, value: str, alias: int):
            raise AssertionError

    check_type(partial(Item, "a"), Annotated[Callable[[int], Item], CheckSignature])


@pytest.mark.skipif(sys.version_info < (3, 14), reason="deferred annotations")
def test_deferred_missing_annotation() -> None:
    def callback(value: _Unavailable) -> int:
        raise AssertionError

    with pytest.raises(TypeCheckError, match="annotation"):
        check_type(callback, Annotated[Callable[[int], int], CheckSignature])
    check_type(callback, Annotated[Callable[..., int], CheckSignature])
