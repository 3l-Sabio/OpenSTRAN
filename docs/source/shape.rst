Shape object
============

The :class:`~OpenSTRAN.Database.Shape.Shape` class is a convenient wrapper for
steel section properties from the built-in shape database. It loads property
values automatically on construction and exposes them as attributes.

Usage
-----

1. Import the class:

   .. testcode::

      from OpenSTRAN import Shape

2. Create an object with a section designation:

   .. testcode::

      s = Shape("W12X14")

3. Access common properties:

   .. testcode::

      weight = s.W
      area = s.A
      inertia_x = s.Ix  # second moment of area about x-axis (strong axis)
      intertia_y = s.Iy # second moment of area about y-axis (weak axis)
      raw = s._props    # database raw mapping

4. Use the generic property dictionary:

   .. testcode::

      all_props = s.properties()

Notes
-----

- Labels are matched whatever their case (``"w12x14"`` finds ``W12X14``), and
  ``shape`` keeps the label as the database writes it. An unknown label
  raises a ``ValueError`` that names the closest labels.
- Numeric-looking values are converted to ``float``; empty strings become ``None``.
- The raw property mapping is available as ``_props`` (dict of lists of str).
