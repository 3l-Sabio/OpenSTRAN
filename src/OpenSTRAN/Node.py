from collections.abc import Sequence
from dataclasses import dataclass, field, asdict

from .Coordinates import Coordinate
from .Loads import Loads, NodalLoad
from .Validation import flags

from typing import Any


# The restraints that keep the nodes of a two-dimensional model in its plane.
PLANE_RESTRAINTS: dict[str, tuple[int, ...]] = {
    'xy': (0, 0, 1, 1, 1, 0),
    'yz': (1, 0, 0, 0, 1, 1),
    'zx': (0, 1, 0, 1, 0, 1),
}


@dataclass(slots=True)
class Node():
    """A class representing a node in the structural analysis model.

    Created with ``Nodes.add_node``, which checks its inputs; the
    constructor is for the library's own use.

    Parameters:
        coordinates (Coordinate): The coordinate object defining the node's
            position.
        node_ID (int): Unique identifier for the node.
        mesh_node (bool): Indicates if this is a mesh node. Defaults to False.
        restraint (list[int]): List of 6 integers indicating restrained degrees
            of freedom [Ux, Uy, Uz, φx, φy, φz]. Defaults to
            [0, 0, 0, 0, 0, 0].
        plane (str | None): The plane associated with the node. Defaults to
            None.
        loads (Loads | None): The model's loads, to which ``add_load`` adds;
            given by ``Nodes.add_node``. None for a node outside a model.
    """
    coordinates: Coordinate
    node_ID: int
    mesh_node: bool = False
    plane: str | None = None
    restraint: list[int] = field(default_factory=lambda: [0, 0, 0, 0, 0, 0])
    loads: Loads | None = field(
        default=None, kw_only=True, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Set default restraints based on the plane constraint.

        If a plane is specified, sets the appropriate out-of-plane restraints.
        """
        if self.plane in PLANE_RESTRAINTS:
            self.restraint = list(PLANE_RESTRAINTS[self.plane])

    def properties(self) -> dict[str, Any]:
        """Return the dataclass properties as a dictionary.

        Returns:
            dict[str, Any]: Dictionary of this instance's fields.
        """
        return asdict(self)

    def add_restraint(self, restraint: Sequence[int]) -> None:
        """Add restraint to the nodal degrees of freedom.

        Args:
            restraint (list[int]): List of 6 integers (0 or 1) indicating which
                degrees of freedom are restrained. Format:
                [Ux, Uy, Uz, φx, φy, φz], where 1 means restrained and 0 means
                free. Examples:

                * Pinned node: [1, 1, 1, 0, 0, 0]
                * Fixed node: [1, 1, 1, 1, 1, 1]
                * Roller in x-direction: [0, 1, 1, 0, 0, 0]

        Raises:
            TypeError: If restraint is not a list or tuple.
            ValueError: If restraint is not six 0s and 1s.
        """
        self.restraint = flags(
            restraint, f"The restraint of node {self.node_ID}")

    def checked_restraint(self) -> list[int]:
        """The restraint as a list, checked to be six 0s and 1s, since it
        can be assigned or changed in place.

        Raises:
            TypeError: If the restraint is not a list, tuple or array.
            ValueError: If it is not six 0s and 1s.
        """
        c = self.coordinates
        return flags(self.restraint, f"The restraint of node {self.node_ID} "
                     f"at ({c.x:g}, {c.y:g}, {c.z:g})")

    def add_load(self, mag: float, lType: str, direction: str) -> NodalLoad:
        """Add a load to the node.

        The load is recorded in the model's loads (``Model.loads``) and
        applied when the model is solved; see
        :meth:`OpenSTRAN.Loads.Loads.add_nodal_load`.

        Args:
            mag (float): Magnitude of the load. Units are kips for forces and
                kip-in for moments.
            lType (str): Type of load, 'force' or 'moment'.
            direction (str): Direction of the load, a global axis: 'X', 'Y'
                or 'Z'.

        Returns:
            NodalLoad: The load as recorded.

        Raises:
            RuntimeError: If the node was not added to a model with
                ``Nodes.add_node``.
            ValueError: If lType or direction is not one of those above.
        """
        if self.loads is None:
            raise RuntimeError(
                "The node belongs to no model: add nodes with "
                "Nodes.add_node.")
        return self.loads.add_nodal_load(self, mag, lType, direction)
