"""Validation checks for the public API's inputs. A wrong type raises
TypeError and a bad value raises ValueError. Inputs are named when errors
are raised.
"""
import math
import numpy as np
import pytest

from OpenSTRAN import Model, Shape
from OpenSTRAN.Database.Queries import QuerySteelDb

L = 120.0     # in


@pytest.mark.parametrize("plane", ['XY', 'xz', 'foo', ''])
def test_an_unknown_plane_raises(plane: str):
    with pytest.raises(ValueError, match=r"'xy', 'yz' or 'zx'"):
        Model(plane=plane)


def test_a_plane_that_is_not_a_string_raises():
    with pytest.raises(TypeError, match="plane"):
        Model(plane=1)   # type: ignore[arg-type]


@pytest.mark.parametrize("plane", [None, 'xy', 'yz', 'zx'])
def test_the_known_planes_are_accepted(plane: str | None):
    assert Model(plane=plane).nodes.plane == plane


def test_a_shape_label_is_found_whatever_its_case():
    shape = Shape("w12x14")
    assert shape.shape == "W12X14"
    assert shape.Ix == Shape("W12X14").Ix


def test_an_unknown_shape_label_raises_naming_close_ones():
    with pytest.raises(ValueError, match=r"Unknown shape 'W12X15'.*W12X14"):
        Shape("W12X15")


@pytest.mark.parametrize("label", ["HSS6X4X1/16", "HSS 6X4X3/16"])
def test_an_unknown_label_with_no_similar_size_names_the_closest_text(
        label: str):
    with pytest.raises(ValueError, match=r"Did you mean .*HSS6X4X3/16"):
        Shape(label)


def test_a_shape_label_that_is_not_a_string_raises():
    with pytest.raises(TypeError, match="shape label"):
        Shape(14)   # type: ignore[arg-type]


def test_a_shape_without_a_torsional_constant_raises_when_used():
    # The AISC database gives no J for double angles.
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(ValueError, match=r"2L12X12X1-3/8 .* no J"):
        model.members.add_member(a, b, shape=Shape("2L12X12X1-3/8"))
    assert model.members.count == 0


def test_a_shape_label_given_as_a_string_raises():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(TypeError, match=r"Shape\('W14X22'\)"):
        model.members.add_member(
            a, b, shape="W14X22")  # type: ignore[arg-type]
    assert model.members.count == 0


def test_a_shape_that_is_not_a_shape_raises():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(TypeError, match="must be a Shape or None"):
        model.members.add_member(
            a, b, shape={"A": 10.0})  # type: ignore[arg-type]
    assert model.members.count == 0


@pytest.mark.parametrize("name", ["E", "G", "A", "Ixx", "Iyy", "J"])
@pytest.mark.parametrize("value, error", [
    (0, ValueError),
    (-1.0, ValueError),
    (math.nan, ValueError),
    (math.inf, ValueError),
    ("29000", TypeError),
    (None, TypeError),
    (True, TypeError),
])
def test_a_section_property_that_is_not_a_positive_number_raises(
        name: str, value: object, error: type[Exception]):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(error, match=name):
        model.members.add_member(a, b, **{name: value})
    assert model.members.count == 0


@pytest.mark.parametrize("mesh, error", [
    (0, ValueError),
    (-2, ValueError),
    (2.5, TypeError),
    ("4", TypeError),
    (True, TypeError),
])
def test_a_mesh_that_is_not_a_whole_number_of_at_least_one_raises(
        mesh: object, error: type[Exception]):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(error, match="mesh"):
        model.members.add_member(a, b, mesh=mesh)   # type: ignore[arg-type]
    assert model.members.count == 0


@pytest.mark.parametrize("rotation, error", [
    (math.nan, ValueError),
    (math.inf, ValueError),
    ("90", TypeError),
    (None, TypeError),
])
def test_a_rotation_that_is_not_a_finite_number_raises(
        rotation: object, error: type[Exception]):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(error, match="rotation"):
        model.members.add_member(
            a, b, rotation=rotation)  # type: ignore[arg-type]
    assert model.members.count == 0


@pytest.mark.parametrize("release, error", [
    ([1, 1, 1, 1, 1], ValueError),
    ([0, 0, 0, 0, 2, 0], ValueError),
    (["0", 0, 0, 0, 1, 1], ValueError),
    ("pinned", TypeError),
])
def test_releases_that_are_not_six_flags_raise(
        release: object, error: type[Exception]):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(error, match="j_release"):
        model.members.add_member(
            a, b, j_release=release)  # type: ignore[arg-type]
    assert model.members.count == 0


def test_releases_may_be_a_tuple():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(a, b, i_release=(0, 0, 0, 0, 1, 1))
    assert member.i_release == [0, 0, 0, 0, 1, 1]


@pytest.mark.parametrize("bracing, error", [
    ('quarters', ValueError),
    ([130.0], ValueError),     # beyond the end of the member
    ([-5.0], ValueError),
    ([60.0, 30.0], ValueError),
    (['a'], TypeError),
    (12, TypeError),
])
def test_bracing_that_is_not_a_name_or_locations_on_the_member_raises(
        bracing: object, error: type[Exception]):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)

    with pytest.raises(error, match="bracing"):
        model.members.add_member(
            a, b, bracing=bracing)  # type: ignore[arg-type]
    assert model.members.count == 0


def test_bracing_locations_may_be_a_tuple():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(a, b, bracing=(30, 60, 90))
    assert member.bracing == [30, 60, 90]


def test_a_member_from_a_node_to_itself_raises():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)

    with pytest.raises(ValueError, match="two different nodes"):
        model.members.add_member(a, a)
    assert model.members.count == 0


def test_a_member_to_a_node_of_another_model_raises():
    model, other = Model(), Model()
    a = model.nodes.add_node(0, 0, 0)
    b = other.nodes.add_node(L, 0, 0)

    with pytest.raises(ValueError, match="not part of this model"):
        model.members.add_member(a, b)
    assert model.members.count == 0


def test_a_member_end_that_is_not_a_node_raises():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)

    with pytest.raises(TypeError, match="node"):
        model.members.add_member(a, (L, 0, 0))   # type: ignore[arg-type]
    assert model.members.count == 0


@pytest.mark.parametrize("restraint", [
    [1, 1, 1],
    [1, 1, 1, 1, 1, 1, 1],
    [2, 1, 1, 1, 1, 1],
    "fixed",
])
def test_a_restraint_that_is_not_six_flags_raises_at_solve(
        restraint: object):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    a.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(a, b)
    b.add_load(-1.0, 'force', 'Y')
    first = model.solve()
    a.restraint = restraint   # type: ignore[assignment]

    with pytest.raises((TypeError, ValueError),
                       match=r"restraint of node 1 at \(0, 0, 0\)"):
        model.solve()
    assert model.results is first


def test_a_restraint_changed_in_place_is_checked_at_solve():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    a.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(a, b)
    b.add_load(-1.0, 'force', 'Y')
    a.restraint[0] = 2

    with pytest.raises(ValueError, match="restraint of node 1"):
        model.solve()


def test_restraints_may_be_a_tuple():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    a.add_restraint((1, 1, 1, 1, 1, 1))
    model.members.add_member(a, b)
    b.add_load(-1.0, 'force', 'Y')
    assert model.solve().node(a).Ry == pytest.approx(1.0)


def test_add_restraint_checks_at_once():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)

    with pytest.raises(ValueError, match="restraint"):
        a.add_restraint([1, 1, 1])
    assert a.restraint == [0, 0, 0, 0, 0, 0]


@pytest.mark.parametrize("settings, error, name", [
    ({"second_order": "no"}, TypeError, "second_order"),
    ({"second_order": True, "tolerance": 0}, ValueError, "tolerance"),
    ({"second_order": True, "tolerance": -1.0}, ValueError, "tolerance"),
    ({"second_order": True, "tolerance": math.nan}, ValueError, "tolerance"),
    ({"second_order": True, "tolerance": "1e-8"}, TypeError, "tolerance"),
    ({"second_order": True, "max_iterations": 0}, ValueError,
     "max_iterations"),
    ({"second_order": True, "max_iterations": 2.5}, TypeError,
     "max_iterations"),
])
def test_analysis_settings_are_checked_before_anything_changes(
        settings: dict[str, object], error: type[Exception], name: str):
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(0, L, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, mesh=4)
    top.add_load(-1.0, 'force', 'Y')
    top.add_load(0.1, 'force', 'X')

    with pytest.raises(error, match=name):
        model.solve(**settings)   # type: ignore[arg-type]
    assert model.nodes.count == 2   # the members were not meshed
    assert model.results is None


@pytest.mark.parametrize("value, error", [
    (math.nan, ValueError),
    (math.inf, ValueError),
    ("1", TypeError),
    (None, TypeError),
])
@pytest.mark.parametrize("kind", ["nodal", "point", "start", "end"])
def test_a_load_magnitude_that_is_not_a_finite_number_raises_when_added(
        value: object, error: type[Exception], kind: str):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(a, b, mesh=4)

    with pytest.raises(error, match="magnitude|intensity"):
        if kind == "nodal":
            b.add_load(value, 'force', 'Y')   # type: ignore[arg-type]
        elif kind == "point":
            member.add_point_load(value, 'Y', 25)   # type: ignore[arg-type]
        elif kind == "start":
            member.add_distributed_load(
                value, -1.0, 'Y', 25, 75)   # type: ignore[arg-type]
        else:
            member.add_distributed_load(
                -1.0, value, 'Y', 25, 75)   # type: ignore[arg-type]
    assert model.nodes.count == 2
    assert len(model.loads) == 0


@pytest.mark.parametrize("kind", ["location", "start", "end"])
def test_a_load_location_that_is_not_a_number_raises(kind: str):
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    member = model.members.add_member(a, b, mesh=4)

    with pytest.raises(TypeError, match=f"The {kind} of a .* load"):
        if kind == "location":
            member.add_point_load(-1.0, 'Y', '50')  # type: ignore[arg-type]
        elif kind == "start":
            member.add_distributed_load(
                -1.0, -1.0, 'Y', '25', 75)  # type: ignore[arg-type]
        else:
            member.add_distributed_load(
                -1.0, -1.0, 'Y', 25, '75')  # type: ignore[arg-type]
    assert model.nodes.count == 2
    assert len(model.loads) == 0


def test_a_coordinate_that_is_not_a_number_raises():
    model = Model()

    with pytest.raises(TypeError, match=r"must be numbers, not \('a', 0, 0\)"):
        model.nodes.add_node('a', 0, 0)   # type: ignore[arg-type]
    assert model.nodes.count == 0


@pytest.mark.parametrize("analysis", ["solve", "critical_load_factor"])
def test_a_bad_restraint_is_reported_before_the_model_is_meshed(
        analysis: str):
    # Meshing first would leave mesh nodes behind, and a load added at a new
    # location after the fix would then not be connected.
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    a.restraint = [1, 1, 1]
    model.members.add_member(a, b, mesh=4)
    b.add_load(-1.0, 'force', 'X')

    with pytest.raises(ValueError, match="restraint of node 1"):
        getattr(model, analysis)()
    assert model.nodes.count == 2


def test_releases_and_restraints_may_be_numpy_arrays():
    model = Model()
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(L, 0, 0)
    a.restraint = np.ones(6, dtype=int)  # type: ignore[arg-type]
    member = model.members.add_member(
        a, b, j_release=np.array([0, 0, 0, 0, 0, 0]))  # type: ignore[arg-type]
    b.add_load(-1.0, 'force', 'Y')

    assert member.j_release == [0, 0, 0, 0, 0, 0]
    assert model.solve().node(a).Ry == pytest.approx(1.0)


@pytest.mark.parametrize("second_order, iterations", [
    (1, True), (np.bool_(True), True), (0, False), (np.bool_(False), False),
])
def test_second_order_may_be_given_as_1_or_0_or_a_numpy_bool(
        second_order: object, iterations: bool):
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(0, L, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, mesh=4)
    top.add_load(-1.0, 'force', 'Y')
    top.add_load(0.1, 'force', 'X')

    results = model.solve(second_order=second_order)   # type: ignore[arg-type]
    assert results.second_order is iterations
    assert (results.iterations > 0) is iterations


def test_second_order_given_as_another_number_raises():
    model = Model()

    with pytest.raises(TypeError, match="second_order"):
        model.solve(second_order=2)   # type: ignore[arg-type]


def test_the_database_lists_its_section_types():
    assert set(QuerySteelDb().get_aisc_manual_types()) == {
        'W', 'M', 'S', 'HP', 'C', 'MC', 'L', 'WT', 'MT', 'ST', '2L', 'HSS',
        'PIPE'}


def test_a_query_that_finds_no_shapes_returns_nothing():
    # Only the lookup of one shape reports 'No Records Found'.
    assert QuerySteelDb().get_aisc_manual_labels('Q') == {}


def test_get_shapes_filters_by_type_and_substring():
    shapes = QuerySteelDb().get_shapes('W', '12X1')

    assert set(shapes) == {
        'W12X14', 'W12X16', 'W12X19', 'W12X106', 'W12X120',
        'W12X136', 'W12X152', 'W12X170', 'W12X190'}
    assert all(value == [label, label] for label, value in shapes.items())


def test_get_shapes_returns_nothing_when_no_shapes_match():
    assert QuerySteelDb().get_shapes('Q', '12X1') == {}
    assert QuerySteelDb().get_shapes('W', 'NONEXISTENT') == {}
