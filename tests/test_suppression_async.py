import asyncio
import inspect
from contextvars import Context

import pytest

from typeguard import TypeCheckError, _suppression, check_type, suppress_type_checks


def suppression_level() -> int:
    return _suppression.type_checks_suppressed.get()


def test_nested_suppression_respects_isolated_contexts():
    with suppress_type_checks():
        with suppress_type_checks():
            check_type(1, str)
            with pytest.raises(TypeCheckError):
                Context().run(check_type, 1, str)

        check_type(1, str)

    with pytest.raises(TypeCheckError):
        check_type(1, str)


def test_asyncio_task_inherits_context_at_creation():
    async def run():
        release = asyncio.Event()

        async def child():
            await release.wait()
            return check_type(1, str)

        with suppress_type_checks():
            task = asyncio.create_task(child())

        release.set()
        assert await task == 1
        with pytest.raises(TypeCheckError):
            check_type(1, str)

    asyncio.run(run())


# Coroutine bodies


def test_decorator_coroutine_body_suppresses():
    @suppress_type_checks
    async def foo() -> None:
        check_type(1, str)

    before = suppression_level()
    asyncio.run(foo())
    assert suppression_level() == before


def test_decorator_coroutine_counter_restored_on_exception():
    @suppress_type_checks
    async def foo() -> None:
        check_type(1, str)
        raise RuntimeError("boom")

    before = suppression_level()
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(foo())
    assert suppression_level() == before


def test_decorator_coroutine_counter_restored_on_cancellation():
    started = asyncio.Event()

    @suppress_type_checks
    async def foo() -> None:
        started.set()
        check_type(1, str)
        await asyncio.Event().wait()  # cancelled here

    async def run() -> None:
        task = asyncio.create_task(foo())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    before = suppression_level()
    asyncio.run(run())
    assert suppression_level() == before


def test_decorator_coroutine_suppression_ends_after_completion():
    @suppress_type_checks
    async def foo() -> None:
        check_type(1, str)

    asyncio.run(foo())
    pytest.raises(TypeCheckError, check_type, 1, str)


def test_coroutine_suppression_does_not_leak_to_unrelated_task():
    entered = asyncio.Event()
    release = asyncio.Event()

    @suppress_type_checks
    async def decorated() -> None:
        check_type(1, str)  # suppressed inside the decorated coroutine
        entered.set()
        await release.wait()

    async def unrelated() -> None:
        await entered.wait()
        # Suppression in `decorated` is local to its task, not global.
        with pytest.raises(TypeCheckError):
            check_type(1, str)

    async def run() -> None:
        task_a = asyncio.create_task(decorated())
        task_b = asyncio.create_task(unrelated())
        await entered.wait()
        release.set()
        await task_a
        await task_b

    asyncio.run(run())


# Generator bodies


def test_decorator_generator_body_suppresses():
    @suppress_type_checks
    def foo():
        check_type(1, str)
        yield "a"
        check_type(1, str)
        yield "b"

    before = suppression_level()
    assert list(foo()) == ["a", "b"]
    assert suppression_level() == before


def test_decorator_generator_counter_restored_on_exception():
    @suppress_type_checks
    def foo():
        check_type(1, str)
        yield "a"
        raise RuntimeError("boom")

    before = suppression_level()
    gen = foo()
    assert next(gen) == "a"
    with pytest.raises(RuntimeError, match="boom"):
        next(gen)
    assert suppression_level() == before


def test_decorator_generator_counter_restored_on_close():
    @suppress_type_checks
    def foo():
        check_type(1, str)
        yield "a"
        check_type(1, str)
        yield "b"

    before = suppression_level()
    gen = foo()
    assert next(gen) == "a"
    # Suppression is scoped to each step, so it is inactive while suspended.
    assert suppression_level() == before
    gen.close()
    assert suppression_level() == before


def test_decorator_generator_suppression_ends_after_iteration():
    @suppress_type_checks
    def foo():
        check_type(1, str)
        yield "a"

    list(foo())
    pytest.raises(TypeCheckError, check_type, 1, str)


def test_decorator_generator_preserves_stop_iteration_value():
    @suppress_type_checks
    def foo():
        yield "a"
        return 42

    gen = foo()
    assert next(gen) == "a"
    with pytest.raises(StopIteration) as exc_info:
        next(gen)
    assert exc_info.value.value == 42


def test_caller_check_not_suppressed_while_generator_is_suspended():
    @suppress_type_checks
    def foo():
        check_type(1, str)  # suppressed inside the generator body
        yield "a"
        check_type(1, str)

    gen = foo()
    assert next(gen) == "a"
    # The generator is suspended at `yield "a"`; its suppression must not
    # remain active in the caller's context.
    with pytest.raises(TypeCheckError):
        check_type(1, str)
    assert list(gen) == []
    pytest.raises(TypeCheckError, check_type, 1, str)


# Async generator bodies


def test_decorator_async_generator_body_suppresses():
    @suppress_type_checks
    async def foo():
        check_type(1, str)
        yield "a"
        check_type(1, str)
        yield "b"

    async def run() -> None:
        assert [item async for item in foo()] == ["a", "b"]

    before = suppression_level()
    asyncio.run(run())
    assert suppression_level() == before
    pytest.raises(TypeCheckError, check_type, 1, str)


def test_decorator_async_generator_preserves_asend_and_athrow():
    error = ValueError("injected")

    @suppress_type_checks
    async def foo():
        sent = yield "initial"
        check_type(1, str)
        try:
            yield sent
        except ValueError as exc:
            assert exc is error
            check_type(1, str)
            yield "caught"

    async def run():
        gen = foo()
        assert await anext(gen) == "initial"
        assert await gen.asend("sent") == "sent"
        with pytest.raises(TypeCheckError):
            check_type(1, str)
        assert await gen.athrow(error) == "caught"
        with pytest.raises(StopAsyncIteration):
            await anext(gen)

    asyncio.run(run())


def test_decorator_async_generator_cleanup_suppressed():
    finalized = []

    @suppress_type_checks
    async def foo():
        try:
            yield "initial"
        finally:
            check_type(1, str)
            finalized.append(True)

    async def run():
        gen = foo()
        before = suppression_level()
        assert await anext(gen) == "initial"
        assert suppression_level() == before
        await gen.aclose()
        assert suppression_level() == before
        assert finalized == [True]
        with pytest.raises(TypeCheckError):
            check_type(1, str)

    asyncio.run(run())


def test_decorator_async_generator_cancellation_restores_context():
    entered = asyncio.Event()
    finalized = []

    @suppress_type_checks
    async def foo():
        try:
            entered.set()
            await asyncio.Event().wait()
            yield "unreachable"
        finally:
            check_type(1, str)
            finalized.append(True)

    async def run():
        gen = foo()
        before = suppression_level()
        task = asyncio.ensure_future(anext(gen))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert finalized == [True]
        assert suppression_level() == before
        with pytest.raises(TypeCheckError):
            check_type(1, str)

    asyncio.run(run())


# Function kind is preserved


def test_decorator_preserves_coroutine_and_generator_kind():
    async def coro() -> None:
        check_type(1, str)

    def gen():
        check_type(1, str)
        yield 1

    async def agen():
        check_type(1, str)
        yield 1

    assert inspect.iscoroutinefunction(suppress_type_checks(coro))
    assert inspect.isgeneratorfunction(suppress_type_checks(gen))
    assert inspect.isasyncgenfunction(suppress_type_checks(agen))
