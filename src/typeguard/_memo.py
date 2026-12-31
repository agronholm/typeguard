from __future__ import annotations

from typing import Any

from typeguard._config import TypeCheckConfiguration, global_config


def _is_injected_binding(key: str, value: Any) -> bool:
    # Do not probe proxy objects or trigger descriptors on user arguments.
    name = key.rstrip("_")
    if name not in _INJECTED_INTERNAL_KEYS:
        return False

    if name == "TypeCheckMemo":
        return value is TypeCheckMemo
    if name == "global_config":
        return value is global_config

    from . import _functions

    return value is getattr(_functions, name) or (
        name == "check_argument_types_internal"
        and value is _functions.check_argument_types
    )


# Names instrumentation injects whose values are typeguard's own internals.
# Only entries under one of these names can ever need dropping from the
# locals snapshot: the other injected imports come from other modules
# (dataclasses.replace, typing.Any, operator helpers) and the value filter
# would keep them anyway. Aliases gain one "_" per collision, so a few
# suffix depths are checked; a deeper alias can only arise from just as many
# colliding user bindings, in which case one of the checked names is present
# and the full scan below still runs. The candidate keys are precomputed so
# the check costs a few dict lookups and no string building per call.
_INJECTED_INTERNAL_KEYS: frozenset[str] = frozenset(
    f"{name}{'_' * suffix}"
    for name in (
        "TypeCheckMemo",
        "_subscript_annotation",
        "check_argument_types_internal",
        "check_return_type_internal",
        "check_yield_type",
        "check_send_type",
        "check_variable_assignment",
        "global_config",
    )
    for suffix in range(4)
)


class TypeCheckMemo:
    """
    Contains information necessary for type checkers to do their work.

    .. attribute:: globals
       :type: dict[str, Any]

        Dictionary of global variables to use for resolving forward references.

    .. attribute:: locals
       :type: dict[str, Any]

        Dictionary of local variables to use for resolving forward references.

    .. attribute:: self_type
       :type: type | None

        When running type checks within an instance method or class method, this is the
        class object that the first argument (usually named ``self`` or ``cls``) refers
        to.

    .. attribute:: config
       :type: TypeCheckConfiguration

         Contains the configuration for a particular set of type checking operations.
    """

    __slots__ = "_defining_module", "config", "globals", "locals", "self_type"

    def __init__(
        self,
        globals: dict[str, Any],
        locals: dict[str, Any],
        *,
        self_type: type | None = None,
        config: TypeCheckConfiguration = global_config,
    ):
        self.globals = globals
        self._defining_module: str | None = None
        # Instrumentation injects imports (such as TypeCheckMemo itself and the
        # check functions) into instrumented functions, so those names end up
        # in the locals snapshot. They must not shadow the function's own
        # globals when forward references are resolved against these locals,
        # so entries pointing at typeguard's own internals are dropped.
        # Retain the caller's mapping unless instrumentation has introduced
        # bindings to remove. A full scan is unnecessary for ordinary mappings.
        self.locals = locals
        if any(key in locals for key in _INJECTED_INTERNAL_KEYS):
            for key, value in locals.items():
                if _is_injected_binding(key, value):
                    if self.locals is locals:
                        self.locals = dict(locals)

                    del self.locals[key]

        self.self_type = self_type
        self.config = config
