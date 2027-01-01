"""Unit conventions for OpenSTRAN.

The library does not convert units. Values passed into the library must match
the reference unit system until the library is made unit agnostic.

The reference units match the shape database:

* Lengths (node coordinates, brace locations, displacements): inches
* Forces (concentrated loads, reactions): kips
* Distributed loads: kips per inch
* Moments (nodal moments, member moments, reaction moments): kip-inches
* Section and material properties: inches and ksi

Load locations along a member are given as a percentage of its length.

The constants below, except ``COLUMN_LEAN`` and ``LOAD_SNAP_FRACTION``, are the
only values in the library that depend on the unit of length. They are sized
for inches.
"""

# Nodes closer together than this, along every axis, are the same node.
NODE_SNAP_TOLERANCE: float = 1.2e-5  # in

# A node is on a member's line when the cross product of the member vector and
# the vector to the node is smaller than this. The cross product is an area.
COLLINEAR_TOLERANCE: float = 1.44e-4  # in^2

# A member that leans from global Y by less than this fraction of its height
# has the local axes of a vertical one. Just above 1%, so that rounding cannot
# decide the axes of a member that leans exactly 1:100.
COLUMN_LEAN: float = 0.01001

# A load placed within this fraction of a member's length of a node on the
# member is moved to that node, and the mesh leaves out its own nodes that
# close to another.
LOAD_SNAP_FRACTION: float = 1e-4

# Spacing of the brace points assumed for continuous bracing.
CONTINUOUS_BRACE_SPACING: float = 12.0  # in (1-foot)
