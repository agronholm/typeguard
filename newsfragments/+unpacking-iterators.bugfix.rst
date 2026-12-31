Fixed unpacking assignments consuming iterators past the first extra item and
replacing them with lists in chained assignments such as ``x, y = z = source``.
