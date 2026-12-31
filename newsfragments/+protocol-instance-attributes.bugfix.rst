Fixed checking against a protocol crashing with ``AttributeError`` or ``TypeError``
when a method is stored on the object itself, such as a function in a module or in an
instance attribute
