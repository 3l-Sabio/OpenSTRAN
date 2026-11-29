from dataclasses import dataclass, field, asdict
import math

import numpy as np

from .Coordinates import Coordinate
from .Loads import Loads
from .Node import Node
from .Units import NODE_SNAP_TOLERANCE

from typing import Any

# The side of a grid cell in the index of node positions, and how far from a
# point find_node looks: past the snap tolerance, so that rounding in the
# division cannot leave out the cell of a node within the tolerance, but less
# than half a cell, so that it looks in at most two cells along each axis.
_CELL = 4*NODE_SNAP_TOLERANCE
_REACH = 1.5*NODE_SNAP_TOLERANCE


def _check_finite(x: float, y: float, z: float) -> None:
    """Raise ValueError unless every coordinate is a finite number."""
    if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        raise ValueError(
            f"The coordinates of a node must be finite, not ({x}, {y}, {z}).")


def _cell(x: float, y: float, z: float) -> tuple[int, int, int]:
    """The grid cell that holds a point."""
    return (math.floor(x/_CELL), math.floor(y/_CELL), math.floor(z/_CELL))


def _cells_near(c: float) -> range:
    """The cell indices, along one axis, that a node within the snap
    tolerance of the coordinate c can be in."""
    return range(math.floor((c - _REACH)/_CELL),
                 math.floor((c + _REACH)/_CELL) + 1)


@dataclass(slots=True)
class Nodes():
    """A container class for managing user-defined node objects in the structural model.

    Parameters:
        plane (str | None): The plane constraint associated with the nodes.
        count (int): The total number of nodes added.
        nodes (dict[int, Node]): Dictionary mapping node IDs to Node objects.
        x (list[float]): List of x-coordinates in inches.
        y (list[float]): List of y-coordinates in inches.
        z (list[float]): List of z-coordinates in inches.
        loads (Loads): The model's loads, to which the nodes, and the
            members that connect them, add their loads.

    Nodes are found by position through an index of grid cells, and their
    coordinates are also kept as an array (``coordinate_array``). Both are
    built from the nodes given to the constructor and updated by
    ``add_node``.
    """
    plane: str | None = None
    count: int = 0
    nodes: dict[int, Node] = field(default_factory=dict[int, Node])
    x: list[float] = field(default_factory=list[float])
    y: list[float] = field(default_factory=list[float])
    z: list[float] = field(default_factory=list[float])
    loads: Loads = field(default_factory=Loads)
    # The nodes in each grid cell, for find_node.
    _cells: dict[tuple[int, int, int], list[Node]] = field(
        default_factory=dict, init=False, repr=False, compare=False)
    # The coordinates of the nodes in node_ID order.
    _xyz: np.ndarray = field(
        default_factory=lambda: np.zeros((16, 3)), init=False, repr=False,
        compare=False)

    def __post_init__(self) -> None:
        """Index the nodes given to the constructor."""
        for node in self.nodes.values():
            self._index(node)

    def _index(self, node: Node) -> None:
        """Add a node to the grid index and the coordinate array."""
        c = node.coordinates
        _check_finite(c.x, c.y, c.z)
        self._cells.setdefault(_cell(c.x, c.y, c.z), []).append(node)
        row = node.node_ID - 1
        while row >= len(self._xyz):
            self._xyz = np.concatenate([self._xyz, np.zeros_like(self._xyz)])
        self._xyz[row] = (c.x, c.y, c.z)

    def properties(self) -> dict[str, Any]:
        """Return the dataclass properties as a dictionary.

        Returns:
            dict[str, Any]: Dictionary of this instance's fields.
        """
        return asdict(self)

    def add_node(self, x: float, y: float, z: float, mesh_node: bool = False) -> Node:
        """Add a node to the model at the specified coordinates.

        Args:
            x (float): x-coordinate in inches.
            y (float): y-coordinate in inches.
            z (float): z-coordinate in inches.
            mesh_node (bool, optional): Whether this is a mesh node. Defaults to False.

        Returns:
            Node: The added or existing node object.

        Raises:
            ValueError: If a coordinate is not a finite number.

        Example:

            >>> N1 = frame.nodes.add_node(0, 0, 0)
            >>> N2 = frame.nodes.add_node(0, 120, 0)
            >>> N3 = frame.nodes.add_node(120, 120, 0)
            >>> N4 = frame.nodes.add_node(120, 0, 0)
        """
        node: Node | None = self.find_node(x, y, z)
        if node is None:
            self.count += 1
            self.x.append(x)
            self.y.append(y)
            self.z.append(z)
            coordinates: Coordinate = Coordinate(x, y, z)
            node = Node(
                coordinates=coordinates,
                node_ID=self.count,
                plane=self.plane,
                mesh_node=mesh_node,
                loads=self.loads
            )
            self.nodes[self.count] = node
            self._index(node)
        return node

    def find_node(self, x: float, y: float, z: float) -> Node | None:
        """Find a node in the model at the specified coordinates.

        Args:
            x (float): x-coordinate in inches.
            y (float): y-coordinate in inches.
            z (float): z-coordinate in inches.

        A node matches if each of its coordinates is closer than
        ``NODE_SNAP_TOLERANCE`` to the given one. If several match, the one
        added first is returned.

        Returns:
            Node | None: The matching node object if found, None otherwise.

        Raises:
            ValueError: If a coordinate is not a finite number.
        """
        _check_finite(x, y, z)
        pointError: float = NODE_SNAP_TOLERANCE

        # Only the grid cells near the point can hold a match.
        found: Node | None = None
        for i in _cells_near(x):
            for j in _cells_near(y):
                for k in _cells_near(z):
                    for node in self._cells.get((i, j, k), ()):
                        x_e: float = node.coordinates.x
                        y_e: float = node.coordinates.y
                        z_e: float = node.coordinates.z
                        if ((x_e - pointError) < x < (x_e + pointError) and (
                            y_e - pointError) < y < (y_e + pointError) and (
                                z_e - pointError) < z < (z_e + pointError)
                                and (found is None
                                     or node.node_ID < found.node_ID)):
                            found = node
        return found

    def coordinate_array(self) -> np.ndarray:
        """The coordinates of the nodes, one row (x, y, z) per node in
        ``node_ID`` order, as a read-only array.

        Returns:
            np.ndarray: A (count x 3) array, in inches.
        """
        view = self._xyz[:self.count]
        view.flags.writeable = False
        return view
