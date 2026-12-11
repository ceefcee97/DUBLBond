"""Portable, versioned projects with verified molecule and archive round trips."""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tempfile
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Annotated, Literal, Self
from uuid import uuid4

from platformdirs import user_data_path
from pydantic import Field, model_validator

from .chemistry import build_molecule
from .config import Config, OptimizationSettings, RenderingSettings
from .fragments import FragmentTemplate
from .generation import EdgeTrace, Outline, TopologyChange
from .geometry import GeometryGraph
from .libraries import PALETTES, Palette, palette_smarts
from .models import OrderedGraph, SchemaModel, SchemaVersion, StableId, ValidationReport
from .preprocessing.models import GeometryDocument
from .preprocessing.raster import decode
from .preprocessing.svg import preflight
from .scoring import ScoredCandidate, ScoreReport, rerank_candidates, score_candidate

if TYPE_CHECKING:
    from .api import GenerationResult

MAX_ARCHIVE = 1024**3
MAX_METADATA = 128 * 1024**2
MAX_SOURCE = 25 * 1024**2
MAX_MEMBERS = 4096
SOURCE_FILES = {"svg": "source/input.svg", "png": "source/input.png", "jpeg": "source/input.jpg"}


class ProjectError(ValueError):
    """Archive, project identity, or data integrity failed validation."""


class TraceRecord(SchemaModel):
    """Serialized stable path provenance."""

    atom_ids: tuple[StableId, ...]
    bond_ids: tuple[StableId, ...]


class ChangeRecord(SchemaModel):
    """Serialized source-local change."""

    kind: str
    source_nodes: tuple[StableId, ...]
    bond_ids: tuple[StableId, ...]


class CandidateRecord(SchemaModel):
    """A versioned candidate DTO independent of RDKit runtime serialization."""

    schema_version: SchemaVersion = 1
    id: StableId
    graph: OrderedGraph
    report: ValidationReport
    node_atoms: dict[StableId, tuple[StableId, ...]]
    edge_traces: dict[StableId, TraceRecord]
    changes: tuple[ChangeRecord, ...]
    mode: Literal["outline", "scaffold", "hybrid"]
    seed: int
    fragments: tuple[StableId, ...] = ()
    score: ScoreReport | None = None

    @classmethod
    def capture(cls, identifier: str, outline: Outline, score: ScoreReport | None) -> Self:
        """Capture immutable identity, layout, provenance, and score evidence."""
        return cls(
            id=identifier,
            graph=outline.molecule.graph,
            report=outline.molecule.report,
            node_atoms=dict(outline.node_atoms),
            edge_traces={
                key: TraceRecord(atom_ids=value.atom_ids, bond_ids=value.bond_ids)
                for key, value in outline.edge_traces.items()
            },
            changes=tuple(
                ChangeRecord(
                    kind=change.kind, source_nodes=change.source_nodes, bond_ids=change.bond_ids
                )
                for change in outline.changes
            ),
            mode=outline.mode,
            seed=outline.seed,
            fragments=outline.fragment_ids,
            score=score,
        )

    def restore(self, geometry: GeometryGraph, palette: Palette, config: Config) -> Outline:
        """Rebuild and verify identity before the candidate can be shown or exported."""
        options = config.generation
        policy = palette.policy.model_copy(
            update={
                "connectivity": options.connectivity,
                "max_heavy_atoms": options.max_heavy_atoms,
            }
        )
        rebuilt = build_molecule(self.graph, policy)
        if not self.report.valid or rebuilt.report.canonical_smiles != self.report.canonical_smiles:
            raise ProjectError(f"Candidate {self.id} does not reproduce its stored identity.")
        current = rebuilt.report
        for key in (
            "formula",
            "heavy_atoms",
            "hydrogens",
            "components",
            "net_charge",
            "radicals",
            "stereo",
        ):
            if getattr(self.report, key) != getattr(current, key):
                raise ProjectError(f"Candidate {self.id} has inconsistent saved {key}.")
        if any(
            rebuilt.as_rdkit().HasSubstructMatch(pattern) for pattern in palette_smarts(palette)
        ):
            raise ProjectError(f"Candidate {self.id} violates the saved palette.")
        atoms = rebuilt.atom_indices
        bonds = {bond.id: (bond.start, bond.end) for bond in self.graph.bonds}
        geometry_keys = {node.id for node in geometry.nodes}
        if set(self.node_atoms) != geometry_keys or any(
            not group or not all(atom in atoms for atom in group)
            for group in self.node_atoms.values()
        ):
            raise ProjectError(f"Candidate {self.id} has invalid node provenance.")
        edges = {edge.id: edge for edge in geometry.edges}
        if set(self.edge_traces) != set(edges):
            raise ProjectError(f"Candidate {self.id} has incomplete edge provenance.")
        for key, trace in self.edge_traces.items():
            edge = edges[key]
            if (
                not trace.atom_ids
                or len(trace.atom_ids) != len(trace.bond_ids) + 1
                or trace.atom_ids[0] not in self.node_atoms[edge.start]
                or trace.atom_ids[-1] not in self.node_atoms[edge.end]
            ):
                raise ProjectError(f"Candidate {self.id} has inconsistent path ends.")
            for identifier, a, b in zip(
                trace.bond_ids, trace.atom_ids, trace.atom_ids[1:], strict=False
            ):
                if set(bonds.get(identifier, ())) != {a, b}:
                    raise ProjectError(f"Candidate {self.id} has invalid traced bonds.")
        if any(
            not all(node in geometry_keys for node in change.source_nodes)
            or not all(bond in bonds for bond in change.bond_ids)
            for change in self.changes
        ):
            raise ProjectError(f"Candidate {self.id} has invalid topology-change provenance.")
        return Outline(
            geometry,
            replace(rebuilt, report=self.report),
            MappingProxyType(dict(self.node_atoms)),
            MappingProxyType(
                {
                    key: EdgeTrace(item.atom_ids, item.bond_ids)
                    for key, item in self.edge_traces.items()
                }
            ),
            tuple(
                TopologyChange(item.kind, item.source_nodes, item.bond_ids) for item in self.changes
            ),
            self.seed,
            self.mode,
            self.fragments,
        )


class RunRecord(SchemaModel):
    """Configuration and source graph snapshots for one immutable run."""

    id: StableId
    config: Config
    palette: Palette
    fragment_snapshots: tuple[FragmentTemplate, ...] = ()
    document: GeometryDocument
    geometry: GeometryGraph
    candidates: tuple[CandidateRecord, ...]
    termination: str


class ProjectRecord(SchemaModel):
    """Persisted project body and scoped history/favorite identifiers."""

    schema_version: SchemaVersion = 1
    id: StableId
    title: Annotated[str, Field(min_length=1, max_length=160)]
    source_format: Literal["svg", "png", "jpeg"]
    rendering: RenderingSettings = Field(default_factory=RenderingSettings)
    runs: tuple[RunRecord, ...] = ()
    favorites: tuple[tuple[StableId, StableId], ...] = ()

    @model_validator(mode="after")
    def check_history(self) -> Self:
        if len({run.id for run in self.runs}) != len(self.runs):
            raise ValueError("Run IDs must be unique in a project.")
        candidates = set()
        for run in self.runs:
            scoped = {(run.id, item.id) for item in run.candidates}
            if len(scoped) != len(run.candidates):
                raise ValueError("Candidate IDs must be unique within a run.")
            candidates.update(scoped)
        if not set(self.favorites) <= candidates or len(set(self.favorites)) != len(self.favorites):
            raise ValueError("A favorite must uniquely identify a saved candidate.")
        return self


@dataclass(frozen=True, slots=True)
class Project:
    """In-memory project with held source bytes and immutable history records."""

    record: ProjectRecord
    source: bytes

    def with_run(self, result: GenerationResult) -> Self:
        """Save the exact result and settings as a new run without changing history."""
        if hashlib.sha256(self.source).hexdigest() != result.document.image.sha256:
            raise ProjectError("The run source differs from the project source.")
        palette = result.palette_snapshot or PALETTES.get(result.config.generation.palette)
        if palette is None:
            raise ProjectError("The run's palette snapshot is unavailable.")
        by_candidate = (
            {id(item.candidate): item.score for item in result.search.candidates}
            if result.search
            else {}
        )
        run = RunRecord(
            id=uuid4().hex,
            config=Config.model_validate_json(result.config.model_dump_json()),
            palette=palette,
            fragment_snapshots=result.fragment_snapshots,
            document=result.document,
            geometry=result.geometry,
            candidates=tuple(
                CandidateRecord.capture(f"c{i}", item, by_candidate.get(id(item)))
                for i, item in enumerate(result.candidates, start=1)
            ),
            termination=result.search.termination if result.search else result.status,
        )
        return type(self)(
            self.record.model_copy(update={"runs": (*self.record.runs, run)}), self.source
        )

    def with_favorite(self, run_id: str, candidate_id: str, enabled: bool = True) -> Self:
        """Return a project with an explicitly scoped favorite changed."""
        favorites = set(self.record.favorites)
        if enabled:
            favorites.add((run_id, candidate_id))
        else:
            favorites.discard((run_id, candidate_id))
        updated = ProjectRecord.model_validate_json(
            self.record.model_copy(update={"favorites": tuple(sorted(favorites))}).model_dump_json()
        )
        return type(self)(updated, self.source)


class _Member(SchemaModel):
    size: Annotated[int, Field(ge=0)]
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class _Manifest(SchemaModel):
    schema_version: SchemaVersion = 1
    kind: Literal["dublbond-project"] = "dublbond-project"
    members: dict[str, _Member]


def new_project(source: bytes, result: GenerationResult, *, title: str = "Drawing") -> Project:
    """Create a project for a completed or partial run on identified source bytes."""
    record = ProjectRecord(
        id=uuid4().hex,
        title=title,
        source_format=result.document.image.format,
        rendering=result.config.rendering,
    )
    return Project(record, source).with_run(result)


def atomic_write(target: Path, data: bytes, *, overwrite: bool = False) -> None:
    """Publish an atomically written file without silently replacing an existing one."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=".dublbond-", dir=target.parent, delete=False
    ) as stream:
        staged = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if overwrite:
                os.replace(staged, target)
            else:
                os.link(staged, target)
        finally:
            stream.close()
            staged.unlink(missing_ok=True)


def project_bytes(project: Project) -> bytes:
    """Encode an archive with a digest and stored size for every member."""
    if len(project.source) > MAX_SOURCE:
        raise ProjectError("Project source exceeds 25 MiB.")
    snapshot = project.record.model_dump_json().encode("utf-8")
    if len(snapshot) > MAX_METADATA:
        raise ProjectError("Project metadata exceeds its archive limit.")
    entries = {SOURCE_FILES[project.record.source_format]: project.source, "project.json": snapshot}
    manifest = _Manifest(
        members={
            key: _Member(size=len(data), sha256=hashlib.sha256(data).hexdigest())
            for key, data in entries.items()
        }
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=2) as archive:
        archive.writestr("manifest.json", manifest.model_dump_json())
        for name, data in entries.items():
            archive.writestr(name, data)
    return output.getvalue()


def save_project(project: Project, path: Path | str, *, overwrite: bool = False) -> Path:
    """Save the portable archive in one atomic filesystem update."""
    target = Path(path)
    atomic_write(target, project_bytes(project), overwrite=overwrite)
    return target


def _members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    entries = archive.infolist()
    if len(entries) > MAX_MEMBERS:
        raise ProjectError("Project has too many archive members.")
    total = 0
    indexed = {}
    for entry in entries:
        name = entry.filename
        path = PurePosixPath(name)
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if (
            path.is_absolute()
            or name != path.as_posix()
            or any(part in {"..", "."} for part in name.split("/"))
            or "\\" in name
            or ":" in name
            or entry.orig_filename != name
            or name in indexed
            or not name
            or entry.flag_bits & 1
            or entry.is_dir()
            or mode not in {0, stat.S_IFREG}
            or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
        ):
            raise ProjectError(
                "Project contains unsafe, duplicate, or unsupported archive entries."
            )
        if entry.file_size > 500 * max(1, entry.compress_size):
            raise ProjectError("Project member exceeds the compression ratio limit.")
        total += entry.file_size
        if total > MAX_ARCHIVE:
            raise ProjectError("Project exceeds the uncompressed size limit.")
        indexed[name] = entry
    return indexed


def _read(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, limit: int) -> bytes:
    if entry.file_size > limit:
        raise ProjectError("A project member exceeds its declared resource budget.")
    with archive.open(entry) as stream:
        data = stream.read(entry.file_size + 1)
    if len(data) != entry.file_size:
        raise ProjectError("A project member has an inconsistent byte count.")
    return data


def _unique_json(data: bytes) -> bytes:
    def unique(entries: list[tuple[str, object]]) -> dict[str, object]:
        result = dict(entries)
        if len(result) != len(entries):
            raise ProjectError("Project JSON object contains duplicate keys.")
        return result

    json.loads(data, object_pairs_hook=unique)
    return data


def _load(archive: zipfile.ZipFile) -> Project:
    members = _members(archive)
    if "manifest.json" not in members or "project.json" not in members:
        raise ProjectError("Project archive is missing the manifest or project record.")
    manifest = _Manifest.model_validate_json(
        _unique_json(_read(archive, members["manifest.json"], 512 * 1024))
    )
    if set(manifest.members) != set(members) - {"manifest.json"}:
        raise ProjectError("Archive entries differ from the manifest.")
    payloads = {}
    for name, expected in manifest.members.items():
        if name != "project.json" and name not in SOURCE_FILES.values():
            raise ProjectError("Project contains an unsupported payload.")
        limit = MAX_METADATA if name == "project.json" else MAX_SOURCE
        data = _read(archive, members[name], limit)
        if len(data) != expected.size or hashlib.sha256(data).hexdigest() != expected.sha256:
            raise ProjectError("Project member digest or size did not match.")
        payloads[name] = data
    record = ProjectRecord.model_validate_json(_unique_json(payloads["project.json"]))
    expected_source = SOURCE_FILES[record.source_format]
    if set(payloads) != {"project.json", expected_source}:
        raise ProjectError("Project requires exactly one matching source.")
    source = payloads[expected_source]
    if record.source_format == "svg":
        preflight(source)
    else:
        decode(source, record.source_format.upper())
    digest = hashlib.sha256(source).hexdigest()
    for run in record.runs:
        if run.document.image.sha256 != digest or run.document.image.format != record.source_format:
            raise ProjectError("A run does not match the saved source image.")
        if not run.palette.id == run.config.generation.palette:
            raise ProjectError("A run does not match its saved palette.")
        for item in run.candidates:
            item.restore(run.geometry, run.palette, run.config)
    return Project(record, source)


def load_project(archive: Path | str | bytes) -> Project:
    """Safely read and validate a project without extracting member files."""
    source = io.BytesIO(archive) if isinstance(archive, bytes) else Path(archive)
    size = source.getbuffer().nbytes if isinstance(source, io.BytesIO) else source.stat().st_size
    if size > MAX_ARCHIVE:
        raise ProjectError("Project exceeds the archive size limit.")
    try:
        with zipfile.ZipFile(source) as package:
            return _load(package)
    except ProjectError:
        raise
    except (zipfile.BadZipFile, ValueError, OSError, RuntimeError, RecursionError) as exc:
        raise ProjectError(f"Invalid DUBLBond project: {exc}") from exc


def save_recovery(project: Project, directory: Path | None = None) -> Path:
    """Save a recovery file separately from manual project paths."""
    base = directory if directory is not None else user_data_path("DUBLBond") / "recovery"
    digest = hashlib.sha256(project.record.id.encode("ascii")).hexdigest()[:32]
    return save_project(project, base / f"{digest}.dublbond", overwrite=True)


def rerank_project(
    project: Project, settings: OptimizationSettings, *, run_id: str | None = None
) -> Project:
    """Add a reranked run while preserving the original run, identity, and favorites."""
    run = next(
        (item for item in reversed(project.record.runs) if run_id is None or run_id == item.id),
        None,
    )
    if run is None:
        raise ProjectError("The project has no matching saved run.")
    items = []
    records = {}
    for record in run.candidates:
        outline = record.restore(run.geometry, run.palette, run.config)
        items.append(
            ScoredCandidate(outline, record.score or score_candidate(outline, settings.weights))
        )
        records[id(outline)] = record
    ordered = rerank_candidates(
        tuple(items),
        settings,
        prefer_connected=run.config.generation.connectivity == "prefer_connected",
    )
    saved = run.model_copy(
        update={
            "id": uuid4().hex,
            "config": run.config.model_copy(update={"optimization": settings}),
            "candidates": tuple(
                records[id(item.candidate)].model_copy(update={"score": item.score})
                for item in ordered
            ),
            "termination": "reranked",
        }
    )
    return Project(
        project.record.model_copy(update={"runs": (*project.record.runs, saved)}), project.source
    )
