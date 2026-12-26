"""Whether a type can hold only what the source wrote: bool, a Literal, or a union of
them, with or without None. A text or a number can hold what a person listens to."""

from types import NoneType, UnionType
from typing import Literal, Union, get_args, get_origin


def closed(hint: object, /) -> bool:
    if get_origin(hint) in (Union, UnionType):
        return all(each is NoneType or closed(each) for each in get_args(hint))
    return hint is bool or get_origin(hint) is Literal
