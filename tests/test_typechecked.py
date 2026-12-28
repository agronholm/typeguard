import asyncio
import linecache
import os
import subprocess
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path
from textwrap import dedent
from types import ModuleType
from typing import (
    Annotated,
    Any,
    AsyncGenerator,
    AsyncIterable,
    AsyncIterator,
    Dict,
    Generator,
    Iterable,
    Iterator,
    List,
    NoReturn,
)
from unittest.mock import Mock

import pytest

from typeguard import InstrumentationWarning, TypeCheckError, config, typechecked

if sys.version_info >= (3, 11):
    from typing import Never, Self
else:
    from typing_extensions import Never, Self


class TestCoroutineFunction:
    def test_success(self):
        @typechecked
        async def foo(a: int) -> str:
            return "test"

        assert asyncio.run(foo(1)) == "test"

    def test_bad_arg(self):
        @typechecked
        async def foo(a: int) -> str:
            return "test"

        with pytest.raises(
            TypeCheckError, match=r'argument "a" \(str\) is not an instance of int'
        ):
            asyncio.run(foo("foo"))

    def test_bad_return(self):
        @typechecked
        async def foo(a: int) -> str:
            return 1

        with pytest.raises(
            TypeCheckError, match=r"return value \(int\) is not an instance of str"
        ):
            asyncio.run(foo(1))

    def test_any_return(self):
        @typechecked
        async def foo() -> Any:
            return 1

        assert asyncio.run(foo()) == 1


class TestGenerator:
    def test_generator_bare(self):
        @typechecked
        def genfunc() -> Generator:
            val1 = yield 2
            val2 = yield 3
            val3 = yield 4
            return [val1, val2, val3]

        gen = genfunc()
        with pytest.raises(StopIteration) as exc:
            value = next(gen)
            while True:
                value = gen.send(str(value))
                assert isinstance(value, int)

        assert exc.value.value == ["2", "3", "4"]

    def test_generator_annotated(self):
        @typechecked
        def genfunc() -> Generator[int, str, List[str]]:
            val1 = yield 2
            val2 = yield 3
            val3 = yield 4
            return [val1, val2, val3]

        gen = genfunc()
        with pytest.raises(StopIteration) as exc:
            value = next(gen)
            while True:
                value = gen.send(str(value))
                assert isinstance(value, int)

        assert exc.value.value == ["2", "3", "4"]

    def test_generator_iterable_bare(self):
        @typechecked
        def genfunc() -> Iterable:
            yield 2
            yield 3
            yield 4

        values = list(genfunc())
        assert values == [2, 3, 4]

    def test_generator_iterable_annotated(self):
        @typechecked
        def genfunc() -> Iterable[int]:
            yield 2
            yield 3
            yield 4

        values = list(genfunc())
        assert values == [2, 3, 4]

    def test_generator_iterator_bare(self):
        @typechecked
        def genfunc() -> Iterator:
            yield 2
            yield 3
            yield 4

        values = list(genfunc())
        assert values == [2, 3, 4]

    def test_generator_iterator_annotated(self):
        @typechecked
        def genfunc() -> Iterator[int]:
            yield 2
            yield 3
            yield 4

        values = list(genfunc())
        assert values == [2, 3, 4]

    def test_bad_yield_as_generator(self):
        @typechecked
        def genfunc() -> Generator[int, str, None]:
            yield "foo"

        gen = genfunc()
        with pytest.raises(TypeCheckError) as exc:
            next(gen)

        exc.match(r"the yielded value \(str\) is not an instance of int")

    def test_bad_yield_as_iterable(self):
        @typechecked
        def genfunc() -> Iterable[int]:
            yield "foo"

        gen = genfunc()
        with pytest.raises(TypeCheckError) as exc:
            next(gen)

        exc.match(r"the yielded value \(str\) is not an instance of int")

    def test_bad_yield_as_iterator(self):
        @typechecked
        def genfunc() -> Iterator[int]:
            yield "foo"

        gen = genfunc()
        with pytest.raises(TypeCheckError) as exc:
            next(gen)

        exc.match(r"the yielded value \(str\) is not an instance of int")

    def test_generator_bad_send(self):
        @typechecked
        def genfunc() -> Generator[int, str, None]:
            yield 1
            yield 2

        gen = genfunc()
        next(gen)
        with pytest.raises(TypeCheckError) as exc:
            gen.send(2)

        exc.match(r"value sent to generator \(int\) is not an instance of str")

    def test_generator_bad_return(self):
        @typechecked
        def genfunc() -> Generator[int, str, str]:
            yield 1
            return 6

        gen = genfunc()
        next(gen)
        with pytest.raises(TypeCheckError) as exc:
            gen.send("foo")

        exc.match(r"return value \(int\) is not an instance of str")

    def test_return_generator(self):
        @typechecked
        def genfunc() -> Generator[int, None, None]:
            yield 1

        @typechecked
        def foo() -> Generator[int, None, None]:
            return genfunc()

        foo()

    def test_generator_quoted_annotation(self):
        @typechecked
        def genfunc() -> "Generator[int, None, None]":
            yield 2

        @typechecked
        def iterable_func() -> "Iterable[int]":
            yield 3

        @typechecked
        def iterator_func() -> "Iterator[int]":
            yield 4

        assert list(genfunc()) == [2]
        assert list(iterable_func()) == [3]
        assert list(iterator_func()) == [4]

    def test_bad_yield_quoted_annotation(self):
        @typechecked
        def genfunc() -> "Generator[int, str, None]":
            yield "foo"

        @typechecked
        def iterable_func() -> "Iterable[int]":
            yield "foo"

        @typechecked
        def iterator_func() -> "Iterator[int]":
            yield "foo"

        for func in (genfunc, iterable_func, iterator_func):
            with pytest.raises(TypeCheckError) as exc:
                next(func())

            exc.match(r"the yielded value \(str\) is not an instance of int")


class TestAsyncGenerator:
    def test_async_generator_bare(self):
        @typechecked
        async def genfunc() -> AsyncGenerator:
            values.append((yield 2))
            values.append((yield 3))
            values.append((yield 4))

        async def run_generator():
            gen = genfunc()
            value = await gen.asend(None)
            with pytest.raises(StopAsyncIteration):
                while True:
                    value = await gen.asend(str(value))
                    assert isinstance(value, int)

        values = []
        asyncio.run(run_generator())
        assert values == ["2", "3", "4"]

    def test_async_generator_annotated(self):
        @typechecked
        async def genfunc() -> AsyncGenerator[int, str]:
            values.append((yield 2))
            values.append((yield 3))
            values.append((yield 4))

        async def run_generator():
            gen = genfunc()
            value = await gen.asend(None)
            with pytest.raises(StopAsyncIteration):
                while True:
                    value = await gen.asend(str(value))
                    assert isinstance(value, int)

        values = []
        asyncio.run(run_generator())
        assert values == ["2", "3", "4"]

    def test_generator_iterable_bare(self):
        @typechecked
        async def genfunc() -> AsyncIterable:
            yield 2
            yield 3
            yield 4

        async def run_generator():
            return [value async for value in genfunc()]

        assert asyncio.run(run_generator()) == [2, 3, 4]

    def test_generator_iterable_annotated(self):
        @typechecked
        async def genfunc() -> AsyncIterable[int]:
            yield 2
            yield 3
            yield 4

        async def run_generator():
            return [value async for value in genfunc()]

        assert asyncio.run(run_generator()) == [2, 3, 4]

    def test_generator_iterator_bare(self):
        @typechecked
        async def genfunc() -> AsyncIterator:
            yield 2
            yield 3
            yield 4

        async def run_generator():
            return [value async for value in genfunc()]

        assert asyncio.run(run_generator()) == [2, 3, 4]

    def test_generator_iterator_annotated(self):
        @typechecked
        async def genfunc() -> AsyncIterator[int]:
            yield 2
            yield 3
            yield 4

        async def run_generator():
            return [value async for value in genfunc()]

        assert asyncio.run(run_generator()) == [2, 3, 4]

    def test_async_bad_yield_as_generator(self):
        @typechecked
        async def genfunc() -> AsyncGenerator[int, str]:
            yield "foo"

        gen = genfunc()
        with pytest.raises(TypeCheckError) as exc:
            next(gen.__anext__().__await__())

        exc.match(r"the yielded value \(str\) is not an instance of int")

    def test_async_bad_yield_as_iterable(self):
        @typechecked
        async def genfunc() -> AsyncIterable[int]:
            yield "foo"

        gen = genfunc()
        with pytest.raises(TypeCheckError) as exc:
            next(gen.__anext__().__await__())

        exc.match(r"the yielded value \(str\) is not an instance of int")

    def test_async_bad_yield_as_iterator(self):
        @typechecked
        async def genfunc() -> AsyncIterator[int]:
            yield "foo"

        gen = genfunc()
        with pytest.raises(TypeCheckError) as exc:
            next(gen.__anext__().__await__())

        exc.match(r"the yielded value \(str\) is not an instance of int")

    def test_async_generator_bad_send(self):
        @typechecked
        async def genfunc() -> AsyncGenerator[int, str]:
            yield 1
            yield 2

        gen = genfunc()
        pytest.raises(StopIteration, next, gen.__anext__().__await__())
        with pytest.raises(TypeCheckError) as exc:
            next(gen.asend(2).__await__())

        exc.match(r"the value sent to generator \(int\) is not an instance of str")

    def test_return_async_generator(self):
        @typechecked
        async def genfunc() -> AsyncGenerator[int, None]:
            yield 1

        @typechecked
        def foo() -> AsyncGenerator[int, None]:
            return genfunc()

        foo()

    def test_async_generator_iterate(self):
        @typechecked
        async def asyncgenfunc() -> AsyncGenerator[int, None]:
            yield 1

        asyncgen = asyncgenfunc()
        aiterator = asyncgen.__aiter__()
        exc = pytest.raises(StopIteration, aiterator.__anext__().send, None)
        assert exc.value.value == 1

    def test_async_bad_yield_quoted_annotation(self):
        @typechecked
        async def genfunc() -> "AsyncGenerator[int, None]":
            yield "foo"

        @typechecked
        async def iterable_func() -> "AsyncIterable[int]":
            yield "foo"

        @typechecked
        async def iterator_func() -> "AsyncIterator[int]":
            yield "foo"

        for func in (genfunc, iterable_func, iterator_func):
            with pytest.raises(TypeCheckError) as exc:
                next(func().__anext__().__await__())

            exc.match(r"the yielded value \(str\) is not an instance of int")


def test_unresolvable_quoted_return_annotation_location():
    # An error evaluating a quoted return annotation of an ordinary function must
    # point at the annotation's own line, not at line 1
    expected_lineno = sys._getframe().f_lineno + 3

    @typechecked
    def func() -> "Undefined":  # noqa: F821
        return 1

    with pytest.raises(NameError) as exc:
        func()

    assert traceback.extract_tb(exc.value.__traceback__)[-1].lineno == expected_lineno


class TestSelf:
    def test_return_valid(self):
        class Foo:
            @typechecked
            def method(self) -> Self:
                return self

        Foo().method()

    def test_return_invalid(self):
        class Foo:
            @typechecked
            def method(self) -> Self:
                return 1

        foo = Foo()
        pytest.raises(TypeCheckError, foo.method).match(
            rf"the return value \(int\) is not an instance of the self type "
            rf"\({__name__}\.{self.__class__.__name__}\.test_return_invalid\."
            rf"<locals>\.Foo\)"
        )

    def test_classmethod_return_valid(self):
        class Foo:
            @classmethod
            @typechecked
            def method(cls) -> Self:
                return Foo()

        Foo.method()

    def test_classmethod_return_invalid(self):
        class Foo:
            @classmethod
            @typechecked
            def method(cls) -> Self:
                return 1

        pytest.raises(TypeCheckError, Foo.method).match(
            rf"the return value \(int\) is not an instance of the self type "
            rf"\({__name__}\.{self.__class__.__name__}\."
            rf"test_classmethod_return_invalid\.<locals>\.Foo\)"
        )

    def test_arg_valid(self):
        class Foo:
            @typechecked
            def method(self, another: Self) -> None:
                pass

        foo = Foo()
        foo2 = Foo()
        foo.method(foo2)

    def test_arg_invalid(self):
        class Foo:
            @typechecked
            def method(self, another: Self) -> None:
                pass

        foo = Foo()
        pytest.raises(TypeCheckError, foo.method, 1).match(
            rf'argument "another" \(int\) is not an instance of the self type '
            rf"\({__name__}\.{self.__class__.__name__}\.test_arg_invalid\."
            rf"<locals>\.Foo\)"
        )

    def test_classmethod_arg_valid(self):
        class Foo:
            @classmethod
            @typechecked
            def method(cls, another: Self) -> None:
                pass

        foo = Foo()
        Foo.method(foo)

    def test_classmethod_arg_invalid(self):
        class Foo:
            @classmethod
            @typechecked
            def method(cls, another: Self) -> None:
                pass

        foo = Foo()
        pytest.raises(TypeCheckError, foo.method, 1).match(
            rf'argument "another" \(int\) is not an instance of the self type '
            rf"\({__name__}\.{self.__class__.__name__}\."
            rf"test_classmethod_arg_invalid\.<locals>\.Foo\)"
        )

    def test_self_type_valid(self):
        class Foo:
            @typechecked
            def method(cls, subclass: type[Self]) -> None:
                pass

        class Bar(Foo):
            pass

        Foo().method(Bar)

    def test_self_type_invalid(self):
        class Foo:
            @typechecked
            def method(cls, subclass: type[Self]) -> None:
                pass

        pytest.raises(TypeCheckError, Foo().method, int).match(
            rf'argument "subclass" \(class int\) is not a subclass of the self type '
            rf"\({__name__}\.{self.__class__.__name__}\."
            rf"test_self_type_invalid\.<locals>\.Foo\)"
        )


class TestMock:
    def test_mock_argument(self):
        @typechecked
        def foo(x: int) -> None:
            pass

        foo(Mock())

    def test_return_mock(self):
        @typechecked
        def foo() -> int:
            return Mock()

        foo()


def test_decorator_before_classmethod():
    class Foo:
        @typechecked
        @classmethod
        def method(cls, x: int) -> None:
            pass

    pytest.raises(TypeCheckError, Foo().method, "bar").match(
        r'argument "x" \(str\) is not an instance of int'
    )


def test_classmethod():
    @typechecked
    class Foo:
        @classmethod
        def method(cls, x: int) -> None:
            pass

    pytest.raises(TypeCheckError, Foo().method, "bar").match(
        r'argument "x" \(str\) is not an instance of int'
    )


def test_decorator_before_staticmethod():
    class Foo:
        @typechecked
        @staticmethod
        def method(x: int) -> None:
            pass

    pytest.raises(TypeCheckError, Foo().method, "bar").match(
        r'argument "x" \(str\) is not an instance of int'
    )


def test_staticmethod():
    @typechecked
    class Foo:
        @staticmethod
        def method(x: int) -> None:
            pass

    pytest.raises(TypeCheckError, Foo().method, "bar").match(
        r'argument "x" \(str\) is not an instance of int'
    )


def test_retain_dunder_attributes():
    @typechecked
    def foo(x: int, y: str = "foo") -> None:
        """This is a docstring."""

    assert foo.__module__ == __name__
    assert foo.__name__ == "foo"
    assert foo.__qualname__ == "test_retain_dunder_attributes.<locals>.foo"
    assert foo.__doc__ == "This is a docstring."
    assert foo.__defaults__ == ("foo",)


def test_debug_instrumentation(monkeypatch, capsys):
    monkeypatch.setattr("typeguard.config.debug_instrumentation", True)

    @typechecked
    def foo(a: str) -> int:
        return 6

    err = capsys.readouterr().err
    assert err == dedent(
        """\
        Source code of test_debug_instrumentation.<locals>.foo() after instrumentation:
        ----------------------------------------------
        def foo(a: str) -> int:
            from typeguard import TypeCheckMemo
            from typeguard._functions import check_argument_types_internal, \
check_return_type_internal
            memo = TypeCheckMemo(globals(), locals())
            check_argument_types_internal('test_debug_instrumentation.<locals>.foo', \
{'a': (a, str)}, memo)
            return check_return_type_internal('test_debug_instrumentation.<locals>.foo', \
6, int, memo)
        ----------------------------------------------
        """
    )


def test_keyword_argument_default():
    # Regression test for #305
    @typechecked
    def foo(*args, x: "int | None" = None):
        pass

    foo()


def test_return_type_annotation_refers_to_nonlocal():
    class Internal:
        pass

    @typechecked
    def foo() -> Internal:
        return Internal()

    assert isinstance(foo(), Internal)


def test_falsy_nonlocal_annotation():
    # A nonlocal referenced only in an annotation must be captured by value even
    # when it is falsy; otherwise it is replaced by an unresolved ForwardRef and
    # the generated checks are silently skipped.
    class FalsyMeta(type):
        def __bool__(cls) -> bool:
            return False

    class Internal(metaclass=FalsyMeta):
        pass

    @typechecked
    def foo(x: Internal) -> Internal:
        return x

    with pytest.raises(TypeCheckError, match='argument "x"'):
        foo(123)

    assert isinstance(foo(Internal()), Internal)


def test_existing_method_decorator():
    @typechecked
    class Foo:
        @contextmanager
        def method(self, x: int) -> None:
            yield x + 1

    with Foo().method(6) as value:
        assert value == 7


@pytest.mark.parametrize(
    "flags, envs, expected_return_code",
    [
        pytest.param([], {}, 1, id="debug"),
        pytest.param([], {"TYPEGUARD_DISABLE": "1"}, 0, id="TYPEGUARD_DISABLE"),
        pytest.param(["-O"], {}, 0, id="O"),
        pytest.param(
            ["-O"], {"TYPEGUARD_DISABLE": "1"}, 0, id="TYPEGUARD_DISABLE and -O"
        ),
        pytest.param(["-OO"], {}, 0, id="OO"),
    ],
)
def test_typechecked_disabled_in_optimized_mode(
    tmp_path: Path, flags: List[str], envs: dict[str, str], expected_return_code: int
):
    code = dedent(
        """
        from typeguard import typechecked

        @typechecked
        def foo(x: int) -> None:
            pass

        foo("a")
        """
    )
    script_path = tmp_path / "code.py"
    script_path.write_text(code)
    process = subprocess.run(
        [sys.executable, *flags, str(script_path)],
        env={**os.environ, **envs},
        capture_output=True,
        check=False,
    )
    assert process.returncode == expected_return_code
    if process.returncode == 1:
        assert process.stderr.strip().endswith(
            b'typeguard.TypeCheckError: argument "x" (str) is not an instance of int'
        )


def test_reference_imported_name_from_method() -> None:
    # Regression test for #362
    @typechecked
    class A:
        def foo(self) -> Dict[str, Any]:
            return {}

    A().foo()


def test_getter_setter():
    """Regression test for #355."""

    @typechecked
    class Foo:
        def __init__(self, x: int):
            self._x = x

        @property
        def x(self) -> int:
            return self._x

        @x.setter
        def x(self, value: int) -> None:
            self._x = value

    f = Foo(1)
    f.x = 2
    assert f.x == 2
    with pytest.raises(TypeCheckError):
        f.x = "foo"


def test_duplicate_method():
    class Foo:
        def x(self) -> str:
            return "first"

        @typechecked()
        def x(self, value: int) -> str:  # noqa: F811
            return "second"

    assert Foo().x(1) == "second"
    with pytest.raises(TypeCheckError):
        Foo().x("wrong")


def test_duplicate_function():
    @typechecked
    def foo() -> list[int]:
        return [x for x in range(5)]

    foo1 = foo

    @typechecked
    def foo() -> list[int]:
        return [x for x in range(5, 10)]

    assert foo1() == [0, 1, 2, 3, 4]
    assert foo() == [5, 6, 7, 8, 9]


class TestAssignmentExpression:
    def test_non_iterable_value(self):
        @typechecked
        def foo() -> int:
            x: int = 0
            if (x := 5) > 0:
                pass

            return x

        assert foo() == 5

    def test_value_is_not_consumed(self):
        @typechecked
        def foo() -> str:
            x: str = "init"
            if x := "abc":
                pass

            return x

        assert foo() == "abc"

    def test_annotated_argument(self):
        @typechecked
        def foo(x: str) -> str:
            if x := "abc":
                pass

            return x

        assert foo("init") == "abc"

    def test_iterator_value_is_not_consumed(self):
        @typechecked
        def foo() -> Iterator[int]:
            x: Iterator[int] = iter([])
            if x := iter([1, 2, 3]):
                pass

            return x

        assert list(foo()) == [1, 2, 3]

    def test_bad_value_still_raises(self):
        @typechecked
        def foo() -> None:
            x: int = 0
            if (x := "not an int") is not None:  # noqa: F841
                pass

        with pytest.raises(
            TypeCheckError,
            match=r"value assigned to x \(str\) is not an instance of int",
        ):
            foo()


def test_annotated_any():
    @typechecked
    def foo(x: Annotated[Any, "meta"]) -> Annotated[Any, "meta"]:
        return x

    assert foo(123) == 123
    assert foo("abc") == "abc"


class TestNestedNever:
    def test_nested_never_typechecked_functions(self):
        @typechecked
        def take_list(x: list[Never]) -> None:
            pass

        @typechecked
        def take_union(x: Never | int) -> int:  # noqa: RUF020
            return x  # type: ignore[return-value]

        take_list([])
        assert take_union(5) == 5

        with pytest.raises(TypeCheckError, match=r"is not compatible with"):
            take_list([1])  # type: ignore[list-item]

        with pytest.raises(
            TypeCheckError, match=r"did not match any element in the union"
        ):
            take_union("bad")  # type: ignore[arg-type]

    def test_bare_never_fail_callback_invoked_once(self, monkeypatch):
        recorded: list[TypeCheckError] = []

        @typechecked
        def bad(x: NoReturn) -> Never:
            return x

        monkeypatch.setattr(
            config, "typecheck_fail_callback", lambda exc, memo: recorded.append(exc)
        )
        assert bad(42) == 42  # type: ignore[arg-type]
        assert len(recorded) == 2
        assert "never to be called" in str(recorded[0])
        assert "never to return" in str(recorded[1])


def test_typechecked_linecache_without_module_file(monkeypatch):
    # Regression test for #521 (Colab / IPython cells in __main__ without __file__)
    source = dedent(
        """\
        from typeguard import typechecked

        @typechecked
        def greet(name: str) -> str:
            return f"Hello, {name}"

        @typechecked
        class Greeter:
            def greet(self, name: str) -> str:
                return f"Hi, {name}"
        """
    )
    filename = "<ipython-input-1-e7fbb6fa91a6>"
    main_mod = ModuleType("__main__")
    monkeypatch.setitem(sys.modules, "__main__", main_mod)
    monkeypatch.setitem(
        linecache.cache,
        filename,
        (len(source), None, source.splitlines(keepends=True), filename),
    )

    exec(compile(source, filename, "exec"), main_mod.__dict__)  # noqa: S102

    assert main_mod.greet("world") == "Hello, world"
    with pytest.raises(
        TypeCheckError, match=r'argument "name" \(int\) is not an instance of str'
    ):
        main_mod.greet(123)

    greeter = main_mod.Greeter()
    assert greeter.greet("world") == "Hi, world"
    with pytest.raises(
        TypeCheckError, match=r'argument "name" \(int\) is not an instance of str'
    ):
        greeter.greet(123)


def test_typechecked_file_backed_without_module_file(monkeypatch, tmp_path):
    # Modern IPython / Jupyter cells write temp files while __main__ lacks __file__
    source = dedent(
        """\
        from typeguard import typechecked

        @typechecked
        def greet(name: str) -> str:
            return f"Hello, {name}"
        """
    )
    cell_file = tmp_path / "ipykernel_cell.py"
    cell_file.write_text(source, encoding="utf-8")
    filename = str(cell_file)
    main_mod = ModuleType("__main__")
    monkeypatch.setitem(sys.modules, "__main__", main_mod)

    try:
        exec(compile(source, filename, "exec"), main_mod.__dict__)  # noqa: S102
    finally:
        linecache.cache.pop(filename, None)

    assert main_mod.greet("world") == "Hello, world"
    with pytest.raises(
        TypeCheckError, match=r'argument "name" \(int\) is not an instance of str'
    ):
        main_mod.greet(123)


def test_typechecked_missing_source_warns(monkeypatch):
    source = dedent(
        """\
        from typeguard import typechecked

        @typechecked
        def greet(name: str) -> str:
            return f"Hello, {name}"
        """
    )
    main_mod = ModuleType("__main__")
    monkeypatch.setitem(sys.modules, "__main__", main_mod)

    with pytest.warns(InstrumentationWarning, match="cannot retrieve source code"):
        exec(compile(source, "<unavailable>", "exec"), main_mod.__dict__)  # noqa: S102

    assert main_mod.greet(123) == "Hello, 123"
