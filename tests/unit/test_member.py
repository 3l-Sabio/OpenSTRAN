"""The local axes of members and of their submembers.

Each test builds its own model, in kips and inches.
"""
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
