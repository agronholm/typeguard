from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated

from typing_extensions import Unpack

from typeguard import typechecked

if TYPE_CHECKING:
    type GuardedAlias = list[int]

type Cyclic = Cyclic
# TypeAliasType cannot be unpacked with a star on Python 3.12 and 3.13.
type RecursivePack = tuple[Unpack[RecursivePack]]  # noqa: UP044
type GrowingPack[T] = tuple[Unpack[GrowingPack[list[T]]]]  # noqa: UP044
type LeftPack = tuple[Unpack[RightPack]]  # noqa: UP044
type RightPack = tuple[Unpack[LeftPack]]  # noqa: UP044
type Indirect = Annotated[Link, "meta"]
type Link = Indirect
type Foo = list[int]
type Boxed[T] = list[T]
type Recursive[T] = list[Recursive[T]]
type Identity[T] = T
type Growing[T] = Growing[list[T]]
type MutualA[T] = MutualB[list[T]]
type MutualB[T] = MutualA[list[T]]
type WrappedGrowing[T] = Annotated[WrappedGrowing[list[T]], "tag"]
type RecursiveChoice[T] = RecursiveChoice[T] | T
type FiniteChoice[T] = T | str
type GrowingChoice[T] = T | GrowingChoice[list[T]]
type GrowingIndirect[T] = Identity[GrowingIndirect[list[T]]]


@typechecked
def func_using_guarded_type_alias(x: "GuardedAlias") -> object:
    y: GuardedAlias = x
    return y


@typechecked
def func_using_type_alias(x: Foo) -> int:
    return x[0]


@typechecked
def func_using_parametrized_type_alias(x: Boxed[int]) -> int:
    return x[0]


@typechecked
def func_using_type_of_type_alias(x: type[Foo]) -> type:
    return x


@typechecked
class ParametrizedClass[T]:
    def method(self, x: T, y: str) -> T:
        return x


@typechecked
def parametrized_func[T](x: T, y: str) -> T:
    return x


@typechecked
def bound_type_param_func[T: int](x: T) -> T:
    return x


@typechecked
def type_param_class_func[T](x: type[T]) -> T:
    return x()


@typechecked
def param_spec_func[**P, T](
    func: Callable[P, T], *args: P.args, **kwargs: P.kwargs
) -> T:
    return func(*args, **kwargs)


@typechecked
def type_var_tuple_func[*Ts](x: tuple[*Ts]) -> tuple[*Ts]:
    return x


@typechecked
class BoundParametrizedClass[T: int]:
    def method(self, x: T) -> T:
        return x

    def shadowing_method[T: str](self, x: T) -> T:
        return x


class PartiallyInstrumentedClass[T: int]:
    @typechecked
    def method(self, x: T) -> T:
        return x
