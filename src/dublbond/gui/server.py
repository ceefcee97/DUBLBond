"""Loopback-only FastAPI routes for the offline DUBLBond application."""

import hmac
import io
import json
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal, cast
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from platformdirs import user_data_path
from rdkit import Chem

from ..budget import resolve_effort
from ..cache import PreparationCache
from ..config import Config, RenderingSettings
from ..fragments import FragmentTemplate, Port, compile_fragment
from ..generation import Outline
from ..libraries import PALETTES, Palette, builtin_fragments
from ..local_library import LocalLibrary
from ..output import (
    EXTENSIONS,
    MoleculeExportError,
    MoleculeFormat,
    artwork_bytes,
    export_batch,
    molecule_bytes,
)
from ..overlays import diagnostic_artwork
from ..preprocessing import MAX_IMAGE_BYTES, _classify, preprocess_image
from ..preprocessing.raster import clean_mask, debug_png, decode, threshold_image, trace_raster
from ..preprocessing.svg import parse_svg, preflight, rasterize
from ..projects import (
    MAX_ARCHIVE,
    Project,
    ProjectRecord,
    load_project,
    project_bytes,
    rerank_project,
    save_recovery,
)
from ..rendering import depict
from .jobs import Jobs

API = "/api/v1"
MAX_PROJECTS = 32
MAX_ACTIVE_SECONDS = 300.0


def check_limits(config: Config) -> None:
    """Reject settings that exceed the local application's work limits."""
    generation = config.generation
    effort = resolve_effort(config.optimization)
    if generation.max_heavy_atoms > 1000 or generation.num_candidates > 100:
        raise ValueError("The local app accepts up to 1,000 heavy atoms and 100 candidates.")
    if effort.evaluations > 5000 or effort.coordinate_evaluations > 1000:
        raise ValueError("The local app accepts up to 5,000 trials and 1,000 coordinate trials.")
    if (
        config.optimization.time_limit is not None
        and config.optimization.time_limit > MAX_ACTIVE_SECONDS
    ):
        raise ValueError("The local generation timeout can be at most 300 seconds.")


CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; worker-src 'self' blob:; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


@dataclass
class Workspace:
    id: str
    title: str
    source: bytes = b""
    saved: Project | None = None
    preview_config: Config | None = None


async def read_body(request: Request, maximum: int) -> bytes:
    """Read only a bounded request stream, even without Content-Length."""
    blocks = bytearray()
    async for block in request.stream():
        if len(blocks) + len(block) > maximum:
            raise HTTPException(status_code=413, detail="The upload exceeds its size limit.")
        blocks.extend(block)
    return bytes(blocks)


def create_app(
    *, port: int, assets: Path | None = None, data_directory: Path | None = None
) -> FastAPI:
    """Construct a single local application with its own process credentials and state."""
    origin = f"http://127.0.0.1:{port}"
    host = f"127.0.0.1:{port}"
    token = secrets.token_urlsafe(32)
    static = assets if assets is not None else Path(__file__).parent / "static"
    index = static / "index.html"
    root_data = data_directory if data_directory is not None else user_data_path("DUBLBond")
    work: dict[str, Workspace] = {}
    jobs = Jobs()
    cache = PreparationCache(capacity=6)
    library = LocalLibrary(root_data / "library")

    @asynccontextmanager
    async def lifetime(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            jobs.close()

    app = FastAPI(
        title="DUBLBond Local", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifetime
    )

    @app.middleware("http")
    async def session(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response: Response
        if request.headers.getlist("host") != [host]:
            response = JSONResponse(
                {"code": "host", "message": "Invalid local host."}, status_code=400
            )
        elif (
            request.url.path.startswith(API + "/")
            and request.url.path != API + "/health"
            and not hmac.compare_digest(
                request.headers.get("x-dublbond-session", "").encode("utf-8"), token.encode("ascii")
            )
        ):
            response = JSONResponse(
                {"code": "session", "message": "Reload the local app to restore the session."},
                status_code=403,
            )
        elif request.method not in {"GET", "HEAD"} and request.headers.getlist("origin") != [
            origin
        ]:
            response = JSONResponse(
                {"code": "origin", "message": "Unexpected request origin."}, status_code=403
            )
        else:
            response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ValueError)
    async def invalid(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"code": "invalid_input", "message": str(exc)}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {
                "code": "invalid_input",
                "message": "Check the request parameters.",
                "details": [
                    {"field": list(error["loc"]), "message": error["msg"]} for error in exc.errors()
                ],
            },
            status_code=422,
        )

    @app.exception_handler(HTTPException)
    async def rejected(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            {"code": "request", "message": str(exc.detail)}, status_code=exc.status_code
        )

    if (static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/", response_class=HTMLResponse)
    async def index_page() -> str:
        if not index.is_file():
            raise HTTPException(503, "The bundled GUI assets are unavailable.")
        html = index.read_text(encoding="utf-8")
        return html.replace("__DUBLBOND_SESSION__", token)

    @app.get(API + "/health")
    async def health() -> dict[str, bool]:
        return {"ready": index.is_file()}

    def workspace(identifier: str) -> Workspace:
        item = work.get(identifier)
        if item is None:
            raise HTTPException(404, "Unknown project.")
        return item

    def publish() -> None:
        jobs.drain()
        for job in jobs.jobs.values():
            if job.published or job.project is None:
                continue
            item = workspace(job.workspace_id)
            run = job.project.record.runs[-1]
            record = (
                item.saved.record
                if item.saved
                else ProjectRecord(
                    id=item.id,
                    title=item.title,
                    source_format=run.document.image.format,
                    rendering=run.config.rendering,
                )
            )
            item.saved = Project(
                record.model_copy(update={"runs": (*record.runs, run)}), item.source
            )
            job.published = True
            try:
                save_recovery(item.saved, root_data / "recovery")
            except OSError:
                job.diagnostics.append(
                    {
                        "code": "recovery",
                        "message": "The automatic recovery snapshot could not be stored.",
                    }
                )

    def summarize(item: Workspace) -> dict[str, object]:
        return {
            "id": item.id,
            "title": item.title,
            "has_source": bool(item.source),
            "runs": [
                {
                    "id": run.id,
                    "count": len(run.candidates),
                    "seed": str(run.config.generation.random_seed),
                }
                for run in item.saved.record.runs
            ]
            if item.saved
            else [],
            "favorites": item.saved.record.favorites if item.saved else (),
            "rendering": item.saved.record.rendering.model_dump(mode="json")
            if item.saved
            else None,
            "config_json": item.saved.record.runs[-1].config.model_dump_json(indent=2)
            if item.saved
            else None,
        }

    def check_open_limit() -> None:
        if len(work) >= MAX_PROJECTS:
            raise HTTPException(409, "The local workspace has reached its open project limit.")

    @app.get(API + "/projects")
    async def recent_projects() -> list[dict[str, object]]:
        publish()
        return [summarize(item) for item in reversed(tuple(work.values())) if item.source]

    @app.post(API + "/projects")
    async def create_project(request: Request) -> dict[str, object]:
        check_open_limit()
        details = json.loads(await read_body(request, 64 * 1024) or b"{}")
        if not isinstance(details, dict) or not isinstance(details.get("title", "Drawing"), str):
            raise ValueError("Expected a project title.")
        check_open_limit()
        item = Workspace(uuid4().hex, details.get("title", "Drawing").strip()[:160] or "Drawing")
        work[item.id] = item
        return summarize(item)

    @app.post(API + "/projects/import")
    async def import_project(request: Request) -> dict[str, object]:
        check_open_limit()
        saved = load_project(await read_body(request, min(MAX_ARCHIVE, 160 * 1024**2)))
        check_open_limit()
        item = Workspace(uuid4().hex, saved.record.title, saved.source, saved)
        work[item.id] = item
        return summarize(item)

    @app.get(API + "/projects/{identifier}")
    async def state(identifier: str) -> dict[str, object]:
        publish()
        return summarize(workspace(identifier))

    @app.get(API + "/recovery")
    async def recovery() -> list[str]:
        return [
            path.stem
            for path in sorted((root_data / "recovery").glob("*.dublbond"))
            if re.fullmatch("[a-f0-9]{32}", path.stem)
        ]

    @app.post(API + "/recovery/{snapshot}")
    async def recover(snapshot: str) -> dict[str, object]:
        check_open_limit()
        if not re.fullmatch("[a-f0-9]{32}", snapshot):
            raise HTTPException(404, "Unknown recovery snapshot.")
        path = root_data / "recovery" / f"{snapshot}.dublbond"
        if not path.is_file():
            raise HTTPException(404, "Unknown recovery snapshot.")
        saved = load_project(path)
        item = Workspace(uuid4().hex, saved.record.title, saved.source, saved)
        work[item.id] = item
        return summarize(item)

    @app.post(API + "/projects/{identifier}/source")
    async def put_source(identifier: str, request: Request) -> dict[str, object]:
        item = workspace(identifier)
        content = await read_body(request, MAX_IMAGE_BYTES)
        publish()
        if item.saved or any(
            job.workspace_id == identifier and job.active for job in jobs.jobs.values()
        ):
            raise HTTPException(409, "Open a new project to use another source drawing.")
        document = preprocess_image(content)
        item.source = content
        return {"image": document.image.model_dump(mode="json")}

    @app.post(API + "/projects/{identifier}/preprocess")
    async def prepare(identifier: str, request: Request) -> dict[str, object]:
        item = workspace(identifier)
        if not item.source:
            raise HTTPException(409, "Upload a source drawing first.")
        config = Config.model_validate_json(await read_body(request, 64 * 1024) or b"{}")
        document, graph = cache.prepare(item.source, config)
        item.preview_config = config
        return {
            "document": document.model_dump(mode="json"),
            "graph": graph.model_dump(mode="json"),
        }

    @app.get(API + "/projects/{identifier}/previews/{kind}")
    def preview(identifier: str, kind: Literal["source", "mask", "skeleton"]) -> Response:
        item = workspace(identifier)
        if not item.source:
            raise HTTPException(409, "Upload a source drawing first.")
        source = item.source
        source_format = _classify(source)
        if source_format == "svg":
            sanitized, _, has_text = preflight(source)
            if has_text:
                raise ValueError("Convert SVG text to paths for raster previews.")
            _, width, height = parse_svg(sanitized)
            source = rasterize(sanitized, width, height)
            source_format = "png"
        gray = decode(source, source_format.upper())
        if kind == "source":
            return Response(debug_png(gray), media_type="image/png")
        options = item.preview_config or Config()
        settings = options.preprocessing
        mask, _ = clean_mask(gray, threshold_image(gray, settings), settings)
        if kind == "mask":
            return Response(debug_png(mask), media_type="image/png")
        _, skeleton, _ = trace_raster(mask, settings)
        if skeleton is None:
            raise ValueError("Skeleton preview requires centerline tracing.")
        return Response(debug_png(skeleton), media_type="image/png")

    @app.post(API + "/projects/{identifier}/generate")
    async def start(identifier: str, request: Request) -> dict[str, object]:
        item = workspace(identifier)
        if not item.source:
            raise HTTPException(409, "Upload a source drawing first.")
        config = Config.model_validate_json(await read_body(request, 64 * 1024) or b"{}")
        check_limits(config)
        publish()
        palette = None
        if config.generation.palette not in PALETTES:
            saved = library.get("palettes", config.generation.palette)
            if isinstance(saved, Palette):
                palette = saved
        fragments = tuple(
            fragment
            for fragment in library.list("fragments").values()
            if isinstance(fragment, FragmentTemplate)
            and fragment.id not in {record.template.id for record in builtin_fragments()}
            and palette is not None
            and palette.allowed_fragments is not None
            and fragment.id in palette.allowed_fragments
        )
        try:
            job = jobs.start(identifier, item.source, config, palette=palette, fragments=fragments)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return job.response()

    @app.get(API + "/jobs/{identifier}")
    async def job_status(identifier: str) -> dict[str, object]:
        publish()
        job = jobs.jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Unknown job.")
        return job.response()

    @app.post(API + "/jobs/{identifier}/cancel")
    async def cancel(identifier: str) -> dict[str, object]:
        publish()
        job = jobs.jobs.get(identifier)
        if job is None:
            raise HTTPException(404, "Unknown job.")
        jobs.cancel(job)
        return job.response()

    @app.get(API + "/projects/{identifier}/candidates")
    async def list_candidates(identifier: str, run: str | None = None) -> dict[str, object]:
        publish()
        item = workspace(identifier)
        if not item.saved:
            return {"run": None, "candidates": []}
        selected = next(
            (value for value in reversed(item.saved.record.runs) if run is None or value.id == run),
            None,
        )
        if selected is None:
            raise HTTPException(404, "Unknown project run.")
        return {
            "run": selected.id,
            "candidates": [
                {
                    "id": candidate.id,
                    "mode": candidate.mode,
                    "fragment_ids": candidate.fragments,
                    "validation": candidate.report.model_dump(mode="json"),
                    "score": candidate.score.model_dump(mode="json") if candidate.score else None,
                }
                for candidate in selected.candidates
            ],
        }

    def candidate(identifier: str, run: str, cid: str) -> Outline:
        item = workspace(identifier)
        if item.saved:
            for record in item.saved.record.runs:
                if record.id == run:
                    match = next((saved for saved in record.candidates if saved.id == cid), None)
                    if match is not None:
                        return match.restore(record.geometry, record.palette, record.config)
        raise HTTPException(404, "Unknown candidate in this project run.")

    @app.post(API + "/projects/{identifier}/rerank")
    async def rerank(
        identifier: str, request: Request, run: str | None = None
    ) -> dict[str, object]:
        item = workspace(identifier)
        if item.saved is None:
            raise HTTPException(409, "There is no saved run to rerank.")
        config = Config.model_validate_json(await read_body(request, 64 * 1024))
        item.saved = rerank_project(item.saved, config.optimization, run_id=run)
        save_recovery(item.saved, root_data / "recovery")
        return summarize(item)

    @app.post(API + "/projects/{identifier}/favorite")
    async def favorite(
        identifier: str, run: str, cid: str, enabled: bool = True
    ) -> dict[str, object]:
        item = workspace(identifier)
        if item.saved is None:
            raise HTTPException(409, "There is no saved run.")
        item.saved = item.saved.with_favorite(run, cid, enabled)
        save_recovery(item.saved, root_data / "recovery")
        return summarize(item)

    @app.post(API + "/projects/{identifier}/runs/{run}/candidates/{cid}/render")
    async def render(identifier: str, run: str, cid: str, request: Request) -> dict[str, object]:
        item = candidate(identifier, run, cid)
        settings = RenderingSettings.model_validate_json(
            await read_body(request, 64 * 1024) or b"{}"
        )
        art = depict(item, settings, interactive=True)
        rdkit_molecule = item.molecule.as_rdkit()
        return {
            "svg": art.svg,
            "atoms": art.atoms,
            "bonds": art.bonds,
            "graph": item.molecule.graph.model_dump(mode="json"),
            "atom_properties": [
                {
                    "id": identifier,
                    "index": index,
                    "hydrogens": atom.GetTotalNumHs(includeNeighbors=True),
                    "valence": atom.GetTotalValence(),
                    "hybridization": str(atom.GetHybridization()),
                }
                for identifier, index in item.molecule.atom_indices.items()
                for atom in (rdkit_molecule.GetAtomWithIdx(index),)
            ],
            "source_nodes": dict(item.node_atoms),
            "source_edges": {identifier: trace for identifier, trace in item.edge_traces.items()},
            "diagnostics": [value.model_dump(mode="json") for value in art.diagnostics],
        }

    @app.get(API + "/projects/{identifier}/runs/{run}/candidates/{cid}/diagnostic")
    async def diagnostic(
        identifier: str, run: str, cid: str, kind: Literal["overlay", "error-map"]
    ) -> Response:
        return Response(
            diagnostic_artwork(candidate(identifier, run, cid), kind), media_type="image/png"
        )

    @app.post(API + "/projects/{identifier}/runs/{run}/candidates/{cid}/export")
    async def export(
        identifier: str,
        run: str,
        cid: str,
        request: Request,
        format: Literal["svg", "png", "mol", "sdf", "smiles", "cxsmiles", "json"],
    ) -> Response:
        item = candidate(identifier, run, cid)
        options = Config.model_validate_json(await read_body(request, 64 * 1024) or b"{}")
        if format in {"svg", "png"}:
            payload = artwork_bytes(
                item,
                format,
                settings=options.rendering,
                dpi=options.export.dpi,
                dimensions=options.export.dimensions(),
            )
        else:
            try:
                payload = molecule_bytes(
                    item,
                    cast(MoleculeFormat, format),
                    layout=options.rendering.layout,
                    molfile_version=options.export.molfile_version,
                    explicit_hydrogens=options.export.explicit_hydrogens,
                    include_metadata=options.export.include_metadata,
                )
            except MoleculeExportError:
                if options.rendering.layout == "conventional" or format not in {
                    "mol",
                    "sdf",
                    "cxsmiles",
                }:
                    raise
                payload = molecule_bytes(
                    item,
                    format,
                    layout="conventional",
                    explicit_hydrogens=options.export.explicit_hydrogens,
                    include_metadata=options.export.include_metadata,
                )
                return Response(
                    payload,
                    media_type="application/octet-stream",
                    headers={
                        "Content-Disposition": f'attachment; filename="molecule.conventional.{EXTENSIONS[format]}"'
                    },
                )
        return Response(
            payload,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="molecule.{EXTENSIONS[format]}"'
            },
        )

    @app.post(API + "/projects/{identifier}/runs/{run}/export")
    async def export_run(
        identifier: str,
        run: str,
        request: Request,
        cid: Annotated[list[str] | None, Query()] = None,
    ) -> Response:
        options = Config.model_validate_json(await read_body(request, 64 * 1024) or b"{}")
        item = workspace(identifier)
        if item.saved is None:
            raise HTTPException(404, "Unknown project run.")
        selected = next((entry for entry in item.saved.record.runs if entry.id == run), None)
        if selected is None:
            raise HTTPException(404, "Unknown project run.")
        identifiers = {entry.id for entry in selected.candidates}
        requested = set(cid) if cid is not None else identifiers
        if not requested or not requested.issubset(identifiers):
            raise ValueError("Choose one or more candidates in this run.")
        if len(requested) > 100:
            raise ValueError("The local app exports up to 100 candidates at once.")
        if "png" in options.export.formats:
            width, height = options.export.dimensions()
            if width * height * len(requested) > 150_000_000:
                raise ValueError("Reduce the PNG canvas or export fewer candidates at once.")
        outlines = tuple(
            entry.restore(selected.geometry, selected.palette, selected.config)
            for entry in selected.candidates
            if entry.id in requested
        )
        archive = io.BytesIO()
        with TemporaryDirectory(prefix="dublbond-export-") as directory:
            target = Path(directory)
            export_batch(
                outlines,
                target,
                options.export.formats,
                rendering=options.rendering,
                export=options.export,
            )
            with ZipFile(archive, mode="w", compression=ZIP_DEFLATED) as output:
                for path in sorted(target.iterdir()):
                    output.write(path, path.name)
        return Response(
            archive.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="dublbond-candidates.zip"'},
        )

    @app.patch(API + "/projects/{identifier}/rendering")
    async def save_rendering(identifier: str, request: Request) -> dict[str, object]:
        settings = RenderingSettings.model_validate_json(await read_body(request, 64 * 1024))
        item = workspace(identifier)
        if item.saved is None:
            raise HTTPException(409, "There is no saved run.")
        item.saved = Project(
            item.saved.record.model_copy(update={"rendering": settings}), item.saved.source
        )
        save_recovery(item.saved, root_data / "recovery")
        return summarize(item)

    @app.get(API + "/projects/{identifier}/export")
    async def download(identifier: str) -> Response:
        publish()
        saved = workspace(identifier).saved
        if not saved:
            raise HTTPException(409, "Generate or import a project before saving it.")
        return Response(
            project_bytes(saved),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="drawing.dublbond"'},
        )

    @app.get(API + "/{kind}")
    async def list_library(kind: Literal["fragments", "palettes"]) -> list[dict[str, object]]:
        return [item.model_dump(mode="json") for item in library.list(kind).values()]

    @app.post(API + "/{kind}/validate")
    async def validate_library(
        kind: Literal["fragments", "palettes"], request: Request
    ) -> dict[str, object]:
        item = library.parse(kind, await read_body(request, 128 * 1024))
        return {"valid": True, "id": item.id}

    @app.post(API + "/{kind}")
    async def put_library(
        kind: Literal["fragments", "palettes"], request: Request, overwrite: bool = False
    ) -> dict[str, object]:
        item = library.parse(kind, await read_body(request, 128 * 1024))
        try:
            library.put(kind, item, overwrite=overwrite)
        except FileExistsError as exc:
            raise HTTPException(409, "A library item already uses this ID.") from exc
        return item.model_dump(mode="json")

    @app.delete(API + "/{kind}/{identifier}")
    async def delete_library(
        kind: Literal["fragments", "palettes"], identifier: str
    ) -> dict[str, bool]:
        library.delete(kind, identifier)
        return {"deleted": True}

    @app.post(API + "/editor/template")
    async def editor_template(request: Request) -> dict[str, object]:
        details = json.loads(await read_body(request, 128 * 1024))
        if not isinstance(details, dict) or any(
            not isinstance(details.get(key), str) for key in ("molfile", "id", "name")
        ):
            raise ValueError("Expected a molfile, fragment ID, and fragment name.")
        mol = Chem.MolFromMolBlock(details["molfile"], removeHs=False)
        if mol is None or mol.GetNumAtoms() > 128:
            raise ValueError("Expected a small, valid editor structure.")
        maps = details.get("maps", [])
        if (
            not isinstance(maps, list)
            or not 1 <= len(maps) <= 6
            or any(type(value) is not int for value in maps)
            or len(set(maps)) != len(maps)
        ):
            raise ValueError("Choose one to six distinct attachment atoms.")
        mapped = {
            atom.GetAtomMapNum(): atom.GetIdx() for atom in mol.GetAtoms() if atom.GetAtomMapNum()
        }
        if any(value not in mapped for value in maps):
            raise ValueError("The selected atom maps did not survive editor export.")
        draft = Chem.RWMol(mol)
        for atom in draft.GetAtoms():
            atom.SetAtomMapNum(0)
        drawing = mol.GetConformer()
        coordinates = [
            (point.x, point.y)
            for point in (drawing.GetAtomPosition(i) for i in range(mol.GetNumAtoms()))
        ]
        ports: list[Port] = []
        for index, atom_map in enumerate(maps, start=1):
            dummy = Chem.Atom(0)
            dummy.SetAtomMapNum(index)
            anchor = mapped[atom_map]
            draft.AddBond(anchor, draft.AddAtom(dummy), Chem.BondType.SINGLE)
            x, y = coordinates[anchor]
            neighbors = [
                coordinates[atom.GetIdx()] for atom in mol.GetAtomWithIdx(anchor).GetNeighbors()
            ]
            dx, dy = (sum(x - px for px, _ in neighbors), sum(y - py for _, py in neighbors))
            length = hypot(dx, dy)
            direction = (dx / length, dy / length) if length > 1e-6 else (1.0, 0.0)
            coordinates.append((x + direction[0], y + direction[1]))
            ports.append(Port(id=f"p{index}", map_number=index, direction=direction))
        Chem.SanitizeMol(draft)
        mapped_smiles = Chem.MolToSmiles(draft, isomericSmiles=True)
        atom_order = json.loads(draft.GetProp("_smilesAtomOutputOrder"))
        template = FragmentTemplate(
            id=details["id"],
            name=details["name"],
            mapped_smiles=mapped_smiles,
            ports=tuple(ports),
            coordinates=tuple(coordinates[i] for i in atom_order),
            roles=("terminal",)
            if len(maps) == 1
            else ("linker",)
            if len(maps) == 2
            else ("junction",),
        )
        compile_fragment(template)
        return template.model_dump(mode="json")

    return app
