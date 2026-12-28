import sys
import warnings
from importlib import import_module
from importlib.util import cache_from_source
from pathlib import Path

import pytest

from typeguard import (
    InstrumentationWarning,
    TypeCheckError,
    TypeguardFinder,
    install_import_hook,
)
from typeguard._importhook import OPTIMIZATION

pytestmark = pytest.mark.filterwarnings("error:no type annotations present")
this_dir = Path(__file__).parent
dummy_module_path = this_dir / "dummymodule.py"
cached_module_path = Path(
    cache_from_source(str(dummy_module_path), optimization=OPTIMIZATION)
)


def import_dummymodule(error_on_warnings: bool = True):
    if cached_module_path.exists():
        cached_module_path.unlink()

    sys.path.insert(0, str(this_dir))
    try:
        with install_import_hook(["dummymodule"]), warnings.catch_warnings():
            if error_on_warnings:
                warnings.filterwarnings("error", module="typeguard")
            module = import_module("dummymodule")
            return module
    finally:
        sys.path.remove(str(this_dir))


def test_blanket_import():
    dummymodule = import_dummymodule()
    try:
        pytest.raises(TypeCheckError, dummymodule.type_checked_func, 2, "3").match(
            r'argument "y" \(str\) is not an instance of int'
        )
    finally:
        del sys.modules["dummymodule"]


@pytest.mark.parametrize("callable_module", ["typing", "collections.abc"])
def test_callable_forward_reference_during_class_definition(
    tmp_path, monkeypatch, callable_module
):
    module_name = "callable_class_definition"
    (tmp_path / f"{module_name}.py").write_text(
        f"""from {callable_module} import Callable as Signature

def preserve(function: Signature[["Controller", int], "Controller"]) -> Signature[["Controller", int], "Controller"]:
    return function

class Controller:
    @preserve
    def touch(self, limit: int) -> "Controller":
        return self

def accepts_controller(value: "Controller") -> None:
    pass
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with install_import_hook(module_name):
        module = import_module(module_name)
    try:
        controller = module.Controller()
        assert controller.touch(1) is controller
        module.accepts_controller(controller)
        with pytest.raises(TypeCheckError, match="too few arguments"):
            module.preserve(lambda: True)
        with pytest.raises(TypeCheckError, match="Controller"):
            module.accepts_controller(object())
    finally:
        del sys.modules[module_name]


@pytest.mark.parametrize("use_hook", [True, False])
def test_callable_helper_does_not_shadow_bindings(tmp_path, monkeypatch, use_hook):
    module_name = "callable_helper_bindings"
    package = tmp_path / "_is_callable_annotation__"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "sub.py").write_text(
        '__all__ = ["_is_callable_annotation___"]\n_is_callable_annotation___ = False\n'
    )
    decorator = "" if use_hook else "@typechecked"
    (tmp_path / f"{module_name}.py").write_text(
        f"""from typing import Callable as Signature
from typeguard import typechecked
from _is_callable_annotation__.sub import *

{decorator}
def apply(cb: Signature[["int"], int], *, _is_callable_annotation=False):
    return cb(4), _is_callable_annotation

def outer(_is_callable_annotation_):
    {decorator}
    def inner(cb: Signature[["int"], int]):
        return cb(4), _is_callable_annotation_
    return inner

{decorator}
def local(cb: Signature[["int"], int]):
    import _is_callable_annotation__.sub
    import math as _is_callable_annotation
    return cb(_is_callable_annotation.floor(4.5))

_is_callable_annotation = False
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    if use_hook:
        with install_import_hook(module_name):
            module = import_module(module_name)
    else:
        module = import_module(module_name)

    try:
        assert module.apply(abs) == (4, False)
        assert module.outer("original")(abs) == (4, "original")
        assert module.local(abs) == 4
        with pytest.raises(TypeCheckError, match="too few arguments"):
            module.apply(lambda: True)
    finally:
        del sys.modules[module_name]
        del sys.modules["_is_callable_annotation__.sub"]
        del sys.modules["_is_callable_annotation__"]


@pytest.mark.parametrize("rebind_before_definition", [True, False])
def test_rebound_callable_alias(tmp_path, monkeypatch, rebind_before_definition):
    module_name = "rebound_callable"
    rebind = "Signature = tuple\n"
    before = rebind if rebind_before_definition else ""
    after = rebind if not rebind_before_definition else ""
    (tmp_path / f"{module_name}.py").write_text(
        f"""from __future__ import annotations
from typing import Callable as Signature

class Panel:
    pass

{before}def take(value: Signature["Panel", int]):
    return value

{after}"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with install_import_hook(module_name):
        module = import_module(module_name)
    try:
        panel = module.Panel()
        assert module.take((panel, 75)) == (panel, 75)
        with pytest.raises(TypeCheckError, match="Panel"):
            module.take(("not a Panel", 75))
    finally:
        del sys.modules[module_name]


def test_rebound_callable_factory_evaluated_once(tmp_path, monkeypatch):
    module_name = "rebound_callable_factory"
    (tmp_path / f"{module_name}.py").write_text(
        """from __future__ import annotations
import typing as namespace

class Panel:
    pass

lookups = []
subscriptions = []

class Replacement:
    def __class_getitem__(cls, types):
        subscriptions.append(types)
        return tuple[types]

class Namespace:
    @property
    def Callable(self):
        lookups.append("Callable")
        return Replacement

namespace = Namespace()

def take(value: namespace.Callable["Panel", int]):
    return value, _typeguard_callable_origin

_typeguard_callable_origin = "original variable"
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with install_import_hook(module_name):
        module = import_module(module_name)
    try:
        panel = module.Panel()
        assert module.take((panel, 75)) == ((panel, 75), "original variable")
        assert module.lookups == ["Callable"]
        assert module.subscriptions == [(module.Panel, int)]
        with pytest.raises(TypeCheckError, match="Panel"):
            module.take(("not a Panel", 75))
        assert module.lookups == ["Callable", "Callable"]
        assert module.subscriptions == [(module.Panel, int), (module.Panel, int)]
    finally:
        del sys.modules[module_name]


def test_injected_names_shadowed_in_function_bodies():
    """
    Regression test for #618: names bound inside function bodies must not
    collide with the module-level imports injected by the import hook.
    """
    dummymodule = import_dummymodule()
    try:
        assert dummymodule.injected_name_shadowed_by_assignment(1) == 1
        assert dummymodule.injected_name_shadowed_by_except(1) == 1
        assert dummymodule.injected_check_function_shadowed(1) == 1
    finally:
        del sys.modules["dummymodule"]


def test_package_name_matching():
    """
    The path finder only matches configured (sub)packages.
    """
    packages = ["ham", "spam.eggs"]
    dummy_original_pathfinder = None
    finder = TypeguardFinder(packages, dummy_original_pathfinder)

    assert finder.should_instrument("ham")
    assert finder.should_instrument("ham.eggs")
    assert finder.should_instrument("spam.eggs")

    assert not finder.should_instrument("spam")
    assert not finder.should_instrument("ha")
    assert not finder.should_instrument("spam_eggs")


def test_package_name_matching_with_ignored():
    """
    The path finder excludes modules matching the ignore list.
    """
    packages = ["ham", "spam.eggs"]
    ignore_packages = ["ham.ignoreme", "spam.eggs.ignoretoo"]
    dummy_original_pathfinder = None
    finder = TypeguardFinder(packages, dummy_original_pathfinder, ignore_packages)

    assert finder.should_instrument("ham")
    assert finder.should_instrument("ham.eggs")
    assert not finder.should_instrument("ham.ignoreme")
    assert not finder.should_instrument("ham.ignoreme.sub")
    assert finder.should_instrument("spam.eggs")
    assert not finder.should_instrument("spam.eggs.ignoretoo")
    assert not finder.should_instrument("spam.eggs.ignoretoo.sub")
    assert not finder.should_instrument("spam")


def test_ignore_packages_with_blanket_import():
    """
    When instrumenting all packages, ignored packages are still excluded.
    """
    dummy_original_pathfinder = None
    finder = TypeguardFinder(None, dummy_original_pathfinder, ["ham.ignoreme"])

    assert finder.should_instrument("foo.ham.ignoreme")
    assert finder.should_instrument("ham")
    assert not finder.should_instrument("ham.ignoreme")
    assert not finder.should_instrument("ham.ignoreme.sub")


def test_debug_instrumentation(monkeypatch, capsys):
    monkeypatch.setattr("typeguard.config.debug_instrumentation", True)
    # Skipped type checks must stay silent unless warn_on_unchecked_types is enabled,
    # even with debug_instrumentation turned on
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", InstrumentationWarning)
            import_dummymodule(error_on_warnings=False)
    finally:
        sys.modules.pop("dummymodule", None)

    err = capsys.readouterr().err
    path_str = str(dummy_module_path)
    assert f"Source code of {path_str!r} after instrumentation:" in err
    assert "class DummyClass" in err


def test_nested_import_bytecode_cache(tmp_path, monkeypatch):
    """
    A module that is imported by an instrumented module, but is not instrumented
    itself, must not be cached as if it had been instrumented.
    """
    (tmp_path / "outermodule.py").write_text("import innermodule\n")
    (tmp_path / "innermodule.py").write_text("def func(x: int) -> None:\n    pass\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        with install_import_hook(["outermodule"]):
            import_module("outermodule")

        del sys.modules["innermodule"]
        with install_import_hook(["innermodule"]):
            innermodule = import_module("innermodule")

        pytest.raises(TypeCheckError, innermodule.func, "foo").match(
            r'argument "x" \(str\) is not an instance of int'
        )
    finally:
        sys.modules.pop("outermodule", None)
        sys.modules.pop("innermodule", None)


def test_class_local_annotation():
    """Regression test for #402."""
    dummymodule = import_dummymodule()
    try:
        cls = dummymodule.ClassWithNestedEnum
        instance = cls()
        assert instance.value is cls.NestedEnum.value
        pytest.raises(TypeCheckError, cls, object()).match(
            r'argument "value" \(object\) is not an instance of dummymodule.ClassWithNestedEnum.NestedEnum'
        )

        late_cls = dummymodule.ClassWithLateNestedEnum
        late_instance = late_cls(late_cls.NestedEnum.value)
        assert late_instance.value is late_cls.NestedEnum.value
        pytest.raises(TypeCheckError, late_cls, object()).match(
            r'argument "value" \(object\) is not an instance of dummymodule.ClassWithLateNestedEnum.NestedEnum'
        )
    finally:
        del sys.modules["dummymodule"]


def test_warn_on_unchecked_types(monkeypatch):
    monkeypatch.setattr("typeguard.config.warn_on_unchecked_types", True)
    try:
        with pytest.warns(InstrumentationWarning) as warning_info:
            import_dummymodule(error_on_warnings=False)
    finally:
        sys.modules.pop("dummymodule", None)

    # A warning should point at each type check skipped due to an
    # "if TYPE_CHECKING:" import (see guarded_type_hint_plain in dummymodule)
    messages = [str(warning.message) for warning in warning_info]
    assert any(
        "'Imaginary'" in message and "guarded_type_hint_plain" in message
        for message in messages
    )


@pytest.mark.parametrize(
    "imports, guard",
    [
        ("from typing import TYPE_CHECKING", "TYPE_CHECKING"),
        ("from typing import TYPE_CHECKING as TC", "TC"),
        ("import typing as t", "t.TYPE_CHECKING"),
        ("import typing_extensions", "typing_extensions.TYPE_CHECKING"),
    ],
)
def test_include_type_checking(tmp_path, monkeypatch, imports, guard):
    name = "guarded_import"
    (tmp_path / f"{name}.py").write_text(
        f"""from __future__ import annotations
{imports}

def unrelated():
    TYPE_CHECKING = TC = t = typing_extensions = False

if {guard}:
    from collections.abc import Sequence
    branch = 'static'
else:
    branch = 'normal'

def accept(value: Sequence[int]) -> None:
    pass

def nested():
    if {guard}:
        raise AssertionError('not at module level')
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    # A cached module from one mode must not affect the other one.
    for enabled in (False, True, False):
        with install_import_hook(name, include_type_checking=enabled):
            module = import_module(name)
        try:
            assert module.branch == ("static" if enabled else "normal")
            module.nested()
            module.accept([1])
            if enabled:
                with pytest.raises(TypeCheckError):
                    module.accept(["x"])
            else:
                module.accept(["x"])
        finally:
            del sys.modules[name]


def test_include_type_checking_shadowed(tmp_path, monkeypatch):
    name = "shadowed_guard"
    (tmp_path / f"{name}.py").write_text(
        """from typing import TYPE_CHECKING as flag
flag = False
if flag:
    raise AssertionError('reassigned flag')

TYPE_CHECKING = False
if TYPE_CHECKING:
    raise AssertionError('unrelated flag')

from typing import TYPE_CHECKING as bound
for bound in [False]:
    pass
if bound:
    raise AssertionError('loop variable')

import typing as t
if t.TYPE_CHECKING and True:
    raise AssertionError('compound condition')
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with install_import_hook(name, include_type_checking=True):
        import_module(name)
    del sys.modules[name]


def test_include_type_checking_missing_import(tmp_path, monkeypatch):
    name = "optional_import"
    (tmp_path / f"{name}.py").write_text(
        """from typing import TYPE_CHECKING
if TYPE_CHECKING:
    import _missing_typeguard_dependency
"""
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with (
        install_import_hook(name, include_type_checking=True),
        pytest.raises(ModuleNotFoundError, match="_missing_typeguard_dependency"),
    ):
        import_module(name)

    assert name not in sys.modules
    with install_import_hook(name):
        import_module(name)
    del sys.modules[name]


def test_include_type_checking_requires_explicit_target():
    with pytest.raises(ValueError, match="explicit package"):
        install_import_hook(include_type_checking=True)
