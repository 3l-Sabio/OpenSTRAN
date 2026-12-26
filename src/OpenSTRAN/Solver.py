from .Loads import Loads, NodalLoad, PointLoad
from .Node import Node
from .Nodes import Nodes
from .Members import Members
from .Submember import SubMember
from .Results import FORCE_KEYS, MemberResult, Results, SubMemberResult

from dataclasses import dataclass
import os
import sys
import warnings

import numpy as np
from numpy.typing import NDArray
from scipy.linalg import eigh, LinAlgError, LinAlgWarning
from scipy.sparse import coo_array, csc_array, csr_array
from scipy.sparse.linalg import (
    ArpackError, LinearOperator, SuperLU, eigsh, splu)

# The critical load factor of a model with up to this many unrestrained
# degrees of freedom is found with a dense eigensolver; above it, with a
# sparse one (ARPACK), which needs more of them than eigenvalues it finds.
_DENSE_EIGEN_LIMIT = 100

# If ARPACK fails, the dense eigensolver takes over for up to this many
# unrestrained degrees of freedom (about 6 s and 0.3 GB at the limit).
_DENSE_FALLBACK_LIMIT = 4000

# Second-order analysis and the critical load factor raise below this
# reciprocal condition number of the elastic stiffness. It lies between a
# 0.02 in submember next to a joint (1.7e-16), whose second-order analysis
# converges, and a 0.001 in one (5e-20), whose results are meaningless.
_RCOND_LIMIT = 1e-18

# Warnings name the first line outside the package that led to them.
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__)) + os.sep

_ILL_CONDITIONED = (
    "The elastic stiffness is singular or too ill-conditioned to solve: the "
    "structure is unstable, or a submember is very short, for example "
    "between a joint and a load very close to it.")


def _first_dof(node: Node) -> int:
    """Index of a node's first degree of freedom, Ux; its other five
    follow."""
    return 6*(node.node_ID - 1)


def _dofs(submembers: list[SubMember]) -> np.ndarray:
    """The 12 degree-of-freedom indices of each submember, those of its i
    node followed by those of its j node, as an (n x 12) array."""
    ends = np.array(
        [(_first_dof(s.node_i), _first_dof(s.node_j)) for s in submembers],
        dtype=int).reshape(-1, 2)
    offsets = np.arange(6)
    return np.concatenate(
        [ends[:, :1] + offsets, ends[:, 1:] + offsets], axis=1)


def _node_sums(
    nodes: np.ndarray, blocks: np.ndarray, count: int
) -> np.ndarray:
    """Sum 6x6 blocks by node: ``nodes[n]`` is the index of the node block
    ``blocks[n]`` belongs to. Returns a (count x 6 x 6) array."""
    bins = (nodes[:, None]*36 + np.arange(36)).ravel()
    return np.bincount(bins, weights=blocks.ravel(),
                       minlength=count*36).reshape((count, 6, 6))


@dataclass(frozen=True, slots=True)
class _Factor:
    """A factorization of a symmetric matrix without pivoting
    (``Solver._factorize``), with its pivots and the matching diagonal
    entries of the matrix, both in the order of elimination."""
    lu: SuperLU
    pivots: np.ndarray
    diagonal: np.ndarray

    def solve(self, b: np.ndarray) -> np.ndarray:
        """Solve the matrix times x equals b."""
        return self.lu.solve(b)

    @property
    def positive_definite(self) -> bool:
        """Whether every pivot is positive, which without pivoting is
        whether the matrix is positive definite."""
        return bool(np.all(self.pivots > 0))

    def mechanism(self, threshold: float) -> bool:
        """Whether a pivot is not positive or is below ``threshold`` times
        its diagonal entry."""
        return bool(np.any(~(self.pivots > 0)
                           | (self.pivots < threshold*self.diagonal)))

    def condition_number(self, matrix: csc_array) -> float:
        """An estimate of the 1-norm condition number of the factorized
        (symmetric) matrix, ``||K||_1 ||K^-1||_1``.

        ``||K^-1||_1`` is estimated as LAPACK's condition estimate (the one
        ``scipy.linalg.solve`` checks) does, by the method of Hager as
        refined by Higham (LAPACK ``dlacn2``), from a few solves with the
        factorization.
        """
        n = matrix.shape[0]
        norm = float(abs(matrix).sum(axis=0).max())
        y = self.solve(np.full(n, 1.0/n))
        estimate = float(np.abs(y).sum())
        if n > 1:
            signs = np.where(y >= 0, 1.0, -1.0)
            z = np.abs(self.solve(signs))   # K^-T = K^-1: K is symmetric
            j = int(np.argmax(z))
            for _ in range(4):
                unit = np.zeros(n)
                unit[j] = 1.0
                y = self.solve(unit)
                previous, estimate = estimate, float(np.abs(y).sum())
                new_signs = np.where(y >= 0, 1.0, -1.0)
                if (np.array_equal(new_signs, signs)
                        or estimate <= previous):
                    estimate = max(estimate, previous)
                    break
                signs = new_signs
                z = np.abs(self.solve(signs))
                j_last, j = j, int(np.argmax(z))
                if z[j_last] == z[j]:
                    break
            # A second estimate, from a vector of alternating signs.
            alternating = (-1.0)**np.arange(n)*(1 + np.arange(n)/(n - 1))
            estimate = max(estimate, 2*float(
                np.abs(self.solve(alternating)).sum())/(3*n))
        return norm*estimate


class Solver():
    """Solver class for structural finite element analysis.

    This class performs finite element analysis on structural models by
    assembling the global stiffness matrix, applying boundary conditions, and
    solving for nodal displacements and member forces.

    ``solve`` returns the results of an analysis. The attributes below are
    the working state of the last analysis the solver ran, including one
    that failed and the first-order analysis of ``critical_load_factor``, so
    they can differ from the results the model keeps (``Model.results``).

    The structure matrices are sparse: only the entries of degrees of
    freedom that a submember connects are stored. Use ``toarray()`` for a
    dense copy.

    Parameters:
        nDoF (int): Total number of degrees of freedom in the structure.
        restrainedDoF (list[int]): List of restrained degrees of freedom
            indices.
        Kp (scipy.sparse.csr_array | None): Primary (elastic) stiffness
            matrix of the structure, including the restrained degrees of
            freedom.
        Kt (scipy.sparse.csr_array | None): Tangent stiffness matrix
            (elastic plus geometric) of the last analysis if it was
            second-order, or None.
        iterations (int): Number of iterations of the last analysis if it
            was second-order; 0 for a first-order analysis.
        force_vector (numpy.ndarray | None): Global force vector with applied
            loads.
        global_displacement_vector (numpy.ndarray | None): Global displacement
            vector at all nodes.
        global_force_vector (numpy.ndarray | None): Global reaction force
            vector.
    """

    def __init__(self) -> None:
        """Initialize the Solver with empty attributes.

        Sets up the solver with default values for the stiffness matrix,
        degrees of freedom tracking, and solution vectors.
        """
        self.nDoF: int = 0
        self.restrainedDoF: list[int] = []
        self.Kp: csr_array | None = None
        self.Kt: csr_array | None = None
        self.iterations: int = 0
        self.force_vector: np.ndarray | None = None
        self.global_displacement_vector: np.ndarray | None = None
        self.global_force_vector: np.ndarray | None = None
        # The equivalent nodal actions (local coordinates) and the load
        # intensities (major i, j, minor i, j) of each submember a
        # distributed load lands on, by id, built by _setup at each solve.
        self._span_actions: dict[int, np.ndarray] = {}
        self._span_intensities: dict[int, np.ndarray] = {}
        # The local end displacements and end forces of each submember, and
        # the axial force whose geometric stiffness was included, by id, as
        # the analysis in progress has found them. The model's objects are
        # not changed: a solve that fails leaves them as they were.
        self._end_forces: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        self._axial: dict[int, float] = {}
        # The block of Kp at the unrestrained degrees of freedom, its
        # factorization and its reciprocal condition number, used by the
        # first-order solve, the stability check, the second-order analysis
        # and the critical load factor.
        self._Ks: csc_array | None = None
        self._lu: _Factor | None = None
        self._rcond: float = np.inf
        # The transformation matrix and the 12 degree-of-freedom indices of
        # each submember, in assembly order.
        self._transforms: np.ndarray = np.zeros((0, 12, 12))
        self._submember_dofs: np.ndarray = np.zeros((0, 12), dtype=int)

    def solve(
        self,
        nodes: Nodes,
        members: Members,
        loads: Loads,
        second_order: bool = False,
        tolerance: float = 1e-8,
        max_iterations: int = 50
    ) -> Results:
        """Solve the structural system for displacements and member forces.

        This method performs a complete finite element analysis including:

        * Assembly of the global stiffness matrix, as a sparse matrix
        * Application of boundary conditions
        * A check that the structure is stable
        * Solution for nodal displacements from a sparse factorization of
          the stiffness at the unrestrained degrees of freedom
        * Computation of member forces and reactions
        * Removal of equivalent nodal actions (distributed loads)

        A second-order analysis starts from the first-order solution.
        Equilibrium is formulated on the undeformed geometry (a P-Delta
        analysis), and each iteration solves ``[Ke + Kg(N)] {U} = {F}`` with
        the axial forces N of the previous iteration.

        The second-order analysis uses the load control method of McGuire
        et al. (Equations 12.11 and 12.16, as a single load increment) with the
        geometry held fixed. An analysis that fails or is interrupted raises
        without results and changes nothing in the model.

        Args:
            nodes (Nodes): Collection of nodes in the structural model.
            members (Members): Collection of members in the structural model.
            loads (Loads): The loads applied to the model.
            second_order (bool, optional): Include the effect of axial forces
                on stiffness. Defaults to False.
            tolerance (float, optional): Convergence tolerance of a
                second-order analysis: the largest norm of the unbalanced
                load, relative to the norm of the applied loads. Defaults to
                1e-8.
            max_iterations (int, optional): Maximum number of iterations of a
                second-order analysis. Defaults to 50.

        Returns:
            Results: The results of the analysis.

        Raises:
            RuntimeError: If a second-order analysis does not converge, or if
                its tangent stiffness stops being positive definite (the loads
                are most likely at or above the second-order limit load).
            ValueError: If the structure is unstable: the elastic stiffness
                is singular, for example at a node whose rotation no member
                resists, or at a node that no member connects, or too
                ill-conditioned to solve. Also if the stiffness of a member
                or a load is not finite.

        Warns:
            LinAlgWarning: If the elastic stiffness is so ill-conditioned
                that the results may not be accurate, for example because a
                submember is very short.
        """
        submembers = self._first_order(nodes, members, loads)
        if second_order:
            if self._rcond < _RCOND_LIMIT:
                raise ValueError(_ILL_CONDITIONED)
            self._second_order(submembers, tolerance, max_iterations)
        return self._results(nodes, members, second_order)

    def critical_load_factor(
        self, nodes: Nodes, members: Members, loads: Loads
    ) -> float:
        """Elastic critical load factor of the applied loads.

        Solves the eigenproblem of McGuire et al., Equation 8.7,
        ``[Ke + lambda Kg] {d} = 0``, in which the geometric stiffness Kg is
        formed from the axial forces of a first-order analysis under the
        applied loads (see ``SubMember.geometric_stiffness``). It changes
        nothing in the model.

        Args:
            nodes (Nodes): Collection of nodes in the structural model.
            members (Members): Collection of members in the structural model.
            loads (Loads): The loads applied to the model.

        Returns:
            float: The smallest positive factor lambda such that lambda times
            the applied loads is an elastic critical load.

        Raises:
            ValueError: If the applied loads put no member in compression, if
                every member in compression is restrained against bending and
                twisting, if the structure is unstable or its stiffness too
                ill-conditioned to solve, or if the stiffness of a member or
                a load is not finite.
            RuntimeError: If the sparse eigensolver does not converge on a
                model too large for the dense one.

        Warns:
            LinAlgWarning: If the elastic stiffness is so ill-conditioned
                that the first-order analysis may not be accurate.
        """
        submembers = self._first_order(nodes, members, loads)
        if self._rcond < _RCOND_LIMIT:
            raise ValueError(_ILL_CONDITIONED)
        free = self._free_dofs()

        no_critical_load = ValueError(
            "The applied loads have no elastic critical load: they put no "
            "member in compression, or every member in compression is "
            "restrained against bending and twisting.")
        # The axial and shear forces at both ends of each submember.
        scale = max(
            (abs(float(self._end_forces[id(submbr)][1][k]))
             for submbr in submembers
             for k in (0, 1, 2, 6, 7, 8)),
            default=0.0)
        geometric: list[tuple[SubMember, np.ndarray]] = []
        compression = False
        for submbr in submembers:
            Fx2 = float(self._end_forces[id(submbr)][1][6])
            if abs(Fx2) <= 1e-9*scale:
                Fx2 = 0.0
            compression = compression or Fx2 < 0
            geometric.append((submbr, submbr.geometric_stiffness(Fx2)))
        # Without compression every eigenvalue is zero or negative, but
        # rounding can make the largest one slightly positive, which would
        # give a meaningless factor of the order of 1e16.
        if not compression:
            raise no_critical_load
        Kgs = self._assemble(geometric)[free][:, free]
        # A member in compression whose every buckling mode is restrained
        # adds nothing at the unrestrained degrees of freedom.
        if Kgs.count_nonzero() == 0:
            raise no_critical_load
        Ks = self._Ks
        lu = self._lu
        assert Ks is not None and lu is not None

        # Solve -Kg {d} = mu Ke {d}, with mu = 1/lambda, so that the
        # positive-definite elastic stiffness is the right-hand matrix. Only
        # the largest mu is needed.
        n = len(free)
        mu_max: float | None = None
        if n > _DENSE_EIGEN_LIMIT:
            # The elastic stiffness is inverted through the factorization of
            # the first-order solve. ARPACK starts from a random vector, so
            # that the start has a component along every mode, but a fixed
            # one, so that the factor is the same at every call.
            Minv = LinearOperator((n, n), matvec=lu.solve, dtype=float)
            v0 = np.random.default_rng(0).standard_normal(n)
            try:
                mu_max = float(eigsh(-Kgs, k=1, M=Ks, Minv=Minv, which='LA',
                                     v0=v0, return_eigenvectors=False)[0])
            except ArpackError as error:
                # ARPACK converges slowly when the largest mu is small next
                # to the most negative one (a member in heavy tension
                # elsewhere), and can fail; the dense solver does not.
                if n > _DENSE_FALLBACK_LIMIT:
                    raise RuntimeError(
                        f"The sparse eigensolver did not converge on the "
                        f"critical load factor, and the {n} unrestrained "
                        f"degrees of freedom are too many for the dense one "
                        f"(at most {_DENSE_FALLBACK_LIMIT}). A member in "
                        "heavy tension can cause this.") from error
                mu_max = None
        if mu_max is None:
            mu_max = float(eigh(-Kgs.toarray(), Ks.toarray(),
                                eigvals_only=True,
                                subset_by_index=[n - 1, n - 1])[0])
        if mu_max <= 0:
            raise no_critical_load
        return 1.0/mu_max

    def _first_order(
        self, nodes: Nodes, members: Members, loads: Loads
    ) -> list[SubMember]:
        """First-order analysis with the elastic stiffness of each
        submember.

        Returns:
            list[SubMember]: All submembers of the model, in assembly order.
        """
        self.Kt = None
        self.iterations = 0
        self._end_forces = {}
        self._axial = {}
        self._setup(nodes, loads)
        submembers = self._submembers(members)
        self._transforms = np.array(
            [submbr.transformation_matrix for submbr in submembers]
        ).reshape((-1, 12, 12))
        self._submember_dofs = _dofs(submembers)
        elastic = [(submbr, submbr.Kl) for submbr in submembers]
        k_elastic = self._to_global(elastic)
        self.Kp = self._sum(k_elastic)
        # The sparse solver does not check its input, so a NaN would pass
        # into the results. The stiffness is checked first: a member whose
        # geometry gives a NaN stiffness gives NaN load actions too.
        assert self.force_vector is not None
        if not np.all(np.isfinite(self.Kp.data)):
            raise ValueError(
                "The stiffness of a member is not finite (NaN or infinity): "
                "check its properties and length.")
        if not np.all(np.isfinite(self.force_vector)):
            raise ValueError("A load is not finite (NaN or infinity).")
        free = self._free_dofs()
        self._Ks = self.Kp[free][:, free].tocsc() if free else None
        self._lu = None
        self._rcond = np.inf
        if self._Ks is not None:
            self._lu = self._check_stiffness(
                nodes, submembers, k_elastic, self._Ks,
                self._factorize(self._Ks))
            # The check that scipy.linalg.solve makes, with its threshold.
            self._rcond = 1/self._lu.condition_number(self._Ks)
            if self._rcond < sys.float_info.epsilon:
                warnings.warn(
                    f"The elastic stiffness is ill-conditioned (reciprocal "
                    f"condition number {self._rcond:.3g}): the results may "
                    "not be accurate. A very short submember, for example "
                    "between a joint and a load very close to it, can cause "
                    "this.",
                    LinAlgWarning, skip_file_prefixes=(_PACKAGE_DIR,))
        self.global_displacement_vector = self._solve_free(self._lu)
        self._recover(elastic, self.Kp)
        return submembers

    def _submembers(self, members: Members) -> list[SubMember]:
        """All submembers of the model, in assembly order."""
        return [
            submbr
            for mbr in members.members.values()
            for submbr in mbr.submembers.values()
        ]

    def _setup(self, nodes: Nodes, loads: Loads) -> None:
        """Count the degrees of freedom, list the restrained ones, and build
        the force vector and the span loads of the submembers from the
        loads."""
        # Determine the total degrees of freedom for the model.
        self.nDoF = nodes.count*6

        # Instantiate a list of the restrained degrees of freedom.
        self.restrainedDoF = []
        for i, node in enumerate(nodes.nodes.values()):
            self.restrainedDoF.extend(
                i*6 + n for n, DoF in enumerate(node.checked_restraint())
                if DoF == 1)

        # Remove duplicates from restrained degrees of freedom.
        self.restrainedDoF = list(dict.fromkeys(self.restrainedDoF))

        # Sort the restrained degrees of freedom in ascending order.
        self.restrainedDoF.sort()

        # The force vector: nodal and point loads in the order they were
        # added, then the equivalent nodal actions of the distributed loads.
        F = np.zeros((self.nDoF, 1))
        for load in loads:
            if isinstance(load, NodalLoad):
                dof = 'XYZ'.index(load.direction)
                if load.kind == 'moment':
                    dof += 3
                F[_first_dof(load.node) + dof, 0] += load.magnitude
            elif isinstance(load, PointLoad):
                i = _first_dof(load.node)
                F[i:i + 3, 0] += load.member.point_load_vector(
                    load.magnitude, load.direction)

        self._span_actions = {}
        self._span_intensities = {}
        for load in loads.distributed:
            for submbr, actions, w_major, w_minor in \
                    load.member.distributed_load_actions(
                        load.w1, load.w2, load.direction, load.node1,
                        load.node2):
                f_global = submbr.rotation_matrix @ actions
                i = _first_dof(submbr.node_i)
                j = _first_dof(submbr.node_j)
                F[i:i + 6, 0] += f_global[:6, 0]
                F[j:j + 6, 0] += f_global[6:, 0]
                key = id(submbr)
                self._span_actions[key] = (
                    self._span_actions.get(key, 0.0) + actions[:, 0])
                self._span_intensities[key] = (
                    self._span_intensities.get(key, 0.0)
                    + np.array([*w_major, *w_minor]))
        self.force_vector = F

    def _free_dofs(self) -> list[int]:
        """Indices of the unrestrained degrees of freedom, in order."""
        restrained = set(self.restrainedDoF)
        return [i for i in range(self.nDoF) if i not in restrained]

    def _assemble(
        self, local_matrices: list[tuple[SubMember, np.ndarray]]
    ) -> csr_array:
        """Assemble the structure matrix from local submember matrices.

        Args:
            local_matrices: Pairs of a submember and a 12x12 matrix in its
                local coordinates, for every submember in assembly order.

        Returns:
            csr_array: The sparse nDoF x nDoF matrix in global coordinates.
        """
        return self._sum(self._to_global(local_matrices))

    def _to_global(
        self, local_matrices: list[tuple[SubMember, np.ndarray]]
    ) -> np.ndarray:
        """Transform local submember matrices for every submember in
        assembly order to global coordinates as an (n x 12 x 12) array."""
        assert len(local_matrices) == len(self._transforms)
        T = self._transforms
        k_local = np.array([k for _, k in local_matrices]
                           ).reshape((-1, 12, 12))
        return T.transpose(0, 2, 1) @ k_local @ T

    def _sum(self, k_global: np.ndarray) -> csr_array:
        """The sparse nDoF x nDoF structure matrix of the global submember
        matrices in assembly order."""
        # Entry (a, b) of a submember's matrix goes to row dofs[a] and
        # column dofs[b]; entries that land on the same place are summed.
        dofs = self._submember_dofs
        rows = np.repeat(dofs, 12, axis=1)
        cols = np.tile(dofs, (1, 12))
        return coo_array(
            (k_global.ravel(), (rows.ravel(), cols.ravel())),
            shape=(self.nDoF, self.nDoF)).tocsr()

    @staticmethod
    def _factorize(Ks: csc_array, natural: bool = False) -> _Factor | None:
        """Factorize the stiffness at the unrestrained degrees of freedom.

        The matrix is symmetric, so it is factorized without pivoting, in an
        order applied to its rows and columns alike: the diagonal of U then
        holds the pivots of a Cholesky factorization in that order (each the
        square of a diagonal entry of the Cholesky factor), all positive if
        the matrix is positive definite.

        Args:
            Ks: The matrix, in compressed sparse column format.
            natural: Eliminate the degrees of freedom in the order of the
                nodes.

        Returns:
            _Factor | None: The factorization, or None if a pivot is exactly
            zero or the rows were reordered apart from the columns.
        """
        try:
            lu = splu(Ks, permc_spec='NATURAL' if natural else 'MMD_AT_PLUS_A',
                      diag_pivot_thresh=0.0, options={'SymmetricMode': True})
        except RuntimeError:   # "Factor is exactly singular"
            return None
        if not np.array_equal(lu.perm_r, lu.perm_c):
            return None
        # U is built anew at each access, so its diagonal is read once.
        return _Factor(lu, lu.U.diagonal(),
                       Ks.diagonal()[np.argsort(lu.perm_c)])

    def _solve_free(self, factor: _Factor | None) -> np.ndarray:
        """Solve K U = F for the unrestrained degrees of freedom.

        Args:
            factor: The factorization of K at the unrestrained degrees of
                freedom, or None if there are none.

        Returns:
            np.ndarray: The full (nDoF x 1) displacement vector, with zeros at
            the restrained degrees of freedom.
        """
        assert self.force_vector is not None

        free = self._free_dofs()
        displacements = np.zeros([self.nDoF, 1])
        if free:
            assert factor is not None
            displacements[free, 0] = factor.solve(self.force_vector[free, 0])
        return displacements

    def _check_stiffness(
        self,
        nodes: Nodes,
        submembers: list[SubMember],
        k_elastic: np.ndarray,
        Ks: csc_array,
        factor: _Factor | None
    ) -> _Factor:
        """Raise ValueError if the elastic structure stiffness is singular,
        or too ill-conditioned to solve, and return the factorization to
        solve with.

        Each node is tested first, so that the error can say which node has
        no stiffness and against what; then the structure as a whole, from
        the pivots of the factorization.

        Args:
            nodes: The nodes of the model.
            submembers: All submembers of the model, in assembly order.
            k_elastic: The elastic matrix of every submember in global
                coordinates, in assembly order (``_to_global``).
            Ks: The elastic stiffness at the unrestrained degrees of
                freedom.
            factor: Its factorization in a fill-reducing order
                (``_factorize``), or None if that failed.

        Returns:
            _Factor: ``factor`` if it is positive definite, otherwise a
            factorization in the order of the nodes.
        """
        free = self._free_dofs()
        names = ['Ux', 'Uy', 'Uz', 'phi_x', 'phi_y', 'phi_z']
        count = self.nDoF//6

        # Each node's stiffness is compared with the stiffness it would have
        # if no member end were released, so that the test does not depend on
        # the units or on stiffer members elsewhere. Both are the sums of the
        # submember blocks at the node. The transformation matrix is block
        # diagonal, so the diagonal blocks of the reference matrix need only
        # the diagonal blocks of the local one.
        Ti, Tj = self._transforms[:, :6, :6], self._transforms[:, 6:, 6:]
        unreleased = np.array(
            [submbr.Kl_unreleased for submbr in submembers]
        ).reshape((-1, 12, 12))
        dofs = self._submember_dofs
        i, j = dofs[:, 0]//6, dofs[:, 6]//6
        ends = np.concatenate([i, j])
        blocks = _node_sums(ends, np.concatenate(
            [k_elastic[:, :6, :6], k_elastic[:, 6:, 6:]]), count)
        reference = _node_sums(ends, np.concatenate(
            [Ti.transpose(0, 2, 1) @ unreleased[:, :6, :6] @ Ti,
             Tj.transpose(0, 2, 1) @ unreleased[:, 6:, 6:] @ Tj]), count)
        connected = np.zeros(count, dtype=bool)
        connected[i] = True
        connected[j] = True
        is_free = np.zeros(self.nDoF, dtype=bool)
        is_free[free] = True
        is_free = is_free.reshape(count, 6)

        # Screen every node at once: the smallest eigenvalue of its block,
        # scaled by the diagonal of its reference block, with the restrained
        # degrees of freedom left out (unit rows and columns). A node the
        # test below would find has a scaled eigenvalue below 6e-12, since
        # the scaled reference block has a unit diagonal, so its eigenvalues
        # are at most 6.
        r_diagonal = np.diagonal(reference, axis1=1, axis2=2)
        scale = np.where(is_free & (r_diagonal > 0),
                         1/np.sqrt(np.where(r_diagonal > 0, r_diagonal, 1.0)),
                         1.0)
        scaled = blocks*scale[:, :, None]*scale[:, None, :]
        restrained = ~is_free
        scaled[restrained] = 0.0
        scaled.transpose(0, 2, 1)[restrained] = 0.0
        node_index, dof_index = np.nonzero(restrained)
        scaled[node_index, dof_index, dof_index] = 1.0
        smallest = np.linalg.eigvalsh(scaled)[:, 0]

        node_list = list(nodes.nodes.values())
        for position in np.flatnonzero(smallest < 1e-9):
            node = node_list[position]
            c = node.coordinates
            if not connected[position]:
                raise ValueError(
                    f"Node {node.node_ID} at ({c.x:g}, {c.y:g}, {c.z:g}) is "
                    "not connected to any member. Connect it to a member or "
                    "restrain it.")
            node_dofs = np.flatnonzero(is_free[position])
            at_dofs = np.ix_(node_dofs, node_dofs)
            block: NDArray[np.float64] = blocks[position][at_dofs]
            reference_block: NDArray[np.float64] = reference[position][at_dofs]
            try:
                values, vectors = eigh(block, reference_block)
            except LinAlgError:
                # A member without torsional or bending stiffness: leave it
                # to the test of the whole structure below.
                continue
            if values[0] > 1e-12:
                continue
            # Report the direction with its first component positive.
            mode = vectors[:, 0]/np.linalg.norm(vectors[:, 0])
            mode = mode if mode[np.abs(mode) > 1e-6][0] > 0 else -mode
            terms = [
                (mode[n], names[dof])
                for n, dof in enumerate(node_dofs) if abs(mode[n]) > 1e-6
            ]
            if len(terms) == 1:
                what, fix = terms[0][1], "Restrain it at the node."
            else:
                what = " ".join(
                    f"{'-' if v < 0 else '+'} {abs(v):.3g} {name}"
                    for v, name in terms).lstrip("+ ")
                fix = "Restrain one of those degrees of freedom at the node."
            raise ValueError(
                f"Node {node.node_ID} at ({c.x:g}, {c.y:g}, {c.z:g}) has no "
                f"stiffness against {what}: every member there is released "
                f"for it. {fix}")

        # A mechanism spread over several nodes shows as a pivot that is not
        # positive or is a vanishing fraction of its diagonal entry, or as a
        # failed factorization. How small a pivot of a stable structure gets
        # depends on the order of elimination: next to a short, stiff
        # submember it can fall below 1e-12 of its diagonal entry in the
        # fill-reducing order, but not in the order of the nodes, for which
        # that threshold was set. A factorization that looks suspicious is
        # therefore repeated in the order of the nodes, which decides. A
        # stable structure with a very short submember can fail it too: its
        # stiffness is then too ill-conditioned to solve.
        if factor is not None and not factor.mechanism(1e-9):
            return factor
        natural = self._factorize(Ks, natural=True)
        if natural is None or natural.mechanism(1e-12):
            raise ValueError(_ILL_CONDITIONED)
        # The fill-reducing order is kept unless it met a pivot that is not
        # positive.
        return factor if factor is not None and factor.positive_definite \
            else natural

    def _second_order(
        self,
        submembers: list[SubMember],
        tolerance: float,
        max_iterations: int
    ) -> None:
        """Iterate from the first-order solution to second-order equilibrium.

        Each iteration solves ``[Kt(N)] {U} = {F}`` with the axial forces N
        of the previous one. Because the geometry is not updated, the
        internal forces are those of the total tangent stiffness,
        ``[Kt]{U}``, and the increment ``[Kt] {dU} = {F} - [Kt]{U}`` of
        McGuire et al. (Equations 12.11 and 12.16, the load increment zero
        after the first step) gives the same displacements.

        The unbalanced load of the current displacements, with each member
        carrying the axial force they produce, is
        ``{F} - [Kt(N)]{U} = [Kt(N_prev) - Kt(N)]{U}``, plus the rounding
        error of the previous solve, the same as in a first-order analysis,
        which no iteration reduces. The difference is formed element by
        element from the change in axial force
        (``SubMember.tangent_difference``). Forming ``{F} - [Kt]{U}``
        directly would leave rounding error from the elastic stiffness of
        short, stiff submembers far larger than the tolerance.
        """
        assert self.Kp is not None
        assert self.force_vector is not None
        assert self.global_displacement_vector is not None

        free = self._free_dofs()
        F = self.force_vector[free, 0]
        U = self.global_displacement_vector
        dofs = self._submember_dofs
        unbalanced = 0.0

        for iteration in range(1, max_iterations + 1):
            # The unbalanced load of the current displacements. Each
            # submember keeps the axial force it now carries, for the tangent
            # stiffness and for the P-delta moment along its span.
            R = np.zeros(self.nDoF)
            for submbr, submbr_dofs in zip(submembers, dofs):
                key = id(submbr)
                d, forces = self._end_forces[key]
                N_prev = self._axial.get(key, 0.0)
                N = float(forces[6])
                self._axial[key] = N
                R[submbr_dofs] += submbr.transformation_matrix.T @ (
                    submbr.tangent_difference(N_prev, N) @ d)
            unbalanced = float(np.linalg.norm(R[free]))

            # Tangent stiffness from the current axial forces.
            tangent = [
                (submbr, submbr.tangent_stiffness(self._axial[id(submbr)]))
                for submbr in submembers
            ]
            Kt = self._assemble(tangent)
            Kts = Kt[free][:, free].tocsc()
            lu = self._factorize(Kts)
            # As in the stability check, rounding in the fill-reducing order
            # can give a pivot that is not positive; the order of the nodes
            # decides.
            if lu is None or not lu.positive_definite:
                lu = self._factorize(Kts, natural=True)
            if lu is not None and lu.positive_definite:
                U[free, 0] = lu.solve(F)
            else:
                raise RuntimeError(
                    f"Second-order analysis failed in iteration {iteration}: "
                    "the tangent stiffness is not positive definite. The "
                    "loads are most likely at or above the second-order limit "
                    "load, which can be lower than the elastic critical load "
                    "because the axial forces change as the structure "
                    "deflects.")

            self.Kt = Kt
            self.iterations = iteration
            self._recover(tangent, Kt)

            # Converged when the unbalanced load of the displacements that
            # went into this iteration was small; the new displacements are
            # closer still. The displacement change is not tested, because
            # in an ill-conditioned model, such as a fine mesh near the
            # critical load, rounding keeps it from falling as low.
            if unbalanced <= tolerance*np.linalg.norm(F):
                return

        raise RuntimeError(
            f"Second-order analysis did not converge in {max_iterations} "
            f"iterations; the last unbalanced load norm was "
            f"{unbalanced:.3e}.")

    def _recover(
        self,
        local_matrices: list[tuple[SubMember, np.ndarray]],
        K: csr_array
    ) -> None:
        """Recover the reactions, and the end displacements and end forces
        of each submember (kept by the solver, not on the submember).

        Args:
            local_matrices: Pairs of a submember and the local stiffness
                matrix used to find its end forces.
            K: The structure matrix that produced the displacements.
        """
        assert self.global_displacement_vector is not None
        assert self.force_vector is not None

        # Back-substitute displacements to calculate reaction forces. The
        # stiffness forces at a node balance the loads applied to it plus its
        # reaction, so the applied loads (nodal loads and equivalent nodal
        # actions alike) are removed once per node.
        U = self.global_displacement_vector
        self.global_force_vector = K @ U - self.force_vector

        # Use nodal displacements to determine member forces.
        assert len(local_matrices) == len(self._submember_dofs)
        for (submbr, k_local), submbr_dofs in zip(
                local_matrices, self._submember_dofs):
            d = np.matmul(submbr.transformation_matrix, U[submbr_dofs, 0])

            # The forces of the displacements, less the equivalent nodal
            # actions of the span loads: the forces the nodes apply to the
            # submember's ends.
            key = id(submbr)
            forces = np.matmul(k_local, d)
            if key in self._span_actions:
                forces = forces - self._span_actions[key]
            self._end_forces[key] = (d, forces)

    def _results(
        self, nodes: Nodes, members: Members, second_order: bool
    ) -> Results:
        """Collect the recovered displacements, reactions and member forces
        into a Results object that later solves do not change."""
        assert self.global_displacement_vector is not None
        assert self.global_force_vector is not None

        # Reactions exist only at the restrained degrees of freedom; at the
        # others K U - F is rounding error.
        reactions = self.global_force_vector[:, 0].copy()
        reactions[self._free_dofs()] = 0.0

        return Results(
            nodes=list(nodes.nodes.values()),
            displacements=self.global_displacement_vector,
            reactions=reactions,
            members=[
                MemberResult(mbr, tuple(
                    self._submember_result(submbr)
                    for submbr in mbr.submembers.values()))
                for mbr in members.members.values()],
            second_order=second_order,
            iterations=self.iterations,
        )

    def _submember_result(self, submbr: SubMember) -> SubMemberResult:
        """The results of one submember, from the solver's own record of
        the analysis."""
        key = id(submbr)
        d, f = self._end_forces[key]
        w = self._span_intensities.get(key, np.zeros(4))
        return SubMemberResult(
            submember=submbr,
            displacements=d,
            # FORCE_KEYS follow the order of the degrees of freedom at an end.
            forces={name: (float(f[k]), float(f[k + 6]))
                    for k, name in enumerate(FORCE_KEYS)},
            w_major=(float(w[0]), float(w[1])),
            w_minor=(float(w[2]), float(w[3])),
            second_order_axial=self._axial.get(key, 0.0),
        )
