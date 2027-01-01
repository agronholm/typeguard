from __future__ import annotations

import builtins
import collections
import contextlib
import functools
import inspect
import types
import typing
from collections import abc
from types import UnionType
from typing import (
    Annotated,
    Any,
    Callable,
    Literal,
    NewType,
    TypeVar,
    Union,
    get_type_hints,
)

from typing_extensions import (
    NoExtraItems,
    NotRequired,
    ReadOnly,
    Required,
    get_args,
    get_origin,
    is_typeddict,
)

from ._checkers import (
    _generic_field_bindings,
    _hashable_alias_args,
    _iter_unpacked_args,
    _never_types,
    _substitute_type_parameters,
    substitute_type_alias_args,
    type_alias_types,
)
from ._exceptions import TypeCheckError
from ._memo import TypeCheckMemo
from ._utils import evaluate_forwardref

_Key = tuple[int, tuple[Any, ...]]


def _key(annotation: Any) -> _Key:
    # Each substitution can recreate a parametrized alias. Using the alias
    # alone would reject legitimate nesting such as Identity[Identity[int]].
    origin = get_origin(annotation)
    if type(origin) in type_alias_types:
        return id(origin), _hashable_alias_args(get_args(annotation))

    return id(annotation), ()


def _normalize(annotation: Any) -> Any:
    seen: set[_Key] = set()
    while True:
        origin = get_origin(annotation)
        if origin is Annotated:
            annotation = get_args(annotation)[0]
            continue

        alias = origin if type(origin) in type_alias_types else annotation
        if type(alias) not in type_alias_types:
            break

        key = _key(annotation)
        # A growing alias such as A[T] = A[list[T]] never repeats a key.
        if key in seen or len(seen) >= 64:
            raise TypeError("cannot compare recursive aliases")

        seen.add(key)
        annotation = (
            substitute_type_alias_args(alias, get_args(annotation))
            if origin is alias
            else alias.__value__
        )

    if annotation is None:
        return type(None)
    if isinstance(annotation, TypeVar):
        if annotation.__constraints__:
            return Union[annotation.__constraints__]
        return annotation.__bound__ or Any

    if (
        annotation is not Any
        and annotation not in _never_types
        and not isinstance(annotation, (type, NewType))
        and get_origin(annotation) is None
    ):
        raise TypeError(f"expected a resolved type annotation, got {annotation!r}")

    return annotation


def _variance(origin: type, count: int) -> tuple[int, ...]:
    if origin is abc.Mapping:
        return (0, 1)
    if origin in (abc.Coroutine, abc.Generator):
        return (1, -1, 1)
    if origin is abc.AsyncGenerator:
        return (1, -1)
    if origin in (
        abc.Sequence,
        abc.Iterable,
        abc.Iterator,
        abc.Collection,
        abc.Set,
        abc.AsyncIterable,
        abc.AsyncIterator,
        abc.Awaitable,
        abc.Reversible,
        abc.KeysView,
        abc.ValuesView,
        abc.ItemsView,
        contextlib.AbstractContextManager,
        contextlib.AbstractAsyncContextManager,
        frozenset,
        type,
    ):
        return (1,) * count

    params = getattr(origin, "__parameters__", ())
    if len(params) == count:
        return tuple(
            1 if param.__covariant__ else -1 if param.__contravariant__ else 0
            for param in params
        )

    return (0,) * count


class _TypedDictItem(typing.NamedTuple):
    hint: Any
    required: bool
    readonly: bool


_OPEN_ITEMS = _TypedDictItem(object, False, True)


def _typeddict_item(
    hint: Any, bindings: dict[Any, Any], required: bool, readonly: bool
) -> _TypedDictItem:
    # Postponed annotations may hide qualifiers from the class's key sets.
    while (origin := get_origin(hint)) in (Annotated, NotRequired, ReadOnly, Required):
        if origin is NotRequired:
            required = False
        elif origin is Required:
            required = True
        elif origin is ReadOnly:
            readonly = True
        hint = get_args(hint)[0]

    return _TypedDictItem(
        _substitute_type_parameters(hint, bindings), required, readonly
    )


def _inherited_extra_items(
    cls: type, bindings: dict[Any, Any], memo: TypeCheckMemo
) -> _TypedDictItem | None:
    for base in vars(cls).get("__orig_bases__", ()):
        if is_typeddict(get_origin(base) or base):
            parent = _substitute_type_parameters(base, bindings)
            _, extra = _typeddict_fields(parent, memo)
            if extra != _OPEN_ITEMS:
                return extra

    return _OPEN_ITEMS


def _typeddict_fields(
    annotation: Any, memo: TypeCheckMemo | None
) -> tuple[dict[str, _TypedDictItem], _TypedDictItem | None]:
    cls = get_origin(annotation) or annotation
    extra = getattr(cls, "__extra_items__", NoExtraItems)
    try:
        try:
            hints = get_type_hints(cls, include_extras=True)
        except NameError:
            if memo is None:
                raise
            # A class check may have access to names from an enclosing function.
            hints = get_type_hints(cls, localns=memo.locals, include_extras=True)

        if memo is None:
            memo = TypeCheckMemo({}, {})
        if isinstance(extra, str):
            extra = typing.ForwardRef(extra, module=cls.__module__)
        if isinstance(extra, typing.ForwardRef):
            extra = evaluate_forwardref(extra, memo)
    except NameError as exc:
        raise TypeError(
            f"expected a resolved type annotation, got {annotation!r}"
        ) from exc

    bindings, extra_bindings = _generic_field_bindings(cls, get_args(annotation), memo)
    readonly = getattr(cls, "__readonly_keys__", ())
    fields = {
        key: _typeddict_item(
            hint, bindings.get(key, {}), key in cls.__required_keys__, key in readonly
        )
        for key, hint in hints.items()
    }

    # An open TypedDict permits undeclared values of unknown type. A closed
    # one rules them out entirely (including extra_items=Never).
    closed = getattr(cls, "__closed__", None)
    if closed:
        return fields, None
    if extra is NoExtraItems:
        # TypedDict records only the options given on this class. Inherit
        # the parent's policy unless this class explicitly sets closed=False.
        if closed is None:
            return fields, _inherited_extra_items(cls, extra_bindings, memo)

        return fields, _OPEN_ITEMS

    item = _typeddict_item(extra, extra_bindings, False, False)
    return fields, None if item.hint in _never_types else item


class _TypeComparison:
    def __init__(self, strict: bool, memo: TypeCheckMemo | None = None):
        self.strict = strict
        self.memo = memo
        self.active: set[tuple[_Key, _Key]] = set()

    def compare(self, source: Any, target: Any) -> bool:
        # Remember only active pairs, not all previous comparisons. The
        # same type can legitimately occur more than once in a tuple.
        key = (_key(source), _key(target))
        if key in self.active or len(self.active) >= 64:
            raise TypeError("cannot compare recursive annotations")

        self.active.add(key)
        try:
            return self._compare(source, target)
        finally:
            self.active.remove(key)

    def _callable_args(self, source: tuple[Any, ...], target: tuple[Any, ...]) -> bool:
        params, result = source
        expected, required = target
        if not self.compare(result, required):
            return False

        if expected is Ellipsis:
            return True
        if params is Ellipsis:
            return not self.strict
        if not isinstance(params, list) or not isinstance(expected, list):
            raise TypeError("cannot compare unresolved callable parameters")

        # A supplied callable must accept every argument allowed by the target.
        return len(params) == len(expected) and all(
            self.compare(want, actual) for actual, want in zip(params, expected)
        )

    @staticmethod
    def _tuple_fields(args: tuple[Any, ...]) -> tuple[tuple[Any, ...], int | None]:
        """Flatten fixed unpacks and locate the optional variadic field."""
        # Python 3.10 represents typing.Tuple[()] with one empty argument.
        if args == ((),):
            return (), None
        if len(args) == 2 and args[1] is Ellipsis:
            return args[:1], 0

        try:
            expanded = list(_iter_unpacked_args(args))
        except TypeCheckError as exc:
            raise TypeError(str(exc)) from exc

        fields = tuple(hint for hint, _ in expanded)
        packs = [i for i, (_, variadic) in enumerate(expanded) if variadic]
        if len(packs) > 1:
            raise TypeError("cannot bind multiple variadic tuple packs")
        return fields, packs[0] if packs else None

    def _tuple_args(self, source: tuple[Any, ...], target: tuple[Any, ...]) -> bool:
        source, src_pack = self._tuple_fields(source)
        target, dst_pack = self._tuple_fields(target)
        if dst_pack == 0 and len(target) == 1:
            return all(self.compare(item, target[0]) for item in source)
        if src_pack is not None and dst_pack is None:
            return False

        # The target has len(target) - 1 fixed fields if it has a pack.
        # Once the source pack is longer, it overlaps the target pack and
        # additional items only repeat comparisons already made.
        for count in range(1 if src_pack is None else len(target) + 1):
            actual = source
            if src_pack is not None:
                actual = (
                    source[:src_pack]
                    + (source[src_pack],) * count
                    + source[src_pack + 1 :]
                )

            expected = target
            if dst_pack is not None:
                size = len(actual) - len(target) + 1
                if size < 0:
                    return False

                expected = (
                    target[:dst_pack]
                    + (target[dst_pack],) * size
                    + target[dst_pack + 1 :]
                )

            if len(actual) != len(expected) or not all(
                self.compare(item, want) for item, want in zip(actual, expected)
            ):
                return False

        return True

    def _compare_named_tuple(
        self, source: Any, dest: Any, expected: tuple[Any, ...]
    ) -> bool | None:
        cls = get_origin(source) or source
        if not (
            inspect.isclass(cls)
            and issubclass(cls, tuple)
            and isinstance(getattr(cls, "_fields", None), tuple)
        ):
            return None
        if dest is not tuple and dest not in (
            abc.Iterable,
            abc.Collection,
            abc.Sequence,
            abc.Reversible,
        ):
            return None
        # A subclass can add annotations that are not part of the tuple.
        # Resolve the original fields without evaluating unrelated attributes.
        owner = next((base for base in cls.__mro__ if "_fields" in vars(base)), cls)
        memo = self.memo or TypeCheckMemo({}, {})
        try:
            try:
                hints = get_type_hints(owner)
            except NameError:
                if self.memo is None:
                    raise
                hints = get_type_hints(owner, localns=memo.locals)
        except NameError as exc:
            raise TypeError(
                f"expected a resolved type annotation, got {source!r}"
            ) from exc

        bindings, _ = _generic_field_bindings(cls, get_args(source), memo)
        fields = tuple(
            _substitute_type_parameters(hints.get(name, Any), bindings.get(name, {}))
            for name in getattr(cls, "_fields", ())
        )
        if dest is tuple:
            return self._tuple_args(fields, expected)
        return len(expected) == 1 and all(
            self.compare(field, expected[0]) for field in fields
        )

    def _compare_args(self, source: Any, target: Any) -> bool:  # noqa: C901
        src = get_origin(source) or source
        dest = get_origin(target) or target
        args = get_args(source)
        expected = get_args(target)
        if not expected and not (
            dest is tuple and target is not tuple and target is not typing.Tuple
        ):
            return True

        if is_typeddict(src):
            # TypedDict keys are always strings.
            if dest in (abc.Iterable, abc.Collection, abc.Reversible):
                return len(expected) == 1 and self.compare(str, expected[0])
            if dest is abc.Mapping and len(expected) == 2:
                key, value = expected
                # Mapping keys are invariant, unlike the elements of Iterable.
                if not (self.compare(str, key) and self.compare(key, str)):
                    return False
                if value is object or value is Any:
                    return True

                # Open TypedDicts can carry additional values of type object.
                fields, extra = _typeddict_fields(source, self.memo)
                return (extra is None or self.compare(extra.hint, value)) and all(
                    self.compare(item.hint, value) for item in fields.values()
                )

        named_tuple = self._compare_named_tuple(source, dest, expected)
        if named_tuple is not None:
            return named_tuple

        # These concrete sequences have a known item type even when the
        # source has no type arguments.
        if src is str:
            args = (str,)
        elif src in (bytes, bytearray, range):
            args = (int,)

        if not args and not (
            src is tuple and source is not tuple and source is not typing.Tuple
        ):
            return not self.strict

        if dest is abc.Callable:
            if src is type:
                # A constructor produces an instance of the given class.
                # Its type argument says nothing about the parameters.
                return self._callable_args((Ellipsis, args[0]), expected)
            if src is not abc.Callable:
                # A callable object's generic parameters need not describe
                # its __call__ signature.
                return not self.strict

            return self._callable_args(args, expected)
        if dest is tuple:
            return self._tuple_args(args, expected)
        if src is tuple:
            return self._tuple_args(args, (expected[0], Ellipsis))

        if src is collections.Counter and len(args) == 1 and len(expected) == 2:
            # Counter[T] is a mapping of T to int, so it carries the value
            # type implicitly when compared against a two-argument mapping.
            args = (args[0], int)
        elif src is abc.ItemsView and len(args) == 2 and len(expected) == 1:
            # ItemsView[K, V] iterates over (K, V) pairs when compared
            # against a one-argument collection of items.
            args = (types.GenericAlias(tuple, args),)
        elif issubclass(src, abc.Mapping) and not issubclass(dest, abc.Mapping):
            args = args[:1]
        elif src is abc.Coroutine and dest is abc.Awaitable:
            args = args[-1:]
        elif src in (abc.Generator, abc.AsyncGenerator) and src is not dest:
            args = args[:1]

        if len(args) != len(expected):
            return False

        for actual, requested, variance in zip(
            args, expected, _variance(dest, len(args))
        ):
            if variance >= 0 and not self.compare(actual, requested):
                return False
            if variance <= 0 and not self.compare(requested, actual):
                return False

        return True

    def _literal_matches(self, value: Any, target: Any) -> bool:
        target = _normalize(target)
        if get_origin(target) is Literal:
            return any(
                type(value) is type(item) and value == item for item in get_args(target)
            )

        return self.compare(type(value), target)

    def _compare_item(
        self, actual: _TypedDictItem | None, expected: _TypedDictItem
    ) -> bool:
        if actual is None:
            return expected.readonly and not expected.required
        if expected.required and not actual.required:
            return False
        if expected.readonly:
            return self.compare(actual.hint, expected.hint)

        # A caller may replace a mutable item, and delete it when optional.
        return (
            not actual.readonly
            and actual.required == expected.required
            and self.compare(actual.hint, expected.hint)
            and self.compare(expected.hint, actual.hint)
        )

    def _compare_typed_dicts(self, source: Any, target: Any) -> bool:
        if not is_typeddict(get_origin(source) or source):
            return False

        actual, source_extra = _typeddict_fields(source, self.memo)
        expected, target_extra = _typeddict_fields(target, self.memo)
        for key, item in expected.items():
            if not self._compare_item(actual.get(key, source_extra), item):
                return False

        if target_extra is None:
            return source_extra is None and actual.keys() <= expected.keys()

        return self._compare_item(source_extra, target_extra) and all(
            self._compare_item(actual[key], target_extra)
            for key in actual.keys() - expected.keys()
        )

    def _compare(self, source: Any, target: Any) -> bool:  # noqa: C901
        source = _normalize(source)
        target = _normalize(target)
        if (
            source is target
            or target is Any
            or target is object
            or source in _never_types
        ):
            return True

        if get_origin(source) in (Union, UnionType):
            return all(self.compare(item, target) for item in get_args(source))
        if get_origin(target) in (Union, UnionType):
            if get_origin(source) is Literal:
                return all(
                    any(
                        self._literal_matches(value, option)
                        for option in get_args(target)
                    )
                    for value in get_args(source)
                )

            return any(self.compare(source, item) for item in get_args(target))
        if source is Any:
            return not self.strict
        if target in _never_types:
            return False

        if isinstance(source, NewType):
            return self.compare(source.__supertype__, target)
        if isinstance(target, NewType):
            return False
        if get_origin(source) is Literal:
            return all(self._literal_matches(x, target) for x in get_args(source))
        if get_origin(target) is Literal:
            return False

        origin = get_origin(source) or source
        required = get_origin(target) or target
        if is_typeddict(required):
            return self._compare_typed_dicts(source, target)
        if required is float and issubclass(origin, int):
            return True
        if required is complex and issubclass(origin, (int, float)):
            return True

        return issubclass(origin, required) and self._compare_args(source, target)


def is_type_compatible(source: Any, target: Any, *, strict: bool = False) -> bool:
    """
    Return whether a value described by *source* is assignable to *target*.

    Pass resolved annotations, not values. This checks nominal inheritance, unions,
    literals and common parameterized types, respecting variance. It does not infer
    type variables across multiple arguments or check annotation metadata.

    :param source: the type of the available value
    :param target: the type accepted by the consumer
    :param strict: require an unknown source to satisfy the target for every value
    :raises TypeError: if the annotations cannot be compared
    """
    return _TypeComparison(strict).compare(source, target)


def _unwrap_partial(value: Any) -> Any:
    while isinstance(value, functools.partial):
        value = value.func

    return value


def _implementation(value: Any) -> Any:
    return value if inspect.isroutine(value) else value.__call__


def functions_compatible(
    producer: Callable[..., Any], consumer: Callable[..., Any], *, strict: bool = False
) -> bool:
    """
    Check whether the producer's result can be the consumer's sole positional argument.

    Neither function is called. Only use this with trusted annotations, which
    :func:`typing.get_type_hints` may evaluate. A missing annotation counts as
    :data:`typing.Any`.

    :param strict: pass through to :func:`is_type_compatible`
    """
    if not callable(producer) or not callable(consumer):
        raise TypeError("expected two callables")

    signature = inspect.signature(consumer)
    try:
        bound = signature.bind(object())
    except TypeError:
        return False

    # Bind the actual partial before reading hints from its implementation.
    # A partial's __call__ wrapper does not carry the original annotations.
    param = next(iter(bound.arguments))
    producer = _unwrap_partial(producer)
    consumer = _unwrap_partial(consumer)
    if inspect.isclass(producer):
        result: Any = producer
    else:
        source = _implementation(producer)
        result = get_type_hints(source).get("return", Any)
        if inspect.iscoroutinefunction(source):
            result = abc.Coroutine[Any, Any, result]

    if inspect.isclass(consumer):
        sink = consumer.__init__
    else:
        sink = _implementation(consumer)

    expected = get_type_hints(sink).get(param, Any)
    return is_type_compatible(result, expected, strict=strict)


def _annotation(value: Any, annotation: Any, where: str) -> Any:
    if isinstance(annotation, str):
        # Resolve simple names without evaluating arbitrary string expressions
        # on a callable received as an argument.
        namespace = getattr(value, "__globals__", {})
        if annotation == "None":
            return type(None)

        annotation = namespace.get(
            annotation, vars(builtins).get(annotation, inspect.Parameter.empty)
        )

    if annotation is inspect.Parameter.empty:
        raise TypeCheckError(f"has a missing or unresolved {where} annotation")

    return annotation


def _require_compatible(source: Any, target: Any, where: str) -> None:
    try:
        if is_type_compatible(source, target, strict=True):
            return
    except TypeError as exc:
        raise TypeCheckError(f"has an unresolved {where} annotation") from exc

    raise TypeCheckError(f"has an incompatible {where} annotation")


_UNSPECIFIED = object()


def _check_positional_types(
    function: Any, signature: inspect.Signature, arguments: list[Any]
) -> None:
    expected = iter(arguments)
    for param in signature.parameters.values():
        if param.kind is inspect.Parameter.VAR_POSITIONAL:
            types = list(expected)
        elif param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            try:
                types = [next(expected)]
            except StopIteration:
                break
        else:
            continue

        for argument in types:
            if argument is not _UNSPECIFIED:
                where = f"argument {param.name!r}"
                actual = _annotation(function, param.annotation, where)
                _require_compatible(argument, actual, where)


def _check_packed_types(
    function: Any, signature: inspect.Signature, arguments: list[Any]
) -> None:
    expanded = list(_iter_unpacked_args(arguments))
    types = [item for item, _ in expanded]
    packs = [index for index, (_, variadic) in enumerate(expanded) if variadic]
    if not packs:
        return _check_positional_types(function, signature, types)

    if len(packs) > 1:
        raise TypeCheckError("cannot bind multiple variadic argument packs")

    index = packs[0]
    prefix, pack, suffix = types[:index], types[index], types[index + 1 :]
    # Once the suffix has reached *args, longer packs only repeat the same
    # comparisons. A concrete element type must work for every length.
    slots = [
        param
        for param in signature.parameters.values()
        if param.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if pack is not Any:
        for length in range(max(0, len(slots) - len(prefix)) + 2):
            supplied = prefix + [pack] * length + suffix
            _check_positional_types(function, signature, supplied)
        return

    # An unbound TypeVarTuple only needs one possible binding. Its elements
    # have no constraints, but the prefix and suffix still do.
    required = sum(param.default is inspect.Parameter.empty for param in slots)
    minimum = max(0, required - len(prefix) - len(suffix))
    maximum = max(minimum, len(slots) - len(prefix))
    has_star = any(
        p.kind is inspect.Parameter.VAR_POSITIONAL
        for p in signature.parameters.values()
    )
    if not has_star:
        maximum -= len(suffix)

    for length in range(minimum, maximum + 1):
        try:
            supplied = prefix + [_UNSPECIFIED] * length + suffix
            _check_positional_types(function, signature, supplied)
            return
        except TypeCheckError:
            if length == maximum:
                raise


def check_callable_annotations(
    value: Any, signature: inspect.Signature, arguments: Any, result: Any
) -> None:
    value = _unwrap_partial(value)
    function = value.__init__ if inspect.isclass(value) else _implementation(value)
    if isinstance(arguments, list):
        _check_packed_types(function, signature, arguments)

    if result is Any:
        return

    if inspect.isclass(value):
        actual_result: Any = value
    else:
        actual_result = _annotation(function, signature.return_annotation, "return")
        if inspect.iscoroutinefunction(function):
            actual_result = abc.Coroutine[Any, Any, actual_result]

    _require_compatible(actual_result, result, "return")
