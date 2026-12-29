This library adheres to
`Semantic Versioning 2.0 <https://semver.org/#semantic-versioning-200>`_.

.. towncrier release notes start

v4.8.0
======

Features
--------

- Added optional checking of concrete type arguments inherited from generic base classes. (#21)
- Added optional type checking for generated dataclass initializers. (#161)
- Added a new ``warn_on_unchecked_types`` configuration option (disabled by default).
  When enabled, the instrumenter emits an ``InstrumentationWarning`` for each type check
  it skips because the annotation refers to a name that is only available during static
  type checking (e.g. imported inside an ``if TYPE_CHECKING:`` block). A matching
  ``--typeguard-warn-on-unchecked-types`` pytest option was also added (#347)
- Added the ``argname`` parameter to ``check_type()`` to name the checked value in the
  error message, like the first argument of ``check_type()`` did before v3.0
  (PR by @cvas22) (#438)
- Added the ``return_callback_result`` option to ``check_type()`` to use the failure
  callback's result as a fallback. The default behavior is unchanged. (#458)
- Added ``TYPEGUARD_DISABLE=1`` to disable ``@typechecked`` without disabling Python
  assertions. (PR by @tage64) (#475)
- Added an opt-in import hook setting to execute module-level type checking blocks in named packages. (#484)
- Improved compatibility with coverage.py by preserving source locations and
  overload declarations when instrumenting code
  (PR by @Kakadus) (#569)
- Added checks for previously annotated local names bound by ``for``,
  ``with ... as`` and their async variants, including unpacked targets (#586)
- Added type checking of the contents of ``Collection`` and ``Reversible``
  annotations; the item type was previously ignored (#649)
- Added type checking of the contents of ``UserDict`` and ``MappingProxyType``
  annotations; the key and value types were previously ignored (#650)
- Added ``NoBool`` metadata for ``Annotated`` to reject booleans in selected
  numeric annotations. Plain ``int``, ``float`` and ``complex`` still accept booleans.
  (PR by @jenam977-dot) (#666)


Bugfixes
--------

- Fixed quoted forward references inside ``Callable`` annotations raising ``NameError``
  when an instrumented function runs during a class definition (#401)
- Fixed nested class type annotations in methods instrumented by the import hook not
  being resolvable at call time, causing ``NameError`` for nested classes and enums
  (PR by @HanpuLi) (#402)
- Fixed postponed annotations such as ``pandas.Series[float]`` raising ``TypeError``
  when the class is generic only in type stubs. Typeguard checks the runtime
  class without modifying it. (#426)
- Fixed classes, functions, assignments, ``type`` aliases, ``typing.TYPE_CHECKING``
  guards and dotted imports in module-level ``if TYPE_CHECKING:`` blocks not being
  ignored during instrumentation
  (PR by @eldertek) (#456)
- Sped up method instrumentation by skipping unrelated methods and nested classes
  while keeping ``try/finally`` blocks valid (PR by @aaronlippold).
  Also avoided repeatedly parsing simple identifiers in string constants when
  collecting names for instrumentation. (#468)
- Fixed ``@typechecked`` on a pytest test function discarding pytest's assertion
  rewriting, which reduced a failing ``assert`` to a bare ``AssertionError`` with no
  values shown. Module level test functions are now wrapped instead of recompiled, so
  that assertion introspection survives (#477)
- Fixed instrumentation parsing non-code string subscripts as Python expressions.
  Preserve string keys on named mappings and string metadata on aliases of
  ``Annotated`` even when those strings are valid Python identifiers
  (PR by @deepakganesh78) (#513)
- Fixed ``@typechecked`` failing when a module has no source file but the function
  source is available through ``linecache``, as in notebook cells
  (PR by @M-Colley) (#521)
- Fixed the element type of ``Deque`` (``collections.deque``), ``MutableSequence`` and
  ``MutableSet`` annotations not being checked, unlike the already supported ``List``,
  ``Sequence``, ``Set`` and ``FrozenSet``
  (PR by @sneha4175) (#577)
- Fixed ``__new__()`` methods instrumented through a ``@typechecked`` class or the
  import hook binding their defining class name to the subclass being instantiated,
  changing the meaning of class-name references in the method body and forward-reference
  annotations
  (PR by @onuracar-dev) (#578)
- Fixed parametrized PEP 695 type aliases (like ``Boxed[int]`` for
  ``type Boxed[T] = list[T]``) being skipped entirely during type checking
  (PR by @Cherith1222) (#579)
- Fixed ``Never`` and ``NoReturn`` being ignored when nested inside another type
  annotation (#580)
- Fixed type checking of extra values in a ``TypedDict`` when ``extra_items`` is
  wrapped in ``ReadOnly``
  (PR by @agammann) (#596)
- Fixed protocol checks skipping required properties and leaking exceptions raised
  by attribute or method lookups. Missing properties now cause a ``TypeCheckError``
  without invoking their getters
  (PR by @feiiiiii5) (#598)
- Fixed parametrized ``ParamSpec`` aliases (like ``Fn[[int]]`` for
  ``type Fn[**P] = Callable[P, int]``) raising ``TypeError`` during that check,
  and ``Annotated`` wrappers around those aliases skipping the check
  (PR by @Cherith1222) (#602)
- Fixed ``check_argument_types()`` not checking any argument in a module that uses
  ``from __future__ import annotations`` (PEP 563): the string annotations from
  ``inspect.signature()`` were passed to the checker unresolved, which warned and skipped
  the check
  (PR by @feiiiiii5) (#605)
- Fixed protocol ``ClassVar`` attributes being checked for presence without checking
  their value types
  (PR by @AryanRG) (#606)
- Fixed protocol checks rejecting compatible implementations of keyword-only
  parameters. Implementations must also keep optional parameters optional, accept
  declared keyword names even with ``*args``, avoid collisions between positional-only
  parameters and arbitrary keywords, and accept calls without extra mandatory
  keyword-only arguments.
  (PR by @peterolkhov) (#617)
- Fixed injected instrumentation names (such as ``memo``, ``TypeCheckMemo`` and the
  ``check_*`` functions, plus the ``globals``/``locals``/``tuple``/``dict``/``str``
  builtins called by the generated code) colliding with user code: argument names,
  ``except ... as`` aliases, ``match`` capture names, ``global``/``nonlocal``
  declarations and names used only in nested scopes or string annotations are now
  taken into account when picking names for the injected code, and typeguard's own
  internals no longer shadow the function's globals when forward references are
  resolved
  (PR by @tony1233200) (#618)
- Fixed chained assignments with an unpacking target (``x, y = z = (1, "foo")``)
  turning the value bound to the other targets into a list
  (PR by @abhishekcpp007) (#620)
- Fixed tuple annotations containing an unpacked tuple or ``TypeVarTuple``
  (:pep:`646`), like ``tuple[int, *tuple[str, ...]]``, being checked as if the unpacked
  part was a single element
  (PR by @cvas22) (#623)
- Fixed ``TypedDict`` items whose ``Required``, ``NotRequired`` or ``ReadOnly``
  qualifier is wrapped in ``Annotated`` (like ``Annotated[NotRequired[int], ...]``)
  skipping type checking of their values, and being treated as required keys when
  given as string annotations
  (PR by @cvas22) (#625)
- Fixed the values of extra items in a ``TypedDict`` not being type checked when its
  ``extra_items`` type is given as a string (:pep:`728`)
  (PR by @cvas22) (#636)
- Fixed ``@suppress_type_checks`` on coroutines, generators and asynchronous generators.
  Suppression now follows the current context instead of affecting all threads and tasks.
  New asyncio tasks normally inherit their creator's state. Suspending a decorated
  generator restores the caller's state.
  (PR by @feiiiiii5) (#640)
- Fixed instrumented unpacking assignments pairing the remaining targets with the
  wrong values when the assignment has a nested unpacking target (e.g.
  ``((a, b), c) = ...``), which made a valid assignment raise a false
  ``TypeCheckError`` (or report a failure for the wrong variable)

  Fixed unpacking assignments with a list target (e.g. ``[x, y] = ...``) not being
  instrumented at all, unlike the equivalent tuple target, causing the assigned
  values to skip type checking entirely (#644)
- Fixed ``type[None]`` crashing with ``TypeError`` instead of checking the value against
  ``NoneType`` (#647)
- Fixed checks of ``type[Annotated[...]]`` by unwrapping annotations and aliases,
  including cyclic aliases (#648)
- Fixed generator functions with a quoted return annotation (like
  ``-> "Iterator[int]"``) raising ``TypeCheckError`` on exhaustion and not having
  their yielded values checked, as the quoted annotation was not recognized as a
  generator annotation
  (PR by @Yasser-Ameur) (#651)
- Fixed the import hook reading and writing the bytecode of modules imported by an
  instrumented module from the typeguard-specific bytecode cache, which could make a
  later run silently skip the type checks of those modules, or load stale instrumented
  code for modules that were not meant to be instrumented
  (PR by @marco8154) (#663)
- Fixed parameterized ``Counter`` annotations accepting non-integer count values,
  including when the key type is ``Any``
  (PR by @Gambit-Checkmate) (#670)
- Fixed ``NamedTuple`` subclasses skipping inherited field type checks while
  preserving derived annotation overrides and nominal type checks
  (PR by @Gambit-Checkmate) (#671)
- Fixed ``IO``, ``IO[str]``, ``IO[bytes]``, ``TextIO`` and ``BinaryIO`` annotations
  rejecting the file objects returned by ``tempfile.NamedTemporaryFile``,
  ``tempfile.SpooledTemporaryFile`` and (on Windows) ``tempfile.TemporaryFile``
  (PR by @N1d1as) (#677)
- Fixed ``Annotated[Any, ...]`` crashing with ``TypeError`` and forward references
  wrapped in ``Annotated`` or ``TypeAliasType`` silently skipping type checking (#678)
- Fixed ``type[...]`` with a ``NewType`` argument raising ``TypeError`` instead of checking the class against the supertype. (#679)


Improved Documentation
----------------------

- Clarified how to check every item in a collection and how direct ``check_type()``
  calls differ from instrumented functions. The default remains ``FIRST_ITEM``. (#516)
- Documented how to check structured NumPy arrays with a custom checker. (#517)


v4.7.0
======

- Added type checking of the contents of ``ChainMap``, ``defaultdict`` and
  ``OrderedDict`` annotations; the key and value types were previously ignored, and a
  plain ``dict`` was accepted for any of them
  (#574; PR by @RavSinghChandan)

- Added type checking of ``Pattern`` and ``Match`` annotations; the ``str``/``bytes``
  argument was previously ignored, so ``Pattern[str]`` accepted a pattern compiled from
  bytes, and neither was checked against the wrong kind of object
  (#576; PR by @RavSinghChandan)

- Added type checking of the contents of ``Counter`` annotations; the key type was
  previously ignored, and a plain ``dict`` was accepted as a ``Counter``
  (#575; PR by @RavSinghChandan)

- Added type checking of the contents of dictionary view annotations
  (``KeysView``, ``ValuesView`` and ``ItemsView``); the item types were previously
  ignored
  (#573; PR by @RavSinghChandan)

- Added support for checking ``TypeIs`` return values as booleans
  (#616; PR by @Skytuhua)

- Fixed PEP 604 unions inside ``type[...]`` bypassing the union checker, causing
  unions containing ``Any`` to reject valid classes and losing per-member errors
  for other unions
  (#592; PR by @vitalivo)

- Fixed ``set`` and ``typing.Set`` annotations accepting ``frozenset`` and other
  abstract set implementations that are not instances of ``set``
  (#594; PR by @jakezwang)

- Fixed non-parametrized type aliases wrapped in ``Annotated`` skipping type
  checking, including aliases whose values have their own ``Annotated`` metadata
  (#610; PR by @jwalith4418-Mj)

- Fixed ``@typechecked`` silently skipping checks when an annotation refers to a
  nonlocal bound to a falsy value (such as a class whose metaclass defines ``__bool__``)
  (#643; PR by @feiiiiii5)

- Fixed PyCharm flagging every argument of a ``@typechecked`` function as unexpected
  (#553; PR by @tony1233200)

- Fixed empty ``NamedTuple`` annotations accepting unrelated tuple instances
  (#614; PR by @parijat1222q)

- Fixed ``check_return_type()`` raising a bare ``KeyError: 'return'`` when used
  inside a function without a return annotation; it now skips the check, matching
  how ``check_argument_types()`` treats unannotated parameters
  (#609; PR by @feiiiiii5)

- Fixed a false ``TypeCheckError`` (or a leaked ``ValueError`` from a custom
  ``__eq__``) when checking a callable whose keyword-only parameters have default
  values, caused by comparing the default to ``Parameter.empty`` with ``==`` instead
  of ``is`` (#608; PR by @feiiiiii5)

v4.6.1
======

- Fixed documentation builds failing on references to removed typing APIs and older
  typing object kinds by adding a legacy Python documentation inventory
  (#612; PR by @parijat1222q)

- Fixed ``ReadOnly`` (:pep:`705`) qualifiers on ``TypedDict`` items being left
  unwrapped, which caused the item's value type to skip type checking entirely
  (#571; PR by @jaideeppyne)

v4.6.0
======

- Added support for type checking against the PEP 661 ``sentinel`` type (built-in on
  Python 3.15 and available on ``typing_extensions`` for earlier Pythons)
- Added the ``typeguard-packages-ignore`` option (``--typeguard-packages-ignore`` on the
  command line) to the pytest plugin to exclude specific packages from type checking
  (#523)
- Added recognition of wildcard imports from ``typing`` and ``typing_extensions`` in the
  import hook/instrumenter
  (#489; PR by @ShipitAndPray)
- Fixed compatibility with Python 3.15
  (#554; PR by @hrnciar)
- Fixed an assignment expression against an annotated name (``x: int``, then
  ``if (x := ...)``) being instrumented as an unpacking target, which raised
  ``TypeError`` for a non-iterable value and silently replaced an iterable value with
  ``list(value)``
  (#557)
- Fixed false positive when checking a class against ``type[SomeProtocol]`` where the
  protocol declares non-``ClassVar`` (instance) attributes; only ``ClassVar`` members
  are now required on the class itself
  (#499)
- Fixed ``Literal`` checks depending on the order of the arguments, where a ``bool``
  would not match if an ``==`` equal ``int`` came first (``Literal[1, True]`` rejected
  ``True``, but ``Literal[True, 1]`` accepted it)
  (#566; PR by @uttam12331)
- Fixed the import hook/instrumenter erasing the subscript of an empty tuple annotation
  (``tuple[()]``) down to a bare ``tuple``, causing any tuple (including non-empty ones)
  to pass the check
  (#565; PR by @chuenchen309)
- Dropped support for Python 3.9

v4.5.2
======

- Fixed ``IndexError`` raised from ``check_signature_compatible`` when the subject
  method has no positional parameters
  (#550; PR by @HackedRico)

v4.5.1
======

- Fixed iterable unpacking incorrectly calculating the cut-off offset of the item list
  when assigning remaining values to the star variable
  (#546)

v4.5.0
======

- Restored the ``check_argument_types()`` and ``check_return_type()`` functions that
  were dropped in v3.0.0, for users who want more fine-grained control over run-time
  type checking (#437)
- Added support for ``extra_items`` in ``TypedDict``, allowing users to specify
  the types for the values of "leftover" keys in a typed dict (keys that weren't
  explicitly defined in the ``TypedDict`` subclass)
  (#538)
- Fixed ``NameError`` when evaluating forward references on Python 3.14
  (#536; PR by @dionhaefner)
- Fixed protocol check incorrectly rejecting inherited classmethods and staticmethods
  (#539)
- Fixed missing ``TypeCheckError`` when checking ``TypedDict`` with ``Required[...]``
  annotations
  (#533; PR by @dionhaefner)
- Fixed type aliases (e.g. ``type Foo = list[int]``) not being resolved during type
  checking (#526)
- Fixed type-checked assignments to a single tuple target (e.g. ``x, = ("foo",)``)
  falsely raising ``TypeCheckedError``
  (#535)

v4.4.4
======

- Fixed ``IndexError`` when using ``@typechecked`` on more than one function with the
  same name under certain circumstances
  (#527)
- Fixed ``TypeError`` during type checking when the value to check is a parametrized
  generic class
  (#526)

v4.4.3
======

- Fixed ``@typechecked`` unable to find the target function or method if it or the
  containing class had PEP 695 type parameters on them
  (#500)
- Fixed handling of union types on Python 3.14
  (#522)
- Fixed ``__type_params__`` getting lost when a function is instrumented

v4.4.2
======

- Fixed ``TypeCheckError`` in unpacking assignment involving properties of a parameter
  of the function (#506;
  regression introduced in v4.4.1)
- Fixed display of module name for forward references
  (#492; PR by @JelleZijlstra)
- Fixed ``TypeError`` when using an assignment expression
  (#510; PR by @JohannesK71083)
- Fixed ``ValueError: no signature found for builtin`` when checking against a protocol
  and a matching attribute in the subject is a built-in function
  (#504)

v4.4.1
======

- Dropped Python 3.8 support
- Changed the signature of ``typeguard_ignore()`` to be compatible with
  ``typing.no_type_check()`` (PR by @jolaf)
- Avoid creating reference cycles when type checking uniontypes and classes
- Fixed checking of variable assignments involving tuple unpacking
  (#486)
- Fixed ``TypeError`` when checking a class against ``type[Self]``
  (#481)
- Fixed checking of protocols on the class level (against ``type[SomeProtocol]``)
  (#498)
- Fixed ``Self`` checks in instance/class methods that have positional-only arguments
- Fixed explicit checks of PEP 604 unions against ``types.UnionType``
  (#467)
- Fixed checks against annotations wrapped in ``NotRequired`` not being run unless the
  ``NotRequired`` is a forward reference
  (#454)

v4.4.0
======

- Added proper checking for method signatures in protocol checks
  (#465)
- Fixed basic support for intersection protocols
  (#490; PR by @antonagestam)

v4.3.0
======

- Added support for checking against static protocols
- Fixed some compatibility problems when running on Python 3.13
  (#460; PR by @JelleZijlstra)
- Fixed test suite incompatibility with pytest 8.2
  (#461)
- Fixed pytest plugin crashing on pytest version older than v7.0.0 (even if it's just
  present) (#343)

v4.2.1
======

- Fixed missing ``typing_extensions`` dependency for Python 3.12
  (#444)
- Fixed deprecation warning in the test suite on Python 3.13
  (#444)

v4.2.0
======

- Added support for specifying options for the pytest plugin via pytest config files
  (#440)
- Avoid creating reference cycles when type checking unions (PR by Shantanu)
- Fixed ``Optional[...]`` being removed from the AST if it was located within a
  subscript (#442)
- Fixed ``TypedDict`` from ``typing_extensions`` not being recognized as one
  (#443)
- Fixed ``typing`` types (``dict[str, int]``, ``List[str]``, etc.) not passing checks
  against ``type`` or ``Type``
  (#432, PR by Yongxin Wang)
- Fixed detection of optional fields (``NotRequired[...]``) in ``TypedDict`` when using
  forward references (#424)
- Fixed mapping checks against Django's ``MultiValueDict``
  (#419)

v4.1.5
======

- Fixed ``Callable`` erroneously rejecting a callable that has the requested amount of
  positional arguments but they have defaults
  (#400)
- Fixed a regression introduced in v4.1.4 where the elements of ``Literal`` got quotes
  removed from them by the AST transformer
  (#399)

v4.1.4
======

- Fixed ``AttributeError`` where the transformer removed elements from a PEP 604 union
  (#384)
- Fixed ``AttributeError: 'Subscript' object has no attribute 'slice'`` when
  encountering an annotation with a subscript containing an ignored type (imported
  within an ``if TYPE_CHECKING:`` block)
  (#397)
- Fixed type checking not being skipped when the target is a union (PEP 604 or
  ``typing.Union``) where one of the elements is an ignored type (shadowed by an
  argument, variable assignment or an ``if TYPE_CHECKING`` import)
  (#394,
  #395)
- Fixed type checking of class instances created in ``__new__()`` in cases such as enums
  where this method is already invoked before the class has finished initializing
  (#398)

v4.1.3
======

- Dropped Python 3.7 support
- Fixed ``@typechecked`` optimization causing compilation of instrumented code to fail
  when any block was left empty by the AST transformer (eg ``if`` or
  ``try`` / ``except`` blocks)
  (#352)
- Fixed placement of injected typeguard imports with respect to ``__future__`` imports
  and module docstrings (#385)

v4.1.2
======

- Fixed ``Any`` being removed from a subscript that still contains other elements
  (#373)

v4.1.1
======

- Fixed ``suppress_type_checks()`` causing annotated variable assignments to always
  assign ``None`` (#380)

v4.1.0
======

- Added support for passing a tuple as ``expected_type`` to ``check_type()``, making it
  more of a drop-in replacement for ``isinstance()``
  (#371)
- Fixed regression where ``Literal`` inside a ``Union`` had quotes stripped from its
  contents, thus typically causing ``NameError`` to be raised when run
  (#372)

v4.0.1
======

- Fixed handling of ``typing_extensions.Literal`` on Python 3.8 and 3.9 when
  ``typing_extensions>=4.6.0`` is installed
  (#363; PR by Alex Waygood)
- Fixed ``NameError`` when generated type checking code references an imported name from
  a method (#362)
- Fixed docstrings disappearing from instrumented functions
  (#359)
- Fixed ``@typechecked`` failing to instrument functions when there are more than one
  function within the same scope
  (#355)
- Fixed ``frozenset`` not being checked
  (#367)

v4.0.0
======

- No changes

v4.0.0rc6
=========

- Fixed ``@typechecked`` optimization causing compilation of instrumented code to fail
  when an ``if`` block was left empty by the AST transformer
  (#352)
- Fixed the AST transformer trying to parse the second argument of ``typing.Annotated``
  as a forward reference (#353)

v4.0.0rc5
=========

- Added ``InstrumentationWarning`` to the public API
- Changed ``@typechecked`` to skip instrumentation in optimized mode, as in typeguard
  2.x
- Avoid type checks where the types in question are shadowed by local variables
- Fixed instrumentation using ``typing.Optional`` without a subscript when the subscript
  value was erased due to being an ignored import
- Fixed ``TypeError: isinstance() arg 2 must be a type or tuple of types`` when
  instrumented code tries to check a value against a naked (``str``, not ``ForwardRef``)
  forward reference
- Fixed instrumentation using the wrong "self" type in the ``__new__()`` method

v4.0.0rc4
=========

- Fixed imports guarded by ``if TYPE_CHECKING:`` when used with subscripts
  (``SomeType[...]``) being replaced with ``Any[...]`` instead of just ``Any``
- Fixed instrumentation inadvertently mutating a function's annotations on Python 3.7
  and 3.8
- Fixed ``Concatenate[...]`` in ``Callable`` parameters causing ``TypeError`` to be
  raised
- Fixed type checks for ``*args`` or ``**kwargs`` not being suppressed when their types
  are unusable (guarded by ``if TYPE_CHECKING:`` or otherwise)
- Fixed ``TypeError`` when checking against a generic ``NewType``
- Don't try to check types shadowed by argument names (e.g.
  ``def foo(x: type, type: str): ...``)
- Don't check against unions where one of the elements is ``Any``

v4.0.0rc3
=========

- Fixed ``typing.Literal`` subscript contents being evaluated as forward references
- Fixed resolution of forward references in type aliases

v4.0.0rc2
=========

- The ``.pyc`` files now use a version-based optimization suffix in the file names so as
  not to cause the interpreter to load potentially faulty/incompatible cached bytecode
  generated by older versions
- Fixed typed variable positional and keyword arguments causing compilation errors on
  Python 3.7 and 3.8
- Fixed compilation error when a type annotation contains a type guarded by
  ``if TYPE_CHECKING:``

v4.0.0rc1
=========

- **BACKWARD INCOMPATIBLE** ``check_type()`` no longer uses the global configuration.
  It now uses the default configuration values, unless overridden with an explicit
  ``config`` argument.
- **BACKWARD INCOMPATIBLE** Removed ``CallMemo`` from the API
- **BACKWARD INCOMPATIBLE** Required checkers to use the configuration from
  ``memo.config``, rather than the global configuration
- Added keyword arguments to ``@typechecked``, allowing users to override settings on a
  per-function basis
- Added support for using ``suppress_type_checks()`` as a decorator
- Added support for type checking against nonlocal classes defined within the same
  parent function as the instrumented function
- Changed instrumentation to statically copy the function annotations to avoid having to
  look up the function object at run time
- Improved support for avoiding type checks against imports declared in
  ``if TYPE_CHECKING:`` blocks
- Fixed ``check_type`` not returning the passed value when checking against ``Any``, or
  when type checking is being suppressed
- Fixed ``suppress_type_checks()`` not ending the suppression if the context block
  raises an exception
- Fixed checking non-dictionary objects against a ``TypedDict`` annotation
  (PR by Tolker-KU)

v3.0.2
======

- Improved warnings by ensuring that they target user code and not Typeguard internal
  code
- Fixed ``warn_on_error()`` not showing where the type violation actually occurred
- Fixed local assignment to ``*args`` or ``**kwargs`` being type checked incorrectly
- Fixed ``TypeError`` on ``check_type(..., None)``
- Fixed unpacking assignment not working with a starred variable (``x, *y = ...``) in
  the target tuple
- Fixed variable multi-assignment (``a = b = c = ...``) being type checked incorrectly

v3.0.1
======

- Improved the documentation
- Fixed assignment unpacking (``a, b = ...``) being checked incorrectly
- Fixed ``@typechecked`` attempting to instrument wrapper decorators such as
  ``@contextmanager`` when applied to a class
- Fixed ``py.typed`` missing from the wheel when not building from a git checkout

v3.0.0
======

- **BACKWARD INCOMPATIBLE** Dropped the ``argname``, ``memo``, ``globals`` and
  ``locals`` arguments from ``check_type()``
- **BACKWARD INCOMPATIBLE** Removed the ``check_argument_types()`` and
  ``check_return_type()`` functions (use ``@typechecked`` instead)
- **BACKWARD INCOMPATIBLE** Moved ``install_import_hook`` to be directly importable
  from the ``typeguard`` module
- **BACKWARD INCOMPATIBLE** Changed the checking of collections (list, set, dict,
  sequence, mapping) to only check the first item by default. To get the old behavior,
  set ``typeguard.config.collection_check_strategy`` to
  ``CollectionCheckStrategy.ALL_ITEMS``
- **BACKWARD INCOMPATIBLE** Type checking failures now raise
  ``typeguard.TypeCheckError`` instead of ``TypeError``
- Dropped Python 3.5 and 3.6 support
- Dropped the deprecated profiler hook (``TypeChecker``)
- Added a configuration system
- Added support for custom type checking functions
- Added support for PEP 604 union types (``X | Y``) on all Python versions
- Added support for generic built-in collection types (``list[int]`` et al) on all
  Python versions
- Added support for checking arbitrary ``Mapping`` types
- Added support for the ``Self`` type
- Added support for ``typing.Never`` (and ``typing_extensions.Never``)
- Added support for ``Never`` and ``NoReturn`` in argument annotations
- Added support for ``LiteralString``
- Added support for ``TypeGuard``
- Added support for the subclassable ``Any`` on Python 3.11 and ``typing_extensions``
- Added the possibility to have the import hook instrument all packages
- Added the ``suppress_type_checks()`` context manager function for temporarily
  disabling type checks
- Much improved error messages showing where the type check failed
- Made it possible to apply ``@typechecked`` on top of ``@classmethod`` /
  ``@staticmethod`` (PR by jacobpbrugh)
- Changed ``check_type()`` to return the passed value, so it can be used (to an extent)
  in place of ``typing.cast()``, but with run-time type checking
- Replaced custom implementation of ``is_typeddict()`` with the implementation from
  ``typing_extensions`` v4.1.0
- Emit ``InstrumentationWarning`` instead of raising ``RuntimeError`` from the pytest
  plugin if modules in the target package have already been imported
- Fixed ``TypeError`` when checking against ``TypedDict`` when the value has mixed types
  among the extra keys (PR by biolds)
- Fixed incompatibility with ``typing_extensions`` v4.1+ on Python 3.10 (PR by David C.)
- Fixed checking of ``Tuple[()]`` on Python 3.11 and ``tuple[()]`` on Python 3.9+
- Fixed integers 0 and 1 passing for ``Literal[False]`` and ``Literal[True]``,
  respectively
- Fixed type checking of annotated variable positional and keyword arguments (``*args``
  and ``**kwargs``)
- Fixed checks against ``unittest.Mock`` and derivatives being done in the wrong place

v2.13.3
=======

- Fixed ``TypeError`` when using typeguard within ``exec()`` (where ``__module__`` is ``None``)
  (PR by Andy Jones)
- Fixed ``TypedDict`` causing ``TypeError: TypedDict does not support instance and class checks``
  on Python 3.8 with standard library (not ``typing_extensions``) typed dicts

v2.13.2
=======

- Fixed ``typing_extensions`` being imported unconditionally on Python < 3.9
  (bug introduced in 2.13.1)

v2.13.1
=======

- Fixed ``@typechecked`` replacing abstract properties with regular properties
- Fixed any generic type subclassing ``Dict`` being mistakenly checked as ``TypedDict`` on
  Python 3.10

v2.13.0
=======

- Added support for returning ``NotImplemented`` from binary magic methods (``__eq__()`` et al)
- Added support for checking union types (e.g. ``Type[Union[X, Y]]``)
- Fixed error message when a check against a ``Literal`` fails in a union on Python 3.10
- Fixed ``NewType`` not being checked on Python 3.10
- Fixed unwarranted warning when ``@typechecked`` is applied to a class that contains unannotated
  properties
- Fixed ``TypeError`` in the async generator wrapper due to changes in ``__aiter__()`` protocol
- Fixed broken ``TypeVar`` checks – variance is now (correctly) disregarded, and only bound types
  and constraints are checked against (but type variable resolution is not done)

v2.12.1
=======

- Fixed ``AttributeError`` when ``__code__`` is missing from the checked callable (PR by epenet)

v2.12.0
=======

- Added ``@typeguard_ignore`` decorator to exclude specific functions and classes from
  runtime type checking (PR by Claudio Jolowicz)

v2.11.1
=======

- Fixed compatibility with Python 3.10

v2.11.0
=======

- Added support for type checking class properties (PR by Ethan Pronovost)
- Fixed static type checking of ``@typechecked`` decorators (PR by Kenny Stauffer)
- Fixed wrong error message when type check against a ``bytes`` declaration fails
- Allowed ``memoryview`` objects to pass as ``bytes`` (like MyPy does)
- Shortened tracebacks (PR by prescod)

v2.10.0
=======

- Added support for Python 3.9 (PR by Csergő Bálint)
- Added support for nested ``Literal``
- Added support for ``TypedDict`` inheritance (with some caveats; see the user guide on that for
  details)
- An appropriate ``TypeError`` is now raised when encountering an illegal ``Literal`` value
- Fixed checking ``NoReturn`` on Python < 3.8 when ``typing_extensions`` was not installed
- Fixed import hook matching unwanted modules (PR by Wouter Bolsterlee)
- Install the pytest plugin earlier in the test run to support more use cases
  (PR by Wouter Bolsterlee)

v2.9.1
======

- Fixed ``ImportError`` on Python < 3.8 when ``typing_extensions`` was not installed

v2.9.0
======

- Upped the minimum Python version from 3.5.2 to 3.5.3
- Added support for ``typing.NoReturn``
- Added full support for ``typing_extensions`` (now equivalent to support of the ``typing`` module)
- Added the option of supplying ``check_type()`` with globals/locals for correct resolution of
  forward references
- Fixed erroneous ``TypeError`` when trying to check against non-runtime ``typing.Protocol``
  (skips the check for now until a proper compatibility check has been implemented)
- Fixed forward references in ``TypedDict`` not being resolved
- Fixed checking against recursive types

v2.8.0
======

- Added support for the ``Mock`` and ``MagicMock`` types (PR by prescod)
- Added support for ``typing_extensions.Literal`` (PR by Ryan Rowe)
- Fixed unintended wrapping of untyped generators (PR by prescod)
- Fixed checking against bound type variables with ``check_type()`` without a call memo
- Fixed error message when checking against a ``Union`` containing a ``Literal``

v2.7.1
======

- Fixed ``@typechecked`` returning ``None`` when called with ``always=True`` and Python runs in
  optimized mode
- Fixed performance regression introduced in v2.7.0 (the ``getattr_static()`` call was causing a 3x
  slowdown)

v2.7.0
======

- Added support for ``typing.Protocol`` subclasses
- Added support for ``typing.AbstractSet``
- Fixed the handling of ``total=False`` in ``TypedDict``
- Fixed no error reported on unknown keys with ``TypedDict``
- Removed support of default values in ``TypedDict``, as they are not supported in the spec

v2.6.1
======

- Fixed import errors when using the import hook and trying to import a module that has both a
  module docstring and ``__future__`` imports in it
- Fixed ``AttributeError`` when using ``@typechecked`` on a metaclass
- Fixed ``@typechecked`` compatibility with built-in function wrappers
- Fixed type checking generator wrappers not being recognized as generators
- Fixed resolution of forward references in certain cases (inner classes, function-local classes)
- Fixed ``AttributeError`` when a class has contains a variable that is an instance of a class
  that has a ``__call__()`` method
- Fixed class methods and static methods being wrapped incorrectly when ``@typechecked`` is applied
  to the class
- Fixed ``AttributeError`` when ``@typechecked`` is applied to a function that has been decorated
  with a decorator that does not properly wrap the original (PR by Joel Beach)
- Fixed collections with mixed value (or key) types raising ``TypeError`` on Python 3.7+ when
  matched against unparametrized annotations from the ``typing`` module
- Fixed inadvertent ``TypeError`` when checking against a type variable that has constraints or
  a bound type expressed as a forward reference

v2.6.0
======

- Added a :pep:`302` import hook for annotating functions and classes with ``@typechecked``
- Added a pytest plugin that activates the import hook
- Added support for ``typing.TypedDict``
- Deprecated ``TypeChecker`` (will be removed in v3.0)

v2.5.1
======

- Fixed incompatibility between annotated ``Iterable``, ``Iterator``, ``AsyncIterable`` or
  ``AsyncIterator`` return types and generator/async generator functions
- Fixed ``TypeError`` being wrapped inside another TypeError (PR by russok)

v2.5.0
======

- Added yield type checking via ``TypeChecker`` for regular generators
- Added yield, send and return type checking via ``@typechecked`` for regular and async generators
- Silenced ``TypeChecker`` warnings about async generators
- Fixed bogus ``TypeError`` on ``Type[Any]``
- Fixed bogus ``TypeChecker`` warnings when an exception is raised from a type checked function
- Accept a ``bytearray`` where ``bytes`` are expected, as per `python/typing#552`_
- Added policies for dealing with unmatched forward references
- Added support for using ``@typechecked`` as a class decorator
- Added ``check_return_type()`` to accompany ``check_argument_types()``
- Added Sphinx documentation

.. _python/typing#552: https://github.com/python/typing/issues/552

v2.4.1
======

- Fixed broken packaging configuration

v2.4.0
======

- Added :pep:`561` support
- Added support for empty tuples (``Tuple[()]``)
- Added support for ``typing.Literal``
- Make getting the caller frame faster (PR by Nick Sweeting)

v2.3.1
======

- Fixed thread safety issue with the type hints cache (PR by Kelsey Francis)

v2.3.0
======

- Added support for ``typing.IO`` and derivatives
- Fixed return type checking for coroutine functions
- Dropped support for Python 3.4

v2.2.2
======

- Fixed false positive when checking a callable against the plain ``typing.Callable`` on Python 3.7

v2.2.1
======

- Argument type annotations are no longer unioned with the types of their default values, except in
  the case of ``None`` as the default value (although PEP 484 still recommends against this)
- Fixed some generic types (``typing.Collection`` among others) producing false negatives on
  Python 3.7
- Shortened unnecessarily long tracebacks by raising a new ``TypeError`` based on the old one
- Allowed type checking against arbitrary types by removing the requirement to supply a call memo
  to ``check_type()``
- Fixed ``AttributeError`` when running with the pydev debugger extension installed
- Fixed getting type names on ``typing.*`` on Python 3.7 (fix by Dale Jung)

v2.2.0
======

- Fixed compatibility with Python 3.7
- Removed support for Python 3.3
- Added support for ``typing.NewType`` (contributed by reinhrst)

v2.1.4
======

- Removed support for backports.typing, as it has been removed from PyPI
- Fixed checking of the numeric tower (complex -> float -> int) according to PEP 484

v2.1.3
======

- Fixed type checks against generic classes

v2.1.2
======

- Fixed leak of function objects (should've used a ``WeakValueDictionary`` instead of
  ``WeakKeyDictionary``)
- Fixed obscure failure of TypeChecker when it's unable to find the function object
- Fixed parametrized ``Type`` not working with type variables
- Fixed type checks against variable positional and keyword arguments

v2.1.1
======

- Fixed formatting of README.rst so it renders properly on PyPI

v2.1.0
======

- Added support for ``typings.Type`` (available in Python 3.5.2+)
- Added a third, ``sys.setprofile()`` based type checking approach (``typeguard.TypeChecker``)
- Changed certain type error messages to display "function" instead of the function's qualified
  name

v2.0.2
======

- More Python 3.6 compatibility fixes (along with a broader test suite)

v2.0.1
======

- Fixed additional Python 3.6 compatibility issues

v2.0.0
======

- **BACKWARD INCOMPATIBLE** Dropped Python 3.2 support
- Fixed incompatibility with Python 3.6
- Use ``inspect.signature()`` in place of ``inspect.getfullargspec``
- Added support for ``typing.NamedTuple``

v1.2.3
======

- Fixed ``@typechecked`` skipping the check of return value type when the type annotation was
  ``None``

v1.2.2
======

- Fixed checking of homogeneous Tuple declarations (``Tuple[bool, ...]``)

v1.2.1
======

- Use ``backports.typing`` when possible to get new features on older Pythons
- Fixed incompatibility with Python 3.5.2

v1.2.0
======

- Fixed argument counting when a class is checked against a Callable specification
- Fixed argument counting when a functools.partial object is checked against a Callable
  specification
- Added checks against mandatory keyword-only arguments when checking against a Callable
  specification

v1.1.3
======

- Gracefully exit if ``check_type_arguments`` can't find a reference to the current function

v1.1.2
======

- Fixed TypeError when checking a builtin function against a parametrized Callable

v1.1.1
======

- Fixed improper argument counting with bound methods when typechecking callables

v1.1.0
======

- Eliminated the need to pass a reference to the currently executing function to
  ``check_argument_types()``

v1.0.2
======

- Fixed types of default argument values not being considered as valid for the argument

v1.0.1
======

- Fixed type hints retrieval being done for the wrong callable in cases where the callable was
  wrapped with one or more decorators

v1.0.0
======

- Initial release
