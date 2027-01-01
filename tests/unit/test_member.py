"""The local axes of members and of their submembers.

Each test builds its own model, in kips and inches.
"""
import math

import pytest

from OpenSTRAN import Model

L = 120.0     # in
E = 29000.0   # ksi
I = 100.0     # in^4
P = 2.0       # kips


@pytest.mark.parametrize("end", [(L, 0, 0), (0, 0, L)])
def test_a_very_short_horizontal_submember_keeps_its_members_axes(
        end: tuple[float, float, float]):
    # A submember within 0.012 in of vertical in both X and Z was taken for
    # a vertical one, however short: along X its local axes could not be
    # defined (a stiffness that was not finite), and along Z they were
    # turned a quarter turn about its axis. A node 0.005 in from the base
    # makes such a submember.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(*end)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.nodes.add_node(*(0.005/L*v for v in end))
    member = model.members.add_member(
        base, tip, E=E, Ixx=I, Iyy=I / 2, mesh=4)
    tip.add_load(-P, 'force', 'Y')
    results = model.solve()

    rotations = [s.rotation_matrix[:3, :3]
                 for s in member.submembers.values()]
    assert len(rotations) == 5 and member.submembers[1].length == \
        pytest.approx(0.005)
    for rotation in rotations[:-1]:
        assert rotation == pytest.approx(rotations[-1], abs=1e-12)
    # Bending about the strong axis, P L^3 / 3 E Ixx.
    assert results.node(tip).Uy == pytest.approx(
        -P*L**3/(3*E*I), rel=1e-9)


@pytest.mark.parametrize("mesh", [10, 20, 50])
@pytest.mark.parametrize("lean", [
    (0.24, 0.0), (-0.24, 0.0), (0.0, 0.24), (0.0, -0.24)])
def test_a_slightly_leaning_column_bends_as_a_plumb_one(
        lean: tuple[float, float], mesh: int):
    # L/500 out of plumb. Each submember used to choose its own axes, so the
    # mesh decided which axis the column bent about.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(lean[0], L, lean[1])
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, E=E, Ixx=I, Iyy=I/10, mesh=mesh)
    top.add_load(P, 'force', 'X')

    assert model.solve().node(top).Ux == pytest.approx(
        P*L**3/(3*E*I), rel=1e-3)


@pytest.mark.parametrize("base_z, top_z, height", [
    (0, 1.44, 144),
    (120, 121.44, 144),
    (600, 601.44, 144),
    (33.333333, 34.666667, 133.333333)])
def test_a_column_leaning_exactly_1_percent_bends_as_a_plumb_one(
        base_z: float, top_z: float, height: float):
    # The rounding of the coordinates used to decide which axis it bent about.
    model = Model()
    base = model.nodes.add_node(0, 0, base_z)
    top = model.nodes.add_node(0, height, top_z)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, E=E, Ixx=I, Iyy=I/10)
    top.add_load(P, 'force', 'X')

    assert model.solve().node(top).Ux == pytest.approx(
        P*height**3/(3*E*I), rel=1e-3)


def test_a_column_past_the_lean_limit_has_the_same_axes_at_every_mesh():
    # 1.1% of its height toward Z: local y follows the lean, so a load along
    # X bends it about the weak axis.
    deflections = []
    for mesh in (1, 10, 50, 200):
        model = Model()
        base = model.nodes.add_node(0, 0, 0)
        top = model.nodes.add_node(0, L, 0.011*L)
        base.restraint = [1, 1, 1, 1, 1, 1]
        model.members.add_member(base, top, E=E, Ixx=I, Iyy=I/10, mesh=mesh)
        top.add_load(P, 'force', 'X')
        deflections.append(model.solve().node(top).Ux)

    assert deflections == pytest.approx(
        [10*P*L**3/(3*E*I)]*4, rel=1e-3)


@pytest.mark.parametrize("load", ["point", "distributed"])
@pytest.mark.parametrize("lean", [(-0.24, 0.0), (0.0, 0.24)])
def test_local_loads_on_a_leaning_column_act_as_on_a_plumb_one(
        lean: tuple[float, float], load: str):
    # Local y of a column is global -X.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(lean[0], L, lean[1])
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(base, top, E=E, Ixx=I, Iyy=I/10)
    if load == "point":
        member.add_point_load(P, 'y', 100)
        expected = P*L**3/(3*E*I)
    else:
        member.add_distributed_load(P/L, P/L, 'y', 0, 100)
        expected = P*L**3/(8*E*I)   # wL^4/8EI

    results = model.solve()
    assert results.node(top).Ux == pytest.approx(-expected, rel=1e-3)
    assert results.node(top).Uz == pytest.approx(0.0, abs=1e-3*expected)


@pytest.mark.parametrize("rotation", [30, 45, 90, -30])
def test_a_rotated_section_bends_about_its_tilted_axes(rotation: float):
    # A load along Y on a section turned to an angle bends it about both
    # axes, so the tip also moves sideways.
    Ixx, Iyy = I, I/10
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(
        base, tip, E=E, Ixx=Ixx, Iyy=Iyy, mesh=4, rotation=rotation)
    tip.add_load(P, 'force', 'Y')

    results = model.solve()
    c = math.cos(math.radians(rotation))
    s = math.sin(math.radians(rotation))
    k = P*L**3/(3*E)
    assert results.node(tip).Uy == pytest.approx(k*(c**2/Ixx + s**2/Iyy))
    assert results.node(tip).Uz == pytest.approx(k*s*c*(1/Ixx - 1/Iyy))


@pytest.mark.parametrize("lean", [0.0, 0.24])
def test_a_column_rotated_90_degrees_swaps_its_axes(lean: float):
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(0, L, lean)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, E=E, Ixx=I, Iyy=I/10, rotation=90)
    top.add_load(P, 'force', 'X')
    top.add_load(P, 'force', 'Z')

    results = model.solve()
    strong = P*L**3/(3*E*I)
    assert results.node(top).Ux == pytest.approx(10*strong, rel=1e-3)
    assert results.node(top).Uz == pytest.approx(strong, rel=1e-3)


@pytest.mark.parametrize("load", ["point", "distributed"])
def test_local_loads_follow_the_rotation(load: str):
    # Turned 90 degrees, a beam along X has its local y along global Z.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(
        base, tip, E=E, Ixx=I, Iyy=I/10, mesh=4, rotation=90)
    if load == "point":
        member.add_point_load(P, 'y', 100)
        expected = P*L**3/(3*E*I)
    else:
        member.add_distributed_load(P/L, P/L, 'y', 0, 100)
        expected = P*L**3/(8*E*I)   # wL^4/8EI

    results = model.solve()
    assert results.node(tip).Uz == pytest.approx(expected)
    assert results.node(tip).Uy == pytest.approx(0.0, abs=1e-9)
    assert results.node(base).Rz == pytest.approx(-P)


def test_releases_and_member_forces_follow_the_rotation():
    # A fixed beam turned 90 degrees, its strong axis released at the i end:
    # propped for a load along Z, still fixed for one along Y.
    w = 0.1   # kip/in
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    a.restraint = b.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(
        a, b, i_release=[0, 0, 0, 0, 0, 1], E=E, Ixx=I, Iyy=I/10, mesh=4,
        rotation=90)
    member.add_distributed_load(-w, -w, 'Y', 0, 100)
    member.add_distributed_load(-2*w, -2*w, 'Z', 0, 100)

    subs = model.solve().member(member).submembers
    major = [subs[0].forces['major axis moments'][0],
             subs[-1].forces['major axis moments'][1]]
    minor = [subs[0].forces['minor axis moments'][0],
             subs[-1].forces['minor axis moments'][1]]
    assert [abs(m) for m in major] == pytest.approx(
        [0.0, 2*w*L**2/8], abs=1e-6)
    assert [abs(m) for m in minor] == pytest.approx([w*L**2/12]*2)


def test_a_member_is_not_rotated_by_default():
    deflections = []
    for settings in ({}, {"rotation": 0}):
        model = Model()
        base = model.nodes.add_node(0, 0, 0)
        tip = model.nodes.add_node(L, 0, 0)
        base.restraint = [1, 1, 1, 1, 1, 1]
        model.members.add_member(
            base, tip, E=E, Ixx=I, Iyy=I/10, mesh=4, **settings)
        tip.add_load(P, 'force', 'Y')
        deflections.append(model.solve().node(tip).Uy)

    assert deflections == pytest.approx([P*L**3/(3*E*I)]*2)


def test_adding_a_node_to_a_member_does_not_snap_to_a_nearby_one():
    # Only loads move to a node within 0.01% of the member length (with a
    # warning); a node added directly is placed where it is asked for.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)

    near = member.add_node(0.005)
    assert near is not base
    assert near.coordinates.x == pytest.approx(0.006)
    assert member.add_node(50) is member.add_node(50)


@pytest.mark.parametrize("location", [-1, 101, float("nan")])
def test_adding_a_node_outside_the_member_raises(location: float):
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(base, tip, E=E, Ixx=I, Iyy=I, mesh=4)

    with pytest.raises(ValueError, match="between 0 and 100"):
        member.add_node(location)
    assert model.nodes.count == 2
