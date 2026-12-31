Fixed ``Callable`` annotations containing an unpacked tuple or ``TypeVarTuple``
(:pep:`646`), like ``Callable[[*Ts], None]``, being checked as if the unpacked part was
a single argument, which rejected callables taking any other number of arguments
(PR by @SupremusMA)
