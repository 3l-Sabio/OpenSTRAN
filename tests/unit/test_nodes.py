"""Finding nodes by position, the coordinate array of the nodes, and the
nodes a member is meshed through.

Nodes.find_node looks a point up in an index of grid cells. It must find
the same node as a search of every node: the first one added whose
coordinates are each closer than NODE_SNAP_TOLERANCE to the point.
"""
import itertools
import math

import numpy as np
import pytest

from OpenSTRAN import Model
from OpenSTRAN.Nodes import Nodes
from OpenSTRAN.Units import NODE_SNAP_TOLERANCE

TOL = NODE_SNAP_TOLERANCE


def test_a_point_within_the_tolerance_finds_the_node_in_any_direction():
    # The nodes are spread over many grid cells, and on both sides of zero,
    # so some of the points looked up fall in a neighbouring cell.
    model = Model()
    nodes = [model.nodes.add_node(x, y, z)
             for x, y, z in itertools.product(
                 np.arange(-5, 5)*3.7*TOL + 1.0, (0.0, -120.0), (240.5,))]

    for node in nodes:
        c = node.coordinates
        for dx, dy, dz in itertools.product((-0.9, 0.0, 0.9), repeat=3):
            found = model.nodes.find_node(
                c.x + dx*TOL, c.y + dy*TOL, c.z + dz*TOL)
            assert found is node
    assert len(model.nodes.nodes) == len(nodes)


def test_of_two_nodes_within_the_tolerance_the_first_added_is_found():
    for first_x, second_x in ((0.0, 1.5*TOL), (1.5*TOL, 0.0)):
        model = Model()
        first = model.nodes.add_node(first_x, 0, 0)
        second = model.nodes.add_node(second_x, 0, 0)

        assert second is not first
        assert model.nodes.find_node(0.75*TOL, 0, 0) is first
        assert model.nodes.add_node(0.75*TOL, 0, 0) is first


def test_a_point_at_the_tolerance_is_a_new_node():
    model = Model()
    origin = model.nodes.add_node(0, 0, 0)

    assert model.nodes.find_node(TOL, 0, 0) is None
    assert model.nodes.find_node(0, -TOL, 0) is None
    assert model.nodes.add_node(0, 0, TOL) is not origin
    assert len(model.nodes.nodes) == 2


def test_the_coordinate_array_follows_the_nodes():
    # More nodes than the array's starting capacity.
    model = Model()
    points = [(12.0*k, -3.5*k, k*k/7) for k in range(40)]
    for point in points:
        model.nodes.add_node(*point)
    model.nodes.add_node(*points[3])   # an existing node: no new row

    xyz = model.nodes.coordinate_array()
    assert xyz.shape == (40, 3)
    assert [tuple(row) for row in xyz] == [
        node.coordinates.coordinates for node in model.nodes.nodes.values()]
    with pytest.raises(ValueError):
        xyz[0, 0] = 1.0


def test_a_coordinate_that_is_not_finite_raises():
    model = Model()
    origin = model.nodes.add_node(0, 0, 0)

    for point in ((math.nan, 0, 0), (0, math.inf, 0), (0, 0, -math.inf)):
        with pytest.raises(ValueError, match="must be finite"):
            model.nodes.add_node(*point)
        with pytest.raises(ValueError, match="must be finite"):
            model.nodes.find_node(*point)
    assert list(model.nodes.nodes.values()) == [origin]


def test_nodes_given_to_the_constructor_are_indexed():
    model = Model()
    points = [(12.0*k, -3.5*k, k*k/7) for k in range(20)]
    for point in points:
        model.nodes.add_node(*point)

    nodes = Nodes(count=model.nodes.count, nodes=dict(model.nodes.nodes),
                  loads=model.nodes.loads)
    for node in model.nodes.nodes.values():
        assert nodes.find_node(*node.coordinates.coordinates) is node
    assert [tuple(row) for row in nodes.coordinate_array()] == points


def test_a_member_is_meshed_through_the_nodes_on_its_segment():
    # on_segment and the mesh use the same test: collinear within
    # COLLINEAR_TOLERANCE (1e-7 in off the axis of a 120 in member is), and
    # between the ends.
    model = Model()
    i = model.nodes.add_node(0, 0, 0)
    j = model.nodes.add_node(120, 0, 0)
    i.restraint = [1, 1, 1, 1, 1, 1]
    candidates = [model.nodes.add_node(*point) for point in (
        (30, 0, 0), (60, 1e-7, 0), (90, 1e-3, 0), (125, 0, 0), (-3, 0, 0))]
    member = model.members.add_member(i, j, E=29000.0, A=10.0, Ixx=100.0,
                                      Iyy=100.0, J=50.0, mesh=1)
    on = [member.on_segment(node) for node in candidates]
    assert on == [True, True, False, False, False]
    for node, is_on in zip(candidates, on):
        if not is_on:
            node.restraint = [1, 1, 1, 1, 1, 1]
    j.add_load(-1.0, 'force', 'Y')
    model.solve()

    submembers = list(member.submembers.values())
    mesh = [s.node_i for s in submembers] + [submembers[-1].node_j]
    assert mesh == [i, candidates[0], candidates[1], j]
