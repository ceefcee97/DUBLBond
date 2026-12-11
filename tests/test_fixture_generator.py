"""Verify the starter manifest and deterministic SVG fixtures."""

import json
from pathlib import Path

from benchmarks.fixtures.generate import generate


def test_fixture_generator_reproduces_bytes(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    generate(first)
    generate(second)
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert {item["split"] for item in manifest["designs"]} == {"calibration", "holdout"}
    assert len(manifest["designs"]) == 5
    for filename in ["manifest.json", *(item["svg"] for item in manifest["designs"])]:
        assert (first / filename).read_bytes() == (second / filename).read_bytes()
