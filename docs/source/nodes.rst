Nodes
=====

A model's nodes are kept in its :class:`~OpenSTRAN.Nodes.Nodes` collection,
``model.nodes``. :meth:`~OpenSTRAN.Nodes.Nodes.add_node` returns a
:class:`~OpenSTRAN.Node.Node`, a connection point for members, supports and
loads. Each node has 6 degrees of freedom: 3 translational (Ux, Uy, Uz) and 3
rotational (φx, φy, φz).

A node's displacements and reactions are not stored on the node; they are
read from the results of an analysis, ``results.node(node)`` (see `Results at
a Node`_).

Adding and Finding Nodes
------------------------

.. testcode::

   from OpenSTRAN import Model

   model = Model()
   nodes = model.nodes  # Nodes collection

   # Add nodes at specific coordinates (x, y, z in inches)
   N1 = nodes.add_node(0, 0, 0)      # Node at origin
   N2 = nodes.add_node(120, 0, 0)    # 120 in (10 ft) along X-axis
   N3 = nodes.add_node(120, 96, 0)   # 120 in X, 96 in (8 ft) Y
   N4 = nodes.add_node(0, 96, 0)     # 96 in along Y-axis

:meth:`~OpenSTRAN.Nodes.Nodes.add_node` returns the node already at a
location, rather than a duplicate. Coordinates closer than 1.2e-5 in along
every axis are the same location:

.. testcode::

   print(nodes.add_node(120, 96, 0) is N3)         # True - same object
   print(nodes.add_node(120.000005, 96, 0) is N3)  # True - within tolerance

.. testoutput::

   True
   True

Locate existing nodes by coordinates:

.. testcode::

   # Find node at specific location
   existing_node = nodes.find_node(120, 96, 0)

   if existing_node:
       print(f"Found node {existing_node.node_ID}")
   else:
       print("Node not found")

.. testoutput::

   Found node 3

Restraints
----------

.. testcode::

   # Method 1: Direct assignment
   N1.restraint = [1, 1, 1, 0, 0, 0]  # Pinned: fixed translation, free rotation

   # Method 2: Using add_restraint method
   N2.add_restraint([1, 1, 1, 1, 1, 1])  # Fixed: all DOF restrained

A restraint must be six 0s and 1s. ``add_restraint`` validates it.

Common restraint patterns:

* **Pinned support**: ``[1, 1, 1, 0, 0, 0]`` - Fixed in translation, free in rotation
* **Fixed support**: ``[1, 1, 1, 1, 1, 1]`` - All degrees of freedom restrained
* **Roller X**: ``[0, 1, 1, 0, 0, 0]`` - Free in X, fixed in Y and Z translation
* **Roller Y**: ``[1, 0, 1, 0, 0, 0]`` - Free in Y, fixed in X and Z translation

Nodal Loads
-----------

.. testcode::

   # Add concentrated forces (kips) along the global axes
   N4.add_load(5.0, 'force', 'X')    # 5 kips in X direction
   N4.add_load(-10.0, 'force', 'Y')  # 10 kips downward (negative Y)
   N4.add_load(2.5, 'force', 'Z')    # 2.5 kips in Z direction

   # Add a moment (kip-in)
   N4.add_load(180.0, 'moment', 'Z')  # 180 kip-in (15 kip-ft) moment about Z-axis

Loads on the same node add up. The type must be ``'force'`` or
``'moment'``, and the direction a global axis written in upper case, ``'X'``,
``'Y'`` or ``'Z'``; any other value raises a ``ValueError``.
``N4.add_load(5.0, 'force', 'X')`` is the same as
``model.loads.add_nodal_load(N4, 5.0, 'force', 'X')``.

Plane Constraints
-----------------

When a model has a plane constraint, its nodes automatically receive the
restraints that keep them in the plane:

.. testcode::

   # 2D model in XY plane
   model_2d = Model(plane='xy')

   # Nodes automatically get out-of-plane restraint: [0, 0, 1, 1, 1, 0]
   # Free to move in X and Y and to rotate about Z; restrained in Z and
   # against rotation about X and Y

Available plane constraints:

* ``'xy'``: Free in-plane motion in X-Y, restrained out-of-plane in Z
* ``'yz'``: Free in-plane motion in Y-Z, restrained out-of-plane in X
* ``'zx'``: Free in-plane motion in Z-X, restrained out-of-plane in Y

Numbering, Iteration and Mesh Nodes
-----------------------------------

Nodes are numbered in the order they are added, starting from 1:

.. testcode::

   print(f"N3 is node {N3.node_ID} of {nodes.count}")

   # Iterate through all nodes
   for node_id, node in nodes.nodes.items():
       print(f"Node {node_id}: ({node.coordinates.x}, {node.coordinates.y}, {node.coordinates.z})")

   # Get coordinate arrays
   x_coords = nodes.x
   y_coords = nodes.y
   z_coords = nodes.z

.. testoutput::

   N3 is node 3 of 4
   Node 1: (0, 0, 0)
   Node 2: (120, 0, 0)
   Node 3: (120, 96, 0)
   Node 4: (0, 96, 0)

Internal mesh nodes are created automatically when members are
discretized, at the first solve. Point and distributed loads create mesh
nodes at their locations when they are added, so that the mesh includes
them:

.. testsetup:: mesh

   model = Model()
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)
   N1.restraint = [1, 1, 1, 1, 1, 1]

.. testcode:: mesh

   M1 = model.members.add_member(N1, N2, mesh=10)  # 10 mesh divisions

   # Solving the model meshes the member; mesh nodes are marked with
   # mesh_node=True
   model.solve()
   mesh_count = sum(1 for node in model.nodes.nodes.values() if node.mesh_node)
   print(f"Mesh nodes created: {mesh_count}")

.. testoutput:: mesh

   Mesh nodes created: 9

Results at a Node
-----------------

``model.solve()`` returns the results of the analysis, which give each
node's displacements and reactions:

.. testcode::

   # Connect the nodes with members, so that the model can be solved
   model.members.add_member(N1, N4)
   model.members.add_member(N2, N4)
   model.members.add_member(N4, N3)

   results = model.solve()
   r = results.node(N1)

   # Displacements (inches) and rotations (radians)
   print(f"Node {N1.node_ID} displacements:")
   print(f"  Ux: {r.Ux:.3f} in")
   print(f"  Uy: {r.Uy:.3f} in")
   print(f"  Uz: {r.Uz:.3f} in")
   print(f"  phi_z: {r.phi_z:.5f} rad")

   # Reactions (zero at unrestrained degrees of freedom)
   print(f"Node {N1.node_ID} reactions:")
   print(f"  Rx: {r.Rx:.2f} kips")
   print(f"  Ry: {r.Ry:.2f} kips")
   print(f"  Rz: {r.Rz:.2f} kips")
   print(f"  Rmz: {r.Rmz:.2f} kip-in")

.. testoutput::

   Node 1 displacements:
     Ux: 0.000 in
     Uy: 0.000 in
     Uz: 0.000 in
     phi_z: -0.00065 rad
   Node 1 reactions:
     Rx: -1.04 kips
     Ry: 7.82 kips
     Rz: -0.02 kips
     Rmz: 0.00 kip-in

Degrees of Freedom
------------------

Each node has 6 degrees of freedom:

1. **Ux**: Translation in X direction
2. **Uy**: Translation in Y direction
3. **Uz**: Translation in Z direction
4. **φx**: Rotation about X axis
5. **φy**: Rotation about Y axis
6. **φz**: Rotation about Z axis

The restraint list corresponds to these DOF in order.

Units
-----

* **Coordinates**: inches (in); nodes closer than 1.2e-5 in along every axis
  are the same node (``NODE_SNAP_TOLERANCE`` in ``OpenSTRAN.Units``)
* **Forces**: kips (1000 lbs)
* **Moments**: kip-inches (kip-in) for ``add_load`` and reaction moments
* **Displacements**: inches (in)
* **Rotations**: radians (rad)

Performance Considerations
--------------------------

* :meth:`~OpenSTRAN.Nodes.Nodes.add_node` and
  :meth:`~OpenSTRAN.Nodes.Nodes.find_node` look nodes up in a grid index of
  their positions, so finding a node does not depend on the size of the model
* Mesh nodes are automatically managed during member discretization

See Also
--------

* :class:`OpenSTRAN.Nodes.Nodes` and :class:`OpenSTRAN.Node.Node`: the API
  reference
* :class:`OpenSTRAN.Coordinates.Coordinate`: Coordinate representation
* :class:`OpenSTRAN.Model.Model`: Main model class
* :class:`OpenSTRAN.Results.Results`: Results of an analysis
