"""Fixed-canvas geometry and drawing metrics for validated molecular candidates."""

from dataclasses import dataclass, field
from itertools import pairwise
from math import exp, hypot, sqrt
from typing import Annotated

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont
from pydantic import Field
from rdkit import Chem, DataStructs
from rdkit.Chem import rdFingerprintGenerator
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
from shapely.geometry import LineString
from shapely.strtree import STRtree

from .config import OptimizationSettings, ScoreWeights
from .generation import Outline
from .geometry import GeometryGraph
from .models import Point2D, SchemaModel, SchemaVersion

type FloatArray = NDArray[np.float64]
type Mask = NDArray[np.bool_]
type Score = Annotated[float, Field(ge=0, le=100)]
TOLERANCES = (0.005, 0.015, 0.03)
TOLERANCE_WEIGHTS = (0.25, 0.40, 0.35)
FINGERPRINT = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=1024)


class Coverage(SchemaModel):
    """Bidirectional point or ink coverage at one normalized tolerance."""

    tolerance: float
    recall: float
    precision: float
    f1: float


class DistanceReport(SchemaModel):
    """Directed distance and coverage in a shared normalized coordinate frame."""

    source_to_candidate: float
    candidate_to_source: float
    coverage: tuple[Coverage, ...]
    similarity: Score


class ScoreReport(SchemaModel):
    """Technical ranking metrics for a validated molecular candidate."""

    schema_version: SchemaVersion = 1
    geometry: DistanceReport
    ink: DistanceReport
    visual_similarity: Score
    depiction_quality: Score
    topology_preservation: Score
    symmetry_preservation: Score | None = None
    chemical_plausibility: Score | None = None
    total: Score


@dataclass(frozen=True)
class _Samples:
    points: FloatArray
    weights: FloatArray


@dataclass
class ScoreContext:
    """Source samples, fixed transforms, and render distance fields reused by search."""

    source: GeometryGraph
    samples: _Samples = field(init=False)
    tree: cKDTree = field(init=False)
    fields: dict[int, tuple[Mask, FloatArray]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.samples = _source_samples(self.source)
        self.tree = cKDTree(self.samples.points)

    def target_ink(self, pixels: int) -> tuple[Mask, FloatArray]:
        """Return the raster and distance field for the fixed normalized target."""
        if pixels not in self.fields:
            raster = _render(self.source, None, pixels)
            self.fields[pixels] = (
                raster,
                np.asarray(distance_transform_edt(~raster), dtype=np.float64),
            )
        return self.fields[pixels]


def _sample(paths: list[tuple[tuple[Point2D, ...], float]]) -> _Samples:
    prepared = [
        (LineString(points) if len(points) > 1 else None, points[0], importance)
        for points, importance in paths
    ]
    total = sum(line.length for line, _, _ in prepared if line is not None)
    step = max(0.002, total / 15_000)
    points = []
    weights = []
    for shape, anchor, importance in prepared:
        if shape is None or shape.length == 0:
            points.append(anchor)
            weights.append(0.01 * max(0.08, importance))
            continue
        count = max(2, round(shape.length / step))
        weight = max(0.002, shape.length) * max(0.08, importance) / count
        for i in range(count):
            point = shape.interpolate((i + 0.5) / count, normalized=True)
            points.append((point.x, point.y))
            weights.append(weight)
    if not points:
        raise ValueError("At least one geometry sample is required.")
    if len(points) > 20_000:
        indices = np.linspace(0, len(points) - 1, 20_000, dtype=np.int64)
        return _Samples(np.asarray(points)[indices], np.asarray(weights)[indices])
    return _Samples(np.asarray(points, dtype=np.float64), np.asarray(weights, dtype=np.float64))


def _source_samples(source: GeometryGraph) -> _Samples:
    attached = {identifier for edge in source.edges for identifier in (edge.start, edge.end)}
    paths = [(edge.points, edge.importance) for edge in source.edges]
    paths.extend(
        ((node.point,), node.importance) for node in source.nodes if node.id not in attached
    )
    return _sample(paths)


def _candidate_samples(candidate: Outline) -> _Samples:
    graph = candidate.molecule.graph
    locations = {atom.id: point for atom, point in zip(graph.atoms, graph.coordinates, strict=True)}
    attached = {identifier for bond in graph.bonds for identifier in (bond.start, bond.end)}
    paths: list[tuple[tuple[Point2D, ...], float]] = [
        ((locations[bond.start], locations[bond.end]), 1.0) for bond in graph.bonds
    ]
    paths.extend(
        ((point,), 1.0) for identifier, point in locations.items() if identifier not in attached
    )
    return _sample(paths)


def _report(
    first: FloatArray,
    second: FloatArray,
    first_weights: FloatArray | None = None,
    second_weights: FloatArray | None = None,
) -> DistanceReport:
    first_mean = float(np.average(first, weights=first_weights))
    second_mean = float(np.average(second, weights=second_weights))
    coverage = []
    for tolerance in TOLERANCES:
        recall = float(np.average(first <= tolerance, weights=first_weights))
        precision = float(np.average(second <= tolerance, weights=second_weights))
        coverage.append(
            Coverage(
                tolerance=tolerance,
                recall=recall,
                precision=precision,
                f1=2 * precision * recall / (recall + precision) if recall + precision else 0.0,
            )
        )
    f1 = sum(item.f1 * weight for item, weight in zip(coverage, TOLERANCE_WEIGHTS, strict=True))
    mean = (first_mean + second_mean) / 2
    return DistanceReport(
        source_to_candidate=first_mean,
        candidate_to_source=second_mean,
        coverage=tuple(coverage),
        similarity=100 * (0.5 * exp(-mean / 0.015) + 0.5 * f1),
    )


def _render(source: GeometryGraph, candidate: Outline | None, pixels: int) -> Mask:
    image = Image.new("L", (pixels, pixels))
    draw = ImageDraw.Draw(image)
    scale = pixels / 1.15
    margin = (pixels - scale) / 2
    width = max(1, round(scale * 0.005))

    def position(point: Point2D) -> Point2D:
        x, y = point
        return margin + x * scale, pixels - (margin + y * scale)

    def dot(point: Point2D) -> None:
        x, y = position(point)
        draw.ellipse((x - width, y - width, x + width, y + width), fill=255)

    if candidate is None:
        attached: set[str] = set()
        for edge in source.edges:
            draw.line([position(point) for point in edge.points], width=width, fill=255)
            attached.update((edge.start, edge.end))
        for node in source.nodes:
            if node.id not in attached:
                dot(node.point)
    else:
        graph = candidate.molecule.graph
        locations = dict(zip((atom.id for atom in graph.atoms), graph.coordinates, strict=True))
        molecule = candidate.molecule.as_rdkit()
        Chem.Kekulize(molecule, clearAromaticFlags=True)
        attached = set()
        for index, bond in enumerate(graph.bonds):
            (x, y), (u, v) = position(locations[bond.start]), position(locations[bond.end])
            multiplicity = int(molecule.GetBondWithIdx(index).GetBondTypeAsDouble())
            length = hypot(u - x, v - y)
            if length:
                for member in range(multiplicity):
                    offset = (member - (multiplicity - 1) / 2) * width * 1.7
                    dx, dy = (v - y) * offset / length, (x - u) * offset / length
                    draw.line((x + dx, y + dy, u + dx, v + dy), fill=255, width=width)
            attached.update((bond.start, bond.end))
        font = ImageFont.load_default(size=max(7, round(scale * 0.022)))
        for atom in graph.atoms:
            if atom.element != "C":
                draw.text(
                    position(locations[atom.id]), atom.element, fill=255, font=font, anchor="mm"
                )
            elif atom.id not in attached:
                dot(locations[atom.id])
    return np.asarray(image, dtype=np.uint8) > 0


def _drawing_quality(candidate: Outline) -> float:
    graph = candidate.molecule.graph
    locations = dict(zip((atom.id for atom in graph.atoms), graph.coordinates, strict=True))
    neighbor: dict[str, list[str]] = {atom.id: [] for atom in graph.atoms}
    if not graph.bonds:
        return 100.0
    shapes = [LineString((locations[bond.start], locations[bond.end])) for bond in graph.bonds]
    lengths = np.asarray([shape.length for shape in shapes], dtype=np.float64)
    median = max(1e-6, float(np.median(lengths)))
    relative = lengths / median
    length_cost = float(np.mean((relative < 0.45) | (relative > 2.2)))
    bonded = {frozenset((bond.start, bond.end)): bond.order for bond in graph.bonds}
    for bond in graph.bonds:
        neighbor[bond.start].append(bond.end)
        neighbor[bond.end].append(bond.start)
    hidden = 0
    for atom in graph.atoms:
        if atom.element != "C" or len(neighbor[atom.id]) != 2:
            continue
        a, b = neighbor[atom.id]
        if any(bonded[frozenset((atom.id, other))] != "single" for other in (a, b)):
            continue
        x, y = locations[atom.id]
        u, v = locations[a][0] - x, locations[a][1] - y
        p, q = locations[b][0] - x, locations[b][1] - y
        if (u * p + v * q) < -0.985 * hypot(u, v) * hypot(p, q):
            hidden += 1
    overlap_pairs = cKDTree(graph.coordinates).query_pairs(median * 0.28)
    overlap = sum(
        frozenset((graph.atoms[i].id, graph.atoms[j].id)) not in bonded for i, j in overlap_pairs
    )
    shapes_tree = STRtree(shapes)
    crosses = 0
    for i, shape in enumerate(shapes):
        bond = graph.bonds[i]
        for j0 in shapes_tree.query(shape):
            j = int(j0)
            if j <= i:
                continue
            other = graph.bonds[j]
            if {bond.start, bond.end}.isdisjoint({other.start, other.end}) and shape.crosses(
                shapes[j]
            ):
                crosses += 1
    penalty = (
        0.75 * length_cost
        + 1.1 * hidden / len(graph.atoms)
        + 1.5 * overlap / len(graph.atoms)
        + 1.5 * crosses / len(graph.bonds)
    )
    return 100 * exp(-penalty)


def _topology(candidate: Outline) -> float:
    graph = candidate.molecule.graph
    atoms = {atom.id for atom in graph.atoms}
    bonds = {bond.id: {bond.start, bond.end} for bond in graph.bonds}
    preserved = sum(
        (ids := candidate.node_atoms.get(node.id)) is not None
        and bool(ids)
        and all(item in atoms for item in ids)
        for node in candidate.source.nodes
    )
    for edge in candidate.source.edges:
        trace = candidate.edge_traces.get(edge.id)
        if trace is None or len(trace.atom_ids) != len(trace.bond_ids) + 1:
            continue
        if trace.atom_ids[0] not in candidate.node_atoms.get(edge.start, ()) or trace.atom_ids[
            -1
        ] not in candidate.node_atoms.get(edge.end, ()):
            continue
        if all(
            bonds.get(identifier) == {a, b}
            for identifier, (a, b) in zip(trace.bond_ids, pairwise(trace.atom_ids), strict=True)
        ):
            preserved += 1
    count = len(candidate.source.nodes) + len(candidate.source.edges)
    bridges = sum(change.kind == "component_bridge" for change in candidate.changes)
    return max(0.0, 100.0 * preserved / count - min(20.0, bridges * 2.0))


def _symmetry(candidate: Outline) -> float | None:
    if not candidate.source.symmetry:
        return None
    graph = candidate.molecule.graph
    points = dict(zip((atom.id for atom in graph.atoms), graph.coordinates, strict=True))
    atoms = {atom.id: atom.element for atom in graph.atoms}
    values = []
    for symmetry in candidate.source.symmetry:
        results = []
        for first, second in symmetry.node_matches:
            group_a, group_b = (
                candidate.node_atoms.get(first, ()),
                candidate.node_atoms.get(second, ()),
            )
            if not group_a or not group_b:
                continue
            a = np.mean([points[item] for item in group_a], axis=0)
            b = np.mean([points[item] for item in group_b], axis=0)
            dim = 0 if symmetry.axis == "vertical" else 1
            a[dim] = 2 * symmetry.position - a[dim]
            geometric = exp(-float(np.linalg.norm(a - b)) / 0.04)
            elements = sorted(atoms[item] for item in group_a) == sorted(
                atoms[item] for item in group_b
            )
            results.append((geometric + elements) / 2)
        if results:
            values.append(100 * sum(results) / len(results))
    return sum(values) / len(values) if values else None


def score_candidate(
    candidate: Outline,
    weights: ScoreWeights | None = None,
    *,
    context: ScoreContext | None = None,
    render_pixels: int = 1024,
) -> ScoreReport:
    """Score geometry, ink, chemistry-independent legibility, and topology."""
    context = context if context is not None else ScoreContext(candidate.source)
    if context.source != candidate.source:
        raise ValueError("Score context must use the candidate source graph.")
    weights = weights if weights is not None else ScoreWeights()
    target, samples = context.samples, _candidate_samples(candidate)
    first, _ = cKDTree(samples.points).query(target.points)
    second, _ = context.tree.query(samples.points)
    geometry = _report(first, second, target.weights, samples.weights)

    ink, source_distance = context.target_ink(render_pixels)
    drawn = _render(candidate.source, candidate, render_pixels)
    unit = 1.15 / render_pixels
    if not np.any(drawn):
        report = _report(np.asarray([sqrt(2.0)]), np.asarray([sqrt(2.0)]))
        rendered = report.model_copy(update={"similarity": 0.0})
    else:
        reverse = distance_transform_edt(~drawn)
        rendered = _report(reverse[ink] * unit, source_distance[drawn] * unit)
    visual = 0.75 * geometry.similarity + 0.25 * rendered.similarity
    drawing = _drawing_quality(candidate)
    topology = _topology(candidate)
    symmetry = _symmetry(candidate)
    plausibility = candidate.molecule.report.plausibility_score
    values = {
        "visual_similarity": visual,
        "depiction_quality": drawing,
        "topology_preservation": topology,
        "symmetry_preservation": symmetry,
        "chemical_plausibility": plausibility,
    }
    total = _weighted_total(values, weights)
    return ScoreReport(
        geometry=geometry,
        ink=rendered,
        total=total,
        visual_similarity=visual,
        depiction_quality=drawing,
        topology_preservation=topology,
        symmetry_preservation=symmetry,
        chemical_plausibility=plausibility,
    )


def _weighted_total(values: dict[str, float | None], weights: ScoreWeights) -> float:
    active_weights = weights.model_dump()
    pairs = [
        (float(active_weights[key]), value) for key, value in values.items() if value is not None
    ]
    denominator = sum(weight for weight, _ in pairs)
    if not denominator:
        raise ValueError("No positively weighted score is applicable.")
    return min(100.0, sum(weight * value for weight, value in pairs) / denominator)


@dataclass(frozen=True, slots=True)
class ScoredCandidate:
    """A validated candidate with fixed-context metric evidence."""

    candidate: Outline
    score: ScoreReport


def rank_candidates(
    candidates: tuple[ScoredCandidate, ...],
    settings: OptimizationSettings | None = None,
    *,
    prefer_connected: bool = True,
) -> tuple[ScoredCandidate, ...]:
    """Rank valid candidates, giving connected candidates priority in the global window."""
    settings = settings if settings is not None else OptimizationSettings()
    valid = tuple(item for item in candidates if item.candidate.molecule.report.valid)
    if not valid:
        return ()
    lower = max(item.score.total for item in valid) - settings.connectivity_preference_window

    def order(item: ScoredCandidate) -> tuple[int, int, int, str, tuple[Point2D, ...]]:
        report = item.candidate.molecule.report
        if prefer_connected and item.score.total >= lower:
            connected_group = 0 if report.components == 1 else 1
        else:
            connected_group = 2 if prefer_connected else 0
        return (
            connected_group,
            -round(item.score.total * 10),
            report.heavy_atoms or 0,
            report.canonical_smiles or "",
            item.candidate.molecule.graph.coordinates,
        )

    return tuple(sorted(valid, key=order))


def diversify_candidates(
    ranked: tuple[ScoredCandidate, ...], limit: int, diversity: str
) -> tuple[ScoredCandidate, ...]:
    """Keep the best result and sample distinct chemistry and art from the quality band."""
    unique = []
    seen = set()
    for item in ranked:
        key = (
            item.candidate.molecule.report.canonical_smiles,
            item.candidate.molecule.graph.coordinates,
        )
        if key not in seen:
            seen.add(key)
            unique.append(item)
    if not unique or limit < 1:
        return ()
    if diversity == "off" or len(unique) <= limit:
        return tuple(unique[:limit])
    threshold = unique[0].score.total - 10
    eligible = [i for i in range(1, len(unique)) if unique[i].score.total >= threshold]
    chem = diversity in {"chemical", "both"}
    art = diversity in {"artistic", "both"}
    fingerprints = (
        [FINGERPRINT.GetFingerprint(item.candidate.molecule.as_rdkit()) for item in unique]
        if chem
        else []
    )
    images = [_render(item.candidate.source, item.candidate, 100) for item in unique] if art else []
    selected = [0]

    def novelty(index: int) -> float:
        result = []
        for prior in selected:
            parts = []
            if chem:
                parts.append(
                    1 - DataStructs.TanimotoSimilarity(fingerprints[index], fingerprints[prior])
                )
            if art:
                difference = int(np.count_nonzero(images[index] != images[prior]))
                coverage = max(1, int(np.count_nonzero(images[index] | images[prior])))
                parts.append(difference / coverage)
            if parts:
                result.append(sum(parts) / len(parts))
        return min(result) if result else 0.0

    while eligible and len(selected) < limit:
        choice = max(eligible, key=lambda index: (novelty(index), -index))
        selected.append(choice)
        eligible.remove(choice)
    for index in range(1, len(unique)):
        if len(selected) == limit:
            break
        if index not in selected:
            selected.append(index)
    return tuple(unique[index] for index in selected)


def rerank_candidates(
    candidates: tuple[ScoredCandidate, ...],
    settings: OptimizationSettings,
    *,
    prefer_connected: bool = True,
) -> tuple[ScoredCandidate, ...]:
    """Reapply new weights using stored raw metrics and no chemical edits."""
    redone = []
    for item in candidates:
        report = item.score
        values = {
            "visual_similarity": report.visual_similarity,
            "depiction_quality": report.depiction_quality,
            "topology_preservation": report.topology_preservation,
            "symmetry_preservation": report.symmetry_preservation,
            "chemical_plausibility": report.chemical_plausibility,
        }
        score = report.model_copy(update={"total": _weighted_total(values, settings.weights)})
        redone.append(ScoredCandidate(item.candidate, score))
    return rank_candidates(tuple(redone), settings, prefer_connected=prefer_connected)
