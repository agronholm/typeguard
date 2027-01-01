from __future__ import annotations

import ast
import builtins
import collections.abc
import inspect
import re
import sys
import types
import typing
import warnings
from collections.abc import (
    Mapping,
    MutableMapping,
    MutableSequence,
    MutableSet,
    Sequence,
)
from enum import Enum
from inspect import Parameter, isclass
from io import BufferedIOBase, IOBase, RawIOBase, TextIOBase
from itertools import zip_longest
from tempfile import SpooledTemporaryFile
from textwrap import dedent, indent
from types import MethodWrapperType, UnionType
from typing import (
    IO,
    AbstractSet,
    Annotated,
    Any,
    BinaryIO,
    Callable,
    ChainMap,
    Collection,
    Counter,
    DefaultDict,
    Dict,
    Final,
    ForwardRef,
    ItemsView,
    KeysView,
    List,
    Match,
    NewType,
    OrderedDict,
    Pattern,
    Reversible,
    Set,
    TextIO,
    Tuple,
    Type,
    TypeGuard,
    TypeVar,
    Union,
    ValuesView,
)
from typing import (
    Iterable as TypingIterable,
)
from unittest.mock import Mock
from weakref import WeakKeyDictionary

import typing_extensions

# Must use this because typing.is_typeddict does not recognize
# TypedDict from typing_extensions, and as of version 4.12.0
# typing_extensions.TypedDict is different from typing.TypedDict
# on all versions.
from typing_extensions import is_typeddict

from ._config import ForwardRefPolicy
from ._exceptions import TypeCheckError, TypeHintWarning
from ._memo import TypeCheckMemo
from ._mock import _check_mock, _mock_extractors
from ._utils import evaluate_forwardref, get_stacklevel, get_type_name, qualified_name

if sys.version_info >= (3, 16):
    from tempfile import TemporaryFileWrapper
else:
    from tempfile import _TemporaryFileWrapper as TemporaryFileWrapper

if sys.version_info >= (3, 15):
    from typing import NoExtraItems
else:
    from typing_extensions import NoExtraItems

if sys.version_info >= (3, 13):
    from typing import ReadOnly
else:
    from typing_extensions import ReadOnly

if sys.version_info >= (3, 11):
    from typing import (
        NotRequired,
        Required,
        TypeAlias,
        get_args,
        get_origin,
    )

    SubclassableAny = Any
else:
    from typing_extensions import Any as SubclassableAny
    from typing_extensions import (
        NotRequired,
        Required,
        TypeAlias,
        get_args,
        get_origin,
    )

from importlib.metadata import entry_points
from typing import ParamSpec

TypeCheckerCallable: TypeAlias = Callable[
    [Any, Any, Tuple[Any, ...], TypeCheckMemo], Any
]
TypeCheckLookupCallback: TypeAlias = Callable[
    [Any, Tuple[Any, ...], Tuple[Any, ...]], TypeCheckerCallable | None
]

checker_lookup_functions: list[TypeCheckLookupCallback] = []
generic_alias_types: tuple[type, ...] = (
    type(List),
    type(List[Any]),
    types.GenericAlias,
)

# Sentinel
_missing = object()

# PEP 661 sentinel type instances (typing_extensions.Sentinel, built-in sentinel in 3.15+)
_sentinel_types: tuple[type, ...] = (typing_extensions.Sentinel,)
if sys.version_info >= (3, 15):
    _sentinel_types += (builtins.sentinel,)

_never_types: tuple[Any, ...] = (typing.NoReturn, typing_extensions.Never)
if sys.version_info >= (3, 11):
    _never_types += (typing.Never,)

# Lifted from mypy.sharedparse
BINARY_MAGIC_METHODS = {
    "__add__",
    "__and__",
    "__cmp__",
    "__divmod__",
    "__div__",
    "__eq__",
    "__floordiv__",
    "__ge__",
    "__gt__",
    "__iadd__",
    "__iand__",
    "__idiv__",
    "__ifloordiv__",
    "__ilshift__",
    "__imatmul__",
    "__imod__",
    "__imul__",
    "__ior__",
    "__ipow__",
    "__irshift__",
    "__isub__",
    "__itruediv__",
    "__ixor__",
    "__le__",
    "__lshift__",
    "__lt__",
    "__matmul__",
    "__mod__",
    "__mul__",
    "__ne__",
    "__or__",
    "__pow__",
    "__radd__",
    "__rand__",
    "__rdiv__",
    "__rfloordiv__",
    "__rlshift__",
    "__rmatmul__",
    "__rmod__",
    "__rmul__",
    "__ror__",
    "__rpow__",
    "__rrshift__",
    "__rshift__",
    "__rsub__",
    "__rtruediv__",
    "__rxor__",
    "__sub__",
    "__truediv__",
    "__xor__",
}


class CheckSignature:
    """
    Optional metadata for :class:`typing.Annotated` to check the parameter
    and return annotations of a :class:`typing.Callable`.
    """


def _check_callable_annotations(
    value: Any, origin_type: Any, args: tuple[Any, ...], memo: TypeCheckMemo
) -> None:
    check_callable(value, origin_type, args, memo, check_annotations=True)


def check_callable(  # noqa: C901
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
    *,
    check_annotations: bool = False,
) -> None:
    if not callable(value):
        raise TypeCheckError("is not callable")

    if args:
        try:
            if check_annotations and sys.version_info >= (3, 14):
                from annotationlib import Format

                # Unresolved names in unchecked positions must not prevent
                # inspecting the rest of the signature.
                signature = inspect.signature(
                    value, annotation_format=Format.FORWARDREF
                )
            else:
                signature = inspect.signature(value)
        except NameError as exc:
            if check_annotations:
                raise TypeCheckError("has an unresolved annotation") from exc

            raise
        except (TypeError, ValueError) as exc:
            if check_annotations:
                raise TypeCheckError("has no inspectable signature") from exc

            return

        argument_types = args[0]
        if isinstance(argument_types, list) and not any(
            type(item) is ParamSpec for item in argument_types
        ):
            # The callable must not have keyword-only arguments without defaults
            unfulfilled_kwonlyargs = [
                param.name
                for param in signature.parameters.values()
                if param.kind == Parameter.KEYWORD_ONLY
                and param.default is Parameter.empty
            ]
            if unfulfilled_kwonlyargs:
                raise TypeCheckError(
                    f"has mandatory keyword-only arguments in its declaration: "
                    f"{', '.join(unfulfilled_kwonlyargs)}"
                )

            num_positional_args = num_mandatory_pos_args = 0
            has_varargs = False
            for param in signature.parameters.values():
                if param.kind in (
                    Parameter.POSITIONAL_ONLY,
                    Parameter.POSITIONAL_OR_KEYWORD,
                ):
                    num_positional_args += 1
                    if param.default is Parameter.empty:
                        num_mandatory_pos_args += 1
                elif param.kind == Parameter.VAR_POSITIONAL:
                    has_varargs = True

            # Expand any unpacked tuple or TypeVarTuple (PEP 646) into the number of
            # arguments that are always passed and the variadic part, if there is one
            num_expected_args = 0
            variadic_type: Any = _missing
            for argument, variadic in _iter_unpacked_args(argument_types):
                if variadic:
                    variadic_type = argument
                else:
                    num_expected_args += 1

            # A TypeVarTuple or *tuple[Any, ...] stands for any number of arguments that
            # suits the callable, while *tuple[X, ...] requires it to accept them all
            is_flexible = variadic_type is Any
            expected = str(num_expected_args)
            if variadic_type is not _missing:
                expected = f"at least {expected}"

            if num_mandatory_pos_args > num_expected_args and not is_flexible:
                raise TypeCheckError(
                    f"has too many mandatory positional arguments in its declaration; "
                    f"expected {expected} but {num_mandatory_pos_args} "
                    f"mandatory positional argument(s) declared"
                )
            elif not has_varargs:
                if num_positional_args < num_expected_args:
                    raise TypeCheckError(
                        f"has too few arguments in its declaration; expected "
                        f"{expected} but {num_positional_args} argument(s) "
                        f"declared"
                    )
                elif variadic_type is not _missing and not is_flexible:
                    raise TypeCheckError(
                        "should accept variable positional arguments but doesn't"
                    )

        if check_annotations:
            from ._compat import check_callable_annotations

            check_callable_annotations(value, signature, *args)


def check_counter(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, collections.Counter):
        raise TypeCheckError("is not a Counter")

    # Counter's single type argument describes its keys; counts must be ints.
    if args:
        samples = memo.config.collection_check_strategy.iterate_samples(value.items())
        for key, count in samples:
            try:
                check_type_internal(key, args[0], memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"key {key!r}")
                raise

            try:
                check_type_internal(count, int, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"value of key {key!r}")
                raise


def check_pattern_or_match(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if origin_type in (Pattern, re.Pattern):
        if not isinstance(value, re.Pattern):
            raise TypeCheckError("is not a compiled pattern")

        pattern = value.pattern
    else:
        if not isinstance(value, re.Match):
            raise TypeCheckError("is not a match object")

        pattern = value.re.pattern

    if args and args != (Any,):
        # The argument is the string flavour the pattern was compiled from
        if args[0] is str and not isinstance(pattern, str):
            raise TypeCheckError("is not a string pattern")
        if args[0] is bytes and not isinstance(pattern, bytes):
            raise TypeCheckError("is not a bytes pattern")


_concrete_mapping_types: dict[Any, type] = {
    ChainMap: collections.ChainMap,
    collections.ChainMap: collections.ChainMap,
    DefaultDict: collections.defaultdict,
    collections.defaultdict: collections.defaultdict,
    OrderedDict: collections.OrderedDict,
    collections.OrderedDict: collections.OrderedDict,
    collections.UserDict: collections.UserDict,
    types.MappingProxyType: types.MappingProxyType,
}


def check_mapping(  # noqa: C901
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if (origin_type is Dict or origin_type is dict) and not isinstance(value, dict):
        raise TypeCheckError("is not a dict")
    concrete_type = _concrete_mapping_types.get(origin_type)
    if concrete_type and not isinstance(value, concrete_type):
        raise TypeCheckError(f"is not an instance of {qualified_name(concrete_type)}")
    if origin_type is MutableMapping or origin_type is collections.abc.MutableMapping:
        if not isinstance(value, collections.abc.MutableMapping):
            raise TypeCheckError("is not a mutable mapping")
    elif not isinstance(value, collections.abc.Mapping):
        raise TypeCheckError("is not a mapping")

    if args:
        key_type, value_type = args
        if key_type is not Any or value_type is not Any:
            samples = memo.config.collection_check_strategy.iterate_samples(
                value.items()
            )
            for k, v in samples:
                try:
                    check_type_internal(k, key_type, memo)
                except TypeCheckError as exc:
                    exc.append_path_element(f"key {k!r}")
                    raise

                try:
                    check_type_internal(v, value_type, memo)
                except TypeCheckError as exc:
                    exc.append_path_element(f"value of key {k!r}")
                    raise


_typed_dict_base_names: WeakKeyDictionary[type, tuple[str, ...]] = WeakKeyDictionary()


def _erased_typed_dict_bases(cls: type, memo: TypeCheckMemo) -> tuple[type, ...]:
    """Recover plain base names lost by typing.TypedDict on Python 3.11."""
    if cls not in _typed_dict_base_names:
        # Do not evaluate base expressions or keep local classes alive. Only the
        # names are stable across checks, not the contents of the caller's locals.
        try:
            body = ast.parse(dedent(inspect.getsource(cls))).body
        except (OSError, SyntaxError, TypeError):
            return ()

        if (
            not body
            or not isinstance(node := body[0], ast.ClassDef)
            or node.name != cls.__name__
        ):
            return ()

        _typed_dict_base_names[cls] = tuple(
            base.id for base in node.bases if isinstance(base, ast.Name)
        )

    namespace = getattr(sys.modules.get(cls.__module__), "__dict__", {})
    if "<locals>" in cls.__qualname__ and memo.locals.get(cls.__name__) is cls:
        namespace = collections.ChainMap(memo.locals, namespace)

    return tuple(
        base
        for name in _typed_dict_base_names[cls]
        if isinstance(base := namespace.get(name), type)
        and is_typeddict(base)
        and base.__name__ == name
        and all(
            cls.__annotations__.get(key) is hint
            for key, hint in base.__annotations__.items()
        )
    )


def _substitute_type_parameters(hint: Any, bindings: dict[Any, Any]) -> Any:
    if not bindings:
        return hint
    if isinstance(hint, TypeVar):
        return bindings.get(hint, hint)

    params = getattr(hint, "__parameters__", ()) or ()
    if get_origin(hint) is None or not any(p in bindings for p in params):
        return hint

    # Subscribe the type with its own parameter order. Rebuilding the origin
    # directly loses wrappers such as ReadOnly and some Annotated metadata.
    if not any(isinstance(p, typing_extensions.TypeVarTuple) for p in params):
        args = tuple(bindings.get(p, p) for p in params)
        try:
            return hint[args]
        except (TypeError, KeyError):
            pass

    substituted = _apply_alias_substitution(hint, bindings)
    return hint if substituted is _UNSUBSTITUTED else substituted


def _generic_field_bindings(
    cls: type,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
    parents: tuple[type, ...] = (),
) -> tuple[dict[str, dict[Any, Any]], dict[Any, Any]]:
    """Bind each field in the scope of its declaring class."""
    params = getattr(cls, "__parameters__", None)
    if params is None:
        return {}, {}

    local = _bind_type_alias_params(params, args) if params and args else None
    if local is None:
        local = dict(zip(params, args))
    fields: dict[str, dict[Any, Any]] = {}
    bases = vars(cls).get("__orig_bases__")
    if bases is None:
        bases = cls.__bases__
        if typing.Generic in bases and is_typeddict(cls):
            bases = _erased_typed_dict_bases(cls, memo)

    for base in bases:
        origin = get_origin(base) or base
        if (
            not isinstance(origin, type)
            or origin in parents
            or not (is_typeddict(origin) or hasattr(origin, "_fields"))
        ):
            continue

        base_args = tuple(
            _substitute_type_parameters(arg, local) for arg in get_args(base)
        )
        inherited, _ = _generic_field_bindings(origin, base_args, memo, (*parents, cls))
        fields.update(inherited)

    # TypedDict already includes inherited fields in __annotations__.
    for name in getattr(cls, "__annotations__", {}):
        fields.setdefault(name, local)
    return fields, local


def check_typed_dict(  # noqa: C901
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, dict):
        raise TypeCheckError("is not a dict")

    declared_keys = frozenset(origin_type.__annotations__)
    required_keys = set(origin_type.__required_keys__)
    field_bindings, extra_bindings = _generic_field_bindings(origin_type, args, memo)
    existing_keys = set(value)
    if extra_keys := existing_keys - declared_keys:
        if (
            argtype := getattr(origin_type, "__extra_items__", NoExtraItems)
        ) is NoExtraItems:
            keys_formatted = ", ".join(
                f'"{key}"' for key in sorted(extra_keys, key=repr)
            )
            raise TypeCheckError(f"has unexpected extra key(s): {keys_formatted}")

        # TypedDict does not wrap string annotations on extra_items in a
        # ForwardRef. Resolve them using the same policy as ordinary references.
        if isinstance(argtype, str):
            argtype = ForwardRef(argtype, module=origin_type.__module__)

        # Look through Annotated for ReadOnly, preserving metadata for checkers.
        extra_metadata: tuple[Any, ...] = ()
        while True:
            if isinstance(argtype, ForwardRef):
                try:
                    argtype = evaluate_forwardref(argtype, memo)
                except NameError:
                    # Let check_type_internal apply the configured policy.
                    break

            origin = get_origin(argtype)
            if origin is Annotated:
                argtype, *extras = get_args(argtype)
                extra_metadata = (*extras, *extra_metadata)
            elif origin is ReadOnly:
                argtype = get_args(argtype)[0]
            else:
                break

        if (
            extra_metadata
            and argtype is not Any
            and argtype is not SubclassableAny
            and not isinstance(argtype, ForwardRef)
        ):
            argtype = Annotated[(argtype, *extra_metadata)]

        argtype = _substitute_type_parameters(argtype, extra_bindings)
        for key in extra_keys:
            try:
                check_type_internal(key, str, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"key {key!r}")
                raise

            argvalue = value[key]
            try:
                check_type_internal(argvalue, argtype, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"value of key {key!r}")
                raise

    # Detect NotRequired fields which are hidden by get_type_hints()
    type_hints: dict[str, type] = {}
    for key, annotation in origin_type.__annotations__.items():
        # Strip the NotRequired/Required/ReadOnly qualifiers (in any nesting
        # order) so the underlying type is actually checked. ReadOnly (PEP 705)
        # was previously left wrapped, which silently skipped type checking.
        # The qualifiers may also be wrapped in Annotated, so its metadata is
        # collected along the way and put back on the underlying type. String
        # annotations can show up at any level, so they're evaluated in the loop.
        metadata: tuple[Any, ...] = ()
        while True:
            if isinstance(annotation, ForwardRef):
                annotation = evaluate_forwardref(annotation, memo)
                continue

            origin = get_origin(annotation)
            if origin is Annotated:
                annotation, *extras = get_args(annotation)
                metadata = (*extras, *metadata)
            elif origin is NotRequired:
                required_keys.discard(key)
                annotation = get_args(annotation)[0]
            elif origin is Required:
                required_keys.add(key)
                annotation = get_args(annotation)[0]
            elif origin is ReadOnly:
                annotation = get_args(annotation)[0]
            else:
                break

        if metadata and annotation is not Any and annotation is not SubclassableAny:
            annotation = Annotated[(annotation, *metadata)]

        type_hints[key] = _substitute_type_parameters(
            annotation, field_bindings.get(key, {})
        )

    if missing_keys := required_keys - existing_keys:
        keys_formatted = ", ".join(f'"{key}"' for key in sorted(missing_keys, key=repr))
        raise TypeCheckError(f"is missing required key(s): {keys_formatted}")

    for key, argtype in type_hints.items():
        argvalue = value.get(key, _missing)
        if argvalue is not _missing:
            try:
                check_type_internal(argvalue, argtype, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"value of key {key!r}")
                raise


def check_list(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, list):
        raise TypeCheckError("is not a list")

    if args and args != (Any,):
        samples = memo.config.collection_check_strategy.iterate_samples(value)
        for i, v in enumerate(samples):
            try:
                check_type_internal(v, args[0], memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"item {i}")
                raise


def check_keys_or_values_view(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if origin_type in (KeysView, collections.abc.KeysView):
        if not isinstance(value, collections.abc.KeysView):
            raise TypeCheckError("is not a keys view")
    elif not isinstance(value, collections.abc.ValuesView):
        raise TypeCheckError("is not a values view")

    if args and args != (Any,):
        samples = memo.config.collection_check_strategy.iterate_samples(value)
        for v in samples:
            try:
                check_type_internal(v, args[0], memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"[{v!r}]")
                raise


def check_items_view(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, collections.abc.ItemsView):
        raise TypeCheckError("is not an items view")

    if args:
        key_type, value_type = args
        if key_type is not Any or value_type is not Any:
            samples = memo.config.collection_check_strategy.iterate_samples(value)
            for k, v in samples:
                try:
                    check_type_internal(k, key_type, memo)
                except TypeCheckError as exc:
                    exc.append_path_element(f"key {k!r}")
                    raise

                try:
                    check_type_internal(v, value_type, memo)
                except TypeCheckError as exc:
                    exc.append_path_element(f"value of key {k!r}")
                    raise


def check_sequence(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if origin_type is collections.deque:
        if not isinstance(value, collections.deque):
            raise TypeCheckError("is not a deque")
    elif origin_type is MutableSequence:
        if not isinstance(value, MutableSequence):
            raise TypeCheckError("is not a mutable sequence")
    elif not isinstance(value, collections.abc.Sequence):
        raise TypeCheckError("is not a sequence")

    if args and args != (Any,):
        samples = memo.config.collection_check_strategy.iterate_samples(value)
        for i, v in enumerate(samples):
            try:
                check_type_internal(v, args[0], memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"item {i}")
                raise


def check_user_list(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, collections.UserList):
        raise TypeCheckError("is not an instance of collections.UserList")

    check_sequence(value, origin_type, args, memo)


def check_collection(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    expected_type = (
        collections.abc.Reversible
        if origin_type is Reversible or origin_type is collections.abc.Reversible
        else collections.abc.Collection
    )
    if not isinstance(value, expected_type):
        raise TypeCheckError(f"is not an instance of {qualified_name(expected_type)}")

    if args and args != (Any,):
        samples = memo.config.collection_check_strategy.iterate_samples(value)
        for i, v in enumerate(samples):
            try:
                check_type_internal(v, args[0], memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"item {i}")
                raise


def check_iterable(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, collections.abc.Iterable):
        raise TypeCheckError("is not an iterable")

    # Even a fresh iterator can be backed by a shared stream. Only sample
    # collections, and never advance an iterator supplied by the caller.
    if isinstance(value, collections.abc.Collection) and not isinstance(
        value, collections.abc.Iterator
    ):
        check_collection(value, origin_type, args, memo)


def check_set(  # noqa: C901
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if origin_type is set:
        if not isinstance(value, set):
            raise TypeCheckError("is not a set")
    elif origin_type is frozenset:
        if not isinstance(value, frozenset):
            raise TypeCheckError("is not a frozenset")
    elif origin_type is MutableSet:
        if not isinstance(value, MutableSet):
            raise TypeCheckError("is not a mutable set")
    elif not isinstance(value, AbstractSet):
        raise TypeCheckError("is not a set")

    if args and args != (Any,):
        samples = memo.config.collection_check_strategy.iterate_samples(value)
        for v in samples:
            try:
                check_type_internal(v, args[0], memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"[{v}]")
                raise


def _iter_unpacked_args(
    arguments: collections.abc.Sequence[Any],
) -> collections.abc.Iterator[tuple[Any, bool]]:
    # Keep ancestors local to each branch. The same pack can be used twice.
    pending: list[tuple[Any, dict[Any, Any]]] = [
        (arg, {}) for arg in reversed(arguments)
    ]
    while pending:
        arg, aliases = pending.pop()
        unpacked = _get_unpacked_tuple_args(arg, aliases)
        if unpacked is None:
            yield arg, False
        elif unpacked and unpacked[-1] is Ellipsis:
            yield unpacked[0], True
        else:
            pending.extend((child, aliases.copy()) for child in reversed(unpacked))


def _pack_size(annotation: Any) -> int:
    # Count the supplied arguments only, without expanding alias definitions.
    size = 0
    pending = [annotation]
    while pending:
        size += 1
        pending.extend(get_args(pending.pop()))

    return size


def _get_unpacked_tuple_args(
    param: Any, aliases: dict[Any, Any] | None = None
) -> tuple[Any, ...] | None:
    """
    Return the type arguments of an unpacked tuple (``*tuple[str, ...]`` or
    ``Unpack[tuple[str, ...]]``), or ``None`` if ``param`` is not one.

    An unpacked ``TypeVarTuple`` is treated like ``*tuple[Any, ...]``.

    """
    if getattr(param, "__unpacked__", False):  # *tuple[...] on Python 3.11+
        return get_args(param)

    origin = get_origin(param)
    if origin is not None and (
        origin is typing_extensions.Unpack or origin is getattr(typing, "Unpack", None)
    ):
        inner = get_args(param)[0]
        if aliases is None:
            aliases = {}

        while True:
            origin = get_origin(inner)
            if origin is Annotated:
                inner = get_args(inner)[0]
                continue

            alias = origin if type(origin) in type_alias_types else inner
            if type(alias) not in type_alias_types:
                break
            # A nested wrapper such as Identity[Identity[Pair[int]]] consumes
            # arguments. Repeating an alias without shrinking is a cycle.
            if alias in aliases and _pack_size(inner) >= _pack_size(aliases[alias]):
                raise TypeCheckError("cannot unpack a recursive type alias")

            aliases[alias] = inner
            inner = (
                substitute_type_alias_args(alias, get_args(inner))
                if alias is origin
                else alias.__value__
            )

        if inner is not Tuple and get_origin(inner) in (tuple, Tuple):
            # On Python 3.10, get_args(tuple[()]) returns ((),) rather than ()
            args = get_args(inner)
            return () if args == ((),) else args

        return Any, ...

    return None


def check_tuple(  # noqa: C901
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    # Specialized check for NamedTuples
    if (field_types := getattr(origin_type, "__annotations__", None)) is not None:
        if not isinstance(value, origin_type):
            raise TypeCheckError(
                f"is not a named tuple of type {qualified_name(origin_type)}"
            )

        if (field_names := getattr(origin_type, "_fields", None)) is not None:
            field_types = {
                name: annotation
                for base in reversed(origin_type.__mro__)
                if hasattr(base, "_fields")
                for name, annotation in getattr(base, "__annotations__", {}).items()
                if name in field_names
            }
        field_bindings, _ = _generic_field_bindings(origin_type, args, memo)
        for name, field_type in field_types.items():
            bindings = field_bindings.get(name, {})
            if bindings and isinstance(field_type, ForwardRef):
                field_type = resolve_forwardref(field_type, memo)
                if field_type is UNRESOLVED_FORWARDREF:
                    continue

            field_type = _substitute_type_parameters(field_type, bindings)
            try:
                check_type_internal(getattr(value, name), field_type, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"attribute {name!r}")
                raise

        return
    elif not isinstance(value, tuple):
        raise TypeCheckError("is not a tuple")

    if args:
        use_ellipsis = args[-1] is Ellipsis
        tuple_params = args[: -1 if use_ellipsis else None]
    else:
        # Unparametrized Tuple or plain tuple
        return

    if use_ellipsis:
        element_type = tuple_params[0]
        samples = memo.config.collection_check_strategy.iterate_samples(value)
        for i, element in enumerate(samples):
            try:
                check_type_internal(element, element_type, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"item {i}")
                raise
    elif tuple_params == ((),):
        if value != ():
            raise TypeCheckError("is not an empty tuple")
    else:
        # Expand any unpacked tuple or TypeVarTuple (PEP 646), so that
        # tuple[int, *tuple[str, ...], float] is split into the fixed leading and
        # trailing element types and the variadic element type in between
        head: list[Any] = []
        tail: list[Any] = []
        variadic_type: Any = _missing
        for param, variadic in _iter_unpacked_args(tuple_params):
            if variadic:
                variadic_type = param
            elif variadic_type is _missing:
                head.append(param)
            else:
                tail.append(param)

        element_types: list[tuple[int, Any]]
        if variadic_type is _missing:
            if len(value) != len(head):
                raise TypeCheckError(
                    f"has wrong number of elements (expected {len(head)}, got "
                    f"{len(value)} instead)"
                )

            element_types = list(enumerate(head))
        else:
            if len(value) < len(head) + len(tail):
                raise TypeCheckError(
                    f"has too few elements (expected at least "
                    f"{len(head) + len(tail)}, got {len(value)} instead)"
                )

            tail_start = len(value) - len(tail)
            variadic_indexes = memo.config.collection_check_strategy.iterate_samples(
                range(len(head), tail_start)
            )
            element_types = [
                *enumerate(head),
                *((i, variadic_type) for i in variadic_indexes),
                *enumerate(tail, tail_start),
            ]

        for i, element_type in element_types:
            element = value[i]
            try:
                check_type_internal(element, element_type, memo)
            except TypeCheckError as exc:
                exc.append_path_element(f"item {i}")
                raise


def check_union(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    errors: dict[str, TypeCheckError] = {}
    try:
        for type_ in args:
            try:
                check_type_internal(value, type_, memo)
                return
            except TypeCheckError as exc:
                errors[get_type_name(type_)] = exc

        formatted_errors = indent(
            "\n".join(f"{key}: {error}" for key, error in errors.items()), "  "
        )
    finally:
        del errors  # avoid creating ref cycle

    raise TypeCheckError(f"did not match any element in the union:\n{formatted_errors}")


def check_uniontype(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not args:
        return check_instance(value, UnionType, (), memo)

    errors: dict[str, TypeCheckError] = {}
    try:
        for type_ in args:
            try:
                check_type_internal(value, type_, memo)
                return
            except TypeCheckError as exc:
                errors[get_type_name(type_)] = exc

        formatted_errors = indent(
            "\n".join(f"{key}: {error}" for key, error in errors.items()), "  "
        )
    finally:
        del errors  # avoid creating ref cycle

    raise TypeCheckError(f"did not match any element in the union:\n{formatted_errors}")


def check_class(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isclass(value) and not isinstance(value, generic_alias_types):
        raise TypeCheckError("is not a class")

    if not args:
        return

    _check_class_member(value, args[0], memo, None)


def _check_class_member(  # noqa: C901
    value: Any,
    expected_class: Any,
    memo: TypeCheckMemo,
    ancestors: set[Any] | None,
) -> None:
    # Within a single chain, a cycle has no concrete type to check against.
    # A branch leading back to an enclosing union must instead try its siblings.
    seen: set[Any] | None = None
    while True:
        if type(expected_class) in type_alias_types or isinstance(
            expected_class, ForwardRef
        ):
            if ancestors is not None and expected_class in ancestors:
                raise TypeCheckError("recursive reference to an enclosing union")

            if seen is None:
                seen = set()
            elif expected_class in seen:
                return

            seen.add(expected_class)
            if isinstance(expected_class, ForwardRef):
                expected_class = resolve_forwardref(expected_class, memo)
                if expected_class is UNRESOLVED_FORWARDREF:
                    return
            else:
                expected_class = expected_class.__value__
        elif (origin := get_origin(expected_class)) is Annotated:
            expected_class = get_args(expected_class)[0]
        elif type(origin) in type_alias_types and get_args(expected_class):
            if seen is None:
                seen = set()

            expected_class = _expand_parametrized_aliases(expected_class, seen)
            if expected_class is _missing:
                return
        elif expected_class.__class__ is NewType:
            expected_class = expected_class.__supertype__
        else:
            break

    if expected_class is None:
        expected_class = type(None)

    if expected_class is Any:
        return
    elif expected_class in _never_types:
        raise TypeCheckError(f"is not a subclass of {get_type_name(expected_class)}")
    elif expected_class is typing_extensions.Self:
        check_self(value, get_origin(expected_class), get_args(expected_class), memo)
    elif getattr(expected_class, "_is_protocol", False):
        check_protocol(value, expected_class, (), memo, subclass_check=True)
    elif isinstance(expected_class, TypeVar):
        check_typevar(value, expected_class, (), memo, subclass_check=True)
    elif is_typeddict(get_origin(expected_class) or expected_class):
        # Share the field, mutability and extra item rules with is_type_compatible().
        # issubclass() does not support TypedDict as its second argument.
        from ._compat import _TypeComparison

        try:
            compatible = _TypeComparison(False, memo).compare(value, expected_class)
        except TypeError as exc:
            raise TypeCheckError(str(exc)) from exc

        if not compatible:
            raise TypeCheckError(
                f"is not a subclass of {qualified_name(expected_class)}"
            )
    elif get_origin(expected_class) in (Union, UnionType):
        if seen:
            if ancestors and not ancestors.isdisjoint(seen):
                raise TypeCheckError("recursive reference to an enclosing union")

            ancestors = ancestors | seen if ancestors else seen

        errors: dict[str, TypeCheckError] = {}
        try:
            for arg in get_args(expected_class):
                if arg is Any:
                    return

                try:
                    _check_class_member(value, arg, memo, ancestors)
                    return
                except TypeCheckError as exc:
                    errors[get_type_name(arg)] = exc
            formatted_errors = indent(
                "\n".join(f"{key}: {error}" for key, error in errors.items()), "  "
            )
            raise TypeCheckError(
                f"did not match any element in the union:\n{formatted_errors}"
            )
        finally:
            del errors  # avoid creating ref cycle
    else:
        if isinstance(value, generic_alias_types):
            value = get_origin(value)

        if (get_origin(expected_class) or expected_class) in (IO, TextIO, BinaryIO):
            _check_io_class(value, expected_class)
            return

        if isinstance(expected_class, generic_alias_types):
            expected_class = get_origin(expected_class)

        if not issubclass(value, expected_class):
            raise TypeCheckError(
                f"is not a subclass of {qualified_name(expected_class)}"
            )


def _check_io_class(value: Any, expected_class: Any) -> None:
    if not isclass(value):
        raise TypeCheckError("is not a class")

    origin_type = get_origin(expected_class) or expected_class
    args = get_args(expected_class)

    # Preserve explicit typing.IO subclasses. The mode of a spooled file
    # can only be checked on the actual instance.
    if issubclass(value, (origin_type, SpooledTemporaryFile)):
        return

    if origin_type is TextIO or args == (str,):
        if not issubclass(value, TextIOBase):
            raise TypeCheckError("is not a text based I/O class")
    elif origin_type is BinaryIO or args == (bytes,):
        if not issubclass(value, (RawIOBase, BufferedIOBase)):
            raise TypeCheckError("is not a binary I/O class")
    elif not issubclass(value, IOBase):
        raise TypeCheckError("is not an I/O class")


def check_newtype(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    check_type_internal(value, origin_type.__supertype__, memo)


def check_instance(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, origin_type):
        raise TypeCheckError(f"is not an instance of {qualified_name(origin_type)}")


def _generic_base_argument(cls: type, variable: TypeVar) -> Any:
    """Follow concrete bindings from the subclass towards its generic bases."""
    bindings: dict[TypeVar, Any] = {}
    for parent in cls.__mro__:
        for base in vars(parent).get("__orig_bases__", ()):
            origin = get_origin(base)
            if not isinstance(origin, type):
                continue

            params = vars(origin).get("__parameters__", ())
            args = get_args(base)
            if len(params) != len(args) or not all(
                isinstance(p, TypeVar) for p in params
            ):
                continue

            for param, arg in zip(params, args):
                if isinstance(arg, TypeVar):
                    arg = bindings.get(arg, arg)
                if arg is param:
                    continue

                # The same TypeVar can occur on several unrelated bases.
                if param in bindings and bindings[param] is not arg:
                    bindings[param] = param
                else:
                    bindings[param] = arg

    result = bindings.get(variable)
    if isinstance(result, (TypeVar, str, ForwardRef)) or getattr(
        result, "__parameters__", False
    ):
        return None

    return result


def check_typevar(
    value: Any,
    origin_type: TypeVar,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
    *,
    subclass_check: bool = False,
) -> None:
    if memo.config.check_generic_bases and memo.self_type is not None:
        resolved = _generic_base_argument(memo.self_type, origin_type)
        if resolved is not None and resolved is not Any:
            check_type_internal(
                value, type[resolved] if subclass_check else resolved, memo
            )
            return

    if origin_type.__bound__ is not None:
        annotation = (
            type[origin_type.__bound__] if subclass_check else origin_type.__bound__
        )
        check_type_internal(value, annotation, memo)
    elif origin_type.__constraints__:
        for constraint in origin_type.__constraints__:
            annotation = Type[constraint] if subclass_check else constraint
            try:
                check_type_internal(value, annotation, memo)
            except TypeCheckError:
                pass
            else:
                break
        else:
            formatted_constraints = ", ".join(
                get_type_name(constraint) for constraint in origin_type.__constraints__
            )
            raise TypeCheckError(
                f"does not match any of the constraints ({formatted_constraints})"
            )


def _is_literal_type(typ: object) -> bool:
    return typ is typing.Literal or typ is typing_extensions.Literal


def check_literal(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    def get_literal_args(literal_args: tuple[Any, ...]) -> tuple[Any, ...]:
        retval: list[Any] = []
        for arg in literal_args:
            if _is_literal_type(get_origin(arg)):
                retval.extend(get_literal_args(arg.__args__))
            elif arg is None or isinstance(arg, (int, str, bytes, bool, Enum)):
                retval.append(arg)
            else:
                raise TypeError(
                    f"Illegal literal value: {arg}"
                )  # TypeError here is deliberate

        return tuple(retval)

    final_args = tuple(get_literal_args(args))
    for arg in final_args:
        # the type check has to come first, as bool is a subclass of int
        # (so 1 == True) and it short-circuits any non-boolean __eq__ result
        if type(arg) is type(value) and arg == value:
            return

    formatted_args = ", ".join(repr(arg) for arg in final_args)
    raise TypeCheckError(f"is not any of ({formatted_args})") from None


def check_literal_string(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    check_type_internal(value, str, memo)


def check_typeguard(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    check_type_internal(value, bool, memo)


def check_none(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if value is not None:
        raise TypeCheckError("is not None")


def check_sentinel(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if value is not origin_type:
        raise TypeCheckError(f"is not {origin_type!r}")


class NoBool:
    """
    Optional metadata for :class:`typing.Annotated` to exclude booleans from an
    ``int``, ``float`` or ``complex`` annotation, for example ``Annotated[int, NoBool]``.
    This only affects run-time checks on the annotated number.
    """


def check_number_without_bool(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if isinstance(value, bool):
        raise TypeCheckError("is a boolean, which is excluded by NoBool")

    # Delegate to the ordinary numeric check without the metadata.
    check_type_internal(value, origin_type, memo)


def check_number(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if origin_type is complex and not isinstance(value, (complex, float, int)):
        raise TypeCheckError("is neither complex, float or int")
    elif origin_type is float and not isinstance(value, (float, int)):
        raise TypeCheckError("is neither float or int")


def check_io(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    # tempfile's file objects proxy a real file without subclassing its I/O base class.
    # A rolled over SpooledTemporaryFile can hold a wrapper (NamedTemporaryFile).
    if isinstance(value, SpooledTemporaryFile):
        value = getattr(value, "_file", value)

    if isinstance(value, TemporaryFileWrapper):
        value = getattr(value, "file", value)

    if origin_type is TextIO or (origin_type is IO and args == (str,)):
        if not isinstance(value, TextIOBase):
            raise TypeCheckError("is not a text based I/O object")
    elif origin_type is BinaryIO or (origin_type is IO and args == (bytes,)):
        if not isinstance(value, (RawIOBase, BufferedIOBase)):
            raise TypeCheckError("is not a binary I/O object")
    elif not isinstance(value, IOBase):
        raise TypeCheckError("is not an I/O object")


def check_signature_compatible(  # noqa: C901
    subject: Any, protocol: type, attrname: str, subject_attr: Any
) -> None:
    # Only the parameter kinds, names and defaults matter here. On Python
    # 3.14+ avoid evaluating deferred annotations on either callable.
    fmt = typing_extensions.Format.STRING
    opts: dict[str, Any] = (
        {"annotation_format": fmt} if sys.version_info >= (3, 14) else {}
    )
    try:
        subject_sig = inspect.signature(subject_attr, **opts)
    except (TypeError, ValueError):
        return  # Some builtins have no inspectable signature.

    protocol_attr = getattr(protocol, attrname)
    protocol_sig = inspect.signature(protocol_attr, **opts)
    if protocol_attr is typing.SupportsRound.__round__:
        # round() passes "ndigits" by position, and float.__round__() accepts it only
        # that way, but the typing module doesn't declare it as positional-only.
        protocol_sig = protocol_sig.replace(
            parameters=[
                param.replace(kind=Parameter.POSITIONAL_ONLY)
                for param in protocol_sig.parameters.values()
            ]
        )

    protocol_type: typing.Literal["instance", "class", "static"] = "instance"
    subject_type: typing.Literal["instance", "class", "static"] = "instance"

    # Check if the protocol-side method is a class method or static method
    for klass in protocol.__mro__:
        if attrname in klass.__dict__:
            descriptor = klass.__dict__[attrname]
            if isinstance(descriptor, staticmethod):
                protocol_type = "static"
            elif isinstance(descriptor, classmethod):
                protocol_type = "class"

            break

    # Do not invoke a property or dynamic attribute a second time.
    descriptor = inspect.getattr_static(subject, attrname, None)
    takes_self = isclass(subject)
    if attrname == "__call__":
        # The constructor signature is already bound. For type[Callback],
        # only an unbound instance method still needs its receiver removed.
        takes_self = (
            takes_self
            and subject_attr is not subject
            and not isinstance(descriptor, (staticmethod, classmethod))
        )
        subject_type = protocol_type
    elif isinstance(descriptor, staticmethod):
        subject_type = "static"
    elif isinstance(descriptor, classmethod):
        subject_type = "class"
    elif not takes_self and (
        not inspect.isroutine(descriptor)
        or descriptor is not inspect.getattr_static(type(subject), attrname, None)
    ):
        subject_type = protocol_type

    # A static or class method can implement an instance method: it is called the
    # same way through the instance
    if protocol_type != "instance" and subject_type == "instance":
        raise TypeCheckError(
            f"should be a {protocol_type} method but it's an instance method"
        )

    # Per the typing spec, "*args: Any, **kwargs: Any" (or the unannotated form) in
    # the protocol stands for "...", so any further parameters are acceptable
    is_gradual = _is_gradual_signature(protocol_sig, protocol_attr)
    expected_varargs = any(
        param
        for param in protocol_sig.parameters.values()
        if param.kind is Parameter.VAR_POSITIONAL
    )
    has_varargs = any(
        param
        for param in subject_sig.parameters.values()
        if param.kind is Parameter.VAR_POSITIONAL
    )
    if expected_varargs and not has_varargs and not is_gradual:
        raise TypeCheckError("should accept variable positional arguments but doesn't")

    protocol_has_varkwargs = any(
        param
        for param in protocol_sig.parameters.values()
        if param.kind is Parameter.VAR_KEYWORD
    )
    subject_has_varkwargs = any(
        param
        for param in subject_sig.parameters.values()
        if param.kind is Parameter.VAR_KEYWORD
    )
    if protocol_has_varkwargs and not subject_has_varkwargs and not is_gradual:
        raise TypeCheckError("should accept variable keyword arguments but doesn't")

    protocol_args = [
        param
        for param in protocol_sig.parameters.values()
        if param.kind in (Parameter.POSITIONAL_ONLY, Parameter.POSITIONAL_OR_KEYWORD)
    ]
    subject_args = [
        param
        for param in subject_sig.parameters.values()
        if param.kind in (Parameter.POSITIONAL_ONLY, Parameter.POSITIONAL_OR_KEYWORD)
    ]

    # Remove the "self" parameters from instance methods before matching arguments.
    bound_name = None
    if protocol_type == "instance" and protocol_args:
        receiver = protocol_args.pop(0)
        if receiver.kind is Parameter.POSITIONAL_OR_KEYWORD:
            bound_name = receiver.name

    if takes_self and subject_type == "instance" and subject_args:
        subject_args.pop(0)

    protocol_kwonlyargs = {
        param.name: param
        for param in protocol_sig.parameters.values()
        if param.kind is Parameter.KEYWORD_ONLY
    }
    subject_kwonlyargs = {
        param.name: param
        for param in subject_sig.parameters.values()
        if param.kind is Parameter.KEYWORD_ONLY
    }
    if (
        protocol_type == "instance"
        and subject_type != "instance"
        and subject_has_varkwargs
    ):
        # Some parameters can already have a value when **kwargs supplies
        # their name. A bound class method hides its receiver from signature().
        occupied: list[Parameter] = []
        if subject_type == "class" and inspect.ismethod(subject_attr):
            unbound = inspect.signature(subject_attr.__func__, **opts)
            occupied.append(next(iter(unbound.parameters.values())))

        if expected_varargs and protocol_has_varkwargs:
            occupied.extend(subject_args[len(protocol_args) :])

        for param in occupied:
            if (
                param.kind is not Parameter.POSITIONAL_OR_KEYWORD
                or param.name == bound_name
            ):
                continue

            if (
                protocol_has_varkwargs
                or param.name in protocol_kwonlyargs
                or any(
                    p.name == param.name and p.kind is Parameter.POSITIONAL_OR_KEYWORD
                    for p in protocol_args
                )
            ):
                raise TypeCheckError(
                    f"can receive multiple values for argument {param.name!r}"
                )

    for index, subject_arg in enumerate(subject_args):
        if (
            subject_arg.kind is Parameter.POSITIONAL_OR_KEYWORD
            and subject_arg.name in protocol_kwonlyargs
        ):
            # A protocol positional argument must never also fill a keyword target.
            # A gradual protocol only forwards real variadic positional arguments.
            if (expected_varargs and (not is_gradual or has_varargs)) or index < len(
                protocol_args
            ):
                raise TypeCheckError(
                    f"has a positional argument ({subject_arg.name}) that conflicts "
                    "with a keyword-only argument in the protocol"
                )

            subject_kwonlyargs[subject_arg.name] = subject_arg

    for protocol_arg, subject_arg in zip_longest(protocol_args, subject_args):
        if protocol_arg is None:
            if is_gradual or subject_arg.name in subject_kwonlyargs:
                continue
            if subject_arg.default is Parameter.empty:
                raise TypeCheckError("has too many mandatory positional arguments")

            continue

        if subject_arg is None:
            if not has_varargs:
                raise TypeCheckError("has too few positional arguments")

            # *args covers positional calls only. A protocol may also allow
            # callers to pass this argument by name.
            if (
                protocol_arg.kind is Parameter.POSITIONAL_OR_KEYWORD
                and not subject_has_varkwargs
                and protocol_arg.name not in subject_kwonlyargs
            ):
                raise TypeCheckError(
                    f"cannot accept keyword argument {protocol_arg.name!r}"
                )

            continue

        if (
            protocol_arg.kind is Parameter.POSITIONAL_OR_KEYWORD
            and subject_arg.kind is Parameter.POSITIONAL_ONLY
        ):
            raise TypeCheckError(
                f"has an argument ({subject_arg.name}) that should not be "
                f"positional-only"
            )

        if (
            protocol_has_varkwargs
            and not is_gradual
            and protocol_arg.kind is Parameter.POSITIONAL_ONLY
            and subject_arg.kind is Parameter.POSITIONAL_OR_KEYWORD
        ):
            raise TypeCheckError(
                f"has an argument ({subject_arg.name}) that should be positional-only"
            )

        if (
            protocol_arg.kind is Parameter.POSITIONAL_OR_KEYWORD
            and protocol_arg.name != subject_arg.name
        ):
            raise TypeCheckError(
                f"has a positional argument ({subject_arg.name}) that should be "
                f"named {protocol_arg.name!r} at this position"
            )

        if (
            protocol_arg.default is not Parameter.empty
            and subject_arg.default is Parameter.empty
        ):
            raise TypeCheckError(
                f"has a mandatory argument ({subject_arg.name}) that is optional "
                "in the protocol"
            )

    # Check that the signature has at least the required keyword-only arguments, and
    # no extra mandatory keyword-only arguments
    if not subject_has_varkwargs and (
        missing_kwonlyargs := [
            param.name
            for param in protocol_kwonlyargs.values()
            if param.name not in subject_kwonlyargs
        ]
    ):
        raise TypeCheckError(
            "is missing keyword-only arguments: " + ", ".join(missing_kwonlyargs)
        )

    for name, protocol_arg in protocol_kwonlyargs.items():
        if (
            protocol_arg.default is not Parameter.empty
            and (subject_kwarg := subject_kwonlyargs.get(name)) is not None
            and subject_kwarg.default is Parameter.empty
        ):
            raise TypeCheckError(
                f"has a mandatory argument ({name}) that is optional in the protocol"
            )

    # A gradual protocol accepts any extra keyword-only argument, except one that
    # takes the name of a fixed parameter, which callers may pass by position
    protocol_arg_names = {param.name for param in protocol_args}
    if extra_kwonlyargs := [
        param.name
        for param in subject_kwonlyargs.values()
        if param.default is Parameter.empty
        and param.name not in protocol_kwonlyargs
        and (not is_gradual or param.name in protocol_arg_names)
    ]:
        raise TypeCheckError(
            "has mandatory keyword-only arguments not present in the protocol: "
            + ", ".join(extra_kwonlyargs)
        )


def _is_any_annotation(annotation: Any, namespace: dict[str, Any]) -> bool:
    if (
        annotation is Parameter.empty
        or annotation is Any
        or annotation is typing_extensions.Any
    ):
        return True

    # Deferred annotations arrive as strings. Resolve a plain (dotted) name in the
    # protocol's module without evaluating any expression.
    if not isinstance(annotation, str):
        return False

    # Quotes around a deferred annotation leave one pair in the string
    if (
        len(annotation) > 1
        and annotation[0] == annotation[-1]
        and annotation[0] in "'\""
    ):
        annotation = annotation[1:-1]

    names = annotation.split(".")
    if not all(name.isidentifier() for name in names):
        return False

    try:
        obj = namespace[names[0]]
        for name in names[1:]:
            obj = inspect.getattr_static(obj, name)
    except (KeyError, AttributeError):
        return False

    return obj is Any or obj is typing_extensions.Any


def _is_gradual_signature(sig: inspect.Signature, func: Any) -> bool:
    func = inspect.unwrap(getattr(func, "__func__", func))
    namespace = getattr(func, "__globals__", {})
    kinds = {
        param.kind: param.annotation
        for param in sig.parameters.values()
        if param.kind in (Parameter.VAR_POSITIONAL, Parameter.VAR_KEYWORD)
    }
    return len(kinds) == 2 and all(
        _is_any_annotation(annotation, namespace) for annotation in kinds.values()
    )


class _ProtocolCheckMemo(TypeCheckMemo):
    __slots__ = ("active_checks",)

    active_checks: set[tuple[int, int, bool]]


def check_protocol(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
    *,
    subclass_check: bool = False,
) -> None:
    pair = (id(value), id(origin_type), subclass_check)
    active_checks = (
        memo.active_checks if isinstance(memo, _ProtocolCheckMemo) else set()
    )
    if pair in active_checks:
        return

    # Each protocol implementation defines its own Self scope, but shares the
    # active pairs with nested protocol checks without changing the caller's memo.
    memo = _ProtocolCheckMemo(
        memo.globals,
        memo.locals,
        self_type=value if isclass(value) else type(value),
        config=memo.config,
    )
    memo.active_checks = active_checks
    active_checks.add(pair)
    try:
        _check_protocol(value, origin_type, args, memo, subclass_check)
    finally:
        active_checks.remove(pair)


def _protocol_callback(value: Any, subclass_check: bool) -> Any:
    if subclass_check:
        # A metaclass constructor does not make instances callable.
        if not any("__call__" in cls.__dict__ for cls in value.__mro__):
            raise AttributeError("__call__")

        return value.__call__

    # Classes are called through their metaclass. A __call__ set on an
    # individual instance cannot make a non-callable object callable.
    if isclass(value) or inspect.isroutine(value) or not callable(value):
        return value

    # For partials and builtins, the slot wrapper accepts arbitrary arguments.
    method = value.__call__
    return value if isinstance(method, MethodWrapperType) else method


def _check_protocol(  # noqa: C901
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
    subclass_check: bool,
) -> None:
    origin_annotations = typing.get_type_hints(origin_type)
    checking_class = isclass(value)
    for attrname in sorted(typing_extensions.get_protocol_members(origin_type)):
        if (annotation := origin_annotations.get(attrname)) is not None:
            if checking_class and typing.get_origin(annotation) is not typing.ClassVar:
                # a non-ClassVar annotation is an instance attribute (PEP 544) —
                # a class object isn't expected to have it set, and type
                # checkers accept that, so don't flag it as missing.
                continue

            try:
                subject_member = getattr(value, attrname)
            except AttributeError:
                raise TypeCheckError(
                    f"is not compatible with the {origin_type.__qualname__} "
                    f"protocol because it has no attribute named {attrname!r}"
                ) from None
            except Exception as exc:
                # The attribute lookup raised something other than AttributeError,
                # so we cannot tell whether the attribute is there. A __getattr__
                # that raises, or a property whose getter raises, is legal Python,
                # and letting that exception out would break the promise that
                # check_type() only raises TypeCheckError.
                raise TypeCheckError(
                    f"could not be checked against the {origin_type.__qualname__} "
                    f"protocol because reading its {attrname!r} attribute raised "
                    f"{type(exc).__name__}: {exc}"
                ) from exc

            try:
                if typing.get_origin(annotation) is typing.ClassVar:
                    annotation = get_args(annotation)[0]

                check_type_internal(subject_member, annotation, memo)
            except TypeCheckError as exc:
                raise TypeCheckError(
                    f"is not compatible with the {origin_type.__qualname__} "
                    f"protocol because its {attrname!r} attribute {exc}"
                ) from None
        elif callable(getattr(origin_type, attrname)):
            try:
                if attrname == "__call__":
                    subject_member = _protocol_callback(value, subclass_check)
                else:
                    subject_member = getattr(value, attrname)
            except AttributeError:
                raise TypeCheckError(
                    f"is not compatible with the {origin_type.__qualname__} "
                    f"protocol because it has no method named {attrname!r}"
                ) from None
            except Exception as exc:
                # As above: the lookup failed in a way that does not tell us
                # whether the method is present.
                raise TypeCheckError(
                    f"could not be checked against the {origin_type.__qualname__} "
                    f"protocol because reading its {attrname!r} method raised "
                    f"{type(exc).__name__}: {exc}"
                ) from exc

            if not callable(subject_member):
                raise TypeCheckError(
                    f"is not compatible with the {origin_type.__qualname__} "
                    f"protocol because its {attrname!r} attribute is not a callable"
                )

            # TODO: implement assignability checks for parameter and return value
            #  annotations
            try:
                check_signature_compatible(value, origin_type, attrname, subject_member)
            except TypeCheckError as exc:
                raise TypeCheckError(
                    f"is not compatible with the {origin_type.__qualname__} "
                    f"protocol because its {attrname!r} method {exc}"
                ) from None
        else:
            # `get_protocol_members` also returns the attributes a protocol body
            # defines by plain assignment, and the type checkers do not treat those
            # as members: mypy rejects such a declaration outright ("All protocol
            # members must have explicitly declared types") and pyright ignores it.
            # A property is the one remaining kind the spec allows that carries no
            # annotation -- the protocol body holds a property object, which is not
            # callable, so neither branch above matched and the member went
            # unchecked. Narrow this branch to that, so a concrete default in a
            # protocol body does not turn into a required attribute of every
            # subject. Left as it was, this made the checker stricter than both
            # type checkers and stricter than its own base head.
            if not isinstance(getattr(origin_type, attrname, None), property):
                continue

            # Require it to be present on the subject, which is the one thing that
            # can be established without a declared type. Use getattr_static so property
            # getters do not run during the presence check, matching the behavior of
            # runtime_checkable protocols (isinstance) on Python 3.12+.
            try:
                inspect.getattr_static(value, attrname)
            except AttributeError:
                raise TypeCheckError(
                    f"is not compatible with the {origin_type.__qualname__} "
                    f"protocol because it has no attribute named {attrname!r}"
                ) from None


def check_byteslike(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if not isinstance(value, (bytearray, bytes, memoryview)):
        raise TypeCheckError("is not bytes-like")


def check_self(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    if memo.self_type is None:
        raise TypeCheckError("cannot be checked against Self outside of a method call")

    if isclass(value):
        if not issubclass(value, memo.self_type):
            raise TypeCheckError(
                f"is not a subclass of the self type ({qualified_name(memo.self_type)})"
            )
    elif not isinstance(value, memo.self_type):
        raise TypeCheckError(
            f"is not an instance of the self type ({qualified_name(memo.self_type)})"
        )


def check_paramspec(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    pass  # No-op for now


UNRESOLVED_FORWARDREF = object()


def _resolve_generic_argument(arg: Any, origin_type: Any, memo: TypeCheckMemo) -> Any:
    # Builtin generics retain quoted names as plain strings. Look up names
    # without evaluating expressions or changing strings passed to check_type().
    if type(arg) is not str or not arg.isidentifier():
        return arg

    module = memo._defining_module
    if module and module in sys.modules and arg in vars(sys.modules[module]):
        return vars(sys.modules[module])[arg]

    if arg in memo.locals:
        return memo.locals[arg]

    if arg in memo.globals:
        return memo.globals[arg]
    if arg in vars(builtins):
        return vars(builtins)[arg]

    # type[...] must never pass a raw string to issubclass().
    return ForwardRef(arg) if origin_type is type else arg


def resolve_forwardref(
    annotation: ForwardRef,
    memo: TypeCheckMemo,
    *,
    unresolved_fallback: Any = UNRESOLVED_FORWARDREF,
) -> Any:
    try:
        return evaluate_forwardref(annotation, memo)
    except NameError:
        if unresolved_fallback is not UNRESOLVED_FORWARDREF:
            return unresolved_fallback
        if memo.config.forward_ref_policy is ForwardRefPolicy.ERROR:
            raise
        elif memo.config.forward_ref_policy is ForwardRefPolicy.WARN:
            warnings.warn(
                f"Cannot resolve forward reference {annotation.__forward_arg__!r}",
                TypeHintWarning,
                stacklevel=get_stacklevel(),
            )

        return UNRESOLVED_FORWARDREF


def check_never(
    value: Any,
    origin_type: Any,
    args: tuple[Any, ...],
    memo: TypeCheckMemo,
) -> None:
    raise TypeCheckError(f"is not compatible with {get_type_name(origin_type)}")


_UNSUBSTITUTED = object()


def _bind_type_alias_params(
    type_params: tuple[Any, ...], args: tuple[Any, ...]
) -> dict[Any, Any] | None:
    """Bind alias parameters, letting one TypeVarTuple absorb the extra arguments."""
    variadic = [
        index
        for index, param in enumerate(type_params)
        if isinstance(param, typing_extensions.TypeVarTuple)
    ]
    if len(variadic) != 1:
        return None
    index = variadic[0]
    trailing = len(type_params) - index - 1
    if len(args) < index + trailing:
        return None

    stop = len(args) - trailing
    bound: dict[Any, Any] = {
        param: args[offset] for offset, param in enumerate(type_params[:index])
    }
    bound[type_params[index]] = tuple(args[index:stop])
    bound.update({
        param: args[stop + offset]
        for offset, param in enumerate(type_params[index + 1 :])
    })
    return bound


def _unpack_origins() -> set[Any]:
    origins = {typing_extensions.Unpack, getattr(typing, "Unpack", None)}
    origins.discard(None)
    return origins


def _apply_alias_substitution(hint: Any, bound: dict[Any, Any]) -> Any:
    # On Python 3.10, Unpack[Ts] is a TypeVar. Check it before the TypeVar branch,
    # or the unpacked arguments are never spliced into the surrounding type.
    origin = get_origin(hint)
    unpack_origins = _unpack_origins()
    if origin in unpack_origins:
        hint_args = get_args(hint)
        inner = hint_args[0] if hint_args else None
        if inner in bound and isinstance(bound[inner], tuple):
            return bound[inner]
        return origin[_substitute_type_parameters(inner, bound)]
    if isinstance(hint, typing_extensions.TypeVarTuple):
        return bound.get(hint, hint)
    if isinstance(hint, TypeVar):
        return bound.get(hint, hint)
    if origin is None:
        return hint

    hint_args = get_args(hint)
    rebuilt: list[Any] = []
    for arg in hint_args:
        replaced = _apply_alias_substitution(arg, bound)
        if replaced is _UNSUBSTITUTED:
            return _UNSUBSTITUTED
        if get_origin(arg) in unpack_origins and isinstance(replaced, tuple):
            rebuilt.extend(replaced)
        else:
            rebuilt.append(replaced)
    try:
        return origin[tuple(rebuilt)]
    except TypeError:
        return _UNSUBSTITUTED


def _substitute_unpacked_alias(
    value: Any, type_params: tuple[Any, ...], args: tuple[Any, ...]
) -> Any:
    """Expand ``Unpack`` when ``GenericAlias.__getitem__`` cannot.

    On Python 3.10, ``Tuple[Unpack[Ts]][int, str]`` raises ``KeyError`` instead of
    becoming ``tuple[int, str]``. Rebuilding the alias keeps the check in place.
    """
    bound = _bind_type_alias_params(type_params, args)
    if bound is None:
        return _UNSUBSTITUTED
    substituted = _apply_alias_substitution(value, bound)
    if type(substituted) is tuple:
        return _UNSUBSTITUTED
    return substituted


def _hashable_alias_args(args: tuple[Any, ...]) -> tuple[Any, ...]:
    """Return alias arguments that can be stored in a set.

    ``Fn[[int]]`` for ``type Fn[**P] = Callable[P, int]`` puts the ``ParamSpec``
    arguments in a list. That list cannot be a set member, so the cycle key
    raised ``TypeError: unhashable type: list``.
    """

    def freeze(item: Any) -> Any:
        if isinstance(item, list):
            return tuple(freeze(part) for part in item)
        if isinstance(item, tuple):
            return tuple(freeze(part) for part in item)
        try:
            hash(item)
        except TypeError:
            return id(item)
        return item

    return tuple(freeze(arg) for arg in args)


def _expansion_argument(arg: Any) -> Any:
    # A concrete container ends alias expansion, even when its items grow
    # indefinitely along a recursive branch (A[T] = T | A[list[T]]). Keep this
    # simplification local to expansion. Type comparisons need the item types.
    while (origin := get_origin(arg)) is Annotated:
        arg = get_args(arg)[0]

    if (
        isclass(origin)
        and origin not in (Union, UnionType)
        and not is_typeddict(origin)
    ):
        return origin
    return arg


def _has_fixed_alias_cycle(alias: Any) -> bool:
    """Follow alias definitions only while their outer target is fixed."""
    seen: set[int] = set()
    while type(alias) in type_alias_types:
        if id(alias) in seen:
            return True

        seen.add(id(alias))
        target = alias.__value__
        while get_origin(target) is Annotated:
            target = get_args(target)[0]

        origin = get_origin(target)
        alias = target if origin is None else origin

    return False


def _expand_parametrized_aliases(
    annotation: Any, seen_aliases: set[tuple[int, tuple[Any, ...]]]
) -> Any:
    """Substitute parametrized aliases until the annotation is not one of them.

    Leave bare aliases for the normal lookup loop, which preserves their
    metadata. Return _missing for a cycle, since None is a valid alias argument.
    """

    while True:
        origin_type = get_origin(annotation)
        if type(origin_type) not in type_alias_types or not get_args(annotation):
            return annotation
        args = get_args(annotation)
        key_args = tuple(_expansion_argument(arg) for arg in args)
        key = (id(origin_type), _hashable_alias_args(key_args))
        # Growing aliases such as A[T] = A[list[T]] never repeat a key.
        if key in seen_aliases or _has_fixed_alias_cycle(origin_type):
            return _missing
        seen_aliases.add(key)
        annotation = substitute_type_alias_args(origin_type, args)


def substitute_type_alias_args(alias: Any, args: tuple[Any, ...]) -> Any:
    value = alias.__value__
    if isinstance(value, TypeVar):
        # `type Identity[T] = T` stores the type variable itself. It has no
        # `__parameters__`, so the generic-alias path below would leave it unbound.
        return dict(zip(alias.__type_params__, args)).get(value, value)
    params = getattr(value, "__parameters__", ())
    if not params:
        return value
    elif (
        get_origin(value) is tuple
        and len(alias.__type_params__) == len(args)
        and not any(isinstance(p, typing_extensions.TypeVarTuple) for p in params)
        and any(get_origin(item) in _unpack_origins() for item in get_args(value))
    ):
        # Python 3.10 treats Unpack[tuple[T, ...]] as a TypeVar when
        # subscribing the enclosing tuple. Reuse the field substitution fallback.
        bindings = dict(zip(alias.__type_params__, args))
        return _substitute_type_parameters(value, bindings)
    elif params == alias.__type_params__:
        try:
            return value[args]
        except KeyError:
            if not any(
                isinstance(param, typing_extensions.TypeVarTuple) for param in params
            ):
                raise
            substituted = _substitute_unpacked_alias(value, params, args)
            if substituted is _UNSUBSTITUTED:
                raise
            return substituted
    elif any(
        isinstance(param, typing_extensions.TypeVarTuple)
        for param in alias.__type_params__
    ):
        # A TypeVarTuple absorbs a variable number of arguments, so the arguments
        # can't be matched to the reordered type parameters by position
        return Any

    typevar_map = dict(zip(alias.__type_params__, args))
    return value[tuple(typevar_map.get(param, param) for param in params)]


def check_type_internal(  # noqa: C901
    value: Any,
    annotation: Any,
    memo: TypeCheckMemo,
    *,
    seen: set[Any] | None = None,
) -> None:
    """
    Check that the given object is compatible with the given type annotation.

    This function should only be used by type checker callables. Applications should use
    :func:`~.check_type` instead.

    :param value: the value to check
    :param annotation: the type annotation to check against
    :param memo: a memo object containing configuration and information necessary for
        looking up forward references
    :param seen: forward references already resolved by the caller, if any
    """

    seen_aliases: set[tuple[int, tuple[Any, ...]]] | None = None
    extras: tuple[Any, ...] = ()
    while True:
        while True:
            if isinstance(annotation, ForwardRef):
                if seen is None:
                    seen = set()
                elif annotation in seen:
                    return

                seen.add(annotation)
                annotation = resolve_forwardref(annotation, memo)
                if annotation is UNRESOLVED_FORWARDREF:
                    return
            elif (origin_type := get_origin(annotation)) is Annotated:
                annotation, *extras_ = get_args(annotation)
                extras = (*extras_, *extras)
            elif origin_type is Final:
                annotation = get_args(annotation)[0]
            elif type(origin_type) in type_alias_types and get_args(annotation):
                if seen_aliases is None:
                    seen_aliases = set()

                annotation = _expand_parametrized_aliases(annotation, seen_aliases)
                if annotation is _missing:
                    return
            else:
                break

        extractors = _mock_extractors.get()
        if extractors and _check_mock(value, annotation, extractors, memo):
            return
        if isinstance(value, Mock):
            return

        # Skip type checks if value is an instance of a class that inherits from Any
        if not isclass(value) and SubclassableAny in type(value).__bases__:
            return

        if not extras and (annotation is Any or annotation is SubclassableAny):
            return

        if origin_type is not None:
            args = get_args(annotation)

            # Compatibility hack to distinguish between unparametrized and empty tuple
            # (tuple[()]), necessary due to https://github.com/python/cpython/issues/91137
            if origin_type in (tuple, Tuple) and annotation is not Tuple and not args:
                args = ((),)
        else:
            origin_type = annotation
            args = ()

        for lookup_func in checker_lookup_functions:
            checker = lookup_func(origin_type, args, extras)
            if checker:
                if (
                    lookup_func is builtin_checker_lookup
                    and isinstance(annotation, types.GenericAlias)
                    and checker is not check_callable
                    and str in map(type, args)
                ):
                    args = tuple(
                        _resolve_generic_argument(arg, origin_type, memo)
                        for arg in args
                    )
                checker(value, origin_type, args, memo)
                return

        if type(origin_type) in type_alias_types and not args:
            if seen is None:
                seen = set()
            elif origin_type in seen:
                return

            seen.add(origin_type)
            annotation = origin_type.__value__
            if type(annotation) is str and annotation == origin_type.__name__:
                return

            extras = ()
            continue

        break

    if origin_type is Any or origin_type is SubclassableAny:
        return

    if isclass(origin_type):
        if not isinstance(value, origin_type):
            raise TypeCheckError(f"is not an instance of {qualified_name(origin_type)}")
    elif type(origin_type) is str:
        warnings.warn(
            f"Skipping type check against {origin_type!r}; this looks like a "
            f"string-form forward reference imported from another module",
            TypeHintWarning,
            stacklevel=get_stacklevel(),
        )


# Equality checks are applied to these
origin_type_checkers: dict[
    Any, Callable[[Any, Any, tuple[Any, ...], TypeCheckMemo], None]
] = {
    bytes: check_byteslike,
    AbstractSet: check_set,
    BinaryIO: check_io,
    Callable: check_callable,
    collections.abc.Callable: check_callable,
    complex: check_number,
    collections.deque: check_sequence,
    dict: check_mapping,
    Dict: check_mapping,
    float: check_number,
    frozenset: check_set,
    IO: check_io,
    collections.abc.ItemsView: check_items_view,
    ItemsView: check_items_view,
    collections.abc.KeysView: check_keys_or_values_view,
    KeysView: check_keys_or_values_view,
    list: check_list,
    List: check_list,
    typing.Literal: check_literal,
    Mapping: check_mapping,
    MutableMapping: check_mapping,
    MutableSequence: check_sequence,
    MutableSet: check_set,
    re.Match: check_pattern_or_match,
    Match: check_pattern_or_match,
    None: check_none,
    typing.NoReturn: check_never,
    re.Pattern: check_pattern_or_match,
    Pattern: check_pattern_or_match,
    collections.Counter: check_counter,
    Counter: check_counter,
    collections.abc.Mapping: check_mapping,
    collections.abc.MutableMapping: check_mapping,
    collections.abc.MutableSequence: check_sequence,
    collections.abc.MutableSet: check_set,
    collections.ChainMap: check_mapping,
    ChainMap: check_mapping,
    collections.defaultdict: check_mapping,
    DefaultDict: check_mapping,
    collections.OrderedDict: check_mapping,
    OrderedDict: check_mapping,
    collections.UserDict: check_mapping,
    collections.UserList: check_user_list,
    types.MappingProxyType: check_mapping,
    Sequence: check_sequence,
    collections.abc.Sequence: check_sequence,
    Collection: check_collection,
    collections.abc.Collection: check_collection,
    TypingIterable: check_iterable,
    collections.abc.Iterable: check_iterable,
    Reversible: check_collection,
    collections.abc.Reversible: check_collection,
    collections.abc.Set: check_set,
    set: check_set,
    Set: check_set,
    TextIO: check_io,
    tuple: check_tuple,
    Tuple: check_tuple,
    type: check_class,
    Type: check_class,
    TypeGuard: check_typeguard,
    collections.abc.ValuesView: check_keys_or_values_view,
    ValuesView: check_keys_or_values_view,
    Union: check_union,
    UnionType: check_uniontype,
    # On some versions of Python, these may simply be re-exports from "typing",
    # but exactly which Python versions is subject to change.
    # It's best to err on the safe side and just always specify these.
    typing_extensions.Literal: check_literal,
    typing_extensions.LiteralString: check_literal_string,
    typing_extensions.Never: check_never,
    typing_extensions.Self: check_self,
    typing_extensions.TypeGuard: check_typeguard,
    typing_extensions.TypeIs: check_typeguard,
}

if sys.version_info >= (3, 11):
    origin_type_checkers.update({
        typing.LiteralString: check_literal_string,
        typing.Never: check_never,
        typing.Self: check_self,
    })

if sys.version_info >= (3, 13):
    origin_type_checkers[typing.TypeIs] = check_typeguard

if sys.version_info >= (3, 12):
    type_alias_types = (typing_extensions.TypeAliasType, typing.TypeAliasType)
else:
    type_alias_types = (typing_extensions.TypeAliasType,)


def _checker_with_defining_module(checker: TypeCheckerCallable) -> TypeCheckerCallable:
    def wrapped(
        value: Any, origin_type: Any, args: tuple[Any, ...], memo: TypeCheckMemo
    ) -> None:
        previous = memo._defining_module
        module = getattr(origin_type, "__module__", None)
        if previous is module:
            checker(value, origin_type, args, memo)
            return
        memo._defining_module = module if isinstance(module, str) else None
        try:
            checker(value, origin_type, args, memo)
        finally:
            memo._defining_module = previous

    return wrapped


def builtin_checker_lookup(  # noqa: C901
    origin_type: Any, args: tuple[Any, ...], extras: tuple[Any, ...]
) -> TypeCheckerCallable | None:
    if (
        extras
        and (origin_type is int or origin_type is float or origin_type is complex)
        and any(extra is NoBool or type(extra) is NoBool for extra in extras)
    ):
        return check_number_without_bool

    if (
        extras
        and (origin_type is Callable or origin_type is collections.abc.Callable)
        and any(
            item is CheckSignature or type(item) is CheckSignature for item in extras
        )
    ):
        return _check_callable_annotations

    checker = origin_type_checkers.get(origin_type)
    if checker is not None:
        return checker
    elif is_typeddict(origin_type):
        return _check_typed_dict_in_module
    elif isclass(origin_type) and issubclass(
        origin_type,
        Tuple,  # type: ignore[arg-type]
    ):
        # NamedTuple
        return _check_tuple_in_module
    elif getattr(origin_type, "_is_protocol", False):
        return check_protocol
    elif isinstance(origin_type, ParamSpec):
        return check_paramspec
    elif isinstance(origin_type, TypeVar):
        return check_typevar
    elif origin_type.__class__ is NewType:
        return check_newtype
    elif isinstance(origin_type, _sentinel_types):
        return check_sentinel

    return None


_check_typed_dict_in_module = _checker_with_defining_module(check_typed_dict)
_check_tuple_in_module = _checker_with_defining_module(check_tuple)

checker_lookup_functions.append(builtin_checker_lookup)


def load_plugins() -> None:
    """
    Load all type checker lookup functions from entry points.

    All entry points from the ``typeguard.checker_lookup`` group are loaded, and the
    returned lookup functions are added to :data:`typeguard.checker_lookup_functions`.

    .. note:: This function is called implicitly on import, unless the
        ``TYPEGUARD_DISABLE_PLUGIN_AUTOLOAD`` environment variable is present.
    """

    for ep in entry_points(group="typeguard.checker_lookup"):
        try:
            plugin = ep.load()
        except Exception as exc:  # noqa: BLE001
            warnings.warn(
                f"Failed to load plugin {ep.name!r}: {qualified_name(exc)}: {exc}",
                stacklevel=2,
            )
            continue

        if not callable(plugin):
            warnings.warn(
                f"Plugin {ep} returned a non-callable object: {plugin!r}", stacklevel=2
            )
            continue

        checker_lookup_functions.insert(0, plugin)
