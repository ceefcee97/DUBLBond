"""Validate the shared configuration and coordinate frame contracts."""

import math
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from dublbond.config import Config, derive_seed, load_config
from dublbond.coordinates import CoordinateFrame


def test_specification_config_matches_typed_defaults() -> None:
    source = Path("examples/config/defaults.yaml").read_text(encoding="utf-8")
    assert load_config(source) == Config()
    assert Config.model_validate_json(Config().model_dump_json()) == Config()


@pytest.mark.parametrize(
    "source",
    [
        "schema_version: 99",
        "schema_version: true",
        "generation: {unexpected: 1}",
        "generation: {max_heavy_atoms: '5'}",
        "generation: {random_seed: -1}",
        "generation: {num_candidates: 0}",
        "generation: {molecular_resolution: .nan}",
        "preprocessing: {threshold_method: manual}",
        "preprocessing: {threshold_method: otsu, manual_threshold: 50}",
        "debug: true\ndebug: false",
        "debug: &value true\nan_alias: *value",
        "!!python/object:example.Unknown {}",
        "optimization: {weights: {visual_similarity: 0, depiction_quality: 0, "
        "topology_preservation: 0, symmetry_preservation: 0, chemical_plausibility: 0}}",
    ],
)
def test_rejects_invalid_or_unknown_configuration(source: str) -> None:
    with pytest.raises(ValueError):
        load_config(source)


def test_derives_reproducible_seed_for_ordered_task_key() -> None:
    seeds = {derive_seed(42, "candidate", index) for index in range(32)}
    assert len(seeds) == 32
    assert derive_seed(42, "candidate", 0) in seeds
    assert derive_seed(42, "0") != derive_seed(42, 0)


@given(
    st.floats(min_value=0, max_value=1, allow_nan=False),
    st.floats(min_value=0, max_value=1, allow_nan=False),
    st.booleans(),
)
def test_coordinate_frame_round_trip(x: float, y: float, source_y_down: bool) -> None:
    frame = CoordinateFrame.from_bounds((11, 23, 71, 43), source_y_down=source_y_down)
    source = 11 + x * 60, 23 + y * 20
    normalized = frame.normalize(source)
    assert 0 <= normalized[0] <= 1 and 0 <= normalized[1] <= 1 / 3
    assert math.dist(frame.denormalize(normalized), source) <= 1e-12


def test_point_and_y_down_origin() -> None:
    frame = CoordinateFrame.from_bounds((5, 10, 15, 30), source_y_down=True)
    assert frame.normalize((5, 30)) == (0.0, 0.0)
    assert frame.normalize((15, 10)) == (0.5, 1.0)
    point = CoordinateFrame.from_bounds((42, 13, 42, 13), source_y_down=True, point_scale=2)
    assert point.denormalize((0.0, 0.0)) == (42, 13)


def test_yaml_off_is_a_named_mode_and_false_is_boolean() -> None:
    config = load_config("preprocessing: {noise_removal: off}\ndebug: false")
    assert config.preprocessing.noise_removal == "off"
    assert config.debug is False
