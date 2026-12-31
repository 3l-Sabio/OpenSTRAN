"""The loads of a model, kept as Model.loads and applied at each solve.

Each test builds its own model, mostly a cantilever along X fixed at the
origin, in kips and inches.
"""
import dataclasses
import math
import warnings

import pytest

from OpenSTRAN import Model, SnapWarning
from OpenSTRAN.Coordinates import Coordinate
from OpenSTRAN.Loads import DistributedLoad, Loads, NodalLoad, PointLoad
from OpenSTRAN.Node import Node

L = 120.0     # in
E = 29000.0   # ksi
I = 100.0     # in^4
P = 2.0       # kips


def test_loads_are_recorded_as_given():
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)

    added = [
        tip.add_load(-P, 'force', 'Y'),
        member.add_distributed_load(-0.1, -0.2, 'z', 25, 75),
        member.add_point_load(P, 'X', 50),
        tip.add_load(10.0, 'moment', 'Z'),
    ]

    loads = model.loads
    assert loads is model.nodes.loads
    assert list(loads) == added   # each method returns the load it recorded
    assert [type(load) for load in loads] == [
        NodalLoad, DistributedLoad, PointLoad, NodalLoad]
    force, moment = loads.nodal
    assert force.node is tip
    assert (force.magnitude, force.kind, force.direction) == (
        -P, 'force', 'Y')
    assert moment.node is tip
    assert (moment.magnitude, moment.kind, moment.direction) == (
        10.0, 'moment', 'Z')
    (point,) = loads.point
    assert point.member is member
    assert point.node is model.nodes.find_node(L/2, 0, 0)
    assert (point.magnitude, point.direction, point.location) == (P, 'X', 50)
    (span,) = loads.distributed
    assert span.member is member
    assert (span.w1, span.w2, span.direction, span.loc1, span.loc2) == (
        -0.1, -0.2, 'z', 25, 75)
    with pytest.raises(dataclasses.FrozenInstanceError):
        force.magnitude = 0.0  # type: ignore[misc]


def test_solving_twice_gives_identical_results():
    # Each solve builds the force vector and the span loads afresh, so no
    # load is applied twice.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(
        base, tip, E=E, Ixx=I, Iyy=I, J=50.0, mesh=4)
    tip.add_load(-P, 'force', 'Y')
    tip.add_load(-10.0, 'moment', 'X')
    member.add_point_load(-P, 'Z', 50)
    member.add_distributed_load(-0.1, -0.05, 'Y', 0, 100)

    first = model.solve()
    second = model.solve()

    assert first.node(base).Ry == pytest.approx(P + 0.075*L)
    assert first.node(base).Rz == pytest.approx(P)
    assert first.node(base).Rmx == pytest.approx(10.0)
    for node in model.nodes.nodes.values():
        assert second.node(node) == first.node(node)
    for a, b in zip(first.member(member).submembers,
                    second.member(member).submembers, strict=True):
        assert dict(b.forces) == dict(a.forces)
        assert (b.w_major, b.w_minor) == (a.w_major, a.w_minor)


def test_clearing_the_loads_lets_the_model_take_new_ones():
    # add_load adds to the loads already on a node, so a script that loads
    # the model differently removes them first.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)
    tip.add_load(-P, 'force', 'Y')
    first = model.solve()

    # The load set itself cannot be replaced: the nodes keep adding to it.
    with pytest.raises(AttributeError):
        model.loads = Loads()  # type: ignore[misc]
    model.loads.clear()
    assert len(model.loads) == 0
    tip.add_load(-2*P, 'force', 'Z')
    second = model.solve()

    assert first.node(base).Ry == pytest.approx(P)
    assert first.node(base).Rz == pytest.approx(0.0, abs=1e-9)
    assert second.node(base).Ry == pytest.approx(0.0, abs=1e-9)
    assert second.node(base).Rz == pytest.approx(2*P)
    assert second.node(tip).Uz == pytest.approx(-2*P*L**3/(3*E*I))


def test_point_load_in_a_local_direction():
    # A cantilever inclined in the XY plane, with local x along (0.6, 0.8)
    # and local y along (-0.8, 0.6), loaded at the tip across its axis.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(72.0, 96.0, 0)   # 120 in long
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=2)
    member.add_point_load(-P, 'y', 100)

    results = model.solve()
    deflection = P*L**3/(3*E*I)   # along local -y
    assert results.node(base).Rx == pytest.approx(-0.8*P)
    assert results.node(base).Ry == pytest.approx(0.6*P)
    assert results.node(base).Rmz == pytest.approx(P*L)
    assert results.node(tip).Ux == pytest.approx(0.8*deflection)
    assert results.node(tip).Uy == pytest.approx(-0.6*deflection)
    assert results.member(member).submembers[0].forces['axial'] == \
        pytest.approx((0.0, 0.0), abs=1e-9)


@pytest.mark.parametrize("load", ["point", "distributed"])
@pytest.mark.parametrize("end, direction, axis", [
    ((72.0, 96.0, 0.0), 'y', (-0.8, 0.6, 0.0)),   # inclined in XY
    ((72.0, 96.0, 0.0), 'z', (0.0, 0.0, 1.0)),
    ((0.0, L, 0.0), 'y', (-1.0, 0.0, 0.0)),       # vertical
    ((0.0, L, 0.0), 'z', (0.0, 0.0, 1.0)),
    ((0.0, 0.0, L), 'y', (0.0, 1.0, 0.0)),        # along Z
    ((0.0, 0.0, L), 'z', (-1.0, 0.0, 0.0)),
])
def test_a_load_in_a_local_direction_acts_along_that_axis(
        end: tuple[float, float, float], direction: str,
        axis: tuple[float, float, float], load: str):
    # ``axis`` is the local direction in global X, Y, Z. The two moments of
    # inertia differ, so bending about the wrong axis fails.
    Iyy = 20.0
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(*end)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=Iyy, mesh=4)
    EI = E*(I if direction == 'y' else Iyy)
    if load == "point":
        member.add_point_load(P, direction, 100)
        deflection = P*L**3/(3*EI)
    else:
        member.add_distributed_load(P/L, P/L, direction, 0, 100)
        deflection = P*L**3/(8*EI)   # wL^4/8EI

    results = model.solve()
    r, d = results.node(base), results.node(tip)
    assert [r.Rx, r.Ry, r.Rz] == pytest.approx(
        [-P*a for a in axis], abs=1e-9)
    assert [d.Ux, d.Uy, d.Uz] == pytest.approx(
        [deflection*a for a in axis], abs=1e-9)


def test_an_unknown_load_direction_raises_before_creating_nodes():
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)

    with pytest.raises(ValueError, match='global'):
        member.add_point_load(-P, 'Q', 50)
    with pytest.raises(ValueError, match='global'):
        member.add_distributed_load(-0.1, -0.1, 'Q', 25, 75)
    with pytest.raises(ValueError, match='global'):
        model.loads.add_point_load(member, -P, 'Q', 50)
    with pytest.raises(ValueError, match='global'):
        model.loads.add_distributed_load(member, -0.1, -0.1, 'Q', 25, 75)
    assert len(model.nodes.nodes) == 2
    assert len(model.loads) == 0


def test_an_unknown_nodal_load_kind_or_direction_raises():
    # These used to be applied as a force ('Moment') or dropped ('y', and
    # the default direction of add_load, which is now required).
    model = Model()
    tip = model.nodes.add_node(L, 0, 0)

    with pytest.raises(ValueError, match="'force' or 'moment'"):
        tip.add_load(10.0, 'Moment', 'Z')
    with pytest.raises(ValueError, match="'X', 'Y' or 'Z'"):
        tip.add_load(-P, 'force', 'y')
    with pytest.raises(ValueError, match="'force' or 'moment'"):
        model.loads.add_nodal_load(tip, 10.0, 'Moment', 'Z')
    with pytest.raises(ValueError, match="'X', 'Y' or 'Z'"):
        model.loads.add_nodal_load(tip, -P, 'force', 'y')
    with pytest.raises(TypeError):
        tip.add_load(-P)  # type: ignore[call-arg]
    assert len(model.loads) == 0


def test_loads_added_through_the_model_match_the_member_and_node_methods():
    # model.loads.add_* create the nodes at a member load's location and
    # extents, as the member methods do: without the nodes at its extents,
    # a partial distributed load gives wrong moments within the span.
    models = []
    for through_loads in (False, True):
        model = Model()
        base = model.nodes.add_node(0, 0, 0)
        tip = model.nodes.add_node(L, 0, 0)
        base.restraint = [1, 1, 1, 1, 1, 1]
        member = model.members.add_member(
            base, tip, E=E, Ixx=I, Iyy=I, J=50.0, mesh=4)
        if through_loads:
            model.loads.add_distributed_load(
                member, -0.1, -0.05, 'Y', 15, 55)
            model.loads.add_point_load(member, P, 'z', 80)
            model.loads.add_nodal_load(tip, -10.0, 'moment', 'X')
        else:
            member.add_distributed_load(-0.1, -0.05, 'Y', 15, 55)
            member.add_point_load(P, 'z', 80)
            tip.add_load(-10.0, 'moment', 'X')
        models.append((model, member, model.solve()))

    (a, member_a, first), (b, member_b, second) = models
    # The two ends, the three nodes of the loads and three of the mesh.
    assert len(b.nodes.nodes) == len(a.nodes.nodes) == 8
    assert [type(load) for load in b.loads] == [type(load) for load in a.loads]
    for node_a, node_b in zip(a.nodes.nodes.values(), b.nodes.nodes.values(),
                              strict=True):
        assert node_b.coordinates.coordinates == node_a.coordinates.coordinates
        assert second.node(node_b) == first.node(node_a)
    for location in (10, 15, 35, 55, 80, 90):
        assert second.member(member_b).moment(location) == \
            first.member(member_a).moment(location)
    w_bar = 0.075*0.4*L   # resultant of the distributed load, kips
    assert first.node(a.nodes.nodes[1]).Ry == pytest.approx(w_bar)


def test_a_load_on_another_models_node_or_member_raises():
    # The solver finds a node by its number, so a load on a node of another
    # model would act on whichever node of this model has the same number.
    first = Model()
    base = first.nodes.add_node(0, 0, 0)
    tip = first.nodes.add_node(L, 0, 0)
    member = first.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)
    second = Model()
    second.nodes.add_node(0, 0, 0)
    second.nodes.add_node(L, 0, 0)
    outside = Node(Coordinate(L, 0, 0), node_ID=2)

    with pytest.raises(ValueError, match='not part of this model'):
        second.loads.add_nodal_load(tip, -P, 'force', 'Y')
    with pytest.raises(ValueError, match='not part of this model'):
        second.loads.add_nodal_load(outside, -P, 'force', 'Y')
    with pytest.raises(ValueError, match='not part of this model'):
        second.loads.add_point_load(member, -P, 'Y', 50)
    with pytest.raises(ValueError, match='not part of this model'):
        second.loads.add_distributed_load(member, -0.1, -0.1, 'Y', 25, 75)
    assert len(first.nodes.nodes) == len(second.nodes.nodes) == 2
    assert len(first.loads) == len(second.loads) == 0


def test_a_node_outside_a_model_cannot_take_a_load():
    node = Node(Coordinate(0, 0, 0), node_ID=1)
    with pytest.raises(RuntimeError, match='add_node'):
        node.add_load(-P, 'force', 'Y')


def test_a_distributed_load_ending_at_a_node_loads_only_what_it_covers():
    # The load ends 2.4e-6 in past the node at 120 in, within the snapping
    # tolerance, so it ends at that node. The unloaded submember beyond it
    # used to record the full intensity: Vy_max was 11.67 kips, not 8.33.
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(360, 0, 0)
    a.restraint = [1, 1, 1, 1, 0, 0]
    b.restraint = [0, 1, 1, 0, 0, 0]
    model.nodes.add_node(120, 0, 0)
    beam = model.members.add_member(a, b, E=E, Ixx=I, Iyy=I, mesh=3)
    w = 1/12
    with warnings.catch_warnings():
        warnings.simplefilter("error", SnapWarning)
        load = beam.add_distributed_load(-w, -w, 'Y', 0, 33.333334)
    results = model.solve()

    assert load.loc2 == 33.333334   # it moved less than the tolerance
    assert [v for s in results.member(beam).submembers
            for v in s.w_major] == pytest.approx([-w, -w, 0, 0, 0, 0])
    # 10 kips on the first 120 in: reactions of 8.333 and 1.667 kips.
    Ra, Rb = 10*300/360, 10*60/360
    assert results.Vy_max == pytest.approx(Ra, rel=1e-9)
    assert results.member(beam).moment(50) == pytest.approx(-Rb*180, rel=1e-9)


def test_a_distributed_load_starting_at_a_node_leaves_the_span_before_it():
    # The load starts 1.2e-6 in before the node at 120 in. The unloaded
    # first span used to carry part of it.
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(360, 0, 0)
    a.restraint = [1, 1, 1, 1, 0, 0]
    b.restraint = [0, 1, 1, 0, 0, 0]
    model.nodes.add_node(120, 0, 0)
    beam = model.members.add_member(a, b, E=E, Ixx=I, Iyy=I, mesh=3)
    w = 1/12
    beam.add_distributed_load(-w, -w, 'Y', 33.333333, 100)
    results = model.solve()

    assert results.member(beam).submembers[0].w_major == (0.0, 0.0)
    # 20 kips on the last 240 in: a reaction of 6.667 kips at a.
    Ra = 20*120/360
    assert results.member(beam).moment(100/6) == pytest.approx(
        -Ra*60, rel=1e-9)


def test_a_point_load_very_close_to_a_joint_is_moved_to_it():
    # 0.001 in below the knee (4.2e-6 of the column length), the load would
    # make a submember too short to solve accurately; it is applied at the
    # knee instead, with a warning that points at the caller's line.
    H = 240.0
    sways = []
    for moved in (True, False):
        model = Model(plane='xy')
        a = model.nodes.add_node(0, 0, 0)
        b = model.nodes.add_node(0, H, 0)
        c = model.nodes.add_node(H, H, 0)
        d = model.nodes.add_node(H, 0, 0)
        a.restraint = [1, 1, 1, 1, 1, 1]
        d.restraint = [1, 1, 1, 1, 1, 1]
        column = model.members.add_member(
            a, b, E=E, A=10.0, Ixx=I, Iyy=I, J=50.0, mesh=50)
        for i, j in ((b, c), (d, c)):
            model.members.add_member(
                i, j, E=E, A=10.0, Ixx=I, Iyy=I, J=50.0, mesh=50)
        if moved:
            with pytest.warns(SnapWarning, match=(
                    r"The point load at 99\.9996% of the member from node 1 "
                    r"to node 2 is applied at node 2, at 100% \(0\.001 in "
                    r"away\)")) as caught:
                load = column.add_point_load(1.0, 'X', 100*(H - 0.001)/H)
            assert [w.filename for w in caught] == [__file__]
            assert load.node is b and load.location == 100
        else:
            b.add_load(1.0, 'force', 'X')
        c.add_load(-10.0, 'force', 'Y')
        sways.append(model.solve().node(b).Ux)

    moved_sway, knee_sway = sways
    assert moved_sway == knee_sway


def test_a_distributed_load_end_very_close_to_a_node_is_moved_to_it():
    # The load stops 0.01 in short of the node at midspan (8.3e-5 of the
    # length), so it ends there.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    mid = model.nodes.add_node(L/2, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)
    with pytest.warns(SnapWarning, match=(
            r"The end of the distributed load at 49\.9917% .* is applied at "
            r"node 3, at 50%")):
        load = member.add_distributed_load(
            -0.1, -0.1, 'Y', 0, 100*(L/2 - 0.01)/L)

    assert load.node2 is mid and load.loc2 == 50
    assert model.solve().node(base).Ry == pytest.approx(0.1*L/2, rel=1e-12)


def test_the_mesh_leaves_out_its_node_very_close_to_a_load():
    # A load at 33.333% lands 0.0012 in from the mesh's node at a third of
    # the 360 in span. The mesh leaves that node out, and the load stays
    # where it was put; the 0.0012 in submember between them used to give a
    # stiffness that was not finite.
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(360, 0, 0)
    a.restraint = [1, 1, 1, 1, 0, 0]
    b.restraint = [0, 1, 1, 0, 0, 0]
    beam = model.members.add_member(a, b, E=E, Ixx=I, Iyy=I, mesh=3)
    with warnings.catch_warnings():
        warnings.simplefilter("error", SnapWarning)
        load = beam.add_point_load(-1.0, 'Y', 33.333)
    results = model.solve()

    lengths = [s.submember.length for s in results.member(beam).submembers]
    assert len(lengths) == 3 and min(lengths) > 1e-4*360
    assert load.location == 33.333
    assert load.node.coordinates.x == pytest.approx(119.9988)
    assert results.node(a).Ry == pytest.approx(
        (360 - 119.9988)/360, rel=1e-9)


@pytest.mark.parametrize("loc1, loc2", [
    (60, 40),           # reversed: the load was dropped
    (50, 50),           # equal: ZeroDivisionError inside solve()
    (20, 20.005),       # shorter than 0.01% of the length
    (49.996, 50.004),   # both ends move to the node at midspan
    (-1, 50),
    (50, 101),
    (math.nan, 50),
])
def test_distributed_load_ends_out_of_order_or_range_raise_before_any_node(
        loc1: float, loc2: float):
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    model.nodes.add_node(L/2, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)
    count = model.nodes.count

    with pytest.raises(ValueError, match="distributed load"):
        member.add_distributed_load(-0.1, -0.1, 'Y', loc1, loc2)
    assert model.nodes.count == count
    assert len(model.loads) == 0


@pytest.mark.parametrize("location", [-1, 101, math.nan])
def test_a_point_load_outside_the_member_raises_before_any_node(
        location: float):
    # A location outside 0-100 used to create a node off the member.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)
    count = model.nodes.count

    with pytest.raises(ValueError, match="location of a point load"):
        member.add_point_load(-P, 'Y', location)
    assert model.nodes.count == count
    assert len(model.loads) == 0


def test_a_distributed_load_added_after_a_solve_off_the_mesh_raises():
    # The first solve meshed the member, so the nodes the load creates at 25
    # and 75% are not on it; the solve raises instead of dropping the load.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=2)
    tip.add_load(-P, 'force', 'Y')
    first = model.solve()
    member.add_distributed_load(-0.1, -0.1, 'Y', 25, 75)

    with pytest.raises(ValueError, match=(
            r"Node 4 at \(30, 0, 0\), an end of a distributed load, is not "
            r"on the mesh")):
        model.solve()
    assert model.results is first


def test_a_distributed_load_centred_on_a_node_raises_naming_it():
    # 0.018% of the length long, but both ends are within 0.01% of the node
    # at midspan, so the load would have no length.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    model.nodes.add_node(L/2, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)

    with pytest.raises(ValueError, match=(
            r"Both ends of the distributed load from 49\.991% to 50\.009% "
            r"are within 0\.01% of the member length of node 3")):
        member.add_distributed_load(-0.1, -0.1, 'Y', 49.991, 50.009)
    assert model.nodes.count == 3
