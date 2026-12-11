"""Generate real M5 motif, palette and custom-fragment evidence."""

import argparse
import json
from pathlib import Path

from dublbond import generate, load_config
from dublbond.fragments import FragmentTemplate, Port
from dublbond.libraries import PALETTES, Palette
from dublbond.output import export_artwork, export_molecule


def main(output: Path) -> None:
    corpus = Path("benchmarks/artifacts/m3/corpus")
    output.mkdir(parents=True, exist_ok=True)
    variants = [
        ("linear", "horizontal", "outline", "hydrocarbon"),
        ("aromatic-junction", "why", "scaffold", "aromatic"),
        ("fused-and-ring", "circle", "hybrid", "aromatic"),
        ("peptide-inspired", "horizontal", "hybrid", "peptide_inspired"),
        ("custom-ether", "horizontal", "hybrid", "mixed_organic"),
    ]
    rows = []
    for case, source, mode, palette in variants:
        config = load_config(f"generation: {{mode: {mode}, palette: {palette}, num_candidates: 8}}")
        file = corpus / f"{source}.svg"
        if case == "custom-ether":
            fragment = FragmentTemplate(
                id="custom-ether",
                name="Custom ether",
                mapped_smiles="[*:1]COCC[*:2]",
                ports=(
                    Port(id="left", map_number=1, direction=(-1, 0)),
                    Port(id="right", map_number=2, direction=(1, 0)),
                ),
                roles=("linker",),
            )
            result = generate(
                file,
                config=config,
                optimize=False,
                fragments=(fragment,),
                palette=Palette(id="custom", name="Custom", allowed_fragments=("custom-ether",)),
            )
        elif case == "fused-and-ring":
            fused = PALETTES["aromatic"].model_copy(update={"allowed_fragments": ("naphthalene",)})
            result = generate(file, config=config, optimize=False, palette=fused)
        else:
            result = generate(file, config=config, optimize=False)
        assert result.best_candidate is not None and result.best_candidate.fragment_ids
        candidate = result.best_candidate
        directory = output / case
        directory.mkdir(parents=True, exist_ok=True)
        export_artwork(candidate, directory / "artwork.svg")
        export_artwork(candidate, directory / "artwork.png")
        layout = "artistic"
        artistic_error = None
        try:
            export_molecule(candidate, directory / "molecule.mol")
        except ValueError as exc:
            artistic_error = str(exc)
            layout = "conventional"
            export_molecule(
                candidate, directory / "molecule.conventional.mol", layout="conventional"
            )
        export_molecule(candidate, directory / "molecule.json")
        rows.append(
            {
                "case": case,
                "source": source,
                "mode": candidate.mode,
                "seed": candidate.seed,
                "returned": len(result.candidates),
                "palette": result.config.generation.palette,
                "fragments": candidate.fragment_ids,
                "mol_layout": layout,
                "artistic_mol_error": artistic_error,
                "chemistry": candidate.molecule.report.canonical_smiles,
                "alternatives": [
                    {
                        "chemistry": item.molecule.report.canonical_smiles,
                        "fragments": item.fragment_ids,
                    }
                    for item in result.candidates
                ],
            }
        )
        print(case, candidate.fragment_ids, candidate.molecule.report.canonical_smiles)
    (output / "fragments.json").write_text(
        json.dumps({"schema_version": 1, "cases": rows}, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m5"))
    main(parser.parse_args().output)
