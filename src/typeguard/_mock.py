from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TypeVar, get_origin
from unittest.mock import NonCallableMock

from ._exceptions import TypeCheckError
from ._memo import TypeCheckMemo

_Extractors = Mapping[type, Callable[[Any], type | None]]
_mock_extractors: ContextVar[_Extractors | None] = ContextVar(
    "typeguard_mock_extractors", default=None
)


def _unittest_spec(mock: NonCallableMock) -> type | None:
    # Mock instances expose their spec via __class__. Without a spec this
    # returns the actual (dynamically generated) mock class.
    cls = mock.__class__
    return None if cls is type(mock) else cls


@contextmanager
def check_mock_specs(extractors: _Extractors | None = None) -> Iterator[None]:
    """
    Check mock specifications in the current context, including nested values.

    Standard library mocks are supported automatically. Pass a mapping from
    third-party mock classes to functions returning the specification class
    or ``None`` for an unspecced mock. Nested contexts inherit their parent's
    extractors and can override them.
    """
    handlers: dict[type, Callable[[Any], type | None]] = {
        NonCallableMock: _unittest_spec
    }
    if inherited := _mock_extractors.get():
        handlers.update(inherited)

    if extractors:
        handlers.update(extractors)

    token = _mock_extractors.set(handlers)
    try:
        yield
    finally:
        _mock_extractors.reset(token)


def _resolve_spec_target(annotation: Any, self_type: type) -> Any:
    # Mock handling runs before the normal TypeVar checker. Reuse its
    # concrete bindings, including those in a union such as T | None.
    from ._checkers import _generic_base_argument

    def resolve(param: Any) -> Any:
        if isinstance(param, TypeVar):
            resolved = _generic_base_argument(self_type, param)
            if resolved is not None:
                return resolved

        return param

    if get_origin(annotation) is not None:
        params = getattr(annotation, "__parameters__", ())
        if params and all(isinstance(p, TypeVar) for p in params):
            return annotation[tuple(resolve(p) for p in params)]

    return resolve(annotation)


def _check_mock(
    value: Any, annotation: Any, extractors: _Extractors, memo: TypeCheckMemo
) -> bool:
    from ._compat import is_type_compatible

    # Match the real MRO, not the class a mock pretends to be. Comparing
    # identities also avoids hashing an unrelated class with a custom metaclass.
    extractor = next(
        (
            handler
            for cls in type(value).__mro__
            for base, handler in extractors.items()
            if cls is base
        ),
        None,
    )
    if extractor is None:
        return False

    spec = extractor(value)
    if spec is not None:
        if not isinstance(spec, type):
            raise TypeError("a mock spec extractor must return a class or None")

        try:
            if memo.config.check_generic_bases and memo.self_type is not None:
                annotation = _resolve_spec_target(annotation, memo.self_type)

            compatible = is_type_compatible(spec, annotation)
        except TypeError as exc:
            raise TypeCheckError(
                "cannot compare the mock spec to the annotation"
            ) from exc

        if not compatible:
            raise TypeCheckError(f"has an incompatible mock spec {spec!r}")

    return True
