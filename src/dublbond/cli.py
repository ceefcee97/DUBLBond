"""Command-line entry point for the working DUBLBond baseline."""

import json
import signal
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, current_thread, main_thread
from typing import Annotated, cast

import typer

from . import __version__
from .api import GenerationResult, generate
from .cli_stages import fragments_cli, palettes_cli, presets_cli, stages
from .config import Config, load_config
from .fragments import FragmentTemplate
from .libraries import PALETTES, Palette, builtin_fragments
from .local_library import LocalLibrary, Preset
from .models import Diagnostic
from .output import EXTENSIONS, MoleculeExportError, MoleculeFormat, artwork_bytes, molecule_bytes
from .projects import new_project, save_project

app = typer.Typer(help="Convert line art to validated molecular artwork.", no_args_is_help=True)
app.add_typer(stages)
app.add_typer(fragments_cli, name="fragments")
app.add_typer(palettes_cli, name="palettes")
app.add_typer(presets_cli, name="presets")


@app.command("version")
def version_command() -> None:
    """Print the installed version."""
    typer.echo(__version__)


def _payloads(
    result: GenerationResult, name: str
) -> tuple[dict[str, bytes], tuple[Diagnostic, ...]]:
    candidate = result.best_candidate
    if candidate is None:
        return {}, ()
    settings = result.config
    outputs = {}
    diagnostics = []
    for format in settings.export.formats:
        suffix = EXTENSIONS[format]
        if format in {"svg", "png"}:
            outputs[f"{name}.{suffix}"] = artwork_bytes(
                candidate,
                format,
                settings=settings.rendering,
                dpi=settings.export.dpi,
                dimensions=settings.export.dimensions(),
            )
        else:
            try:
                outputs[f"{name}.{suffix}"] = molecule_bytes(
                    candidate,
                    cast(MoleculeFormat, format),
                    layout=settings.rendering.layout,
                    molfile_version=settings.export.molfile_version,
                    explicit_hydrogens=settings.export.explicit_hydrogens,
                    include_metadata=settings.export.include_metadata,
                )
            except MoleculeExportError as exc:
                if (
                    format not in {"mol", "sdf", "cxsmiles"}
                    or settings.rendering.layout != "artistic"
                ):
                    raise
                filename = f"{name}.conventional.{suffix}"
                outputs[filename] = molecule_bytes(
                    candidate,
                    format,
                    layout="conventional",
                    explicit_hydrogens=settings.export.explicit_hydrogens,
                    include_metadata=settings.export.include_metadata,
                )
                diagnostics.append(
                    Diagnostic(
                        code="artistic_structure_unavailable",
                        message=f"{exc} Saved the verified conventional structure as {filename}.",
                    )
                )
    return outputs, tuple(diagnostics)


def _save_new(output: Path, payloads: dict[str, bytes]) -> None:
    targets = [output / name for name in payloads]
    if any(target.exists() for target in targets):
        raise FileExistsError("An output file already exists. Choose a new output directory.")
    created: list[Path] = []
    try:
        for target, data in zip(targets, payloads.values(), strict=True):
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                created.append(target)
                stream.write(data)
    except OSError:
        for target in created:
            target.unlink(missing_ok=True)
        raise


@contextmanager
def _interruptible() -> Iterator[Event]:
    cancelled = Event()
    if current_thread() is not main_thread():
        yield cancelled
        return
    original = signal.getsignal(signal.SIGINT)

    def interrupt(_signum: int, _frame: object) -> None:
        if cancelled.is_set():
            raise KeyboardInterrupt
        cancelled.set()

    signal.signal(signal.SIGINT, interrupt)
    try:
        yield cancelled
    finally:
        signal.signal(signal.SIGINT, original)


def _library_inputs(
    options: Config, directory: Path | None, requested: list[str]
) -> tuple[Palette | None, tuple[FragmentTemplate, ...]]:
    library = LocalLibrary(directory)
    chosen_palette = None
    identifiers = set(requested)
    if options.generation.palette not in PALETTES:
        item = library.get("palettes", options.generation.palette)
        if not isinstance(item, Palette):
            raise ValueError("Expected a local palette.")
        chosen_palette = item
        identifiers.update(item.allowed_fragments or ())
    custom = []
    if identifiers:
        stock = {item.template.id for item in builtin_fragments()}
        for identifier in sorted(identifiers - stock):
            fragment = library.get("fragments", identifier)
            if not isinstance(fragment, FragmentTemplate):
                raise ValueError("Expected a local fragment.")
            custom.append(fragment)
    return chosen_palette, tuple(custom)


@app.command("generate")
def generate_command(
    image: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("results"),
    config_path: Annotated[
        Path | None, typer.Option("--config", exists=True, dir_okay=False)
    ] = None,
    preset: Annotated[str | None, typer.Option("--preset")] = None,
    mode: Annotated[str | None, typer.Option("--mode")] = None,
    palette: Annotated[str | None, typer.Option("--palette")] = None,
    resolution: Annotated[float | None, typer.Option("--resolution")] = None,
    max_atoms: Annotated[int | None, typer.Option("--max-atoms")] = None,
    candidates: Annotated[int | None, typer.Option("--candidates")] = None,
    effort: Annotated[str | None, typer.Option("--effort")] = None,
    evaluation_budget: Annotated[int | None, typer.Option("--evaluation-budget")] = None,
    seed: Annotated[int | None, typer.Option("--seed")] = None,
    connectivity: Annotated[str | None, typer.Option("--connectivity")] = None,
    formats: Annotated[
        str | None, typer.Option("--formats", help="Comma-separated output formats.")
    ] = None,
    debug: Annotated[bool | None, typer.Option("--debug/--no-debug")] = None,
    json_summary: Annotated[bool, typer.Option("--json")] = False,
    project: Annotated[Path | None, typer.Option("--project")] = None,
    library: Annotated[Path | None, typer.Option("--library")] = None,
    fragments: Annotated[list[str] | None, typer.Option("--fragment")] = None,
) -> None:
    """Generate a valid molecule and write its requested export formats."""
    try:
        if preset is not None:
            if config_path is not None:
                raise ValueError("Choose either --preset or --config.")
            stored = LocalLibrary(library).get("presets", preset)
            if not isinstance(stored, Preset):
                raise ValueError("Expected a local configuration preset.")
            config = stored.config
        else:
            config = (
                load_config(config_path.read_text(encoding="utf-8")) if config_path else Config()
            )
        values = config.model_dump()
        overrides = {
            "mode": mode,
            "palette": palette.replace("-", "_")
            if palette and palette.replace("-", "_") in PALETTES
            else palette,
            "molecular_resolution": resolution,
            "max_heavy_atoms": max_atoms,
            "num_candidates": candidates,
            "random_seed": seed,
            "connectivity": connectivity.replace("-", "_") if connectivity else None,
        }
        values["generation"].update(
            {key: value for key, value in overrides.items() if value is not None}
        )
        if effort is not None:
            values["optimization"]["effort"] = effort
        if evaluation_budget is not None:
            values["optimization"]["evaluation_budget"] = evaluation_budget
        if formats is not None:
            values["export"]["formats"] = tuple(item.strip().lower() for item in formats.split(","))
        if debug is not None:
            values["debug"] = debug
        config = Config.model_validate(values)
        custom_palette, custom_fragments = _library_inputs(config, library, fragments or [])
    except (ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc

    try:
        if config.debug:
            output.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".dublbond-debug-", dir=output.parent) as directory:
                temporary = Path(directory)
                with _interruptible() as cancelled:
                    result = generate(
                        image,
                        config=config,
                        debug_directory=temporary,
                        cancellation=cancelled.is_set,
                        palette=custom_palette,
                        fragments=custom_fragments,
                    )
                payloads, export_diagnostics = _payloads(result, image.stem)
                payloads.update(
                    (f"{image.stem}-debug/{path.name}", path.read_bytes())
                    for path in temporary.iterdir()
                    if path.is_file()
                )
                _save_new(output, payloads)
        else:
            with _interruptible() as cancelled:
                result = generate(
                    image,
                    config=config,
                    cancellation=cancelled.is_set,
                    palette=custom_palette,
                    fragments=custom_fragments,
                )
            payloads, export_diagnostics = _payloads(result, image.stem)
            _save_new(output, payloads)
        if project is not None:
            save_project(new_project(image.read_bytes(), result, title=image.stem), project)
    except (ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc

    candidate = result.best_candidate
    smiles = candidate.molecule.report.canonical_smiles if candidate is not None else None
    if json_summary:
        typer.echo(
            json.dumps(
                {
                    "status": result.status,
                    "smiles": smiles,
                    "requested_count": config.generation.num_candidates,
                    "score": (
                        result.search.candidates[0].score.model_dump(mode="json")
                        if result.search and result.search.candidates
                        else None
                    ),
                    "returned_count": len(result.candidates),
                    "seed": config.generation.random_seed,
                    "search": None
                    if result.search is None
                    else {
                        "evaluations": result.search.discrete_evaluations,
                        "coordinate_evaluations": result.search.coordinate_evaluations,
                        "termination": result.search.termination,
                    },
                    "files": sorted(payloads),
                    "diagnostics": [
                        item.model_dump(mode="json")
                        for item in (*result.diagnostics, *export_diagnostics)
                    ],
                }
            )
        )
    else:
        for item in (*result.diagnostics, *export_diagnostics):
            typer.echo(item.message, err=True)
        if smiles:
            typer.echo(smiles)
    if result.search is not None and result.search.termination == "cancelled":
        raise typer.Exit(130)
    if result.status == "partial":
        raise typer.Exit(3)
    if candidate is None:
        raise typer.Exit(1)


@app.command("gui")
def gui_command(
    port: Annotated[int, typer.Option(min=0, max=65535)] = 0,
    no_browser: Annotated[bool, typer.Option("--no-browser")] = False,
) -> None:
    """Launch the offline graphical application on loopback."""
    try:
        from .gui.launcher import serve
    except ImportError as exc:
        typer.echo("Install the dublbond[gui] extra to start the local application.", err=True)
        raise typer.Exit(1) from exc
    try:
        serve(port=port, open_browser=not no_browser)
    except (ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
