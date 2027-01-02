from collections.abc import Sequence

from .Member import Member
from .Nodes import Nodes
from .Node import Node
from .Database.Shape import Shape
from .Validation import flags, member_bracing, number, positive, whole

from dataclasses import dataclass, field, asdict
import math

from typing import Any


@dataclass(slots=True)
class Members():
    """Container class for managing member (element) objects.

    Parameters:
        nodes (Nodes): Reference to the global Nodes collection.
        count (int): Number of members added to the collection.
        members (dict[int, Member]): Mapping of member ID to Member object.
    """
    nodes: Nodes
    count: int = 0
    members: dict[int, Member] = field(default_factory=dict[int, Member])

    def properties(self) -> dict[str, Any]:
        """Return the dataclass properties as a dictionary.

        Returns:
            dict[str, Any]: Dictionary of this instance's fields.
        """
        return asdict(self)

    def add_member(
        self,
        node_i: Node,
        node_j: Node,
        i_release: Sequence[int] | None = None,
        j_release: Sequence[int] | None = None,
        E: float = 29000.0,
        Ixx: float = 88.6,
        Iyy: float = 2.36,
        A: float = 4.16,
        G: float = 12000.0,
        J: float = 0.0704,
        mesh: int = 50,
        bracing: str | Sequence[float] = "continuous",
        shape: Shape | None = None,
        rotation: float = 0.0,
    ) -> Member:
        """Add a member to the model.

        Args:
            node_i (Node): Start node of the member.
            node_j (Node): End node of the member.
            i_release (list[int] | None, optional): start node end releases
                as six 0/1 flags. Defaults to None, which releases nothing.
            j_release (list[int] | None, optional): end node end releases
                as six 0/1 flags. Defaults to None, which releases nothing.
            E (float, optional): Young's modulus in ksi. Defaults to 29000.0.
            Ixx (float, optional): Moment of inertia about the strong axis in
                in^4. Defaults to 88.6.
            Iyy (float, optional): Moment of inertia about the weak axis in
                in^4. Defaults to 2.36.
            A (float, optional): Cross-sectional area in in^2. Defaults to
                4.16.
            G (float, optional): Shear modulus in ksi. Defaults to 12000.0.
            J (float, optional): Polar moment of inertia in in^4. Defaults to
                0.0704.
            mesh (int, optional): Number of discretizations per member.
                Defaults to 50.
            bracing (str | list[float], optional): Bracing type (e.g.,
                "continuous") or a list of brace locations along the span in
                inches. Defaults to "continuous".
            shape (Shape | None, optional): Shape class with section
                properties. Defaults to None.
            rotation (float, optional): Rotation of the section about local x,
                in degrees; positive turns local y toward local z. Defaults
                to 0.

        Returns:
            Member: The created Member instance.

        Raises:
            TypeError: If an argument has the wrong type, for example a shape
                label string instead of a Shape.
            ValueError: If a node is not part of this model or both ends are
                the same node, a section property is not a finite number
                greater than zero, mesh is less than 1, a release is not six
                0s and 1s, bracing is not one of the names above or
                increasing locations between the member's ends, or rotation
                is not finite.

        Example:

            >>> from OpenSTRAN import Model, Shape
            >>> model = Model()
            >>> N1 = model.nodes.add_node(0, 0, 0)
            >>> N2 = model.nodes.add_node(120, 0, 0)
            >>> M1 = model.members.add_member(N1, N2, shape=Shape("W12X14"))
            >>> M1.length
            120.0
        """
        for end, node in (("node_i", node_i), ("node_j", node_j)):
            if not isinstance(node, Node):
                raise TypeError(f"{end} must be a node, not {node!r}.")
            if self.nodes.nodes.get(node.node_ID) is not node:
                raise ValueError(
                    f"{end}, node {node.node_ID}, is not part of this model: "
                    "add nodes with model.nodes.add_node.")
        if node_i is node_j:
            raise ValueError(
                "A member must connect two different nodes, not node "
                f"{node_i.node_ID} to itself.")

        i_release = [0, 0, 0, 0, 0, 0] if i_release is None \
            else flags(i_release, "i_release")
        j_release = [0, 0, 0, 0, 0, 0] if j_release is None \
            else flags(j_release, "j_release")

        if isinstance(shape, str):
            raise TypeError(
                f"shape must be a Shape, such as Shape({shape!r}), not a "
                "string.")
        if shape is not None and not isinstance(shape, Shape):
            raise TypeError(f"shape must be a Shape or None, not {shape!r}.")
        if shape is not None:
            for column in ("Ix", "Iy", "A", "J"):
                if getattr(shape, column) is None:
                    raise ValueError(
                        f"Shape {shape.shape} has no {column} in the AISC "
                        "database, so it cannot give a member its section "
                        "properties.")
            Ixx = shape.Ix
            Iyy = shape.Iy
            A = shape.A
            J = shape.J

        E, G, A = positive(E, "E"), positive(G, "G"), positive(A, "A")
        Ixx, Iyy = positive(Ixx, "Ixx"), positive(Iyy, "Iyy")
        J = positive(J, "J")
        mesh = whole(mesh, "mesh", 1)
        rotation = number(rotation, "rotation")
        c_i, c_j = node_i.coordinates, node_j.coordinates
        bracing = member_bracing(bracing, math.dist(
            (c_i.x, c_i.y, c_i.z), (c_j.x, c_j.y, c_j.z)))

        self.count += 1
        member = Member(
            self.nodes,
            node_i,
            node_j,
            i_release,
            j_release,
            E,
            Ixx,
            Iyy,
            A,
            G,
            J,
            mesh,
            bracing,
            shape,
            rotation
        )

        self.members[self.count] = member
        return member
