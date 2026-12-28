import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Annotated, Any, ForwardRef

import pytest
from pytest import raises

from typeguard import (
    ForwardRefPolicy,
    TypeCheckError,
    TypeCheckMemo,
    TypeHintWarning,
    check_argument_types,
    check_return_type,
    config,
    typechecked,
)


@pytest.fixture(scope="module")
def deferredmanual() -> ModuleType:
    # Import a real module that uses ``from __future__ import annotations`` (PEP 563)
    this_dir = str(Path(__file__).parent)
    sys.path.insert(0, this_dir)
    try:
        return import_module("deferredmanual")
    finally:
        sys.path.remove(this_dir)


class TestCheckArgumentTypes:
    def test_success(self) -> None:
        def foo(x: int, /, y: str, *args: bool, z: bytes, **kwargs: int) -> None:
            check_argument_types()

        foo(1, "foo", True, False, z=b"foo", xyz=657, zzz=111)

    @pytest.mark.parametrize(
        "args, kwargs, pattern",
        [
            pytest.param(
                ("bar", "foo"),
                {"z": b"foo"},
                r'argument "x" \(str\) is not an instance of int',
                id="posonlyarg",
            ),
            pytest.param(
                (1, 1),
                {"z": b"foo"},
                r'argument "y" \(int\) is not an instance of str',
                id="posarg",
            ),
            pytest.param(
                (1, "foo"),
                {"z": "foo"},
                r'argument "z" \(str\) is not bytes-like',
                id="kwonlyarg",
            ),
            pytest.param(
                (1, "foo", 2),
                {"z": b"foo"},
                r'item 0 of argument "args" \(tuple\) is not an instance of bool',
                id="vararg",
            ),
            pytest.param(
                (1, "foo"),
                {"z": b"foo", "xyz": b"foo"},
                r"value of key 'xyz' of argument \"kwargs\" \(dict\) is not an instance of int",
                id="varkwarg",
            ),
        ],
    )
    def test_failure(
        self, args: tuple[Any], kwargs: dict[str, Any], pattern: str
    ) -> None:
        def foo(x: int, /, y: str, *args: bool, z: bytes, **kwargs: int) -> None:
            check_argument_types()

        with raises(TypeCheckError, match=pattern):
            foo(*args, **kwargs)

    def test_forward_reference_evaluated_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = 0

        def factory() -> type[int]:
            nonlocal calls
            calls += 1
            return int

        monkeypatch.setitem(globals(), "factory", factory)

        def foo(x: Any) -> None:
            check_argument_types()

        foo.__annotations__["x"] = ForwardRef("factory()")
        foo(123)
        assert calls == 1

        with raises(TypeCheckError, match="is not an instance of int"):
            foo("bad")

        assert calls == 2

    @pytest.mark.skipif(sys.version_info < (3, 14), reason="ForwardRef.evaluate()")
    def test_cyclic_forward_reference_evaluated_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = 0

        def factory() -> Any:
            nonlocal calls
            calls += 1
            return Annotated[ForwardRef("factory()"), "meta"]

        monkeypatch.setitem(globals(), "factory", factory)

        def foo(x: Any) -> None:
            check_argument_types()

        foo.__annotations__["x"] = ForwardRef("factory()")
        foo(123)
        assert calls == 1

    @pytest.mark.parametrize("policy", list(ForwardRefPolicy))
    def test_unresolved_forward_reference_evaluated_once(
        self, monkeypatch: pytest.MonkeyPatch, policy: ForwardRefPolicy
    ) -> None:
        calls = 0

        def factory() -> Any:
            nonlocal calls
            calls += 1
            raise NameError("missing type")

        monkeypatch.setitem(globals(), "factory", factory)
        monkeypatch.setattr(config, "forward_ref_policy", policy)

        def foo(x: Any) -> None:
            check_argument_types()

        foo.__annotations__["x"] = ForwardRef("factory()")
        if policy is ForwardRefPolicy.ERROR:
            with raises(NameError, match="missing type"):
                foo(123)
        elif policy is ForwardRefPolicy.WARN:
            with pytest.warns(
                TypeHintWarning, match="Cannot resolve forward reference"
            ):
                foo(123)
        else:
            foo(123)

        assert calls == 1

    def test_future_annotations_success(self, deferredmanual: ModuleType) -> None:
        deferredmanual.foo(1, "foo", True, False, z=b"foo", xyz=657, zzz=111)

    @pytest.mark.parametrize(
        "args, kwargs, pattern",
        [
            pytest.param(
                ("bar", "foo"),
                {"z": b"foo"},
                r'argument "x" \(str\) is not an instance of int',
                id="posonlyarg",
            ),
            pytest.param(
                (1, "foo", 2),
                {"z": b"foo"},
                r'item 0 of argument "args" \(tuple\) is not an instance of bool',
                id="vararg",
            ),
            pytest.param(
                (1, "foo"),
                {"z": b"foo", "xyz": b"foo"},
                r"value of key 'xyz' of argument \"kwargs\" \(dict\) is not an instance of int",
                id="varkwarg",
            ),
        ],
    )
    def test_future_annotations_failure(
        self,
        deferredmanual: ModuleType,
        args: tuple[Any],
        kwargs: dict[str, Any],
        pattern: str,
    ) -> None:
        # The same checks must apply when the calling module uses
        # ``from __future__ import annotations`` and the annotations are thus
        # plain strings
        with raises(TypeCheckError, match=pattern):
            deferredmanual.foo(*args, **kwargs)

    @pytest.mark.parametrize(
        "func_name",
        ["never_called_noreturn", "never_called_never"],
    )
    def test_future_annotations_never(
        self,
        deferredmanual: ModuleType,
        func_name: str,
    ) -> None:
        func = getattr(deferredmanual, func_name)
        pattern = f"{func_name}\\(\\) was declared never to be called but it was"
        with raises(TypeCheckError, match=pattern):
            func(1)

    def test_future_annotations_param_shadows_type_name(
        self,
        deferredmanual: ModuleType,
    ) -> None:
        from datetime import date

        deferredmanual.date_fn(date(2026, 1, 1))
        pattern = r'argument "date" \(str\) is not an instance of datetime\.date'
        with raises(TypeCheckError, match=pattern):
            deferredmanual.date_fn("bad")


class TestCheckReturnType:
    def test_success(self) -> None:
        def foo() -> int:
            return check_return_type(0)

        foo()

    def test_no_return_annotation(self) -> None:
        def foo():
            return check_return_type(0)

        assert foo() == 0

    def test_none_return_annotation(self) -> None:
        def foo() -> None:
            return check_return_type(0)

        with raises(
            TypeCheckError,
            match=r"the return value \(int\) is not an instance of NoneType",
        ):
            foo()

    def test_failure(self) -> None:
        def foo() -> int:
            return check_return_type("foo")

        with raises(
            TypeCheckError, match=r"the return value \(str\) is not an instance of int"
        ):
            foo()


class TestTypeCheckMemo:
    def test_locals_without_injected_names_are_kept(self) -> None:
        # Uninstrumented callers retain their original locals mapping.
        locals_dict = {f"var{i}": i for i in range(400)}
        memo = TypeCheckMemo(locals_dict, locals_dict)
        assert memo.locals == locals_dict
        assert memo.locals is locals_dict

    def test_injected_names_are_dropped(self) -> None:
        # The injected names (and their underscore-suffixed aliases) must
        # not shadow the function's own globals when forward references are
        # resolved against these locals.
        locals_dict = {
            "x": 1,
            "TypeCheckMemo": TypeCheckMemo,
            "TypeCheckMemo_": TypeCheckMemo,
            "check_argument_types_internal": check_argument_types,
        }
        memo = TypeCheckMemo(locals_dict, locals_dict)
        assert memo.locals == {"x": 1}
        assert locals_dict["TypeCheckMemo"] is TypeCheckMemo

    def test_user_typeguard_objects_are_kept(self) -> None:
        # Only the injected names are dropped: a user-owned typeguard object
        # under its own name stays in the snapshot (it resolves to the same
        # object either way, and keeping it matches Python scoping).
        locals_dict = {"typechecked": typechecked, "x": 1}
        memo = TypeCheckMemo(locals_dict, locals_dict)
        assert memo.locals == locals_dict


def test_memo_leaves_user_bindings_untouched() -> None:
    class Proxy:
        def __getattribute__(self, attr: str) -> Any:
            if attr == "__module__":
                raise RuntimeError("unexpected module lookup")
            return super().__getattribute__(attr)

    obj = Proxy()
    bindings = {
        "TypeCheckMemo": TypeCheckMemo,
        "x": obj,
        "TypeCheckMemo_": obj,
        "alias": typechecked,
    }
    memo = TypeCheckMemo({}, bindings)
    assert memo.locals == {"x": obj, "TypeCheckMemo_": obj, "alias": typechecked}
