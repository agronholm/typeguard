Fixed ``TypeCheckError`` being raised when a binary magic method with a return
annotation other than ``bool``, such as ``__add__()``, returns ``NotImplemented``.
