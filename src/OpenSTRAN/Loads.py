from collections.abc import Iterator
from dataclasses import dataclass
import os
from typing import TYPE_CHECKING
import warnings

from .Units import LOAD_SNAP_FRACTION, NODE_SNAP_TOLERANCE
from .Validation import number, percentage

if TYPE_CHECKING:
    # Nodes and members add their loads here, so these modules import this
    # one; the names are needed only for the annotations.
    from .Member import Member
    from .Node import Node

# Warnings name the first line outside the package that led to them.
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__)) + os.sep


class SnapWarning(UserWarning):
    """A load was moved to a node within ``LOAD_SNAP_FRACTION`` of the
    member length of where it was placed."""


@dataclass(frozen=True, slots=True, eq=False)
class NodalLoad:
    """A force or moment applied to a node along a global axis.

    Parameters:
        node (Node): The loaded node.
        magnitude (float): In kips for a force, kip-inches for a moment.
        kind (str): 'force' or 'moment'.
        direction (str): Global axis, 'X', 'Y' or 'Z'.
    """
    node: Node
    magnitude: float
    kind: str
    direction: str


@dataclass(frozen=True, slots=True, eq=False)
class PointLoad:
    """A concentrated force on a member, applied to the node at its location.

    Parameters:
        member (Member): The loaded member.
        magnitude (float): In kips.
        direction (str): Global ('X', 'Y', 'Z') or member local ('x', 'y',
            'z') axis.
        location (float): Position along the span where the load is
            applied, as a percentage (0-100%).
        node (Node): The node at the location.
    """
    member: Member
    magnitude: float
    direction: str
    location: float
    node: Node


@dataclass(frozen=True, slots=True, eq=False)
class DistributedLoad:
    """A linearly varying distributed force on part of a member.

    Parameters:
        member (Member): The loaded member.
        w1, w2 (float): Intensities at the start and end of the load, in
            kips per inch.
        direction (str): Global ('X', 'Y', 'Z') or member local ('x', 'y',
            'z') axis.
        loc1, loc2 (float): Start and end of the load along the span, where
            it is applied, as percentages (0-100%).
        node1, node2 (Node): The nodes at the start and end of the load.
    """
    member: Member
    w1: float
    w2: float
    direction: str
    loc1: float
    loc2: float
    node1: Node
    node2: Node


type Load = NodalLoad | PointLoad | DistributedLoad


class Loads:
    """The loads applied to a model, kept as ``Model.loads``.

    Loads are added with ``add_nodal_load``, ``add_point_load`` and
    ``add_distributed_load``, or with ``Node.add_load``,
    ``Member.add_point_load`` and ``Member.add_distributed_load``, which call
    them. They are kept in the order they were added, and each solve builds
    the force vector and the span loads of the submembers from them.
    ``clear`` removes them all.

    Not a dataclass: nodes refer to it, so ``dataclasses.asdict`` of a node
    would loop between the two.
    """

    def __init__(self) -> None:
        self._loads: list[Load] = []

    def __repr__(self) -> str:
        return (f"<Loads: {len(self.nodal)} nodal, {len(self.point)} point, "
                f"{len(self.distributed)} distributed>")

    def __iter__(self) -> Iterator[Load]:
        """Every load, in the order it was added."""
        return iter(tuple(self._loads))

    def __len__(self) -> int:
        return len(self._loads)

    def clear(self) -> None:
        """Remove every load, for example to load the model differently.

        The nodes that member loads created stay in the model.
        """
        self._loads.clear()

    @property
    def nodal(self) -> tuple[NodalLoad, ...]:
        """The nodal loads, in the order they were added."""
        return tuple(x for x in self._loads if isinstance(x, NodalLoad))

    @property
    def point(self) -> tuple[PointLoad, ...]:
        """The point loads on members, in the order they were added."""
        return tuple(x for x in self._loads if isinstance(x, PointLoad))

    @property
    def distributed(self) -> tuple[DistributedLoad, ...]:
        """The distributed loads on members, in the order they were added."""
        return tuple(
            x for x in self._loads if isinstance(x, DistributedLoad))

    def add_nodal_load(
        self, node: Node, magnitude: float, kind: str, direction: str
    ) -> NodalLoad:
        """Add a force or moment to a node of the model.

        ``Node.add_load`` calls this method.

        Args:
            node (Node): A node of this model.
            magnitude (float): In kips for a force, kip-inches for a moment.
            kind (str): 'force' or 'moment'.
            direction (str): Global axis, 'X', 'Y' or 'Z'.

        Returns:
            NodalLoad: The load as recorded.

        Raises:
            TypeError: If the magnitude is not a number.
            ValueError: If the node is not part of this model, the kind or
                direction is not one of those above, or the magnitude is not
                finite.
        """
        if node.loads is not self:
            raise ValueError("The node is not part of this model.")
        if kind not in ('force', 'moment'):
            raise ValueError(
                f"Nodal load kind {kind!r} must be 'force' or 'moment'.")
        if direction not in ('X', 'Y', 'Z'):
            raise ValueError(
                f"Nodal load direction {direction!r} must be a global axis, "
                "'X', 'Y' or 'Z'.")
        magnitude = number(magnitude, "The magnitude of a nodal load")
        load = NodalLoad(node, magnitude, kind, direction)
        self._loads.append(load)
        return load

    def add_point_load(
        self,
        member: Member,
        magnitude: float,
        direction: str,
        location: float
    ) -> PointLoad:
        """Add a concentrated force to a member of the model.

        The force is applied to the node at its location, which is created
        (see ``Member.add_node``) if no node is there. A node within
        ``LOAD_SNAP_FRACTION`` of the member length takes the load instead.
        ``Member.add_point_load`` calls this method.

        Args:
            member (Member): A member of this model.
            magnitude (float): In kips.
            direction (str): Global ('X', 'Y', 'Z') or member local ('x', 'y',
                'z') axis.
            location (float): Position along the span as a percentage
                (0-100%).

        Returns:
            PointLoad: The load as recorded, at the location where it is
            applied.

        Raises:
            TypeError: If the magnitude or location is not a number.
            ValueError: If the member is not part of this model, the
                direction is not one of those above, the magnitude is not
                finite, or the location is not between 0 and 100. No node is
                created.

        Warns:
            SnapWarning: If the load is moved to a nearby node.
        """
        self._check_member_load(member, direction)
        magnitude = number(magnitude, "The magnitude of a point load")
        location = percentage(location, "The location of a point load")
        near, applied = _snap(member, location)
        _warn_if_moved(member, "The point load", location, near, applied)
        node = near if near is not None else member.add_node(location)
        load = PointLoad(member, magnitude, direction, applied, node)
        self._loads.append(load)
        return load

    def add_distributed_load(
        self,
        member: Member,
        w1: float,
        w2: float,
        direction: str,
        loc1: float,
        loc2: float
    ) -> DistributedLoad:
        """Add a linearly varying distributed force to part of a member of
        the model.

        Nodes are created at the start and end of the load (see
        ``Member.add_node``) where there are none, so that the mesh has
        submembers that end there. An end within ``LOAD_SNAP_FRACTION`` of
        the member length of a node is moved to it.
        ``Member.add_distributed_load`` calls this method.

        Args:
            member (Member): A member of this model.
            w1, w2 (float): Intensities at the start and end of the load, in
                kips per inch.
            direction (str): Global ('X', 'Y', 'Z') or member local ('x', 'y',
                'z') axis.
            loc1, loc2 (float): Start and end of the load along the span, as
                percentages (0-100%).

        Returns:
            DistributedLoad: The load as recorded, between the locations
            where it is applied.

        Raises:
            TypeError: If an intensity or location is not a number.
            ValueError: If the member is not part of this model, the
                direction is not one of those above, an intensity is not
                finite, the locations are not in order between 0 and 100, or
                both ends would move to the same node or end up within
                ``LOAD_SNAP_FRACTION`` of the member length of each other.

        Warns:
            SnapWarning: For each end that is moved to a nearby node.
        """
        self._check_member_load(member, direction)
        w1 = number(w1, "The start intensity of a distributed load")
        w2 = number(w2, "The end intensity of a distributed load")
        loc1 = number(loc1, "The start of a distributed load")
        loc2 = number(loc2, "The end of a distributed load")
        if not 0 <= loc1 < loc2 <= 100:
            raise ValueError(
                "A distributed load must start before it ends, between 0 "
                "and 100 (percent of the member length), not from "
                f"{loc1} to {loc2}.")
        near1, applied1 = _snap(member, loc1)
        near2, applied2 = _snap(member, loc2)
        fraction = f"{100*LOAD_SNAP_FRACTION:g}% of the member length"
        if near1 is not None and near1 is near2:
            raise ValueError(
                f"Both ends of the distributed load from {loc1:g}% to "
                f"{loc2:g}% are within {fraction} of node {near1.node_ID}, "
                "so the load would have no length. Apply a point load "
                "there instead.")
        if applied2 - applied1 <= 100*LOAD_SNAP_FRACTION:
            raise ValueError(
                f"The distributed load from {loc1:g}% to {loc2:g}% is too "
                f"short: its ends would be within {fraction} of each other. "
                "Apply a point load instead.")
        _warn_if_moved(member, "The start of the distributed load", loc1,
                       near1, applied1)
        _warn_if_moved(member, "The end of the distributed load", loc2,
                       near2, applied2)
        node1 = near1 if near1 is not None else member.add_node(loc1)
        node2 = near2 if near2 is not None else member.add_node(loc2)
        load = DistributedLoad(member, w1, w2, direction, applied1, applied2,
                               node1, node2)
        self._loads.append(load)
        return load

    def _check_member_load(self, member: Member, direction: str) -> None:
        """Raise ValueError unless the member is part of this model and the
        direction is a global or local axis."""
        if member.nodes.loads is not self:
            raise ValueError("The member is not part of this model.")
        if direction not in ('X', 'Y', 'Z', 'x', 'y', 'z'):
            raise ValueError(
                f"Load direction {direction!r} must be global ('X', 'Y', "
                "'Z') or local ('x', 'y', 'z').")


def _snap(member: Member, location: float) -> tuple[Node | None, float]:
    """The node within ``LOAD_SNAP_FRACTION`` of the member length of a
    location, if any, and the location where a load placed there is
    applied: the node's, if the load moves farther than the node snapping
    tolerance to reach it."""
    near = member.node_near(location)
    if near is None:
        return None, location
    applied = member.location_of(near)
    if abs(applied - location)/100*member.length <= NODE_SNAP_TOLERANCE:
        return near, location
    return near, applied


def _warn_if_moved(
    member: Member, what: str, requested: float, node: Node | None,
    applied: float
) -> None:
    """Warn that a load placed at ``requested`` is applied at a nearby
    node (``_snap``), if it moved."""
    if node is None or applied == requested:
        return
    moved = abs(applied - requested)/100*member.length
    warnings.warn(
        f"{what} at {requested:g}% of the member from node "
        f"{member.node_i.node_ID} to node {member.node_j.node_ID} is applied "
        f"at node {node.node_ID}, at {applied:g}% ({moved:.3g} in away): a "
        f"load within {100*LOAD_SNAP_FRACTION:g}% of the member length of a "
        "node is moved to it, because a shorter submember would make the "
        "stiffness too ill-conditioned to solve accurately.",
        SnapWarning, skip_file_prefixes=(_PACKAGE_DIR,))
