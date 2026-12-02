import sys
import warnings
from importlib import import_module
from importlib.util import cache_from_source
from pathlib import Path

import pytest

from typeguard import TypeCheckError, TypeguardFinder, install_import_hook
from typeguard._importhook import OPTIMIZATION

pytestmark = pytest.mark.filterwarnings("error:no type annotations present")
this_dir = Path(__file__).parent
dummy_module_path = this_dir / "dummymodule.py"
cached_module_path = Path(
    cache_from_source(str(dummy_module_path), optimization=OPTIMIZATION)
)


def import_dummymodule():
    if cached_module_path.exists():
        cached_module_path.unlink()

    sys.path.insert(0, str(this_dir))
    try:
        with install_import_hook(["dummymodule"]), warnings.catch_warnings():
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
    import_dummymodule()
    err = capsys.readouterr().err
    path_str = str(dummy_module_path)
    assert f"Source code of {path_str!r} after instrumentation:" in err
    assert "class DummyClass" in err
