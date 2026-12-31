import asyncio
import importlib
import sys
import warnings
from importlib import import_module
from importlib.util import cache_from_source
from pathlib import Path

import pytest
from pytest import FixtureRequest

from typeguard import (
    TypeCheckError,
    check_type,
    install_import_hook,
    suppress_type_checks,
)
from typeguard._importhook import OPTIMIZATION

pytestmark = pytest.mark.filterwarnings("error:no type annotations present")
this_dir = Path(__file__).parent
dummy_module_path = this_dir / "dummymodule.py"
instrumented_cached_module_path = Path(
    cache_from_source(str(dummy_module_path), optimization=OPTIMIZATION)
)
cached_module_path = Path(cache_from_source(str(dummy_module_path)))

# This block here is to test the recipe mentioned in the user guide
if "pytest" in sys.modules:
    from typeguard import typechecked
else:
    from typing import TypeVar

    _T = TypeVar("_T")

    def typechecked(target: _T, **kwargs) -> _T:
        return target if target else typechecked


@pytest.fixture(scope="module", params=["typechecked", "importhook"])
def method(request: FixtureRequest) -> str:
    return request.param


def _fixture_module(name: str, method: str):
    # config.debug_instrumentation = True
    sys.path.insert(0, str(this_dir))
    try:
        # sys.modules.pop(name, None)
        if method == "typechecked":
            if cached_module_path.exists():
                cached_module_path.unlink()

            if name in sys.modules:
                module = import_module(name)
                importlib.reload(module)
            else:
                module = import_module(name)
            return module

        if instrumented_cached_module_path.exists():
            instrumented_cached_module_path.unlink()

        with install_import_hook([name]), warnings.catch_warnings():
            warnings.filterwarnings("error", module="typeguard")
            if name in sys.modules:
                module = import_module(name)
                importlib.reload(module)
            else:
                module = import_module(name)
            return module
    finally:
        sys.path.remove(str(this_dir))


@pytest.fixture(scope="module")
def dummymodule(method: str):
    yield _fixture_module("dummymodule", method)
    # Don't leave the instrumented module cached for other test modules
    del sys.modules["dummymodule"]


@pytest.fixture(scope="module")
def issue513(method: str):
    yield _fixture_module("issue513", method)
    del sys.modules["issue513"]


@pytest.fixture(scope="module")
def deferredannos(method: str):
    if sys.version_info < (3, 14):
        raise pytest.skip("Deferred annotations are only supported in Python 3.14+")

    yield _fixture_module("deferredannos", method)
    del sys.modules["deferredannos"]


@pytest.fixture(scope="module")
def dummymodule_py312(method: str):
    if sys.version_info < (3, 12):
        raise pytest.skip("This test requires Python 3.12+")

    yield _fixture_module("dummymodule_py312", method)
    del sys.modules["dummymodule_py312"]


def test_type_checked_func(dummymodule):
    assert dummymodule.type_checked_func(2, 3) == 6


def test_type_checked_func_error(dummymodule):
    pytest.raises(TypeCheckError, dummymodule.type_checked_func, 2, "3").match(
        r'argument "y" \(str\) is not an instance of int'
    )


def test_annotation_with_non_code_string(issue513):
    assert issue513.annotated_by_string_key(1) == 1
    pytest.raises(
        TypeCheckError,
        issue513.annotated_by_string_key,
        "not an int",
    ).match(r'argument "x" \(str\) is not an instance of int')
    assert issue513.aliased_annotated(1) == 1


@pytest.mark.parametrize(
    "name",
    [
        "annotated_by_identifier",
        "annotated_by_builtin_name",
        "annotated_by_pair",
        "aliased_annotated_identifier",
    ],
)
def test_annotation_with_parseable_string_data(issue513, name):
    func = getattr(issue513, name)
    assert func(1) == 1
    with pytest.raises(TypeCheckError, match="is not an instance of int"):
        func("bad")


def test_annotated_alias_keeps_literal_metadata(issue513, monkeypatch):
    from typeguard import checker_lookup_functions

    seen = []

    def record_metadata(origin_type, args, extras):
        if extras:
            seen.append(extras)

    monkeypatch.setattr(
        "typeguard._checkers.checker_lookup_functions",
        [record_metadata, *checker_lookup_functions],
    )
    issue513.aliased_annotated_identifier(1)
    assert seen == [("label",)]


def test_regular_string_forward_reference(issue513):
    issue513.ordinary_forward_reference([1])
    with pytest.raises(TypeCheckError, match="is not an instance of int"):
        issue513.ordinary_forward_reference(["bad"])


@pytest.mark.parametrize("value", [True, False])
def test_typeis_return_valid(dummymodule, value):
    assert dummymodule.typeis_func(value) is value


@pytest.mark.parametrize("value", [1, "truthy", None])
def test_typeis_return_invalid(dummymodule, value):
    with pytest.raises(
        TypeCheckError, match=r"the return value .* is not an instance of bool"
    ):
        dummymodule.typeis_func(value)


def test_non_type_checked_func(dummymodule):
    assert dummymodule.non_type_checked_func("bah", 9) == "foo"


def test_typeguard_ignored_func(dummymodule):
    assert dummymodule.non_typeguard_checked_func("bah", 9) == "foo"


def test_type_checked_method(dummymodule):
    instance = dummymodule.DummyClass()
    pytest.raises(TypeCheckError, instance.type_checked_method, "bah", 9).match(
        r'argument "x" \(str\) is not an instance of int'
    )


def test_type_checked_classmethod(dummymodule):
    pytest.raises(
        TypeCheckError, dummymodule.DummyClass.type_checked_classmethod, "bah", 9
    ).match(r'argument "x" \(str\) is not an instance of int')


def test_type_checked_staticmethod(dummymodule):
    pytest.raises(
        TypeCheckError, dummymodule.DummyClass.type_checked_staticmethod, "bah", 9
    ).match(r'argument "x" \(str\) is not an instance of int')


def test_new_keeps_defining_class_binding(dummymodule):
    """Regression test for #578."""
    base = object.__new__(dummymodule.BaseWithAnnotatedNew)
    instance = dummymodule.ChildWithAnnotatedNew(base)

    assert instance.defining_class is dummymodule.BaseWithAnnotatedNew


def test_new_checks_defining_class_without_class_cell(dummymodule):
    """Regression test for the decorator-mode class cell handling in #578."""
    pytest.raises(
        TypeCheckError,
        dummymodule.BaseWithAnnotatedNew.__new__,
        dummymodule.ChildWithAnnotatedNew,
        object(),
    ).match(
        r'argument "other" \(object\) is not an instance of '
        r"dummymodule\.BaseWithAnnotatedNew"
    )


def test_new_explicit_class_name_during_enum_construction(dummymodule):
    assert dummymodule.EnumWithAnnotatedNew.member.value == 1


def test_inner_class_method(dummymodule, method):
    if method == "typechecked":
        pytest.xfail("No workaround for @typechecked has been implemented yet")

    retval = dummymodule.Outer().create_inner()
    assert retval.__class__.__qualname__ == "Outer.Inner"


def test_inner_class_classmethod(dummymodule, method):
    if method == "typechecked":
        pytest.xfail("No workaround for @typechecked has been implemented yet")

    retval = dummymodule.Outer.create_inner_classmethod()
    assert retval.__class__.__qualname__ == "Outer.Inner"


def test_inner_class_staticmethod(dummymodule, method):
    if method == "typechecked":
        pytest.xfail("No workaround for @typechecked has been implemented yet")

    retval = dummymodule.Outer.create_inner_staticmethod()
    assert retval.__class__.__qualname__ == "Outer.Inner"


def test_local_class_instance(dummymodule):
    instance = dummymodule.create_local_class_instance()
    assert (
        instance.__class__.__qualname__ == "create_local_class_instance.<locals>.Inner"
    )


def test_new_forward_ref_class_name_not_bound_to_subclass(dummymodule):
    instance = dummymodule.NewForwardRefSub()
    assert instance.class_name_resolved_to_base
    assert not instance.class_name_resolved_to_subclass


def test_contextmanager(dummymodule):
    with dummymodule.dummy_context_manager() as value:
        assert value == 1


def test_overload(dummymodule):
    dummymodule.overloaded_func(1)
    dummymodule.overloaded_func("x")
    pytest.raises(TypeCheckError, dummymodule.overloaded_func, b"foo")


def test_async_func(dummymodule):
    pytest.raises(TypeCheckError, asyncio.run, dummymodule.async_func(b"foo"))


def test_generator_valid(dummymodule):
    gen = dummymodule.generator_func(6, "foo")
    assert gen.send(None) == 6
    try:
        gen.send(None)
    except StopIteration as exc:
        assert exc.value == "foo"
    else:
        pytest.fail("Generator did not exit")


def test_generator_bad_yield_type(dummymodule):
    gen = dummymodule.generator_func("foo", "foo")
    pytest.raises(TypeCheckError, gen.send, None).match(
        r"yielded value \(str\) is not an instance of int"
    )
    gen.close()


def test_generator_bad_return_type(dummymodule):
    gen = dummymodule.generator_func(6, 6)
    assert gen.send(None) == 6
    pytest.raises(TypeCheckError, gen.send, None).match(
        r"return value \(int\) is not an instance of str"
    )
    gen.close()


def test_asyncgen_valid(dummymodule):
    gen = dummymodule.asyncgen_func(6)
    assert asyncio.run(gen.asend(None)) == 6


def test_asyncgen_bad_yield_type(dummymodule):
    gen = dummymodule.asyncgen_func("foo")
    pytest.raises(TypeCheckError, asyncio.run, gen.asend(None)).match(
        r"yielded value \(str\) is not an instance of int"
    )


def test_missing_return(dummymodule):
    pytest.raises(TypeCheckError, dummymodule.missing_return).match(
        r"the return value \(None\) is not an instance of int"
    )


def test_pep_604_union_args(dummymodule):
    pytest.raises(TypeCheckError, dummymodule.pep_604_union_args, 1.1).match(
        r'argument "x" \(float\) did not match any element in the union:'
        r"\n  Callable\[list, Literal\[-1\]\]: is not callable"
        r"\n  Callable\[ellipsis, Union\[int, str\]\]: is not callable"
    )


def test_pep_604_union_retval(dummymodule):
    pytest.raises(TypeCheckError, dummymodule.pep_604_union_retval, 1.1).match(
        r"the return value \(float\) did not match any element in the union:"
        r"\n  str: is not an instance of str"
        r"\n  int: is not an instance of int"
    )


def test_builtin_generic_collections(dummymodule):
    pytest.raises(TypeCheckError, dummymodule.builtin_generic_collections, 1.1).match(
        r'argument "x" \(float\) is not a list'
    )


def test_empty_tuple(dummymodule):
    assert dummymodule.empty_tuple(()) == ()


def test_empty_tuple_fail(dummymodule):
    pytest.raises(TypeCheckError, dummymodule.empty_tuple, (1,)).match(
        r'argument "x" \(tuple\) is not an empty tuple'
    )


def test_paramspec(dummymodule):
    def foo(a: int, b: str, *, c: bytes) -> None:
        pass

    dummymodule.paramspec_function(foo, (1, "bar"), {"c": b"abc"})


def test_augmented_assign(dummymodule):
    assert dummymodule.aug_assign() == 2


def test_multi_assign_single_value(dummymodule):
    assert dummymodule.multi_assign_single_value() == (6, 6, 6)


def test_multi_assign_iterable(dummymodule):
    assert dummymodule.multi_assign_iterable() == ([6, 7], [6, 7], [6, 7])


def test_unpacking_assign(dummymodule):
    assert dummymodule.unpacking_assign() == (1, "foo")


def test_unpacking_assign_single_item_tuple(dummymodule):
    assert dummymodule.unpacking_assign_single_item_tuple() == "foo"


def test_unpacking_assign_nested_target(dummymodule):
    assert dummymodule.unpacking_assign_nested_target() == (1, 2, 3)


def test_unpacking_assign_nested_target_mismatch(dummymodule):
    with pytest.raises(
        TypeCheckError, match=r"value assigned to x \(str\) is not an instance of int"
    ):
        dummymodule.unpacking_assign_nested_target_mismatch()


def test_unpacking_assign_list_target(dummymodule):
    assert dummymodule.unpacking_assign_list_target() == (1, "foo")


def test_unpacking_assign_list_target_mismatch(dummymodule):
    with pytest.raises(
        TypeCheckError, match=r"value assigned to x \(str\) is not an instance of int"
    ):
        dummymodule.unpacking_assign_list_target_mismatch()


def test_unpacking_assign_from_generator(dummymodule):
    assert dummymodule.unpacking_assign_generator() == (1, "foo")


def test_unpacking_assign_chained(dummymodule):
    assert dummymodule.unpacking_assign_chained() == (1, "foo", (1, "foo"))


def test_unpacking_assign_chained_dict(dummymodule):
    assert dummymodule.unpacking_assign_chained_dict() == ("a", "b", {"a": 1, "b": 2})


def test_unpacking_assign_chained_set(dummymodule):
    assert dummymodule.unpacking_assign_chained_set() == (1, {1})


def test_unpacking_assign_star_with_annotation(dummymodule):
    assert dummymodule.unpacking_assign_star_with_annotation() == (
        1,
        [b"abc", b"bah"],
        "foo",
    )


def test_unpacking_assign_star_no_annotation_success(dummymodule):
    assert dummymodule.unpacking_assign_star_no_annotation((
        1,
        b"abc",
        b"bah",
        b"xyzzy",
        b"1234",
        "foo",
    )) == (
        1,
        [b"abc", b"bah", b"xyzzy", b"1234"],
        "foo",
    )


def test_attribute_assign_unpacking(dummymodule):
    foo = dummymodule.DummyClass()
    dummymodule.attribute_assign_unpacking(foo)


def test_unpacking_assign_star_no_annotation_fail(dummymodule):
    with pytest.raises(
        TypeCheckError, match=r"value assigned to z \(bytes\) is not an instance of str"
    ):
        dummymodule.unpacking_assign_star_no_annotation((1, b"abc", b"bah", b"foo"))


def test_for_loop_binding(dummymodule):
    assert dummymodule.for_loop_binding([1, 2, 3]) == [1, 2, 3]


def test_for_loop_binding_fail(dummymodule):
    with pytest.raises(
        TypeCheckError,
        match=r"value assigned to value \(str\) is not an instance of int",
    ):
        dummymodule.for_loop_binding([1, "bad"])


def test_async_for_loop_binding(dummymodule):
    async def values():
        for v in (1, 2):
            yield v

    assert asyncio.run(dummymodule.async_for_loop_binding(values())) == [1, 2]


def test_async_for_loop_binding_fail(dummymodule):
    async def values():
        for v in (1, "bad"):
            yield v

    pytest.raises(
        TypeCheckError, asyncio.run, dummymodule.async_for_loop_binding(values())
    ).match(r"value assigned to value \(str\) is not an instance of int")


def test_for_loop_unpacking_binding(dummymodule):
    assert dummymodule.for_loop_unpacking_binding([(1, "a", "b")]) == [(1, ["a", "b"])]


def test_for_loop_unpacking_binding_fail(dummymodule):
    with pytest.raises(
        TypeCheckError,
        match=r"value assigned to value \(str\) is not an instance of int",
    ):
        dummymodule.for_loop_unpacking_binding([("bad", "a")])


def test_for_loop_later_annotation_not_retroactive(dummymodule):
    """A ``value: int`` annotation inside the loop body must not retroactively
    apply to the loop target bound before it, so a non-int value must pass through
    unchecked (regression test for #586)."""
    assert dummymodule.for_loop_later_annotation(["unchecked"]) == "unchecked"


def test_with_binding(dummymodule):
    events: list = []
    first = dummymodule.recording_manager(events, "first", 1)
    second = dummymodule.recording_manager(events, "second", "ok")
    assert dummymodule.with_binding(first, second) == (1, "ok")
    assert events == [
        ("first", "enter"),
        ("second", "enter"),
        ("second", "exit", None),
        ("first", "exit", None),
    ]


def test_with_binding_first_target_fails_before_second_manager_entered(dummymodule):
    """If the first ``as`` target's check fails, the second context manager must
    never be entered at all -- it's equivalent to nested ``with`` blocks (regression
    test for #586)."""
    events: list = []
    first = dummymodule.recording_manager(events, "first", "bad")
    second = dummymodule.recording_manager(events, "second", "ok")
    with pytest.raises(
        TypeCheckError,
        match=r"value assigned to value \(str\) is not an instance of int",
    ):
        dummymodule.with_binding(first, second)

    assert events == [("first", "enter"), ("first", "exit", TypeCheckError)]


def test_with_binding_second_target_fails(dummymodule):
    events: list = []
    first = dummymodule.recording_manager(events, "first", 1)
    second = dummymodule.recording_manager(events, "second", 2)
    with pytest.raises(
        TypeCheckError,
        match=r"value assigned to other \(int\) is not an instance of str",
    ):
        dummymodule.with_binding(first, second)

    assert events == [
        ("first", "enter"),
        ("second", "enter"),
        ("second", "exit", TypeCheckError),
        ("first", "exit", TypeCheckError),
    ]


def test_async_with_binding(dummymodule):
    events: list = []
    first = dummymodule.async_recording_manager(events, "first", 1)
    second = dummymodule.async_recording_manager(events, "second", "ok")
    assert asyncio.run(dummymodule.async_with_binding(first, second)) == (1, "ok")
    assert events == [
        ("first", "enter"),
        ("second", "enter"),
        ("second", "exit", None),
        ("first", "exit", None),
    ]


def test_async_with_binding_fail(dummymodule):
    events: list = []
    first = dummymodule.async_recording_manager(events, "first", "bad")
    second = dummymodule.async_recording_manager(events, "second", "ok")
    pytest.raises(
        TypeCheckError, asyncio.run, dummymodule.async_with_binding(first, second)
    ).match(r"value assigned to value \(str\) is not an instance of int")
    assert events == [("first", "enter"), ("first", "exit", TypeCheckError)]


def test_for_loop_attribute_target_binding_not_instrumented(dummymodule):
    """A non-``Name`` loop target is left uninstrumented rather than crashing the
    transformer or the running function."""
    obj = dummymodule.DummyClass()
    dummymodule.for_loop_attribute_target_binding(obj, [1, "two", 3.0])
    assert obj.bar == 3.0


def test_module_level_for_loop_not_instrumented(dummymodule):
    """A module-scope ``for`` target must not be instrumented -- only checks
    inside functions are supported. ``dummymodule`` itself has one that binds an
    ``int``-annotated name to a non-int value; successfully importing it (done by
    the fixture) is the test."""
    assert dummymodule.value == "not an int, but this is module scope"


class TestOptionsOverride:
    def test_forward_ref_policy(self, dummymodule):
        with pytest.raises(NameError, match="name 'NonexistentType' is not defined"):
            dummymodule.override_forward_ref_policy(6)

    def test_typecheck_fail_callback(self, dummymodule, capsys):
        dummymodule.override_typecheck_fail_callback("foo")
        assert capsys.readouterr().out == (
            'argument "value" (str) is not an instance of int\n'
        )

    def test_override_collection_check_strategy(self, dummymodule):
        with pytest.raises(
            TypeCheckError,
            match=r'item 1 of argument "value" \(list\) is not an instance of int',
        ):
            dummymodule.override_collection_check_strategy([1, "foo"])

    def test_outer_class_typecheck_fail_callback(self, dummymodule, capsys):
        dummymodule.OverrideClass().override_typecheck_fail_callback("foo")
        assert capsys.readouterr().out == (
            'argument "value" (str) is not an instance of int\n'
        )

    def test_inner_class_no_overrides(self, dummymodule):
        with pytest.raises(TypeCheckError):
            dummymodule.OverrideClass.Inner().override_typecheck_fail_callback("foo")


class TestVariableArguments:
    def test_success(self, dummymodule):
        assert dummymodule.typed_variable_args("foo", "bar", a=1, b=8) == (
            ("foo", "bar"),
            {"a": 1, "b": 8},
        )

    def test_args_fail(self, dummymodule):
        with pytest.raises(
            TypeCheckError,
            match=r'item 0 of argument "args" \(tuple\) is not an instance of str',
        ):
            dummymodule.typed_variable_args(1, a=1, b=8)

    def test_kwargs_fail(self, dummymodule):
        with pytest.raises(
            TypeCheckError,
            match=r'value of key \'a\' of argument "kwargs" \(dict\) is not an '
            r"instance of int",
        ):
            dummymodule.typed_variable_args("foo", "bar", a="baz")


class TestGuardedType:
    def test_plain(self, dummymodule):
        assert dummymodule.guarded_type_hint_plain("foo") == "foo"

    def test_subscript_toplevel(self, dummymodule):
        assert dummymodule.guarded_type_hint_subscript_toplevel("foo") == "foo"

    def test_subscript_nested(self, dummymodule):
        assert dummymodule.guarded_type_hint_subscript_nested(["foo"]) == ["foo"]

    def test_class_and_else(self, dummymodule):
        assert dummymodule.guarded_type_hint_class_and_else({"k": 1}) == {
            "x": 1,
            "y": 2,
        }
        with pytest.raises(
            TypeCheckError,
            match=r'argument "x" \(int\) is not a dict',
        ):
            dummymodule.guarded_type_hint_class_and_else(1)

    def test_stubbed_class_then_defined(self, dummymodule):
        obj = dummymodule.StubbedThenDefined()
        assert dummymodule.takes_stubbed_then_defined(obj) is obj
        with pytest.raises(
            TypeCheckError,
            match=r'argument "x" \(int\) is not an instance of dummymodule.StubbedThenDefined',
        ):
            dummymodule.takes_stubbed_then_defined(1)


def test_literal(dummymodule):
    assert dummymodule.literal("foo") == "foo"


def test_literal_in_union(dummymodule):
    """Regression test for #372."""
    assert dummymodule.literal_in_union("foo") == "foo"


def test_typevar_forwardref(dummymodule):
    print(f"id of typevar_forwardref: {id(dummymodule.typevar_forwardref):x}")
    instance = dummymodule.typevar_forwardref(dummymodule.DummyClass)
    assert isinstance(instance, dummymodule.DummyClass)


def test_suppress_annotated_assignment(dummymodule):
    with suppress_type_checks():
        assert dummymodule.literal_in_union("foo") == "foo"


def test_suppress_annotated_multi_assignment(dummymodule):
    with suppress_type_checks():
        assert dummymodule.multi_assign_single_value() == (6, 6, 6)


class TestUsesForwardRef:
    def test_success(self, deferredannos):
        obj = deferredannos.NotYetDefined()
        assert deferredannos.uses_forwardref(obj) is obj

    def test_failure(self, deferredannos):
        with pytest.raises(
            TypeCheckError,
            match=r'argument "x" \(int\) is not an instance of deferredannos.NotYetDefined',
        ):
            deferredannos.uses_forwardref(1)


class TestParametrized:
    def test_success_func(self, dummymodule_py312):
        assert dummymodule_py312.parametrized_func(1, "2") == 1

    def test_success_method(self, dummymodule_py312):
        assert dummymodule_py312.ParametrizedClass[int]().method(1, "2") == 1

    def test_failure_func(self, dummymodule_py312):
        with pytest.raises(
            TypeCheckError,
            match=r'argument "y" \(int\) is not an instance of str',
        ):
            dummymodule_py312.parametrized_func(1, 2)

    def test_failure_method(self, dummymodule_py312):
        with pytest.raises(
            TypeCheckError,
            match=r'argument "y" \(int\) is not an instance of str',
        ):
            dummymodule_py312.ParametrizedClass[int]().method("str", 2)

    def test_bound_func(self, dummymodule_py312):
        assert dummymodule_py312.bound_type_param_func(1) == 1
        with pytest.raises(
            TypeCheckError, match=r'argument "x" \(str\) is not an instance of int'
        ):
            dummymodule_py312.bound_type_param_func("a")

    @pytest.mark.parametrize(
        "class_name", ["BoundParametrizedClass", "PartiallyInstrumentedClass"]
    )
    def test_bound_method(self, dummymodule_py312, class_name):
        instance = getattr(dummymodule_py312, class_name)()
        assert instance.method(1) == 1
        with pytest.raises(
            TypeCheckError, match=r'argument "x" \(str\) is not an instance of int'
        ):
            instance.method("a")

    def test_method_shadows_class_type_param(self, dummymodule_py312):
        instance = dummymodule_py312.BoundParametrizedClass()
        assert instance.shadowing_method("a") == "a"
        with pytest.raises(
            TypeCheckError, match=r'argument "x" \(int\) is not an instance of str'
        ):
            instance.shadowing_method(1)

    def test_type_of_type_param(self, dummymodule_py312):
        assert dummymodule_py312.type_param_class_func(int) == 0

    def test_param_spec(self, dummymodule_py312):
        assert dummymodule_py312.param_spec_func(divmod, 7, 2) == (3, 1)

    def test_type_var_tuple(self, dummymodule_py312):
        assert dummymodule_py312.type_var_tuple_func((1, "a")) == (1, "a")


class TestTypeAlias:
    @pytest.mark.parametrize(
        "name", ["Growing", "MutualA", "WrappedGrowing", "GrowingIndirect"]
    )
    def test_growing_class_alias(self, dummymodule_py312, name):
        alias = getattr(dummymodule_py312, name)[int]
        assert check_type(int, type[alias]) is int
        assert check_type(1, alias) == 1

    def test_recursive_union_class_alias(self, dummymodule_py312):
        alias = dummymodule_py312.RecursiveChoice[int]
        check_type(bool, type[alias])
        with pytest.raises(TypeCheckError, match="is not a subclass of int"):
            check_type(str, type[alias])

        growing = dummymodule_py312.GrowingChoice[int]
        check_type(list, type[growing])
        with pytest.raises(TypeCheckError):
            check_type(str, type[growing])

        choice = dummymodule_py312.FiniteChoice
        check_type(bool, type[choice[choice[int]]])
        with pytest.raises(TypeCheckError):
            check_type(bytes, type[choice[choice[int]]])

    @pytest.mark.parametrize("name", ["Cyclic", "Indirect"])
    def test_cyclic_class_alias(self, dummymodule_py312, name):
        alias = getattr(dummymodule_py312, name)
        assert check_type(int, type[alias]) is int
        with pytest.raises(TypeCheckError, match="is not a class"):
            check_type(1, type[alias])

    def test_success(self, dummymodule_py312):
        assert dummymodule_py312.func_using_type_alias([1, 2]) == 1

    def test_guarded_type_alias(self, dummymodule_py312):
        sentinel = object()
        assert dummymodule_py312.func_using_guarded_type_alias(sentinel) is sentinel

    def test_failure(self, dummymodule_py312):
        with pytest.raises(
            TypeCheckError,
            match=r'item 0 of argument "x" \(list\) is not an instance of int',
        ):
            dummymodule_py312.func_using_type_alias(["foo"])

    def test_parametrized_success(self, dummymodule_py312):
        assert dummymodule_py312.func_using_parametrized_type_alias([1, 2]) == 1

    def test_parametrized_failure(self, dummymodule_py312):
        with pytest.raises(
            TypeCheckError,
            match=r'item 0 of argument "x" \(list\) is not an instance of int',
        ):
            dummymodule_py312.func_using_parametrized_type_alias(["foo"])

    def test_type_arg_success(self, dummymodule_py312):
        assert dummymodule_py312.func_using_type_of_type_alias(list) is list

    def test_type_arg_failure(self, dummymodule_py312):
        with pytest.raises(
            TypeCheckError,
            match=r'argument "x" \(class dict\) is not a subclass of list',
        ):
            dummymodule_py312.func_using_type_of_type_alias(dict)


def test_unpacking_assign_preserves_reusable_iterables(dummymodule):
    class Reusable:
        def __iter__(self):
            return iter((1, 2))

    for source in ({"a": 1, "b": 2}.values(), Reusable()):
        x, y, z = dummymodule.unpacking_assign_reusable(source)
        assert (x, y) == (1, 2)
        assert z is source
        assert list(z) == [1, 2]


def test_unpacking_assign_preserves_iterator(dummymodule):
    source = iter((1, 2))
    x, y, z = dummymodule.unpacking_assign_reusable(source)
    assert (x, y) == (1, 2)
    assert z is source
    assert list(z) == []


def test_unpacking_assign_iterates_once(dummymodule):
    items = iter((1, 2))

    class Stream:
        def __iter__(self):
            yield from items

    source = Stream()
    assert dummymodule.unpacking_assign_reusable(source) == (1, 2, source)


def test_unpacking_assign_too_few_values(dummymodule):
    with pytest.raises(ValueError, match="not enough values to unpack"):
        dummymodule.unpacking_assign_reusable(iter((1,)))

    with pytest.raises(ValueError, match="not enough values to unpack"):
        dummymodule.unpacking_assign_star_no_annotation(iter(()))

    with pytest.raises(ValueError, match="not enough values to unpack"):
        dummymodule.unpacking_assign_star_no_annotation(iter((1,)))


def test_unpacking_assign_too_many_values(dummymodule):
    source = iter((1, 2, 3, 4))
    with pytest.raises(ValueError, match="too many values to unpack"):
        dummymodule.unpacking_assign_reusable(source)

    assert next(source) == 4


def test_unpacking_assign_chained_star(dummymodule):
    source = iter((1, 2, 3))
    output = [None]
    assert dummymodule.unpacking_assign_chained_star(source, output) == (1, [2, 3])
    assert output[0] is source


def test_unpacking_assign_iterator_order(dummymodule):
    class Source:
        def __init__(self):
            self.iterations = 0
            self.items = iter(range(3))

        def __iter__(self):
            self.iterations += 1
            return self

        def __next__(self):
            next(self.items)
            return self.iterations

    # Compare with native unpacking on the same interpreter.
    first, *rest = Source()
    source = Source()
    output = [None]
    assert dummymodule.unpacking_assign_chained_star(source, output) == (first, rest)
    assert output[0] is source

    *prefix, last = Source()
    assert dummymodule.unpacking_assign_leading_star(Source()) == (prefix, last)


def test_unpacking_assign_length_hint_failure(dummymodule):
    class Source:
        def __init__(self):
            self.items = iter((1, 2, 3))

        def __iter__(self):
            return self

        def __next__(self):
            return next(self.items)

        def __length_hint__(self):
            raise RuntimeError("length unavailable")

    original = Source()
    with pytest.raises(RuntimeError, match="length unavailable"):
        _first, *_rest = original

    checked = Source()
    output = [None]
    with pytest.raises(RuntimeError, match="length unavailable"):
        dummymodule.unpacking_assign_chained_star(checked, output)

    assert output[0] is checked
    assert next(checked) == next(original)


def test_unpacking_assign_error_keeps_prior_target(dummymodule):
    source = iter(("bad", 2))
    output = [None]
    with pytest.raises(TypeCheckError, match="value assigned to x"):
        dummymodule.unpacking_assign_chained_star(source, output)

    assert output[0] is source


def test_unpacking_assign_chained_mutation(dummymodule):
    class SortOnStore:
        def __setitem__(self, key, value):
            value.sort()

    result = dummymodule.unpacking_assign_chained_star([3, 1, 2], SortOnStore())
    assert result == (1, [2, 3])


def test_unpacking_assign_chained_view(dummymodule):
    row = {"first": 1, "second": 2}
    with pytest.raises(ValueError, match="too many values to unpack"):
        dummymodule.unpacking_assign_chained_view(row)

    assert "all" in row


def test_unpacking_assign_chained_suppressed(dummymodule):
    source = iter(("bad", 2))
    with suppress_type_checks():
        assert dummymodule.unpacking_assign_reusable(source) == ("bad", 2, source)
