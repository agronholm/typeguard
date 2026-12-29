API reference
=============

.. module:: typeguard

Type checking
-------------

.. autofunction:: check_argument_types

.. autofunction:: check_return_type

.. autofunction:: check_type

.. autofunction:: is_type_compatible

.. autofunction:: functions_compatible

.. autoclass:: CheckSignature

.. autoclass:: NoBool

.. autodecorator:: typechecked

Import hook
-----------

.. autofunction:: install_import_hook

.. autoclass:: TypeguardFinder
    :members:

.. autoclass:: ImportHookManager
    :members:

Configuration
-------------

.. data:: config
   :type: TypeCheckConfiguration

   The global configuration object.

   Used by :func:`@typechecked <.typechecked>` and :func:`.install_import_hook`, and
   notably **not used** by :func:`.check_type`.

.. autoclass:: TypeCheckConfiguration
   :members:

.. autoclass:: CollectionCheckStrategy

.. autoclass:: Unset

.. autoclass:: ForwardRefPolicy

.. autofunction:: warn_on_error

Custom checkers
---------------

.. autofunction:: check_type_internal

.. autofunction:: load_plugins

.. data:: checker_lookup_functions
   :type: list[Callable[[Any, Tuple[Any, ...], Tuple[Any, ...]], Optional[Callable[[Any, Any, Tuple[Any, ...], TypeCheckMemo], Any]]]]

   A list of callables that are used to look up a checker callable for an annotation.

.. autoclass:: TypeCheckMemo
    :members:

Type check suppression
----------------------

.. autodecorator:: typeguard_ignore

.. autofunction:: check_mock_specs

.. autofunction:: suppress_type_checks

Exceptions and warnings
-----------------------

.. autoexception:: InstrumentationWarning

.. autoexception:: TypeCheckError

.. autoexception:: TypeCheckWarning

.. autoexception:: TypeHintWarning
