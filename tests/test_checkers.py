import collections.abc
import re
import sys
import tempfile
import types
from collections import deque
from contextlib import nullcontext
from contextvars import copy_context
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction
from functools import partial
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile, SpooledTemporaryFile, TemporaryFile
from typing import (
    IO,
    TYPE_CHECKING,
    AbstractSet,
    Annotated,
    Any,
    AnyStr,
    BinaryIO,
    Callable,
    ChainMap,
    ClassVar,
    Collection,
    Concatenate,
    ContextManager,
    Counter,
    DefaultDict,
    Deque,
    Dict,
    Final,
    ForwardRef,
    FrozenSet,
    ItemsView,
    Iterable,
    Iterator,
    KeysView,
    List,
    Literal,
    Mapping,
    Match,
    MutableMapping,
    MutableSequence,
    MutableSet,
    NamedTuple,
    NewType,
    NoReturn,
    Optional,
    OrderedDict,
    ParamSpec,
    Pattern,
    Protocol,
    Reversible,
    Sequence,
    Set,
    Sized,
    SupportsRound,
    TextIO,
    Tuple,
    Type,
    TypeGuard,
    TypeVar,
    Union,
    ValuesView,
)
from unittest.mock import create_autospec

import pytest
from typing_extensions import (
    Generic,
    LiteralString,
    Never,
    ReadOnly,
    Self,
    TypeAliasType,
    TypedDict,
    TypeVarTuple,
    Unpack,
)

from typeguard import (
    CollectionCheckStrategy,
    ForwardRefPolicy,
    NoBool,
    TypeCheckConfiguration,
    TypeCheckError,
    TypeCheckMemo,
    TypeHintWarning,
    check_type,
    check_type_internal,
    suppress_type_checks,
    typechecked,
)
from typeguard._checkers import _sentinel_types, checker_lookup_functions, is_typeddict
from typeguard._utils import qualified_name

from . import (
    Child,
    Employee,
    JSONType,
    Parent,
    TChild,
    TIntStr,
    TParent,
    TTypingConstrained,
    myint,
    mylist,
)

if sys.version_info >= (3, 11):
    SubclassableAny = Any
else:
    from typing_extensions import Any as SubclassableAny

P = ParamSpec("P")
Ts = TypeVarTuple("Ts")


@pytest.mark.skipif(
    sys.version_info >= (3, 13), reason="AnyStr is deprecated on Python 3.13"
)
class TestAnyStr:
    @pytest.mark.parametrize(
        "value", [pytest.param("bar", id="str"), pytest.param(b"bar", id="bytes")]
    )
    def test_valid(self, value):
        check_type(value, AnyStr)

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 4, AnyStr).match(
            r"does not match any of the constraints \(bytes, str\)"
        )


class TestBytesLike:
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(b"test", id="bytes"),
            pytest.param(bytearray(b"test"), id="bytearray"),
            pytest.param(memoryview(b"test"), id="memoryview"),
        ],
    )
    def test_valid(self, value):
        check_type(value, bytes)

    def test_fail(self):
        pytest.raises(TypeCheckError, check_type, "test", bytes).match(
            r"str is not bytes-like"
        )


class TestFloat:
    @pytest.mark.parametrize(
        "value", [pytest.param(3, id="int"), pytest.param(3.87, id="float")]
    )
    def test_valid(self, value):
        check_type(value, float)

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, "foo", float).match(
            r"str is neither float or int"
        )


class TestComplexNumber:
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(3, id="int"),
            pytest.param(3.87, id="float"),
            pytest.param(3.87 + 8j, id="complex"),
        ],
    )
    def test_valid(self, value):
        check_type(value, complex)

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, "foo", complex).match(
            "str is neither complex, float or int"
        )


class TestCallable:
    def test_any_args(self):
        def some_callable(x: int, y: str) -> int:
            pass

        check_type(some_callable, Callable[..., int])

    def test_exact_arg_count(self):
        def some_callable(x: int, y: str) -> int:
            pass

        check_type(some_callable, Callable[[int, str], int])

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Callable[..., int]).match(
            "is not callable"
        )

    def test_too_few_arguments(self):
        def some_callable(x: int) -> int:
            pass

        pytest.raises(
            TypeCheckError, check_type, some_callable, Callable[[int, str], int]
        ).match(
            r"has too few arguments in its declaration; expected 2 but 1 argument\(s\) "
            r"declared"
        )

    def test_too_many_arguments(self):
        def some_callable(x: int, y: str, z: float) -> int:
            pass

        pytest.raises(
            TypeCheckError, check_type, some_callable, Callable[[int, str], int]
        ).match(
            r"has too many mandatory positional arguments in its declaration; expected "
            r"2 but 3 mandatory positional argument\(s\) declared"
        )

    @pytest.mark.parametrize(
        "func",
        [
            pytest.param(lambda: None, id="no_args"),
            pytest.param(lambda x: None, id="one_arg"),
            pytest.param(lambda x, y: None, id="two_args"),
            pytest.param(lambda *args: None, id="varargs"),
        ],
    )
    def test_typevartuple(self, func):
        check_type(func, Callable[[Unpack[Ts]], None])

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="requires PEP 695")
    @pytest.mark.parametrize(
        "name", ["Cyclic", "Indirect", "RecursivePack", "LeftPack"]
    )
    def test_recursive_callable_unpack(self, name):
        from . import dummymodule_py312

        alias = getattr(dummymodule_py312, name)
        with pytest.raises(TypeCheckError, match="recursive"):
            check_type(lambda *args: None, Callable[[Unpack[alias]], None])

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="requires PEP 695")
    def test_growing_callable_unpack(self):
        from .dummymodule_py312 import GrowingPack

        with pytest.raises(TypeCheckError, match="recursive"):
            check_type(lambda *args: None, Callable[[Unpack[GrowingPack[int]]], None])

    def test_repeated_callable_unpack(self):
        pair = Unpack[Tuple[int, str]]
        annotation = Callable[[pair, pair], None]
        check_type(lambda a, b, c, d: None, annotation)
        pytest.raises(TypeCheckError, check_type, lambda a, b: None, annotation)

    def test_typevartuple_after_argument(self):
        annotation = Callable[[int, Unpack[Ts]], None]
        check_type(lambda x: None, annotation)
        check_type(lambda x, y, z: None, annotation)
        pytest.raises(TypeCheckError, check_type, lambda: None, annotation).match(
            r"has too few arguments in its declaration; expected at least 1 but 0 "
            r"argument\(s\) declared"
        )

    def test_typevartuple_in_unpacked_tuple(self):
        annotation = Callable[[Unpack[Tuple[int, Unpack[Ts]]]], None]
        check_type(lambda x, y: None, annotation)
        pytest.raises(TypeCheckError, check_type, lambda: None, annotation)

    def test_unpacked_fixed_tuple(self):
        annotation = Callable[[Unpack[Tuple[int, str]]], None]
        check_type(lambda x, y: None, annotation)
        pytest.raises(TypeCheckError, check_type, lambda x: None, annotation)
        pytest.raises(TypeCheckError, check_type, lambda x, y, z: None, annotation)

    def test_unpacked_variadic_tuple(self):
        annotation = Callable[[int, Unpack[Tuple[str, ...]]], None]
        check_type(lambda x, *args: None, annotation)
        check_type(lambda *args: None, annotation)
        pytest.raises(TypeCheckError, check_type, lambda x, y: None, annotation).match(
            r"has too many mandatory positional arguments in its declaration; expected "
            r"at least 1 but 2 mandatory positional argument\(s\) declared"
        )
        pytest.raises(TypeCheckError, check_type, lambda x: None, annotation).match(
            "should accept variable positional arguments but doesn't"
        )

    def test_mandatory_kwonlyargs(self):
        def some_callable(x: int, y: str, *, z: float, bar: str) -> int:
            pass

        pytest.raises(
            TypeCheckError, check_type, some_callable, Callable[[int, str], int]
        ).match(r"has mandatory keyword-only arguments in its declaration: z, bar")

    def test_kwonly_default_with_custom_eq(self):
        """A defaulted keyword-only arg is not mandatory, however its default compares."""

        class WeirdEq:
            def __eq__(self, other):
                return [1, 2]

        class RaisingEq:
            def __eq__(self, other):
                raise ValueError("ambiguous truth value")

        def has_default(x: int, *, kw: int = WeirdEq()) -> int:
            return kw

        assert check_type(has_default, Callable[[int], int]) is has_default

        def raises_on_eq(x: int, *, kw: int = RaisingEq()) -> int:
            return kw

        # the default's __eq__ must not be consulted, let alone escape check_type
        assert check_type(raises_on_eq, Callable[[int], int]) is raises_on_eq

    def test_class(self):
        """
        Test that passing a class as a callable does not count the "self" argument
        against the ones declared in the Callable specification.

        """

        class SomeClass:
            def __init__(self, x: int, y: str):
                pass

        check_type(SomeClass, Callable[[int, str], Any])

    def test_plain(self):
        def callback(a):
            pass

        check_type(callback, Callable)

    def test_partial_class(self):
        """
        Test that passing a bound method as a callable does not count the "self"
        argument against the ones declared in the Callable specification.

        """

        class SomeClass:
            def __init__(self, x: int, y: str):
                pass

        check_type(partial(SomeClass, y="foo"), Callable[[int], Any])

    def test_bound_method(self):
        """
        Test that passing a bound method as a callable does not count the "self"
        argument against the ones declared in the Callable specification.

        """
        check_type(Child().method, Callable[[int], Any])

    def test_partial_bound_method(self):
        """
        Test that passing a bound method as a callable does not count the "self"
        argument against the ones declared in the Callable specification.

        """
        check_type(partial(Child().method, 1), Callable[[], Any])

    def test_defaults(self):
        """
        Test that a callable having "too many" arguments don't raise an error if the
        extra arguments have default values.

        """

        def some_callable(x: int, y: str, z: float = 1.2) -> int:
            pass

        check_type(some_callable, Callable[[int, str], Any])

    def test_builtin(self):
        """
        Test that checking a Callable annotation against a builtin callable does not
        raise an error.

        """
        check_type([].append, Callable[[int], Any])

    def test_concatenate(self):
        """Test that ``Concatenate`` in the arglist is ignored."""
        check_type([].append, Callable[Concatenate[object, P], Any])

    def test_positional_only_arg_with_default(self):
        def some_callable(x: int = 1, /) -> None:
            pass

        check_type(some_callable, Callable[[int], Any])


class TestLiteral:
    def test_literal_union(self):
        annotation = Union[str, Literal[1, 6, 8]]
        check_type(6, annotation)
        pytest.raises(TypeCheckError, check_type, 4, annotation).match(
            r"int did not match any element in the union:\n"
            r"  str: is not an instance of str\n"
            r"  Literal\[1, 6, 8\]: is not any of \(1, 6, 8\)$"
        )

    def test_literal_nested(self):
        annotation = Literal[1, Literal["x", "a", Literal["z"]], 6, 8]  # noqa: RUF041
        check_type("z", annotation)
        pytest.raises(TypeCheckError, check_type, 4, annotation).match(
            r"int is not any of \(1, 'x', 'a', 'z', 6, 8\)$"
        )

    def test_literal_int_as_bool(self):
        pytest.raises(TypeCheckError, check_type, 0, Literal[False])
        pytest.raises(TypeCheckError, check_type, 1, Literal[True])

    def test_literal_bool_after_equal_int(self):
        # the matching bool must be found even when an == equal int precedes it
        check_type(True, Literal[1, True])
        check_type(True, Literal[True, 1])
        check_type(False, Literal[0, False])
        check_type(False, Literal[False, 0])

    def test_literal_illegal_value(self):
        pytest.raises(TypeError, check_type, 4, Literal[1, 1.1]).match(
            r"Illegal literal value: 1.1$"
        )


class TestNumber:
    @pytest.mark.parametrize("number_type", [int, float, complex])
    @pytest.mark.parametrize("value", [False, True])
    def test_bool_is_a_number_by_default(self, number_type, value):
        assert check_type(value, number_type) is value
        assert check_type(value, Annotated[number_type, "other"]) is value

    def test_bool_and_int_remain_distinct(self):
        assert check_type(True, bool) is True
        assert check_type(bool, type[int]) is bool
        with pytest.raises(TypeCheckError):
            check_type(1, bool)

    @pytest.mark.parametrize("number_type", [int, float, complex])
    @pytest.mark.parametrize("value", [False, True])
    def test_explicit_no_bool(self, number_type, value):
        with pytest.raises(TypeCheckError, match="is a boolean"):
            check_type(value, Annotated[number_type, "other", NoBool])

        assert check_type(value, number_type) is value

    @pytest.mark.parametrize(
        "number_type, value",
        [
            (int, 0),
            (float, 1),
            (float, 1.5),
            (complex, 1),
            (complex, 1.5),
            (complex, 1j),
        ],
    )
    def test_no_bool_allows_numbers(self, number_type, value):
        assert check_type(value, Annotated[number_type, NoBool]) is value

    @pytest.mark.parametrize(
        "number_type, value", [(int, 1.5), (float, 1j), (complex, "1")]
    )
    def test_no_bool_rejects_wrong_type(self, number_type, value):
        with pytest.raises(TypeCheckError):
            check_type(value, Annotated[number_type, NoBool])

    def test_no_bool_does_not_compare_unrelated_metadata(self):
        class Metadata:
            def __eq__(self, other):
                raise AssertionError("unexpected metadata comparison")

        assert check_type(True, Annotated[int, Metadata()]) is True
        with pytest.raises(TypeCheckError, match="excluded by NoBool"):
            check_type(False, Annotated[int, Metadata(), NoBool])

    def test_no_bool_in_collection(self):
        with pytest.raises(TypeCheckError, match="item 1 .*is a boolean"):
            check_type(
                [1, False],
                list[Annotated[int, NoBool]],
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            )

    def test_no_bool_in_union(self):
        assert check_type(True, Annotated[int, NoBool] | bool) is True

    def test_no_bool_decorated(self):
        @typechecked
        def accepts_non_bool(x: Annotated[float, NoBool()]) -> float:
            return x

        assert accepts_non_bool(1) == 1
        with pytest.raises(TypeCheckError, match='argument "x".*is a boolean'):
            accepts_non_bool(True)


class TestMapping:
    class DummyMapping(collections.abc.Mapping):
        _values: ClassVar[dict[str, int]] = {"a": 1, "b": 10, "c": 100}

        def __getitem__(self, index: str):
            return self._values[index]

        def __iter__(self):
            return iter(self._values)

        def __len__(self) -> int:
            return len(self._values)

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Mapping[str, int]).match(
            "is not a mapping"
        )

    def test_bad_key_type(self):
        pytest.raises(
            TypeCheckError, check_type, TestMapping.DummyMapping(), Mapping[int, int]
        ).match(
            f"key 'a' of {__name__}.TestMapping.DummyMapping is not an instance of int"
        )

    def test_bad_value_type(self):
        pytest.raises(
            TypeCheckError, check_type, TestMapping.DummyMapping(), Mapping[str, str]
        ).match(
            f"value of key 'a' of {__name__}.TestMapping.DummyMapping is not an "
            f"instance of str"
        )

    def test_bad_key_type_full_check(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {"x": 1, 3: 2},
            Mapping[str, int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("key 3 of dict is not an instance of str")

    def test_bad_value_type_full_check(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {"x": 1, "y": "a"},
            Mapping[str, int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("value of key 'y' of dict is not an instance of int")

    def test_any_value_type(self):
        check_type(TestMapping.DummyMapping(), Mapping[str, Any])


class TestMutableMapping:
    class DummyMutableMapping(collections.abc.MutableMapping):
        _values: ClassVar[dict[str, int]] = {"a": 1, "b": 10, "c": 100}

        def __getitem__(self, index: str):
            return self._values[index]

        def __setitem__(self, key, value):
            self._values[key] = value

        def __delitem__(self, key):
            del self._values[key]

        def __iter__(self):
            return iter(self._values)

        def __len__(self) -> int:
            return len(self._values)

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, MutableMapping[str, int]).match(
            "is not a mutable mapping"
        )

    def test_bad_key_type(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            TestMutableMapping.DummyMutableMapping(),
            MutableMapping[int, int],
        ).match(
            f"key 'a' of {__name__}.TestMutableMapping.DummyMutableMapping is not an "
            f"instance of int"
        )

    def test_bad_value_type(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            TestMutableMapping.DummyMutableMapping(),
            MutableMapping[str, str],
        ).match(
            f"value of key 'a' of {__name__}.TestMutableMapping.DummyMutableMapping "
            f"is not an instance of str"
        )


class TestDict:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Dict[str, int]).match(
            "int is not a dict"
        )

    def test_bad_key_type(self):
        pytest.raises(TypeCheckError, check_type, {1: 2}, Dict[str, int]).match(
            "key 1 of dict is not an instance of str"
        )

    def test_bad_value_type(self):
        pytest.raises(TypeCheckError, check_type, {"x": "a"}, Dict[str, int]).match(
            "value of key 'x' of dict is not an instance of int"
        )

    def test_bad_key_type_full_check(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {"x": 1, 3: 2},
            Dict[str, int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("key 3 of dict is not an instance of str")

    def test_bad_value_type_full_check(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {"x": 1, "y": "a"},
            Dict[str, int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("value of key 'y' of dict is not an instance of int")

    def test_custom_dict_generator_items(self):
        class CustomDict(dict):
            def items(self):
                for key in self:
                    yield key, self[key]

        check_type(CustomDict(a=1), Dict[str, int])


class TestCounter:
    @pytest.mark.parametrize(
        "annotation",
        [
            Counter[str],
            collections.Counter[str],
            Counter[Any],
            collections.Counter[Any],
        ],
    )
    @pytest.mark.parametrize("count", ["wrong", 1.5, None])
    def test_bad_count_type(self, annotation, count):
        with pytest.raises(
            TypeCheckError, match="value of key 'item'.*is not an instance of int"
        ):
            check_type(collections.Counter({"item": count}), annotation)

    @pytest.mark.parametrize("annotation", [Counter[str], collections.Counter[str]])
    @pytest.mark.parametrize("count", [-2, 0, 3])
    def test_integer_count(self, annotation, count):
        value = collections.Counter({"item": count})
        assert check_type(value, annotation) is value

    @pytest.mark.parametrize("annotation", [Counter, collections.Counter])
    def test_unparametrized_counts(self, annotation):
        value = collections.Counter({"item": "unchecked"})
        assert check_type(value, annotation) is value

    @pytest.mark.parametrize("annotation", [Counter[str], collections.Counter[str]])
    def test_count_sampling(self, annotation):
        value = collections.Counter({"first": 1, "second": "wrong"})
        assert (
            check_type(
                value,
                annotation,
                collection_check_strategy=CollectionCheckStrategy.FIRST_ITEM,
            )
            is value
        )
        with pytest.raises(
            TypeCheckError, match="value of key 'second'.*is not an instance of int"
        ):
            check_type(
                value,
                annotation,
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            )

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, {"aa": 1}, Counter[str]).match(
            "dict is not a Counter"
        )

    def test_valid(self):
        check_type(collections.Counter("aabb"), Counter[str])

    def test_empty(self):
        check_type(collections.Counter(), Counter[str])

    def test_bad_key_type(self):
        pytest.raises(
            TypeCheckError, check_type, collections.Counter({1: 2}), Counter[str]
        ).match("is not an instance of str")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            collections.Counter({"aa": 1, 2: 3}),
            Counter[str],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("is not an instance of str")


class TestPattern:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, "x", Pattern[str]).match(
            "str is not a compiled pattern"
        )

    def test_valid_str(self):
        check_type(re.compile("x"), Pattern[str])

    def test_valid_bytes(self):
        check_type(re.compile(b"x"), Pattern[bytes])

    def test_unparametrized(self):
        check_type(re.compile("x"), Pattern)

    def test_bytes_pattern_against_str(self):
        pytest.raises(TypeCheckError, check_type, re.compile(b"x"), Pattern[str]).match(
            "re.Pattern is not a string pattern"
        )

    def test_str_pattern_against_bytes(self):
        pytest.raises(
            TypeCheckError, check_type, re.compile("x"), Pattern[bytes]
        ).match("re.Pattern is not a bytes pattern")


class TestMatch:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, "x", Match[str]).match(
            "str is not a match object"
        )

    def test_pattern_is_not_a_match(self):
        pytest.raises(TypeCheckError, check_type, re.compile("x"), Match[str]).match(
            "re.Pattern is not a match object"
        )

    def test_valid_str(self):
        check_type(re.match("x", "x"), Match[str])

    def test_valid_bytes(self):
        check_type(re.match(b"x", b"x"), Match[bytes])

    def test_bytes_match_against_str(self):
        pytest.raises(
            TypeCheckError, check_type, re.match(b"x", b"x"), Match[str]
        ).match("re.Match is not a string pattern")


class TestMappingSubclasses:
    @pytest.mark.parametrize(
        ("annotation", "factory", "type_name"),
        [
            pytest.param(ChainMap, collections.ChainMap, "ChainMap", id="chainmap"),
            pytest.param(
                DefaultDict,
                lambda d: collections.defaultdict(int, d),
                "defaultdict",
                id="defaultdict",
            ),
            pytest.param(
                OrderedDict, collections.OrderedDict, "OrderedDict", id="ordereddict"
            ),
        ],
    )
    class TestEach:
        def test_valid(self, annotation, factory, type_name):
            check_type(factory({"aa": 1}), annotation[str, int])

        def test_bad_key_type(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError, check_type, factory({1: 2}), annotation[str, int]
            ).match("is not an instance of str")

        def test_bad_value_type(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError, check_type, factory({"aa": "bb"}), annotation[str, int]
            ).match("is not an instance of int")

        def test_plain_dict_is_rejected(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError, check_type, {"aa": 1}, annotation[str, int]
            ).match(f"dict is not an instance of collections.{type_name}")

        def test_full_check_fail(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError,
                check_type,
                factory({"aa": 1, "bb": "x"}),
                annotation[str, int],
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            ).match("is not an instance of int")


class TestUserList:
    def test_valid(self):
        check_type(collections.UserList(["a"]), collections.UserList[str])

    def test_bad_item_type(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            collections.UserList([1]),
            collections.UserList[str],
        ).match("item 0 of collections.UserList is not an instance of str")

    def test_plain_list_is_rejected(self):
        pytest.raises(
            TypeCheckError, check_type, ["a"], collections.UserList[str]
        ).match("list is not an instance of collections.UserList")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            collections.UserList(["a", 1]),
            collections.UserList[str],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 1 of collections.UserList is not an instance of str")


class TestUserDictAndMappingProxy:
    @pytest.mark.parametrize(
        ("annotation", "factory", "type_name"),
        [
            pytest.param(
                collections.UserDict[str, int],
                collections.UserDict,
                "collections.UserDict",
                id="userdict",
            ),
            pytest.param(
                types.MappingProxyType[str, int],
                types.MappingProxyType,
                "mappingproxy",
                id="mappingproxy",
            ),
        ],
    )
    class TestEach:
        def test_valid(self, annotation, factory, type_name):
            check_type(factory({"aa": 1}), annotation)

        def test_bad_key_type(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError, check_type, factory({1: 2}), annotation
            ).match("is not an instance of str")

        def test_bad_value_type(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError, check_type, factory({"aa": "bb"}), annotation
            ).match("is not an instance of int")

        def test_plain_dict_is_rejected(self, annotation, factory, type_name):
            pytest.raises(TypeCheckError, check_type, {"aa": 1}, annotation).match(
                f"dict is not an instance of {type_name}"
            )

        def test_full_check_fail(self, annotation, factory, type_name):
            pytest.raises(
                TypeCheckError,
                check_type,
                factory({"aa": 1, "bb": "x"}),
                annotation,
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            ).match("is not an instance of int")


class TestTypedDictClass:
    def test_required_key_cannot_be_optional(self, typing_provider: Any) -> None:
        class Mandatory(typing_provider.TypedDict):
            key: int

        class Maybe(typing_provider.TypedDict, total=False):
            key: int

        with pytest.raises(TypeCheckError, match="not a subclass"):
            check_type(Maybe, Type[Mandatory])
        with pytest.raises(TypeCheckError, match="not a subclass"):
            check_type(Mandatory, Type[Maybe])

    def test_equivalent_required_keys(self) -> None:
        from typing_extensions import Required, TypedDict

        class Plain(TypedDict):
            key: int

        class Explicit(TypedDict, total=False):
            key: Required[int]

        check_type(Plain, Type[Explicit])
        check_type(Explicit, Type[Plain])

    def test_missing_and_readonly_keys(self) -> None:
        from typing_extensions import ReadOnly, TypedDict

        class Mutable(TypedDict):
            key: int

        class Frozen(TypedDict):
            key: ReadOnly[int]

        class Other(TypedDict):
            other: int

        check_type(Mutable, type[Frozen])
        with pytest.raises(TypeCheckError, match="not a subclass"):
            check_type(Frozen, type[Mutable])
        with pytest.raises(TypeCheckError, match="not a subclass"):
            check_type(Other, type[Mutable])

    def test_readonly_and_extra_items(self) -> None:
        from typing_extensions import ReadOnly, TypedDict

        class Numbers(TypedDict, extra_items=int):
            pass

        class Closed(TypedDict, closed=True):
            pass

        class Item(TypedDict, total=False):
            key: ReadOnly[object]

        class RequiredNumber(TypedDict):
            key: int

        check_type(RequiredNumber, type[Item])
        check_type(Numbers, type[Item])
        check_type(Closed, type[Item])
        with pytest.raises(TypeCheckError, match="not a subclass"):
            check_type(Numbers, type[Closed])

    def test_local_and_unresolved_keys(self) -> None:
        from typing_extensions import TypedDict

        class Local:
            pass

        class Direct(TypedDict):
            key: Local

        class Deferred(TypedDict):
            key: "Local"

        class Unresolved(TypedDict):
            key: "NotDefinedHere"  # noqa: F821

        check_type(Direct, type[Deferred])
        check_type(Unresolved, type[Unresolved])
        with pytest.raises(TypeCheckError, match="expected a resolved type annotation"):
            check_type(Direct, type[Unresolved])

    def test_deferred_keys(self) -> None:
        from typing_extensions import Required, TypedDict

        class Plain(TypedDict):
            key: Annotated[int, "tag"]

        class Deferred(TypedDict, total=False):
            key: "Annotated[Required[int], 'tag']"

        check_type(Deferred, type[Plain])
        check_type(Plain, type[Deferred])

    def test_valid(self, typing_provider: Any):
        class Base(typing_provider.TypedDict):
            a: int

        class Child(Base):
            b: str

        check_type(Base, Type[Base])
        check_type(Child, Type[Base])
        check_type(Base, Type[Union[Base, str]])

    @pytest.mark.parametrize("value", [int, dict])
    def test_not_a_typeddict(self, typing_provider: Any, value):
        class Base(typing_provider.TypedDict):
            a: int

        pytest.raises(TypeCheckError, check_type, value, Type[Base]).match(
            "is not a subclass of"
        )

    def test_incompatible_typeddict(self, typing_provider: Any):
        class Base(typing_provider.TypedDict):
            a: int

        class Other(typing_provider.TypedDict):
            a: str

        pytest.raises(TypeCheckError, check_type, Other, Type[Base]).match(
            "is not a subclass of"
        )


class TestTypedDict:
    @pytest.mark.parametrize(
        "value, total, error_re",
        [
            pytest.param({"x": 6, "y": "foo"}, True, None, id="correct"),
            pytest.param(
                {"y": "foo"},
                True,
                r'dict is missing required key\(s\): "x"',
                id="missing_x",
            ),
            pytest.param(
                {"x": 6, "y": 3}, True, "dict is not an instance of str", id="wrong_y"
            ),
            pytest.param(
                {"x": 6},
                True,
                r'is missing required key\(s\): "y"',
                id="missing_y_error",
            ),
            pytest.param({"x": 6}, False, None, id="missing_y_ok"),
            pytest.param(
                {"x": "abc"}, False, "dict is not an instance of int", id="wrong_x"
            ),
            pytest.param(
                {"x": 6, "foo": "abc"},
                False,
                r'dict has unexpected extra key\(s\): "foo"',
                id="unknown_key",
            ),
            pytest.param(
                None,
                True,
                "is not a dict",
                id="not_dict",
            ),
        ],
    )
    def test_typed_dict(
        self, value, total: bool, error_re: str | None, typing_provider
    ):
        class DummyDict(typing_provider.TypedDict, total=total):
            x: int
            y: str

        if error_re:
            pytest.raises(TypeCheckError, check_type, value, DummyDict).match(error_re)
        else:
            check_type(value, DummyDict)

    def test_inconsistent_keys_invalid(self, typing_provider):
        class DummyDict(typing_provider.TypedDict):
            x: int

        pytest.raises(
            TypeCheckError, check_type, {"x": 1, "y": 2, b"z": 3}, DummyDict
        ).match(r'dict has unexpected extra key\(s\): "y", "b\'z\'"')

    def test_notrequired_pass(self, typing_provider):
        try:
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(f"'NotRequired' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict):
            x: int
            y: NotRequired[int]
            z: "NotRequired[int]"

        check_type({"x": 8}, DummyDict)

    def test_notrequired_fail(self, typing_provider):
        try:
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(f"'NotRequired' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict):
            x: int
            y: NotRequired[int]
            z: "NotRequired[int]"

        with pytest.raises(
            TypeCheckError, match=r"value of key 'y' of dict is not an instance of int"
        ):
            check_type({"x": 1, "y": "foo"}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'z' of dict is not an instance of int"
        ):
            check_type({"x": 1, "y": 6, "z": "foo"}, DummyDict)

    def test_readonly_pass(self, typing_provider):
        try:
            ReadOnly = typing_provider.ReadOnly
        except AttributeError:
            pytest.skip(f"'ReadOnly' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict):
            x: ReadOnly[int]
            y: "ReadOnly[int]"

        check_type({"x": 1, "y": 2}, DummyDict)

    def test_readonly_fail(self, typing_provider):
        try:
            ReadOnly = typing_provider.ReadOnly
        except AttributeError:
            pytest.skip(f"'ReadOnly' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict):
            x: ReadOnly[int]
            y: "ReadOnly[int]"

        with pytest.raises(
            TypeCheckError, match=r"value of key 'x' of dict is not an instance of int"
        ):
            check_type({"x": "foo", "y": 2}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'y' of dict is not an instance of int"
        ):
            check_type({"x": 1, "y": "foo"}, DummyDict)

    def test_readonly_nested_qualifiers(self, typing_provider):
        # Exercise the iterative qualifier unwrapping: ReadOnly nested with
        # Required/NotRequired in either order must be stripped down to the
        # underlying type, and the Required/NotRequired-ness preserved.
        try:
            ReadOnly = typing_provider.ReadOnly
            Required = typing_provider.Required
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(
                f"'ReadOnly'/'Required'/'NotRequired' not found in "
                f"{typing_provider.__name__!r}"
            )

        class DummyDict(typing_provider.TypedDict, total=False):
            a: ReadOnly[Required[int]]
            b: Required[ReadOnly[int]]
            c: ReadOnly[NotRequired[int]]
            d: "NotRequired[ReadOnly[int]]"

        # a and b are required (through the nesting); c and d are optional.
        check_type({"a": 1, "b": 2}, DummyDict)
        check_type({"a": 1, "b": 2, "c": 3, "d": 4}, DummyDict)

        # The underlying type is still checked through every nesting order.
        with pytest.raises(
            TypeCheckError, match=r"value of key 'a' of dict is not an instance of int"
        ):
            check_type({"a": "foo", "b": 2}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'b' of dict is not an instance of int"
        ):
            check_type({"a": 1, "b": "foo"}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'c' of dict is not an instance of int"
        ):
            check_type({"a": 1, "b": 2, "c": "foo"}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'd' of dict is not an instance of int"
        ):
            check_type({"a": 1, "b": 2, "d": "foo"}, DummyDict)

        # Required-ness survives the unwrapping: a missing required key errors.
        with pytest.raises(TypeCheckError, match=r'is missing required key\(s\): "a"'):
            check_type({"b": 2}, DummyDict)

    def test_annotated_qualifiers_mixed_fields(self, typing_provider):
        # Annotated wrapped around (or inside) Required/NotRequired/ReadOnly
        # must still be stripped so the underlying type is checked and the
        # required-ness is preserved (#625).
        try:
            Annotated = typing_provider.Annotated
            ReadOnly = typing_provider.ReadOnly
            Required = typing_provider.Required
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(
                f"'Annotated'/'ReadOnly'/'Required'/'NotRequired' not found in "
                f"{typing_provider.__name__!r}"
            )

        class DummyDict(typing_provider.TypedDict):
            a: Annotated[ReadOnly[int], 1]
            b: Annotated[Required[int], 1]
            c: Annotated[NotRequired[int], 1]
            d: "Annotated[NotRequired[int], 1]"
            e: Required[Annotated[int, 1]]
            f: NotRequired[Annotated[int, 1]]

        # a, b and e are required; c, d and f are optional.
        check_type({"a": 1, "b": 2, "e": 5}, DummyDict)
        check_type({"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6}, DummyDict)

        # The underlying type is still checked through the Annotated wrapping.
        with pytest.raises(
            TypeCheckError, match=r"value of key 'a' of dict is not an instance of int"
        ):
            check_type({"a": "foo", "b": 2, "e": 5}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'c' of dict is not an instance of int"
        ):
            check_type({"a": 1, "b": 2, "c": "foo", "e": 5}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'd' of dict is not an instance of int"
        ):
            check_type({"a": 1, "b": 2, "d": "foo", "e": 5}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'e' of dict is not an instance of int"
        ):
            check_type({"a": 1, "b": 2, "e": "foo"}, DummyDict)

        # Required-ness survives the unwrapping: missing required keys error,
        # while omitting optional keys is fine.
        with pytest.raises(TypeCheckError, match=r'is missing required key\(s\): "a"'):
            check_type({"b": 2, "e": 5}, DummyDict)

        with pytest.raises(TypeCheckError, match=r'is missing required key\(s\): "e"'):
            check_type({"a": 1, "b": 2}, DummyDict)

    def test_annotated_qualifiers_per_field_metadata(
        self, typing_provider, monkeypatch
    ):
        # Unwrapping Annotated must not drop its metadata: plugins registered
        # in checker_lookup_functions still see the extras, for plain
        # Annotated fields as well as ones wrapping a qualifier.
        try:
            Annotated = typing_provider.Annotated
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(
                f"'Annotated'/'NotRequired' not found in {typing_provider.__name__!r}"
            )

        seen_extras = []

        def lookup_func(origin_type, args, extras):
            if origin_type is int and extras:
                seen_extras.append(extras)

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup_func, *checker_lookup_functions],
        )

        class DummyDict(typing_provider.TypedDict):
            x: Annotated[int, 1]
            y: Annotated[NotRequired[Annotated[int, 2]], 3]

        check_type({"x": 1, "y": 2}, DummyDict)
        assert seen_extras == [(1,), (2, 3)]

    def test_annotated_qualifiers(self, typing_provider):
        try:
            ReadOnly = typing_provider.ReadOnly
            Required = typing_provider.Required
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(
                f"'ReadOnly'/'Required'/'NotRequired' not found in "
                f"{typing_provider.__name__!r}"
            )

        class DummyDict(typing_provider.TypedDict, total=False):
            a: Annotated[Required[int], "meta"]
            b: Annotated[ReadOnly[Required[int]], "meta"]
            c: Annotated[NotRequired[int], "meta"]
            d: "Annotated[NotRequired[int], 'meta']"
            e: Required[Annotated[ReadOnly[int], "meta"]]

        check_type({"a": 1, "b": 2, "e": 5}, DummyDict)
        check_type({"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}, DummyDict)
        for key in "abcde":
            value = {"a": 1, "b": 2, "e": 5, key: "foo"}
            with pytest.raises(
                TypeCheckError,
                match=rf"value of key '{key}' of dict is not an instance of int",
            ):
                check_type(value, DummyDict)

        with pytest.raises(TypeCheckError, match=r'is missing required key\(s\): "a"'):
            check_type({"b": 2, "e": 5}, DummyDict)

    def test_annotated_qualifiers_nested_forwardref_and_any(self, typing_provider):
        try:
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(f"'NotRequired' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict):
            a: Annotated[NotRequired["int"], "meta"]
            b: Annotated[NotRequired[Any], "meta"]

        check_type({"a": 1, "b": "foo"}, DummyDict)
        check_type({}, DummyDict)
        with pytest.raises(
            TypeCheckError,
            match=r"value of key 'a' of dict is not an instance of int",
        ):
            check_type({"a": "foo"}, DummyDict)

    def test_annotated_qualifiers_keep_metadata(self, typing_provider, monkeypatch):
        try:
            NotRequired = typing_provider.NotRequired
        except AttributeError:
            pytest.skip(f"'NotRequired' not found in {typing_provider.__name__!r}")

        seen_extras = []

        def lookup_func(origin_type, args, extras):
            if origin_type is int and extras:
                seen_extras.append(extras)

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup_func, *checker_lookup_functions],
        )

        class DummyDict(typing_provider.TypedDict):
            x: Annotated[NotRequired[Annotated[int, "inner"]], "outer"]

        check_type({"x": 1}, DummyDict)
        assert seen_extras == [("inner", "outer")]

    def test_required_pass(self, typing_provider):
        try:
            Required = typing_provider.Required
        except AttributeError:
            pytest.skip(f"'Required' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict, total=False):
            x1: Required[int]
            x2: "Required[int]"
            y: int

        check_type({"x1": 1, "x2": 2}, DummyDict)
        check_type({"x1": 1, "x2": 2, "y": 3}, DummyDict)

    def test_required_missing(self, typing_provider):
        try:
            Required = typing_provider.Required
        except AttributeError:
            pytest.skip(f"'Required' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict, total=False):
            x1: Required[int]
            x2: "Required[int]"
            y: int

        with pytest.raises(TypeCheckError, match=r'is missing required key\(s\): "x1"'):
            check_type({"x2": 2, "y": 3}, DummyDict)

        with pytest.raises(TypeCheckError, match=r'is missing required key\(s\): "x2"'):
            check_type({"x1": 1, "y": 3}, DummyDict)

    def test_required_wrong_type(self, typing_provider):
        try:
            Required = typing_provider.Required
        except AttributeError:
            pytest.skip(f"'Required' not found in {typing_provider.__name__!r}")

        class DummyDict(typing_provider.TypedDict, total=False):
            x1: Required[int]
            x2: "Required[int]"
            y: int

        # Ensure inner type is validated correctly (regression test for #533)
        with pytest.raises(
            TypeCheckError, match=r"value of key 'x1' of dict is not an instance of int"
        ):
            check_type({"x1": "foo", "x2": 2, "y": 3}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'x2' of dict is not an instance of int"
        ):
            check_type({"x1": 1, "x2": "foo", "y": 3}, DummyDict)

    def test_is_typeddict(self, typing_provider):
        # Ensure both typing.TypedDict and typing_extensions.TypedDict are recognized
        class DummyDict(typing_provider.TypedDict):
            x: int

        assert is_typeddict(DummyDict)
        assert not is_typeddict(dict)

    def test_typed_dict_with_forward_ref_from_external_module(self):
        """Regression test for #536: forward ref NameError in Python 3.14."""
        import tests.dummymodule

        # Only import the TypedDict, NOT ModuleLocalClass - this tests that forward
        # references resolve using the type's module namespace, not the caller's
        TypedDictWithForwardRef = tests.dummymodule.TypedDictWithForwardRef

        # Should not raise NameError for forward ref to ModuleLocalClass
        check_type({"x": tests.dummymodule.ModuleLocalClass()}, TypedDictWithForwardRef)

        # Should still enforce types correctly
        with pytest.raises(
            TypeCheckError, match=r"is not an instance of .*ModuleLocalClass"
        ):
            check_type({"x": "not a ModuleLocalClass"}, TypedDictWithForwardRef)

    def test_extra_items_positive(self, typing_provider):
        try:

            class DummyDict(typing_provider.TypedDict, extra_items=Union[str, int]):
                x: int

        except TypeError as exc:
            if "unexpected keyword argument 'extra_items'" in str(exc):
                pytest.skip(
                    f"typing provider {typing_provider!r} does not support extra_items in TypedDict"
                )
            else:
                raise

        check_type({"x": 6, "y": 7, "z": "foo"}, DummyDict)

    @pytest.mark.parametrize("key", [1, b"y"])
    def test_extra_items_non_string_key(self, key):
        from typing_extensions import TypedDict

        class DummyDict(TypedDict, extra_items=int):
            x: int

        with pytest.raises(TypeCheckError, match="is not an instance of str"):
            check_type({"x": 6, "y": 7, key: 8}, DummyDict)

    @pytest.mark.parametrize(
        "extra_type",
        [
            pytest.param(ReadOnly[int], id="plain"),
            pytest.param(Annotated[ReadOnly[int], "outer"], id="annotated"),
            pytest.param(
                Annotated[ReadOnly[Annotated["int", "inner"]], "outer"],
                id="nested-annotations-and-forward-ref",
            ),
        ],
    )
    def test_readonly_extra_items(self, extra_type):
        from typing_extensions import TypedDict

        class DummyDict(TypedDict, extra_items=extra_type):
            x: int

        check_type({"x": 6, "y": 7}, DummyDict)
        with pytest.raises(
            TypeCheckError,
            match=r"value of key 'y' of dict is not an instance of int",
        ):
            check_type({"x": 6, "y": "wrong"}, DummyDict)

    def test_readonly_extra_items_preserve_metadata(self, monkeypatch):
        from typing_extensions import TypedDict

        class DummyDict(
            TypedDict,
            extra_items=Annotated[ReadOnly[Annotated["int", "inner"]], "outer"],
        ):
            pass

        seen_extras = []

        def lookup(origin_type, args, extras):
            if origin_type is int:
                seen_extras.append(extras)

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup, *checker_lookup_functions],
        )
        check_type({"y": 7}, DummyDict)
        assert seen_extras == [("inner", "outer")]

    def test_readonly_extra_items_forward_ref_policy(self):
        from typing_extensions import TypedDict

        class DummyDict(
            TypedDict,
            extra_items=Annotated[ReadOnly[ForwardRef("MissingExtraType")], "meta"],
        ):
            pass

        check_type({"y": 7}, DummyDict, forward_ref_policy=ForwardRefPolicy.IGNORE)
        with pytest.raises(NameError, match="MissingExtraType"):
            check_type({"y": 7}, DummyDict, forward_ref_policy=ForwardRefPolicy.ERROR)

    def test_extra_items_bad_type(self, typing_provider):
        try:

            class DummyDict(typing_provider.TypedDict, extra_items=Union[str, int]):
                x: int

        except TypeError as exc:
            if "unexpected keyword argument 'extra_items'" in str(exc):
                pytest.skip(
                    f"typing provider {typing_provider!r} does not support extra_items in TypedDict"
                )
            else:
                raise

        with pytest.raises(
            TypeCheckError,
            match=r"value of key 'z' of dict did not match any element in the union",
        ):
            check_type({"x": 6, "y": 7, "z": None}, DummyDict)

    @pytest.mark.parametrize(
        "make_extra_type",
        [
            pytest.param(lambda ro: ro[int], id="readonly"),
            pytest.param(lambda ro: Annotated[ro[int], "meta"], id="annotated"),
            pytest.param(lambda ro: ro[Annotated[int, "meta"]], id="annotated_inner"),
            pytest.param(lambda ro: ro["int"], id="forwardref"),
            pytest.param(lambda ro: "ReadOnly[int]", id="string"),
        ],
    )
    def test_extra_items_qualifiers(self, typing_provider, make_extra_type):
        try:
            ReadOnly = typing_provider.ReadOnly
        except AttributeError:
            pytest.skip(f"'ReadOnly' not found in {typing_provider.__name__!r}")

        extra_type = make_extra_type(ReadOnly)
        try:

            class DummyDict(typing_provider.TypedDict, extra_items=extra_type):
                x: int

        except TypeError as exc:
            if "unexpected keyword argument 'extra_items'" in str(exc):
                pytest.skip(
                    f"typing provider {typing_provider!r} does not support extra_items in TypedDict"
                )
            else:
                raise

        check_type({"x": 6, "y": 7}, DummyDict)
        with pytest.raises(
            TypeCheckError, match=r"value of key 'y' of dict is not an instance of int"
        ):
            check_type({"x": 6, "y": "foo"}, DummyDict)

    def test_extra_items_qualifiers_keep_metadata(self, typing_provider, monkeypatch):
        try:
            ReadOnly = typing_provider.ReadOnly
        except AttributeError:
            pytest.skip(f"'ReadOnly' not found in {typing_provider.__name__!r}")

        seen_extras = []

        def lookup_func(origin_type, args, extras):
            if origin_type is int and extras:
                seen_extras.append(extras)

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup_func, *checker_lookup_functions],
        )

        extra_type = Annotated[ReadOnly[Annotated[int, "inner"]], "outer"]
        try:

            class DummyDict(typing_provider.TypedDict, extra_items=extra_type):
                pass

        except TypeError as exc:
            if "unexpected keyword argument 'extra_items'" in str(exc):
                pytest.skip(
                    f"typing provider {typing_provider!r} does not support extra_items in TypedDict"
                )
            else:
                raise

        check_type({"y": 1}, DummyDict)
        assert seen_extras == [("inner", "outer")]

    def test_extra_items_annotated_metadata(self, typing_provider, monkeypatch):
        # Regression test for #638 (review feedback on #636): unwrapping
        # extra_items must preserve Annotated metadata, so a checker lookup
        # that reads the metadata still runs
        class Positive:
            pass

        def lookup_func(origin_type, args, extras):
            if origin_type is int and any(
                isinstance(extra, Positive) for extra in extras
            ):

                def check_positive(value, origin_type, args, memo):
                    check_type_internal(value, int, memo)
                    if value < 0:
                        raise TypeCheckError("is not positive")

                return check_positive

            return None

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup_func, *checker_lookup_functions],
        )

        try:

            class DummyDict(
                typing_provider.TypedDict,
                extra_items=Annotated[int, Positive()],
            ):
                x: int

        except TypeError as exc:
            if "unexpected keyword argument 'extra_items'" in str(exc):
                pytest.skip(
                    f"typing provider {typing_provider!r} does not support extra_items in TypedDict"
                )
            else:
                raise

        check_type({"x": 6, "y": 7}, DummyDict)

        with pytest.raises(
            TypeCheckError, match=r"value of key 'y' of dict is not positive"
        ):
            check_type({"x": 6, "y": -5}, DummyDict)

    def test_generic_typed_dict(self):
        T = TypeVar("T")

        class GenericDict(TypedDict, Generic[T]):
            x: T
            y: list[T]

        check_type({"x": 1, "y": [2]}, GenericDict[int])
        with pytest.raises(
            TypeCheckError, match="value of key 'x' of dict is not an instance of int"
        ):
            check_type({"x": "a", "y": [2]}, GenericDict[int])

        with pytest.raises(
            TypeCheckError,
            match="item 0 of value of key 'y' of dict is not an instance of int",
        ):
            check_type({"x": 1, "y": ["a"]}, GenericDict[int])

    def test_generic_typed_dict_subclass(self):
        T = TypeVar("T")
        U = TypeVar("U")

        class GenericDict(TypedDict, Generic[T]):
            x: T

        class Specialized(GenericDict[int]):
            pass

        class Respecialized(GenericDict[U], Generic[U]):
            pass

        check_type({"x": 1}, Specialized)
        with pytest.raises(
            TypeCheckError, match="value of key 'x' of dict is not an instance of int"
        ):
            check_type({"x": "a"}, Specialized)

        check_type({"x": 1}, Respecialized[int])
        with pytest.raises(
            TypeCheckError, match="value of key 'x' of dict is not an instance of int"
        ):
            check_type({"x": "a"}, Respecialized[int])


class TestCollectionCheckStrategy:
    @pytest.mark.parametrize(
        "value, annotation",
        [
            ([1, "bad"], list[int]),
            ([1, "bad"], Sequence[int]),
            ((1, "bad"), Sequence[int]),
            ({"a": 1, "b": "bad"}, dict[str, int]),
            (deque([1, "bad"]), Deque[int]),
            (deque([1, "bad"]), deque[int]),
            (collections.Counter({"a": 1, "b": "bad"}), Counter[str]),
            (collections.Counter({"a": 1, "b": "bad"}), collections.Counter[str]),
        ],
    )
    def test_default_and_full_check(self, value, annotation):
        assert check_type(value, annotation) is value
        with pytest.raises(TypeCheckError):
            check_type(
                value,
                annotation,
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            )

    def test_global_strategy_and_explicit_override(self, monkeypatch):
        from typeguard import config

        monkeypatch.setattr(
            config, "collection_check_strategy", CollectionCheckStrategy.ALL_ITEMS
        )

        @typechecked
        def validate(values: list[int]) -> None:
            pass

        @typechecked(collection_check_strategy=CollectionCheckStrategy.FIRST_ITEM)
        def sample(values: list[int]) -> None:
            pass

        values = [1, "bad"]
        assert check_type(values, list[int]) is values
        sample(values)
        with pytest.raises(TypeCheckError, match="item 1"):
            validate(values)

    def test_default_does_not_visit_later_items(self):
        class FirstOnly(list):
            def __iter__(self):
                yield 1
                raise AssertionError("inspected more than the first item")

        check_type(FirstOnly([1, 2]), list[int])


class TestList:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, List[int]).match(
            "int is not a list"
        )

    def test_first_check_success(self):
        check_type(
            ["aa", "bb", 1],
            List[str],
            collection_check_strategy=CollectionCheckStrategy.FIRST_ITEM,
        )

    def test_first_check_empty(self):
        check_type([], List[str])

    def test_first_check_fail(self):
        pytest.raises(TypeCheckError, check_type, ["bb"], List[int]).match(
            "list is not an instance of int"
        )

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            [1, 2, "bb"],
            List[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("list is not an instance of int")


class TestKeysView:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, [1], KeysView[int]).match(
            "list is not a keys view"
        )

    def test_first_check_success(self):
        check_type({"aa": 1, "bb": 2}.keys(), KeysView[str])

    def test_first_check_empty(self):
        check_type({}.keys(), KeysView[str])

    def test_first_check_fail(self):
        pytest.raises(
            TypeCheckError, check_type, {"aa": 1}.keys(), KeysView[int]
        ).match("dict_keys is not an instance of int")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {1: None, 2: None, "cc": None}.keys(),
            KeysView[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("dict_keys is not an instance of int")


class TestValuesView:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, [1], ValuesView[int]).match(
            "list is not a values view"
        )

    def test_keys_view_is_not_a_values_view(self):
        pytest.raises(
            TypeCheckError, check_type, {"aa": 1}.keys(), ValuesView[str]
        ).match("dict_keys is not a values view")

    def test_first_check_success(self):
        check_type({"aa": 1, "bb": 2}.values(), ValuesView[int])

    def test_first_check_fail(self):
        pytest.raises(
            TypeCheckError, check_type, {"aa": 1}.values(), ValuesView[str]
        ).match("dict_values is not an instance of str")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {"aa": 1, "bb": 2, "cc": "x"}.values(),
            ValuesView[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("dict_values is not an instance of int")


class TestItemsView:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, [1], ItemsView[str, int]).match(
            "list is not an items view"
        )

    def test_first_check_success(self):
        check_type({"aa": 1, "bb": 2}.items(), ItemsView[str, int])

    def test_first_check_empty(self):
        check_type({}.items(), ItemsView[str, int])

    def test_bad_key_type(self):
        pytest.raises(
            TypeCheckError, check_type, {"aa": 1}.items(), ItemsView[int, int]
        ).match("dict_items is not an instance of int")

    def test_bad_value_type(self):
        pytest.raises(
            TypeCheckError, check_type, {"aa": 1}.items(), ItemsView[str, str]
        ).match("dict_items is not an instance of str")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {"aa": 1, "bb": "x"}.items(),
            ItemsView[str, int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("dict_items is not an instance of int")


class TestCollectionAndReversible:
    @pytest.mark.parametrize(
        ("annotation", "message"),
        [
            pytest.param(Collection, "collections.abc.Collection", id="collection"),
            pytest.param(Reversible, "collections.abc.Reversible", id="reversible"),
        ],
    )
    class TestEach:
        def test_bad_type(self, annotation, message):
            pytest.raises(TypeCheckError, check_type, 5, annotation[int]).match(
                f"int is not an instance of {message}"
            )

        @pytest.mark.parametrize(
            "value",
            [
                pytest.param([1, 2], id="list"),
                pytest.param((1, 2), id="tuple"),
                pytest.param({1: "a"}, id="dict"),
                pytest.param(range(3), id="range"),
            ],
        )
        def test_valid(self, annotation, message, value):
            check_type(value, annotation[int])

        def test_unparametrized(self, annotation, message):
            check_type([1, "a"], annotation)

        def test_empty(self, annotation, message):
            check_type([], annotation[int])

        def test_first_check_fail(self, annotation, message):
            pytest.raises(TypeCheckError, check_type, ["bb"], annotation[int]).match(
                "list is not an instance of int"
            )

        def test_full_check_fail(self, annotation, message):
            pytest.raises(
                TypeCheckError,
                check_type,
                [1, 2, "bb"],
                annotation[int],
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            ).match("list is not an instance of int")

    def test_set_is_not_reversible(self):
        pytest.raises(TypeCheckError, check_type, {1, 2}, Reversible[int]).match(
            "set is not an instance of collections.abc.Reversible"
        )

    def test_set_is_a_collection(self):
        check_type({1, 2}, Collection[int])


class TestIterable:
    @pytest.mark.parametrize("strategy", list(CollectionCheckStrategy))
    @pytest.mark.parametrize("forward", [False, True])
    def test_shared_iterator_not_consumed(self, strategy, forward) -> None:
        class Stream:
            def __init__(self):
                self.values = iter([1, 2, 3])

            def __iter__(self):
                if forward:
                    return (value for value in self.values)

                return self.values

        stream = Stream()
        check_type(stream, Iterable[int], collection_check_strategy=strategy)
        assert list(stream) == [1, 2, 3]

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Iterable[int]).match(
            "int is not an iterable"
        )

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param([1, 2], id="list"),
            pytest.param((1, 2), id="tuple"),
            pytest.param({1: "a"}, id="dict"),
            pytest.param(range(3), id="range"),
            pytest.param({1, 2}, id="set"),
        ],
    )
    def test_valid(self, value):
        check_type(value, Iterable[int])

    def test_unparametrized(self):
        check_type([1, "a"], Iterable)

    def test_empty(self):
        check_type([], Iterable[int])

    def test_first_check_fail(self):
        pytest.raises(TypeCheckError, check_type, ["bb"], Iterable[int]).match(
            "item 0 of list is not an instance of int"
        )

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            [1, "bb"],
            Iterable[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 1 of list is not an instance of int")

    def test_dict_keys_are_checked(self):
        pytest.raises(TypeCheckError, check_type, {"a": 1}, Iterable[int]).match(
            "item 0 of dict is not an instance of int"
        )

    def test_iterator_is_not_consumed(self):
        iterator = iter(["bb"])
        check_type(
            iterator,
            Iterable[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        )
        assert next(iterator) == "bb"

    def test_generator_is_not_consumed(self):
        generator = (item for item in ["bb"])
        check_type(
            generator,
            Iterable[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        )
        assert next(generator) == "bb"


@pytest.mark.parametrize(
    "deque_type",
    [
        pytest.param(Deque, id="typing.Deque"),
        pytest.param(deque, id="collections.deque"),
    ],
)
class TestParametrizedDeque:
    def test_bad_type(self, deque_type):
        pytest.raises(TypeCheckError, check_type, 5, deque_type[int]).match(
            "int is not a deque"
        )

    def test_list_is_not_a_deque(self, deque_type):
        pytest.raises(TypeCheckError, check_type, [1], deque_type[int]).match(
            "list is not a deque"
        )

    def test_first_check_success(self, deque_type):
        check_type(
            deque(["aa", "bb", 1]),
            deque_type[str],
            collection_check_strategy=CollectionCheckStrategy.FIRST_ITEM,
        )

    def test_first_check_empty(self, deque_type):
        check_type(deque(), deque_type[str])

    def test_first_check_only_the_first_item(self, deque_type):
        check_type(
            deque([1, "bb"]),
            deque_type[int],
            collection_check_strategy=CollectionCheckStrategy.FIRST_ITEM,
        )

    def test_first_check_fail(self, deque_type):
        pytest.raises(TypeCheckError, check_type, deque(["bb"]), deque_type[int]).match(
            "item 0 of collections.deque is not an instance of int"
        )

    def test_full_check_fail(self, deque_type):
        pytest.raises(
            TypeCheckError,
            check_type,
            deque([1, 2, "bb"]),
            deque_type[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 2 of collections.deque is not an instance of int")

    def test_full_check_fail_after_a_valid_first_item(self, deque_type):
        pytest.raises(
            TypeCheckError,
            check_type,
            deque([1, "bb"]),
            deque_type[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 1 of collections.deque is not an instance of int")


class TestSequence:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Sequence[int]).match(
            "int is not a sequence"
        )

    @pytest.mark.parametrize(
        "value",
        [pytest.param([1, "bb"], id="list"), pytest.param((1, "bb"), id="tuple")],
    )
    def test_first_check_success(self, value):
        check_type(
            value,
            Sequence[int],
            collection_check_strategy=CollectionCheckStrategy.FIRST_ITEM,
        )

    def test_first_check_empty(self):
        check_type([], Sequence[int])

    def test_first_check_fail(self):
        pytest.raises(TypeCheckError, check_type, ["bb"], Sequence[int]).match(
            "list is not an instance of int"
        )

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            [1, 2, "bb"],
            Sequence[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("list is not an instance of int")


class TestAbstractSet:
    @pytest.mark.parametrize("value", [frozenset({1}), {1: "value"}.keys()])
    @pytest.mark.parametrize("annotation", [AbstractSet[int], collections.abc.Set[int]])
    def test_immutable_set(self, value, annotation):
        check_type(value, annotation)

    def test_custom_type(self):
        class DummySet(AbstractSet[int]):
            def __contains__(self, x: object) -> bool:
                return x == 1

            def __len__(self) -> int:
                return 1

            def __iter__(self) -> Iterator[int]:
                yield 1

        check_type(DummySet(), AbstractSet[int])

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, AbstractSet[int]).match(
            "int is not a set"
        )

    def test_first_check_fail(self, sample_set):
        # Create a set which, when iterated, returns "bb" as the first item
        pytest.raises(TypeCheckError, check_type, sample_set, AbstractSet[int]).match(
            "set is not an instance of int"
        )

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {1, 2, "bb"},
            AbstractSet[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("set is not an instance of int")


class TestSet:
    @pytest.mark.parametrize("annotation", [set, Set, set[int], Set[int]])
    @pytest.mark.parametrize(
        "value", [frozenset(), frozenset({1}), {1: "value"}.keys()]
    )
    def test_non_set(self, value, annotation):
        with pytest.raises(TypeCheckError, match="is not a set"):
            check_type(value, annotation)

    @pytest.mark.parametrize("annotation", [set, Set, set[int], Set[int]])
    def test_subclass(self, annotation):
        class CustomSet(set):
            pass

        check_type(CustomSet({1}), annotation)

    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Set[int]).match("int is not a set")

    def test_valid(self):
        check_type({1, 2}, Set[int])

    def test_first_check_empty(self):
        check_type(set(), Set[int])

    def test_first_check_fail(self, sample_set: set):
        pytest.raises(TypeCheckError, check_type, sample_set, Set[int]).match(
            "set is not an instance of int"
        )

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {1, 2, "bb"},
            Set[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("set is not an instance of int")


class TestFrozenSet:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, FrozenSet[int]).match(
            "int is not a frozenset"
        )

    def test_valid(self):
        check_type(frozenset({1, 2}), FrozenSet[int])

    def test_first_check_empty(self):
        check_type(frozenset(), FrozenSet[int])

    def test_first_check_fail(self, sample_set: set):
        pytest.raises(
            TypeCheckError, check_type, frozenset(sample_set), FrozenSet[int]
        ).match("set is not an instance of int")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            frozenset({1, 2, "bb"}),
            FrozenSet[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("set is not an instance of int")

    def test_set_against_frozenset(self, sample_set: set):
        pytest.raises(TypeCheckError, check_type, sample_set, FrozenSet[int]).match(
            "set is not a frozenset"
        )


class TestDeque:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, Deque[int]).match(
            "int is not a deque"
        )

    def test_valid(self):
        check_type(collections.deque([1, 2]), Deque[int])

    def test_first_check_empty(self):
        check_type(collections.deque(), Deque[int])

    def test_first_check_fail(self):
        pytest.raises(
            TypeCheckError, check_type, collections.deque(["bb"]), Deque[int]
        ).match("item 0 of collections.deque is not an instance of int")

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            collections.deque([1, 2, "bb"]),
            Deque[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 2 of collections.deque is not an instance of int")

    def test_list_against_deque(self):
        pytest.raises(TypeCheckError, check_type, [1, 2], Deque[int]).match(
            "list is not a deque"
        )


class TestMutableSequence:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, MutableSequence[int]).match(
            "int is not a mutable sequence"
        )

    def test_valid(self):
        check_type([1, 2], MutableSequence[int])

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            [1, 2, "bb"],
            MutableSequence[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 2 of list is not an instance of int")

    def test_tuple_against_mutable_sequence(self):
        pytest.raises(TypeCheckError, check_type, (1, 2), MutableSequence[int]).match(
            "tuple is not a mutable sequence"
        )


class TestMutableSet:
    def test_bad_type(self):
        pytest.raises(TypeCheckError, check_type, 5, MutableSet[int]).match(
            "int is not a mutable set"
        )

    def test_valid(self):
        check_type({1, 2}, MutableSet[int])

    def test_full_check_fail(self):
        pytest.raises(
            TypeCheckError,
            check_type,
            {1, 2, "bb"},
            MutableSet[int],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("set is not an instance of int")

    def test_frozenset_against_mutable_set(self):
        pytest.raises(
            TypeCheckError, check_type, frozenset({1, 2}), MutableSet[int]
        ).match("frozenset is not a mutable set")


@pytest.mark.parametrize(
    "annotated_type",
    [
        pytest.param(Tuple, id="typing"),
        pytest.param(
            tuple,
            id="builtin",
        ),
    ],
)
class TestTuple:
    def test_bad_type(self, annotated_type: Any):
        pytest.raises(TypeCheckError, check_type, 5, annotated_type[int]).match(
            "int is not a tuple"
        )

    def test_first_check_empty(self, annotated_type: Any):
        check_type((), annotated_type[int, ...])

    def test_unparametrized_tuple(self, annotated_type: Any):
        check_type((5, "foo"), annotated_type)

    def test_unparametrized_tuple_fail(self, annotated_type: Any):
        pytest.raises(TypeCheckError, check_type, 5, annotated_type).match(
            "int is not a tuple"
        )

    def test_too_many_elements(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError, check_type, (1, "aa", 2), annotated_type[int, str]
        ).match(r"tuple has wrong number of elements \(expected 2, got 3 instead\)")

    def test_too_few_elements(self, annotated_type: Any):
        pytest.raises(TypeCheckError, check_type, (1,), annotated_type[int, str]).match(
            r"tuple has wrong number of elements \(expected 2, got 1 instead\)"
        )

    def test_bad_element(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError, check_type, (1, 2), annotated_type[int, str]
        ).match("tuple is not an instance of str")

    def test_ellipsis_bad_element(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError, check_type, ("blah",), annotated_type[int, ...]
        ).match("tuple is not an instance of int")

    def test_ellipsis_bad_element_full_check(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError,
            check_type,
            (1, 2, "blah"),
            annotated_type[int, ...],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("tuple is not an instance of int")

    def test_empty_tuple(self, annotated_type: Any):
        check_type((), annotated_type[()])

    def test_empty_tuple_fail(self, annotated_type: Any):
        pytest.raises(TypeCheckError, check_type, (1,), annotated_type[()]).match(
            "tuple is not an empty tuple"
        )

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param((1, 2.5), id="empty"),
            pytest.param((1, "a", "b", 2.5), id="nonempty"),
        ],
    )
    def test_unpacked_variadic(self, annotated_type: Any, value: tuple):
        check_type(
            value,
            annotated_type[int, Unpack[annotated_type[str, ...]], float],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        )

    def test_unpacked_variadic_too_few_elements(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError,
            check_type,
            (1,),
            annotated_type[int, Unpack[annotated_type[str, ...]], float],
        ).match(r"tuple has too few elements \(expected at least 2, got 1 instead\)")

    def test_unpacked_variadic_bad_element(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError,
            check_type,
            (1, "a", 2, 2.5),
            annotated_type[int, Unpack[annotated_type[str, ...]], float],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        ).match("item 2 of tuple is not an instance of str")

    def test_unpacked_variadic_bad_trailing_element(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError,
            check_type,
            (1, "a", "b"),
            annotated_type[int, Unpack[annotated_type[str, ...]], float],
        ).match("item 2 of tuple is neither float or int")

    def test_unpacked_fixed(self, annotated_type: Any):
        check_type((1, "a", 2), annotated_type[int, Unpack[annotated_type[str, int]]])

    def test_unpacked_fixed_wrong_number_of_elements(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError,
            check_type,
            (1, "a"),
            annotated_type[int, Unpack[annotated_type[str, int]]],
        ).match(r"tuple has wrong number of elements \(expected 3, got 2 instead\)")

    def test_unpacked_empty(self, annotated_type: Any):
        annotation = annotated_type[int, Unpack[annotated_type[()]]]
        check_type((1,), annotation)
        pytest.raises(TypeCheckError, check_type, (1, ()), annotation).match(
            r"tuple has wrong number of elements \(expected 1, got 2 instead\)"
        )

    def test_unpacked_annotated(self, annotated_type: Any):
        annotation = annotated_type[Unpack[Annotated[annotated_type[int, str], "meta"]]]
        check_type((1, "ok"), annotation)
        pytest.raises(TypeCheckError, check_type, ("bad", "ok"), annotation).match(
            "item 0 of tuple is not an instance of int"
        )

    def test_unpacked_type_alias(self, annotated_type: Any):
        Pair = TypeAliasType("Pair", annotated_type[int, str])
        check_type((1, "a"), annotated_type[Unpack[Pair]])
        pytest.raises(
            TypeCheckError, check_type, (1,), annotated_type[Unpack[Pair]]
        ).match(r"tuple has wrong number of elements \(expected 2, got 1 instead\)")

    def test_nested_unpack(self, annotated_type: Any):
        row = annotated_type[str, Unpack[annotated_type[int, ...]]]
        annotation = annotated_type[Unpack[row], bool]
        check_type(("a", True), annotation)
        check_type(("a", 1, 2, False), annotation)

    def test_nested_unpack_bad_element(self, annotated_type: Any):
        row = annotated_type[str, Unpack[annotated_type[int, ...]]]
        annotation = annotated_type[Unpack[row], bool]
        pytest.raises(TypeCheckError, check_type, ("a", "bad", True), annotation).match(
            "item 1 of tuple is not an instance of int"
        )

    def test_nested_unpack_generic_alias(self, annotated_type: Any) -> None:
        T = TypeVar("T")
        Row = TypeAliasType(
            "Row", annotated_type[str, Unpack[annotated_type[T, ...]]], type_params=(T,)
        )
        inner = annotated_type[Unpack[Row[int]]]
        annotation = annotated_type[Unpack[inner], bool]
        check_type(("a", True), annotation)
        check_type(("a", 1, 2, False), annotation)
        with pytest.raises(TypeCheckError, match="item 1 of tuple"):
            check_type(("a", "bad", True), annotation)
        with pytest.raises(TypeCheckError, match="item 2 of tuple"):
            check_type(
                ("a", 1, "bad", True),
                annotation,
                collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
            )

    def test_unpacked_typevartuple(self, annotated_type: Any):
        check_type((1, "a", 2.5), annotated_type[int, Unpack[Ts]])

    def test_unpacked_typevartuple_too_few_elements(self, annotated_type: Any):
        pytest.raises(
            TypeCheckError, check_type, (), annotated_type[int, Unpack[Ts]]
        ).match(r"tuple has too few elements \(expected at least 1, got 0 instead\)")

    @pytest.mark.skipif(
        sys.version_info < (3, 11), reason="Unpacking syntax requires Python 3.11+"
    )
    def test_unpacked_star_syntax(self, annotated_type: Any):
        name = annotated_type.__name__
        annotation = ForwardRef(f"{name}[int, *{name}[str, ...]]")
        check_type((1, "a", "b"), annotation)
        with pytest.raises(TypeCheckError, match="item 1 of tuple is not an instance"):
            check_type((1, 2), annotation)

        annotation = ForwardRef(f"{name}[int, *Ts]")
        check_type((1, "a", 2.5), annotation)
        with pytest.raises(TypeCheckError, match="item 0 of tuple is not an instance"):
            check_type(("a",), annotation)


class TestNamedTuple:
    @pytest.mark.parametrize("kind", ["mixin", "inherited"])
    def test_plain_tuple_subclass_inherited_annotations(self, kind):
        class Tagged:
            tag: str

        class WithMixin(tuple, Tagged):
            pass

        class AnnotatedTuple(tuple):
            note: str

        class InheritedTuple(AnnotatedTuple):
            pass

        annotation = WithMixin if kind == "mixin" else InheritedTuple
        value = annotation((1, 2))
        assert check_type(value, annotation) is value
        with pytest.raises(TypeCheckError, match="is not a named tuple of type"):
            check_type((1, 2), annotation)

    @pytest.mark.skipif(sys.version_info < (3, 14), reason="deferred annotations")
    def test_ignored_mixin_annotations_not_evaluated(self):
        if TYPE_CHECKING:
            # The regression requires an annotation unavailable at runtime.
            from decimal import Decimal  # noqa: TC004

        class Priced:
            price: Decimal

        class Record(NamedTuple):
            value: int

        class Item(Record, Priced):
            pass

        value = Item(1)
        assert check_type(value, Item) is value
        with pytest.raises(
            TypeCheckError, match="attribute 'value'.*is not an instance of int"
        ):
            check_type(Item("wrong"), Item)

    @pytest.mark.parametrize("annotation", [str, ClassVar[str]])
    @pytest.mark.parametrize("empty", [False, True])
    def test_inherited_nonfield_annotations(self, annotation, empty):
        class Mixin:
            tag: annotation

        class Record(NamedTuple):
            value: int

        class EmptyRecord(NamedTuple):
            pass

        base = EmptyRecord if empty else Record

        class ChildRecord(base, Mixin):
            pass

        value = ChildRecord() if empty else ChildRecord(1)
        assert check_type(value, ChildRecord) is value
        if not empty:
            with pytest.raises(
                TypeCheckError, match="attribute 'value'.*is not an instance of int"
            ):
                check_type(ChildRecord("wrong"), ChildRecord)

    @pytest.mark.parametrize("depth", [1, 2])
    def test_inherited_field_type(self, depth):
        class EmployeeChild(Employee):
            pass

        class EmployeeGrandchild(EmployeeChild):
            pass

        annotation = EmployeeChild if depth == 1 else EmployeeGrandchild
        value = annotation(2, 1)
        with pytest.raises(
            TypeCheckError, match="attribute 'name'.*is not an instance of str"
        ):
            check_type(value, annotation)

    def test_inherited_valid(self):
        class EmployeeChild(Employee):
            pass

        value = EmployeeChild("bob", 1)
        assert check_type(value, EmployeeChild) is value
        assert EmployeeChild.__annotations__ == {}

    def test_inherited_nominal_type(self):
        class EmployeeChild(Employee):
            pass

        with pytest.raises(TypeCheckError, match="is not a named tuple of type"):
            check_type(Employee("bob", 1), EmployeeChild)

    @pytest.mark.parametrize("depth", [1, 2])
    def test_reannotated_field_keeps_inherited_checks(self, depth):
        class EmployeeChild(Employee):
            id: str

        class EmployeeGrandchild(EmployeeChild):
            pass

        annotation = EmployeeChild if depth == 1 else EmployeeGrandchild
        with pytest.raises(
            TypeCheckError, match="attribute 'name'.*is not an instance of str"
        ):
            check_type(annotation(2, "employee-id"), annotation)

    def test_nearest_field_annotation_wins(self):
        class EmployeeChild(Employee):
            id: str

        class EmployeeGrandchild(EmployeeChild):
            pass

        value = EmployeeGrandchild("bob", "employee-id")
        assert check_type(value, EmployeeGrandchild) is value
        assert EmployeeChild.__annotations__ == {"id": str}
        assert EmployeeGrandchild.__annotations__ == {}
        with pytest.raises(
            TypeCheckError, match="attribute 'id'.*is not an instance of str"
        ):
            check_type(EmployeeGrandchild("bob", 1), EmployeeGrandchild)

    def test_empty_valid(self):
        class Empty(NamedTuple):
            pass

        value = Empty()
        assert check_type(value, Empty) is value

    @pytest.mark.parametrize("value", [(), (1,), Employee("bob", 1)])
    def test_empty_type_mismatch(self, value):
        class Empty(NamedTuple):
            pass

        with pytest.raises(TypeCheckError, match="is not a named tuple of type"):
            check_type(value, Empty)

    def test_valid(self):
        check_type(Employee("bob", 1), Employee)

    def test_type_mismatch(self):
        pytest.raises(TypeCheckError, check_type, ("bob", 1), Employee).match(
            r"tuple is not a named tuple of type tests.Employee"
        )

    def test_wrong_field_type(self):
        pytest.raises(TypeCheckError, check_type, Employee(2, 1), Employee).match(
            r"Employee is not an instance of str"
        )

    def test_generic_named_tuple(self):
        # typing.NamedTuple rejects Generic as a base on Python 3.10, but
        # typing_extensions.NamedTuple allows it on every supported version
        from typing_extensions import NamedTuple as GenericNamedTuple

        T = TypeVar("T")

        class GenericRecord(GenericNamedTuple, Generic[T]):
            x: T
            y: list[T]

        class Specialized(GenericRecord[int]):
            pass

        check_type(GenericRecord(1, [2]), GenericRecord[int])
        with pytest.raises(
            TypeCheckError,
            match="attribute 'x' of .*GenericRecord is not an instance of int",
        ):
            check_type(GenericRecord("a", [2]), GenericRecord[int])

        with pytest.raises(
            TypeCheckError,
            match="item 0 of attribute 'y' of .*GenericRecord is not an instance of int",
        ):
            check_type(GenericRecord(1, ["a"]), GenericRecord[int])

        check_type(Specialized(1, [2]), Specialized)
        with pytest.raises(
            TypeCheckError,
            match="attribute 'x' of .*Specialized is not an instance of int",
        ):
            check_type(Specialized("a", [2]), Specialized)


class TestUnion:
    @pytest.mark.parametrize(
        "value", [pytest.param(6, id="int"), pytest.param("aa", id="str")]
    )
    def test_valid(self, value):
        check_type(value, Union[str, int])

    def test_typing_type_fail(self):
        pytest.raises(TypeCheckError, check_type, 1, Union[str, Collection]).match(
            "int did not match any element in the union:\n"
            "  str: is not an instance of str\n"
            "  Collection: is not an instance of collections.abc.Collection"
        )

    @pytest.mark.parametrize(
        "annotation",
        [
            pytest.param(Union[str, int], id="pep484"),
            pytest.param(ForwardRef("str | int"), id="pep604"),
        ],
    )
    @pytest.mark.parametrize(
        "value", [pytest.param(6.5, id="float"), pytest.param(b"aa", id="bytes")]
    )
    def test_union_fail(self, annotation, value):
        qualname = qualified_name(value)
        pytest.raises(TypeCheckError, check_type, value, annotation).match(
            f"{qualname} did not match any element in the union:\n"
            f"  str: is not an instance of str\n"
            f"  int: is not an instance of int"
        )

    @pytest.mark.skipif(
        sys.implementation.name != "cpython",
        reason="Test relies on CPython's reference counting behavior",
    )
    def test_union_reference_leak(self):
        class Leak:
            def __del__(self):
                nonlocal leaked
                leaked = False

        def inner1():
            leak = Leak()  # noqa: F841
            check_type(b"asdf", Union[str, bytes])

        leaked = True
        inner1()
        assert not leaked

        def inner2():
            leak = Leak()  # noqa: F841
            check_type(b"asdf", Union[bytes, str])

        leaked = True
        inner2()
        assert not leaked

        def inner3():
            leak = Leak()  # noqa: F841
            with pytest.raises(TypeCheckError, match="any element in the union:"):
                check_type(1, Union[str, bytes])

        leaked = True
        inner3()
        assert not leaked

    @pytest.mark.skipif(
        sys.implementation.name != "cpython",
        reason="Test relies on CPython's reference counting behavior",
    )
    def test_uniontype_reference_leak(self):
        class Leak:
            def __del__(self):
                nonlocal leaked
                leaked = False

        def inner1():
            leak = Leak()  # noqa: F841
            check_type(b"asdf", str | bytes)

        leaked = True
        inner1()
        assert not leaked

        def inner2():
            leak = Leak()  # noqa: F841
            check_type(b"asdf", bytes | str)

        leaked = True
        inner2()
        assert not leaked

        def inner3():
            leak = Leak()  # noqa: F841
            with pytest.raises(TypeCheckError, match="any element in the union:"):
                check_type(1, Union[str, bytes])

        leaked = True
        inner3()
        assert not leaked

    def test_raw_uniontype_success(self):
        check_type(str | int, types.UnionType)

    def test_raw_uniontype_fail(self):
        if sys.version_info < (3, 14):
            expected_type = r"\w+\.UnionType"
        else:
            expected_type = "Union"

        with pytest.raises(
            TypeCheckError, match=f"class str is not an instance of {expected_type}$"
        ):
            check_type(str, types.UnionType)


class TestTypevar:
    def test_bound(self):
        check_type(Child(), TParent)

    def test_bound_fail(self):
        with pytest.raises(TypeCheckError, match="is not an instance of tests.Child"):
            check_type(Parent(), TChild)

    @pytest.mark.parametrize(
        "value", [pytest.param([6, 7], id="int"), pytest.param({"aa", "bb"}, id="str")]
    )
    def test_collection_constraints(self, value):
        check_type(value, TTypingConstrained)

    def test_collection_constraints_fail(self):
        pytest.raises(TypeCheckError, check_type, {1, 2}, TTypingConstrained).match(
            r"set does not match any of the constraints \(List\[int\], "
            r"AbstractSet\[str\]\)"
        )

    def test_constraints_fail(self):
        pytest.raises(TypeCheckError, check_type, 2.5, TIntStr).match(
            r"float does not match any of the constraints \(int, str\)"
        )


class TestNewType:
    def test_simple_valid(self):
        check_type(1, myint)

    def test_simple_bad_value(self):
        pytest.raises(TypeCheckError, check_type, "a", myint).match(
            r"str is not an instance of int"
        )

    def test_generic_valid(self):
        check_type([1], mylist)

    def test_generic_bad_value(self):
        pytest.raises(TypeCheckError, check_type, ["a"], mylist).match(
            r"item 0 of list is not an instance of int"
        )


class TestTypeAliasType:
    K = TypeVar("K")
    V = TypeVar("V")
    Boxed = TypeAliasType("Boxed", List[V], type_params=(V,))
    Swapped = TypeAliasType("Swapped", Dict[V, K], type_params=(K, V))
    Ts = TypeVarTuple("Ts")
    Variadic = TypeAliasType("Variadic", Tuple[Unpack[Ts]], type_params=(Ts,))

    def test_nested_unpack_without_resubscription(self) -> None:
        class TupleAlias(types.GenericAlias):
            def __getitem__(self, item):
                raise TypeError

        Row = TypeAliasType(
            "Row",
            TupleAlias(tuple, (str, Unpack[tuple[self.V, ...]])),
            type_params=(self.V,),
        )
        annotation = tuple[Unpack[Row[int]], bool]
        check_type(("a", True), annotation)
        check_type(("a", 1, False), annotation)
        with pytest.raises(TypeCheckError, match="item 1 of tuple"):
            check_type(("a", "bad", False), annotation)

    def test_parametrized_valid(self):
        check_type([1], self.Boxed[int])

    def test_parametrized_class_alias(self):
        check_type(list, type[self.Boxed[int]])
        with pytest.raises(TypeCheckError, match="is not a subclass of list"):
            check_type(dict, type[self.Boxed[int]])

    def test_nested_class_alias(self):
        Identity = TypeAliasType("Identity", self.V, type_params=(self.V,))
        check_type(bool, type[Identity[Identity[int]]])
        with pytest.raises(TypeCheckError, match="is not a subclass of int"):
            check_type(str, type[Identity[Identity[int]]])

    def test_nested_annotated_class_alias(self):
        Identity = TypeAliasType("Identity", self.V, type_params=(self.V,))
        alias = Identity[Annotated[Identity[Annotated[int, "inner"]], "outer"]]
        check_type(bool, type[alias])
        with pytest.raises(TypeCheckError):
            check_type(str, type[alias])
        with pytest.raises(TypeCheckError):
            check_type("bad", alias)

    def test_none_alias_argument(self):
        Identity = TypeAliasType("Identity", self.V, type_params=(self.V,))
        check_type(None, Identity[None])
        with pytest.raises(TypeCheckError):
            check_type(1, Identity[None])
        with pytest.raises(TypeCheckError, match="is not a subclass of NoneType"):
            check_type(int, type[Identity[None]])

    def test_parametrized_bad_value(self):
        pytest.raises(TypeCheckError, check_type, ["a"], self.Boxed[int]).match(
            r"item 0 of list is not an instance of int"
        )

    def test_parametrized_nested_bad_value(self):
        pytest.raises(
            TypeCheckError, check_type, {"k": ["a"]}, Dict[str, self.Boxed[int]]
        ).match(r"item 0 of value of key 'k' of dict is not an instance of int")

    def test_parametrized_param_order(self):
        check_type({"a": 1}, self.Swapped[int, str])
        pytest.raises(
            TypeCheckError, check_type, {1: "a"}, self.Swapped[int, str]
        ).match(r"key 1 of dict is not an instance of str")

    def test_parametrized_variadic(self):
        check_type((1, "a"), self.Variadic[int, str])
        pytest.raises(
            TypeCheckError, check_type, (1, 2), self.Variadic[int, str]
        ).match(r"item 1 of tuple is not an instance of str")

    def test_identity_alias_rejects_wrong_type(self):
        Identity = TypeAliasType("Identity", self.V, type_params=(self.V,))
        check_type(1, Identity[int])
        pytest.raises(TypeCheckError, check_type, "bad", Identity[int]).match(
            r"is not an instance of int"
        )

    def test_nested_alias_rejects_wrong_item(self):
        Outer = TypeAliasType("Outer", self.Boxed[self.V], type_params=(self.V,))
        check_type([1], Outer[int])
        pytest.raises(TypeCheckError, check_type, ["bad"], Outer[int]).match(
            r"item 0 of list is not an instance of int"
        )

    def test_paramspec_alias_accepts_matching_callable(self):
        P = ParamSpec("P")
        Fn = TypeAliasType("Fn", Callable[P, int], type_params=(P,))

        def good_fn(x: int) -> int:
            return x

        check_type(good_fn, Fn[[int]])

    def test_paramspec_alias_checks_callable_arity(self):
        P = ParamSpec("P")
        Fn = TypeAliasType("Fn", Callable[P, int], type_params=(P,))

        def extra(x: int, y: int) -> int:
            return x

        pytest.raises(TypeCheckError, check_type, extra, Fn[[int]]).match(
            "too many mandatory positional arguments"
        )

    def test_annotated_parametrized_alias_rejects_bad_item(self):
        check_type([1], Annotated[self.Boxed[int], "m"])
        pytest.raises(
            TypeCheckError, check_type, ["x"], Annotated[self.Boxed[int], "m"]
        ).match(r"item 0 of list is not an instance of int")

    def test_annotated_identity_and_nested_alias(self):
        Identity = TypeAliasType("Identity", self.V, type_params=(self.V,))
        Outer = TypeAliasType("Outer", self.Boxed[self.V], type_params=(self.V,))
        check_type(1, Annotated[Identity[int], "m"])
        pytest.raises(
            TypeCheckError, check_type, "bad", Annotated[Identity[int], "m"]
        ).match(r"is not an instance of int")
        check_type([1], Annotated[Outer[int], "m"])
        pytest.raises(
            TypeCheckError, check_type, ["bad"], Annotated[Outer[int], "m"]
        ).match(r"item 0 of list is not an instance of int")


class TestType:
    @pytest.mark.parametrize("annotation", [pytest.param(Type), pytest.param(type)])
    def test_unparametrized(self, annotation: Any):
        check_type(TestNewType, annotation)

    @pytest.mark.parametrize("annotation", [pytest.param(Type), pytest.param(type)])
    def test_unparametrized_fail(self, annotation: Any):
        pytest.raises(TypeCheckError, check_type, 1, annotation).match(
            "int is not a class"
        )

    @pytest.mark.parametrize(
        "value", [pytest.param(Parent, id="exact"), pytest.param(Child, id="subclass")]
    )
    def test_parametrized(self, value):
        check_type(value, Type[Parent])

    def test_parametrized_fail(self):
        pytest.raises(TypeCheckError, check_type, int, Type[str]).match(
            "class int is not a subclass of str"
        )

    def test_parametrized_value(self):
        check_type(list[str], type[list[str]])

    @pytest.mark.parametrize("annotation", [Type[None], type[None]])
    def test_none(self, annotation):
        check_type(type(None), annotation)

    @pytest.mark.parametrize("annotation", [Type[None], type[None]])
    def test_none_fail(self, annotation):
        pytest.raises(TypeCheckError, check_type, int, annotation).match(
            "class int is not a subclass of NoneType"
        )

    @pytest.mark.parametrize(
        "annotation",
        [
            pytest.param(Type[Annotated[Parent, "meta"]], id="Type"),
            pytest.param(type[Annotated[Parent, "meta"]], id="type"),
        ],
    )
    def test_annotated(self, annotation):
        check_type(Child, annotation)

    def test_annotated_fail(self):
        pytest.raises(
            TypeCheckError, check_type, int, type[Annotated[str, "meta"]]
        ).match("class int is not a subclass of str")

    def test_annotated_union(self):
        check_type(int, type[Annotated[Union[int, str], "meta"]])

    def test_annotated_forward_ref(self):
        annotation = type[Annotated["Parent", "meta"]]
        check_type(Child, annotation)
        with pytest.raises(TypeCheckError, match="is not a subclass of"):
            check_type(int, annotation)

    @pytest.mark.parametrize(
        "policy, contextmanager",
        [
            pytest.param(ForwardRefPolicy.ERROR, pytest.raises(NameError), id="error"),
            pytest.param(
                ForwardRefPolicy.WARN, pytest.warns(TypeHintWarning), id="warn"
            ),
            pytest.param(ForwardRefPolicy.IGNORE, nullcontext(), id="ignore"),
        ],
    )
    def test_forward_ref_policy(self, policy, contextmanager):
        with contextmanager:
            check_type(int, Type[ForwardRef("MissingClass")], forward_ref_policy=policy)

    def test_cyclic_forward_ref(self):
        Cyclic = Annotated["Cyclic", "meta"]
        check_type(int, type[Cyclic])

    @pytest.mark.parametrize("recursive_first", [True, False])
    def test_recursive_union_forward_ref(self, recursive_first):
        ref = Annotated["Recursive", "meta"]
        members = Union[ref, Parent] if recursive_first else Union[Parent, ref]
        Recursive = TypeAliasType("Recursive", members)
        check_type(Child, type[Recursive])
        with pytest.raises(TypeCheckError, match="is not a subclass of"):
            check_type(int, type[Recursive])

    def test_indirect_recursive_union(self):
        Left = TypeAliasType("Left", Union[Annotated["Right", "meta"], Parent])
        Right = TypeAliasType("Right", Union[Left, bytes])
        check_type(bytes, type[Right])
        check_type(Child, type[Left])
        with pytest.raises(TypeCheckError, match="is not a subclass of"):
            check_type(str, type[Left])

    def test_recursive_union_without_alias(self):
        Recursive = Union[ForwardRef("Recursive"), Parent]
        check_type(Child, type[Recursive])
        with pytest.raises(TypeCheckError, match="is not a subclass of"):
            check_type(int, type[Recursive])

    @pytest.mark.parametrize(
        "annotation",
        [
            pytest.param(type[NewType("UserId", int)], id="plain"),
            pytest.param(type[NewType("Nested", NewType("UserId", int))], id="nested"),
            pytest.param(type[Union[str, NewType("UserId", int)]], id="union"),
            pytest.param(type[Annotated[NewType("UserId", int), "m"]], id="outer"),
            pytest.param(type[NewType("UserId", Annotated[int, "m"])], id="inner"),
        ],
    )
    def test_newtype(self, annotation):
        check_type(int, annotation)
        pytest.raises(TypeCheckError, check_type, bytes, annotation)

    @pytest.mark.parametrize(
        "alias_value",
        [
            pytest.param(Parent, id="plain"),
            pytest.param(Annotated[Parent, "inner"], id="annotated"),
        ],
    )
    def test_annotated_type_alias(self, typing_provider, alias_value):
        if not hasattr(typing_provider, "TypeAliasType"):
            pytest.skip("TypeAliasType is unavailable")

        alias = typing_provider.TypeAliasType("Alias", alias_value)
        for annotation in (type[alias], type[Annotated[alias, "outer"]]):
            check_type(Child, annotation)
            with pytest.raises(TypeCheckError, match="is not a subclass of"):
                check_type(int, annotation)

    @pytest.mark.parametrize(
        "value", [pytest.param(str, id="str"), pytest.param(int, id="int")]
    )
    @pytest.mark.parametrize(
        "annotation", [Type[Union[str, int, list]], type[str | int | list]]
    )
    def test_union(self, value, annotation):
        check_type(value, annotation)

    @pytest.mark.parametrize("annotation", [type[str | Any], type[Any | str]])
    def test_uniontype_any(self, annotation):
        check_type(list, annotation)

    def test_union_any(self):
        check_type(list, Type[Union[str, int, Any]])

    def test_any(self):
        check_type(list, Type[Any])

    @pytest.mark.parametrize(
        "annotation", [Type[Union[str, int, list]], type[str | int | list]]
    )
    def test_union_fail(self, annotation):
        pytest.raises(TypeCheckError, check_type, dict, annotation).match(
            "class dict did not match any element in the union:\n"
            "  str: is not a subclass of str\n"
            "  int: is not a subclass of int\n"
            "  list: is not a subclass of list"
        )

    def test_union_typevar(self):
        T = TypeVar("T", bound=Parent)
        check_type(Child, Type[T])

    @pytest.mark.parametrize("check_against", [type, Type[Any]])
    def test_generic_aliase(self, check_against):
        check_type(dict[str, str], check_against)
        check_type(Dict, check_against)
        check_type(Dict[str, str], check_against)


class TestIO:
    @pytest.mark.parametrize("factory", [NamedTemporaryFile, TemporaryFile])
    @pytest.mark.parametrize(
        "mode, annotation",
        [
            ("w+", IO),
            ("w+", IO[str]),
            ("w+", TextIO),
            ("w+b", IO),
            ("w+b", IO[bytes]),
            ("w+b", BinaryIO),
        ],
    )
    def test_tempfile_valid(self, factory, mode, annotation):
        with factory(mode) as f:
            check_type(f, annotation)

    @pytest.mark.parametrize("max_size", [0, 1], ids=["in_memory", "rolled_over"])
    @pytest.mark.parametrize(
        "mode, annotation",
        [
            ("w+", IO),
            ("w+", IO[str]),
            ("w+", TextIO),
            ("w+b", IO),
            ("w+b", IO[bytes]),
            ("w+b", BinaryIO),
        ],
    )
    def test_spooled_tempfile_valid(self, max_size, mode, annotation):
        with SpooledTemporaryFile(max_size=max_size, mode=mode) as f:
            f.write(b"ab" if "b" in mode else "ab")
            check_type(f, annotation)

    @pytest.mark.parametrize("factory", [NamedTemporaryFile, SpooledTemporaryFile])
    def test_tempfile_fail(self, factory):
        with factory(mode="w+") as f:
            pytest.raises(TypeCheckError, check_type, f, IO[bytes]).match(
                "is not a binary I/O object"
            )

    @pytest.mark.parametrize(
        "annotation",
        [
            pytest.param(BinaryIO, id="direct"),
            pytest.param(IO[bytes], id="parametrized"),
        ],
    )
    def test_binary_valid(self, annotation):
        check_type(BytesIO(), annotation)

    @pytest.mark.parametrize(
        "annotation",
        [
            pytest.param(BinaryIO, id="direct"),
            pytest.param(IO[bytes], id="parametrized"),
        ],
    )
    def test_binary_fail(self, annotation):
        pytest.raises(TypeCheckError, check_type, StringIO(), annotation).match(
            "_io.StringIO is not a binary I/O object"
        )

    def test_binary_real_file(self, tmp_path: Path):
        with tmp_path.joinpath("testfile").open("wb") as f:
            check_type(f, BinaryIO)

    @pytest.mark.parametrize(
        "annotation",
        [pytest.param(TextIO, id="direct"), pytest.param(IO[str], id="parametrized")],
    )
    def test_text_valid(self, annotation):
        check_type(StringIO(), annotation)

    @pytest.mark.parametrize(
        "annotation",
        [pytest.param(TextIO, id="direct"), pytest.param(IO[str], id="parametrized")],
    )
    def test_text_fail(self, annotation):
        pytest.raises(TypeCheckError, check_type, BytesIO(), annotation).match(
            "_io.BytesIO is not a text based I/O object"
        )

    def test_text_real_file(self, tmp_path: Path):
        with tmp_path.joinpath("testfile").open("w") as f:
            check_type(f, TextIO)


class TestIntersectingProtocol:
    SIT_co = TypeVar("SIT_co", covariant=True)

    class SizedIterable(
        Sized,
        Iterable[SIT_co],
        Protocol[SIT_co],
    ): ...

    @pytest.mark.parametrize(
        "subject, predicate_type",
        (
            pytest.param(
                (),
                SizedIterable,
                id="empty_tuple_unspecialized",
            ),
            pytest.param(
                range(2),
                SizedIterable,
                id="range",
            ),
            pytest.param(
                (),
                SizedIterable[int],
                id="empty_tuple_int_specialized",
            ),
            pytest.param(
                (1, 2, 3),
                SizedIterable[int],
                id="tuple_int_specialized",
            ),
            pytest.param(
                ("1", "2", "3"),
                SizedIterable[str],
                id="tuple_str_specialized",
            ),
        ),
    )
    def test_valid_member_passes(self, subject: object, predicate_type: type) -> None:
        for _ in range(2):  # Makes sure that the cache is also exercised
            check_type(subject, predicate_type)

    xfail_nested_protocol_checks = pytest.mark.xfail(
        reason="false negative due to missing support for nested protocol checks",
    )

    @pytest.mark.parametrize(
        "subject, predicate_type",
        (
            pytest.param(
                (1 for _ in ()),
                SizedIterable,
                id="generator",
            ),
            pytest.param(
                range(2),
                SizedIterable[str],
                marks=xfail_nested_protocol_checks,
                id="range_str_specialized",
            ),
            pytest.param(
                (1, 2, 3),
                SizedIterable[str],
                marks=xfail_nested_protocol_checks,
                id="int_tuple_str_specialized",
            ),
            pytest.param(
                ("1", "2", "3"),
                SizedIterable[int],
                marks=xfail_nested_protocol_checks,
                id="str_tuple_int_specialized",
            ),
        ),
    )
    def test_raises_for_non_member(self, subject: object, predicate_type: type) -> None:
        with pytest.raises(TypeCheckError):
            check_type(subject, predicate_type)


class TestIOClass:
    def test_generic_subclass(self) -> None:
        T = TypeVar("T")

        class Stream(StringIO, Generic[T]):
            pass

        check_type(Stream[int], type[TextIO])
        with pytest.raises(TypeCheckError, match="not a binary I/O class"):
            check_type(Stream[int], type[IO[bytes]])

    @pytest.mark.parametrize("alias", [Literal[1], Union[int, str]])
    def test_non_class_alias(self, alias: Any) -> None:
        with pytest.raises(TypeCheckError):
            check_type(alias, type[IO])

    def test_explicit_subclass(self) -> None:
        class Stream(TextIO):
            pass

        check_type(Stream, type[TextIO])
        check_type(Stream, type[IO])

    @pytest.mark.parametrize("mode", ["w+", "w+b"])
    def test_spooled_subclass(self, mode: str) -> None:
        class Stream(SpooledTemporaryFile):
            pass

        check_type(Stream, type[TextIO])
        check_type(Stream, type[BinaryIO])
        expected, other = (BinaryIO, TextIO) if "b" in mode else (TextIO, BinaryIO)
        with Stream(mode=mode) as stream:
            for rolled_over in (False, True):
                if rolled_over:
                    stream.rollover()

                check_type(stream, expected)
                with pytest.raises(TypeCheckError):
                    check_type(stream, other)

    @pytest.mark.parametrize(
        "cls, annotation",
        [
            pytest.param(StringIO, Type[IO], id="io"),
            pytest.param(StringIO, Type[IO[str]], id="io_str"),
            pytest.param(StringIO, Type[TextIO], id="textio"),
            pytest.param(BytesIO, Type[IO[bytes]], id="io_bytes"),
            pytest.param(BytesIO, Type[BinaryIO], id="binaryio"),
            pytest.param(SpooledTemporaryFile, Type[TextIO], id="spooled_text"),
            pytest.param(SpooledTemporaryFile, Type[BinaryIO], id="spooled_binary"),
        ],
    )
    def test_match(self, cls: type, annotation: Any) -> None:
        check_type(cls, annotation)

    @pytest.mark.parametrize(
        "cls, annotation, message",
        [
            pytest.param(int, Type[IO], "is not an I/O class", id="io"),
            pytest.param(
                BytesIO, Type[TextIO], "is not a text based I/O class", id="textio"
            ),
            pytest.param(
                StringIO, Type[IO[bytes]], "is not a binary I/O class", id="io_bytes"
            ),
        ],
    )
    def test_mismatch(self, cls: type, annotation: Any, message: str) -> None:
        with pytest.raises(TypeCheckError, match=message):
            check_type(cls, annotation)


# Names that deferred protocol annotations resolve to, as in a module written with
# "from typing import Any as Wildcard"
Wildcard = Any


class NotTyping:
    Any = int


class _LookupMeta(type):
    lookups = 0

    @property
    def Any(cls) -> object:
        _LookupMeta.lookups += 1
        return Any


class LookupSpy(metaclass=_LookupMeta):
    pass


class TestProtocol:
    @pytest.mark.parametrize(
        "subject",
        [
            pytest.param(lambda value: None, id="function"),
            pytest.param(partial(lambda x, value: None, 1), id="partial"),
        ],
    )
    def test_callback_protocol(self, typing_provider: Any, subject: Any) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: int) -> None:
                pass

        check_type(subject, Callback)

    @pytest.mark.parametrize(
        "subject, message",
        [
            pytest.param(
                lambda: None, "has too few positional arguments", id="too_few"
            ),
            pytest.param(
                lambda value, other: None,
                "has too many mandatory positional arguments",
                id="too_many",
            ),
            pytest.param(
                partial(lambda value, other, third: None, 1),
                "has a positional argument \\(other\\) that should be named 'value'",
                id="partial",
            ),
        ],
    )
    def test_callback_protocol_fail(
        self, typing_provider: Any, subject: Any, message: str
    ) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: int) -> None:
                pass

        with pytest.raises(TypeCheckError, match=message):
            check_type(subject, Callback)

    def test_callback_protocol_class(self, typing_provider: Any) -> None:
        class Factory(typing_provider.Protocol):
            def __call__(self, value: int) -> object:
                pass

        class Good:
            def __init__(self, value: int):
                pass

        class Bad:
            def __init__(self, value: int, other: int):
                pass

        check_type(Good, Factory)
        with pytest.raises(
            TypeCheckError, match="has too many mandatory positional arguments"
        ):
            check_type(Bad, Factory)

    def test_callback_protocol_builtin(self, typing_provider: Any) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: int, /) -> object:
                pass

        # PyPy exposes the positional-only parameter of int().
        check_type(int, Callback)
        check_type(abs, Callback)

    @pytest.mark.skipif(sys.version_info < (3, 14), reason="deferred annotations")
    def test_callback_protocol_deferred_annotations(self, typing_provider: Any) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: MissingType) -> None:  # noqa: F821
                pass

        def correct(value: OtherMissingType) -> None:  # noqa: F821
            pass

        def incorrect() -> OtherMissingType:  # noqa: F821
            pass

        check_type(correct, Callback)
        with pytest.raises(TypeCheckError, match="too few positional"):
            check_type(incorrect, Callback)

    def test_callback_protocol_descriptor(self, typing_provider: Any) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: int) -> object:
                pass

        class Handler:
            @staticmethod
            def __call__(value: int) -> int:
                return value

        check_type(Handler, type[Callback])
        check_type(Handler(), Callback)
        with pytest.raises(TypeCheckError, match="too few positional"):
            check_type(Handler, Callback)

    def test_callback_protocol_class_and_instance(self, typing_provider: Any) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: int) -> object:
                pass

        class Factory:
            def __init__(self, value: int):
                pass

            def __call__(self, value: int, other: int) -> None:
                pass

        class Handler:
            def __call__(self, value: int) -> None:
                pass

        class Derived(Handler):
            pass

        check_type(Factory, Callback)
        with pytest.raises(TypeCheckError, match="too many mandatory"):
            check_type(Factory(1), Callback)
        with pytest.raises(TypeCheckError, match="too many mandatory"):
            check_type(Factory, type[Callback])

        check_type(Derived(), Callback)
        check_type(Derived, type[Callback])
        with pytest.raises(TypeCheckError, match="too few positional"):
            check_type(Derived, Callback)

    def test_callback_protocol_requires_callable_instances(
        self, typing_provider: Any
    ) -> None:
        class Callback(typing_provider.Protocol):
            def __call__(self, value: int) -> object:
                pass

        class ConstructorOnly:
            def __init__(self, value: int):
                self.__call__ = lambda value: value

        check_type(ConstructorOnly, Callback)
        with pytest.raises(TypeCheckError, match="no method named '__call__'"):
            check_type(ConstructorOnly, type[Callback])
        with pytest.raises(TypeCheckError, match="not a callable"):
            check_type(ConstructorOnly(1), Callback)

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    @pytest.mark.parametrize("default", [False, True], ids=["required", "defaulted"])
    def test_keyword_only_as_standard(
        self, typing_provider: Any, instantiate: bool, default: bool
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            def meth(self, *, value: int) -> int:
                pass

        class Foo:
            if default:

                def meth(self, value: int = 0) -> int:
                    return value

            else:

                def meth(self, value: int) -> int:
                    return value

        @typechecked
        def consume(subject: MyProtocol) -> int:
            return subject.meth(value=7)

        assert Foo().meth(value=7) == 7
        assert consume(Foo()) == 7
        if instantiate:
            check_type(Foo(), MyProtocol)
        else:
            check_type(Foo, type[MyProtocol])

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    def test_keyword_only_as_standard_class_and_static(
        self, typing_provider: Any, instantiate: bool
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            @staticmethod
            def static_meth(*, value: int) -> int:
                pass

            @classmethod
            def class_meth(cls, *, value: int) -> int:
                pass

        class Foo:
            @staticmethod
            def static_meth(value: int) -> int:
                return value

            @classmethod
            def class_meth(cls, value: int = 0) -> int:
                return value

        assert Foo.static_meth(value=7) == Foo.class_meth(value=7) == 7
        if instantiate:
            check_type(Foo(), MyProtocol)
        else:
            check_type(Foo, type[MyProtocol])

    @pytest.mark.parametrize(
        "protocol_method, subject_method, compatible",
        [
            pytest.param(
                lambda self, x: None,
                lambda self, *args: None,
                False,
                id="varargs-without-keyword-support",
            ),
            pytest.param(
                lambda self, x, /: None,
                lambda self, *args: None,
                True,
                id="varargs-with-positional-only-protocol",
            ),
            pytest.param(
                lambda self, x, y: None,
                lambda self, *args, x=0: None,
                False,
                id="varargs-must-cover-all-keywords",
            ),
            pytest.param(
                lambda self, x: None,
                lambda self, *args, x=0: None,
                True,
                id="varargs-with-named-alternative",
            ),
            pytest.param(
                lambda self, x=1: None,
                lambda self, x: None,
                False,
                id="optional-positional-becomes-required",
            ),
            pytest.param(
                lambda self, x, /, **kwargs: None,
                lambda self, x, **kwargs: None,
                False,
                id="positional-only-keyword-collision",
            ),
            pytest.param(
                lambda self, x: None,
                lambda self, y, *args: None,
                False,
                id="varargs-cannot-receive-x-by-name",
            ),
            pytest.param(
                lambda self, x: None,
                lambda self, x, *args: None,
                True,
                id="varargs-preserve-the-keyword",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, *, value: None,
                True,
                id="keyword-only",
            ),
            pytest.param(
                lambda self, *, value=0: None,
                lambda self, *, value: None,
                False,
                id="optional-to-required-keyword-only",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, value=0, /, **kwargs: None,
                True,
                id="optional-positional-only-with-kwargs",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, value, /, **kwargs: None,
                False,
                id="required-positional-only-with-kwargs",
            ),
            pytest.param(
                lambda self, x=0, *, value: None,
                lambda self, x=0, value=0: None,
                True,
                id="mixed-optional",
            ),
            pytest.param(
                lambda self, x, *, value: None,
                lambda self, x, value, *args, **kwargs: None,
                True,
                id="mixed-with-variadics",
            ),
            pytest.param(
                lambda self, *args, value: None,
                lambda self, *args, value: None,
                True,
                id="both-varargs",
            ),
            pytest.param(
                lambda self, *args, value: None,
                lambda self, *args, **kwargs: None,
                True,
                id="both-variadics",
            ),
            pytest.param(
                lambda self, **kwargs: None,
                lambda self, *, extra, **kwargs: None,
                False,
                id="extra-required-keyword-without-conversion",
            ),
            pytest.param(
                lambda self, **kwargs: None,
                lambda self, *, extra=0, **kwargs: None,
                True,
                id="extra-optional-keyword-without-conversion",
            ),
            pytest.param(
                lambda self, *, value, **kwargs: None,
                lambda self, *, value, extra, **kwargs: None,
                False,
                id="extra-required-keyword-without-standard",
            ),
            pytest.param(
                lambda self, *, value, **kwargs: None,
                lambda self, value, *, extra, **kwargs: None,
                False,
                id="extra-required-keyword-with-kwargs",
            ),
            pytest.param(
                lambda self, *, value, **kwargs: None,
                lambda self, value, *, extra=0, **kwargs: None,
                True,
                id="extra-optional-keyword-with-kwargs",
            ),
            pytest.param(
                lambda self, *, value=0: None,
                lambda self, value=0: None,
                True,
                id="optional",
            ),
            pytest.param(
                lambda self, *, value=0: None,
                lambda self, value: None,
                False,
                id="optional-to-required",
            ),
            pytest.param(
                lambda self, *, value=0: None,
                lambda self, value, **kwargs: None,
                False,
                id="optional-to-required-with-kwargs",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, value, /: None,
                False,
                id="positional-only",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, extra, value: None,
                False,
                id="extra-required",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, extra, value, *args: None,
                False,
                id="extra-required-with-varargs",
            ),
            pytest.param(
                lambda self, x, *, value: None,
                lambda self, x, value: None,
                True,
                id="mixed",
            ),
            pytest.param(
                lambda self, x, *, value: None,
                lambda self, value, x: None,
                False,
                id="mixed-wrong-order",
            ),
            pytest.param(
                lambda self, x, /, *, value: None,
                lambda self, value, x=0: None,
                False,
                id="mixed-positional-keyword-collision",
            ),
            pytest.param(
                lambda self, x, /, *, value, **kwargs: None,
                lambda self, x, value, **kwargs: None,
                False,
                id="positional-only-name-in-kwargs",
            ),
            pytest.param(
                lambda self, x=0, *, value: None,
                lambda self, x, value: None,
                False,
                id="mixed-optional-to-required",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, value, *args: None,
                True,
                id="subject-varargs",
            ),
            pytest.param(
                lambda self, *args, value: None,
                lambda self, value, *args: None,
                False,
                id="protocol-varargs-collision",
            ),
            pytest.param(
                lambda self, *args, value: None,
                lambda self, value=0, *args, **kwargs: None,
                False,
                id="protocol-varargs-collision-with-kwargs",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, **kwargs: None,
                True,
                id="subject-kwargs",
            ),
            pytest.param(
                lambda self, *, value, **kwargs: None,
                lambda self, value, **kwargs: None,
                True,
                id="both-kwargs",
            ),
            pytest.param(
                lambda self, *, value: None,
                lambda self, value, **kwargs: None,
                True,
                id="subject-standard-and-kwargs",
            ),
            pytest.param(
                lambda self, x, *, value: None,
                lambda self, value, *args, **kwargs: None,
                False,
                id="mixed-collision-with-variadics",
            ),
        ],
    )
    def test_keyword_only_as_standard_compatibility(
        self,
        typing_provider: Any,
        protocol_method: Callable[..., None],
        subject_method: Callable[..., None],
        compatible: bool,
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            meth = protocol_method

        class Foo:
            meth = subject_method

        with nullcontext() if compatible else pytest.raises(TypeCheckError):
            check_type(Foo(), MyProtocol)

    @pytest.mark.parametrize(
        "instantiate",
        [pytest.param(True, id="instance"), pytest.param(False, id="class")],
    )
    def test_success(self, typing_provider: Any, instantiate: bool) -> None:  # noqa: C901
        class MyProtocol(Protocol):
            member: int

            def noargs(self) -> None:
                pass

            def posonlyargs(self, a: int, b: str, /) -> None:
                pass

            def posargs(self, a: int, b: str, c: float = 2.0) -> None:
                pass

            def varargs(self, *args: Any) -> None:
                pass

            def varkwargs(self, **kwargs: Any) -> None:
                pass

            def varbothargs(self, *args: Any, **kwargs: Any) -> None:
                pass

            @staticmethod
            def my_static_method(x: int, y: str) -> None:
                pass

            @classmethod
            def my_class_method(cls, x: int, y: str) -> None:
                pass

        class Foo:
            member = 1

            def noargs(self, x: int = 1) -> None:
                pass

            def posonlyargs(self, a: int, b: str, c: float = 2.0, /) -> None:
                pass

            def posargs(self, *args: Any, **kwargs: Any) -> None:
                pass

            def varargs(self, *args: Any, kwarg: str = "foo") -> None:
                pass

            def varkwargs(self, **kwargs: Any) -> None:
                pass

            def varbothargs(self, *args: Any, **kwargs: Any) -> None:
                pass

            # These were intentionally reversed, as this is OK for mypy
            @classmethod
            def my_static_method(cls, x: int, y: str) -> None:
                pass

            @staticmethod
            def my_class_method(x: int, y: str) -> None:
                pass

        if instantiate:
            check_type(Foo(), MyProtocol)
        else:
            check_type(Foo, type[MyProtocol])

    @pytest.mark.parametrize(
        "instantiate",
        [pytest.param(True, id="instance"), pytest.param(False, id="class")],
    )
    @pytest.mark.parametrize("subject_class", [object, str, Parent])
    def test_empty_protocol(self, instantiate: bool, subject_class: type[Any]):
        class EmptyProtocol(Protocol):
            pass

        if instantiate:
            check_type(subject_class(), EmptyProtocol)
        else:
            check_type(subject_class, type[EmptyProtocol])

    @pytest.mark.parametrize("has_member", [True, False])
    def test_member_checks(self, has_member: bool) -> None:
        class MyProtocol(Protocol):
            member: int

        class Foo:
            def __init__(self, member: int):
                if member:
                    self.member = member

        if has_member:
            check_type(Foo(1), MyProtocol)
        else:
            pytest.raises(TypeCheckError, check_type, Foo(0), MyProtocol).match(
                f"^{qualified_name(Foo)} is not compatible with the "
                f"{MyProtocol.__qualname__} protocol because it has no attribute named "
                f"'member'"
            )

    def test_class_against_protocol_ignores_instance_attributes(self) -> None:
        # Checking a class (not an instance) against type[Protocol] must not
        # flag instance attributes as missing; only ClassVar members are
        # required on the class itself. See issue #499.
        class MyProtocol(Protocol):
            foo: str

        class Foo:
            def __init__(self) -> None:
                self.foo = "bar"

        check_type(Foo, type[MyProtocol])

    def test_class_against_protocol_requires_classvar(self) -> None:
        class MyProtocol(Protocol):
            bar: ClassVar[int]

        class Missing:
            pass

        pytest.raises(TypeCheckError, check_type, Missing, type[MyProtocol]).match(
            f"is not compatible with the {MyProtocol.__qualname__} protocol "
            f"because it has no attribute named 'bar'"
        )

        class Present:
            bar = 3

        check_type(Present, type[MyProtocol])

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    def test_classvar_value_valid(
        self, typing_provider: Any, instantiate: bool
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            bar: typing_provider.ClassVar[int]

        class Present:
            bar = 3

        subject = Present() if instantiate else Present
        annotation = MyProtocol if instantiate else type[MyProtocol]
        assert check_type(subject, annotation) is subject

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    @pytest.mark.parametrize("value", ["wrong", None])
    def test_classvar_value_invalid(
        self, typing_provider: Any, instantiate: bool, value: Any
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            bar: typing_provider.ClassVar[int]

        class Present:
            bar = value

        subject = Present() if instantiate else Present
        annotation = MyProtocol if instantiate else type[MyProtocol]
        with pytest.raises(
            TypeCheckError,
            match="because its 'bar' attribute is not an instance of int",
        ):
            check_type(subject, annotation)

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    def test_classvar_value_missing(
        self, typing_provider: Any, instantiate: bool
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            bar: typing_provider.ClassVar[int]

        class Missing:
            pass

        subject = Missing() if instantiate else Missing
        annotation = MyProtocol if instantiate else type[MyProtocol]
        with pytest.raises(TypeCheckError, match="has no attribute named 'bar'"):
            check_type(subject, annotation)

    @pytest.mark.parametrize(
        "member_annotation, member_kind",
        [
            pytest.param(Self, "instance", id="self"),
            pytest.param(type[Self], "class", id="type-self"),
            pytest.param(Self | None, "instance", id="optional-self"),
            pytest.param(Self | None, "none", id="optional-none"),
            pytest.param(list[Self], "list", id="list-self"),
            pytest.param(int, "int", id="int"),
        ],
    )
    @pytest.mark.parametrize(
        "context", ["instance", "class", "method-instance", "method-class"]
    )
    @pytest.mark.parametrize("valid", [True, False], ids=["valid", "invalid"])
    def test_classvar_context(
        self,
        typing_provider: Any,
        member_annotation: Any,
        member_kind: str,
        context: str,
        valid: bool,
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            bar: typing_provider.ClassVar[member_annotation]

        class Present:
            pass

        values = {
            "instance": Present(),
            "class": Present,
            "none": None,
            "list": [Present()],
            "int": 3,
        }
        # Keep the container valid so list[Self] must check its element.
        if valid:
            Present.bar = values[member_kind]
        else:
            Present.bar = ["wrong"] if member_kind == "list" else "wrong"

        with (
            nullcontext()
            if valid
            else pytest.raises(TypeCheckError, match="because its 'bar' attribute")
        ):
            if context == "instance":
                subject = Present()
                assert check_type(subject, MyProtocol) is subject
            elif context == "class":
                assert check_type(Present, type[MyProtocol]) is Present
            else:

                class Consumer:
                    @typechecked
                    def consume(self, item: MyProtocol, other: Self) -> Self:
                        # Keep the local protocol in the function's closure.
                        assert MyProtocol
                        return other

                    @typechecked
                    def consume_class(
                        self, item: type[MyProtocol], other: Self
                    ) -> Self:
                        assert MyProtocol
                        return other

                consumer = Consumer()
                # The later Self argument and return must retain Consumer's context.
                if context == "method-instance":
                    assert consumer.consume(Present(), consumer) is consumer
                else:
                    assert consumer.consume_class(Present, consumer) is consumer

    @pytest.mark.parametrize(
        "nested", [False, True], ids=["one-boundary", "two-boundaries"]
    )
    @pytest.mark.parametrize(
        "context", ["instance", "class", "method-instance", "method-class"]
    )
    @pytest.mark.parametrize("inner_value", ["node", "none", "registry", "wrong"])
    def test_classvar_nested_protocol_self(
        self, typing_provider: Any, nested: bool, context: str, inner_value: str
    ) -> None:
        class Link(typing_provider.Protocol):
            next: Self | None

        class Node:
            next: Any

        class BranchProtocol(typing_provider.Protocol):
            link: Link

        class Branch:
            link = Node()

        root_annotation = BranchProtocol if nested else Link

        class RegistryProtocol(typing_provider.Protocol):
            root: typing_provider.ClassVar[root_annotation]
            z_owner: typing_provider.ClassVar[type[Self]]

        class Registry:
            root = Branch() if nested else Branch.link

        Registry.z_owner = Registry
        Branch.link.next = {
            "node": Node(),
            "none": None,
            # The outer implementation must not satisfy the inner protocol's Self.
            "registry": Registry(),
            "wrong": "wrong",
        }[inner_value]

        with (
            nullcontext()
            if inner_value in ("node", "none")
            else pytest.raises(
                TypeCheckError,
                match="because its 'next' attribute did not match any element",
            )
        ):
            if context == "instance":
                subject = Registry()
                assert check_type(subject, RegistryProtocol) is subject
            elif context == "class":
                assert check_type(Registry, type[RegistryProtocol]) is Registry
            else:

                class Consumer:
                    @typechecked
                    def consume(self, item: RegistryProtocol, other: Self) -> Self:
                        assert RegistryProtocol
                        return other

                    @typechecked
                    def consume_class(
                        self, item: type[RegistryProtocol], other: Self
                    ) -> Self:
                        assert RegistryProtocol
                        return other

                consumer = Consumer()
                if context == "method-instance":
                    assert consumer.consume(Registry(), consumer) is consumer
                else:
                    assert consumer.consume_class(Registry, consumer) is consumer

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    @pytest.mark.parametrize("cyclic", [False, True], ids=["finite", "cyclic"])
    def test_classvar_recursive_protocol(
        self, typing_provider: Any, instantiate: bool, cyclic: bool
    ) -> None:
        class RecursiveProtocol(typing_provider.Protocol):
            default: typing_provider.ClassVar[Any]
            z_count: typing_provider.ClassVar[int]

        # Bind the local protocol after its definition to avoid a global forward ref.
        RecursiveProtocol.__annotations__["default"] = typing_provider.ClassVar[
            RecursiveProtocol | None
        ]

        class Leaf:
            default = None
            z_count = 1

        class Present:
            default = None
            z_count = 1

        Present.default = Present() if cyclic else Leaf()
        subject = Present() if instantiate else Present
        annotation = RecursiveProtocol if instantiate else type[RecursiveProtocol]
        assert check_type(subject, annotation) is subject

        # An active cycle must not bypass later fields, and completed checks must
        # not leave either successful or failed pairs cached for the next call.
        Present.z_count = "wrong"
        for _ in range(2):
            with pytest.raises(TypeCheckError, match="'z_count' attribute"):
                check_type(subject, annotation)

        Present.z_count = 1
        assert check_type(subject, annotation) is subject
        if not cyclic:
            # A different object checked against the same protocol still needs
            # validation even while the outer object/protocol pair is active.
            Leaf.z_count = "wrong"
            with pytest.raises(TypeCheckError, match="'z_count' attribute"):
                check_type(subject, annotation)

    @pytest.mark.parametrize("instantiate", [True, False], ids=["instance", "class"])
    def test_classvar_recursive_nested_self_memo(
        self, typing_provider: Any, instantiate: bool
    ) -> None:
        class Link(typing_provider.Protocol):
            parent: Any
            z_next: list[Self]

        class RegistryProtocol(typing_provider.Protocol):
            root: typing_provider.ClassVar[Link]
            z_owner: typing_provider.ClassVar[type[Self]]

        Link.__annotations__["parent"] = RegistryProtocol

        class Node:
            pass

        class Registry:
            root = Node()

        class Consumer:
            pass

        subject = Registry() if instantiate else Registry
        annotation = RegistryProtocol if instantiate else type[RegistryProtocol]
        Registry.root.parent = subject
        Registry.root.z_next = [Node(), Node()]
        Registry.z_owner = Registry
        globals_dict, locals_dict = globals(), locals()
        config = TypeCheckConfiguration(
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS
        )
        memo = TypeCheckMemo(
            globals_dict, locals_dict, self_type=Consumer, config=config
        )
        try:
            check_type_internal(subject, annotation, memo)
            Registry.root.z_next[1] = Registry()
            with pytest.raises(TypeCheckError, match="'z_next' attribute item 1"):
                check_type_internal(subject, annotation, memo)

            Registry.root.z_next[1] = Node()
            Registry.z_owner = Node
            with pytest.raises(TypeCheckError, match="'z_owner' attribute"):
                check_type_internal(subject, annotation, memo)

            Registry.z_owner = Registry
            check_type_internal(subject, annotation, memo)
        finally:
            assert memo.globals is globals_dict
            assert memo.locals is locals_dict
            assert memo.config is config
            assert memo.self_type is Consumer

    def test_classvar_recursive_same_object_different_protocol(
        self, typing_provider: Any
    ) -> None:
        class InnerProtocol(typing_provider.Protocol):
            parent: typing_provider.ClassVar[Any]
            z_count: typing_provider.ClassVar[int]

        class OuterProtocol(typing_provider.Protocol):
            child: typing_provider.ClassVar[InnerProtocol]

        InnerProtocol.__annotations__["parent"] = OuterProtocol

        class Present:
            z_count = "wrong"

        subject = Present()
        Present.child = Present.parent = subject
        with pytest.raises(TypeCheckError, match="'z_count' attribute"):
            check_type(subject, OuterProtocol)

        Present.z_count = 1
        assert check_type(subject, OuterProtocol) is subject

    def test_protocol_recursion_state_does_not_escape_context(
        self, typing_provider: Any
    ) -> None:
        class MyProtocol(typing_provider.Protocol):
            count: typing_provider.ClassVar[int]

        contexts = []

        class Present:
            value = 1

            @property
            def count(self) -> int:
                contexts.append(copy_context())
                return self.value

        subject = Present()
        check_type(subject, MyProtocol)
        subject.value = "wrong"
        with pytest.raises(TypeCheckError, match="'count' attribute"):
            contexts[0].run(check_type, subject, MyProtocol)

    @pytest.mark.parametrize("valid", [True, False], ids=["valid", "invalid"])
    def test_nested_protocol_memo_preserved(self, valid: bool) -> None:
        class Link(Protocol):
            next: list[Self]

        class Node:
            next: list[Any]

        class RegistryProtocol(Protocol):
            root: ClassVar[Link]

        class Registry:
            root = Node()

        class Consumer:
            pass

        # ALL_ITEMS must survive both protocol boundaries to check the second item.
        Registry.root.next = [Node(), Node() if valid else Registry()]
        globals_dict, locals_dict = globals(), locals()
        config = TypeCheckConfiguration(
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS
        )
        memo = TypeCheckMemo(
            globals_dict, locals_dict, self_type=Consumer, config=config
        )
        with (
            nullcontext()
            if valid
            else pytest.raises(TypeCheckError, match="'next' attribute item 1")
        ):
            check_type_internal(Registry(), RegistryProtocol, memo)

        assert memo.globals is globals_dict
        assert memo.locals is locals_dict
        assert memo.config is config
        assert memo.self_type is Consumer

    def test_missing_method(self) -> None:
        class MyProtocol(Protocol):
            def meth(self) -> None:
                pass

        class Foo:
            pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because it has no method named "
            f"'meth'"
        )

    @pytest.mark.parametrize(
        "exc_factory",
        [
            pytest.param(lambda: ValueError("nope"), id="ValueError"),
            pytest.param(lambda: KeyError("nope"), id="KeyError"),
            pytest.param(lambda: RuntimeError("nope"), id="RuntimeError"),
            pytest.param(lambda: RecursionError(), id="RecursionError"),
        ],
    )
    def test_attribute_lookup_error_is_wrapped(
        self, exc_factory: Callable[[], Exception]
    ) -> None:
        # A __getattr__ that raises something other than AttributeError is legal
        # Python, and there is no way to tell from here whether the attribute is
        # present. Whatever happens, the caller must only have to catch
        # TypeCheckError, as the documentation promises.
        class MyProtocol(Protocol):
            member: int

        class Hostile:
            def __getattr__(self, name: str) -> int:
                raise exc_factory()

        exc = exc_factory()
        with pytest.raises(
            TypeCheckError, match="reading its 'member' attribute"
        ) as ei:
            check_type(Hostile(), MyProtocol)

        # The original exception is kept as the cause so the original diagnosis is
        # not lost.
        assert ei.value.__cause__ is not None
        assert type(ei.value.__cause__) is type(exc)

    @pytest.mark.parametrize(
        "exc_factory",
        [
            pytest.param(lambda: ValueError("nope"), id="ValueError"),
            pytest.param(lambda: RecursionError(), id="RecursionError"),
        ],
    )
    def test_method_lookup_error_is_wrapped(
        self, exc_factory: Callable[[], Exception]
    ) -> None:
        class MyProtocol(Protocol):
            def meth(self) -> None:
                pass

        class Hostile:
            def __getattr__(self, name: str):
                raise exc_factory()

        with pytest.raises(TypeCheckError, match="reading its 'meth' method") as ei:
            check_type(Hostile(), MyProtocol)

        assert ei.value.__cause__ is not None

    def test_property_member_is_required(self) -> None:
        # A property in a protocol body is neither an annotation nor a callable, so
        # before this was handled the member matched neither branch and was not
        # checked at all: an object with no such attribute was accepted.
        class MyProtocol(Protocol):
            @property
            def prop(self) -> int: ...

        class Missing:
            pass

        pytest.raises(TypeCheckError, check_type, Missing(), MyProtocol).match(
            f"is not compatible with the {MyProtocol.__qualname__} protocol "
            f"because it has no attribute named 'prop'"
        )

        class Present:
            @property
            def prop(self) -> int:
                return 1

        check_type(Present(), MyProtocol)

    def test_property_raising_does_not_fail_presence_check(self) -> None:
        # A property in a protocol body is checked for presence via getattr_static,
        # so an object whose property getter raises (e.g. not initialized yet)
        # passes the check without running the getter, matching runtime_checkable
        # protocol (isinstance) behavior on Python 3.12+.
        class MyProtocol(Protocol):
            @property
            def prop(self) -> int: ...

        class Hostile:
            @property
            def prop(self) -> int:
                raise ValueError("boom")

        check_type(Hostile(), MyProtocol)

    def test_base_exception_from_lookup_still_propagates(self) -> None:
        # Only Exception is wrapped. KeyboardInterrupt and friends must not be
        # swallowed and turned into a type error.
        class MyProtocol(Protocol):
            member: int

        class Hostile:
            def __getattr__(self, name: str) -> int:
                raise KeyboardInterrupt()

        with pytest.raises(KeyboardInterrupt):
            check_type(Hostile(), MyProtocol)

    @pytest.mark.parametrize(
        "default",
        [
            pytest.param("point", id="str"),
            pytest.param(None, id="None"),
            pytest.param({}, id="dict"),
            pytest.param(object(), id="object"),
        ],
    )
    def test_unannotated_protocol_attribute_is_not_a_member(self, default) -> None:
        # An attribute a protocol body defines by assignment, with no declared
        # type, is not a protocol member. mypy rejects the declaration outright
        # ("All protocol members must have explicitly declared types") and pyright
        # accepts a subject that lacks it, so a subject without it must be
        # accepted here too.
        #
        # This is the counterpart of test_property_member_is_required: the member
        # check keys off the kind of object the protocol body holds, and a plain
        # assignment is not a member the way a property is.
        class MyProtocol(Protocol):
            concrete = default

        class Minimal:
            pass

        check_type(Minimal(), MyProtocol)

    def test_unannotated_helper_beside_a_real_member_is_not_required(self) -> None:
        # The realistic shape: a protocol with real members plus a concrete
        # class-level helper. Implementations are not required to inherit from the
        # protocol, so they need not carry the helper.
        class MyProtocol(Protocol):
            name: str

            def compute(self) -> int:
                return 0

            _cache = ()

        class Minimal:
            name = "x"

            def compute(self) -> int:
                return 1

        check_type(Minimal(), MyProtocol)

    def test_annotated_default_is_still_a_member(self) -> None:
        # The other side of the line: an assignment *with* a declared type is a
        # member, with or without a default. That was already the case before this
        # change and must stay that way.
        class MyProtocol(Protocol):
            registry: tuple = ()

        class Minimal:
            pass

        pytest.raises(TypeCheckError, check_type, Minimal(), MyProtocol).match(
            f"is not compatible with the {MyProtocol.__qualname__} protocol "
            f"because it has no attribute named 'registry'"
        )

    def test_too_many_posargs(self) -> None:
        class MyProtocol(Protocol):
            def meth(self) -> None:
                pass

        class Foo:
            def meth(self, x: str) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method has too "
            f"many mandatory positional arguments"
        )

    def test_wrong_posarg_name(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, x: str) -> None:
                pass

        class Foo:
            def meth(self, y: str) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            rf"^{qualified_name(Foo)} is not compatible with the "
            rf"{MyProtocol.__qualname__} protocol because its 'meth' method has a "
            rf"positional argument \(y\) that should be named 'x' at this position"
        )

    def test_too_few_posargs(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, x: str) -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method has too "
            f"few positional arguments"
        )

    def test_subject_method_no_positional_params(self) -> None:
        class ZeroArg:
            def __call__(self) -> None:
                return None

        class MyProtocol(Protocol):
            def meth(self, x: str) -> None:
                pass

        class Foo:
            meth = ZeroArg()

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method has too "
            f"few positional arguments"
        )

    def test_no_varargs(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, *args: Any) -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method should "
            f"accept variable positional arguments but doesn't"
        )

    def test_no_kwargs(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, **kwargs: Any) -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method should "
            f"accept variable keyword arguments but doesn't"
        )

    def test_gradual_varargs_and_kwargs(self) -> None:
        class AnnotatedProtocol(Protocol):
            def meth(self, *args: Any, **kwargs: Any) -> None:
                pass

            def __call__(self, *args: Any, **kwargs: Any) -> None:
                pass

        class UnannotatedProtocol(Protocol):
            def meth(self, *args, **kwargs) -> None:
                pass

            def __call__(self, *args, **kwargs) -> None:
                pass

        class StringAnnotatedProtocol(Protocol):
            def meth(self, *args: "Any", **kwargs: "Any") -> None:
                pass

        class Foo:
            def meth(self, x: int, *, key: str) -> None:
                pass

            def __call__(self) -> None:
                pass

        check_type(Foo(), AnnotatedProtocol)
        check_type(Foo(), UnannotatedProtocol)
        check_type(Foo(), StringAnnotatedProtocol)

    def test_gradual_signature_keeps_leading_arguments(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, x: int, /, *args: Any, **kwargs: Any) -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method has too "
            f"few positional arguments"
        )

    def test_gradual_signature_positional_only_argument(self) -> None:
        class MyProtocol(Protocol):
            def __call__(self, x: int, /, *args: Any, **kwargs: Any) -> None:
                pass

        def callback(number: int) -> None:
            pass

        check_type(callback, MyProtocol)

    def test_gradual_signature_keyword_only_argument_named_like_fixed(self) -> None:
        class MyProtocol(Protocol):
            def __call__(self, x: int, *args: Any, **kwargs: Any) -> None:
                pass

        def callback(*args: Any, x: int) -> None:
            pass

        pytest.raises(TypeCheckError, check_type, callback, MyProtocol).match(
            "has mandatory keyword-only arguments not present in the protocol: x"
        )

    def test_gradual_signature_resolves_deferred_any(self) -> None:
        class AliasProtocol(Protocol):
            def meth(self, *args: "Wildcard", **kwargs: "Wildcard") -> None:
                pass

        class ShadowedProtocol(Protocol):
            def meth(self, *args: "NotTyping.Any", **kwargs: "NotTyping.Any") -> None:
                pass

        class Foo:
            def meth(self, x: int) -> None:
                pass

        check_type(Foo(), AliasProtocol)
        pytest.raises(TypeCheckError, check_type, Foo(), ShadowedProtocol).match(
            "should accept variable positional arguments but doesn't"
        )

    def test_gradual_signature_quoted_deferred_any(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, *args: '"Any"', **kwargs: "'Any'") -> None:
                pass

        class Foo:
            def meth(self, x: int) -> None:
                pass

        check_type(Foo(), MyProtocol)

    def test_gradual_signature_does_not_run_properties(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, *args: "LookupSpy.Any", **kwargs: "LookupSpy.Any") -> None:
                pass

        class Foo:
            def meth(self, x: int) -> None:
                pass

        lookups = _LookupMeta.lookups
        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol)
        assert _LookupMeta.lookups == lookups

    def test_gradual_signature_keyword_only_argument_filled_by_name(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, *args: Any, mode: str, **kwargs: Any) -> None:
                pass

        class Foo:
            def meth(self, mode: str) -> None:
                pass

        class Bar:
            def meth(self, *args: Any, mode: str) -> None:
                pass

        class Baz:
            def meth(self, mode: str, *args: Any) -> None:
                pass

        check_type(Foo(), MyProtocol)
        check_type(Bar(), MyProtocol)
        pytest.raises(TypeCheckError, check_type, Baz(), MyProtocol).match(
            "conflicts with a keyword-only argument in the protocol"
        )

    def test_gradual_signature_annotation_equal_to_any(self) -> None:
        class PayloadMeta(type):
            def __eq__(cls, other: object) -> bool:
                return cls is other or other is Any

            __hash__ = type.__hash__

        class Payload(metaclass=PayloadMeta):
            pass

        class MyProtocol(Protocol):
            def __call__(self, *args: Payload, **kwargs: Any) -> None:
                pass

        def fixed(event: int) -> None:
            pass

        pytest.raises(TypeCheckError, check_type, fixed, MyProtocol).match(
            "should accept variable positional arguments but doesn't"
        )

    def test_gradual_signature_needs_any(self) -> None:
        class IntProtocol(Protocol):
            def meth(self, *args: int, **kwargs: int) -> None:
                pass

        class ExpressionProtocol(Protocol):
            def meth(self, *args: "list[Any]", **kwargs: "list[Any]") -> None:
                pass

        class UnknownNameProtocol(Protocol):
            def meth(self, *args: "Missing", **kwargs: "Missing") -> None:  # noqa: F821
                pass

        class UnknownAttributeProtocol(Protocol):
            def meth(
                self, *args: "NotTyping.Missing", **kwargs: "NotTyping.Missing"
            ) -> None:
                pass

        class Foo:
            def meth(self, x: int) -> None:
                pass

        for protocol in (
            IntProtocol,
            ExpressionProtocol,
            UnknownNameProtocol,
            UnknownAttributeProtocol,
        ):
            pytest.raises(TypeCheckError, check_type, Foo(), protocol).match(
                "should accept variable positional arguments but doesn't"
            )

    def test_missing_kwarg(self) -> None:
        class MyProtocol(Protocol):
            def meth(self, *, x: str) -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method is "
            f"missing keyword-only arguments: x"
        )

    def test_extra_kwarg(self) -> None:
        class MyProtocol(Protocol):
            def meth(self) -> None:
                pass

        class Foo:
            def meth(self, *, x: str) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method has "
            f"mandatory keyword-only arguments not present in the protocol: x"
        )

    @pytest.mark.parametrize("decorator", [staticmethod, classmethod])
    def test_instance_method_implemented_without_instance(
        self, decorator: type
    ) -> None:
        class MyProtocol(Protocol):
            def meth(self, x: int) -> None:
                pass

        class Foo:
            if decorator is staticmethod:

                @staticmethod
                def meth(x: int) -> None:
                    pass

            else:

                @classmethod
                def meth(cls, x: int) -> None:
                    pass

        check_type(Foo(), MyProtocol)
        check_type(Foo, type[MyProtocol])

    def test_protocol_class_receiver_keyword(self) -> None:
        class Maker(Protocol):
            def make(self, *, cls: type) -> object:
                pass

        class Conflict:
            @classmethod
            def make(cls, **kwargs):
                return kwargs

        class Compatible:
            @classmethod
            def make(cls, /, **kwargs):
                return kwargs

        with pytest.raises(TypeError):
            Conflict().make(cls=int)

        assert Compatible().make(cls=int) == {"cls": int}
        with pytest.raises(TypeCheckError, match="multiple values for argument 'cls'"):
            check_type(Conflict(), Maker)
        with pytest.raises(TypeCheckError, match="multiple values for argument 'cls'"):
            check_type(Conflict, type[Maker])

        check_type(Compatible(), Maker)
        check_type(Compatible, type[Maker])

    def test_protocol_receiver_positional_or_keyword(self) -> None:
        class Maker(Protocol):
            def make(self, cls: type) -> object:
                pass

        class Conflict:
            @classmethod
            def make(cls, *args, **kwargs):
                pass

        with pytest.raises(TypeCheckError, match="multiple values for argument 'cls'"):
            check_type(Conflict(), Maker)

    def test_protocol_class_receiver_not_a_keyword(self) -> None:
        class Maker(Protocol):
            def make(self, cls: type, /) -> object:
                pass

        class Compatible:
            @classmethod
            def make(cls, *args, **kwargs):
                return args

        check_type(Compatible(), Maker)
        check_type(Compatible, type[Maker])

    def test_protocol_static_varargs_keyword_collision(self) -> None:
        class Sink(Protocol):
            def send(self, *args, **kwargs):
                pass

        class Conflict:
            @staticmethod
            def send(value=0, *args, **kwargs):
                pass

        class Compatible:
            @staticmethod
            def send(value=0, /, *args, **kwargs):
                pass

        with pytest.raises(TypeError):
            Conflict().send(1, value=2)

        with pytest.raises(TypeCheckError, match="multiple values for argument"):
            check_type(Conflict(), Sink)
        with pytest.raises(TypeCheckError, match="multiple values for argument"):
            check_type(Conflict, type[Sink])

        Compatible().send(1, value=2)
        check_type(Compatible(), Sink)
        check_type(Compatible, type[Sink])

    def test_instance_staticmethod_mismatch(self) -> None:
        class MyProtocol(Protocol):
            @staticmethod
            def meth() -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method should "
            f"be a static method but it's an instance method"
        )

    def test_instance_classmethod_mismatch(self) -> None:
        class MyProtocol(Protocol):
            @classmethod
            def meth(cls) -> None:
                pass

        class Foo:
            def meth(self) -> None:
                pass

        pytest.raises(TypeCheckError, check_type, Foo(), MyProtocol).match(
            f"^{qualified_name(Foo)} is not compatible with the "
            f"{MyProtocol.__qualname__} protocol because its 'meth' method should "
            f"be a class method but it's an instance method"
        )

    def test_builtin_signature_check(self) -> None:
        class MyProtocol(Protocol):
            def attr(self) -> None:
                pass

        class Foo:
            attr = timedelta

        # Foo.attr is incompatible but timedelta has not inspectable signature so the
        # check is skipped
        check_type(Foo(), MyProtocol)

    def test_inherited_classmethod(self) -> None:
        class MyProtocol(Protocol):
            @classmethod
            def class_meth(cls) -> None:
                pass

        class Base:
            @classmethod
            def class_meth(cls) -> None:
                pass

        class Sub(Base):
            pass

        check_type(Sub(), MyProtocol)
        check_type(Sub, type[MyProtocol])

    def test_inherited_staticmethod(self) -> None:
        class MyProtocol(Protocol):
            @staticmethod
            def static_meth() -> None:
                pass

        class Base:
            @staticmethod
            def static_meth() -> None:
                pass

        class Sub(Base):
            pass

        check_type(Sub(), MyProtocol)
        check_type(Sub, type[MyProtocol])

    def test_callable_property(self) -> None:
        class P(Protocol):
            def run(self, n: int) -> int:
                pass

        class Correct:
            @property
            def run(self):
                return lambda n: n

        class Wrong:
            @property
            def run(self):
                return lambda: 1

        check_type(Correct(), P)
        with pytest.raises(TypeCheckError, match="too few positional"):
            check_type(Wrong(), P)

    def test_dynamic_method_looked_up_once(self) -> None:
        class P(Protocol):
            def run(self, n: int) -> int:
                pass

        class Proxy:
            reads = 0

            def __getattr__(self, name):
                if name != "run":
                    raise AttributeError(name)
                self.reads += 1
                if self.reads > 1:
                    raise RuntimeError("method looked up twice")

                return lambda n: n

        obj = Proxy()
        check_type(obj, P)
        assert obj.reads == 1

    def test_method_with_unavailable_dict(self) -> None:
        class P(Protocol):
            def run(self, n: int) -> int:
                pass

        class Subject:
            __slots__ = ()

            @property
            def __dict__(self):
                raise RuntimeError("no dictionary available")

            def run(self, n):
                return n

        check_type(Subject(), P)

    def test_dynamic_method_checks_first_result(self) -> None:
        class P(Protocol):
            def run(self, n: int) -> int:
                pass

        class Proxy:
            reads = 0

            def __getattr__(self, name):
                if name != "run":
                    raise AttributeError(name)
                self.reads += 1
                if self.reads == 1:
                    return lambda: 1

                return lambda n: n

        obj = Proxy()
        with pytest.raises(TypeCheckError, match="too few positional"):
            check_type(obj, P)

        assert obj.reads == 1

    def test_method_on_slot_proxy(self) -> None:
        class P(Protocol):
            def run(self, n: int) -> int:
                pass

        class Proxy:
            __slots__ = ()

            def run(self, n: int) -> int:
                return n

            def __getattr__(self, name):
                return lambda n: n

        check_type(Proxy(), P)

    @pytest.mark.parametrize("kind", ["instance_dict", "slot", "getattr", "module"])
    def test_callable_stored_on_subject(self, kind: str) -> None:
        class MyProtocol(Protocol):
            def meth(self, a: int) -> None:
                pass

            @staticmethod
            def static(a: int) -> None:
                pass

        def make_subject(func):
            if kind == "slot":

                class Foo:
                    __slots__ = "meth", "static"

                subject = Foo()
            elif kind == "getattr":

                class Proxy:
                    def __getattr__(self, name):
                        return func

                return Proxy()
            elif kind == "module":
                subject = types.ModuleType("mymodule")
            else:
                subject = types.SimpleNamespace()

            subject.meth = subject.static = func
            return subject

        check_type(make_subject(lambda a: None), MyProtocol)
        pytest.raises(
            TypeCheckError, check_type, make_subject(lambda: None), MyProtocol
        ).match("method has too few positional arguments")

    @pytest.mark.parametrize("value", [1, 1.5, Decimal("1.5"), Fraction(1, 2)])
    def test_supports_round(self, value) -> None:
        class MyRound(SupportsRound[int], Protocol):
            pass

        check_type(value, SupportsRound)
        check_type(value, SupportsRound[int])
        check_type(value, MyRound)

    def test_supports_round_fail(self) -> None:
        class NoDigits:
            def __round__(self) -> int:
                return 0

        with pytest.raises(TypeCheckError, match="too few positional arguments"):
            check_type(NoDigits(), SupportsRound)


class TestRecursiveType:
    def test_valid(self):
        check_type({"a": [1, 2, 3]}, JSONType)

    def test_fail(self):
        with pytest.raises(
            TypeCheckError,
            match=(
                "dict did not match any element in the union:\n"
                "  str: is not an instance of str\n"
                "  float: is neither float or int\n"
                "  bool: is not an instance of bool\n"
                "  NoneType: is not an instance of NoneType\n"
                "  List\\[JSONType\\]: is not a list\n"
                "  Dict\\[str, JSONType\\]: value of key 'a' did not match any element "
                "in the union:\n"
                "    str: is not an instance of str\n"
                "    float: is neither float or int\n"
                "    bool: is not an instance of bool\n"
                "    NoneType: is not an instance of NoneType\n"
                "    List\\[JSONType\\]: is not a list\n"
                "    Dict\\[str, JSONType\\]: is not a dict"
            ),
        ):
            check_type({"a": (1, 2, 3)}, JSONType)


class TestAnnotated:
    def test_valid(self):
        check_type("aa", Annotated[str, "blah"])

    def test_fail(self):
        pytest.raises(TypeCheckError, check_type, 1, Annotated[str, "blah"]).match(
            "int is not an instance of str"
        )

    @pytest.mark.parametrize(
        "annotation",
        [
            pytest.param(Annotated[Any, "meta"], id="any"),
            pytest.param(Annotated[SubclassableAny, "meta"], id="subclassable_any"),
            pytest.param(Annotated[Annotated[Any, "inner"], "outer"], id="nested_any"),
            pytest.param(Annotated["Any", "meta"], id="forward_ref_any"),
        ],
    )
    def test_any(self, annotation):
        assert check_type(123, annotation) == 123
        assert check_type(None, annotation) is None

    def test_any_custom_metadata_lookup(self, monkeypatch):
        seen = []

        def check_positive(value, origin_type, args, memo):
            if not isinstance(value, int) or value <= 0:
                raise TypeCheckError("is not positive")

        def lookup(origin_type, args, extras):
            seen.append((origin_type, args, extras))
            if "positive" in extras:
                return check_positive

            return None

        from typeguard import checker_lookup_functions

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [*checker_lookup_functions, lookup],
        )
        assert check_type(5, Annotated[Any, "positive"]) == 5
        assert seen == [(Any, (), ("positive",))]
        with pytest.raises(TypeCheckError, match="is not positive"):
            check_type(-1, Annotated[Any, "positive"])

    def test_forward_ref(self):
        assert check_type(1, Annotated["int", "meta"]) == 1
        with pytest.raises(TypeCheckError, match="str is not an instance of int"):
            check_type("invalid", Annotated["int", "meta"])

        assert check_type([1, 2], Annotated["list[int]", "meta"]) == [1, 2]
        with pytest.raises(
            TypeCheckError, match="item 0 of list is not an instance of int"
        ):
            check_type(["invalid"], Annotated["list[int]", "meta"])

        assert check_type(None, Annotated["None", "meta"]) is None
        expected = (
            "int is not an instance of NoneType"
            if sys.version_info < (3, 14)
            else "int is not None"
        )
        with pytest.raises(TypeCheckError, match=expected):
            check_type(1, Annotated["None", "meta"])

    def test_forward_ref_nested_annotated_metadata(self, monkeypatch):
        Inner = Annotated[int, "inner"]
        seen = []

        def lookup(origin_type, args, extras):
            seen.append((origin_type, extras))

        from typeguard import checker_lookup_functions

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup, *checker_lookup_functions],
        )
        assert check_type(1, Annotated["Inner", "outer"]) == 1
        assert seen == [(int, ("inner", "outer"))]
        with pytest.raises(TypeCheckError, match="str is not an instance of int"):
            check_type("invalid", Annotated["Inner", "outer"])

    @pytest.mark.parametrize(
        "policy, contextmanager",
        [
            pytest.param(ForwardRefPolicy.ERROR, pytest.raises(NameError), id="error"),
            pytest.param(
                ForwardRefPolicy.WARN, pytest.warns(TypeHintWarning), id="warn"
            ),
            pytest.param(ForwardRefPolicy.IGNORE, nullcontext(), id="ignore"),
        ],
    )
    def test_forward_ref_policy(
        self, policy: ForwardRefPolicy, contextmanager: ContextManager
    ):
        with contextmanager:
            check_type(
                1,
                Annotated[ForwardRef("NonExistentType"), "meta"],
                forward_ref_policy=policy,
            )

    def test_cyclic_forward_ref(self):
        Cyclic = ForwardRef("Cyclic")
        assert check_type(1, Cyclic) == 1

        CyclicAnnotated = Annotated["CyclicAnnotated", "meta"]
        assert check_type(1, CyclicAnnotated) == 1

        ChainedB = ForwardRef("int")  # noqa: F841
        ChainedA = ForwardRef("ChainedB")
        assert check_type(1, ChainedA) == 1
        with pytest.raises(TypeCheckError, match="str is not an instance of int"):
            check_type("invalid", ChainedA)

    @pytest.mark.parametrize("alias_value", [int, Annotated[int, "inner"]])
    def test_type_alias(self, typing_provider, alias_value):
        if not hasattr(typing_provider, "TypeAliasType"):
            pytest.skip("TypeAliasType is unavailable")

        alias = typing_provider.TypeAliasType("Alias", alias_value)
        annotation = Annotated[alias, "outer"]
        assert check_type(1, annotation) == 1
        with pytest.raises(TypeCheckError, match="str is not an instance of int"):
            check_type("invalid", annotation)

    def test_type_alias_forward_ref_and_annotated_any(self, typing_provider):
        if not hasattr(typing_provider, "TypeAliasType"):
            pytest.skip("TypeAliasType is unavailable")

        ref_alias = typing_provider.TypeAliasType("RefAlias", ForwardRef("int"))
        assert check_type(1, ref_alias) == 1
        with pytest.raises(TypeCheckError, match="str is not an instance of int"):
            check_type("invalid", ref_alias)

        nested_alias = typing_provider.TypeAliasType("NestedAlias", ref_alias)
        assert check_type(1, nested_alias) == 1
        with pytest.raises(TypeCheckError, match="str is not an instance of int"):
            check_type("invalid", nested_alias)

        cyclic_alias = typing_provider.TypeAliasType(
            "CyclicAlias", ForwardRef("cyclic_alias")
        )
        assert check_type(1, cyclic_alias) == 1

        any_alias = typing_provider.TypeAliasType("AnyAlias", Annotated[Any, "meta"])
        assert check_type(123, any_alias) == 123

    def test_type_alias_metadata(self, typing_provider, monkeypatch):
        if not hasattr(typing_provider, "TypeAliasType"):
            pytest.skip("TypeAliasType is unavailable")

        alias = typing_provider.TypeAliasType("Alias", Annotated[int, "inner"])
        seen = []

        def lookup(origin_type, args, extras):
            seen.append((origin_type, extras))

        from typeguard import checker_lookup_functions

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [lookup, *checker_lookup_functions],
        )
        check_type(1, Annotated[alias, "outer"])
        assert seen == [(alias, ("outer",)), (int, ("inner",))]

        seen.clear()
        check_type(1, Annotated["alias", "outer"])
        assert seen == [(alias, ("outer",)), (int, ("inner",))]

    def test_cyclic_annotated_type_alias(self, typing_provider):
        if not hasattr(typing_provider, "TypeAliasType"):
            pytest.skip("TypeAliasType is unavailable")

        CyclicAnnotated = typing_provider.TypeAliasType(
            "CyclicAnnotated", Annotated[ForwardRef("CyclicAnnotated"), "meta"]
        )
        assert check_type(1, CyclicAnnotated) == 1
        assert check_type(1, Annotated[CyclicAnnotated, "outer"]) == 1

        AliasA = typing_provider.TypeAliasType(
            "AliasA", Annotated[ForwardRef("AliasB"), "a"]
        )
        AliasB = typing_provider.TypeAliasType(
            "AliasB", Annotated[ForwardRef("AliasA"), "b"]
        )
        assert check_type(1, AliasA) == 1
        assert check_type(1, AliasB) == 1
        assert check_type(1, Annotated[AliasA, "outer"]) == 1

    def test_type_alias_custom_metadata_checker(self, typing_provider, monkeypatch):
        if not hasattr(typing_provider, "TypeAliasType"):
            pytest.skip("TypeAliasType is unavailable")

        alias = typing_provider.TypeAliasType("Alias", int)

        def check_positive(value, origin_type, args, memo):
            if not isinstance(value, int) or value <= 0:
                raise TypeCheckError("is not positive")

        def lookup(origin_type, args, extras):
            if origin_type is alias and "positive" in extras:
                return check_positive

            return None

        from typeguard import checker_lookup_functions

        monkeypatch.setattr(
            "typeguard._checkers.checker_lookup_functions",
            [*checker_lookup_functions, lookup],
        )
        assert check_type(5, Annotated[alias, "positive"]) == 5
        with pytest.raises(TypeCheckError, match="is not positive"):
            check_type(-1, Annotated[alias, "positive"])


class TestFinal:
    def test_valid(self):
        check_type(1, Final[int])
        check_type("a", Final)

    def test_invalid(self):
        pytest.raises(TypeCheckError, check_type, "a", Final[int]).match(
            r"str is not an instance of int"
        )

    def test_annotated(self):
        pytest.raises(TypeCheckError, check_type, ["a"], Final[Annotated[list[int], 1]])


class TestLiteralString:
    def test_valid(self):
        check_type("aa", LiteralString)

    def test_fail(self):
        pytest.raises(TypeCheckError, check_type, 1, LiteralString).match(
            "int is not an instance of str"
        )


class TestTypeGuard:
    def test_valid(self):
        check_type(True, TypeGuard)

    def test_fail(self):
        pytest.raises(TypeCheckError, check_type, 1, TypeGuard).match(
            "int is not an instance of bool"
        )


_never_targets: list[Any] = [NoReturn, Never]
if sys.version_info >= (3, 11):
    from typing import Never as StdlibNever

    if StdlibNever not in _never_targets:
        _never_targets.append(StdlibNever)


class TestNever:
    @pytest.mark.parametrize("target", _never_targets)
    def test_bare_and_nested_failures(self, target: Any):
        pytest.raises(TypeCheckError, check_type, 1, target)
        pytest.raises(TypeCheckError, check_type, [1], list[target])
        pytest.raises(TypeCheckError, check_type, {"a": 1}, dict[str, target])
        pytest.raises(TypeCheckError, check_type, (1,), tuple[target, ...])
        pytest.raises(TypeCheckError, check_type, [1], Sequence[target])
        pytest.raises(TypeCheckError, check_type, "x", Union[int, target])
        pytest.raises(TypeCheckError, check_type, "x", target | int)
        pytest.raises(TypeCheckError, check_type, 1, Optional[target])  # noqa: UP045
        pytest.raises(TypeCheckError, check_type, 1, target | None)
        pytest.raises(TypeCheckError, check_type, int, type[target])

    @pytest.mark.parametrize("target", _never_targets)
    def test_valid_empty_and_union_other(self, target: Any):
        assert check_type([], list[target]) == []
        assert check_type({}, dict[str, target]) == {}
        assert check_type((), tuple[target, ...]) == ()
        assert check_type(1, Union[int, target]) == 1
        assert check_type(1, target | int) == 1
        assert check_type(None, Optional[target]) is None  # noqa: UP045


class TestTypeIs:
    @pytest.mark.parametrize("value", [True, False])
    def test_valid(self, value, typing_provider):
        if not hasattr(typing_provider, "TypeIs"):
            pytest.skip(f"'TypeIs' not found in {typing_provider.__name__!r}")

        check_type(value, typing_provider.TypeIs[int])

    @pytest.mark.parametrize("value", [1, "truthy", None])
    def test_fail(self, value, typing_provider):
        if not hasattr(typing_provider, "TypeIs"):
            pytest.skip(f"'TypeIs' not found in {typing_provider.__name__!r}")

        with pytest.raises(TypeCheckError, match="is not an instance of bool"):
            check_type(value, typing_provider.TypeIs[int])


@pytest.mark.parametrize(
    "policy, contextmanager",
    [
        pytest.param(ForwardRefPolicy.ERROR, pytest.raises(NameError), id="error"),
        pytest.param(ForwardRefPolicy.WARN, pytest.warns(TypeHintWarning), id="warn"),
        pytest.param(ForwardRefPolicy.IGNORE, nullcontext(), id="ignore"),
    ],
)
def test_forward_reference_policy(
    policy: ForwardRefPolicy, contextmanager: ContextManager
):
    with contextmanager:
        check_type(1, ForwardRef("Foo"), forward_ref_policy=policy)


def test_any():
    assert check_type("aa", Any) == "aa"


def test_suppressed_checking():
    with suppress_type_checks():
        assert check_type("aa", int) == "aa"


def test_suppressed_checking_exception():
    with pytest.raises(RuntimeError), suppress_type_checks():
        assert check_type("aa", int) == "aa"
        raise RuntimeError

    pytest.raises(TypeCheckError, check_type, "aa", int)


def test_any_subclass():
    class Foo(SubclassableAny):
        pass

    check_type(Foo(), int)


@pytest.mark.parametrize("sentinel_type", _sentinel_types)
def test_sentinel(sentinel_type):
    MISSING = sentinel_type("MISSING")
    check_type(MISSING, MISSING)
    pytest.raises(TypeCheckError, check_type, None, MISSING)


@pytest.mark.parametrize("sentinel_type", _sentinel_types)
def test_sentinel_in_union(sentinel_type):
    MISSING = sentinel_type("MISSING")
    check_type(MISSING, str | MISSING)
    check_type("foo", str | MISSING)
    with pytest.raises(
        TypeCheckError, match=r"did not match any element in the union"
    ) as exc:
        check_type(42, str | MISSING)

    assert "str: is not an instance of str" in str(exc.value)
    assert "MISSING" in str(exc.value)


def test_none():
    check_type(None, None)


def test_return_checked_value():
    value = {"foo": 1}
    assert check_type(value, Dict[str, int]) is value


def test_imported_str_forward_ref():
    value = {"foo": 1}
    memo = TypeCheckMemo(globals(), locals())
    pattern = r"Skipping type check against 'Dict\[str, int\]'"
    with pytest.warns(TypeHintWarning, match=pattern):
        check_type_internal(value, "Dict[str, int]", memo)


class RecursiveTree(TypedDict):
    name: str
    children: list["RecursiveTree"]


class RecursiveNode(NamedTuple):
    children: tuple["RecursiveNode", ...]


def test_nested_string_forward_references() -> None:
    check_type(
        {"name": "root", "children": [{"name": "leaf", "children": []}]}, RecursiveTree
    )
    with pytest.raises(TypeCheckError, match="is not an instance of str"):
        check_type(
            {"name": "root", "children": [{"name": 1, "children": []}]}, RecursiveTree
        )

    check_type(RecursiveNode((RecursiveNode(()),)), RecursiveNode)
    with pytest.raises(TypeCheckError, match="is not a named tuple"):
        check_type(RecursiveNode(("bad",)), RecursiveNode)  # type: ignore[arg-type]

    check_type(["RecursiveTree"], list[Literal["RecursiveTree"]])

    import tests.dummymodule

    external = tests.dummymodule.TypedDictWithNestedForwardRef
    check_type({"items": [tests.dummymodule.ModuleLocalClass()]}, external)
    with pytest.raises(TypeCheckError, match="ModuleLocalClass"):
        check_type({"items": [1]}, external)


CyclicAlias = TypeAliasType("CyclicAlias", "CyclicAlias")


def test_nested_string_forward_reference_fallbacks() -> None:
    check_type([1], list["int"])
    with pytest.raises(TypeCheckError, match="is not an instance of int"):
        check_type(["a"], list["int"])

    with pytest.warns(TypeHintWarning, match="Skipping type check"):
        check_type([1], list["invalid ("])

    check_type(1, ForwardRef("CyclicAlias"))


def test_nested_string_scope_and_fallback() -> None:
    from tests.dummymodule import TypedDictWithNestedForwardRef

    # A caller's local must not shadow a field type in the declaring module.
    ModuleLocalClass = str
    with pytest.raises(TypeCheckError, match="ModuleLocalClass"):
        check_type({"items": ["bad"]}, TypedDictWithNestedForwardRef)

    # After the exception the same memo must use the caller's scope again.
    memo = TypeCheckMemo(globals(), locals())
    with pytest.raises(TypeCheckError):
        check_type_internal({"items": [0]}, TypedDictWithNestedForwardRef, memo)

    check_type_internal(["ok"], list["ModuleLocalClass"], memo)
    with pytest.raises(TypeCheckError, match="is not an instance of str"):
        check_type_internal([0], list["ModuleLocalClass"], memo)

    with pytest.raises(TypeCheckError, match="is not an instance of int"):
        check_type({"key": ["bad"]}, dict["str", list["int"]])

    with pytest.raises(TypeCheckError, match="is not an instance of str"):
        check_type([{"name": 1, "children": []}], list["RecursiveTree"])


@pytest.mark.parametrize("name", ["MissingForwardType", "bad syntax!", "int()"])
def test_unresolved_nested_string_warning(name: str) -> None:
    with pytest.warns(TypeHintWarning, match="Skipping type check against"):
        check_type([1], list[name])


def test_nested_string_class_name() -> None:
    check_type(bool, type["int"])
    with pytest.raises(TypeCheckError, match="not a subclass of int"):
        check_type(str, type["int"])

    name = "MissingClass"
    with pytest.raises(NameError):
        check_type(int, type[name], forward_ref_policy=ForwardRefPolicy.ERROR)


def test_check_against_tuple_success():
    check_type(1, (float, Union[str, int]))


def test_check_against_tuple_failure():
    pytest.raises(TypeCheckError, check_type, "aa", (int, bytes))


def test_argname():
    pattern = r"^settings\['timeout'\] \(str\) is not an instance of int$"
    with pytest.raises(TypeCheckError, match=pattern):
        check_type("30", int, argname="settings['timeout']")


def test_argname_empty():
    with pytest.raises(TypeCheckError, match=r"^str is not an instance of int$"):
        check_type("30", int, argname="")


def test_argname_nested():
    pattern = r"^item 0 of ports \(list\) is not an instance of int$"
    with pytest.raises(TypeCheckError, match=pattern):
        check_type(["443", 80], List[int], argname="ports")


def test_argname_fail_callback():
    errors: list[TypeCheckError] = []
    value = check_type(
        "30",
        int,
        argname="timeout",
        typecheck_fail_callback=lambda exc, memo: errors.append(exc),
    )
    assert value == "30"
    assert [str(exc) for exc in errors] == ["timeout (str) is not an instance of int"]


@pytest.mark.skipif(
    sys.version_info < (3, 11),
    reason="SpooledTemporaryFile does not subclass IOBase before Python 3.11",
)
def test_autospecced_spooled_temporary_file_io():
    value = create_autospec(tempfile.SpooledTemporaryFile, instance=True)
    check_type(value, IO)
