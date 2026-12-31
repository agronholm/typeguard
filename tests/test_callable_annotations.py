import sys
from collections.abc import Callable as ABCCallable
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any, Callable, Coroutine, Tuple

import pytest
from typing_extensions import TypeVarTuple, Unpack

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


@pytest.mark.parametrize("origin", [Callable, ABCCallable])
def test_unpacked_fixed_signatures(origin):
    def pair(a: int, b: str) -> bool:
        raise AssertionError

    check_type(pair, Annotated[origin[[Unpack[Tuple[int, str]]], bool], CheckSignature])
    with pytest.raises(TypeCheckError, match="argument 'b'"):
        check_type(
            pair, Annotated[origin[[Unpack[Tuple[int, bytes]]], bool], CheckSignature]
        )


def test_unpacked_typed_varargs():
    def accept(a: int, *args: str) -> bool:
        raise AssertionError

    def reject(a: int, b: bytes = b"", *args: str) -> bool:
        raise AssertionError

    def reject_tail(a: int, *args: bytes) -> bool:
        raise AssertionError

    annotation = Annotated[
        Callable[[int, Unpack[Tuple[str, ...]]], bool], CheckSignature
    ]
    check_type(accept, annotation)
    with pytest.raises(TypeCheckError, match="argument 'b'"):
        check_type(reject, annotation)
    with pytest.raises(TypeCheckError, match="argument 'args'"):
        check_type(reject_tail, annotation)


def test_unpacked_callable_suffix():
    ts = TypeVarTuple("ts")

    def triple(a: int, b: bytes, c: str) -> bool:
        raise AssertionError

    def optional(a: int, b: bytes = b"", c: str = "") -> bool:
        raise AssertionError

    def empty() -> bool:
        raise AssertionError

    check_type(empty, Annotated[Callable[[Unpack[ts]], bool], CheckSignature])
    good = Annotated[Callable[[int, Unpack[ts], str], bool], CheckSignature]
    check_type(triple, good)
    check_type(optional, good)
    with pytest.raises(TypeCheckError, match="argument 'c'"):
        check_type(
            triple, Annotated[Callable[[int, Unpack[ts], float], bool], CheckSignature]
        )
    with pytest.raises(TypeCheckError, match="return"):
        check_type(triple, Annotated[Callable[[Unpack[ts]], str], CheckSignature])


def test_variadic_suffix_reaches_star():
    def valid(*args: object) -> int:
        raise AssertionError

    def wrong(a: object = None, *args: bytes) -> int:
        raise AssertionError

    annotation = Annotated[
        Callable[[Unpack[Tuple[bytes, ...]], str], int], CheckSignature
    ]
    check_type(valid, annotation)
    with pytest.raises(TypeCheckError, match="argument 'args'"):
        check_type(wrong, annotation)


def test_unpacked_generic_alias() -> None:
    from typing import TypeVar

    from typing_extensions import TypeAliasType

    T = TypeVar("T")
    Pair = TypeAliasType("Pair", tuple[T, str], type_params=(T,))
    Identity = TypeAliasType("Identity", T, type_params=(T,))
    Wrapped = TypeAliasType("Wrapped", Annotated[T, "tag"], type_params=(T,))
    Via = TypeAliasType("Via", Identity[T], type_params=(T,))
    pair = Unpack[Identity[Identity[Pair[int]]]]
    hint = Callable[[pair], None]

    def good(a: int, b: str) -> None:
        raise AssertionError

    def bad(a: int, b: bytes) -> None:
        raise AssertionError

    for wrapper in (Identity, Wrapped, Via):
        pack = Unpack[wrapper[wrapper[Pair[int]]]]
        check_type(good, Callable[[pack], None])
        check_type((1, "ok"), tuple[pack])
        with pytest.raises(TypeCheckError, match="item 1"):
            check_type((1, 2), tuple[pack])

    check_type(good, Annotated[hint, CheckSignature])
    check_type(lambda a, b, c, d: None, Callable[[pair, pair], None])
    with pytest.raises(TypeCheckError, match="too few arguments"):
        check_type(lambda: None, hint)
    with pytest.raises(TypeCheckError, match="too many mandatory"):
        check_type(lambda a, b, c: None, hint)
    with pytest.raises(TypeCheckError, match="argument 'b'"):
        check_type(bad, Annotated[hint, CheckSignature])


def test_unpacked_arguments_skip_optional_keyword_only():
    def callback(value: int, *, name: str = "") -> bool:
        raise AssertionError

    check_type(
        callback, Annotated[Callable[[Unpack[Tuple[int]]], bool], CheckSignature]
    )


def test_multiple_variadic_packs_are_ambiguous():
    def callback(*args: object) -> bool:
        raise AssertionError

    arguments = [Unpack[Tuple[int, ...]], Unpack[Tuple[str, ...]]]
    with pytest.raises(TypeCheckError, match="multiple variadic argument packs"):
        check_type(callback, Annotated[Callable[arguments, bool], CheckSignature])
