import ast
import json
import sys
from ast import fix_missing_locations, parse, unparse
from pathlib import Path
from textwrap import dedent, indent
from typing import Any
from unittest.mock import patch

import coverage
import pytest

from typeguard import InstrumentationWarning, TypeCheckError
from typeguard._transformer import (
    TypeguardTransformer,
    collect_all_names,
    collect_module_names,
)


def test_forward_reference_names() -> None:
    node = parse(
        """
'TypeCheckMemo'
'None'
'del'
'not valid!'
'list[mod.Item] | Other'
'\N{KELVIN SIGN}lass'

def f(x: 'TypeCheckMemo') -> 'dict[str, Value]':
    pass
"""
    )
    func = node.body[-1]
    assert isinstance(func, ast.FunctionDef)
    with patch.object(ast, "parse", wraps=parse) as parser:
        assert collect_module_names(node) == {
            "TypeCheckMemo",
            "list",
            "mod",
            "Other",
            "Klass",
            "f",
        }
        assert collect_all_names(func) == {
            "f",
            "x",
            "TypeCheckMemo",
            "dict",
            "str",
            "Value",
        }

    # A module can contain thousands of plain words. Only parse expressions
    # and non-ASCII identifiers, which are normalized by the Python parser.
    assert "TypeCheckMemo" not in [call.args[0] for call in parser.call_args_list]


def test_arguments_only() -> None:
    node = parse(
        dedent(
            """
            def foo(x: int) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal

            def foo(x: int) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, int)}, memo)
        """
        ).strip()
    )


def test_injected_import_aliased_when_function_binds_name() -> None:
    # Regression test for #618: in import-hook mode the injected imports live
    # at module level but are referenced from inside functions, so a name a
    # function binds locally must be aliased instead of colliding with them.
    node = parse(
        dedent(
            """
            from typeguard import typechecked

            @typechecked
            def foo(x: int) -> int:
                TypeCheckMemo = 5
                return x

            @typechecked
            def bar(x: int) -> int:
                try:
                    raise ValueError
                except ValueError as TypeCheckMemo:
                    pass
                return x
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo as TypeCheckMemo_
            from typeguard._functions import check_argument_types_internal, check_return_type_internal
            from typeguard import typechecked

            def foo(x: int) -> int:
                memo = TypeCheckMemo_(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, int)}, memo)
                TypeCheckMemo = 5
                return check_return_type_internal('foo', x, int, memo)

            def bar(x: int) -> int:
                memo = TypeCheckMemo_(globals(), locals())
                check_argument_types_internal('bar', {'x': (x, int)}, memo)
                try:
                    raise ValueError
                except ValueError as TypeCheckMemo:
                    pass
                return check_return_type_internal('bar', x, int, memo)
        """
        ).strip()
    )


def test_return_only() -> None:
    node = parse(
        dedent(
            """
            def foo(x) -> int:
                return 6
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_return_type_internal

            def foo(x) -> int:
                memo = TypeCheckMemo(globals(), locals())
                return check_return_type_internal('foo', 6, int, memo)
        """
        ).strip()
    )


class TestGenerator:
    def test_yield(self) -> None:
        node = parse(
            dedent(
                """
                from collections.abc import Generator
                from typing import Any

                def foo(x) -> Generator[int, Any, str]:
                    yield 2
                    yield 6
                    return 'test'
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_return_type_internal, check_yield_type
                from collections.abc import Generator
                from typing import Any

                def foo(x) -> Generator[int, Any, str]:
                    memo = TypeCheckMemo(globals(), locals())
                    yield check_yield_type('foo', 2, int, memo)
                    yield check_yield_type('foo', 6, int, memo)
                    return check_return_type_internal('foo', 'test', str, memo)
            """
            ).strip()
        )

    def test_no_return_type_check(self) -> None:
        node = parse(
            dedent(
                """
                from collections.abc import Generator

                def foo(x) -> Generator[int, None, None]:
                    yield 2
                    yield 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_send_type, check_yield_type
                from collections.abc import Generator

                def foo(x) -> Generator[int, None, None]:
                    memo = TypeCheckMemo(globals(), locals())
                    check_send_type('foo', (yield check_yield_type('foo', 2, int, \
memo)), None, memo)
                    check_send_type('foo', (yield check_yield_type('foo', 6, int, \
memo)), None, memo)
            """
            ).strip()
        )

    def test_no_send_type_check(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any
                from collections.abc import Generator

                def foo(x) -> Generator[int, Any, Any]:
                    yield 2
                    yield 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_yield_type
                from typing import Any
                from collections.abc import Generator

                def foo(x) -> Generator[int, Any, Any]:
                    memo = TypeCheckMemo(globals(), locals())
                    yield check_yield_type('foo', 2, int, memo)
                    yield check_yield_type('foo', 6, int, memo)
            """
            ).strip()
        )


class TestAsyncGenerator:
    def test_full(self) -> None:
        node = parse(
            dedent(
                """
                from collections.abc import AsyncGenerator

                async def foo(x) -> AsyncGenerator[int, None]:
                    yield 2
                    yield 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_send_type, check_yield_type
                from collections.abc import AsyncGenerator

                async def foo(x) -> AsyncGenerator[int, None]:
                    memo = TypeCheckMemo(globals(), locals())
                    check_send_type('foo', (yield check_yield_type('foo', 2, int, \
memo)), None, memo)
                    check_send_type('foo', (yield check_yield_type('foo', 6, int, \
memo)), None, memo)
            """
            ).strip()
        )

    def test_no_yield_type_check(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any
                from collections.abc import AsyncGenerator

                async def foo() -> AsyncGenerator[Any, None]:
                    yield 2
                    yield 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_send_type
                from typing import Any
                from collections.abc import AsyncGenerator

                async def foo() -> AsyncGenerator[Any, None]:
                    memo = TypeCheckMemo(globals(), locals())
                    check_send_type('foo', (yield 2), None, memo)
                    check_send_type('foo', (yield 6), None, memo)
                """
            ).strip()
        )

    def test_no_send_type_check(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any
                from collections.abc import AsyncGenerator

                async def foo() -> AsyncGenerator[int, Any]:
                    yield 2
                    yield 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_yield_type
                from typing import Any
                from collections.abc import AsyncGenerator

                async def foo() -> AsyncGenerator[int, Any]:
                    memo = TypeCheckMemo(globals(), locals())
                    yield check_yield_type('foo', 2, int, memo)
                    yield check_yield_type('foo', 6, int, memo)
                """
            ).strip()
        )


def test_pass_only() -> None:
    node = parse(
        dedent(
            """
            def foo(x) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            def foo(x) -> None:
                pass
            """
        ).strip()
    )


@pytest.mark.parametrize(
    "import_line, decorator",
    [
        pytest.param("from typing import no_type_check", "@no_type_check"),
        pytest.param("from typeguard import typeguard_ignore", "@typeguard_ignore"),
        pytest.param("import typing", "@typing.no_type_check"),
        pytest.param("import typeguard", "@typeguard.typeguard_ignore"),
    ],
)
def test_no_type_check_decorator(import_line: str, decorator: str) -> None:
    node = parse(
        dedent(
            f"""
            {import_line}

            {decorator}
            def foo(x: int) -> int:
                return x
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            f"""
            {import_line}

            {decorator}
            def foo(x: int) -> int:
                return x
        """
        ).strip()
    )


@pytest.mark.parametrize(
    "import_line, annotation",
    [
        pytest.param("from typing import Any", "Any"),
        pytest.param("from typing import Any as AlterAny", "AlterAny"),
        pytest.param("from typing_extensions import Any", "Any"),
        pytest.param("from typing_extensions import Any as AlterAny", "AlterAny"),
        pytest.param("import typing", "typing.Any"),
        pytest.param("import typing as typing_alter", "typing_alter.Any"),
        pytest.param("import typing_extensions as typing_alter", "typing_alter.Any"),
    ],
)
def test_any_only(import_line: str, annotation: str) -> None:
    node = parse(
        dedent(
            f"""
            {import_line}

            def foo(x, y: {annotation}) -> {annotation}:
                return 1
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            f"""
            {import_line}

            def foo(x, y: {annotation}) -> {annotation}:
                return 1
            """
        ).strip()
    )


def test_any_in_union() -> None:
    node = parse(
        dedent(
            """
            from typing import Any, Union

            def foo(x, y: Union[Any, None]) -> Union[Any, None]:
                return 1
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typing import Any, Union

            def foo(x, y: Union[Any, None]) -> Union[Any, None]:
                return 1
            """
        ).strip()
    )


def test_any_in_pep_604_union() -> None:
    node = parse(
        dedent(
            """
            from typing import Any

            def foo(x, y: Any | None) -> Any | None:
                return 1
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typing import Any

            def foo(x, y: Any | None) -> Any | None:
                return 1
            """
        ).strip()
    )


def test_any_in_nested_dict() -> None:
    # Regression test for #373
    node = parse(
        dedent(
            """
            from typing import Any

            def foo(x: dict[str, dict[str, Any]]) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal
            from typing import Any

            def foo(x: dict[str, dict[str, Any]]) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, dict[str, dict[str, Any]])}, memo)
            """
        ).strip()
    )


def test_avoid_global_names() -> None:
    node = parse(
        dedent(
            """
            memo = TypeCheckMemo = check_argument_types_internal = check_return_type_internal = None

            def func1(x: int) -> int:
                dummy = (memo,)
                return x

            def func2(x: int) -> int:
                return x
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo as TypeCheckMemo_
            from typeguard._functions import \
check_argument_types_internal as check_argument_types_internal_, check_return_type_internal as check_return_type_internal_
            memo = TypeCheckMemo = check_argument_types_internal = check_return_type_internal = None

            def func1(x: int) -> int:
                memo_ = TypeCheckMemo_(globals(), locals())
                check_argument_types_internal_('func1', {'x': (x, int)}, memo_)
                dummy = (memo,)
                return check_return_type_internal_('func1', x, int, memo_)

            def func2(x: int) -> int:
                memo_ = TypeCheckMemo_(globals(), locals())
                check_argument_types_internal_('func2', {'x': (x, int)}, memo_)
                return check_return_type_internal_('func2', x, int, memo_)
        """
        ).strip()
    )


def test_avoid_local_names() -> None:
    node = parse(
        dedent(
            """
            def foo(x: int) -> int:
                memo = TypeCheckMemo = check_argument_types_internal = check_return_type_internal = None
                return x
            """
        )
    )
    TypeguardTransformer(["foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            def foo(x: int) -> int:
                from typeguard import TypeCheckMemo as TypeCheckMemo_
                from typeguard._functions import \
check_argument_types_internal as check_argument_types_internal_, check_return_type_internal as check_return_type_internal_
                memo_ = TypeCheckMemo_(globals(), locals())
                check_argument_types_internal_('foo', {'x': (x, int)}, memo_)
                memo = TypeCheckMemo = check_argument_types_internal = check_return_type_internal = None
                return check_return_type_internal_('foo', x, int, memo_)
            """
        ).strip()
    )


def test_avoid_nonlocal_names() -> None:
    node = parse(
        dedent(
            """
            def outer():
                memo = TypeCheckMemo = check_argument_types_internal = check_return_type_internal = None

                def foo(x: int) -> int:
                    return x

                return foo
            """
        )
    )
    TypeguardTransformer(["outer", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            def outer():
                memo = TypeCheckMemo = check_argument_types_internal = check_return_type_internal = None

                def foo(x: int) -> int:
                    from typeguard import TypeCheckMemo as TypeCheckMemo_
                    from typeguard._functions import \
check_argument_types_internal as check_argument_types_internal_, check_return_type_internal as check_return_type_internal_
                    memo_ = TypeCheckMemo_(globals(), locals())
                    check_argument_types_internal_('outer.<locals>.foo', {'x': (x, int)}, memo_)
                    return check_return_type_internal_('outer.<locals>.foo', x, int, memo_)
                return foo
            """
        ).strip()
    )


def test_method() -> None:
    node = parse(
        dedent(
            """
            class Foo:
                def foo(self, x: int) -> int:
                    return x
            """
        )
    )
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            class Foo:

                def foo(self, x: int) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals(), self_type=self.__class__)
                    check_argument_types_internal('Foo.foo', {'x': (x, int)}, memo)
                    return check_return_type_internal('Foo.foo', x, int, memo)
            """
        ).strip()
    )


def test_method_target_drops_sibling_definitions() -> None:
    # Only the target is extracted from the compiled code, so siblings along the target
    # path are left out of the transformed tree; class-level statements stay.
    node = parse(
        dedent(
            """
            class Foo:
                attr = 1

                def bar(self, x: int) -> int:
                    return x

                def foo(self, x: int) -> int:
                    return x

                class Nested:
                    def foo(self, x: int) -> int:
                        return x
            """
        )
    )
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            class Foo:
                attr = 1

                def foo(self, x: int) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals(), self_type=self.__class__)
                    check_argument_types_internal('Foo.foo', {'x': (x, int)}, memo)
                    return check_return_type_internal('Foo.foo', x, int, memo)
            """
        ).strip()
    )


@pytest.mark.parametrize("inside_class", [True, False], ids=["class", "module"])
def test_pruned_finally_remains_valid(inside_class: bool) -> None:
    target = dedent(
        """
        class Foo:
            def foo(self, x: int) -> int:
                return x
        """
    )
    block = dedent(
        """
        try:
            pass
        finally:
            def sibling():
                pass
        """
    )
    node = parse(target + (indent(block, "    ") if inside_class else block))
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert "sibling" not in unparse(node)
    compile(node, "<transformed>", "exec")


def test_method_target_keeps_definitions_sharing_its_name() -> None:
    # A property's getter and setter share one name; the line number picks the target,
    # so neither may be dropped as a sibling.
    node = parse(
        dedent(
            """
            class Foo:
                @property
                def x(self) -> int:
                    return 1

                @x.setter
                def x(self, value: int) -> None:
                    pass

                def other(self) -> None:
                    pass
            """
        )
    )
    setter = node.body[0].body[1]
    transformer = TypeguardTransformer(["Foo", "x"], setter.decorator_list[0].lineno)
    transformer.visit(node)
    class_body = node.body[0].body
    assert [(type(item).__name__, item.name) for item in class_body] == [
        ("FunctionDef", "x"),
        ("FunctionDef", "x"),
    ]
    assert transformer.target_node is setter


def test_method_posonlyargs() -> None:
    node = parse(
        dedent(
            """
            class Foo:
                def foo(self, x: int, /, y: str) -> int:
                    return x
            """
        )
    )
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            class Foo:

                def foo(self, x: int, /, y: str) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals(), self_type=self.__class__)
                    check_argument_types_internal('Foo.foo', {'x': (x, int), 'y': (y, str)}, memo)
                    return check_return_type_internal('Foo.foo', x, int, memo)
            """
        ).strip()
    )


def test_classmethod() -> None:
    node = parse(
        dedent(
            """
            class Foo:
                @classmethod
                def foo(cls, x: int) -> int:
                    return x
            """
        )
    )
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            class Foo:

                @classmethod
                def foo(cls, x: int) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals(), self_type=cls)
                    check_argument_types_internal('Foo.foo', {'x': (x, int)}, memo)
                    return check_return_type_internal('Foo.foo', x, int, memo)
            """
        ).strip()
    )


def test_classmethod_posonlyargs() -> None:
    node = parse(
        dedent(
            """
            class Foo:
                @classmethod
                def foo(cls, x: int, /, y: str) -> int:
                    return x
            """
        )
    )
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            class Foo:

                @classmethod
                def foo(cls, x: int, /, y: str) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals(), self_type=cls)
                    check_argument_types_internal('Foo.foo', {'x': (x, int), 'y': (y, str)}, \
memo)
                    return check_return_type_internal('Foo.foo', x, int, memo)
            """
        ).strip()
    )


def test_staticmethod() -> None:
    node = parse(
        dedent(
            """
            class Foo:
                @staticmethod
                def foo(x: int) -> int:
                    return x
            """
        )
    )
    TypeguardTransformer(["Foo", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            class Foo:

                @staticmethod
                def foo(x: int) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('Foo.foo', {'x': (x, int)}, memo)
                    return check_return_type_internal('Foo.foo', x, int, memo)
            """
        ).strip()
    )


def test_new_with_self() -> None:
    node = parse(
        dedent(
            """
            from typing import Self

            class Foo:
                def __new__(cls) -> Self:
                    return super().__new__(cls)
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_return_type_internal
            from typing import Self

            class Foo:

                def __new__(cls) -> Self:
                    memo = TypeCheckMemo(globals(), locals(), self_type=cls)
                    return check_return_type_internal('Foo.__new__', super().__new__(cls), \
Self, memo)
            """
        ).strip()
    )


def test_new_with_explicit_class_name() -> None:
    # Regression test for #398
    node = parse(
        dedent(
            """
            class A:

                def __new__(cls) -> 'A':
                    return object.__new__(cls)
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_return_type_internal

            class A:

                def __new__(cls) -> 'A':
                    memo = TypeCheckMemo(globals(), locals(), self_type=cls)
                    return check_return_type_internal('A.__new__', object.__new__(cls), \
__class__, memo)
            """
        ).strip()
    )


def test_local_function() -> None:
    node = parse(
        dedent(
            """
            def wrapper():
                def foo(x: int) -> int:
                    return x

                def foo2(x: int) -> int:
                    return x

                return foo
            """
        )
    )
    TypeguardTransformer(["wrapper", "foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            def wrapper():

                def foo(x: int) -> int:
                    from typeguard import TypeCheckMemo
                    from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('wrapper.<locals>.foo', {'x': (x, int)}, memo)
                    return check_return_type_internal('wrapper.<locals>.foo', x, int, memo)

                def foo2(x: int) -> int:
                    return x
                return foo
            """
        ).strip()
    )


def test_function_local_class_method() -> None:
    node = parse(
        dedent(
            """
            def wrapper():

                class Foo:

                    class Bar:

                        def method(self, x: int) -> int:
                            return x

                        def method2(self, x: int) -> int:
                            return x
            """
        )
    )
    TypeguardTransformer(["wrapper", "Foo", "Bar", "method"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            def wrapper():

                class Foo:

                    class Bar:

                        def method(self, x: int) -> int:
                            from typeguard import TypeCheckMemo
                            from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
                            memo = TypeCheckMemo(globals(), locals(), \
self_type=self.__class__)
                            check_argument_types_internal('wrapper.<locals>.Foo.Bar.method', \
{'x': (x, int)}, memo)
                            return check_return_type_internal(\
'wrapper.<locals>.Foo.Bar.method', x, int, memo)
            """
        ).strip()
    )


def test_keyword_only_argument() -> None:
    node = parse(
        dedent(
            """
            def foo(*, x: int) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal

            def foo(*, x: int) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, int)}, memo)
            """
        ).strip()
    )


def test_positional_only_argument() -> None:
    node = parse(
        dedent(
            """
            def foo(x: int, /) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal

            def foo(x: int, /) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, int)}, memo)
            """
        ).strip()
    )


def test_variable_positional_argument() -> None:
    node = parse(
        dedent(
            """
            def foo(*args: int) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal

            def foo(*args: int) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'args': (args, tuple[int, ...])}, memo)
            """
        ).strip()
    )


def test_variable_keyword_argument() -> None:
    node = parse(
        dedent(
            """
            def foo(**kwargs: int) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal

            def foo(**kwargs: int) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'kwargs': (kwargs, dict[str, int])}, memo)
            """
        ).strip()
    )


class TestTypecheckingImport:
    """
    Test that annotations imported conditionally on typing.TYPE_CHECKING are not used in
    run-time checks.
    """

    def test_skipped_type_checks_recorded(self) -> None:
        transformer = TypeguardTransformer()
        transformer.visit(
            parse(
                dedent(
                    """
                    from typing import TYPE_CHECKING
                    if TYPE_CHECKING:
                        import typing
                        from nonexistent import FooBar

                    def foo(x: FooBar, y: typing.Collection) -> FooBar:
                        return x

                    def bar(x: list[FooBar]) -> int:
                        return len(x)
                    """
                )
            )
        )
        assert transformer.skipped_type_checks == {
            ("FooBar", "foo"),
            ("typing", "foo"),
            ("FooBar", "bar"),
        }

    def test_warn_on_skipped_type_checks(self) -> None:
        transformer = TypeguardTransformer()
        transformer.visit(
            parse(
                dedent(
                    """
                    from typing import TYPE_CHECKING
                    if TYPE_CHECKING:
                        from nonexistent import FooBar

                    def foo(x: FooBar) -> None:
                        pass
                    """
                )
            )
        )
        with pytest.warns(InstrumentationWarning) as warning_info:
            transformer.warn_on_skipped_type_checks()

        assert len(warning_info) == 1
        assert str(warning_info[0].message) == (
            "skipped type checking the annotation reference 'FooBar' in 'foo' because "
            "'FooBar' is only available during static type checking (e.g. imported in "
            "an 'if TYPE_CHECKING:' block)"
        )

    def test_direct_references(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    import typing
                    from typing import Hashable, Sequence

                def foo(x: Hashable, y: typing.Collection, *args: Hashable, \
**kwargs: typing.Collection) -> Sequence:
                    bar: typing.Collection
                    baz: Hashable = 1
                    return (1, 2)
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    import typing
                    from typing import Hashable, Sequence

                def foo(x: Hashable, y: typing.Collection, *args: Hashable, \
**kwargs: typing.Collection) -> Sequence:
                    bar: typing.Collection
                    baz: Hashable = 1
                    return (1, 2)
                """
            ).strip()
        )

    def test_collection_parameter(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    from nonexistent import FooBar

                def foo(x: list[FooBar]) -> list[FooBar]:
                    return x
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal, check_return_type_internal
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    from nonexistent import FooBar

                def foo(x: list[FooBar]) -> list[FooBar]:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'x': (x, list)}, memo)
                    return check_return_type_internal('foo', x, list, memo)
                """
            ).strip()
        )

    def test_variable_annotations(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any, TYPE_CHECKING
                if TYPE_CHECKING:
                    from nonexistent import FooBar

                def foo(x: Any) -> None:
                    y: FooBar = x
                    z: list[FooBar] = [y]
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment
                from typing import Any, TYPE_CHECKING
                if TYPE_CHECKING:
                    from nonexistent import FooBar

                def foo(x: Any) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    y: FooBar = x
                    z: list[FooBar] = check_variable_assignment([y], [('z', list)], \
memo)
                """
            ).strip()
        )

    def test_generator_function(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any, TYPE_CHECKING
                from collections.abc import Generator
                if TYPE_CHECKING:
                    import typing
                    from typing import Hashable, Sequence

                def foo(x: Hashable, y: typing.Collection) -> Generator[Hashable, \
typing.Collection, Sequence]:
                    yield 'foo'
                    return (1, 2)
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typing import Any, TYPE_CHECKING
                from collections.abc import Generator
                if TYPE_CHECKING:
                    import typing
                    from typing import Hashable, Sequence

                def foo(x: Hashable, y: typing.Collection) -> Generator[Hashable, \
typing.Collection, Sequence]:
                    yield 'foo'
                    return (1, 2)
                """
            ).strip()
        )

    def test_optional(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any, Optional, TYPE_CHECKING
                if TYPE_CHECKING:
                    from typing import Hashable

                def foo(x: Optional[Hashable]) -> Optional[Hashable]:
                    return x
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typing import Any, Optional, TYPE_CHECKING
                if TYPE_CHECKING:
                    from typing import Hashable

                def foo(x: Optional[Hashable]) -> Optional[Hashable]:
                    return x
                """
            ).strip()
        )

    def test_optional_nested(self) -> None:
        node = parse(
            dedent(
                """
                from typing import Any, List, Optional

                def foo(x: List[Optional[int]]) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                from typing import Any, List, Optional

                def foo(x: List[Optional[int]]) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'x': (x, List[Optional[int]])}, memo)
                """
            ).strip()
        )

    def test_subscript_within_union(self) -> None:
        # Regression test for #397
        node = parse(
            dedent(
                """
                from typing import Any, Iterable, Union, TYPE_CHECKING
                if TYPE_CHECKING:
                    from typing import Hashable

                def foo(x: Union[Iterable[Hashable], str]) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                from typing import Any, Iterable, Union, TYPE_CHECKING
                if TYPE_CHECKING:
                    from typing import Hashable

                def foo(x: Union[Iterable[Hashable], str]) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'x': (x, Union[Iterable, str])}, memo)
                """
            ).strip()
        )

    def test_pep604_union(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    from typing import Hashable

                def foo(x: Hashable | str) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    from typing import Hashable

                def foo(x: Hashable | str) -> None:
                    pass
                """
            ).strip()
        )

    @pytest.mark.parametrize(
        "guard_import, guard_test",
        [
            ("import typing", "typing.TYPE_CHECKING"),
            ("from typing_extensions import TYPE_CHECKING", "TYPE_CHECKING"),
            ("import typing_extensions", "typing_extensions.TYPE_CHECKING"),
        ],
    )
    def test_qualified_and_typing_extensions_guards(
        self, guard_import: str, guard_test: str
    ) -> None:
        node = parse(
            dedent(
                f"""
                {guard_import}
                if {guard_test}:
                    from nonexistent import FooBar

                def foo(x: FooBar) -> FooBar:
                    return x
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                f"""
                {guard_import}
                if {guard_test}:
                    from nonexistent import FooBar

                def foo(x: FooBar) -> FooBar:
                    return x
                """
            ).strip()
        )

    def test_classes_functions_and_assignments(self) -> None:
        tuple_target = (
            "Alias2, Alias3" if sys.version_info >= (3, 11) else "(Alias2, Alias3)"
        )
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING, TypeAlias, TypedDict
                if TYPE_CHECKING:
                    from nonexistent import *
                    import xml.dom
                    class Args(TypedDict):
                        x: int

                    def stub_fn() -> None:
                        pass

                    async def async_stub_fn() -> None:
                        pass

                    Alias1 = int
                    Alias2, Alias3 = (str, bytes)
                    Alias4: TypeAlias = float
                    UnboundOnly: TypeAlias
                    if (WalrusAlias := list):
                        NestedAlias = dict

                def foo(
                    a: Args,
                    b: Alias1,
                    c: Alias2,
                    d: Alias3,
                    e: Alias4,
                    f: UnboundOnly,
                    g: WalrusAlias,
                    h: NestedAlias,
                    i: stub_fn,
                    j: async_stub_fn,
                    k: xml.dom.Node,
                    x: int,
                ) -> None:
                    local_args: Args = {'x': x}
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                from typing import TYPE_CHECKING, TypeAlias, TypedDict
                if TYPE_CHECKING:
                    from nonexistent import *
                    import xml.dom

                    class Args(TypedDict):
                        x: int

                    def stub_fn() -> None:
                        pass

                    async def async_stub_fn() -> None:
                        pass
                    Alias1 = int
                    {tuple_target} = (str, bytes)
                    Alias4: TypeAlias = float
                    UnboundOnly: TypeAlias
                    if (WalrusAlias := list):
                        NestedAlias = dict

                def foo(a: Args, b: Alias1, c: Alias2, d: Alias3, e: Alias4, \
f: UnboundOnly, g: WalrusAlias, h: NestedAlias, i: stub_fn, j: async_stub_fn, \
k: xml.dom.Node, x: int) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {{'x': (x, int)}}, memo)
                    local_args: Args = {{'x': x}}
                """
            ).strip()
        )

    def test_else_branch_runtime_bindings(self) -> None:
        node = parse(
            dedent(
                """
                import sys
                from typing import TYPE_CHECKING, Any
                if TYPE_CHECKING:
                    class RuntimeBound:
                        pass
                    class UnboundInElse:
                        pass
                    class ElifOnly:
                        pass
                    class BothBranchesInElse:
                        pass
                else:
                    RuntimeBound = dict
                    UnboundInElse: Any
                    if sys.platform == 'win32':
                        ElifOnly = int
                    if sys.platform == 'win32':
                        BothBranchesInElse = int
                    else:
                        BothBranchesInElse = str

                def foo(
                    a: RuntimeBound,
                    b: UnboundInElse,
                    c: ElifOnly,
                    d: BothBranchesInElse,
                ) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        transformed = unparse(node)
        assert (
            "check_argument_types_internal('foo', "
            "{'a': (a, RuntimeBound), 'd': (d, BothBranchesInElse)}, memo)"
        ) in transformed

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="Requires Python 3.12+")
    def test_pep695_type_alias(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    type Alias = list[int]
                    type GenericAlias[T] = dict[str, T]

                def foo(x: Alias, y: GenericAlias[int]) -> Alias:
                    z: Alias = x
                    return z
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    type Alias = list[int]
                    type GenericAlias[T] = dict[str, T]

                def foo(x: Alias, y: GenericAlias[int]) -> Alias:
                    z: Alias = x
                    return z
                """
            ).strip()
        )

    def test_dotted_import_does_not_shadow_sibling_runtime_submodule(self) -> None:
        from ast import fix_missing_locations

        from typeguard import TypeCheckError

        node = parse(
            dedent(
                """
                from __future__ import annotations
                import collections.abc
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    import collections.defaultdict
                    import collections.abc as cabc

                def foo(
                    a: collections.abc.Sequence[int],
                    b: collections.defaultdict[str, int],
                    c: collections.defaultdict.SubType,
                    d: cabc.Sequence[int],
                ) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        fix_missing_locations(node)
        transformed = unparse(node)
        assert (
            "check_argument_types_internal('foo', "
            "{'a': (a, collections.abc.Sequence[int])}, memo)"
        ) in transformed

        namespace: dict[str, object] = {}
        exec(compile(node, "<test_dotted_import>", "exec"), namespace)  # noqa: S102
        foo = namespace["foo"]
        assert callable(foo)
        foo([1, 2], "ignored", "ignored", "ignored")
        with pytest.raises(TypeCheckError):
            foo("NOT_A_SEQ_OF_INT", "ignored", "ignored", "ignored")

    def test_dotted_import_else_branch_sibling_not_shadowed(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    import xml.dom
                else:
                    import xml.etree

                def foo(
                    a: xml.dom.Node,
                    b: xml.etree.ElementTree.Element,
                ) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        transformed = unparse(node)
        assert (
            "check_argument_types_internal('foo', "
            "{'b': (b, xml.etree.ElementTree.Element)}, memo)"
        ) in transformed

    def test_stubbed_class_defined_at_module_level_no_else(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    class Foo:
                        pass

                class Foo:
                    pass

                def takes_foo(x: Foo) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:

                    class Foo:
                        pass

                class Foo:
                    pass

                def takes_foo(x: Foo) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('takes_foo', {'x': (x, Foo)}, memo)
                """
            ).strip()
        )

        namespace: dict[str, object] = {}
        exec(compile(node, "<test_stubbed_class>", "exec"), namespace)  # noqa: S102
        takes_foo = namespace["takes_foo"]
        foo_cls = namespace["Foo"]
        assert callable(takes_foo)
        assert isinstance(foo_cls, type)
        takes_foo(foo_cls())
        with pytest.raises(TypeCheckError):
            takes_foo(1)

    def test_module_level_unconditional_bindings_subtracted(self) -> None:
        node = parse(
            dedent(
                """
                from __future__ import annotations
                import sys
                from typing import TYPE_CHECKING, TypeAlias
                if TYPE_CHECKING:
                    class Foo:
                        pass
                    class BeforeClass:
                        pass
                    def stub_fn() -> None:
                        pass
                    async def async_stub_fn() -> None:
                        pass
                    Alias = int
                    BoundAnn: TypeAlias = str
                    UnboundAnn: TypeAlias
                    import collections
                    from math import sqrt
                    class CondOnly:
                        pass
                    class TryOnly:
                        pass
                    class LoopOnly:
                        pass
                    class LocalOnly:
                        pass

                def uses_before_class(x: BeforeClass) -> None:
                    pass

                class Foo:
                    pass

                class BeforeClass:
                    pass

                def stub_fn() -> None:
                    pass

                async def async_stub_fn() -> None:
                    pass

                Alias = int
                BoundAnn: TypeAlias = str
                UnboundAnn: TypeAlias
                import collections
                from math import sqrt

                if sys.platform == 'win32':
                    class CondOnly:
                        pass

                try:
                    from nonexistent_optional import TryOnly
                except ImportError:
                    pass

                for _ in ():
                    class LoopOnly:
                        pass

                def outer() -> None:
                    class LocalOnly:
                        pass

                def check_all(
                    a: Foo,
                    b: stub_fn,
                    c: async_stub_fn,
                    d: Alias,
                    e: BoundAnn,
                    f: UnboundAnn,
                    g: collections.abc.Mapping,
                    h: sqrt,
                    i: CondOnly,
                    j: TryOnly,
                    k: LoopOnly,
                    m: LocalOnly,
                ) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        transformed = unparse(node)
        assert (
            "check_argument_types_internal('uses_before_class', "
            "{'x': (x, BeforeClass)}, memo)"
        ) in transformed
        assert (
            "check_argument_types_internal('check_all', "
            "{'a': (a, Foo), 'b': (b, stub_fn), 'c': (c, async_stub_fn), "
            "'d': (d, Alias), 'e': (e, BoundAnn), 'g': (g, collections.abc.Mapping), "
            "'h': (h, sqrt)}, memo)"
        ) in transformed

    @pytest.mark.skipif(sys.version_info < (3, 12), reason="Requires Python 3.12+")
    def test_pep695_type_alias_rebound_at_module_level(self) -> None:
        node = parse(
            dedent(
                """
                from typing import TYPE_CHECKING
                if TYPE_CHECKING:
                    type Alias = int

                type Alias = str

                def foo(x: Alias) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        transformed = unparse(node)
        assert (
            "check_argument_types_internal('foo', {'x': (x, Alias)}, memo)"
            in transformed
        )


class TestAssign:
    def test_annotated_assign(self) -> None:
        node = parse(
            dedent(
                """
                def foo() -> None:
                    x: int = otherfunc()
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment

                def foo() -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    x: int = check_variable_assignment(otherfunc(), [('x', int)], \
memo)
                """
            ).strip()
        )

    def test_varargs_assign(self) -> None:
        node = parse(
            dedent(
                """
                def foo(*args: int) -> None:
                    args = (5,)
                """
            )
        )
        TypeguardTransformer().visit(node)

        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal, \
check_variable_assignment

                def foo(*args: int) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'args': (args, \
tuple[int, ...])}, memo)
                    args = check_variable_assignment((5,), \
[('args', tuple[int, ...])], memo)
                """
            ).strip()
        )

    def test_kwargs_assign(self) -> None:
        node = parse(
            dedent(
                """
                def foo(**kwargs: int) -> None:
                    kwargs = {'a': 5}
                """
            )
        )
        TypeguardTransformer().visit(node)

        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal, \
check_variable_assignment

                def foo(**kwargs: int) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'kwargs': (kwargs, \
dict[str, int])}, memo)
                    kwargs = check_variable_assignment({'a': 5}, \
[('kwargs', dict[str, int])], memo)
                """
            ).strip()
        )

    def test_multi_assign(self) -> None:
        node = parse(
            dedent(
                """
                def foo() -> None:
                    x: int
                    z: bytes
                    x, y, z = otherfunc()
                """
            )
        )
        TypeguardTransformer().visit(node)
        target = "x, y, z" if sys.version_info >= (3, 11) else "(x, y, z)"
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment
                from typing import Any

                def foo() -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    x: int
                    z: bytes
                    {target} = check_variable_assignment(otherfunc(), \
[[('x', int), ('y', Any), ('z', bytes)]], memo)
                """
            ).strip()
        )

    def test_star_multi_assign(self) -> None:
        node = parse(
            dedent(
                """
                def foo() -> None:
                    x: int
                    z: bytes
                    x, *y, z = otherfunc()
                """
            )
        )
        TypeguardTransformer().visit(node)
        target = "x, *y, z" if sys.version_info >= (3, 11) else "(x, *y, z)"
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment
                from typing import Any

                def foo() -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    x: int
                    z: bytes
                    {target} = check_variable_assignment(otherfunc(), \
[[('x', int), ('*y', Any), ('z', bytes)]], memo)
                """
            ).strip()
        )

    def test_complex_multi_assign(self) -> None:
        node = parse(
            dedent(
                """
                def foo() -> None:
                    x: int
                    z: bytes
                    all = x, *y, z = otherfunc()
                """
            )
        )
        TypeguardTransformer().visit(node)
        target = "x, *y, z" if sys.version_info >= (3, 11) else "(x, *y, z)"
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment
                from typing import Any

                def foo() -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    x: int
                    z: bytes
                    _typeguard_value = otherfunc()
                    try:
                        all = check_variable_assignment(_typeguard_value, [('all', Any)], memo)
                        {target} = check_variable_assignment(_typeguard_value, \
[[('x', int), ('*y', Any), ('z', bytes)]], memo)
                    finally:
                        del _typeguard_value
                """
            ).strip()
        )

    def test_unpacking_assign_to_self(self) -> None:
        node = parse(
            dedent(
                """
                class Foo:

                    def foo(self) -> None:
                        x: int
                        (x, self.y) = 1, 'test'
                """
            )
        )
        TypeguardTransformer().visit(node)
        target = "x, self.y" if sys.version_info >= (3, 11) else "(x, self.y)"
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment
                from typing import Any

                class Foo:

                    def foo(self) -> None:
                        memo = TypeCheckMemo(globals(), locals(), \
self_type=self.__class__)
                        x: int
                        {target} = check_variable_assignment((1, 'test'), \
[[('x', int), ('self.y', Any)]], memo)
                """
            ).strip()
        )

    def test_unpacking_assign_one_item_tuple(self) -> None:
        node = parse(
            dedent(
                """
                class Foo:

                    def foo(self) -> str:
                        x: str
                        x = 'test'
                        (x,) = ('test',)
                        return x
                """
            )
        )
        TypeguardTransformer().visit(node)
        tuple_target = "(x,)" if sys.version_info < (3, 11) else "x,"
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_return_type_internal, check_variable_assignment

                class Foo:

                    def foo(self) -> str:
                        memo = TypeCheckMemo(globals(), locals(), \
self_type=self.__class__)
                        x: str
                        x = check_variable_assignment('test', \
[('x', str)], memo)
                        {tuple_target} = check_variable_assignment(('test',), \
[[('x', str)]], memo)
                        return check_return_type_internal('Foo.foo', x, str, memo)
                """
            ).strip()
        )

    def test_assignment_annotated_argument(self) -> None:
        node = parse(
            dedent(
                """
                def foo(x: int) -> None:
                    x = 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal, \
check_variable_assignment

                def foo(x: int) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'x': (x, int)}, memo)
                    x = check_variable_assignment(6, [('x', int)], memo)
                """
            ).strip()
        )

    def test_assignment_expr(self) -> None:
        node = parse(
            dedent(
                """
                def foo() -> None:
                    x: int
                    if x := otherfunc():
                        pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment

                def foo() -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    x: int
                    if (x := check_variable_assignment(otherfunc(), [('x', int)], \
memo)):
                        pass
                """
            ).strip()
        )

    def test_assignment_expr_annotated_argument(self) -> None:
        node = parse(
            dedent(
                """
                def foo(x: int) -> None:
                    if x := otherfunc():
                        pass
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal, \
check_variable_assignment

                def foo(x: int) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'x': (x, int)}, memo)
                    if (x := check_variable_assignment(otherfunc(), [('x', int)], memo)):
                        pass
                """
            ).strip()
        )

    @pytest.mark.parametrize(
        "operator, function",
        [
            pytest.param("+=", "iadd", id="add"),
            pytest.param("-=", "isub", id="subtract"),
            pytest.param("*=", "imul", id="multiply"),
            pytest.param("@=", "imatmul", id="matrix_multiply"),
            pytest.param("/=", "itruediv", id="div"),
            pytest.param("//=", "ifloordiv", id="floordiv"),
            pytest.param("**=", "ipow", id="power"),
            pytest.param("<<=", "ilshift", id="left_bitshift"),
            pytest.param(">>=", "irshift", id="right_bitshift"),
            pytest.param("&=", "iand", id="and"),
            pytest.param("^=", "ixor", id="xor"),
            pytest.param("|=", "ior", id="or"),
        ],
    )
    def test_augmented_assignment(self, operator: str, function: str) -> None:
        node = parse(
            dedent(
                f"""
                def foo() -> None:
                    x: int
                    x {operator} 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                f"""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_variable_assignment
                from operator import {function}

                def foo() -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    x: int
                    x = check_variable_assignment({function}(x, 6), [('x', int)], \
memo)
                """
            ).strip()
        )

    def test_augmented_assignment_non_annotated(self) -> None:
        node = parse(
            dedent(
                """
                def foo() -> None:
                    x = 1
                    x += 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                def foo() -> None:
                    x = 1
                    x += 6
                """
            ).strip()
        )

    def test_augmented_assignment_annotated_argument(self) -> None:
        node = parse(
            dedent(
                """
                def foo(x: int) -> None:
                    x += 6
                """
            )
        )
        TypeguardTransformer().visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal, \
check_variable_assignment
                from operator import iadd

                def foo(x: int) -> None:
                    memo = TypeCheckMemo(globals(), locals())
                    check_argument_types_internal('foo', {'x': (x, int)}, memo)
                    x = check_variable_assignment(iadd(x, 6), [('x', int)], memo)
                """
            ).strip()
        )


def test_argname_typename_conflicts() -> None:
    node = parse(
        dedent(
            """
            from collections.abc import Generator

            def foo(x: kwargs, /, y: args, *args: x, baz: x, **kwargs: y) -> \
Generator[args, x, kwargs]:
                yield y
                return x
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from collections.abc import Generator

            def foo(x: kwargs, /, y: args, *args: x, baz: x, **kwargs: y) -> \
Generator[args, x, kwargs]:
                yield y
                return x
            """
        ).strip()
    )


def test_local_assignment_typename_conflicts() -> None:
    node = parse(
        dedent(
            """
            def foo() -> int:
                int = 6
                return int
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            def foo() -> int:
                int = 6
                return int
            """
        ).strip()
    )


def test_local_ann_assignment_typename_conflicts() -> None:
    node = parse(
        dedent(
            """
            from typing import Any

            def foo() -> int:
                int: Any = 6
                return int
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typing import Any

            def foo() -> int:
                int: Any = 6
                return int
            """
        ).strip()
    )


def test_local_named_expr_typename_conflicts() -> None:
    node = parse(
        dedent(
            """
            from typing import Any

            def foo() -> int:
                if (int := 6):
                    pass
                return int
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typing import Any

            def foo() -> int:
                if (int := 6):
                    pass
                return int
            """
        ).strip()
    )


def test_dont_leave_empty_ast_container_nodes() -> None:
    # Regression test for #352
    node = parse(
        dedent(
            """
            if True:

                class A:
                    ...

                def func():
                    ...

            def foo(x: str) -> None:
                pass
            """
        )
    )
    TypeguardTransformer(["foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            if True:
                pass

            def foo(x: str) -> None:
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, str)}, memo)
            """
        ).strip()
    )


def test_dont_leave_empty_ast_container_nodes_2() -> None:
    # Regression test for #352
    node = parse(
        dedent(
            """
            try:

                class A:
                    ...

                def func():
                    ...

            except:

                class A:
                    ...

                def func():
                    ...


            def foo(x: str) -> None:
                pass
            """
        )
    )
    TypeguardTransformer(["foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            try:
                pass
            except:
                pass

            def foo(x: str) -> None:
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, str)}, memo)
            """
        ).strip()
    )


class TestTypeShadowedByArgument:
    def test_typing_union(self) -> None:
        # Regression test for #394
        node = parse(
            dedent(
                """
                from __future__ import annotations
                from typing import Union

                class A:
                    ...

                def foo(A: Union[A, None]) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer(["foo"]).visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from __future__ import annotations
                from typing import Union

                def foo(A: Union[A, None]) -> None:
                    pass
                """
            ).strip()
        )

    def test_pep604_union(self) -> None:
        # Regression test for #395
        node = parse(
            dedent(
                """
                from __future__ import annotations

                class A:
                    ...

                def foo(A: A | None) -> None:
                    pass
                """
            )
        )
        TypeguardTransformer(["foo"]).visit(node)
        assert (
            unparse(node)
            == dedent(
                """
                from __future__ import annotations

                def foo(A: A | None) -> None:
                    pass
                """
            ).strip()
        )


def test_dont_parse_annotated_2nd_arg() -> None:
    # Regression test for #352
    node = parse(
        dedent(
            """
            from typing import Annotated

            def foo(x: Annotated[str, 'foo bar']) -> None:
                pass
            """
        )
    )
    TypeguardTransformer(["foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typing import Annotated

            def foo(x: Annotated[str, 'foo bar']) -> None:
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_argument_types_internal
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, Annotated[str, 'foo bar'])}, memo)
            """
        ).strip()
    )


def test_respect_docstring() -> None:
    # Regression test for #359
    node = parse(
        dedent(
            '''
            def foo() -> int:
                """This is a docstring."""
                return 1
            '''
        )
    )
    TypeguardTransformer(["foo"]).visit(node)
    assert (
        unparse(node)
        == dedent(
            '''
            def foo() -> int:
                """This is a docstring."""
                from typeguard import TypeCheckMemo
                from typeguard._functions import check_return_type_internal
                memo = TypeCheckMemo(globals(), locals())
                return check_return_type_internal('foo', 1, int, memo)
            '''
        ).strip()
    )


@pytest.mark.parametrize(
    "returns, return_check",
    [
        pytest.param("None", False, id="returns_none"),
        pytest.param("int", True, id="returns_int"),
    ],
)
def test_docstring_only_function(returns: str, return_check: bool) -> None:
    node = parse(
        dedent(
            f'''
            def foo(x: int) -> {returns}:
                """This is a docstring."""
            '''
        )
    )
    TypeguardTransformer().visit(node)
    fix_missing_locations(node)
    namespace: dict[str, Any] = {}
    exec(compile(node, "<string>", "exec"), namespace)  # noqa: S102

    assert namespace["foo"].__doc__ == "This is a docstring."
    with pytest.raises(TypeCheckError, match='argument "x"'):
        namespace["foo"]("a")

    if return_check:
        with pytest.raises(TypeCheckError, match="the return value"):
            namespace["foo"](1)
    else:
        assert namespace["foo"](1) is None


def test_respect_future_import() -> None:
    # Regression test for #385
    node = parse(
        dedent(
            '''
            """module docstring"""
            from __future__ import annotations

            def foo() -> int:
                return 1
            '''
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            '''
            """module docstring"""
            from __future__ import annotations
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_return_type_internal

            def foo() -> int:
                memo = TypeCheckMemo(globals(), locals())
                return check_return_type_internal('foo', 1, int, memo)
            '''
        ).strip()
    )


def test_literal() -> None:
    # Regression test for #399
    node = parse(
        dedent(
            """
            from typing import Literal

            def foo(x: Literal['a', 'b']) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal
            from typing import Literal

            def foo(x: Literal['a', 'b']) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, Literal['a', 'b'])}, memo)
            """
        ).strip()
    )


def test_literal_wildcard_import() -> None:
    # Regression test for #489
    node = parse(
        dedent(
            """
            from typing import *

            def foo(x: Literal['a', 'b']) -> None:
                pass
            """
        )
    )
    TypeguardTransformer().visit(node)
    assert (
        unparse(node)
        == dedent(
            """
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal
            from typing import *

            def foo(x: Literal['a', 'b']) -> None:
                memo = TypeCheckMemo(globals(), locals())
                check_argument_types_internal('foo', {'x': (x, Literal['a', 'b'])}, memo)
            """
        ).strip()
    )


SAMPLES = {
    "two_functions": """
        def foo(x: int) -> int:
            return x


        def bar(y: str) -> str | None:
            if y:
                return y
            pass


        foo(1)
        bar("a")
        bar("")
        """,
    "string_annotation": """
        def foo(x: "int | str") -> "int | str":
            if isinstance(x, int):
                y = x

            return x


        foo(1)
        """,
    "overloads": """
        from typing import overload


        @overload
        def foo(x: int) -> int: ...


        @overload
        def foo(x: str) -> str: ...


        def foo(x: "int | str") -> "int | str":
            return x


        foo(1)
        """,
    "unreachable_tail": """
        import decimal


        class K:
            def m(self, value: decimal.Decimal) -> decimal.Decimal:
                if value:
                    return value

                raise ValueError("never reached")


        K().m(decimal.Decimal(1))
        """,
}


@pytest.fixture(params=list(SAMPLES))
def sample(request: pytest.FixtureRequest) -> str:
    return dedent(SAMPLES[request.param])


def execute(source: str, filename: str, *, instrument: bool) -> None:
    tree = parse(source)
    if instrument:
        TypeguardTransformer().visit(tree)

    exec(compile(tree, filename, "exec"), {})  # noqa: S102


def measure(path: Path, source: str, *, instrument: bool) -> coverage.Coverage:
    path.write_text(source)
    cov = coverage.Coverage(
        data_file=None, branch=True, config_file=False, include=[str(path)]
    )
    cov.start()
    try:
        execute(source, str(path), instrument=instrument)
    finally:
        cov.stop()

    return cov


def measured_coverage(path: Path, source: str, *, instrument: bool) -> dict:
    cov = measure(path, source, instrument=instrument)
    report = path.with_suffix(".json")
    cov.json_report(outfile=str(report))
    (measured,) = json.loads(report.read_text())["files"].values()
    return measured


def test_instrumentation_reports_the_same_coverage(tmp_path: Path, sample: str) -> None:
    plain = measured_coverage(tmp_path / "plain.py", sample, instrument=False)
    instrumented = measured_coverage(
        tmp_path / "instrumented.py", sample, instrument=True
    )
    assert instrumented == plain


def test_instrumentation_keeps_every_line_and_arc(tmp_path: Path, sample: str) -> None:
    plain = measure(tmp_path / "plain.py", sample, instrument=False).get_data()
    instrumented = measure(
        tmp_path / "instrumented.py", sample, instrument=True
    ).get_data()
    (plain_file,) = plain.measured_files()
    (instrumented_file,) = instrumented.measured_files()

    assert set(instrumented.lines(instrumented_file)) == set(plain.lines(plain_file))
    assert set(plain.arcs(plain_file)) <= set(instrumented.arcs(instrumented_file))
