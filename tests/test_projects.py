"""Round-trip projects and reject unsafe local archive layouts."""

import io
import json
import stat
import zipfile
from pathlib import Path

import pytest

from dublbond import generate, load_config, load_project, new_project, save_project
from dublbond.cache import PreparationCache, stage_keys
from dublbond.fragments import FragmentTemplate, Port
from dublbond.libraries import Palette
from dublbond.local_library import LocalLibrary
from dublbond.projects import ProjectError, project_bytes, save_recovery

SOURCE = b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><path d="M 8 50 H 92" stroke="black"/></svg>'


def result(source: bytes = SOURCE):
    config = load_config(
        "generation: {num_candidates: 2}\noptimization: {effort: quick, evaluation_budget: 8, coordinate_budget: 0}"
    )
    return generate(source, config=config)


def test_round_trip_keeps_history_favorites_geometry_identity_and_scores(tmp_path: Path) -> None:
    generated = result()
    project = new_project(SOURCE, generated, title="History")
    first = project.record.runs[0]
    assert first.candidates and first.candidates[0].score is not None
    project = project.with_favorite(first.id, first.candidates[0].id).with_run(generated)
    destination = save_project(project, tmp_path / "drawing.dublbond")
    before = destination.read_bytes()
    with pytest.raises(FileExistsError):
        save_project(project, destination)
    assert destination.read_bytes() == before
    reopened = load_project(destination)
    assert reopened.record == project.record
    assert reopened.source == SOURCE
    assert len(reopened.record.runs) == 2
    assert len(reopened.record.favorites) == 1
    for run in reopened.record.runs:
        for candidate in run.candidates:
            restored = candidate.restore(run.geometry, run.palette, run.config)
            assert restored.molecule.graph == candidate.graph
            assert restored.molecule.report == candidate.report
    snapshot = save_recovery(reopened, tmp_path / "recovery")
    assert snapshot != destination and load_project(snapshot) == reopened
    assert destination.read_bytes() == before


@pytest.mark.parametrize(
    "name", ["../unsafe", "/absolute", r"C:\unsafe", "source/../other", "source//input.svg"]
)
def test_project_rejects_unsafe_member_paths(name: str) -> None:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(name, "simple test data")
    with pytest.raises(ProjectError, match="unsafe"):
        load_project(output.getvalue())


def test_project_rejects_symlinks_duplicate_payloads_and_tampering() -> None:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        link = zipfile.ZipInfo("metadata-link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(link, "input")
    with pytest.raises(ProjectError, match="unsafe"):
        load_project(output.getvalue())

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("project.json", "{}")
        with pytest.warns(UserWarning, match="Duplicate"):
            archive.writestr("project.json", "{}")
    with pytest.raises(ProjectError, match="duplicate"):
        load_project(output.getvalue())

    package = project_bytes(new_project(SOURCE, result()))
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as original, zipfile.ZipFile(output, "w") as archive:
        for name in original.namelist():
            data = original.read(name)
            archive.writestr(
                name, data.replace(b"8 50", b"9 50") if name.endswith("input.svg") else data
            )
    with pytest.raises(ProjectError, match="digest"):
        load_project(output.getvalue())


def test_archive_does_not_accept_an_unknown_schema() -> None:
    package = project_bytes(new_project(SOURCE, result()))
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as original, zipfile.ZipFile(output, "w") as archive:
        for name in original.namelist():
            data = original.read(name)
            if name == "manifest.json":
                manifest = json.loads(data)
                manifest["schema_version"] = 99
                data = json.dumps(manifest).encode()
            archive.writestr(name, data)
    with pytest.raises(ProjectError, match="schema_version"):
        load_project(output.getvalue())


def test_custom_library_edits_leave_embedded_snapshots_unchanged(tmp_path: Path) -> None:
    fragment = FragmentTemplate(
        id="portable-test",
        name="Test ether",
        mapped_smiles="[*:1]O[*:2]",
        ports=(
            Port(id="a", map_number=1, direction=(-1, 0)),
            Port(id="b", map_number=2, direction=(1, 0)),
        ),
        roles=("linker",),
    )
    palette = Palette(id="testing", name="Test palette", allowed_fragments=(fragment.id,))
    store = LocalLibrary(tmp_path / "library")
    store.put("fragments", fragment)
    store.put("palettes", palette)
    assert store.get("fragments", fragment.id) == fragment
    assert store.get("palettes", palette.id) == palette
    config = load_config("generation: {num_candidates: 1}")
    generated = generate(
        SOURCE, config=config, palette=palette, fragments=(fragment,), optimize=False
    )
    file = save_project(new_project(SOURCE, generated), tmp_path / "test.dublbond")
    updated = fragment.model_copy(update={"name": "Changed in local library"})
    store.put("fragments", updated, overwrite=True)
    with pytest.raises(ValueError, match="read-only"):
        store.delete("fragments", "ethynylene")
    store.delete("palettes", palette.id)
    (saved,) = load_project(file).record.runs
    assert saved.palette == palette and saved.fragment_snapshots == (fragment,)


def test_cache_only_invalidates_changed_stages() -> None:
    cache = PreparationCache(capacity=2)
    config = load_config("generation: {num_candidates: 1}")
    before_document, before_graph = cache.prepare(SOURCE, config)
    restyled = config.model_copy(
        update={"rendering": config.rendering.model_copy(update={"background": "black"})}
    )
    same_document, same_graph = cache.prepare(SOURCE, restyled)
    assert same_document is before_document and same_graph is before_graph
    new_graph_settings = config.geometry.model_copy(update={"detect_symmetry": False})
    next_document, next_graph = cache.prepare(
        SOURCE, config.model_copy(update={"geometry": new_graph_settings})
    )
    assert next_document is before_document and next_graph is not before_graph
    assert stage_keys("synthetic", config) == stage_keys("synthetic", restyled)


def test_cli_pipeline_project_reranking_and_partial_batch(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from dublbond.cli import app

    runner = CliRunner()
    image = tmp_path / "source.svg"
    image.write_bytes(SOURCE)
    config = tmp_path / "config.yaml"
    config.write_text(
        "generation: {num_candidates: 1}\n"
        "optimization: {effort: quick, evaluation_budget: 8, coordinate_budget: 0}",
        encoding="utf-8",
    )
    normalized = tmp_path / "paths.json"
    preprocessed = runner.invoke(app, ["preprocess", str(image), "--output", str(normalized)])
    assert preprocessed.exit_code == 0, preprocessed.output
    graph = runner.invoke(app, ["graph", str(normalized)])
    assert graph.exit_code == 0 and json.loads(graph.stdout)["components"] == 1
    project = tmp_path / "saved.dublbond"
    outputs = tmp_path / "converted"
    generated = runner.invoke(
        app,
        [
            "generate",
            str(image),
            "--config",
            str(config),
            "--output",
            str(outputs),
            "--project",
            str(project),
            "--json",
        ],
    )
    assert generated.exit_code == 0, generated.output
    before = load_project(project)
    assert before.record.runs[-1].candidates
    converted = runner.invoke(app, ["validate", str(outputs / "source.mol")])
    assert converted.exit_code == 0 and json.loads(converted.stdout)["valid"]
    render = runner.invoke(
        app, ["render", str(project), "--output", str(tmp_path / "rendered.svg")]
    )
    assert render.exit_code == 0 and (tmp_path / "rendered.svg").read_text().startswith("<?xml")
    ranked = tmp_path / "ranked.dublbond"
    rerank = runner.invoke(
        app, ["rerank", str(project), "--config", str(config), "--output", str(ranked)]
    )
    assert rerank.exit_code == 0 and len(load_project(ranked).record.runs) == 2
    assert load_project(project) == before
    exported = runner.invoke(
        app,
        [
            "export",
            str(ranked),
            "--formats",
            "json,cxsmiles,sdf",
            "--output",
            str(tmp_path / "exports"),
        ],
    )
    assert exported.exit_code == 0 and json.loads(exported.stdout)["items"]
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "a.svg").write_bytes(SOURCE)
    (incoming / "b.svg").write_bytes(b"not an image")
    batched = runner.invoke(
        app, ["batch", str(incoming), "--config", str(config), "--output", str(tmp_path / "batch")]
    )
    assert batched.exit_code == 3 and json.loads(batched.stdout)["succeeded"] == 1
    doctor = runner.invoke(app, ["doctor"])
    assert doctor.exit_code == 0 and json.loads(doctor.stdout)["rdkit"]


def test_cli_reuses_preset_and_hyphenated_palette(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from dublbond.cli import app
    from dublbond.local_library import Preset

    image = tmp_path / "drawing.svg"
    image.write_bytes(SOURCE)
    library = tmp_path / "library"
    store = LocalLibrary(library)
    store.put("palettes", Palette(id="my-palette", name="Private palette"))
    config = load_config(
        "generation: {mode: outline, num_candidates: 2, random_seed: 58}\n"
        "optimization: {effort: quick, evaluation_budget: 8, coordinate_budget: 0}"
    )
    preset_path = tmp_path / "settings.json"
    preset_path.write_text(Preset(id="my-preset", config=config).model_dump_json(), "utf-8")
    runner = CliRunner()
    imported = runner.invoke(
        app, ["presets", "import", str(preset_path), "--library", str(library)]
    )
    assert imported.exit_code == 0, imported.output
    listed = runner.invoke(app, ["presets", "list", "--library", str(library)])
    assert json.loads(listed.output) == ["my-preset"]
    output = tmp_path / "output"
    project = tmp_path / "saved.dublbond"
    generated = runner.invoke(
        app,
        [
            "generate",
            str(image),
            "--preset",
            "my-preset",
            "--library",
            str(library),
            "--palette",
            "my-palette",
            "--output",
            str(output),
            "--project",
            str(project),
            "--formats",
            "smiles",
            "--json",
        ],
    )
    assert generated.exit_code in {0, 3}, generated.output
    assert json.loads(generated.output)["seed"] == 58
    saved = load_project(project).record.runs[-1]
    assert saved.palette.id == "my-palette"
    assert saved.config.generation.random_seed == 58
