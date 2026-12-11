"""Exercise the working converter and its real artifacts."""

import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from rdkit import Chem
from typer.testing import CliRunner

from dublbond import export_artwork, export_molecule, generate, load_config
from dublbond.cli import app
from dublbond.models import OrderedGraph

SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <path d="M 10 75 L 50 20 L 90 75" stroke="black" fill="none" stroke-width="2"/>
</svg>"""


@pytest.mark.parametrize("format", ["svg", "png", "jpeg"])
def test_convert_supported_sources_and_verify_real_exports(tmp_path: Path, format: str) -> None:
    source = SVG
    if format != "svg":
        raster = Image.new("L", (160, 120), 255)
        ImageDraw.Draw(raster).line((15, 100, 80, 20, 145, 100), fill=0, width=5)
        buffer = io.BytesIO()
        raster.save(buffer, format=format.upper())
        source = buffer.getvalue()
    result = generate(source)
    assert result.status == "completed" and result.document.image.format == format
    assert 1 <= len(result.candidates) <= result.config.generation.num_candidates
    candidate = result.best_candidate
    assert candidate is not None
    graph = candidate.molecule.graph
    assert candidate.molecule.report.valid
    assert candidate.molecule.report.heavy_atoms <= 250
    if len(result.candidates) < result.config.generation.num_candidates:
        assert {item.code for item in result.diagnostics} >= {"candidate_shortfall"}
    assert result.geometry.components == 1
    for suffix in ("svg", "png"):
        export_artwork(candidate, tmp_path / f"art.{suffix}")
    assert "<svg" in (tmp_path / "art.svg").read_text()
    with Image.open(tmp_path / "art.png") as png:
        assert png.size == (640, 640)
        assert png.convert("L").getextrema()[0] < 128

    for suffix in ("mol", "smi", "json"):
        export_molecule(candidate, tmp_path / f"molecule.{suffix}")
    restored = Chem.MolFromMolFile(str(tmp_path / "molecule.mol"))
    canonical = (tmp_path / "molecule.smi").read_text().strip()
    assert restored is not None and Chem.MolToSmiles(restored) == canonical
    payload = json.loads((tmp_path / "molecule.json").read_text())
    assert OrderedGraph.model_validate_json(json.dumps(payload["molecule"])) == graph
    alternate = export_molecule(candidate, tmp_path / "conventional.mol", layout="conventional")
    conventional = Chem.MolFromMolFile(str(alternate))
    assert Chem.MolToSmiles(conventional) == canonical
    assert graph == candidate.molecule.graph


def test_infeasible_budget_is_structured_and_gets_no_candidate() -> None:
    result = generate(SVG, config=load_config("generation: {max_heavy_atoms: 1}"))
    assert result.status == "infeasible" and result.best_candidate is None
    assert result.diagnostics[-1].code == "atom_budget"


def test_cli_writes_verified_files_and_does_not_replace_them(tmp_path: Path) -> None:
    source = tmp_path / "source.svg"
    source.write_bytes(SVG)
    target = tmp_path / "artwork"
    args = [
        "generate",
        str(source),
        "--output",
        str(target),
        "--seed",
        "81",
        "--connectivity",
        "preserve-components",
        "--formats",
        "svg,png,mol,smiles,json",
        "--debug",
        "--json",
    ]
    runner = CliRunner()
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    report = json.loads(first.stdout)
    assert 1 <= report["returned_count"] <= 20 and report["seed"] == 81
    assert (target / "source-debug" / "graph.svg").is_file()
    before = (target / "source.mol").read_bytes()
    assert runner.invoke(app, args).exit_code == 1
    assert (target / "source.mol").read_bytes() == before
    assert runner.invoke(app, ["generate", str(source), "--max-atoms", "0"]).exit_code == 2
