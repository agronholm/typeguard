User guide
==========

.. py:currentmodule:: typeguard

Checking types directly
-----------------------

The most straightforward way to do type checking with Typeguard is with
:func:`.check_type`. It can be used as a beefed-up version of :func:`isinstance` that
also supports checking against annotations in the :mod:`typing` module::

    from typeguard import check_type

    # Raises TypeCheckError if there's a problem
    check_type([1234], List[int])

It's also useful for safely casting the types of objects dynamically constructed from
external sources::

    import json
    from typing import List, TypedDict

    from typeguard import CollectionCheckStrategy, check_type

    # Example contents of "people.json":
    # [
    #   {"name": "John Smith", "phone": "111-123123", "address": "123 Main Street"},
    #   {"name": "Jane Smith", "phone": "111-456456", "address": "123 Main Street"}
    # ]

    class Person(TypedDict):
        name: str
        phone: str
        address: str

    with open("people.json") as f:
        people = check_type(
            json.load(f),
            List[Person],
            collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS,
        )

With this code, static type checkers will recognize the type of ``people`` to be
``List[Person]``. The explicit strategy checks every person in the list. By
default, Typeguard checks only the first item of a list, so an invalid value later
in the list can go unnoticed.

To check every item on repeated calls, bind the strategy with :func:`functools.partial`::

    from functools import partial

    from typeguard import CollectionCheckStrategy, check_type

    check_all = partial(
        check_type, collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS
    )
    check_all([1, "bad"], list[int])  # Raises TypeCheckError for item 1

Setting ``typeguard.config.collection_check_strategy`` affects instrumented functions
but has no effect on direct :func:`check_type` calls. Checking every item can take
longer for large collections.

By default, the error message only mentions the type of the value that failed the
check (like ``int is not an instance of str``). If you're checking several values in a
row, you can pass ``argname`` to make it clear which one failed::

    settings = {"host": "localhost", "timeout": "30"}
    expected_types = {"host": str, "timeout": int}
    for key, expected_type in expected_types.items():
        # Raises TypeCheckError: settings['timeout'] (str) is not an instance of int
        check_type(settings[key], expected_type, argname=f"settings[{key!r}]")

Checking I/O classes
--------------------

Use ``type[TextIO]`` or ``type[IO[str]]`` to check a text stream class such as
:class:`io.StringIO`. For a binary stream class such as :class:`io.BytesIO`,
use ``type[BinaryIO]`` or ``type[IO[bytes]]``.

The mode of :class:`tempfile.SpooledTemporaryFile` and its subclasses is chosen
when the file is opened, so the class can satisfy either check. Check the
instance against ``TextIO`` or ``BinaryIO`` to verify its actual mode.


Returning a fallback from a failed check
----------------------------------------

By default, :func:`check_type` ignores the return value of a failure callback and
returns the original object if the callback completes normally. To use the callback
result as a fallback, pass ``return_callback_result=True``::

    from typeguard import check_type

    result = check_type(
        "invalid",
        int,
        typecheck_fail_callback=lambda exc, memo: 0,
        return_callback_result=True,
    )
    assert result == 0

The fallback is returned as supplied, even if it is ``None``. It is not type checked.
Successful or suppressed checks return the original value. Exceptions raised by
the callback propagate as usual. This option only applies to direct calls to
:func:`check_type`.

Excluding booleans from numeric values
---------------------------------------

Python treats ``bool`` as a subclass of ``int``. Typeguard accepts booleans for
``int``, ``float`` and ``complex`` by default. To reject booleans for a particular
value, mark that numeric annotation with :class:`NoBool`::

    from typing import Annotated

    from typeguard import NoBool, check_type

    Count = Annotated[int, NoBool]
    check_type(0, Count)      # Accepted
    check_type(False, Count)  # Raises TypeCheckError

The same annotation works with :func:`@typechecked <typechecked>`. To check the
elements of a list, annotate the element type (``list[Count]``). The marker does
not change static typing. For example, an integer still satisfies
``Annotated[float, NoBool]``.

Comparing annotations and function pipelines
--------------------------------------------

Use :func:`is_type_compatible` when you know the types but do not yet have
a value. Argument order matters. The first type is what you can supply and
the second is what the receiver accepts::

    from collections.abc import Sequence

    from typeguard import is_type_compatible

    assert is_type_compatible(list[bool], Sequence[int])
    assert not is_type_compatible(list[bool], list[int])

A read-only sequence of integers can expose booleans. A mutable list of
integers would allow a caller to insert an integer into a list of booleans.

Tuple comparisons expand unpacked fields on either side. For example,
``tuple[int, str]`` fits ``tuple[Unpack[tuple[int, ...]], str]``. The reverse
does not hold because the unpacked part can contain zero or more integers.

For two ``TypedDict`` types, the comparison checks required and optional keys,
including the rules for closed dictionaries and typed extra items. A read-only
field accepts a more specific value type. A mutable field must allow reading
and writing, so its value types must be compatible in both directions.

When comparing a ``TypedDict`` with an iterable or collection, the elements
are its string keys. For a ``Mapping``, the key type is invariant and the
value type must cover all declared fields and any extra items. For example,
a closed ``TypedDict`` containing only integers is compatible with
``Mapping[str, int]``. An open one may contain additional values of any
type and is compatible with ``Mapping[str, object]`` instead.

For a pipeline, :func:`functions_compatible` checks whether a consumer can
take its producer's result as its only positional argument::

    from typing import Any

    from typeguard import functions_compatible

    def produce(x: int) -> list[int]:
        return [x]

    def consume(items: list[int]) -> Any:
        return items

    assert functions_compatible(produce, consume)
    assert functions_compatible(consume, produce)
    assert not functions_compatible(consume, produce, strict=True)

By default, an unknown type such as ``Any`` is compatible in either direction.
With ``strict=True``, an unknown result cannot guarantee a more specific
input. Missing annotations are treated as ``Any``. An async producer
supplies a coroutine, since the pipeline does not await its result.
For a ``functools.partial``, the remaining parameters determine the
call shape and the underlying function supplies the annotations. A
constructor type such as ``type[Widget]`` specifies its result but does
not describe which arguments the constructor accepts.

Use trusted functions only. Resolving their annotations may execute annotation
expressions. These helpers compare resolved forms including unions, literals
and common generic collections. They do not perform overload resolution,
infer relationships between separate uses of a type variable, or implement
arbitrary generic inheritance mappings. Recursive annotations and comparisons
deeper than 64 levels raise :exc:`TypeError`. Unresolved annotations may raise
:exc:`NameError` or :exc:`TypeError`. Keep using :func:`check_type` to validate
actual values.


Checking callback protocols
---------------------------

For a protocol with a ``__call__`` method, Typeguard checks the shape of the
callable's signature when it is available. For example, a function with two
required arguments cannot implement a callback accepting a single argument.
This check also accounts for arguments already bound by :func:`functools.partial`.

When passing a class to ``check_type(cls, Callback)``, the signature describes
how to construct an instance. With ``check_type(cls, type[Callback])``, it
describes how to call an instance of the class.

Checking callable annotations
-----------------------------

A normal ``Callable`` check verifies the call shape. To check the annotations
as well, add :class:`CheckSignature` to an :class:`~typing.Annotated` type::

    from collections.abc import Callable
    from typing import Annotated

    from typeguard import CheckSignature, check_type

    def render(number: float) -> str:
        return str(number)

    Formatter = Annotated[Callable[[int], str], CheckSignature]
    check_type(render, Formatter)

Here the callable must accept every allowed input and its result must fit the
requested return type. Optional extra arguments may be omitted. An ellipsis
in the callable type leaves the arguments unchecked, and an ``Any`` result
leaves the return annotation unchecked.

Fixed unpacked tuples describe one position per element. A typed variadic
tuple must work for every length, including zero. For an unbound
``TypeVarTuple`` or an unpacked ``tuple[Any, ...]``, the checker looks for a
call shape that fits the declared prefix and suffix. The unspecified elements
do not constrain parameter types.

The marker requires an inspectable signature with annotations for the checked
positions. It accepts resolved annotations and simple names in strings.
Compound strings such as ``"list[int]"`` are left unevaluated and cause
:exc:`TypeCheckError` when required. For an async callable, describe its
coroutine result including the value produced by awaiting it. Inspect
only trusted callables, as reading a signature can evaluate deferred
Python annotations.


Checking mock specifications
----------------------------

Use :func:`check_mock_specs` to validate the specification of a mock, including
mocks nested inside containers or passed to a decorated function::

    from unittest.mock import Mock
    from typeguard import check_mock_specs, check_type

    with check_mock_specs():
        check_type((Mock(spec=int),), tuple[int])  # passes
        check_type(Mock(), str)  # no specification to check
        check_type(Mock(spec=int), str)  # raises TypeCheckError

Standard library mocks expose the specification class through
``__class__``. For another mock library, supply a mapping from the actual
mock class to a function that returns its specification class or ``None``
when the mock has no specification. For example, if your ``Stub`` objects
store that information in ``spec``::

    with check_mock_specs({Stub: lambda mock: mock.spec}):
        check_type(Stub(int), int)

Specifications are compared as types with :func:`is_type_compatible`.
With ``check_generic_bases=True``, a concrete subclass binding such as
``Box[int]`` also applies to mock arguments, including in generated
dataclass initializers. A spec does not describe the contents of a mocked
container or the return value of a mock. The setting is local to the
current context. Leaving a nested block restores the previous extractors,
even after an exception.


Using the decorator
-------------------

The :func:`@typechecked <typechecked>` decorator is the simplest way to add type
checking on a case-by-case basis. It can be used on functions directly, or on entire
classes, in which case all the contained methods are instrumented::

    from typeguard import typechecked

    @typechecked
    def some_function(a: int, b: float, c: str, *args: str) -> bool:
        ...
        return retval

    @typechecked
    class SomeClass:
        # Type checking also applies to static methods, class methods and
        # properties, but does not extend to inner classes.
        def method(self, x: int) -> int:
            ...

The class decorator also checks methods defined with :func:`functools.cached_property`
and :class:`functools.partialmethod`. It leaves subclasses of these two descriptors
unchanged to preserve their custom initialization and state.

The decorator instruments functions by fetching the source code, parsing it to an
abstract syntax tree using :func:`ast.parse`, modifying it to add type checking, and
finally compiling the modified AST into byte code. This code is then used to make a new
function object that is used to replace the original one.

To explicitly set type checking options on a per-function basis, you can pass them as
keyword arguments to :func:`@typechecked <typechecked>`::

    from typeguard import CollectionCheckStrategy, typechecked

    @typechecked(collection_check_strategy=CollectionCheckStrategy.ALL_ITEMS)
    def some_function(a: int, b: float, c: str, *args: str) -> bool:
        ...
        return retval

This also allows you to override the global options for specific functions when using
the import hook.

.. note:: You should always place this decorator closest to the original function,
    as it will not work when there is another decorator wrapping the function.
    For the same reason, when you use it on a class that has wrapping decorators on
    its methods, such methods will not be instrumented. In contrast, the import hook
    has no such restrictions.

Explicitly checking arguments and return types
----------------------------------------------

Two functions are provided for fine-grained checking of argument and return types:

* :func:`~typeguard.check_argument_types`
* :func:`~typeguard.check_return_type`

These functions use the previous stack frame and the garbage collector to find a reference
to the function to obtain the type annotations to check against.

Here's how to use them::

    from typeguard import check_argument_types, check_return_type

    def some_function(a: int, b: float, c: str, *args: str) -> bool:
        # Must be called before anything else, or the results may not be valid
        check_argument_types()
        ...
        return check_return_type(retval)

.. note:: This method is not reliable when used in nested functions (i.e. functions defined inside
   other functions). This is because these functions rely on finding the correct function
   object using the garbage collector, and when a nested function is running, its function object
   may no longer be around anymore, as it is only bound to the closure of the enclosing function.
   For this reason, it is recommended to use ``@typechecked`` instead for nested functions.

Checking dataclass initializers
-------------------------------

Use ``check_dataclass_init=True`` above ``@dataclass`` to check the arguments
of a generated initializer. For example::

    from dataclasses import dataclass

    from typeguard import typechecked

    @typechecked(check_dataclass_init=True)
    @dataclass
    class Product:
        name: str
        quantity: int = 1

    Product("tea")     # Accepted
    Product("tea", 2)  # Accepted
    Product("tea", "two")  # Raises TypeCheckError

The option is off by default. Explicit arguments and ordinary defaults are
checked before initialization, including ``InitVar`` arguments. When a field
uses a default factory and the caller omits it, its value is checked **after**
initialization, including ``__post_init__``. Any side effects have already
happened at this point. Each factory still runs only once.

This requires a generated initializer. Decorate handwritten initializers with
``@typechecked`` directly. The option does not monitor later assignments or
fields excluded from the initializer.


Checking generic base classes
-----------------------------

A subclass can bind a type variable to a concrete type. To check that binding
in an inherited method, enable ``check_generic_bases`` on the base class or
on individual methods::

    from typing import Generic, TypeVar

    from typeguard import typechecked

    T = TypeVar("T")

    class Box(Generic[T]):
        @typechecked(check_generic_bases=True)
        def __init__(self, value: T) -> None:
            self.value = value

    class IntBox(Box[int]):
        pass

    IntBox(1)    # Accepted
    IntBox("x")  # Raises TypeCheckError

The option is off by default. If you're using the pytest plugin, you can pass
the ``--typeguard-check-generic-bases`` flag to enable it for instrumented
packages. It uses concrete types in the bases of the actual subclass.
Instantiating ``Box[int]`` directly does not make the type argument available during initialization. Unresolved or conflicting bindings
retain the ordinary bound and constraint checks.


Using the import hook
---------------------

The import hook, when active, automatically instruments all type annotated functions to
type check arguments, return values and values yielded by or sent to generator
functions. This allows for a non-invasive method of run time type checking. This method
does not modify the source code on disk, but instead modifies its AST (Abstract Syntax
Tree) when the module is loaded.

Using the import hook is as straightforward as installing it before you import any
modules you wish to be type checked. Give it the name of your top level package (or a
list of package names)::

    from typeguard import install_import_hook

    install_import_hook('myapp')
    from myapp import some_module  # import only AFTER installing the hook, or it won't take effect

You can also exclude specific packages or modules from instrumentation using the
``ignore_packages`` parameter::

    from typeguard import install_import_hook

    install_import_hook('myapp', ignore_packages=['myapp.tests'])

If you wish, you can uninstall the import hook::

    manager = install_import_hook('myapp')
    from myapp import some_module
    manager.uninstall()

or using the context manager approach::

    with install_import_hook('myapp'):
        from myapp import some_module

You can also customize the logic used to select which modules to instrument::

    from typeguard import TypeguardFinder, install_import_hook

    class CustomFinder(TypeguardFinder):
        def should_instrument(self, module_name: str):
            # disregard the module names list and instrument all loaded modules
            return True

    install_import_hook('', cls=CustomFinder)

.. _forwardrefs:

Notes on forward reference handling
-----------------------------------

The internal type checking functions, injected to instrumented code by either
:func:`@typechecked <typechecked>` or the import hook, use the "naked" versions of any
annotations, undoing any quotations in them (and the effects of
``from __future__ import annotations``). As such, in instrumented code, the
:attr:`~.TypeCheckConfiguration.forward_ref_policy` only applies when using type
variables containing forward references, or type aliases likewise containing forward
references.

For built-in generic types such as ``list["Tree"]``, a quoted name is looked up in
the defining module of the enclosing ``TypedDict`` or ``NamedTuple``, then in the
caller's locals, globals and builtins. Unresolved names and string expressions
keep the existing warning when checked as item types. This does not evaluate
a string supplied directly as the expected type to :func:`check_type`.

Quoted references inside ``Callable`` annotations stay quoted during instrumentation.
Callable checks inspect the signature's shape, so the referenced types can be defined later.

To facilitate the use of types only available to static type checkers, Typeguard
recognizes module-level ``if typing.TYPE_CHECKING:`` or ``if TYPE_CHECKING:`` blocks
(with :data:`~typing.TYPE_CHECKING` imported from :mod:`typing` or
``typing_extensions``). Names imported or defined within such blocks on the module
level will be replaced in calls to internal type checking functions with
:data:`~typing.Any`, unless also bound unconditionally at module level (including in
the ``else`` branch).

To use those types at runtime, you can opt in for specific packages when
installing the import hook::

    from typeguard import install_import_hook

    with install_import_hook("myapp", include_type_checking=True):
        import myapp

This runs the body of direct module-level ``if TYPE_CHECKING`` or
``if typing.TYPE_CHECKING`` statements instead of their ``else`` branches.
Explicit imports from ``typing`` and ``typing_extensions`` may use aliases.
The flag itself stays false. Nested or compound conditions and modules already
imported are unaffected. This mode compiles the source without reading or
writing a bytecode cache.

.. warning::
    Use this only for trusted packages. The entire selected branch runs,
    including side effects, and imports may encounter missing dependencies
    or circular references. Install any dependencies the package needs first.

Using the pytest plugin
-----------------------

Typeguard comes with a plugin for pytest (v7.0 or newer) that installs the import hook
(explained in the previous section). To use it, run ``pytest`` with the appropriate
``--typeguard-packages`` option. For example, if you wanted to instrument the
``foo.bar`` and ``xyz`` packages for type checking, you can do the following:

.. code-block:: bash

    pytest --typeguard-packages=foo.bar,xyz

You can also exclude specific packages or modules from type checking using the
``--typeguard-packages-ignore`` option::

    pytest --typeguard-packages=foo.bar,xyz --typeguard-packages-ignore=foo.bar.tests

It is also possible to set options for the pytest plugin using pytest's own
configuration. For example, here's how you might specify several options in
``pyproject.toml``:

.. code-block:: toml

    [tool.pytest.ini_options]
    typeguard-packages = """
    foo.bar
    xyz"""
    typeguard-packages-ignore = """
    foo.bar.tests"""
    typeguard-debug-instrumentation = true
    typeguard-typecheck-fail-callback = "mypackage:failcallback"
    typeguard-forward-ref-policy = "ERROR"
    typeguard-collection-check-strategy = "ALL_ITEMS"

See the next section for details on how the individual options work.

.. note:: There is currently no support for specifying a customized module finder.

Setting configuration options
-----------------------------

There are several configuration options that can be set that influence how type checking
is done. The :data:`typeguard.config` (which is of type
:class:`~.TypeCheckConfiguration`) controls the options applied to code instrumented via
either :func:`@typechecked <.typechecked>` or the import hook. The
:func:`~.check_type`, function, however, uses the built-in defaults and is not affected
by the global configuration, so you must pass any configuration overrides explicitly
with each call.

You can also override specific configuration options in instrumented functions (or
entire classes) by passing keyword arguments to :func:`@typechecked <.typechecked>`.
You can do this even if you're using the import hook, as the import hook will remove the
decorator to ensure that no double instrumentation takes place. If you're using the
import hook to type check your code only during tests and don't want to include
``typeguard`` as a run-time dependency, you can use a dummy replacement for the
decorator.

For example, the following snippet will only import the decorator during a pytest_ run::

    import sys

    if "pytest" in sys.modules:
        from typeguard import typechecked
    else:
        from typing import TypeVar
        _T = TypeVar("_T")

        def typechecked(target: _T | None = None, **kwargs) -> _T:
            return target if target else typechecked

.. _pytest: https://docs.pytest.org/

Suppressing type checks
-----------------------

Temporarily disabling type checks
+++++++++++++++++++++++++++++++++

If you need to temporarily suppress type checking, you can use the
:func:`~.suppress_type_checks` function, either as a context manager or a decorator, to
skip the checks::

    from typeguard import check_type, suppress_type_checks

    with suppress_type_checks():
        check_type(1, str)  # would fail without the suppression

    @suppress_type_checks
    def my_suppressed_function(x: int) -> None:
        ...

Suppression applies to the current execution context. Nested scopes restore the
previous state on exit, including when an exception is raised. Other running
tasks keep their own state. A new asyncio task normally inherits a copy of the
context at creation, so a task created inside a suppressed scope inherits that
suppression even if it runs after the scope exits.

For a decorated coroutine, checks are suppressed while it runs, including across
awaits. A decorated generator or asynchronous generator suppresses checks while
it runs a step, including cleanup. Checks in the caller resume between yields.

Permanently suppressing type checks for selected functions
++++++++++++++++++++++++++++++++++++++++++++++++++++++++++

To exclude specific functions from run time type checking, you can use one of the
following decorators:

  * :func:`@typeguard_ignore <typeguard_ignore>`: prevents the decorated
    function from being instrumentated by the import hook
  * :func:`@no_type_check <typing.no_type_check>`: as above, but disables static type
    checking too

For example, calling the function defined below will not result in a type check error
when the containing module is instrumented by the import hook::

    from typeguard import typeguard_ignore

    @typeguard_ignore
    def f(x: int) -> int:
        return str(x)

.. warning:: The :func:`@no_type_check_decorator <typing.no_type_check_decorator>`
    decorator is not currently recognized by Typeguard.

Suppressing the ``@typechecked`` decorator in production
--------------------------------------------------------

To disable :func:`@typechecked <typechecked>` without turning off Python assertions,
set the environment variable ``TYPEGUARD_DISABLE=1`` before importing the decorated
code. Only the exact value ``1`` disables the decorator. Empty values, ``0`` and
``false`` leave it enabled. Changing this variable does not affect functions or
classes that have already been decorated.

Running Python in optimized mode (``-O``, ``-OO`` or the PYTHONOPTIMIZE_ environment
variable) also disables the decorator, regardless of ``TYPEGUARD_DISABLE``.
Neither setting disables :func:`check_type` or instrumentation by the import hook.

.. _PYTHONOPTIMIZE: https://docs.python.org/3/using/cmdline.html#envvar-PYTHONOPTIMIZE

Debugging instrumented code
---------------------------

If you find that your code behaves in an unexpected fashion with the Typeguard
instrumentation in place, you should set the ``typeguard.config.debug_instrumentation``
flag to ``True``. This will print all the instrumented code after the modifications,
which you can check to find the reason for the unexpected behavior.

If you're using the pytest plugin, you can also pass the
``--typeguard-debug-instrumentation`` and ``-s`` flags together for the same effect.

Warning about unchecked types
-----------------------------

Typeguard cannot check annotations that refer to names which are only available during
static type checking (typically something imported inside an ``if TYPE_CHECKING:``
block). When this happens, the corresponding type check is silently omitted from the
instrumented code.

If you want to be told about these skipped checks, set the
``typeguard.config.warn_on_unchecked_types`` flag to ``True``. Typeguard will then emit
an :class:`~.InstrumentationWarning` for each such skipped check, which helps explain
why a value you expected to be checked was left unchecked. This option is disabled by
default and is independent of ``debug_instrumentation``.

If you're using the pytest plugin, you can pass the
``--typeguard-warn-on-unchecked-types`` flag for the same effect.
