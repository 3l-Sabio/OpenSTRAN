Members
=======

A model's members are kept in its :class:`~OpenSTRAN.Members.Members`
collection, ``model.members``. :meth:`~OpenSTRAN.Members.Members.add_member`
returns a :class:`~OpenSTRAN.Member.Member`, a structural element between two
nodes that carries loads through axial, shear and moment forces. Members are
divided into submembers for the analysis when the model is first solved.

Adding Members
--------------

.. testcode::

   from OpenSTRAN import Model
   from OpenSTRAN import Shape

   model = Model()
   members = model.members  # Members collection

   # Create nodes
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)
   N1.restraint = [1, 1, 1, 1, 1, 1]  # fixed
   N2.restraint = [0, 1, 1, 0, 0, 0]  # roller

   # Using the shape database
   shape = Shape("W12X14")  # Standard steel section
   M1 = members.add_member(N1, N2, shape=shape)

``add_member`` raises a ``ValueError`` if a section property is not a positive
number, ``mesh`` is less than 1, a release is not six 0s and 1s, the bracing is
not one of its names or increasing locations between the member's ends,
``rotation`` is not finite, or both ends are the same node or a node of another
model; nothing is added. ``shape`` takes a ``Shape``, not a string of the AISC
manual label.

Shapes
^^^^^^

.. testsetup:: shapes

   model = Model()
   members = model.members
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)

.. testcode:: shapes

   from OpenSTRAN import Shape

   # Common steel sections
   w14x30 = Shape("W14X30")
   w12x14 = Shape("W12X14")
   tube = Shape("HSS2X2X1/4")

   # Access properties
   print(f"Area: {w14x30.A} in²")
   print(f"Ix: {w14x30.Ix} in⁴")
   print(f"Iy: {w14x30.Iy} in⁴")

.. testoutput:: shapes

   Area: 8.85 in²
   Ix: 291.0 in⁴
   Iy: 19.6 in⁴

.. testcode:: shapes

   # An unknown label raises a ValueError that names the closest labels
   shapes = ["W8X10", "W10X12", "W12X14", "W14X22", "HSS2X2X1/4", "W12X15"]

   for shape_name in shapes:
       try:
           shape = Shape(shape_name)
       except ValueError as error:
           print(error)  # Unknown shape 'W12X15'. Did you mean W12X14, W12X16, W12X19?
           continue
       M = members.add_member(N1, N2, shape=shape)
       print(f"Added {shape.shape}: A={shape.A:.2f} in²")

.. testoutput:: shapes

   Added W8X10: A=2.96 in²
   Added W10X12: A=3.54 in²
   Added W12X14: A=4.16 in²
   Added W14X22: A=6.49 in²
   Added HSS2X2X1/4: A=1.51 in²
   Unknown shape 'W12X15'. Did you mean W12X14, W12X16, W12X19?

Custom Properties
^^^^^^^^^^^^^^^^^

.. testsetup:: custom

   model = Model()
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)
   N1.restraint = [1, 1, 1, 1, 0, 0]
   N2.restraint = [0, 1, 1, 0, 0, 0]

.. testcode:: custom

   M2 = model.members.add_member(
       N1, N2,
       E=29000,      # ksi
       A=10.0,       # in²
       Ixx=100.0,    # in⁴
       Iyy=50.0,     # in⁴
       G=12000,      # ksi
       J=5.0         # in⁴
   )

   # Define custom rectangular section
   b = 12.0   # width (in)
   h = 24.0   # height (in)
   A = b * h
   Ixx = b * h**3 / 12    # strong axis
   Iyy = h * b**3 / 12    # weak axis
   J = 0.5 * (b + h) * min(b, h)**3  # approximate torsional

   M3 = model.members.add_member(N1, N2, A=A, Ixx=Ixx, Iyy=Iyy, J=J)

When no shape is specified, the properties of a W12X14 are used for any
property not given: E = 29000 ksi, G = 12000 ksi, A = 4.16 in², Ixx = 88.6
in⁴, Iyy = 2.36 in⁴ and J = 0.0704 in⁴.

Local Axes
----------

Local loads, end releases and member forces refer to the member's local axes:

* **x** runs from the start node to the end node.
* **y** is the direction in which the strong axis (``Ixx``) resists loads. It
  points as close to global Y as possible.
* **z** completes the right-handed set.

For a column, y points along global -X instead. A member is a column if it
leans 1% of its height or less, so a column slightly out of plumb has the same
axes as a plumb one.

``rotation`` turns the section about x, in degrees. A positive rotation turns
y toward z.

.. testsetup:: axes

   model = Model()
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(0, 120, 0)
   N1.restraint = [1, 1, 1, 1, 1, 1]

.. testcode:: axes

   # A column whose strong axis resists loads along global Z
   M1 = model.members.add_member(N1, N2, shape=Shape("W12X14"), rotation=90)

   N2.add_load(1.0, 'force', 'X')
   N2.add_load(1.0, 'force', 'Z')
   top = model.solve().node(N2)
   print(f"Ux = {top.Ux:.3f} in, Uz = {top.Uz:.3f} in")

.. testoutput:: axes

   Ux = 8.416 in, Uz = 0.224 in

End Releases
------------

Members can have different end releases each end to create hinges that idealize pinned behavior and/or slip connections.
Boundary conditions at each member end consist of a list of six degrees of freedom: [Ux, Uy, Uz, φx, φy, φz].
By default, the all member end releases are restrained: [0, 0, 0, 0, 0, 0]. Each degree of freedom may be released by replacing the corresponding degree of freedom with a 1:

.. testsetup:: releases

   model = Model()
   members = model.members
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)

.. testcode:: releases

   # Fixed-fixed (default)
   M1 = members.add_member(N1, N2)

   # Pinned-fixed (release moments about major and minor axes)
   M2 = members.add_member(N1, N2, i_release=[0,0,0,0,1,1])

   # Fixed-pinned (release moments about major and minor axes)
   M3 = members.add_member(N1, N2, j_release=[0,0,0,0,1,1])

   # Pinned-pinned (release moments about major and minor axes)
   M4 = members.add_member(N1, N2, i_release=[0,0,0,0,1,1], j_release=[0,0,0,0,1,1])

   # Pinned-fixed (release moments about minor axis)
   M5 = members.add_member(N1, N2, i_release=[0,0,0,0,1,0])

   # Pinned-fixed (release moments about major axis)
   M6 = members.add_member(N1, N2, i_release=[0,0,0,0,0,1])

   # torsion released-fixed
   M7 = members.add_member(N1, N2, i_release=[0,0,0,1,0,0])

Member Discretization
---------------------

Members are automatically divided into submembers when the model is first
solved, so that the nodes created by loads are part of the mesh. The
default is 50 submembers; more slow the analysis, fewer find the
displacements at fewer points (see `Performance Notes`_).
``M1.add_node(50)`` adds a node at midspan, or returns the node already
there; added before the first solve, it becomes part of the mesh, and its
displacements can be read from the results.

.. testsetup:: mesh

   model = Model()
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)
   N1.restraint = [1, 1, 1, 1, 0, 0]
   N2.restraint = [0, 1, 1, 0, 0, 0]

.. testcode:: mesh

   # Create member with 4 submembers
   M1 = model.members.add_member(N1, N2, mesh=4)
   print(f"Member length: {M1.length:.1f} inches")

   model.solve()
   print(f"Number of submembers: {M1.count}")

   # Access individual submembers
   for sub_id, submember in M1.submembers.items():
       print(f"Submember {sub_id}: {submember.length:.2f} inches")

.. testoutput:: mesh

   Member length: 120.0 inches
   Number of submembers: 4
   Submember 1: 30.00 inches
   Submember 2: 30.00 inches
   Submember 3: 30.00 inches
   Submember 4: 30.00 inches

Lateral Bracing and Cb
----------------------

Members can have different lateral bracing configurations affecting buckling:

.. testsetup:: bracing

   model = Model()
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)
   N1.restraint = [1, 1, 1, 1, 0, 0]
   N2.restraint = [0, 1, 1, 0, 0, 0]

.. testcode:: bracing

   # Continuous bracing (default)
   M1 = model.members.add_member(N1, N2, bracing="continuous")

   # Quarter-point bracing
   M2 = model.members.add_member(N1, N2, bracing="quarter")

   # Third-point bracing
   M3 = model.members.add_member(N1, N2, bracing="third")

   # Midspan bracing
   M4 = model.members.add_member(N1, N2, bracing="midspan")

   # Custom bracing locations (distance from the start node in inches)
   M5 = model.members.add_member(N1, N2, bracing=[30, 60, 90])

The lateral-torsional buckling coefficient Cb is calculated from the moments
of an analysis, with the member's bracing:

.. testsetup:: cb

   model = Model()
   N1 = model.nodes.add_node(0, 0, 0)
   N2 = model.nodes.add_node(120, 0, 0)
   N1.restraint = [1, 1, 1, 1, 0, 0]
   N2.restraint = [0, 1, 1, 0, 0, 0]
   M1 = model.members.add_member(N1, N2, bracing="midspan")
   M1.add_distributed_load(-1/12, -1/12, 'Y', 0, 100)

.. testcode:: cb

   results = model.solve()

   # Calculate Cb for buckling analysis
   cb_value = results.member(M1).calculate_Cb()
   print(f"Cb coefficient: {cb_value:.3f}")

.. testoutput:: cb

   Cb coefficient: 1.299

Known issue: Cb can be too high, which overstates the buckling strength,
because every unbraced span uses the largest moment of the whole member. Cb is
also computed from moments interpolated linearly between mesh nodes. It is
wrong when a quarter point of an unbraced span falls on a mesh node, and it
raises an ``IndexError`` for a member whose start node has the larger
coordinates, for ``bracing=[]``, or for a member shorter than 18 in with the
default ``'continuous'`` bracing. A member with no major-axis moment gives
``nan``, with a ``RuntimeWarning``.

Member Loads
------------

.. testcode::

   # Distributed load along member
   M1.add_distributed_load(-1/12, -1/12, 'Y', 0, 100)  # 1 kip/ft (1/12 kip/in) downward

   # Point load at specific location
   M1.add_point_load(-5.0, 'Y', 50)  # 5 kips downward at midspan

Moments are applied to nodes with ``Node.add_load``.
Member loads are recorded in the model's loads (``model.loads``) and applied
each time the model is solved. Directions are global (``'X'``, ``'Y'``,
``'Z'``) or local to the member (``'x'``, ``'y'``, ``'z'``); any other value
raises a ``ValueError``. ``M1.add_point_load(-5.0, 'Y', 50)`` is the same as
``model.loads.add_point_load(M1, -5.0, 'Y', 50)``.

Locations are percentages of the member length, from 0 to 100. A load within 0.01% of the
member length of a node on the member is moved to that node, with a
``SnapWarning``.

Iterating Through Members
-------------------------

.. testcode::

   # Access all members
   for member_id, member in members.members.items():
       print(f"Member {member_id}: {member.length:.1f} inches")

   # Get member count
   print(f"Total members: {members.count}")

.. testoutput::

   Member 1: 120.0 inches
   Total members: 1

Results of a Member
-------------------

``model.solve()`` returns the results of the analysis, which give each
member's internal forces along its span and the end forces of its
submembers:

.. testcode::

   results = model.solve()
   member = results.member(M1)

   # Internal forces at a location along the span, in percent
   print(f"Moment at midspan: {member.moment(50):.2f} kip-in")
   print(f"Shear at quarter span: {member.shear(25):.2f} kips")

   # End forces of the first submember, (i end, j end)
   sub = member.submembers[0]
   axial = sub.forces['axial']
   shear = sub.forces['shear']
   moment = sub.forces['major axis moments']

   print(f"Axial force: {axial[0]:.2f} kips")
   print(f"Shear force: {shear[0]:.2f} kips")
   print(f"Moment: {moment[0]:.2f} kip-in")

.. testoutput::

   Moment at midspan: -168.75 kip-in
   Shear at quarter span: 7.19 kips
   Axial force: 0.00 kips
   Shear force: 9.69 kips
   Moment: 262.50 kip-in

See the Results section of the model documentation for the other values.

Units
-----

* **Length**: inches (in) for node coordinates, brace locations, section dimensions and member ``length``
* **Force**: kips
* **Distributed load**: kips per inch
* **Moment**: kip-inches
* **Stress/Modulus**: ksi (1000 psi)
* **Area**: in²; **moments of inertia**: in⁴

Performance Notes
-----------------

* Higher mesh values slow analysis. Internal forces are exact between mesh
  nodes, but displacements (and so ``Uy_max``) are found only at nodes, and
  second-order results and Cb depend on the mesh
* Submembers are created when the model is first solved

See Also
--------

* :class:`OpenSTRAN.Members.Members` and :class:`OpenSTRAN.Member.Member`:
  the API reference
* :class:`OpenSTRAN.Submember.SubMember`: Individual submember class
* :class:`OpenSTRAN.Database.Shape.Shape`: Cross-section database
* :class:`OpenSTRAN.Model.Model`: Main model class
* :class:`OpenSTRAN.Results.MemberResult`: Results of a member
