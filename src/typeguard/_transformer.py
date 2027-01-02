from __future__ import annotations

import ast
import builtins
import sys
import typing
import warnings
from ast import (
    AST,
    Add,
    AnnAssign,
    Assign,
    AsyncFor,
    AsyncFunctionDef,
    AsyncWith,
    Attribute,
    AugAssign,
    BinOp,
    BitAnd,
    BitOr,
    BitXor,
    Call,
    ClassDef,
    Constant,
    Dict,
    Div,
    ExceptHandler,
    Expr,
    Expression,
    FloorDiv,
    For,
    FunctionDef,
    Global,
    If,
    IfExp,
    Import,
    ImportFrom,
    List,
    Load,
    LShift,
    Match,
    MatchAs,
    MatchMapping,
    MatchStar,
    MatMult,
    Mod,
    Module,
    Mult,
    Name,
    NamedExpr,
    NodeTransformer,
    NodeVisitor,
    Nonlocal,
    Pass,
    Pow,
    Return,
    RShift,
    Starred,
    Store,
    Sub,
    Subscript,
    Try,
    Tuple,
    While,
    With,
    Yield,
    YieldFrom,
    alias,
    arg,
    copy_location,
    expr,
    fix_missing_locations,
    keyword,
    unparse,
    walk,
)
from collections import defaultdict
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from keyword import iskeyword
from typing import Any, ClassVar, TypeVar, cast, overload
from typing import __all__ as typing_all

from typing_extensions import __all__ as typing_extensions_all

from ._exceptions import InstrumentationWarning

PreliminaryNameTypePair: typing.TypeAlias = tuple[Constant, "expr | None"]
NameTypePair: typing.TypeAlias = tuple[Constant, expr]

generator_names = (
    "typing.Generator",
    "collections.abc.Generator",
    "typing.Iterator",
    "collections.abc.Iterator",
    "typing.Iterable",
    "collections.abc.Iterable",
    "typing.AsyncIterator",
    "collections.abc.AsyncIterator",
    "typing.AsyncIterable",
    "collections.abc.AsyncIterable",
    "typing.AsyncGenerator",
    "collections.abc.AsyncGenerator",
)
anytype_names = (
    "typing.Any",
    "typing_extensions.Any",
)
literal_names = (
    "typing.Literal",
    "typing_extensions.Literal",
)
annotated_names = (
    "typing.Annotated",
    "typing_extensions.Annotated",
)
typechecking_names = (
    "typing.TYPE_CHECKING",
    "typing_extensions.TYPE_CHECKING",
)
ignore_decorators = (
    "typing.no_type_check",
    "typeguard.typeguard_ignore",
)
aug_assign_functions = {
    Add: "iadd",
    Sub: "isub",
    Mult: "imul",
    MatMult: "imatmul",
    Div: "itruediv",
    FloorDiv: "ifloordiv",
    Mod: "imod",
    Pow: "ipow",
    LShift: "ilshift",
    RShift: "irshift",
    BitAnd: "iand",
    BitXor: "ixor",
    BitOr: "ior",
}

T = TypeVar("T", ast.stmt, ast.expr)


def set_position(node: T, anchor: ast.stmt) -> T:
    node.lineno = node.end_lineno = anchor.lineno
    node.col_offset = node.end_col_offset = anchor.col_offset
    return node


def append_body(target: FunctionDef | AsyncFunctionDef, node: ast.stmt) -> None:
    target.body.append(set_position(node, target.body[-1] if target.body else target))


def insert_body(
    target: Module | FunctionDef | AsyncFunctionDef, node: ast.stmt, idx: int
) -> None:
    if target.body:
        anchor = target.body[min(idx, len(target.body) - 1)]
        set_position(node, anchor)
    elif not isinstance(target, Module):
        set_position(node, target)

    target.body.insert(idx, node)


def get_annotation_base_name(expression: expr | Expr | None) -> str | None:
    """
    Return the leftmost name an annotation resolves to, or ``None``.

    For a plain name (``Foo``) this is the name itself, and for an attribute access
    (``foo.Bar``) it is the name of the root object (``foo``). Anything else yields
    ``None``.

    """
    top_expression = expression.value if isinstance(expression, Expr) else expression

    if isinstance(top_expression, Attribute) and isinstance(top_expression.value, Name):
        return top_expression.value.id
    elif isinstance(top_expression, Name):
        return top_expression.id

    return None


@dataclass
class TransformMemo:
    node: Module | ClassDef | FunctionDef | AsyncFunctionDef | None
    parent: TransformMemo | None
    path: tuple[str, ...]
    joined_path: Constant = field(init=False)
    return_annotation: expr | None = None
    yield_annotation: expr | None = None
    send_annotation: expr | None = None
    is_async: bool = False
    local_names: set[str] = field(init=False, default_factory=set)
    # Names bound inside nested function bodies anywhere in the module.
    # Only populated on the module memo in import-hook mode (see
    # visit_Module): the injected imports live at module level there but are
    # referenced from inside functions, so a name a function binds locally
    # must be treated as a collision even when the user already imported it
    # at module level (see get_import()).
    nested_names: set[str] = field(init=False, default_factory=set)
    nested_class_names: set[str] = field(init=False, default_factory=set)
    imported_names: dict[str, str] = field(init=False, default_factory=dict)
    ignored_names: set[str] = field(init=False, default_factory=set)
    load_names: defaultdict[str, dict[str, str]] = field(
        init=False, default_factory=lambda: defaultdict(dict)
    )
    has_yield_expressions: bool = field(init=False, default=False)
    #: ``True`` if this is a generator function whose return annotation is not
    #: recognizably a generator type (e.g. an alias of one)
    is_opaque_generator: bool = field(init=False, default=False)
    has_return_expressions: bool = field(init=False, default=False)
    memo_var_name: Name | None = field(init=False, default=None)
    should_instrument: bool = field(init=False, default=True)
    variable_annotations: dict[str, expr] = field(init=False, default_factory=dict)
    configuration_overrides: dict[str, Any] = field(init=False, default_factory=dict)
    callable_import: alias | None = field(init=False, default=None)
    code_inject_index: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        elements: list[str] = []
        memo = self
        while isinstance(memo.node, (ClassDef, FunctionDef, AsyncFunctionDef)):
            elements.insert(0, memo.node.name)
            if not memo.parent:
                break

            memo = memo.parent
            if isinstance(memo.node, (FunctionDef, AsyncFunctionDef)):
                elements.insert(0, "<locals>")

        self.joined_path = Constant(".".join(elements))

        # Figure out where to insert instrumentation code
        if self.node:
            for index, child in enumerate(self.node.body):
                if isinstance(child, ImportFrom) and child.module == "__future__":
                    # (module only) __future__ imports must come first
                    continue
                elif (
                    isinstance(child, Expr)
                    and isinstance(child.value, Constant)
                    and isinstance(child.value.value, str)
                ):
                    continue  # docstring

                self.code_inject_index = index
                break

    def get_unused_name(self, name: str) -> str:
        memo: TransformMemo | None = self
        while memo is not None:
            if name in memo.local_names:
                memo = self
                name += "_"
            else:
                memo = memo.parent

        self.local_names.add(name)
        return name

    def is_ignored_name(self, expression: expr | Expr | None) -> bool:
        top_expression = (
            expression.value if isinstance(expression, Expr) else expression
        )

        path: list[str] = []
        while isinstance(top_expression, Attribute):
            path.append(top_expression.attr)
            top_expression = top_expression.value

        if not isinstance(top_expression, Name):
            return False

        path.append(top_expression.id)
        path.reverse()

        prefixes: list[str] = []
        current = path[0]
        prefixes.append(current)
        for part in path[1:]:
            current = f"{current}.{part}"
            prefixes.append(current)

        memo: TransformMemo | None = self
        while memo is not None:
            if any(prefix in memo.ignored_names for prefix in prefixes):
                return True

            memo = memo.parent

        return False

    def get_memo_name(self) -> Name:
        if not self.memo_var_name:
            self.memo_var_name = Name(id="memo", ctx=Load())

        return self.memo_var_name

    def get_import(self, module: str, name: str) -> Name:
        if module in self.load_names and name in self.load_names[module]:
            return Name(id=self.load_names[module][name], ctx=Load())

        qualified_name = f"{module}.{name}"
        if (
            name in self.imported_names
            and self.imported_names[name] == qualified_name
            and name not in self.nested_names
        ):
            # Reusing the plain name is only safe when no nested scope binds
            # it: in import-hook mode the import lives at module level but is
            # referenced from inside functions, where a local binding would
            # shadow it (UnboundLocalError). Fall through to aliasing then.
            return Name(id=name, ctx=Load())

        alias = self.load_names[module][name] = self.get_unused_name(name)
        self.imported_names[name] = qualified_name
        return Name(id=alias, ctx=Load())

    def insert_imports(self, node: Module | FunctionDef | AsyncFunctionDef) -> None:
        """Insert imports needed by injected code."""
        if self.callable_import is not None:
            insert_body(
                node,
                ImportFrom("typeguard._functions", [self.callable_import], 0),
                self.code_inject_index,
            )

        # Insert imports after any "from __future__ ..." imports and any docstring
        for modulename, names in self.load_names.items():
            aliases = [
                alias(orig_name, new_name if orig_name != new_name else None)
                for orig_name, new_name in sorted(names.items())
            ]
            import_node = ImportFrom(modulename, aliases, 0)
            insert_body(node, import_node, self.code_inject_index)

    def name_matches(self, expression: expr | Expr | None, *names: str) -> bool:
        if expression is None:
            return False

        path: list[str] = []
        top_expression = (
            expression.value if isinstance(expression, Expr) else expression
        )

        if isinstance(top_expression, Subscript):
            top_expression = top_expression.value
        elif isinstance(top_expression, Call):
            top_expression = top_expression.func

        while isinstance(top_expression, Attribute):
            path.insert(0, top_expression.attr)
            top_expression = top_expression.value

        if not isinstance(top_expression, Name):
            return False

        if top_expression.id in self.imported_names:
            translated = self.imported_names[top_expression.id]
        elif hasattr(builtins, top_expression.id):
            translated = "builtins." + top_expression.id
        else:
            translated = top_expression.id

        path.insert(0, translated)
        joined_path = ".".join(path)
        if joined_path in names:
            return True
        elif self.parent:
            return self.parent.name_matches(expression, *names)
        else:
            return False

    def get_config_keywords(self) -> list[keyword]:
        if self.parent and isinstance(self.parent.node, ClassDef):
            overrides = self.parent.configuration_overrides.copy()
        else:
            overrides = {}

        overrides.update(self.configuration_overrides)
        return [keyword(key, value) for key, value in overrides.items()]


def _collect_string_names(value: str, names: set[str]) -> None:
    """Collect names from potential forward references in string constants."""
    if len(value) > 500:
        return

    # Skip parsing plain identifiers, which are common in data-heavy modules.
    # Let the parser normalize non-ASCII names as it does in the source.
    if value.isascii() and value.isidentifier():
        if not iskeyword(value):
            names.add(value)

        return

    try:
        parsed = ast.parse(value, mode="eval")
    except (SyntaxError, ValueError):
        return

    names.update(item.id for item in walk(parsed) if isinstance(item, Name))


def collect_all_names(node: FunctionDef | AsyncFunctionDef) -> set[str]:  # noqa: C901
    """
    Collect every name that user code in a function binds, declares or refers to.

    This goes beyond the names recorded by ``visit_Name()`` during traversal:
    argument names, ``except ... as`` aliases, ``match`` capture names,
    ``global``/``nonlocal`` declarations and names that only occur inside nested
    scopes or string annotations never show up as :class:`ast.Name` nodes in the
    function's own scope (or at all), yet injected names must not collide with
    any of them.

    """
    names: set[str] = set()
    for child in walk(node):
        if isinstance(child, Name):
            names.add(child.id)
        elif isinstance(child, arg):
            names.add(child.arg)
        elif isinstance(child, (FunctionDef, AsyncFunctionDef, ClassDef)):
            names.add(child.name)
        elif isinstance(child, ExceptHandler):
            if child.name:
                names.add(child.name)
        elif isinstance(child, (Global, Nonlocal)):
            names.update(child.names)
        elif isinstance(child, (MatchAs, MatchStar)):
            if child.name:
                names.add(child.name)
        elif isinstance(child, MatchMapping):
            if child.rest:
                names.add(child.rest)
        elif isinstance(child, alias):
            names.add(child.asname or child.name.split(".")[0])
        elif isinstance(child, Constant) and isinstance(child.value, str):
            _collect_string_names(child.value, names)

    return names


def collect_module_names(node: Module) -> set[str]:  # noqa: C901
    """
    Collect every name bound, declared or referred to at module scope.

    This is the module-level counterpart of ``collect_all_names()``: names
    bound anywhere at module level (including inside module-level ``if``,
    ``try``, ``for`` and ``with`` blocks) must be visible to
    ``get_unused_name()`` before any function is visited, so that injected
    names can't collide with them regardless of whether the binding appears
    before or after the instrumented function in the source. This matters
    both for imports injected at module level by module-level instrumentation
    (import hook mode, where e.g. a module-level ``except ... as
    TypeCheckMemo`` clears the injected name after the ``except`` block) and
    for builtins referred to by injected code (where e.g. a module-level
    ``tuple = 123`` would otherwise shadow the builtin).

    Names inside nested function or class bodies are not collected here
    (only the function/class name itself): those scopes have their own memos
    and are covered by ``collect_all_names()`` and the ``memo.parent`` chain.

    """
    names: set[str] = set()
    stack: list[AST] = [node]
    while stack:
        child = stack.pop()
        if isinstance(child, (FunctionDef, AsyncFunctionDef, ClassDef)):
            names.add(child.name)
            continue

        if isinstance(child, Name):
            names.add(child.id)
        elif isinstance(child, arg):
            names.add(child.arg)
        elif isinstance(child, ExceptHandler):
            if child.name:
                names.add(child.name)
        elif isinstance(child, (Global, Nonlocal)):
            names.update(child.names)
        elif isinstance(child, (MatchAs, MatchStar)):
            if child.name:
                names.add(child.name)
        elif isinstance(child, MatchMapping):
            if child.rest:
                names.add(child.rest)
        elif isinstance(child, alias):
            names.add(child.asname or child.name.split(".")[0])
        elif isinstance(child, Constant) and isinstance(child.value, str):
            _collect_string_names(child.value, names)

        stack.extend(ast.iter_child_nodes(child))

    return names


class NameCollector(NodeVisitor):
    def __init__(
        self,
        *,
        ignore_unbound_annotations: bool = False,
        memo: TransformMemo | None = None,
        record_imports: bool = True,
    ) -> None:
        self.names: set[str] = set()
        self._ignore_unbound_annotations = ignore_unbound_annotations
        self._memo = memo
        self._record_imports = record_imports

    def _spawn_child(self) -> NameCollector:
        return NameCollector(
            ignore_unbound_annotations=self._ignore_unbound_annotations,
            memo=self._memo,
            record_imports=False,
        )

    def _collect_target(self, target: expr) -> None:
        if isinstance(target, Name):
            self.names.add(target.id)
        elif isinstance(target, (Tuple, List)):
            for elt in target.elts:
                self._collect_target(elt)
        elif isinstance(target, Starred):
            self._collect_target(target.value)

    def visit_Import(self, node: Import) -> None:
        for name in node.names:
            self.names.add(name.asname or name.name)
            if self._memo is not None and self._record_imports:
                self._memo.imported_names[name.asname or name.name] = name.name

    def visit_ImportFrom(self, node: ImportFrom) -> None:
        for name in node.names:
            if name.name == "*":
                if self._ignore_unbound_annotations:
                    if node.module == "typing":
                        imported_names = typing_all
                    elif node.module == "typing_extensions":
                        imported_names = typing_extensions_all
                    else:
                        continue

                    self.names.update(imported_names)
                    if self._memo is not None and self._record_imports:
                        for item in imported_names:
                            self._memo.imported_names.setdefault(
                                item, f"{node.module}.{item}"
                            )
            else:
                alias_name = name.asname or name.name
                self.names.add(alias_name)
                if self._memo is not None and self._record_imports:
                    self._memo.imported_names[alias_name] = f"{node.module}.{name.name}"

    def visit_Assign(self, node: Assign) -> None:
        for target in node.targets:
            self._collect_target(target)

    def visit_AnnAssign(self, node: AnnAssign) -> None:
        if isinstance(node.target, Name) and (
            node.value is not None or not self._ignore_unbound_annotations
        ):
            self.names.add(node.target.id)

    def visit_NamedExpr(self, node: NamedExpr) -> Any:
        if isinstance(node.target, Name):
            self.names.add(node.target.id)

    def visit_FunctionDef(self, node: FunctionDef | AsyncFunctionDef) -> None:
        self.names.add(node.name)

    def visit_AsyncFunctionDef(self, node: AsyncFunctionDef) -> None:
        self.names.add(node.name)

    def visit_ClassDef(self, node: ClassDef) -> None:
        self.names.add(node.name)

    def visit_If(self, node: If) -> None:
        if not self._ignore_unbound_annotations:
            self.generic_visit(node)
        elif self._memo is not None and self._memo.name_matches(
            node.test, *typechecking_names
        ):
            for stmt in node.orelse:
                self.visit(stmt)
        elif node.orelse:
            body_collector = self._spawn_child()
            for stmt in node.body:
                body_collector.visit(stmt)
            orelse_collector = self._spawn_child()
            for stmt in node.orelse:
                orelse_collector.visit(stmt)
            self.names.update(body_collector.names & orelse_collector.names)

    def _visit_try(self, node: Try) -> None:
        if not self._ignore_unbound_annotations:
            self.generic_visit(node)
            return

        if not node.handlers:
            for stmt in node.body:
                self.visit(stmt)
            for stmt in node.orelse:
                self.visit(stmt)
        else:
            try_collector = self._spawn_child()
            for stmt in node.body:
                try_collector.visit(stmt)
            for stmt in node.orelse:
                try_collector.visit(stmt)

            common_names = try_collector.names
            for handler in node.handlers:
                handler_collector = self._spawn_child()
                for stmt in handler.body:
                    handler_collector.visit(stmt)
                common_names &= handler_collector.names

            self.names.update(common_names)

        for stmt in node.finalbody:
            self.visit(stmt)

    def visit_Try(self, node: Try) -> None:
        self._visit_try(node)

    if sys.version_info >= (3, 11):

        def visit_TryStar(self, node: ast.TryStar) -> None:
            self._visit_try(cast(Try, node))

    def visit_For(self, node: For) -> None:
        if not self._ignore_unbound_annotations:
            self.generic_visit(node)

    def visit_AsyncFor(self, node: AsyncFor) -> None:
        if not self._ignore_unbound_annotations:
            self.generic_visit(node)

    def visit_While(self, node: While) -> None:
        if not self._ignore_unbound_annotations:
            self.generic_visit(node)

    def visit_Match(self, node: Match) -> None:
        if not self._ignore_unbound_annotations:
            self.generic_visit(node)

    if sys.version_info >= (3, 12):

        def visit_TypeAlias(self, node: ast.TypeAlias) -> None:
            self.names.add(node.name.id)


class GeneratorDetector(NodeVisitor):
    """Detects if a function node is a generator function."""

    contains_yields: bool = False
    in_root_function: bool = False

    def visit_Yield(self, node: Yield) -> Any:
        self.contains_yields = True

    def visit_YieldFrom(self, node: YieldFrom) -> Any:
        self.contains_yields = True

    def visit_ClassDef(self, node: ClassDef) -> Any:
        pass

    def visit_FunctionDef(self, node: FunctionDef | AsyncFunctionDef) -> Any:
        if not self.in_root_function:
            self.in_root_function = True
            self.generic_visit(node)
            self.in_root_function = False

    def visit_AsyncFunctionDef(self, node: AsyncFunctionDef) -> Any:
        self.visit_FunctionDef(node)


class AnnotationTransformer(NodeTransformer):
    type_substitutions: ClassVar[dict[str, tuple[str, str]]] = {
        "builtins.dict": ("typing", "Dict"),
        "builtins.list": ("typing", "List"),
        "builtins.tuple": ("typing", "Tuple"),
        "builtins.set": ("typing", "Set"),
        "builtins.frozenset": ("typing", "FrozenSet"),
    }

    def __init__(self, transformer: TypeguardTransformer):
        self.transformer = transformer
        self._memo = transformer._memo
        self._level = 0
        self._preserve_forward_refs = False

    def visit(self, node: AST) -> Any:
        # Don't process Literals
        if isinstance(node, expr) and self._memo.name_matches(node, *literal_names):
            return node

        self._level += 1
        new_node = super().visit(node)
        self._level -= 1

        if isinstance(new_node, Expression) and not hasattr(new_node, "body"):
            return None

        # Return None if this new node matches a variation of typing.Any
        if (
            self._level == 0
            and isinstance(new_node, expr)
            and self._memo.name_matches(new_node, *anytype_names)
        ):
            return None

        return new_node

    def visit_BinOp(self, node: BinOp) -> Any:
        self.generic_visit(node)

        if isinstance(node.op, BitOr):
            # If either branch of the BinOp has been transformed to `None`, it means
            # that a type in the union was ignored, so the entire annotation should be
            # ignored
            if not hasattr(node, "left") or not hasattr(node, "right"):
                return None

            # Return Any if either side is Any
            if self._memo.name_matches(node.left, *anytype_names):
                return node.left
            elif self._memo.name_matches(node.right, *anytype_names):
                return node.right

        return node

    def visit_Attribute(self, node: Attribute) -> Any:
        if self._memo.is_ignored_name(node):
            self.transformer._record_skipped_type_check(node, self._memo)
            return None

        return node

    def visit_Subscript(self, node: Subscript) -> Any:
        if self._memo.is_ignored_name(node.value):
            self.transformer._record_skipped_type_check(node.value, self._memo)
            return None

        if (
            not self._preserve_forward_refs
            and isinstance(node.slice, Tuple)
            and self._memo.name_matches(
                node.value, "typing.Callable", "collections.abc.Callable"
            )
            and any(
                isinstance(item, Constant) and isinstance(item.value, str)
                for item in walk(node.slice)
            )
        ):
            # Check the actual factory. An imported Callable alias can later be
            # rebound to a type that checks its type arguments.
            self._preserve_forward_refs = True
            try:
                quoted = self._visit_subscript(deepcopy(node))
            finally:
                self._preserve_forward_refs = False
            ordinary = self._visit_subscript(node)
            if isinstance(quoted, Subscript) and isinstance(ordinary, expr):
                if ast.dump(quoted) == ast.dump(ordinary):
                    return ordinary

                factory_load, factory_store = self.transformer._callable_origin_names()
                test = Call(
                    self.transformer._callable_helper,
                    [NamedExpr(factory_store, node.value)],
                    [],
                )
                quoted = Subscript(factory_load, quoted.slice, Load())
                if isinstance(ordinary, Subscript):
                    ordinary = Subscript(factory_load, ordinary.slice, Load())
                else:
                    ordinary = factory_load

                return copy_location(IfExp(test, quoted, ordinary), node)

            return ordinary

        result = self._visit_subscript(node)
        if (
            self.transformer._postponed_annotations
            and isinstance(result, Subscript)
            and isinstance(result.value, (Name, Attribute))
            and not self._memo.name_matches(
                result.value, *self.type_substitutions, *literal_names, *annotated_names
            )
            and not (
                isinstance(result.value, Attribute)
                and self._memo.name_matches(
                    result.value.value, "collections.abc", "typing", "typing_extensions"
                )
            )
            and not any(isinstance(child, ast.Slice) for child in walk(result.slice))
        ):
            # Evaluate the origin and arguments once. Only the copy used by
            # instrumentation is transformed, never the original annotations.
            helper = self.transformer._get_import(
                "typeguard._functions", "_subscript_annotation"
            )
            return copy_location(Call(helper, [result.value, result.slice], []), node)

        return result

    def _visit_subscript_item(
        self, origin: expr, item: expr, *, metadata: bool = False
    ) -> expr | None:
        resolved: expr | None = self.visit(item)
        if (
            resolved is None
            or not isinstance(item, Constant)
            or not isinstance(item.value, str)
            or not isinstance(origin, Name)
            or resolved is item
            or self._memo.name_matches(origin, *self.type_substitutions)
        ):
            return resolved

        # A string can be valid Python and still be data (e.g. fields["int"]).
        # For simple names, check the runtime object without re-evaluating
        # arbitrary expressions or looking up the string as a forward reference.
        condition: expr = Call(
            self.transformer._get_builtin_name("isinstance"),
            [
                deepcopy(origin),
                self.transformer._get_import("collections.abc", "Mapping"),
            ],
            [],
        )
        if metadata:
            is_annotated = ast.Compare(
                deepcopy(origin),
                [ast.Is()],
                [self.transformer._get_import("typing", "Annotated")],
            )
            condition = ast.BoolOp(ast.Or(), [is_annotated, condition])

        return copy_location(IfExp(condition, item, resolved), item)

    def _visit_subscript(self, node: Subscript) -> expr | None:  # noqa: C901
        # The subscript of typing(_extensions).Literal can be any arbitrary string, so
        # don't try to evaluate it as code
        if node.slice:
            if isinstance(node.slice, Tuple):
                if self._memo.name_matches(node.value, *annotated_names):
                    # Only treat the first argument to typing.Annotated as a potential
                    # forward reference
                    items = cast(
                        typing.List[expr],
                        [self.visit(node.slice.elts[0])] + node.slice.elts[1:],
                    )
                else:
                    items = cast(
                        typing.List[expr],
                        [
                            self._visit_subscript_item(
                                node.value, item, metadata=index > 0
                            )
                            for index, item in enumerate(node.slice.elts)
                        ],
                    )

                # If this is a Union and any of the items is Any, erase the entire
                # annotation
                if self._memo.name_matches(node.value, "typing.Union") and any(
                    item is None
                    or (
                        isinstance(item, expr)
                        and self._memo.name_matches(item, *anytype_names)
                    )
                    for item in items
                ):
                    return None

                # If all items in the subscript were Any, erase the subscript entirely
                # (but not for an empty subscript like tuple[()], which is meaningful)
                if items and all(item is None for item in items):
                    return node.value

                for index, item in enumerate(items):
                    if item is None:
                        items[index] = self.transformer._get_import("typing", "Any")

                node.slice.elts = items
            elif (
                isinstance(node.value, Name)
                and isinstance(node.slice, Constant)
                and isinstance(node.slice.value, str)
                and not self._memo.name_matches(node.value, *literal_names)
            ):
                node.value = cast(expr, self.visit(node.value))
                new_slice = self._visit_subscript_item(node.value, node.slice)
                if new_slice is None:
                    if self._memo.name_matches(node.value, "typing.Optional"):
                        return None

                    return node.value

                node.slice = new_slice
            else:
                self.generic_visit(node)

                # If the transformer erased the slice entirely, just return the node
                # value without the subscript (unless it's Optional, in which case erase
                # the node entirely
                if self._memo.name_matches(
                    node.value, "typing.Optional"
                ) and not hasattr(node, "slice"):
                    return None

                if not hasattr(node, "slice"):
                    return node.value

        return node

    def visit_Name(self, node: Name) -> Any:
        # ``cls`` may be a subclass here, but explicit self-class annotations must
        # resolve to the class where __new__() was defined. The __class__ closure
        # provides that binding even while the class is still being constructed.
        if (
            isinstance(self._memo.node, FunctionDef)
            and self._memo.node.name == "__new__"
            and self._memo.parent is not None
            and isinstance(self._memo.parent.node, ClassDef)
            and node.id == self._memo.parent.node.name
        ):
            return copy_location(Name("__class__", ctx=Load()), node)

        if self._memo.is_ignored_name(node):
            self.transformer._record_skipped_type_check(node, self._memo)
            return None

        # Method bodies do not inherit their containing class's local namespace.
        # Resolve annotations that refer to nested classes through the implicit
        # __class__ closure instead.
        if (
            isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef))
            and self._memo.parent is not None
            and isinstance(self._memo.parent.node, ClassDef)
            and node.id in self._memo.parent.nested_class_names
        ):
            return Attribute(Name("__class__", ctx=Load()), node.id, ctx=Load())

        return node

    def visit_Call(self, node: Call) -> Any:
        # Don't recurse into calls
        return node

    def visit_Constant(self, node: Constant) -> Any:
        if isinstance(node.value, str) and not self._preserve_forward_refs:
            try:
                expression = ast.parse(node.value, mode="eval")
            except SyntaxError:
                if self._level == 1:
                    raise

                return node

            new_node = self.visit(expression)
            if new_node:
                for subnode in walk(new_node.body):
                    copy_location(subnode, node)
                return new_node.body
            else:
                return None

        return node


class TypeguardTransformer(NodeTransformer):
    def __init__(
        self, target_path: Sequence[str] | None = None, target_lineno: int | None = None
    ) -> None:
        self._target_path = tuple(target_path) if target_path else None
        self._memo = self._module_memo = TransformMemo(None, None, ())
        self.names_used_in_annotations: set[str] = set()
        self.typechecking_only_names: set[str] = set()
        self.skipped_type_checks: set[tuple[str, str]] = set()
        self.target_node: FunctionDef | AsyncFunctionDef | None = None
        self.target_lineno = target_lineno
        self._module_runtime_names: set[str] = set()
        self._postponed_annotations = False
        self._callable_origin: tuple[Name, Name] | None = None
        self._callable_helper = Name("", Load())
        self._callable_import = alias("_is_callable_annotation")

    def _callable_origin_names(self) -> tuple[Name, Name]:
        if self._callable_origin is None:
            self._callable_origin = (Name("", Load()), Name("", Store()))

        # A later star import can overwrite any module-level alias.
        self._memo.callable_import = self._callable_import

        return self._callable_origin

    def generic_visit(self, node: AST) -> AST:
        has_non_empty_body_initially = bool(getattr(node, "body", None))
        initial_type = type(node)

        node = super().generic_visit(node)

        if (
            type(node) is initial_type
            and has_non_empty_body_initially
            and hasattr(node, "body")
            and not node.body
        ):
            # If we have still the same node type after transformation
            # but we've optimised it's body away, we add a `pass` statement.
            node.body = [Pass()]

        # Pruning the last definition in a finally block must not leave a
        # try statement without either an except or a finally clause.
        if isinstance(node, Try) and not node.handlers and not node.finalbody:
            node.finalbody = [Pass()]

        return node

    def _is_off_target_path(self, name: str) -> bool:
        """
        Return ``True`` if a class or function named ``name``, defined in the current
        scope, lies off the target path and can be left out of the transformed tree.

        Only the target function's code object is taken from the compiled module, so
        definitions beside the path in the module or in a class body are never needed.
        Definitions directly inside a function are always kept, as a nested target may
        close over them; a class nested in a function is still pruned along the path.

        """
        if self._target_path is None:
            return False

        path = self._memo.path
        if (
            len(path) >= len(self._target_path)
            or path != self._target_path[: len(path)]
            or isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef))
        ):
            return False

        return name != self._target_path[len(path)]

    @contextmanager
    def _use_memo(  # noqa: C901
        self, node: ClassDef | FunctionDef | AsyncFunctionDef
    ) -> Generator[None, Any, None]:
        new_memo = TransformMemo(node, self._memo, self._memo.path + (node.name,))
        old_memo = self._memo
        self._memo = new_memo

        if isinstance(node, (FunctionDef, AsyncFunctionDef)):
            new_memo.should_instrument = (
                self._target_path is None or new_memo.path == self._target_path
            )
            if new_memo.should_instrument:
                # Check if the function is a generator function
                detector = GeneratorDetector()
                detector.visit(node)

                # Extract yield, send and return types where possible from a subscripted
                # annotation like Generator[int, str, bool]
                return_annotation = deepcopy(node.returns)
                if (
                    detector.contains_yields
                    and isinstance(return_annotation, Constant)
                    and isinstance(return_annotation.value, str)
                ):
                    # A quoted annotation is a forward reference to the real one
                    return_annotation = copy_location(
                        ast.parse(return_annotation.value, mode="eval").body,
                        return_annotation,
                    )

                if detector.contains_yields and new_memo.name_matches(
                    return_annotation, *generator_names
                ):
                    if isinstance(return_annotation, Subscript):
                        if isinstance(return_annotation.slice, Tuple):
                            items = return_annotation.slice.elts
                        else:
                            items = [return_annotation.slice]

                        if len(items) > 0:
                            new_memo.yield_annotation = self._convert_annotation(
                                items[0]
                            )

                        if len(items) > 1:
                            new_memo.send_annotation = self._convert_annotation(
                                items[1]
                            )

                        if len(items) > 2:
                            new_memo.return_annotation = self._convert_annotation(
                                items[2]
                            )
                else:
                    new_memo.is_opaque_generator = detector.contains_yields
                    new_memo.return_annotation = self._convert_annotation(
                        return_annotation
                    )

        if isinstance(node, AsyncFunctionDef):
            new_memo.is_async = True

        yield
        self._memo = old_memo

    def _get_import(self, module: str, name: str) -> Name:
        memo = self._memo if self._target_path else self._module_memo
        return memo.get_import(module, name)

    def _get_builtin_name(self, name: str) -> Name:
        """
        Return a name referring to the built-in of the given name.

        Injected code refers to some builtins (``globals``, ``locals``,
        ``tuple``, ``dict``, ``str``) by name. If the instrumented function
        itself, an enclosing scope or the module binds a name shadowing such
        a builtin, the injected code must go through an import alias that
        can't be shadowed instead.

        """
        memo: TransformMemo | None = self._memo
        while memo is not None:
            if name in memo.local_names:
                return self._memo.get_import("builtins", name)

            memo = memo.parent

        return Name(id=name, ctx=Load())

    def _record_skipped_type_check(
        self, expression: expr | Expr | None, memo: TransformMemo
    ) -> None:
        """
        Note that a type check was omitted because ``expression`` refers to a name that
        is only available while static type checking (i.e. imported inside an
        ``if TYPE_CHECKING:`` block).

        """
        name = get_annotation_base_name(expression)
        if name is not None and name in self.typechecking_only_names:
            self.skipped_type_checks.add((name, str(memo.joined_path.value)))

    def warn_on_skipped_type_checks(self) -> None:
        """
        Emit an :class:`~.InstrumentationWarning` for each type check that was skipped
        because the referenced type is only available during static type checking.

        """
        for name, scope in sorted(self.skipped_type_checks):
            location = repr(scope) if scope else "the module top level"
            warnings.warn(
                InstrumentationWarning(
                    f"skipped type checking the annotation reference {name!r} in "
                    f"{location} because {name!r} is only available during static type "
                    f"checking (e.g. imported in an 'if TYPE_CHECKING:' block)"
                ),
                stacklevel=1,
            )

    @overload
    def _convert_annotation(self, annotation: None) -> None: ...

    @overload
    def _convert_annotation(self, annotation: expr) -> expr: ...

    def _convert_annotation(self, annotation: expr | None) -> expr | None:
        if annotation is None:
            return None

        # Convert PEP 604 unions (x | y) and generic built-in collections where
        # necessary, and undo forward references
        new_annotation = cast(expr, AnnotationTransformer(self).visit(annotation))
        if isinstance(new_annotation, expr):
            new_annotation = ast.copy_location(new_annotation, annotation)

            # Store names used in the annotation
            names = {node.id for node in walk(new_annotation) if isinstance(node, Name)}
            self.names_used_in_annotations.update(names)

        return new_annotation

    def visit_Name(self, node: Name) -> Name:
        self._memo.local_names.add(node.id)
        return node

    def _collect_module_runtime_names(self, node: Module) -> set[str]:
        collector = NameCollector(
            ignore_unbound_annotations=True,
            memo=TransformMemo(node, None, ()),
        )
        for stmt in node.body:
            collector.visit(stmt)
        return collector.names

    def visit_Module(self, node: Module) -> Module:  # noqa: C901
        self._module_memo = self._memo = TransformMemo(node, None, ())
        self._module_runtime_names = self._collect_module_runtime_names(node)
        self._postponed_annotations = any(
            isinstance(stmt, ImportFrom)
            and stmt.module == "__future__"
            and any(name.name == "annotations" for name in stmt.names)
            for stmt in node.body
        )
        # Collect module level names up front so that injected names avoid
        # bindings that only appear later in the module (see
        # collect_module_names()). In import-hook mode (target_path is None)
        # the injected imports live at module level but are referenced from
        # inside functions, so names bound in function bodies count too —
        # otherwise a function binding e.g. ``TypeCheckMemo = 5`` or
        # ``except ... as TypeCheckMemo`` would collide with the injected
        # module-level import and raise UnboundLocalError when the injected
        # code runs. In decorator mode the imports live inside the
        # instrumented function itself, where collect_all_names() already
        # covers those bindings.
        module_names = collect_module_names(node)
        if self._target_path is None:
            nested_names: set[str] = set()
            for child in walk(node):
                if isinstance(child, (FunctionDef, AsyncFunctionDef)):
                    nested_names.update(collect_all_names(child))

            self._module_memo.nested_names = nested_names
            self._memo.local_names.update(module_names | nested_names)
        else:
            self._memo.local_names.update(module_names)
        self.generic_visit(node)
        self._module_memo.insert_imports(node)

        if self._callable_origin is not None:
            # Allocate both names after rewriting annotations. Even a module-level
            # import can be shadowed by a parameter or local in a nested function.
            used_names: set[str] = set()
            for child in walk(node):
                if isinstance(child, alias):
                    if child is not self._callable_import:
                        # An unaliased dotted import binds its top-level package.
                        used_names.add(child.asname or child.name.partition(".")[0])
                    continue

                for _, value in ast.iter_fields(child):
                    if isinstance(value, str):
                        used_names.add(value)
                    elif isinstance(value, list):
                        used_names.update(
                            item for item in value if isinstance(item, str)
                        )

            def unused_name(name: str) -> str:
                while name in used_names:
                    name += "_"

                return name

            name = unused_name("_typeguard_callable_origin")
            for reference in self._callable_origin:
                reference.id = name

            helper = self._callable_import.name
            self._callable_helper.id = unused_name(helper)
            if self._callable_helper.id != helper:
                self._callable_import.asname = self._callable_helper.id

        fix_missing_locations(node)
        return node

    def visit_Import(self, node: Import) -> Import:
        for name in node.names:
            self._memo.local_names.add(name.asname or name.name)
            self._memo.imported_names[name.asname or name.name] = name.name

        return node

    def visit_ImportFrom(self, node: ImportFrom) -> ImportFrom:
        for name in node.names:
            if name.name == "*":
                match node.module:
                    case "typing":
                        imported_names = typing_all
                    case "typing_extensions":
                        imported_names = typing_extensions_all
                    case _:
                        continue

                for item in imported_names:
                    self._memo.local_names.add(item)
                    self._memo.imported_names.setdefault(item, f"{node.module}.{item}")
            else:
                alias = name.asname or name.name
                self._memo.local_names.add(alias)
                self._memo.imported_names[alias] = f"{node.module}.{name.name}"

        return node

    def visit_ClassDef(self, node: ClassDef) -> ClassDef | None:
        self._memo.local_names.add(node.name)
        self._memo.nested_class_names.add(node.name)

        # Eliminate classes not belonging to the target path
        if self._is_off_target_path(node.name):
            return None

        with self._use_memo(node):
            # Collect direct nested classes before visiting the class body so forward
            # references to classes declared later in the body can be resolved too.
            self._memo.nested_class_names.update(
                child.name for child in node.body if isinstance(child, ClassDef)
            )

            for decorator in node.decorator_list.copy():
                if self._memo.name_matches(decorator, "typeguard.typechecked"):
                    options = (
                        {kw.arg: kw.value for kw in decorator.keywords if kw.arg}
                        if isinstance(decorator, Call)
                        else {}
                    )
                    # Under the import hook the class decorator still needs to
                    # wrap a generated initializer after dataclass has run.
                    if (
                        options.pop("check_dataclass_init", None) is not None
                        and self._target_path is None
                        and isinstance(decorator, Call)
                    ):
                        decorator.func = self._get_import(
                            "typeguard._decorators", "_dataclass_init"
                        )
                    else:
                        node.decorator_list.remove(decorator)

                    self._memo.configuration_overrides.update(options)

            self.generic_visit(node)
            return node

    def visit_FunctionDef(  # noqa: C901
        self, node: FunctionDef | AsyncFunctionDef
    ) -> FunctionDef | AsyncFunctionDef | None:
        """
        Injects type checks for function arguments, and for a return of None if the
        function is annotated to return something else than Any or None, and the body
        ends without an explicit "return".

        """
        self._memo.local_names.add(node.name)

        # Eliminate functions not belonging to the target path
        if self._is_off_target_path(node.name):
            return None

        # Skip instrumentation if we're instrumenting the whole module and the function
        # contains either @no_type_check or @typeguard_ignore
        if self._target_path is None:
            for decorator in node.decorator_list:
                if self._memo.name_matches(decorator, *ignore_decorators):
                    return node

        with self._use_memo(node):
            # Record every name present in the function up front so that names
            # injected later (the memo variable, imports and builtins referred
            # to by injected code) can't collide with any of them, including
            # names that traversal alone would never record (see
            # collect_all_names())
            self._memo.local_names.update(collect_all_names(node))

            arg_annotations: dict[str, Any] = {}
            if self._target_path is None or self._memo.path == self._target_path:
                # Find line number we're supposed to match against
                if node.decorator_list:
                    first_lineno = node.decorator_list[0].lineno
                else:
                    first_lineno = node.lineno

                for decorator in node.decorator_list.copy():
                    if self._memo.name_matches(decorator, "typing.overload"):
                        # Do not instrument overloads
                        return node
                    elif self._memo.name_matches(decorator, "typeguard.typechecked"):
                        # Remove the decorator to prevent duplicate instrumentation
                        node.decorator_list.remove(decorator)

                        # Store any configuration overrides
                        if isinstance(decorator, Call) and decorator.keywords:
                            self._memo.configuration_overrides = {
                                kw.arg: kw.value
                                for kw in decorator.keywords
                                if kw.arg and kw.arg != "check_dataclass_init"
                            }

                if self.target_lineno == first_lineno:
                    assert self.target_node is None
                    self.target_node = node
                    if node.decorator_list:
                        self.target_lineno = node.decorator_list[0].lineno
                    else:
                        self.target_lineno = node.lineno

                all_args = node.args.posonlyargs + node.args.args + node.args.kwonlyargs

                # Ensure that any type shadowed by the positional or keyword-only
                # argument names are ignored in this function
                for arg in all_args:
                    self._memo.ignored_names.add(arg.arg)

                # Ensure that any type shadowed by the variable positional argument name
                # (e.g. "args" in *args) is ignored this function
                if node.args.vararg:
                    self._memo.ignored_names.add(node.args.vararg.arg)

                # Ensure that any type shadowed by the variable keywrod argument name
                # (e.g. "kwargs" in *kwargs) is ignored this function
                if node.args.kwarg:
                    self._memo.ignored_names.add(node.args.kwarg.arg)

                for arg in all_args:
                    annotation = self._convert_annotation(deepcopy(arg.annotation))
                    if annotation:
                        arg_annotations[arg.arg] = annotation

                if node.args.vararg:
                    annotation_ = self._convert_annotation(
                        deepcopy(node.args.vararg.annotation)
                    )
                    if annotation_:
                        container = self._get_builtin_name("tuple")
                        subscript_slice = Tuple(
                            [
                                annotation_,
                                Constant(Ellipsis),
                            ],
                            ctx=Load(),
                        )
                        arg_annotations[node.args.vararg.arg] = Subscript(
                            container, subscript_slice, ctx=Load()
                        )

                if node.args.kwarg:
                    annotation_ = self._convert_annotation(
                        deepcopy(node.args.kwarg.annotation)
                    )
                    if annotation_:
                        container = self._get_builtin_name("dict")
                        subscript_slice = Tuple(
                            [
                                self._get_builtin_name("str"),
                                annotation_,
                            ],
                            ctx=Load(),
                        )
                        arg_annotations[node.args.kwarg.arg] = Subscript(
                            container, subscript_slice, ctx=Load()
                        )

                if arg_annotations:
                    self._memo.variable_annotations.update(arg_annotations)

            self.generic_visit(node)

            if arg_annotations:
                annotations_dict = Dict(
                    keys=[Constant(key) for key in arg_annotations],
                    values=[
                        Tuple([Name(key, ctx=Load()), annotation], ctx=Load())
                        for key, annotation in arg_annotations.items()
                    ],
                )
                func_name = self._get_import(
                    "typeguard._functions", "check_argument_types_internal"
                )
                args = [
                    self._memo.joined_path,
                    annotations_dict,
                    self._memo.get_memo_name(),
                ]
                call_node = Expr(Call(func_name, args, []))
                insert_body(node, call_node, self._memo.code_inject_index)

            # Add a checked "return None" to the end if there's no explicit return
            # Skip if the return annotation is None or Any
            if (
                self._memo.return_annotation
                and (not self._memo.is_async or not self._memo.has_yield_expressions)
                and not isinstance(node.body[-1], Return)
                and (
                    not isinstance(self._memo.return_annotation, Constant)
                    or self._memo.return_annotation.value is not None
                )
            ):
                func_name = self._get_import(
                    "typeguard._functions", "check_return_type_internal"
                )
                return_node = Return(
                    Call(
                        func_name,
                        self._return_check_args(Constant(None)),
                        [],
                    )
                )

                append_body(node, return_node)

                # Replace a placeholder "pass" at the end
                if len(node.body) > 1 and isinstance(node.body[-2], Pass):
                    del node.body[-2]

            # Insert code to create the call memo, if it was ever needed for this
            # function
            if self._memo.memo_var_name:
                memo_kwargs: dict[str, Any] = {}
                if self._memo.parent and isinstance(self._memo.parent.node, ClassDef):
                    for decorator in node.decorator_list:
                        if (
                            isinstance(decorator, Name)
                            and decorator.id == "staticmethod"
                        ):
                            break
                        elif (
                            isinstance(decorator, Name)
                            and decorator.id == "classmethod"
                        ):
                            arglist = node.args.posonlyargs or node.args.args
                            memo_kwargs["self_type"] = Name(
                                id=arglist[0].arg, ctx=Load()
                            )
                            break
                    else:
                        if arglist := node.args.posonlyargs or node.args.args:
                            if node.name == "__new__":
                                memo_kwargs["self_type"] = Name(
                                    id=arglist[0].arg, ctx=Load()
                                )
                            else:
                                memo_kwargs["self_type"] = Attribute(
                                    Name(id=arglist[0].arg, ctx=Load()),
                                    "__class__",
                                    ctx=Load(),
                                )

                # Construct the function reference
                # Nested functions get special treatment: the function name is added
                # to free variables (and the closure of the resulting function)
                names: list[str] = [node.name]
                memo = self._memo.parent
                while memo:
                    if isinstance(memo.node, (FunctionDef, AsyncFunctionDef)):
                        # This is a nested function. Use the function name as-is.
                        del names[:-1]
                        break
                    elif not isinstance(memo.node, ClassDef):
                        break

                    names.insert(0, memo.node.name)
                    memo = memo.parent

                config_keywords = self._memo.get_config_keywords()
                if config_keywords:
                    memo_kwargs["config"] = Call(
                        self._get_import("dataclasses", "replace"),
                        [self._get_import("typeguard._config", "global_config")],
                        config_keywords,
                    )

                self._memo.memo_var_name.id = self._memo.get_unused_name("memo")
                memo_store_name = Name(id=self._memo.memo_var_name.id, ctx=Store())
                globals_call = Call(self._get_builtin_name("globals"), [], [])
                locals_call = Call(self._get_builtin_name("locals"), [], [])
                memo_expr = Call(
                    self._get_import("typeguard", "TypeCheckMemo"),
                    [globals_call, locals_call],
                    [keyword(key, value) for key, value in memo_kwargs.items()],
                )
                memo_node = Assign([memo_store_name], memo_expr)
                insert_body(node, memo_node, self._memo.code_inject_index)

                set_position(self._memo.memo_var_name, node)
                set_position(self._memo.joined_path, node)
                self._memo.insert_imports(node)

                # Remove any placeholder "pass" at the end
                if isinstance(node.body[-1], Pass):
                    del node.body[-1]

        return node

    def visit_AsyncFunctionDef(
        self, node: AsyncFunctionDef
    ) -> FunctionDef | AsyncFunctionDef | None:
        return self.visit_FunctionDef(node)

    def _return_check_args(self, retval: expr) -> list[expr]:
        assert self._memo.return_annotation
        args: list[expr] = [
            self._memo.joined_path,
            retval,
            self._memo.return_annotation,
            self._memo.get_memo_name(),
        ]
        if self._memo.is_opaque_generator:
            args.append(Constant(True))

        return args

    def visit_Return(self, node: Return) -> Return:
        """This injects type checks into "return" statements."""
        self.generic_visit(node)
        if (
            self._memo.return_annotation
            and self._memo.should_instrument
            and not self._memo.is_ignored_name(self._memo.return_annotation)
            # An async generator can only have bare returns, and adding a value to one
            # is a syntax error
            and not (self._memo.is_async and self._memo.is_opaque_generator)
        ):
            func_name = self._get_import(
                "typeguard._functions", "check_return_type_internal"
            )
            old_node = node
            retval = old_node.value or Constant(None)
            node = Return(
                Call(
                    func_name,
                    self._return_check_args(retval),
                    [],
                )
            )
            copy_location(node, old_node)

        return node

    def visit_Yield(self, node: Yield) -> Yield | Call:
        """
        This injects type checks into "yield" expressions, checking both the yielded
        value and the value sent back to the generator, when appropriate.

        """
        self._memo.has_yield_expressions = True
        self.generic_visit(node)

        if (
            self._memo.yield_annotation
            and self._memo.should_instrument
            and not self._memo.is_ignored_name(self._memo.yield_annotation)
        ):
            func_name = self._get_import("typeguard._functions", "check_yield_type")
            yieldval = node.value or Constant(None)
            node.value = Call(
                func_name,
                [
                    self._memo.joined_path,
                    yieldval,
                    self._memo.yield_annotation,
                    self._memo.get_memo_name(),
                ],
                [],
            )

        if (
            self._memo.send_annotation
            and self._memo.should_instrument
            and not self._memo.is_ignored_name(self._memo.send_annotation)
        ):
            func_name = self._get_import("typeguard._functions", "check_send_type")
            old_node = node
            call_node = Call(
                func_name,
                [
                    self._memo.joined_path,
                    old_node,
                    self._memo.send_annotation,
                    self._memo.get_memo_name(),
                ],
                [],
            )
            copy_location(call_node, old_node)
            return call_node

        return node

    def visit_AnnAssign(self, node: AnnAssign) -> Any:
        """
        This injects a type check into a local variable annotation-assignment within a
        function body.

        """
        self.generic_visit(node)

        if (
            isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef))
            and node.annotation
            and isinstance(node.target, Name)
        ):
            self._memo.ignored_names.add(node.target.id)
            annotation = self._convert_annotation(deepcopy(node.annotation))
            if annotation:
                self._memo.variable_annotations[node.target.id] = annotation
                if node.value:
                    func_name = self._get_import(
                        "typeguard._functions", "check_variable_assignment"
                    )
                    targets_arg = List(
                        [
                            Tuple(
                                [Constant(node.target.id), annotation],
                                ctx=Load(),
                            )
                        ],
                        ctx=Load(),
                    )
                    node.value = Call(
                        func_name,
                        [
                            node.value,
                            targets_arg,
                            self._memo.get_memo_name(),
                        ],
                        [],
                    )

        return node

    def visit_Assign(self, node: Assign) -> Any:  # noqa: C901
        """
        This injects a type check into a local variable assignment within a function
        body. The variable must have been annotated earlier in the function body.

        """
        self.generic_visit(node)

        # Only instrument function-local assignments
        if isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef)):
            preliminary_targets: list[
                PreliminaryNameTypePair | list[PreliminaryNameTypePair]
            ] = []
            check_required = False
            for node_target in node.targets:
                elts: Sequence[expr]
                if isinstance(node_target, (Tuple, List)):
                    elts = node_target.elts
                    single_target = False
                else:
                    elts = [node_target]
                    single_target = True

                annotations_: list[PreliminaryNameTypePair] = []
                for exp in elts:
                    prefix = ""
                    if isinstance(exp, Starred):
                        exp = exp.value
                        prefix = "*"

                    path: list[str] = []
                    while isinstance(exp, Attribute):
                        path.insert(0, exp.attr)
                        exp = exp.value

                    if isinstance(exp, Name):
                        if not path:
                            self._memo.ignored_names.add(exp.id)

                        path.insert(0, exp.id)
                        name = prefix + ".".join(path)
                        if len(path) == 1 and (
                            annotation := self._memo.variable_annotations.get(exp.id)
                        ):
                            annotations_.append((Constant(name), annotation))
                            check_required = True
                        else:
                            annotations_.append((Constant(name), None))
                    else:
                        # A nested unpacking target (e.g. "a, (b, c) = ...") cannot be
                        # checked, but it still consumes a value, so a placeholder is
                        # needed to keep the rest of the targets matched up with the
                        # values they actually receive
                        annotations_.append((Constant(prefix + unparse(exp)), None))

                preliminary_targets.append(
                    annotations_[0] if single_target else annotations_
                )

            if check_required:
                # Replace missing annotations with typing.Any
                targets: list[NameTypePair | list[NameTypePair]] = []
                for items in preliminary_targets:
                    if isinstance(items, list):
                        target_list: list[NameTypePair] = []
                        targets.append(target_list)
                        for key, expression_or_none in items:
                            expression = expression_or_none or self._get_import(
                                "typing", "Any"
                            )
                            target_list.append((key, expression))
                    else:
                        key, expression_or_none = items
                        expression = expression_or_none or self._get_import(
                            "typing", "Any"
                        )
                        targets.append((key, expression))

                func_name = self._get_import(
                    "typeguard._functions", "check_variable_assignment"
                )
                elements: list[expr] = []
                for target in targets:
                    if isinstance(target, list):
                        elements.append(
                            List(
                                [
                                    Tuple([name, ann], ctx=Load())
                                    for name, ann in target
                                ],
                                ctx=Load(),
                            )
                        )
                    else:
                        name_constant, ann = target
                        elements.append(Tuple([name_constant, ann], ctx=Load()))

                def checked(value: expr, groups: list[expr]) -> Call:
                    targets_arg = List(groups, ctx=Load())
                    return Call(
                        func_name,
                        [value, targets_arg, self._memo.get_memo_name()],
                        [],
                    )

                if len(targets) > 1 and any(isinstance(t, list) for t in targets):
                    # Evaluate the RHS once, but unpack it only when each target is
                    # reached. An earlier assignment can change the iterable.
                    temp = self._memo.get_unused_name("_typeguard_value")
                    save = Assign([Name(temp, Store())], node.value)
                    body: list[ast.stmt] = [
                        Assign([lhs], checked(Name(temp, Load()), [group]))
                        for lhs, group in zip(node.targets, elements, strict=True)
                    ]
                    cleanup = ast.Delete([Name(temp, ast.Del())])
                    return [
                        copy_location(save, node),
                        copy_location(Try(body, [], [], [cleanup]), node),
                    ]

                node.value = checked(node.value, elements)

        return node

    def _binding_checks(self, target: expr) -> list[ast.stmt]:
        """
        Build statements that check a previously annotated local name right after it
        has been natively bound by something other than an assignment expression (a
        ``for`` or ``with`` target). Unpacking targets are recursed into so that each
        bound name gets its own check, mirroring how ``visit_Assign`` handles tuple
        unpacking.

        """
        if not isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef)):
            return []

        if isinstance(target, (Tuple, List)):
            checks: list[ast.stmt] = []
            for elt in target.elts:
                checks.extend(self._binding_checks(elt))

            return checks
        elif isinstance(target, Starred):
            return self._binding_checks(target.value)
        elif not isinstance(target, Name):
            return []

        self._memo.ignored_names.add(target.id)
        annotation = self._memo.variable_annotations.get(target.id)
        if annotation is None:
            return []

        func_name = self._get_import(
            "typeguard._functions", "check_variable_assignment"
        )
        check_call = Call(
            func_name,
            [
                Name(target.id, ctx=Load()),
                List(
                    [Tuple([Constant(target.id), annotation], ctx=Load())],
                    ctx=Load(),
                ),
                self._memo.get_memo_name(),
            ],
            [],
        )
        return [copy_location(Expr(check_call), target)]

    def visit_For(self, node: For | AsyncFor) -> For | AsyncFor:
        """
        This injects type checks for previously annotated local names bound by a
        ``for`` loop's target, run once per iteration right before the loop body.

        Only annotations already recorded before the loop is visited apply -- an
        annotation written inside the loop body does not retroactively apply to the
        loop target.

        """
        checks = self._binding_checks(node.target)
        self.generic_visit(node)
        node.body[:0] = checks
        return node

    visit_AsyncFor = visit_For

    def visit_With(self, node: With | AsyncWith) -> With | AsyncWith:
        """
        This injects type checks for previously annotated local names bound by a
        ``with`` statement's ``as`` targets.

        A ``with a, b:`` statement is equivalent to nesting ``with a:`` and
        ``with b:``, so each binding's check needs to run, and is allowed to raise,
        before the next context manager's ``__enter__``/``__aenter__`` is called --
        otherwise a failed check on ``a`` wouldn't prevent ``b`` from being entered.
        The statement is therefore rebuilt as a chain of single-item ``with``
        statements, one per item, with each item's checks inserted at the start of
        the body it now wraps.

        """
        item_checks = [
            self._binding_checks(item.optional_vars) if item.optional_vars else []
            for item in node.items
        ]
        self.generic_visit(node)
        if not any(item_checks):
            return node

        body = node.body
        for item, checks in reversed(list(zip(node.items, item_checks))):
            nested = copy_location(
                type(node)(items=[item], body=[*checks, *body], type_comment=None),
                node,
            )
            body = [nested]

        return nested

    visit_AsyncWith = visit_With

    def visit_NamedExpr(self, node: NamedExpr) -> Any:
        """This injects a type check into an assignment expression (a := foo())."""
        self.generic_visit(node)

        # Only instrument function-local assignments
        if isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef)) and isinstance(
            node.target, Name
        ):
            self._memo.ignored_names.add(node.target.id)

            # Bail out if no matching annotation is found
            annotation = self._memo.variable_annotations.get(node.target.id)
            if annotation is None:
                return node

            func_name = self._get_import(
                "typeguard._functions", "check_variable_assignment"
            )
            node.value = Call(
                func_name,
                [
                    node.value,
                    List(
                        [
                            Tuple(
                                [Constant(node.target.id), annotation],
                                ctx=Load(),
                            )
                        ],
                        ctx=Load(),
                    ),
                    self._memo.get_memo_name(),
                ],
                [],
            )

        return node

    def visit_AugAssign(self, node: AugAssign) -> Any:
        """
        This injects a type check into an augmented assignment expression (a += 1).

        """
        self.generic_visit(node)

        # Only instrument function-local assignments
        if isinstance(self._memo.node, (FunctionDef, AsyncFunctionDef)) and isinstance(
            node.target, Name
        ):
            # Bail out if no matching annotation is found
            annotation = self._memo.variable_annotations.get(node.target.id)
            if annotation is None:
                return node

            # Bail out if the operator is not found (newer Python version?)
            try:
                operator_func_name = aug_assign_functions[node.op.__class__]
            except KeyError:
                return node

            operator_func = self._get_import("operator", operator_func_name)
            operator_call = Call(
                operator_func, [Name(node.target.id, ctx=Load()), node.value], []
            )
            targets_arg = List(
                [Tuple([Constant(node.target.id), annotation], ctx=Load())],
                ctx=Load(),
            )
            check_call = Call(
                self._get_import("typeguard._functions", "check_variable_assignment"),
                [
                    operator_call,
                    targets_arg,
                    self._memo.get_memo_name(),
                ],
                [],
            )
            return set_position(Assign(targets=[node.target], value=check_call), node)

        return node

    def visit_If(self, node: If) -> Any:
        """
        This blocks names from being collected from a module-level
        "if typing.TYPE_CHECKING:" block, so that they won't be type checked.

        """
        if self._memo is self._module_memo and self._memo.name_matches(
            node.test, *typechecking_names
        ):
            collector = NameCollector()
            for stmt in node.body:
                collector.visit(stmt)

            runtime_collector = NameCollector(ignore_unbound_annotations=True)
            for stmt in node.orelse:
                runtime_collector.visit(stmt)

            skipped = (
                collector.names - runtime_collector.names - self._module_runtime_names
            )
            self._memo.ignored_names.update(skipped)
            self.typechecking_only_names.update(skipped)

        self.generic_visit(node)
        return node
