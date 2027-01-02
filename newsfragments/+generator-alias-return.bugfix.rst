Fixed generator functions whose return annotation is an alias of a generator type
(like ``Numbers = Iterator[int]`` or ``type Numbers = Iterator[int]``) raising
``TypeCheckError`` when they finish, or ``SyntaxError`` for an asynchronous generator
with a bare ``return``.
