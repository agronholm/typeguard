from __future__ import annotations

import sys
from datetime import date
from typing import NoReturn

from typing_extensions import NotRequired, Required, TypedDict

if sys.version_info >= (3, 11):
    from typing import Never
else:
    from typing_extensions import Never

from typeguard import check_argument_types


class OptionalUser(TypedDict):
    user: "NotRequired[MissingUser]"  # noqa: F821, UP037


class RequiredUser(TypedDict, total=False):
    user: "Required[MissingUser]"  # noqa: F821, UP037


def foo(x: int, /, y: str, *args: bool, z: bytes, **kwargs: int) -> None:
    check_argument_types()


def never_called_noreturn(x: NoReturn) -> None:
    check_argument_types()


def never_called_never(x: Never) -> None:
    check_argument_types()


def date_fn(date: date) -> None:
    check_argument_types()
