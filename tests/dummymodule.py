"""Module docstring."""

from contextlib import asynccontextmanager, contextmanager
from enum import Enum
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncGenerator,
    Callable,
    Dict,
    Generator,
    List,
    Literal,
    ParamSpec,
    Sequence,
    Set,
    Tuple,
    Type,
    TypedDict,
    TypeVar,
    Union,
    no_type_check,
    overload,
)

from typing_extensions import TypeIs

from typeguard import (
    CollectionCheckStrategy,
    ForwardRefPolicy,
    typechecked,
    typeguard_ignore,
)

if TYPE_CHECKING:
    from nonexistent import Imaginary

    class ImaginaryArgs(TypedDict):
        x: int
        y: int

    class StubbedThenDefined:
        pass

    RuntimeFallbackType = int
else:
    RuntimeFallbackType = dict


class StubbedThenDefined:
    pass


T = TypeVar("T", bound="DummyClass")
P = ParamSpec("P")


@typechecked
def type_checked_func(x: int, y: int) -> int:
    return x * y


@typechecked
def typeis_func(value: Any) -> TypeIs[int]:
    return value


@no_type_check
def non_type_checked_func(x: int, y: str) -> 6:
    return "foo"


@typeguard_ignore
def non_typeguard_checked_func(x: int, y: str) -> 6:
    return "foo"


class Metaclass(type):
    pass


@typechecked
class DummyClass(metaclass=Metaclass):
    bar: str
    baz: int

    def type_checked_method(self, x: int, y: int) -> int:
        return x * y

    @classmethod
    def type_checked_classmethod(cls, x: int, y: int) -> int:
        return x * y

    @staticmethod
    def type_checked_staticmethod(x: int, y: int) -> int:
        return x * y

    @classmethod
    def undocumented_classmethod(cls, x, y):
        pass

    @staticmethod
    def undocumented_staticmethod(x, y):
        pass

    @property
    def unannotated_property(self):
        return None


@typechecked
class NewForwardRefBase:
    def __new__(cls) -> "NewForwardRefBase":  # noqa: PYI034
        instance = super().__new__(cls)
        instance.class_name_resolved_to_base = (
            NewForwardRefBase.__name__ == "NewForwardRefBase"
        )
        instance.class_name_resolved_to_subclass = NewForwardRefBase is cls
        return instance


class NewForwardRefSub(NewForwardRefBase):
    pass


@typechecked
class BaseWithAnnotatedNew:
    # This regression requires an explicit reference to the defining class.
    def __new__(cls, other: "BaseWithAnnotatedNew") -> "BaseWithAnnotatedNew":  # noqa: PYI034
        instance = object.__new__(cls)
        instance.defining_class = BaseWithAnnotatedNew
        return instance

    def __init__(self, other) -> None:
        pass


class ChildWithAnnotatedNew(BaseWithAnnotatedNew):
    pass


@typechecked
class EnumWithAnnotatedNew(Enum):
    member = 1

    # This regression requires an explicit reference to the defining class.
    def __new__(cls, value: int) -> "EnumWithAnnotatedNew":  # noqa: PYI034
        instance = object.__new__(cls)
        instance._value_ = value
        return instance


def outer():
    @typechecked
    class Inner:
        def get_self(self) -> "Inner":
            return self

    def create_inner() -> "Inner":
        return Inner()

    return create_inner


@typechecked
class Outer:
    class Inner:
        pass

    def create_inner(self) -> "Inner":
        return Outer.Inner()

    @classmethod
    def create_inner_classmethod(cls) -> "Inner":
        return Outer.Inner()

    @staticmethod
    def create_inner_staticmethod() -> "Inner":
        return Outer.Inner()


@contextmanager
@typechecked
def dummy_context_manager() -> Generator[int, None, None]:
    yield 1


@overload
def overloaded_func(a: int) -> int: ...


@overload
def overloaded_func(a: str) -> str: ...


@typechecked
def overloaded_func(a: Union[str, int]) -> Union[str, int]:
    return a


@typechecked
def missing_return() -> int:
    pass


def get_inner_class() -> type:
    @typechecked
    class InnerClass:
        def get_self(self) -> "InnerClass":
            return self

    return InnerClass


def create_local_class_instance() -> object:
    class Inner:
        pass

    @typechecked
    def get_instance() -> "Inner":
        return instance

    instance = Inner()
    return get_instance()


@typechecked
async def async_func(a: int) -> str:
    return str(a)


@typechecked
def generator_func(yield_value: Any, return_value: Any) -> Generator[int, Any, str]:
    yield yield_value
    return return_value


@typechecked
async def asyncgen_func(yield_value: Any) -> AsyncGenerator[int, Any]:
    yield yield_value


@typechecked
def pep_604_union_args(
    x: "Callable[[], Literal[-1]] | Callable[..., Union[int, str]]",
) -> None:
    pass


@typechecked
def pep_604_union_retval(x: Any) -> "str | int":
    return x


@typechecked
def builtin_generic_collections(x: "list[set[int]]") -> Any:
    return x


@typechecked
def empty_tuple(x: "tuple[()]") -> Any:
    return x


@typechecked
def paramspec_function(func: P, args: P.args, kwargs: P.kwargs) -> None:
    pass


@typechecked
def aug_assign() -> int:
    x: int = 1
    x += 1
    return x


@typechecked
def multi_assign_single_value() -> Tuple[int, float, complex]:
    x: int
    y: float
    z: complex
    x = y = z = 6
    return x, y, z


@typechecked
def multi_assign_iterable() -> Tuple[Sequence[int], Sequence[float], Sequence[complex]]:
    x: Sequence[int]
    y: Sequence[float]
    z: Sequence[complex]
    x = y = z = [6, 7]
    return x, y, z


@typechecked
def unpacking_assign() -> Tuple[int, str]:
    x: int
    x, y = (1, "foo")
    return x, y


@typechecked
def unpacking_assign_single_item_tuple() -> str:
    x: str
    (x,) = ("foo",)
    return x


@typechecked
def unpacking_assign_nested_target() -> Tuple[int, int, int]:
    x: int
    ((a, b), x) = ((1, 2), 3)
    return a, b, x


@typechecked
def unpacking_assign_nested_target_mismatch() -> Tuple[int, int, str]:
    x: int
    ((a, b), x) = ((1, 2), "foo")
    return a, b, x


@typechecked
def unpacking_assign_list_target() -> Tuple[int, str]:
    x: int
    y: str
    [x, y] = [1, "foo"]
    return x, y


@typechecked
def unpacking_assign_list_target_mismatch() -> Tuple[str, int]:
    x: int
    y: str
    [x, y] = ["foo", 1]
    return x, y


@typechecked
def unpacking_assign_generator() -> Tuple[int, str]:
    def genfunc():
        yield 1
        yield "foo"

    x: int
    x, y = genfunc()
    return x, y


@typechecked
def unpacking_assign_chained() -> Tuple[int, str, Tuple[int, str]]:
    x: int
    x, y = z = (1, "foo")
    return x, y, z


@typechecked
def unpacking_assign_chained_dict() -> Tuple[str, str, Dict[str, int]]:
    x: str
    x, y = z = {"a": 1, "b": 2}
    return x, y, z


@typechecked
def unpacking_assign_chained_set() -> Tuple[int, Set[int]]:
    x: int
    (x,) = z = {1}
    return x, z


@typechecked
def unpacking_assign_star_with_annotation() -> Tuple[int, List[bytes], str]:
    x: int
    z: str
    x, *y, z = (1, b"abc", b"bah", "foo")
    return x, y, z


@typechecked
def unpacking_assign_star_no_annotation(value: Any) -> Tuple[int, List[bytes], str]:
    x: int
    y: List[bytes]
    z: str
    x, *y, z = value
    return x, y, z


@typechecked
def attribute_assign_unpacking(obj: DummyClass) -> None:
    obj.bar, obj.baz = "foo", 123123


@typechecked(forward_ref_policy=ForwardRefPolicy.ERROR)
def override_forward_ref_policy(value: "NonexistentType") -> None:  # noqa: F821
    pass


@typechecked(typecheck_fail_callback=lambda exc, memo: print(exc))
def override_typecheck_fail_callback(value: int) -> None:
    pass


@typechecked(collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS)
def override_collection_check_strategy(value: List[int]) -> None:
    pass


@typechecked(typecheck_fail_callback=lambda exc, memo: print(exc))
class OverrideClass:
    def override_typecheck_fail_callback(self, value: int) -> None:
        pass

    class Inner:
        @typechecked
        def override_typecheck_fail_callback(self, value: int) -> None:
            pass


@typechecked
def typed_variable_args(
    *args: str, **kwargs: int
) -> Tuple[Tuple[str, ...], Dict[str, int]]:
    return args, kwargs


@typechecked
def guarded_type_hint_plain(x: "Imaginary") -> "Imaginary":
    y: Imaginary = x
    return y


@typechecked
def guarded_type_hint_class_and_else(
    x: "RuntimeFallbackType",
) -> Dict[str, int]:
    args: ImaginaryArgs = {"x": 1, "y": 2}
    return args


@typechecked
def takes_stubbed_then_defined(x: StubbedThenDefined) -> StubbedThenDefined:
    return x


@typechecked
def guarded_type_hint_subscript_toplevel(x: "Imaginary[int]") -> "Imaginary[int]":
    y: Imaginary[int] = x
    return y


@typechecked
def guarded_type_hint_subscript_nested(
    x: List["Imaginary[int]"],
) -> List["Imaginary[int]"]:
    y: List[Imaginary[int]] = x
    return y


@typechecked
def literal(x: Literal["foo"]) -> Literal["foo"]:
    y: Literal["foo"] = x
    return y


@typechecked
def literal_in_union(x: Union[Literal["foo"],]) -> Literal["foo"]:
    y: Literal["foo"] = x
    return y


@typechecked
def typevar_forwardref(x: Type[T]) -> T:
    return x()


def never_called(x: List["NonExistentType"]) -> List["NonExistentType"]:  # noqa: F821
    """Regression test for #335."""
    return x


# Regression test for #536 - forward reference evaluation on Python 3.14
class ModuleLocalClass:
    """A class only available in this module's namespace, not the caller's."""


# Regression test for #618 - in import-hook mode the injected imports live at
# module level but are referenced from inside functions, so a name a function
# binds locally must not collide with them.
@typechecked
def injected_name_shadowed_by_assignment(x: int) -> int:
    TypeCheckMemo = 5  # noqa: F841
    return x


@typechecked
def injected_name_shadowed_by_except(x: int) -> int:
    try:
        raise ValueError
    except ValueError as TypeCheckMemo:  # noqa: F841
        pass

    return x


@typechecked
def injected_check_function_shadowed(x: int) -> int:
    check_argument_types_internal = 5  # noqa: F841
    return x


class TypedDictWithForwardRef(TypedDict):
    x: "ModuleLocalClass"


# Regression tests for #586 -- checking annotated locals bound by "for" and "with"
# targets, not just plain assignments.
@typechecked
def for_loop_binding(values: list) -> list:
    value: int
    seen = []
    # Keep the annotated loop target so the transformer can instrument it.
    for value in values:
        seen.append(value)  # noqa: PERF402

    return seen


@typechecked
async def async_for_loop_binding(values) -> list:
    value: int
    seen = []
    # The annotated async loop target is the subject of this regression test.
    async for value in values:
        seen.append(value)  # noqa: PERF401

    return seen


@typechecked
def for_loop_unpacking_binding(pairs: list) -> list:
    value: int
    rest: list
    seen = []
    for value, *rest in pairs:
        seen.append((value, rest))

    return seen


@typechecked
def for_loop_later_annotation(values: list):
    """The annotation is written inside the loop body, so it must not apply
    retroactively to the loop target itself."""
    for value in values:
        value: int

    return value


@contextmanager
def recording_manager(events: list, name: str, value: Any, suppress: bool = False):
    events.append((name, "enter"))
    try:
        yield value
    except BaseException as exc:
        events.append((name, "exit", type(exc)))
        if suppress:
            return
        raise
    else:
        events.append((name, "exit", None))


@asynccontextmanager
async def async_recording_manager(
    events: list, name: str, value: Any, suppress: bool = False
):
    events.append((name, "enter"))
    try:
        yield value
    except BaseException as exc:
        events.append((name, "exit", type(exc)))
        if suppress:
            return
        raise
    else:
        events.append((name, "exit", None))


@typechecked
def with_binding(first, second) -> tuple:
    value: int
    other: str
    with first as value, second as other:
        pass

    return value, other


@typechecked
async def async_with_binding(first, second) -> tuple:
    value: int
    other: str
    async with first as value, second as other:
        pass

    return value, other


@typechecked
def for_loop_attribute_target_binding(obj: DummyClass, values: list) -> None:
    """A non-``Name`` loop target (here, an attribute target) can't be looked up in
    the annotated-locals table, so it must be left uninstrumented rather than
    crashing the transformer."""
    for obj.bar in values:
        pass


# Module-level "for" and "with" targets must not be instrumented -- only
# function-local bindings are checked.
value: int
for value in ["not an int, but this is module scope"]:  # noqa: B007
    pass


class ClassWithNestedEnum:
    class NestedEnum(Enum):
        value = 1

    def __init__(self, value: NestedEnum = NestedEnum.value) -> None:
        self.value = value


class ClassWithLateNestedEnum:
    def __init__(self, value: "NestedEnum") -> None:
        self.value = value

    class NestedEnum(Enum):
        value = 1


@typechecked
def unpacking_assign_reusable(source):
    x: int
    x, y = z = source
    return x, y, z


@typechecked
def unpacking_assign_chained_star(source, output):
    x: int
    output[0] = x, *rest = source
    return x, rest


@typechecked
def unpacking_assign_leading_star(source):
    last: int
    *prefix, last = source
    return prefix, last


@typechecked
def unpacking_assign_chained_view(row):
    x: int
    row["all"] = x, y = row.values()
    return x, y


class TypedDictWithNestedForwardRef(TypedDict):
    items: list["ModuleLocalClass"]
