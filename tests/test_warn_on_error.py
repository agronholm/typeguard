from typing import List

import pytest

from typeguard import (
    TypeCheckError,
    TypeCheckWarning,
    check_type,
    config,
    suppress_type_checks,
    typechecked,
    warn_on_error,
)


def test_check_type(recwarn):
    with pytest.warns(TypeCheckWarning) as warning:
        check_type(1, str, typecheck_fail_callback=warn_on_error)

    assert len(warning.list) == 1
    assert warning.list[0].filename == __file__
    assert warning.list[0].lineno == test_check_type.__code__.co_firstlineno + 2


def test_typechecked(monkeypatch, recwarn):
    @typechecked
    def foo() -> List[int]:
        return ["aa"]  # type: ignore[list-item]

    monkeypatch.setattr(config, "typecheck_fail_callback", warn_on_error)
    with pytest.warns(TypeCheckWarning) as warning:
        foo()

    assert len(warning.list) == 1
    assert warning.list[0].filename == __file__
    assert warning.list[0].lineno == test_typechecked.__code__.co_firstlineno + 3


@pytest.mark.parametrize("fallback", [None, 0, False, "", object()])
def test_explicit_callback_result(fallback):
    errors = []

    def recover(exc, memo):
        errors.append(str(exc))
        return fallback

    value = object()
    assert check_type(value, int, typecheck_fail_callback=recover) is value
    assert (
        check_type(
            value,
            int,
            typecheck_fail_callback=recover,
            return_callback_result=True,
            argname="amount",
        )
        is fallback
    )
    assert len(errors) == 2
    assert "amount" in errors[1]


def test_callback_result_only_on_failure():
    def recover(exc, memo):
        raise RuntimeError("callback invoked")

    kwargs = {"typecheck_fail_callback": recover, "return_callback_result": True}
    assert check_type(5, int, **kwargs) == 5
    with suppress_type_checks():
        assert check_type("bad", int, **kwargs) == "bad"
    with pytest.raises(RuntimeError, match="callback invoked"):
        check_type("bad", int, **kwargs)
    with pytest.raises(TypeCheckError):
        check_type("bad", int, return_callback_result=True)


def test_instrumented_callback_result_still_ignored(monkeypatch):
    monkeypatch.setattr(config, "typecheck_fail_callback", lambda exc, memo: "other")

    @typechecked
    def function(value: int) -> int:
        return value

    assert function("bad") == "bad"
