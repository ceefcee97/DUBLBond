"""Landmark-aware direct placement on a normalized source multigraph."""

import heapq
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import accumulate, combinations, pairwise
from math import atan2, cos, dist, hypot, isfinite, sin
from types import MappingProxyType
from typing import Literal

from networkx.utils import UnionFind

from .chemistry import BuiltMolecule, MoleculePolicy, build_molecule
from .config import derive_seed
from .geometry import GeometryEdge, GeometryGraph
from .models import AtomSpec, BondSpec, Connectivity, Diagnostic, OrderedGraph, Point2D


@dataclass(frozen=True, slots=True)
class EdgeTrace:
    """Ordered path through the generated atoms and bonds for a source edge."""

    atom_ids: tuple[str, ...]
    bond_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TopologyChange:
    """A recorded local junction replacement or intercomponent bridge."""

    kind: str
    source_nodes: tuple[str, ...]
    bond_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Outline:
    """One direct candidate with the original graph and explicit source provenance."""

    source: GeometryGraph
    molecule: BuiltMolecule
    node_atoms: Mapping[str, tuple[str, ...]]
    edge_traces: Mapping[str, EdgeTrace]
    changes: tuple[TopologyChange, ...]
    seed: int
    mode: Literal["outline", "scaffold", "hybrid"] = "outline"
    fragment_ids: tuple[str, ...] = ()


class GenerationInfeasible(ValueError):
    """Hard constraints prevent a direct candidate."""

    def __init__(self, code: str, message: str) -> None:
        self.diagnostic = Diagnostic(code=code, message=message)
        super().__init__(message)


@dataclass
class _Draft:
    points: dict[str, Point2D] = field(default_factory=dict)
    bonds: list[BondSpec] = field(default_factory=list)

    def add_atom(self, point: Point2D) -> str:
        identifier = f"a{len(self.points)}"
        self.points[identifier] = point
        return identifier

    def add_bond(self, start: str, end: str) -> str:
        identifier = f"b{len(self.bonds)}"
        self.bonds.append(BondSpec(id=identifier, start=start, end=end))
        return identifier


@dataclass
class _Interval:
    points: tuple[Point2D, ...]
    distances: tuple[float, ...]
    bonds: int = 1

    @property
    def length(self) -> float:
        return self.distances[-1]

    def sample(self, fraction: float) -> Point2D:
        target = self.length * fraction
        index = min(bisect_right(self.distances, target) - 1, len(self.points) - 2)
        offset = (target - self.distances[index]) / (
            self.distances[index + 1] - self.distances[index]
        )
        x0, y0 = self.points[index]
        x1, y1 = self.points[index + 1]
        return x0 + offset * (x1 - x0), y0 + offset * (y1 - y0)


@dataclass
class _TracePlan:
    edge: GeometryEdge
    start_atom: str
    end_atom: str
    intervals: list[_Interval]


def _incident_edges(source: GeometryGraph) -> dict[str, list[tuple[float, str, int, float]]]:
    incidents: dict[str, list[tuple[float, str, int, float]]] = {
        node.id: [] for node in source.nodes
    }
    for edge in source.edges:
        for end, node, point, neighbor in (
            (0, edge.start, edge.points[0], edge.points[1]),
            (1, edge.end, edge.points[-1], edge.points[-2]),
        ):
            x, y = neighbor[0] - point[0], neighbor[1] - point[1]
            incidents[node].append((atan2(y, x), edge.id, end, hypot(x, y)))
    return incidents


def _place_nodes(
    source: GeometryGraph, draft: _Draft, changes: list[TopologyChange], max_heavy_atoms: int
) -> tuple[dict[str, tuple[str, ...]], dict[tuple[str, int], str], dict[str, str]]:
    incidents = _incident_edges(source)
    memberships: dict[str, tuple[str, ...]] = {}
    ends: dict[tuple[str, int], str] = {}
    atom_to_node: dict[str, str] = {}
    for node in sorted(source.nodes, key=lambda item: item.id):
        attached = sorted(incidents[node.id])
        count = max(1, (len(attached) - 1) // 2)
        if len(draft.points) + count > max_heavy_atoms:
            raise GenerationInfeasible(
                "atom_budget", "The atom budget cannot preserve every junction and point."
            )
        atoms: tuple[str, ...]
        slots: tuple[str, ...]
        if count == 1:
            atoms = (draft.add_atom(node.point),)
            slots = atoms * 4
        else:
            first_angle = attached[0][0]
            span = 0.08 * min(item[3] for item in attached)
            positions = (span * (index / (count - 1) - 0.5) for index in range(count))
            atoms = tuple(
                draft.add_atom(
                    (
                        node.point[0] + cos(first_angle) * offset,
                        node.point[1] + sin(first_angle) * offset,
                    )
                )
                for offset in positions
            )
            slots = atoms[:1] * 3
            for atom in atoms[1:-1]:
                slots += (atom, atom)
            slots += atoms[-1:] * 3
            bond_ids = tuple(draft.add_bond(a, b) for a, b in pairwise(atoms))
            changes.append(TopologyChange("junction_expansion", (node.id,), bond_ids))
        memberships[node.id] = atoms
        atom_to_node.update((atom, node.id) for atom in atoms)
        for (_, edge_id, end, _), atom in zip(attached, slots, strict=False):
            ends[edge_id, end] = atom
    return memberships, ends, atom_to_node


def _plan_edges(
    source: GeometryGraph,
    endpoints: dict[tuple[str, int], str],
    memberships: dict[str, tuple[str, ...]],
) -> list[_TracePlan]:
    plans = []
    endpoint_pairs = set()
    for edge in sorted(source.edges, key=lambda item: item.id):
        start, end = endpoints[edge.id, 0], endpoints[edge.id, 1]
        anchors = (0, *edge.landmarks, len(edge.points) - 1)
        intervals = []
        for left, right in pairwise(anchors):
            points = edge.points[left : right + 1]
            distances = tuple(accumulate((dist(a, b) for a, b in pairwise(points)), initial=0.0))
            if not isfinite(distances[-1]):
                raise GenerationInfeasible(
                    "geometry_extent", "A source path is too long to sample."
                )
            intervals.append(_Interval(points, distances))
        pair = tuple(sorted((start, end)))
        minimum = 2 if pair in endpoint_pairs else 1
        if edge.start == edge.end:
            node_atoms = memberships[edge.start]
            junction_bonds = abs(node_atoms.index(start) - node_atoms.index(end))
            minimum = max(minimum, 3 - junction_bonds)
        for _ in range(max(0, minimum - len(intervals))):
            max(intervals, key=lambda section: section.length / section.bonds).bonds += 1
        if sum(section.bonds for section in intervals) == 1:
            endpoint_pairs.add(pair)
        plans.append(_TracePlan(edge, start, end, intervals))
    return plans


def _allocate_bonds(plans: list[_TracePlan], room: int, resolution: float) -> None:
    intervals = [interval for plan in plans for interval in plan.intervals]
    mandatory = sum(section.bonds for section in intervals) - len(plans)
    if mandatory > room:
        raise GenerationInfeasible(
            "atom_budget", "The atom budget cannot preserve the source landmarks and topology."
        )
    target = 0.16 - 0.13 * resolution
    heap = [
        (-section.length / (section.bonds + 0.5), index) for index, section in enumerate(intervals)
    ]
    heapq.heapify(heap)
    for _ in range(room - mandatory):
        if not heap or -heap[0][0] < target:
            break
        _, index = heapq.heappop(heap)
        section = intervals[index]
        section.bonds += 1
        heapq.heappush(heap, (-section.length / (section.bonds + 0.5), index))


def _trace_edge(plan: _TracePlan, seed: int, draft: _Draft) -> EdgeTrace:
    atom_ids = [plan.start_atom]
    for index, section in enumerate(plan.intervals):
        (x1, y1), (x2, y2) = section.points[0], section.points[-1]
        chord = hypot(x2 - x1, y2 - y1)
        near_linear = chord > 0 and all(
            abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) / chord
            <= min(0.003, 0.025 * section.length)
            for x, y in section.points
        )
        phase = 1 if derive_seed(seed, plan.edge.id, index) & 1 else -1
        for sample in range(1, section.bonds):
            x, y = section.sample(sample / section.bonds)
            if near_linear:
                offset = (
                    min(0.012, 0.14 * section.length / section.bonds)
                    * phase
                    * (-1 if sample % 2 else 1)
                )
                x -= (y2 - y1) / chord * offset
                y += (x2 - x1) / chord * offset
            atom_ids.append(draft.add_atom((x, y)))
        if index + 1 < len(plan.intervals):
            atom_ids.append(draft.add_atom(section.points[-1]))
    atom_ids.append(plan.end_atom)
    bond_ids = tuple(draft.add_bond(a, b) for a, b in pairwise(atom_ids))
    return EdgeTrace(tuple(atom_ids), bond_ids)


def _connect(
    draft: _Draft,
    connectivity: Connectivity,
    source_nodes: dict[str, str],
    changes: list[TopologyChange],
) -> None:
    if connectivity == "preserve_components":
        return
    components = UnionFind(draft.points)
    degree = dict.fromkeys(draft.points, 0)
    for bond in draft.bonds:
        components.union(bond.start, bond.end)
        degree[bond.start] += 1
        degree[bond.end] += 1
    count = len({components[atom] for atom in draft.points})
    if count == 1:
        return
    available = [atom for atom, value in degree.items() if value < 4]
    threshold = 0.15 if connectivity == "prefer_connected" else float("inf")
    candidates = sorted(
        (distance, first, second)
        for first, second in combinations(available, 2)
        if components[first] != components[second]
        if 0 < (distance := dist(draft.points[first], draft.points[second])) <= threshold
    )
    for _, first, second in candidates:
        if components[first] == components[second] or max(degree[first], degree[second]) >= 4:
            continue
        bridge_id = draft.add_bond(first, second)
        components.union(first, second)
        degree[first] += 1
        degree[second] += 1
        changes.append(
            TopologyChange(
                "component_bridge", (source_nodes[first], source_nodes[second]), (bridge_id,)
            )
        )
        count -= 1
        if count == 1:
            break
    if count > 1 and connectivity == "strict_connected":
        raise GenerationInfeasible(
            "connectivity", "The source components have no compatible direct bridge."
        )


def generate_outline(
    source: GeometryGraph,
    *,
    max_heavy_atoms: int = 250,
    resolution: float = 0.6,
    connectivity: Connectivity = "prefer_connected",
    seed: int = 42,
) -> Outline:
    """Trace the source as a validated all-carbon single-bond baseline.

    Every original node and edge receives provenance. High-degree junctions
    become small trees and disconnected components may acquire direct bridges.
    """
    if not 0 <= resolution <= 1:
        raise ValueError("Resolution must be between zero and one.")
    derive_seed(seed, "outline")
    policy = MoleculePolicy(
        max_heavy_atoms=max_heavy_atoms,
        connectivity=connectivity,
        allowed_elements=("C", "H"),
        allowed_bonds=("single",),
    )
    draft = _Draft()
    changes: list[TopologyChange] = []
    memberships, ends, source_nodes = _place_nodes(source, draft, changes, max_heavy_atoms)
    plans = _plan_edges(source, ends, memberships)
    _allocate_bonds(plans, max_heavy_atoms - len(draft.points), resolution)
    traces = {}
    for plan in plans:
        trace = _trace_edge(plan, seed, draft)
        traces[plan.edge.id] = trace
        source_nodes.update((atom, plan.edge.start) for atom in trace.atom_ids[1:-1])
    _connect(draft, connectivity, source_nodes, changes)
    graph = OrderedGraph(
        atoms=tuple(AtomSpec(id=identifier, element="C") for identifier in draft.points),
        bonds=tuple(draft.bonds),
        coordinates=tuple(draft.points.values()),
    )
    return Outline(
        source,
        build_molecule(graph, policy),
        MappingProxyType(memberships),
        MappingProxyType(traces),
        tuple(changes),
        seed,
    )
