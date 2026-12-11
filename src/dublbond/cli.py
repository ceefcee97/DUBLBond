"""Command-line entry point for the working DUBLBond baseline."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from . import __version__
from .api import GenerationResult, generate
from .config import Config, load_config
from .models import Diagnostic
from .output import MoleculeExportError, artwork_bytes, molecule_bytes

app = typer.Typer(help="Convert line art to validated molecular artwork.", no_args_is_help=True)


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
        if format in {"svg", "png"}:
            outputs[f"{name}.{format}"] = artwork_bytes(
                candidate, format, layout=settings.rendering.layout, dpi=settings.export.dpi
            )
        elif format in {"mol", "smiles", "json"}:
            suffix = "smi" if format == "smiles" else format
            try:
                outputs[f"{name}.{suffix}"] = molecule_bytes(
                    candidate,
                    format,
                    layout=settings.rendering.layout,
                    molfile_version=settings.export.molfile_version,
                )
            except MoleculeExportError as exc:
                if format != "mol" or settings.rendering.layout != "artistic":
                    raise
                filename = f"{name}.conventional.mol"
                outputs[filename] = molecule_bytes(candidate, "mol", layout="conventional")
                diagnostics.append(
                    Diagnostic(
                        code="artistic_mol_unavailable",
                        message=f"{exc} Saved the verified conventional MOL as {filename}.",
                    )
                )
        else:
            raise ValueError(f"Output format {format} requires a later export milestone.")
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


@app.command("generate")
def generate_command(
    image: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("results"),
    config_path: Annotated[
        Path | None, typer.Option("--config", exists=True, dir_okay=False)
    ] = None,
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
) -> None:
    """Generate a valid direct molecule and write its requested export formats."""
    try:
        config = load_config(config_path.read_text(encoding="utf-8")) if config_path else Config()
        values = config.model_dump()
        overrides = {
            "mode": mode,
            "palette": palette.replace("-", "_") if palette else None,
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
        if (
            config.rendering.atom_display != "skeletal"
            or config.rendering.aromatic_style != "kekule"
        ):
            raise ValueError(
                "The direct baseline supports skeletal rendering with Kekulé notation."
            )
        if set(config.export.formats) - {"svg", "png", "mol", "smiles", "json"}:
            raise ValueError("The baseline supports SVG, PNG, MOL, SMILES, and JSON output.")
        if config.export.explicit_hydrogens:
            raise ValueError("Explicit-hydrogen export requires the full export milestone.")
    except (ValueError, OSError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc

    try:
        if config.debug:
            output.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".dublbond-debug-", dir=output.parent) as directory:
                temporary = Path(directory)
                result = generate(image, config=config, debug_directory=temporary)
                payloads, export_diagnostics = _payloads(result, image.stem)
                payloads.update(
                    (f"{image.stem}-debug/{path.name}", path.read_bytes())
                    for path in temporary.iterdir()
                    if path.is_file()
                )
                _save_new(output, payloads)
        else:
            result = generate(image, config=config)
            payloads, export_diagnostics = _payloads(result, image.stem)
            _save_new(output, payloads)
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
    if result.status == "partial":
        raise typer.Exit(3)
    if candidate is None:
        raise typer.Exit(1)
