"""CLI stage commands for projects, validation, batch jobs, and local inspection."""

import importlib.util
import json
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from . import __version__
from .api import generate
from .chemical_input import chemical_input
from .chemistry import MoleculePolicy
from .config import Config, load_config
from .geometry_debug import write_geometry_debug
from .graph_builder import build_geometry_graph
from .local_library import LibraryKind, LocalLibrary
from .output import export_artwork, export_batch
from .preprocessing import preprocess_image
from .preprocessing.models import GeometryDocument
from .projects import Project, RunRecord, atomic_write, load_project, rerank_project, save_project

stages = typer.Typer()
fragments_cli = typer.Typer(help="Manage reusable local fragment definitions.")
palettes_cli = typer.Typer(help="Manage reusable local palette definitions.")
presets_cli = typer.Typer(help="Manage reusable local configuration presets.")


def _fail(error: ValueError | OSError, code: int = 1) -> NoReturn:
    typer.echo(str(error), err=True)
    raise typer.Exit(code) from error


def _config(path: Path | None) -> Config:
    return load_config(path.read_text(encoding="utf-8")) if path is not None else Config()


def _json(value: object) -> None:
    typer.echo(json.dumps(value, ensure_ascii=True))


def _run(project: Project, identifier: str | None) -> RunRecord:
    found = next(
        (
            item
            for item in reversed(project.record.runs)
            if identifier is None or item.id == identifier
        ),
        None,
    )
    if found is None:
        raise ValueError("The project has no matching saved run.")
    return found


@stages.command("doctor")
def doctor() -> None:
    """Report the local core and optional GUI dependencies without network access."""
    _json(
        {
            "version": __version__,
            "rdkit": version("rdkit"),
            "resvg_py": version("resvg-py"),
            "gui_extra": importlib.util.find_spec("fastapi") is not None,
            "gui_assets": (Path(__file__).parent / "gui" / "static" / "index.html").is_file(),
        }
    )


@stages.command("preprocess")
def preprocess_command(
    image: Path,
    output: Annotated[Path | None, typer.Option("--output")] = None,
    config: Annotated[Path | None, typer.Option("--config")] = None,
    debug: bool = False,
) -> None:
    """Trace an image and return the normalized path document."""
    try:
        document = preprocess_image(
            image, _config(config).preprocessing, debug_directory=output if debug else None
        )
        if output is not None and not debug:
            atomic_write(output, document.model_dump_json(indent=2).encode("utf-8"))
        typer.echo(document.model_dump_json())
    except (ValueError, OSError) as exc:
        _fail(exc)


@stages.command("graph")
def graph_command(
    source: Path,
    output: Annotated[Path | None, typer.Option("--output")] = None,
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Build the source graph from an image or a saved path document."""
    try:
        options = _config(config)
        document = (
            GeometryDocument.model_validate_json(source.read_bytes())
            if source.suffix.lower() == ".json"
            else preprocess_image(source, options.preprocessing)
        )
        graph = build_geometry_graph(document, options.geometry)
        if output is not None:
            write_geometry_debug(graph, output)
        typer.echo(graph.model_dump_json())
    except (ValueError, OSError) as exc:
        _fail(exc)


@stages.command("validate")
def validate_command(
    source: Path,
    fragment: Annotated[bool, typer.Option("--fragment")] = False,
    allow_radicals: bool = False,
    any_charge: bool = False,
) -> None:
    """Validate a local molecular structure or a saved fragment definition."""
    try:
        if fragment:
            item = LocalLibrary.parse("fragments", source.read_bytes())
            _json({"valid": True, "id": item.id})
        else:
            policy = MoleculePolicy(
                allow_radicals=allow_radicals, net_charge=None if any_charge else 0
            )
            molecules = chemical_input(source, policy=policy)
            _json(
                {
                    "valid": True,
                    "molecules": [
                        item.molecule.report.model_dump(mode="json") for item in molecules
                    ],
                }
            )
    except (ValueError, OSError) as exc:
        _fail(exc)


@stages.command("render")
def render_command(
    source: Path,
    output: Annotated[Path, typer.Option("--output")],
    config: Annotated[Path | None, typer.Option("--config")] = None,
    candidate: Annotated[str | None, typer.Option("--candidate")] = None,
) -> None:
    """Render a chemical file or a candidate from the latest project run."""
    try:
        settings = _config(config)
        if source.suffix.lower() == ".dublbond":
            project = load_project(source)
            run = _run(project, None)
            selected = next(
                (item for item in run.candidates if candidate is None or item.id == candidate), None
            )
            if selected is None:
                raise ValueError("No matching candidate in the project.")
            molecule = selected.restore(run.geometry, run.palette, run.config)
            rendering = settings.rendering if config else project.record.rendering
        else:
            (molecule, *_) = chemical_input(source)
            rendering = settings.rendering
        export_artwork(molecule, output, settings=rendering, export=settings.export)
        typer.echo(str(output))
    except (ValueError, OSError) as exc:
        _fail(exc)


@stages.command("export")
def export_command(
    source: Path,
    output: Annotated[Path, typer.Option("--output")],
    config: Annotated[Path | None, typer.Option("--config")] = None,
    formats: Annotated[str | None, typer.Option("--formats")] = None,
    run_id: Annotated[str | None, typer.Option("--run")] = None,
) -> None:
    """Export all candidates in a selected saved run."""
    try:
        project = load_project(source)
        run = _run(project, run_id)
        options = _config(config) if config else run.config
        if formats:
            options = Config.model_validate(
                {
                    **options.model_dump(),
                    "export": {**options.export.model_dump(), "formats": tuple(formats.split(","))},
                }
            )
        rendered = options.rendering if config else project.record.rendering
        report = export_batch(
            tuple(item.restore(run.geometry, run.palette, run.config) for item in run.candidates),
            output,
            options.export.formats,
            rendering=rendered,
            export=options.export,
        )
        _json(report)
        if any(not item["success"] for item in report["items"]):
            raise typer.Exit(3)
    except (ValueError, OSError) as exc:
        _fail(exc)


@stages.command("rerank")
def rerank_command(
    source: Path,
    output: Annotated[Path, typer.Option("--output")],
    config: Annotated[Path, typer.Option("--config")],
    run_id: Annotated[str | None, typer.Option("--run")] = None,
) -> None:
    """Rerank a saved pool with new weights and retain the previous run."""
    try:
        project = load_project(source)
        saved = rerank_project(
            project, _config(config).optimization, run_id=_run(project, run_id).id
        )
        save_project(saved, output)
        _json({"output": str(output), "runs": len(saved.record.runs)})
    except (ValueError, OSError) as exc:
        _fail(exc)


@stages.command("batch")
def batch_command(
    source: Path,
    output: Annotated[Path, typer.Option("--output")],
    config: Annotated[Path | None, typer.Option("--config")] = None,
) -> None:
    """Convert a directory of images and continue through individual failures."""
    try:
        settings = _config(config)
        inputs = sorted(
            path
            for path in source.iterdir()
            if path.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg"}
        )
        if not inputs:
            raise ValueError("No supported input image files were found.")
        records: list[dict[str, object]] = []
        for path in inputs:
            try:
                result = generate(path, config=settings)
                if result.best_candidate is None:
                    raise ValueError(
                        "; ".join(item.message for item in result.diagnostics)
                        or "No valid candidate."
                    )
                report = export_batch(
                    result.candidates,
                    output / f"{path.stem}-{path.suffix[1:]}",
                    settings.export.formats,
                    rendering=settings.rendering,
                    export=settings.export,
                )
                count = sum(item["success"] for item in report["items"])
                records.append(
                    {
                        "input": path.name,
                        "success": count > 0,
                        "files": count,
                        "partial": count < len(report["items"]) or result.status == "partial",
                    }
                )
            except (ValueError, OSError) as exc:
                records.append({"input": path.name, "success": False, "error": str(exc)})
        success = sum(bool(item["success"]) for item in records)
        _json({"inputs": len(inputs), "succeeded": success, "items": records})
        if not success:
            raise typer.Exit(1)
        if success < len(inputs) or any(item.get("partial") for item in records):
            raise typer.Exit(3)
    except (ValueError, OSError) as exc:
        _fail(exc)


def _library_commands(cli: typer.Typer, kind: LibraryKind) -> None:
    @cli.command("list")
    def list_items(directory: Annotated[Path | None, typer.Option("--library")] = None) -> None:
        try:
            _json(list(LocalLibrary(directory).list(kind)))
        except (ValueError, OSError) as exc:
            _fail(exc)

    @cli.command("validate")
    def validate_item(source: Path) -> None:
        try:
            item = LocalLibrary.parse(kind, source.read_bytes())
            _json({"valid": True, "id": item.id})
        except (ValueError, OSError) as exc:
            _fail(exc)

    @cli.command("import")
    def import_item(
        source: Path,
        directory: Annotated[Path | None, typer.Option("--library")] = None,
        overwrite: bool = False,
    ) -> None:
        try:
            store = LocalLibrary(directory)
            item = store.parse(kind, source.read_bytes())
            typer.echo(str(store.put(kind, item, overwrite=overwrite)))
        except (ValueError, OSError) as exc:
            _fail(exc)

    @cli.command("export")
    def export_item(
        identifier: str,
        output: Path,
        directory: Annotated[Path | None, typer.Option("--library")] = None,
    ) -> None:
        try:
            item = LocalLibrary(directory).get(kind, identifier)
            atomic_write(output, item.model_dump_json(indent=2).encode("utf-8"))
            typer.echo(str(output))
        except (ValueError, OSError) as exc:
            _fail(exc)

    @cli.command("delete")
    def delete_item(
        identifier: str, directory: Annotated[Path | None, typer.Option("--library")] = None
    ) -> None:
        try:
            LocalLibrary(directory).delete(kind, identifier)
        except (ValueError, OSError) as exc:
            _fail(exc)


_library_commands(fragments_cli, "fragments")
_library_commands(palettes_cli, "palettes")
_library_commands(presets_cli, "presets")
