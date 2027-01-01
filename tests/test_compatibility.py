from __future__ import annotations

import sys
import types
import typing
from collections import Counter, namedtuple
from collections.abc import (
    Awaitable,
    Callable,
    Collection,
    ItemsView,
    Iterable,
    KeysView,
    Mapping,
    MutableMapping,
    Reversible,
    Sequence,
    ValuesView,
)
from functools import partial
from typing import (
    AbstractSet,
    Annotated,
    Any,
    AsyncContextManager,
    ContextManager,
    Generic,
    Literal,
    NewType,
    TypeVar,
    Union,
)

import pytest
from typing_extensions import (
    NamedTuple,
    Never,
    NotRequired,
    ReadOnly,
    Required,
    TypeAliasType,
    TypedDict,
    Unpack,
)

from typeguard import (
    TypeCheckError,
    check_type,
    functions_compatible,
    is_type_compatible,
)

T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)
T_contra = TypeVar("T_contra", contravariant=True)
UserId = NewType("UserId", int)
Bools = TypeAliasType("Bools", list[bool])


class Target:
    pass


class Sub(Target):
    pass


class Producer(Generic[T_co]):
    pass


class Consumer(Generic[T_contra]):
    pass


@pytest.mark.parametrize(
    "source,target,expected",
    [
        (str, Sequence[int], False),
        (bytes, Sequence[str], False),
        (bytearray, Iterable[str], False),
        (range, Sequence[str], False),
        (Sub, Target, True),
        (Target, Sub, False),
        (int, float, True),
        (float, int, False),
        (None, type(None), True),
        (None, int, False),
        (int, int | str, True),
        (int | str, int, False),
        (Union[int, str], str | float | None, True),
        (Never, int, True),
        (int, Never, False),
        (Any, int, True),
        (Annotated[list[int], "metadata"], list[int], True),
        (UserId, int, True),
        (int, UserId, False),
        (Literal[0, 3], int, True),
        (Literal[1, "x"], int | str, True),
        (Literal[1, "x"], Literal[1] | str, True),
        (Literal[1, "x"], Literal[2] | str, False),
        (Literal[1], Literal[True], False),
        (Literal["a"], Literal["a", "b"], True),
        (str, Literal["a"], False),
        (list[Sub], list[Target], False),
        (list[Sub], Sequence[Target], True),
        (list[Target], Iterable[Sub], False),
        (set[bool], set[int], False),
        (tuple[int, str], tuple[object, ...], True),
        (tuple[int, ...], tuple[int, int], False),
        (tuple[int], tuple[int, str], False),
        (tuple[()], tuple[int, ...], True),
        (tuple[()], tuple[str], False),
        (tuple[int], tuple[()], False),
        (tuple[str, int], Iterable[str], False),
        (dict[str, Sub], Mapping[str, Target], True),
        (dict[str, Sub], Mapping[object, Target], False),
        (dict[str, int], Iterable[str], True),
        (dict[str, int], Iterable[int], False),
        (Producer[Sub], Producer[Target], True),
        (Consumer[Target], Consumer[Sub], True),
        (Consumer[Sub], Consumer[Target], False),
        (type[Sub], type[Target], True),
        (type[Target], type[Sub], False),
        (Callable[[Target], Sub], Callable[[Sub], Target], True),
        (Callable[[Sub], Target], Callable[[Target], Sub], False),
        (Callable[[], str], Callable[..., int], False),
        (Callable[[str], int], Callable[[], int], False),
        (Bools, Sequence[int], True),
        (Bools, list[int], False),
        (Counter[str], Mapping[str, int], True),
        (Counter[str], dict[str, int], True),
        (Counter[str], MutableMapping[str, int], True),
        (Counter[bool], Mapping[int, int], False),
        (Counter[str], Mapping[str, str], False),
        (Counter[bool], Iterable[int], True),
        (ItemsView[str, int], AbstractSet[tuple[str, int]], True),
        (ItemsView[str, bool], AbstractSet[tuple[str, int]], True),
        (ItemsView[str, int], AbstractSet[tuple[str, bool]], False),
        (ItemsView[str, bool], Collection[tuple[str, int]], True),
        (ItemsView[str, bool], Iterable[tuple[str, int]], True),
        (ItemsView[str, bool], ItemsView[str, int], True),
        (ItemsView[str, int], ItemsView[str, bool], False),
        (KeysView[bool], KeysView[int], True),
        (ValuesView[bool], ValuesView[int], True),
        (ContextManager[bool], ContextManager[int], True),
        (ContextManager[int], ContextManager[bool], False),
        (AsyncContextManager[bool], AsyncContextManager[int], True),
    ],
)
def test_type_compatibility(source, target, expected) -> None:
    assert is_type_compatible(source, target) is expected


def test_strict_any() -> None:
    assert not is_type_compatible(Any, int, strict=True)
    assert is_type_compatible(Any, object, strict=True)
    assert is_type_compatible(str, Any, strict=True)
    assert not is_type_compatible(list[Any], Sequence[int], strict=True)
    assert not is_type_compatible(list, list[int], strict=True)
    assert is_type_compatible(list, list[int])


def test_invalid_annotations() -> None:
    with pytest.raises(TypeError):
        is_type_compatible(5, int)
    with pytest.raises(TypeError):
        is_type_compatible(list[int], "unresolved")


def test_function_pipeline() -> None:
    def source(num: int) -> list[int]:
        raise AssertionError("not called")

    def sink(items: list[int]) -> Any:
        raise AssertionError("not called")

    def invalid(items: list[str]) -> None:
        raise AssertionError("not called")

    assert functions_compatible(source, sink)
    assert functions_compatible(sink, source)
    assert not functions_compatible(sink, source, strict=True)
    assert not functions_compatible(source, invalid)


def test_one_positional_argument() -> None:
    def source() -> int:
        return 3

    def optional(value: int, count: int = 0) -> None:
        pass

    def missing(value: int, count: int) -> None:
        pass

    def keyword(*, value: int) -> None:
        pass

    def variadic(*values: int) -> None:
        pass

    def strings(*values: str) -> None:
        pass

    assert functions_compatible(source, optional)
    assert not functions_compatible(source, missing)
    assert not functions_compatible(source, keyword)
    assert not functions_compatible(source, source)
    assert functions_compatible(source, variadic)
    assert not functions_compatible(source, strings)


def test_methods_and_unannotated_functions() -> None:
    class Pipeline:
        def produce(self) -> Sub:
            return Sub()

        def consume(self, x: Target, /) -> None:
            pass

    pipeline = Pipeline()
    assert functions_compatible(pipeline.produce, pipeline.consume)
    assert functions_compatible(lambda: None, pipeline.consume)
    assert not functions_compatible(lambda: None, pipeline.consume, strict=True)
    assert not functions_compatible(pipeline.produce, Pipeline.consume)


def test_coroutine_result_is_not_awaited() -> None:
    async def compute() -> int:
        return 1

    def consume(value: int) -> None:
        pass

    assert not functions_compatible(compute, consume)


def test_tuple_with_a_repeated_type() -> None:
    assert is_type_compatible(tuple[Sub, Sub], tuple[Target, Target])


def test_callable_ellipsis_and_variance() -> None:
    assert is_type_compatible(Callable[[int], bool], Callable[..., int])
    assert not is_type_compatible(Callable[..., int], Callable[[int], int], strict=True)
    assert not is_type_compatible(Callable[[int], str], Callable[[bool], int])


def test_annotations_are_not_arbitrary_values() -> None:
    with pytest.raises(TypeError):
        is_type_compatible(3, 5)


def test_class_and_callable_instance() -> None:
    class Create:
        def __call__(self) -> Sub:
            return Sub()

    class Consume:
        def __init__(self, value: Target):
            pass

    assert functions_compatible(Create(), Consume)
    assert functions_compatible(Sub, Consume)
    assert not functions_compatible(Create, Consume)


def test_type_variable_constraints() -> None:
    constrained = TypeVar("constrained", str, int)
    bound = TypeVar("bound", bound=Target)
    assert is_type_compatible(constrained, int | str)
    assert not is_type_compatible(constrained, str)
    assert is_type_compatible(bound, Target)
    assert not is_type_compatible(bound, Sub)


def test_parameterized_alias() -> None:
    alias = TypeAliasType("Vector", list[T], type_params=(T,))
    assert is_type_compatible(alias[int], list[int])
    assert not is_type_compatible(alias[str], list[int])


def test_nested_alias_comparisons_keep_container_items() -> None:
    Identity = TypeAliasType("Identity", T, type_params=(T,))
    numbers = Identity[list[Identity[list[int]]]]
    strings = Identity[list[Identity[list[str]]]]
    assert is_type_compatible(numbers, Identity[list[Identity[list[int]]]])
    assert not is_type_compatible(numbers, strings)
    assert is_type_compatible(
        Identity[tuple[Identity[tuple[bool]]]], Identity[tuple[Identity[tuple[int]]]]
    )


def test_known_sequence_items() -> None:
    assert is_type_compatible(str, Sequence[str], strict=True)
    assert is_type_compatible(bytes, Iterable[int], strict=True)
    assert is_type_compatible(range, Sequence[int], strict=True)


@pytest.mark.skipif(sys.version_info < (3, 12), reason="requires PEP 695")
def test_parametrized_aliases() -> None:
    from .dummymodule_py312 import Growing, Identity, Recursive

    assert is_type_compatible(Identity[Identity[int]], int)
    with pytest.raises(TypeError, match="recursive"):
        is_type_compatible(Recursive[int], Recursive[str])
    with pytest.raises(TypeError, match="recursive"):
        is_type_compatible(Growing[str], str)


def test_partial_producers_and_consumers() -> None:
    def source() -> int:
        raise AssertionError

    def convert(prefix: str, amount: int) -> str:
        raise AssertionError

    def needs_number(n: int) -> None:
        raise AssertionError

    def wants_text(text: str) -> None:
        raise AssertionError

    def accepts_async(value: Awaitable[str]) -> None:
        raise AssertionError

    async def compute(n: int) -> str:
        raise AssertionError

    f = partial(convert, "prefix")
    assert functions_compatible(source, f, strict=True)
    assert functions_compatible(f, wants_text, strict=True)
    assert not functions_compatible(f, needs_number)
    assert not functions_compatible(source, partial(convert, amount=1))
    assert not functions_compatible(source, partial(f, 2))
    assert functions_compatible(partial(compute, 3), accepts_async, strict=True)
    assert not functions_compatible(partial(compute, 3), wants_text)


def test_constructor_and_callable_instance_annotations() -> None:
    class Factory(Generic[T]):
        def __call__(self) -> int:
            return 0

    assert not is_type_compatible(type[int], Callable[[], str])
    assert is_type_compatible(type[Sub], Callable[..., Target], strict=True)
    assert not is_type_compatible(type[Sub], Callable[[], Target], strict=True)
    assert not is_type_compatible(Factory[str], Callable[[], str], strict=True)


class UserInfo(TypedDict):
    name: ReadOnly[str]
    age: int


class DetailedUserInfo(UserInfo):
    email: str


class Labels(TypedDict, total=False):
    label: ReadOnly[str]


class OptionalAge(TypedDict):
    age: NotRequired[int]


class MutableAge(TypedDict, total=False):
    age: int


class RequiredAge(TypedDict):
    age: int


class GenericItem(TypedDict, Generic[T]):
    item: T


class DuplicateUser(TypedDict):
    name: ReadOnly[Annotated[str, "display"]]
    age: int


class AgeObject(TypedDict):
    age: ReadOnly[object]


class MutableAgeObject(TypedDict):
    age: object


class EmptyInfo(TypedDict):
    pass


class ClosedInfo(TypedDict, closed=True):
    pass


class ClosedPerson(TypedDict, closed=True):
    age: int


class ExtraNames(TypedDict, extra_items=ReadOnly[str]):
    pass


class ExtraValues(TypedDict, extra_items=ReadOnly[object]):
    pass


class ExtraNumbers(TypedDict, extra_items=int):
    pass


class ExtraStrings(TypedDict, extra_items=str):
    pass


class GenericExtra(TypedDict, Generic[T], extra_items=ReadOnly[T]):
    pass


class DeferredExtra(TypedDict, extra_items="ReadOnly[str]"):
    pass


class NoValues(TypedDict, extra_items=Never):
    pass


class StringItem(GenericItem[str]):
    pass


@pytest.mark.parametrize(
    "source,target,expected",
    [
        (DetailedUserInfo, UserInfo, True),
        (UserInfo, DetailedUserInfo, False),
        (UserInfo, DuplicateUser, True),
        (RequiredAge, AgeObject, True),
        (RequiredAge, MutableAgeObject, False),
        (AgeObject, RequiredAge, False),
        (OptionalAge, RequiredAge, False),
        (RequiredAge, OptionalAge, False),
        (OptionalAge, MutableAge, True),
        (EmptyInfo, Labels, False),
        (ClosedInfo, Labels, True),
        (ClosedInfo, OptionalAge, False),
        (EmptyInfo, ClosedInfo, False),
        (ClosedPerson, ClosedInfo, False),
        (NoValues, ClosedInfo, True),
        (ClosedPerson, EmptyInfo, True),
        (ExtraValues, Labels, False),
        (ExtraNames, Labels, True),
        (ExtraNumbers, OptionalAge, True),
        (ExtraNumbers, RequiredAge, False),
        (ExtraStrings, ExtraNumbers, False),
        (ClosedInfo, ExtraNumbers, False),
        (ExtraNames, ExtraStrings, False),
        (ExtraStrings, ExtraNames, True),
        (ExtraNumbers, ExtraValues, True),
        (ExtraNumbers, ExtraNames, False),
        (ClosedPerson, ExtraNames, False),
        (DeferredExtra, ExtraNames, True),
        (GenericExtra[str], Labels, True),
        (GenericExtra[int], Labels, False),
        (StringItem, GenericItem[str], True),
        (StringItem, GenericItem[int], False),
        (EmptyInfo, OptionalAge, False),
        (GenericItem[int], GenericItem[int], True),
        (GenericItem[str], GenericItem[int], False),
        (dict[str, int], RequiredAge, False),
        (int, RequiredAge, False),
        (Iterable[DetailedUserInfo], Iterable[UserInfo], True),
    ],
)
def test_typeddict_compatibility(source: Any, target: Any, expected: bool) -> None:
    assert is_type_compatible(source, target) is expected


def test_typeddict_compatibility_unresolved() -> None:
    class unresolved(TypedDict):
        value: UndefinedValue  # noqa: F821

    with pytest.raises(TypeError, match="expected a resolved type annotation"):
        is_type_compatible(unresolved, RequiredAge)


def test_typeddict_compatibility_readonly_and_required() -> None:
    class ExplicitRequired(TypedDict, total=False):
        label: Required[ReadOnly[int]]

    class ReadLabel(TypedDict):
        label: ReadOnly[str]

    assert not is_type_compatible(ExplicitRequired, ReadLabel)
    assert not is_type_compatible(EmptyInfo, ExplicitRequired)


@pytest.mark.parametrize(
    "source,target,expected",
    [
        (MutableAge, Iterable[int], False),
        (MutableAge, Iterable[str], True),
        (MutableAge, Collection[int], False),
        (MutableAge, Collection[object], True),
        (MutableAge, Reversible[bytes], False),
        (MutableAge, Reversible[str], True),
        (MutableAge, Mapping[int, object], False),
        (MutableAge, Mapping[str, str], False),
        (MutableAge, Mapping[str, int], False),
        (UserInfo, Mapping[str, str | int], False),
        (UserInfo, Mapping[str, int], False),
        (GenericItem[str], Mapping[str, str], False),
        (GenericItem[int], Mapping[str, str], False),
        (ExtraStrings, Mapping[str, str], True),
        (ExtraStrings, Mapping[str, int], False),
        (EmptyInfo, Mapping[str, int], False),
        (EmptyInfo, Mapping[str, object], True),
        (ClosedInfo, Mapping[str, int], True),
        (ClosedPerson, Mapping[str, int], True),
        (ClosedPerson, Mapping[str, str], False),
        (ClosedPerson, Mapping[object, object], False),
        (ClosedPerson, Mapping[str | int, object], False),
        (ClosedPerson, Collection[object], True),
        (GenericExtra[str], Mapping[str, str], True),
        (GenericExtra[int], Mapping[str, str], False),
        (DeferredExtra, Mapping[str, str], True),
        (NoValues, Mapping[str, int], True),
        (UserInfo, Iterable, True),
    ],
)
@pytest.mark.parametrize("strict", [False, True])
def test_typeddict_compatible_with_collections(
    source: Any, target: Any, expected: bool, strict: bool
) -> None:
    assert is_type_compatible(source, target, strict=strict) is expected


def _produce_age() -> RequiredAge:
    raise AssertionError("producer should not run")


def _consume_ints(values: Mapping[str, int]) -> None:
    raise AssertionError("consumer should not run")


@pytest.mark.parametrize("strict", [False, True])
def test_open_typeddict_pipeline(strict: bool) -> None:
    # A structural subtype may carry other, non-integer fields.
    assert is_type_compatible(UserInfo, RequiredAge, strict=strict)
    assert not functions_compatible(_produce_age, _consume_ints, strict=strict)


def test_typed_extra_items_and_fields() -> None:
    class LabelsWithAge(TypedDict, extra_items=ReadOnly[str]):
        age: NotRequired[int]

    assert is_type_compatible(LabelsWithAge, Mapping[str, str | int])
    assert not is_type_compatible(LabelsWithAge, Mapping[str, str])
    assert not is_type_compatible(LabelsWithAge, Mapping[str, int])


def test_mapping_inherited_item_types() -> None:
    class Employee(ClosedPerson):
        pass

    class Named(GenericExtra[str]):
        pass

    class Scores(GenericExtra[T], Generic[T]):
        pass

    class Numbers(Scores[int]):
        pass

    class NoExtras(ExtraNames, closed=True):
        pass

    class Open(TypedDict, closed=False):
        age: int

    assert is_type_compatible(Employee, Mapping[str, int])
    assert not is_type_compatible(Employee, Mapping[str, str])
    assert is_type_compatible(Named, Mapping[str, str])
    assert not is_type_compatible(Named, Mapping[str, int])
    assert is_type_compatible(Numbers, Mapping[str, int])
    assert not is_type_compatible(Numbers, Mapping[str, str])
    assert is_type_compatible(NoExtras, Mapping[str, int])
    assert not is_type_compatible(Open, Mapping[str, int])


def test_mapping_unconstrained_values() -> None:
    class Record(TypedDict):
        item: UnknownFieldType  # noqa: F821

    assert is_type_compatible(Record, Mapping[str, object])
    assert is_type_compatible(Record, Mapping[str, Any])
    assert not is_type_compatible(Record, Mapping[int, object])


class Point(NamedTuple):
    x: int
    y: str


class PointSubclass(Point):
    pass


class EmptyPoint(NamedTuple):
    pass


class GenericRecord(NamedTuple, Generic[T]):
    value: T
    label: str


PlainRecord = namedtuple("PlainRecord", "first second")  # noqa: PYI024


@pytest.mark.parametrize(
    "source,target,expected",
    [
        (Point, tuple[int, str], True),
        (Point, tuple[str, int], False),
        (Point, tuple[int], False),
        (Point, tuple[()], False),
        (Point, tuple[int, ...], False),
        (Point, tuple[int | str, ...], True),
        (Point, Iterable[str], False),
        (Point, Iterable[int | str], True),
        (Point, Sequence[object], True),
        (Point, Collection[int], False),
        (Point, Point, True),
        (PointSubclass, Point, True),
        (PointSubclass, tuple[str, str], False),
        (PointSubclass, tuple[int, str], True),
        (Point, tuple, True),
        (EmptyPoint, tuple[()], True),
        (EmptyPoint, tuple[int, ...], True),
        (EmptyPoint, tuple[int], False),
        (GenericRecord[int], tuple[int, str], True),
        (GenericRecord[int], tuple[str, str], False),
        (GenericRecord[bytes], Iterable[str], False),
        (GenericRecord[str], Iterable[str], True),
        (PlainRecord, tuple[int, int], True),
        (PlainRecord, tuple[int], False),
        (GenericRecord, GenericRecord[str], True),
    ],
)
def test_named_tuple_compatible_with_tuples_and_sequences(
    source: Any, target: Any, expected: bool
) -> None:
    assert is_type_compatible(source, target) is expected


def test_named_tuple_subclass_annotations() -> None:
    class ExtendedPoint(Point):
        metadata: UnknownMetadata  # noqa: F821

    assert is_type_compatible(ExtendedPoint, tuple[int, str])
    assert not is_type_compatible(ExtendedPoint, tuple[str, int])
    assert is_type_compatible(ExtendedPoint, Sequence[int | str])

    class WithMetadata(GenericRecord[int]):
        metadata: UnknownMetadata  # noqa: F821

    assert is_type_compatible(WithMetadata, tuple[int, str])
    assert not is_type_compatible(WithMetadata, tuple[str, str])


def test_named_tuple_local_field_type() -> None:
    class Local:
        pass

    class Record(NamedTuple):
        field: Local

    class Actual(TypedDict):
        record: Record

    class Expected(TypedDict):
        record: ReadOnly[tuple[Local]]

    class Wrong(TypedDict):
        record: ReadOnly[tuple[str]]

    check_type(Actual, type[Expected])
    with pytest.raises(TypeCheckError):
        check_type(Actual, type[Wrong])


def test_named_tuple_empty_target() -> None:
    class Single(NamedTuple):
        field: int

    # Exercise the older spelling even on Pythons that normalize it.
    for target in (typing.Tuple[()], tuple[()], types.GenericAlias(tuple, ((),))):
        assert is_type_compatible(EmptyPoint, target)
        assert not is_type_compatible(Single, target)


@pytest.mark.parametrize("source", [Point, tuple[int, str]])
def test_tuple_unpacked_target(source: Any) -> None:
    assert is_type_compatible(source, tuple[Unpack[tuple[int, str]]])
    assert not is_type_compatible(source, tuple[Unpack[tuple[str, int]]])
    assert is_type_compatible(source, tuple[Unpack[tuple[int, ...]], str])
    assert is_type_compatible(source, tuple[int, Unpack[tuple[str, ...]]])
    assert is_type_compatible(source, tuple[int, Unpack[tuple[bytes, ...]], str])
    assert not is_type_compatible(source, tuple[Unpack[tuple[bytes, ...]], str])
    assert not is_type_compatible(source, tuple[int, int, Unpack[tuple[int, ...]], str])
    with pytest.raises(TypeError, match="multiple variadic"):
        is_type_compatible(
            source, tuple[Unpack[tuple[int, ...]], Unpack[tuple[str, ...]]]
        )


def test_tuple_unpacked_source() -> None:
    pair = tuple[Unpack[tuple[int, str]]]
    assert is_type_compatible(pair, tuple[int, str])
    assert not is_type_compatible(pair, tuple[str, int])
    assert is_type_compatible(pair, Sequence[int | str])
    assert not is_type_compatible(pair, Sequence[str])


def test_tuple_variadic_source() -> None:
    rows = tuple[Unpack[tuple[int, ...]], str]
    assert is_type_compatible(rows, tuple[int | str, ...])
    assert not is_type_compatible(rows, tuple[int, str])
    assert not is_type_compatible(rows, tuple[Unpack[tuple[str, ...]], str])
    assert is_type_compatible(tuple[int, ...], tuple[Unpack[tuple[int, ...]]])

    # Only a single leading int puts the str in the second position.
    assert not is_type_compatible(
        tuple[Unpack[tuple[int, ...]], str, int],
        tuple[int | str, int, Unpack[tuple[int | str, ...]]],
    )


@pytest.mark.skipif(sys.version_info < (3, 12), reason="requires PEP 695")
def test_named_tuple_recursive_target() -> None:
    from .dummymodule_py312 import RecursivePack

    with pytest.raises(TypeError, match="recursive type alias"):
        is_type_compatible(Point, tuple[Unpack[RecursivePack]])


def test_named_tuple_compatibility_unresolved() -> None:
    class UnresolvedRecord(NamedTuple):
        value: UndefinedValue  # noqa: F821

    with pytest.raises(TypeError, match="expected a resolved type annotation"):
        is_type_compatible(UnresolvedRecord, tuple[int])
