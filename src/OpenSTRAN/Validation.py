"""Validation checks for the public API's inputs.

A wrong type raises TypeError and a bad value raises ValueError. Each error
returns a message that names the invalid input (``what``) and the value given.
"""
from collections.abc import Sequence
import math
from numbers import Integral, Real
from typing import Any, cast

import numpy as np

# The named bracing configurations of a member (see Member.bracing).
BRACING = ('continuous', 'quarter', 'third', 'midspan')


def _listed(options: tuple[object, ...]) -> str:
    """The options as "'a', 'b' or 'c'"."""
    names = [repr(option) for option in options]
    return ", ".join(names[:-1]) + " or " + names[-1]


def choice(value: object, what: str, options: tuple[object, ...]) -> None:
    """One of ``options``, which are strings (and None, if None is one of
    them): anything else that is not a string raises TypeError."""
    if value in options:
        return
    if not isinstance(value, str):
        raise TypeError(
            f"{what} must be {_listed(options)}, not {value!r}.")
    raise ValueError(f"{what} must be {_listed(options)}, not {value!r}.")


def node_coordinates(x: object, y: object, z: object) -> None:
    """The three coordinates of a node, finite numbers."""
    if any(isinstance(c, bool) or not isinstance(c, Real) for c in (x, y, z)):
        raise TypeError(
            "The coordinates of a node must be numbers, not "
            f"({x!r}, {y!r}, {z!r}).")
    if not all(math.isfinite(c) for c in (x, y, z)):   # type: ignore[arg-type]
        raise ValueError(
            f"The coordinates of a node must be finite, not ({x}, {y}, {z}).")


def number(value: object, what: str) -> float:
    """A finite real number (not a bool), as a float."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{what} must be a number, not {value!r}.")
    if not math.isfinite(value):
        raise ValueError(f"{what} must be finite, not {value!r}.")
    return float(value)


def positive(value: object, what: str) -> float:
    """A finite real number greater than zero, as a float."""
    x = number(value, what)
    if not x > 0:
        raise ValueError(f"{what} must be greater than zero, not {value!r}.")
    return x


def percentage(value: object, what: str) -> float:
    """A location along a member, as a percentage of its length: a number
    from 0 to 100."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{what} must be a number, not {value!r}.")
    location = float(value)
    if not 0 <= location <= 100:
        raise ValueError(
            f"{what} must be between 0 and 100 (percent of the member "
            f"length), not {value!r}.")
    return location


def whole(value: object, what: str, minimum: int) -> int:
    """An integer (not a bool) of at least ``minimum``."""
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise TypeError(f"{what} must be a whole number, not {value!r}.")
    if value < minimum:
        raise ValueError(
            f"{what} must be at least {minimum}, not {value!r}.")
    return int(value)


def boolean(value: object, what: str) -> bool:
    """True or False, also given as a NumPy bool or the integer 0 or 1."""
    if isinstance(value, (bool, np.bool_)) or (
            isinstance(value, Integral) and value in (0, 1)):
        return bool(cast(object, value))
    raise TypeError(f"{what} must be True or False, not {value!r}.")


def flags(value: object, what: str) -> list[int]:
    """Six 0s and 1s, one for each degree of freedom of a node, given as a
    list, tuple or NumPy array, as a list."""
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if not isinstance(value, (list, tuple)):
        raise TypeError(
            f"{what} must be a list of six 0s and 1s, for [Ux, Uy, Uz, "
            f"phi_x, phi_y, phi_z], not {value!r}.")
    items = cast(Sequence[Any], value)
    if len(items) != 6 or any(v not in (0, 1) for v in items):
        raise ValueError(
            f"{what} must be six 0s and 1s, for [Ux, Uy, Uz, phi_x, phi_y, "
            f"phi_z], not {value!r}.")
    return [int(v) for v in items]


def member_bracing(value: object, length: float) -> str | list[float]:
    """The bracing of a member of the given length: one of ``BRACING``, or
    brace locations (inches from node i) that increase and lie between the
    member's ends, as a list."""
    if isinstance(value, str):
        if value not in BRACING:
            raise ValueError(
                "bracing must be 'continuous', 'quarter', 'third', 'midspan' "
                f"or a list of brace locations along the member, not "
                f"{value!r}.")
        return value
    if not isinstance(value, (list, tuple)):
        raise TypeError(
            "bracing must be a name, such as 'continuous', or a list of "
            f"brace locations, not {value!r}.")
    items = cast(Sequence[object], value)
    locations = [number(x, "A bracing location") for x in items]
    if (any(not 0 < x < length for x in locations)
            or any(b <= a for a, b in zip(locations, locations[1:]))):
        raise ValueError(
            "bracing locations must increase and lie between the ends of "
            f"the member (0 to {length:g} in), not {list(items)!r}.")
    return locations
