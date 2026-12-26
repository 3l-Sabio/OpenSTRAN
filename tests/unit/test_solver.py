"""The solver's checks of its input and of stability, and its two ways of
finding the critical load factor.

Each test builds its own model, in kips and inches.
"""
import math
import warnings

import pytest
from scipy.linalg import LinAlgWarning
from scipy.sparse.linalg import ArpackNoConvergence

import OpenSTRAN.Solver as solver_module
from OpenSTRAN import Model, SnapWarning

L = 120.0     # in
E = 29000.0   # ksi
A = 10.0      # in^2
I = 100.0     # in^4


def test_a_load_added_after_a_solve_at_a_new_location_raises():
    # The first solve meshed the member, so the node that the second point
    # load creates is not connected to it.
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(
        base, tip, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=2)
    member.add_point_load(-1.0, 'Y', 50)
    first = model.solve()
    member.add_point_load(-1.0, 'Y', 25)

    with pytest.raises(ValueError, match=(
            r"Node 4 at \(30, 0, 0\) is not connected to any member")):
        model.solve()
    assert model.results is first


def test_a_node_without_members_raises_unless_it_is_restrained():
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    stray = model.nodes.add_node(0, L, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, tip, E=E, A=A, Ixx=I, Iyy=I, J=50.0)
    tip.add_load(-1.0, 'force', 'Y')

    with pytest.raises(ValueError, match="Node 3 .* not connected"):
        model.solve()

    stray.restraint = [1, 1, 1, 1, 1, 1]
    results = model.solve()
    assert results.node(base).Ry == pytest.approx(1.0)


def test_a_stiffness_that_is_not_finite_raises():
    model = Model()
    base = model.nodes.add_node(0, 0, 0)
    tip = model.nodes.add_node(L, 0, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    member = model.members.add_member(
        base, tip, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=2)
    member.E = math.nan
    tip.add_load(-1.0, 'force', 'Y')

    with pytest.raises(
            ValueError, match="stiffness of a member is not finite"):
        model.solve()


def test_the_sparse_and_dense_eigensolvers_find_the_same_factor(
        monkeypatch: pytest.MonkeyPatch):
    # A symmetric portal frame with equal loads on its columns buckles in
    # sway. The dense solver finds every eigenvalue; the sparse one, which
    # iterates towards the largest from a starting vector, must find the
    # same.
    factors = []
    for limit in (10_000, 0):   # dense, then sparse
        monkeypatch.setattr(solver_module, "_DENSE_EIGEN_LIMIT", limit)
        model = Model(plane='xy')
        a = model.nodes.add_node(0, 0, 0)
        b = model.nodes.add_node(0, 144, 0)
        c = model.nodes.add_node(240, 144, 0)
        d = model.nodes.add_node(240, 0, 0)
        a.restraint = [1, 1, 1, 1, 1, 1]
        d.restraint = [1, 1, 1, 1, 1, 1]
        for i, j in ((a, b), (b, c), (d, c)):
            model.members.add_member(
                i, j, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=20)
        b.add_load(-100.0, 'force', 'Y')
        c.add_load(-100.0, 'force', 'Y')
        factors.append(model.critical_load_factor())

    dense, sparse = factors
    assert sparse == pytest.approx(dense, rel=1e-8)


def test_the_sparse_eigensolver_gives_the_same_factor_at_every_call(
        monkeypatch: pytest.MonkeyPatch):
    # ARPACK starts from a vector that is random but fixed.
    monkeypatch.setattr(solver_module, "_DENSE_EIGEN_LIMIT", 0)
    model = Model(plane='xy')
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(0, L, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, E=E, A=A, Ixx=I, Iyy=I, mesh=30)
    top.add_load(-10.0, 'force', 'Y')
    top.add_load(0.1, 'force', 'X')

    first = model.critical_load_factor()
    assert model.critical_load_factor() == first
    # Euler load of a cantilever, pi^2 E I / (4 L^2), over the applied load.
    assert first == pytest.approx(
        math.pi**2*E*I/(4*L**2)/10.0, rel=1e-6)


@pytest.mark.parametrize("mesh", [4, 50])
def test_a_node_very_close_to_a_joint_is_not_solved_silently(mesh: int):
    # A loaded node 0.001 in below the knee of a portal frame makes a
    # submember so short that the stiffness cannot be solved accurately (a
    # condition number of about 1e19): the sway would come out wrong by up to
    # ten times. Whether the stability check rejects the stiffness or the
    # solve warns of it depends on the order of elimination, and so on the
    # mesh; it must do one or the other. (A point load there would be moved
    # to the knee.)
    H = 240.0
    model = Model(plane='xy')
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(0, H, 0)
    c = model.nodes.add_node(H, H, 0)
    d = model.nodes.add_node(H, 0, 0)
    a.restraint = [1, 1, 1, 1, 1, 1]
    d.restraint = [1, 1, 1, 1, 1, 1]
    for i, j in ((a, b), (b, c), (d, c)):
        model.members.add_member(
            i, j, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=mesh)
    near = model.nodes.add_node(0, H - 0.001, 0)
    near.add_load(1.0, 'force', 'X')
    c.add_load(-10.0, 'force', 'Y')

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            model.solve()
        except ValueError as error:
            assert "too ill-conditioned to solve" in str(error)
            return
    assert any(issubclass(w.category, LinAlgWarning)
               and "ill-conditioned" in str(w.message) for w in caught)


def test_a_load_close_to_a_joint_solves_without_a_warning():
    # 0.1 in from the knee (4.2e-4 of the column length) the load stays
    # where it is put, the stiffness is well enough conditioned, and the
    # sway is within 3e-4 of the sway with the load at the knee.
    H = 240.0
    model = Model(plane='xy')
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(0, H, 0)
    c = model.nodes.add_node(H, H, 0)
    d = model.nodes.add_node(H, 0, 0)
    a.restraint = [1, 1, 1, 1, 1, 1]
    d.restraint = [1, 1, 1, 1, 1, 1]
    column = model.members.add_member(
        a, b, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=50)
    for i, j in ((b, c), (d, c)):
        model.members.add_member(
            i, j, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=50)
    with warnings.catch_warnings():
        warnings.simplefilter("error", LinAlgWarning)
        warnings.simplefilter("error", SnapWarning)
        load = column.add_point_load(1.0, 'X', 100*(H - 0.1)/H)
        c.add_load(-10.0, 'force', 'Y')
        results = model.solve()
    assert load.node is not b
    assert load.node.coordinates.y == pytest.approx(H - 0.1)
    assert results.node(b).Ux == pytest.approx(0.287799, rel=3e-4)


def test_loads_that_cannot_buckle_a_free_mode_raise_without_an_eigensolve(
        monkeypatch: pytest.MonkeyPatch):
    # The column is in compression, but only its top's vertical translation
    # is free, at which its geometric stiffness has no term; the cantilever,
    # loaded across its axis, carries no axial force. The geometric
    # stiffness is therefore zero at the 151 free degrees of freedom, on
    # which ARPACK (above 100 of them) would fail.
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("no eigensolve was expected")
    model = Model(plane='xy')
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(0, L, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    top.restraint = [1, 0, 1, 1, 1, 1]
    model.members.add_member(base, top, E=E, A=A, Ixx=I, Iyy=I, J=50.0,
                             mesh=1)
    top.add_load(-1.0, 'force', 'Y')
    fixed = model.nodes.add_node(500, 0, 0)
    free = model.nodes.add_node(500, L, 0)
    fixed.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(fixed, free, E=E, A=A, Ixx=I, Iyy=I, J=50.0,
                             mesh=50)
    free.add_load(1.0, 'force', 'X')
    monkeypatch.setattr(solver_module, "eigsh", fail)
    monkeypatch.setattr(solver_module, "eigh", fail)

    with pytest.raises(ValueError, match="no elastic critical load"):
        model.critical_load_factor()


def test_the_dense_eigensolver_takes_over_if_arpack_fails(
        monkeypatch: pytest.MonkeyPatch):
    # ARPACK can fail to converge, for example when a member in heavy
    # tension makes the largest eigenvalue small next to the most negative
    # one (1e-3 kip of compression next to 1e5 kip of tension: 2,401
    # iterations, then ArpackNoConvergence).
    def fail(*args: object, **kwargs: object) -> None:
        raise ArpackNoConvergence("no convergence", [], [])
    factors = []
    for limit in (10_000, 0):   # dense, then ARPACK, which fails
        monkeypatch.setattr(solver_module, "_DENSE_EIGEN_LIMIT", limit)
        monkeypatch.setattr(solver_module, "eigsh", fail)
        model = Model(plane='xy')
        base = model.nodes.add_node(0, 0, 0)
        top = model.nodes.add_node(0, L, 0)
        base.restraint = [1, 1, 1, 1, 1, 1]
        model.members.add_member(base, top, E=E, A=A, Ixx=I, Iyy=I, mesh=30)
        top.add_load(-10.0, 'force', 'Y')
        top.add_load(0.1, 'force', 'X')
        factors.append(model.critical_load_factor())

    dense, fallback = factors
    assert fallback == dense


def test_second_order_and_the_critical_load_refuse_what_cannot_be_solved(
        monkeypatch: pytest.MonkeyPatch):
    # A loaded node 0.001 in below the knee. The first-order solve warns, as
    # the dense solver did; second-order analysis would iterate from its
    # meaningless displacements, so it raises, as does the critical load
    # factor. At this conditioning the estimate is itself rounding noise: a
    # change in the last bit of the node's coordinate moves it between 5e-20
    # and 1.2e-18 (and the sway between 0.12 and 3.0 in, against about
    # 0.29). The limit is raised here so that the test does not depend on it.
    monkeypatch.setattr(solver_module, "_RCOND_LIMIT", 1e-16)
    H = 240.0
    model = Model(plane='xy')
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(0, H, 0)
    c = model.nodes.add_node(H, H, 0)
    d = model.nodes.add_node(H, 0, 0)
    a.restraint = [1, 1, 1, 1, 1, 1]
    d.restraint = [1, 1, 1, 1, 1, 1]
    for i, j in ((a, b), (b, c), (d, c)):
        model.members.add_member(
            i, j, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=50)
    near = model.nodes.add_node(0, H - 0.001, 0)
    near.add_load(1.0, 'force', 'X')
    b.add_load(-10.0, 'force', 'Y')
    c.add_load(-10.0, 'force', 'Y')

    with pytest.warns(LinAlgWarning, match="ill-conditioned"):
        first = model.solve()
    with pytest.warns(LinAlgWarning), pytest.raises(
            ValueError, match="too ill-conditioned to solve"):
        model.solve(second_order=True)
    assert model.results is first
    with pytest.warns(LinAlgWarning), pytest.raises(
            ValueError, match="too ill-conditioned to solve"):
        model.critical_load_factor()


def test_the_ill_conditioning_warning_names_the_line_that_called_it():
    # Through the model or straight to the solver, the warning points at
    # the caller's line, not at a line inside the library.
    H = 240.0
    model = Model(plane='xy')
    a = model.nodes.add_node(0, 0, 0)
    b = model.nodes.add_node(0, H, 0)
    c = model.nodes.add_node(H, H, 0)
    d = model.nodes.add_node(H, 0, 0)
    a.restraint = [1, 1, 1, 1, 1, 1]
    d.restraint = [1, 1, 1, 1, 1, 1]
    for i, j in ((a, b), (b, c), (d, c)):
        model.members.add_member(
            i, j, E=E, A=A, Ixx=I, Iyy=I, J=50.0, mesh=50)
    near = model.nodes.add_node(0, H - 0.001, 0)
    near.add_load(1.0, 'force', 'X')
    c.add_load(-10.0, 'force', 'Y')

    with pytest.warns(LinAlgWarning) as through_model:
        model.solve()
    with pytest.warns(LinAlgWarning) as direct:
        model.solver.solve(model.nodes, model.members, model.loads)

    for caught in (through_model, direct):
        assert [w.filename for w in caught
                if issubclass(w.category, LinAlgWarning)] == [__file__]


def test_second_order_factorizes_in_the_order_of_the_nodes_if_it_must(
        monkeypatch: pytest.MonkeyPatch):
    # Rounding in the fill-reducing order can give a pivot that is not
    # positive although the tangent stiffness is positive definite; the
    # factorization is then repeated in the order of the nodes. Here every
    # fill-reducing factorization fails.
    real_splu = solver_module.splu

    def natural_only(matrix: object, permc_spec: str = 'COLAMD',
                     **kwargs: object) -> object:
        if permc_spec != 'NATURAL':
            raise RuntimeError("Factor is exactly singular")
        return real_splu(matrix, permc_spec=permc_spec, **kwargs)
    sways = []
    for patched in (False, True):
        if patched:
            monkeypatch.setattr(solver_module, "splu", natural_only)
        model = Model(plane='xy')
        base = model.nodes.add_node(0, 0, 0)
        top = model.nodes.add_node(0, L, 0)
        base.restraint = [1, 1, 1, 1, 1, 1]
        model.members.add_member(base, top, E=E, A=A, Ixx=I, Iyy=I, mesh=10)
        top.add_load(-100.0, 'force', 'Y')
        top.add_load(1.0, 'force', 'X')
        results = model.solve(second_order=True)
        assert results.iterations > 1
        sways.append(results.node(top).Ux)

    fill_reducing, natural = sways
    assert natural == pytest.approx(fill_reducing, rel=1e-9)


def test_a_model_too_large_for_the_dense_eigensolver_raises_if_arpack_fails(
        monkeypatch: pytest.MonkeyPatch):
    # The dense eigensolver takes over only up to a size (4,000 unrestrained
    # degrees of freedom), lowered here below the 90 of the cantilever.
    def fail_arpack(*args: object, **kwargs: object) -> None:
        raise ArpackNoConvergence("no convergence", [], [])

    def fail_dense(*args: object, **kwargs: object) -> None:
        raise AssertionError("the dense eigensolver was not expected")
    monkeypatch.setattr(solver_module, "_DENSE_EIGEN_LIMIT", 0)
    monkeypatch.setattr(solver_module, "_DENSE_FALLBACK_LIMIT", 50)
    monkeypatch.setattr(solver_module, "eigsh", fail_arpack)
    monkeypatch.setattr(solver_module, "eigh", fail_dense)
    model = Model(plane='xy')
    base = model.nodes.add_node(0, 0, 0)
    top = model.nodes.add_node(0, L, 0)
    base.restraint = [1, 1, 1, 1, 1, 1]
    model.members.add_member(base, top, E=E, A=A, Ixx=I, Iyy=I, mesh=30)
    top.add_load(-10.0, 'force', 'Y')

    with pytest.raises(RuntimeError, match="90 unrestrained degrees of "
                       "freedom are too many") as caught:
        model.critical_load_factor()
    assert isinstance(caught.value.__cause__, ArpackNoConvergence)
