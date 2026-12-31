import inspect
import sys
import types
import typing

import pytest
from typing_extensions import (
    Generic,
    NamedTuple,
    ReadOnly,
    TypedDict,
    TypeVar,
    TypeVarTuple,
    Unpack,
)

from typeguard import ForwardRefPolicy, TypeCheckError, check_type

T = TypeVar("T")
U = TypeVar("U")


class Row(TypedDict, Generic[T]):
    value: T


class Record(NamedTuple, Generic[T]):
    value: T


class Batch(Row[list[T]], Generic[T]):
    pass


class Group(Record[list[T]], Generic[T]):
    pass


class OtherBatch(Row[list[U]], Generic[U]):
    pass


class OtherGroup(Record[list[U]], Generic[U]):
    pass


class Fixed(Row[int]):
    pass


class Child(Fixed):
    pass


class Other(TypedDict, Generic[T]):
    label: T


class Both(Row[int], Other[str]):
    pass


class Extended(Row[int], Generic[T]):
    label: T


def test_typed_dict_class_bindings() -> None:
    check_type(Row[int], type[Row[int]])
    check_type(Child, type[Row[int]])
    check_type(Both, type[Other[str]])
    check_type(Batch[int], type[Row[list[int]]])
    with pytest.raises(TypeCheckError, match="not a subclass"):
        check_type(Child, type[Row[str]])
    with pytest.raises(TypeCheckError, match="not a subclass"):
        check_type(Row[int], type[Row[str]])


class Deferred(NamedTuple, Generic[T]):
    value: "T"


class Extras(TypedDict, Generic[T], extra_items=ReadOnly[T]):
    pass


class DeferredExtras(TypedDict, Generic[T], extra_items="T"):
    pass


@pytest.mark.parametrize(
    "hint, valid, invalid",
    [
        (Batch[int], {"value": [1]}, {"value": 1}),
        (Group[int], Group([1]), Group(1)),
        (OtherBatch[int], {"value": [1]}, {"value": ["no"]}),
        (OtherGroup[int], OtherGroup([1]), OtherGroup(["no"])),
        (Child, {"value": 1}, {"value": "no"}),
        (Both, {"value": 1, "label": "yes"}, {"value": 1, "label": 1}),
        (Extended[str], {"value": 1, "label": "yes"}, {"value": "no", "label": "yes"}),
        (Deferred[int], Deferred(1), Deferred("no")),
        (Extras[int], {"value": 1}, {"value": "no"}),
        (DeferredExtras[int], {"value": 1}, {"value": "no"}),
    ],
)
def test_specialized_field_scope(hint, valid, invalid):
    check_type(valid, hint)
    with pytest.raises(TypeCheckError):
        check_type(invalid, hint)


@pytest.mark.skipif(sys.version_info < (3, 11), reason="generic typing.TypedDict")
def test_indirect_stdlib_typed_dict(monkeypatch):
    class Base(typing.TypedDict, Generic[T]):
        value: T

    class IntRow(Base[int]):
        pass

    class StrRow(Base[str]):
        pass

    class IntChild(IntRow):
        label: str

    class StrChild(StrRow):
        pass

    # Python 3.11 loses the original bases on this step. Exercise the same
    # fallback on newer versions without changing the original specializations.
    for cls in (IntChild, StrChild):
        monkeypatch.delattr(cls, "__orig_bases__", raising=False)

    check_type({"value": 1, "label": "ok"}, IntChild)
    check_type({"value": "ok"}, StrChild)
    with pytest.raises(TypeCheckError, match="value of key 'value'.*int"):
        check_type({"value": "wrong", "label": "ok"}, IntChild)
    with pytest.raises(TypeCheckError, match="value of key 'value'.*str"):
        check_type({"value": 1}, StrChild)
    with pytest.raises(TypeCheckError, match="value of key 'label'.*str"):
        check_type({"value": 1, "label": 1}, IntChild)


@pytest.mark.parametrize("source", [None, "class SomethingElse(Fixed): pass"])
def test_missing_or_unrelated_source(monkeypatch, source):
    class Indirect(Fixed):
        label: str

    def getsource(cls):
        if source is None:
            raise OSError
        return source

    monkeypatch.delattr(Indirect, "__orig_bases__", raising=False)
    monkeypatch.setattr(inspect, "getsource", getsource)
    check_type({"value": 1, "label": "ok"}, Indirect)
    with pytest.raises(TypeCheckError, match="value of key 'label'.*str"):
        check_type({"value": 1, "label": 1}, Indirect)


def test_rebound_base_name(monkeypatch):
    class Original(Row[int]):
        pass

    class Replacement(Row[str]):
        pass

    class Indirect(Original):
        pass

    monkeypatch.delattr(Indirect, "__orig_bases__", raising=False)
    Original = Replacement
    check_type({"value": 1}, Indirect)


def test_unresolved_named_tuple_field():
    class Missing(NamedTuple, Generic[T]):
        value: "NotDefined"  # noqa: F821

    check_type(Missing(1), Missing[int], forward_ref_policy=ForwardRefPolicy.IGNORE)
    with pytest.raises(NameError):
        check_type(Missing(1), Missing[int], forward_ref_policy=ForwardRefPolicy.ERROR)


def test_unpacked_fields():
    Ts = TypeVarTuple("Ts")

    class Multi(TypedDict, Generic[Unpack[Ts]]):
        values: tuple[Unpack[Ts]]

    check_type({"values": (1, "ok")}, Multi[int, str])
    with pytest.raises(TypeCheckError, match="item 1 .*str"):
        check_type({"values": (1, 2)}, Multi[int, str])


def test_alias_without_resubscription():
    class Alias(types.GenericAlias):
        def __getitem__(self, item):
            raise TypeError

    class Custom(TypedDict, Generic[T]):
        values: Alias(list, (T,))

    check_type({"values": [1]}, Custom[int])
    with pytest.raises(TypeCheckError, match="item 0 .*int"):
        check_type({"values": ["wrong"]}, Custom[int])
