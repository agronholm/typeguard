from __future__ import annotations

import ast
import os
import sys
import types
from collections.abc import Callable, Collection, Iterable, Sequence
from importlib.abc import MetaPathFinder
from importlib.machinery import ModuleSpec, SourceFileLoader
from importlib.util import cache_from_source, decode_source
from inspect import isclass
from os import PathLike
from types import CodeType, TracebackType
from typing import TypeVar
from unittest.mock import patch

from ._config import global_config
from ._transformer import TypeguardTransformer

if sys.version_info >= (3, 12):
    from collections.abc import Buffer
else:
    from typing_extensions import Buffer

if sys.version_info >= (3, 11):
    from typing import ParamSpec
else:
    from typing_extensions import ParamSpec

from importlib.metadata import PackageNotFoundError, version

try:
    OPTIMIZATION = "typeguard" + "".join(version("typeguard").split(".")[:3])
except PackageNotFoundError:
    OPTIMIZATION = "typeguard"

P = ParamSpec("P")
T = TypeVar("T")


# The name of this function is magical
def _call_with_frames_removed(
    f: Callable[P, T], *args: P.args, **kwargs: P.kwargs
) -> T:
    return f(*args, **kwargs)


def optimized_cache_from_source(path: str) -> str:
    return cache_from_source(path, optimization=OPTIMIZATION)


def _bound_names(stmt: ast.stmt) -> set[str]:
    """Collect possible rebindings in the current scope, including loop targets."""
    names: set[str] = set()
    stack: list[ast.AST] = [stmt]
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            continue

        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.alias):
            names.add(node.asname or node.name.partition(".")[0])
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            if node.name:
                names.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            names.add(node.rest)

        stack.extend(ast.iter_child_nodes(node))

    return names


def _include_type_checking_blocks(module: ast.Module) -> None:  # noqa: C901
    """Expose explicitly imported, top-level TYPE_CHECKING branches to the transformer."""
    modules: set[str] = set()
    flags: set[str] = set()
    body: list[ast.stmt] = []
    for stmt in module.body:
        if isinstance(stmt, ast.If):
            test = stmt.test
            if (isinstance(test, ast.Name) and test.id in flags) or (
                isinstance(test, ast.Attribute)
                and test.attr == "TYPE_CHECKING"
                and isinstance(test.value, ast.Name)
                and test.value.id in modules
            ):
                body.extend(stmt.body)
                for child in stmt.body:
                    changed = _bound_names(child)
                    modules.difference_update(changed)
                    flags.difference_update(changed)

                continue

        body.append(stmt)
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for item in stmt.names:
                name = item.asname or item.name.partition(".")[0]
                modules.discard(name)
                flags.discard(name)
                if name == "*":
                    modules.clear()
                    flags.clear()
                elif isinstance(stmt, ast.Import):
                    if item.name in ("typing", "typing_extensions"):
                        modules.add(name)
                elif (
                    not stmt.level
                    and stmt.module in ("typing", "typing_extensions")
                    and item.name == "TYPE_CHECKING"
                ):
                    flags.add(name)
        elif modules or flags:
            changed = _bound_names(stmt)
            modules.difference_update(changed)
            flags.difference_update(changed)

    module.body = body


class TypeguardLoader(SourceFileLoader):
    include_type_checking: bool = False

    @staticmethod
    def source_to_code(
        data: Buffer | str | ast.Module | ast.Expression | ast.Interactive,
        path: Buffer | str | PathLike[str] = "<string>",
        fullname: str | None = None,
        *,
        _optimize: int = -1,
        include_type_checking: bool = False,
    ) -> CodeType:
        if isinstance(path, (str, PathLike)):
            filename = path
        else:
            filename = os.fsdecode(bytes(path))

        if isinstance(data, (ast.Module, ast.Expression, ast.Interactive)):
            module = data
        else:
            if isinstance(data, str):
                source = data
            else:
                source = decode_source(data)

            if sys.version_info >= (3, 15):
                module = _call_with_frames_removed(
                    ast.parse,
                    source,
                    filename,
                    "exec",
                    module=fullname,
                )
            else:
                module = _call_with_frames_removed(
                    ast.parse,
                    source,
                    filename,
                    "exec",
                )

        if include_type_checking and isinstance(module, ast.Module):
            _include_type_checking_blocks(module)

        transformer = TypeguardTransformer()
        tree = transformer.visit(module)
        ast.fix_missing_locations(tree)

        if global_config.warn_on_unchecked_types:
            transformer.warn_on_skipped_type_checks()

        if global_config.debug_instrumentation:
            print(
                f"Source code of {path!r} after instrumentation:\n"
                "----------------------------------------------",
                file=sys.stderr,
            )
            print(ast.unparse(tree), file=sys.stderr)
            print("----------------------------------------------", file=sys.stderr)

        if sys.version_info >= (3, 15):
            return _call_with_frames_removed(
                compile,
                tree,
                filename,
                "exec",
                0,
                dont_inherit=True,
                module=fullname,
            )
        else:
            return _call_with_frames_removed(
                compile,
                tree,
                filename,
                "exec",
                0,
                dont_inherit=True,
            )

    def get_code(self, fullname: str) -> CodeType | None:
        if self.include_type_checking:
            # Never reuse normal bytecode or expose the opt-in code to later imports.
            path = self.get_filename(fullname)
            return self.source_to_code(
                self.get_data(path), path, fullname, include_type_checking=True
            )

        # Use a custom optimization marker – the import lock should make this monkey
        # patch safe. Only patch while this module's code is loaded, not while it is
        # executed, so that modules it imports keep using their regular bytecode cache.
        with patch(
            "importlib._bootstrap_external.cache_from_source",
            optimized_cache_from_source,
        ):
            return super().get_code(fullname)


class TypeguardFinder(MetaPathFinder):
    """
    Wraps another path finder and instruments the module with
    :func:`@typechecked <typeguard.typechecked>` if :meth:`should_instrument` returns
    ``True``.

    Should not be used directly, but rather via :func:`~.install_import_hook`.

    .. versionadded:: 2.6
    """

    include_type_checking: bool = False

    def __init__(
        self,
        packages: list[str] | None,
        original_pathfinder: MetaPathFinder,
        ignore_packages: Collection[str] = (),
    ):
        self.packages = packages
        self._original_pathfinder = original_pathfinder
        self.ignore_packages = ignore_packages

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: types.ModuleType | None = None,
    ) -> ModuleSpec | None:
        if self.should_instrument(fullname):
            spec = self._original_pathfinder.find_spec(fullname, path, target)
            if spec is not None and isinstance(spec.loader, SourceFileLoader):
                loader = TypeguardLoader(spec.loader.name, spec.loader.path)
                loader.include_type_checking = self.include_type_checking
                spec.loader = loader
                return spec

        return None

    def should_instrument(self, module_name: str) -> bool:
        """
        Determine whether the module with the given name should be instrumented.

        :param module_name: full name of the module that is about to be imported (e.g.
            ``xyz.abc``)

        """
        for package in self.ignore_packages:
            if module_name == package or module_name.startswith(package + "."):
                return False

        if self.packages is None:
            return True

        for package in self.packages:
            if module_name == package or module_name.startswith(package + "."):
                return True

        return False


class ImportHookManager:
    """
    A handle that can be used to uninstall the Typeguard import hook.
    """

    def __init__(self, hook: MetaPathFinder):
        self.hook = hook

    def __enter__(self) -> None:
        pass

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.uninstall()

    def uninstall(self) -> None:
        """Uninstall the import hook."""
        try:
            sys.meta_path.remove(self.hook)
        except ValueError:
            pass  # already removed


def install_import_hook(
    packages: Iterable[str] | None = None,
    ignore_packages: Iterable[str] = (),
    *,
    cls: type[TypeguardFinder] = TypeguardFinder,
    include_type_checking: bool = False,
) -> ImportHookManager:
    """
    Install an import hook that instruments functions for automatic type checking.

    This only affects modules loaded **after** this hook has been installed.

    :param packages: an iterable of package names to instrument, or ``None`` to
        instrument all packages
    :param ignore_packages: an iterable of package names to exclude from
        instrumentation, even if they match ``packages``
    :param cls: a custom meta path finder class
    :param include_type_checking: execute direct, module-level type checking
        branches in the named packages. Only use this with trusted code, as the
        blocks may have side effects or require additional dependencies.
    :return: a context manager that uninstalls the hook on exit (or when you call
        ``.uninstall()``)

    .. versionadded:: 2.6

    """
    if packages is None:
        target_packages: list[str] | None = None
    elif isinstance(packages, str):
        target_packages = [packages]
    else:
        target_packages = list(packages)

    if isinstance(ignore_packages, str):
        target_ignore_packages: list[str] = [ignore_packages]
    else:
        target_ignore_packages = list(ignore_packages)

    for finder in sys.meta_path:
        if (
            isclass(finder)
            and finder.__name__ == "PathFinder"
            and hasattr(finder, "find_spec")
        ):
            break
    else:
        raise RuntimeError("Cannot find a PathFinder in sys.meta_path")

    if include_type_checking and not (target_packages and all(target_packages)):
        raise ValueError("include_type_checking requires explicit package names")

    hook = cls(target_packages, finder, target_ignore_packages)
    if include_type_checking:
        hook.include_type_checking = True

    sys.meta_path.insert(0, hook)
    return ImportHookManager(hook)
