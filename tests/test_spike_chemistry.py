"""Execute the M0 chemistry study and verify safe export decisions."""

from pathlib import Path

from benchmarks.spikes.chemistry import run


def test_chemistry_spike(tmp_path: Path) -> None:
    report = run(tmp_path)
    assert report["expanded_hydrogens"] == 6
    exports = report["exports"]
    for name in ("manual", "tetrahedral", "disconnected"):
        assert all(item["accepted"] for item in exports[name].values())
    assert exports["conventional-specified-alkene"]["v3000"]["accepted"]
    for kind, item in exports["distorted-specified-alkene"].items():
        assert item["accepted"] == item["identity"]
        extension = "cxsmiles" if kind == "cxsmiles" else f"{kind}.mol"
        assert (tmp_path / f"distorted-specified-alkene.{extension}").exists() == item["accepted"]
    assert not exports["distorted-specified-alkene"]["v3000"]["accepted"]
