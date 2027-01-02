from __future__ import annotations

import collections.abc
import sys
import warnings
from collections.abc import Callable as ABCCallable
from collections.abc import Iterable, Sequence
from inspect import Parameter, getattr_static, signature
from itertools import islice
from types import GenericAlias
from typing import (
    Any,
    Callable,
    ForwardRef,
    NoReturn,
    TypeVar,
    Union,
    get_type_hints,
    overload,
)

from . import _suppression
from ._checkers import (
    BINARY_MAGIC_METHODS,
    UNRESOLVED_FORWARDREF,
    check_type_internal,
    resolve_forwardref,
    resolve_generator_type,
)
from ._config import (
    CollectionCheckStrategy,
    ForwardRefPolicy,
    TypeCheckConfiguration,
)
from ._exceptions import TypeCheckError, TypeCheckWarning
from ._memo import TypeCheckMemo
from ._utils import find_function, get_stacklevel, qualified_name

if sys.version_info >= (3, 11):
    from typing import Literal, Never, TypeAlias
else:
    from typing_extensions import Literal, Never, TypeAlias

T = TypeVar("T")
R = TypeVar("R")
TypeCheckFailCallback: TypeAlias = Callable[[TypeCheckError, TypeCheckMemo], Any]


def _subscript_annotation(origin: Any, args: Any) -> Any:
    """Preserve deferred type arguments on classes generic only in stubs."""
    try:
        return origin[args]
    except TypeError as exc:
        # Never mask a rejection by a real subscription implementation.
        missing = object()
        if (
            exc.__traceback__ is not None
            and exc.__traceback__.tb_next is None
            and issubclass(type(origin), type)
            and origin.__module__ != "builtins"
            and getattr_static(type(origin), "__getitem__", missing) is missing
            and getattr_static(origin, "__class_getitem__", missing) is missing
        ):
            return GenericAlias(origin, args)

        raise


def _is_callable_annotation(origin: object) -> bool:
    return origin is Callable or origin is ABCCallable


@overload
def check_type(
    value: object,
    expected_type: type[T],
    *,
    forward_ref_policy: ForwardRefPolicy = ...,
    typecheck_fail_callback: TypeCheckFailCallback | None = ...,
    collection_check_strategy: CollectionCheckStrategy = ...,
    argname: str | None = ...,
    return_callback_result: Literal[False] = ...,
) -> T: ...


@overload
def check_type(
    value: object,
    expected_type: type[T],
    *,
    forward_ref_policy: ForwardRefPolicy = ...,
    typecheck_fail_callback: Callable[[TypeCheckError, TypeCheckMemo], R],
    collection_check_strategy: CollectionCheckStrategy = ...,
    argname: str | None = ...,
    return_callback_result: Literal[True],
) -> T | R: ...


@overload
def check_type(
    value: object,
    expected_type: Any,
    *,
    forward_ref_policy: ForwardRefPolicy = ...,
    typecheck_fail_callback: TypeCheckFailCallback | None = ...,
    collection_check_strategy: CollectionCheckStrategy = ...,
    argname: str | None = ...,
    return_callback_result: bool = ...,
) -> Any: ...


def check_type(
    value: object,
    expected_type: Any,
    *,
    forward_ref_policy: ForwardRefPolicy = TypeCheckConfiguration().forward_ref_policy,
    typecheck_fail_callback: TypeCheckFailCallback | None = (
        TypeCheckConfiguration().typecheck_fail_callback
    ),
    collection_check_strategy: CollectionCheckStrategy = (
        TypeCheckConfiguration().collection_check_strategy
    ),
    argname: str | None = None,
    return_callback_result: bool = False,
) -> Any:
    """
    Ensure that ``value`` matches ``expected_type``.

    The types from the :mod:`typing` module do not support :func:`isinstance` or
    :func:`issubclass` so a number of type specific checks are required. This function
    knows which checker to call for which type.

    This function wraps :func:`~.check_type_internal` in the following ways:

    * Respects type checking suppression (:func:`~.suppress_type_checks`)
    * Forms a :class:`~.TypeCheckMemo` from the current stack frame
    * Calls the configured type check fail callback if the check fails

    Note that this function is independent of the globally shared configuration in
    :data:`typeguard.config`. This means that usage within libraries is safe from being
    affected configuration changes made by other libraries or by the integrating
    application. Instead, configuration options have the same default values as their
    corresponding fields in :class:`TypeCheckConfiguration`.

    :param value: value to be checked against ``expected_type``
    :param expected_type: a class or generic type instance, or a tuple of such things
    :param forward_ref_policy: see :attr:`TypeCheckConfiguration.forward_ref_policy`
    :param typecheck_fail_callback:
        see :attr:`TypeCheckConfiguration.typecheck_fail_callback`
    :param collection_check_strategy:
        see :attr:`TypeCheckConfiguration.collection_check_strategy`
    :param argname: a name for ``value`` to use in the error message, in place of
        just the type name of the value (for example, ``argname="config"`` turns
        ``int is not an instance of str`` into
        ``config (int) is not an instance of str``)
    :param return_callback_result: on a type mismatch, return the value from
        ``typecheck_fail_callback``, including ``None``. By default, callback return
        values are ignored. This option only affects direct calls to this function.
    :return: ``value``, or the callback result if requested and the check failed
    :raises TypeCheckError: if there is a type mismatch

    """
    if type(expected_type) is tuple:
        expected_type = Union[expected_type]

    config = TypeCheckConfiguration(
        forward_ref_policy=forward_ref_policy,
        typecheck_fail_callback=typecheck_fail_callback,
        collection_check_strategy=collection_check_strategy,
    )

    if _suppression.is_suppressed() or expected_type is Any:
        return value

    frame = sys._getframe(1)
    memo = TypeCheckMemo(frame.f_globals, frame.f_locals, config=config)
    try:
        check_type_internal(value, expected_type, memo)
    except TypeCheckError as exc:
        qualname = qualified_name(value, add_class_prefix=True)
        if argname:
            exc.append_path_element(f"{argname} ({qualname})")
        else:
            exc.append_path_element(qualname)

        if config.typecheck_fail_callback:
            replacement = config.typecheck_fail_callback(exc, memo)
            if return_callback_result:
                return replacement
        else:
            raise

    return value


def check_argument_types() -> Literal[True]:
    """
    Check that the argument values match the annotated types.

    Unless both ``args`` and ``kwargs`` are provided, the information will be retrieved from
    the previous stack frame (ie. from the function that called this).

    :return: ``True``
    :raises TypeCheckError: if there is an argument type mismatch

    .. version-changed:: 4.5.0
       This function was restored since its removal in v3.0.0.

    """
    # faster than inspect.currentframe(), but not officially
    # supported in all python implementations
    frame = sys._getframe(1)
    func = find_function(frame)
    f_locals = frame.f_locals
    sig = signature(func, globals=frame.f_globals, locals=frame.f_locals)
    memo_locals = {k: v for k, v in f_locals.items() if k not in sig.parameters}
    memo = TypeCheckMemo(frame.f_globals, memo_locals)
    arguments = {}
    for param in sig.parameters.values():
        if param.annotation is Parameter.empty or param.annotation is Any:
            continue

        annotation: Any = param.annotation
        if isinstance(annotation, str):
            # Undo the effect of ``from __future__ import annotations`` (PEP 563),
            # which leaves annotations as plain strings. Wrapping them in
            # ForwardRef allows resolving them against the caller's namespace
            # below, like ``@typechecked`` and :func:`check_return_type` do.
            annotation = ForwardRef(annotation)

        if param.kind is Parameter.VAR_POSITIONAL:
            annotation = tuple[annotation, ...]
        elif param.kind is Parameter.VAR_KEYWORD:
            annotation = dict[str, annotation]

        arguments[param.name] = (f_locals[param.name], annotation)

    return check_argument_types_internal(func.__name__, arguments, memo)


def _resolve_annotation(
    annotation: Any, memo: TypeCheckMemo
) -> tuple[Any, set[Any] | None]:
    if isinstance(annotation, str):
        annotation = ForwardRef(annotation)

    seen: set[Any] | None = None
    while isinstance(annotation, ForwardRef):
        if seen is None:
            seen = set()
        elif annotation in seen:
            return Any, seen

        seen.add(annotation)
        fallback = (
            Never
            if annotation.__forward_arg__ in ("NoReturn", "Never")
            else UNRESOLVED_FORWARDREF
        )
        annotation = resolve_forwardref(annotation, memo, unresolved_fallback=fallback)
        if annotation is UNRESOLVED_FORWARDREF:
            return Any, seen

    return annotation, seen


def check_argument_types_internal(
    func_name: str,
    arguments: dict[str, tuple[Any, Any]],
    memo: TypeCheckMemo,
) -> Literal[True]:
    if _suppression.is_suppressed():
        return True

    for argname, (value, annotation) in arguments.items():
        annotation, seen = _resolve_annotation(annotation, memo)
        if annotation is NoReturn or annotation is Never:
            exc = TypeCheckError(
                f"{func_name}() was declared never to be called but it was"
            )
            if memo.config.typecheck_fail_callback:
                memo.config.typecheck_fail_callback(exc, memo)
                continue
            else:
                raise exc

        try:
            check_type_internal(value, annotation, memo, seen=seen)
        except TypeCheckError as exc:
            qualname = qualified_name(value, add_class_prefix=True)
            exc.append_path_element(f'argument "{argname}" ({qualname})')
            if memo.config.typecheck_fail_callback:
                memo.config.typecheck_fail_callback(exc, memo)
            else:
                raise

    return True


def check_return_type(retval: T) -> T:
    """
    Check that the return value is compatible with the return value annotation in the function.

    :param retval: the value about to be returned from the call
    :return: ``retval`` unchanged
    :raises TypeCheckError: if there is a type mismatch

    .. version-changed:: 4.5.0
       This function was restored since its removal in v3.0.0.

    """
    # faster than inspect.currentframe(), but not officially
    # supported in all python implementations
    frame = sys._getframe(1)
    func = find_function(frame)
    memo = TypeCheckMemo(frame.f_globals, frame.f_locals)
    type_hints = get_type_hints(func, frame.f_globals, frame.f_locals)
    if "return" not in type_hints:
        # No return annotation, so there is nothing to check against - the same
        # treatment unannotated parameters get in check_argument_types()
        return retval
    return check_return_type_internal(func.__name__, retval, type_hints["return"], memo)


def check_return_type_internal(
    func_name: str,
    retval: T,
    annotation: Any,
    memo: TypeCheckMemo,
    is_generator: bool = False,
) -> T:
    if _suppression.is_suppressed():
        return retval

    annotation, seen = _resolve_annotation(annotation, memo)
    # In a generator function, an annotation that was not recognized as a generator
    # type when the code was instrumented can still turn out to be an alias of one
    if is_generator and (generator_type := resolve_generator_type(annotation, memo)):
        # Like with an unaliased annotation, only Generator declares a return type
        origin_type, args = generator_type
        return_type = Any
        if origin_type is collections.abc.Generator and len(args) == 3:
            return_type = args[2]

        annotation, seen = _resolve_annotation(return_type, memo)

    if annotation is NoReturn or annotation is Never:
        exc = TypeCheckError(f"{func_name}() was declared never to return but it did")
        if memo.config.typecheck_fail_callback:
            memo.config.typecheck_fail_callback(exc, memo)
            return retval
        else:
            raise exc

    try:
        check_type_internal(retval, annotation, memo, seen=seen)
    except TypeCheckError as exc:
        # Allow NotImplemented if this is a binary magic method (__eq__() et al)
        if retval is NotImplemented and annotation is bool:
            # This does (and cannot) not check if it's actually a method
            func_name = func_name.rsplit(".", 1)[-1]
            if func_name in BINARY_MAGIC_METHODS:
                return retval

        qualname = qualified_name(retval, add_class_prefix=True)
        exc.append_path_element(f"the return value ({qualname})")
        if memo.config.typecheck_fail_callback:
            memo.config.typecheck_fail_callback(exc, memo)
        else:
            raise

    return retval


def check_send_type(
    func_name: str,
    sendval: T,
    annotation: Any,
    memo: TypeCheckMemo,
) -> T:
    if _suppression.is_suppressed():
        return sendval

    annotation, seen = _resolve_annotation(annotation, memo)
    if annotation is NoReturn or annotation is Never:
        exc = TypeCheckError(
            f"{func_name}() was declared never to be sent a value to but it was"
        )
        if memo.config.typecheck_fail_callback:
            memo.config.typecheck_fail_callback(exc, memo)
            return sendval
        else:
            raise exc

    try:
        check_type_internal(sendval, annotation, memo, seen=seen)
    except TypeCheckError as exc:
        qualname = qualified_name(sendval, add_class_prefix=True)
        exc.append_path_element(f"the value sent to generator ({qualname})")
        if memo.config.typecheck_fail_callback:
            memo.config.typecheck_fail_callback(exc, memo)
        else:
            raise

    return sendval


def check_yield_type(
    func_name: str,
    yieldval: T,
    annotation: Any,
    memo: TypeCheckMemo,
) -> T:
    if _suppression.is_suppressed():
        return yieldval

    annotation, seen = _resolve_annotation(annotation, memo)
    if annotation is NoReturn or annotation is Never:
        exc = TypeCheckError(f"{func_name}() was declared never to yield but it did")
        if memo.config.typecheck_fail_callback:
            memo.config.typecheck_fail_callback(exc, memo)
            return yieldval
        else:
            raise exc

    try:
        check_type_internal(yieldval, annotation, memo, seen=seen)
    except TypeCheckError as exc:
        qualname = qualified_name(yieldval, add_class_prefix=True)
        exc.append_path_element(f"the yielded value ({qualname})")
        if memo.config.typecheck_fail_callback:
            memo.config.typecheck_fail_callback(exc, memo)
        else:
            raise

    return yieldval


def _unpack_assignment(
    value: Any, targets: list[tuple[str, Any]]
) -> tuple[Iterable[Any], list[Any]]:
    """Return the items to unpack and the values to check against each target."""
    star = next(
        (i for i, (name, _) in enumerate(targets) if name.startswith("*")), None
    )
    if star is None:
        # Python reads at most one extra item to detect too many values.
        items = list(islice(value, len(targets) + 1))
        # Keep the original size in Python's "too many values" error for
        # built-in containers. A truncated list would report the wrong size.
        if type(value) in (list, tuple, dict):
            return value, items

        return iter(items), items

    # PyPy collects the whole sequence before splitting off the prefix.
    # Let the interpreter handle iteration and length hints in that case.
    if star == 0 or sys.implementation.name == "pypy":
        (*items,) = value
    else:
        iterator = iter(value)
        items = []
        try:
            for _ in range(star):
                items.append(next(iterator))
        except StopIteration:
            return items, items

        items.extend(iterator)

    if len(items) < len(targets) - 1:
        return items, items

    end = len(items) - (len(targets) - star - 1)
    return items, [*items[:star], items[star:end], *items[end:]]


def check_variable_assignment(
    value: Any,
    groups: Sequence[list[tuple[str, Any]] | tuple[str, Any]],
    memo: TypeCheckMemo,
) -> Any:
    if _suppression.is_suppressed():
        return value

    value_to_return = value
    for targets in groups:
        if isinstance(targets, list):
            value_to_return, assigned = _unpack_assignment(value, targets)

            # Let Python raise the usual unpacking error.
            if len(assigned) != len(targets):
                break

            values_to_check = [
                (item, name.removeprefix("*"), annotation)
                for item, (name, annotation) in zip(assigned, targets, strict=True)
            ]
        else:  # single target, no unpacking
            values_to_check = [(value,) + targets]

        for val, varname, annotation in values_to_check:
            try:
                check_type_internal(val, annotation, memo)
            except TypeCheckError as exc:
                qualname = qualified_name(val, add_class_prefix=True)
                exc.append_path_element(f"value assigned to {varname} ({qualname})")
                if memo.config.typecheck_fail_callback:
                    memo.config.typecheck_fail_callback(exc, memo)
                else:
                    raise

    return value_to_return


def warn_on_error(exc: TypeCheckError, memo: TypeCheckMemo) -> None:
    """
    Emit a warning on a type mismatch.

    This is intended to be used as an error handler in
    :attr:`TypeCheckConfiguration.typecheck_fail_callback`.

    """
    warnings.warn(TypeCheckWarning(str(exc)), stacklevel=get_stacklevel())
