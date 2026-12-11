"""Exercise real SVG and raster ingestion and source topology."""

import io
from pathlib import Path

import networkx as nx
import pytest
from PIL import Image, ImageDraw

from dublbond.config import GeometrySettings, PreprocessingSettings
from dublbond.graph_builder import build_geometry_graph
from dublbond.preprocessing import preprocess_image
from dublbond.preprocessing.models import ImageInputError


def svg(body: str, width: int = 100, height: int = 100) -> bytes:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">{body}</svg>'
    ).encode()


def stroke(d: str) -> str:
    return f'<path d="{d}" fill="none" stroke="black" stroke-width="2"/>'


def metrics(source: bytes, settings: GeometrySettings | None = None) -> tuple[int, int, int]:
    graph = build_geometry_graph(preprocess_image(source), settings).as_multigraph()
    components = nx.number_connected_components(graph)
    return (
        components,
        len(graph.edges) - len(graph.nodes) + components,
        max(dict(graph.degree).values()),
    )


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (("M 5 50 L 95 50",), (1, 0, 1)),
        (("M 9 9 L 91 9 L 91 91 L 9 91 Z",), (1, 1, 2)),
        (("M 10 80 L 50 50 L 50 5", "M 50 50 L 90 80"), (1, 0, 3)),
        (("M 10 10 L 90 90", "M 10 90 L 90 10"), (1, 0, 4)),
        (("M 50 50 L 20 20 L 5 50 L 20 80 Z", "M 50 50 L 80 20 L 95 50 L 80 80 Z"), (1, 2, 4)),
        (("M 5 50 L 95 50", "M 5 50 L 50 75 L 95 50", "M 5 50 L 50 25 L 95 50"), (1, 2, 3)),
        (
            (
                "M 50 50 L 5 50",
                "M 50 50 L 20 20",
                "M 50 50 L 80 20",
                "M 50 50 L 95 50",
                "M 50 50 L 80 80",
                "M 50 50 L 20 80",
            ),
            (1, 0, 6),
        ),
        (("M 10 10 L 49.9 50", "M 50 50 L 90 20", "M 50 50.1 L 90 80"), (3, 0, 1)),
        (("M 10 50 L 60 50", "M 25 50 L 90 50"), (1, 0, 2)),
        (("M 10 10 L 90 10 L 90 90 L 10 90 Z", "M 30 30 L 70 30 L 70 70 L 30 70 Z"), (2, 2, 2)),
    ],
)
def test_svg_topology(paths: tuple[str, ...], expected: tuple[int, int, int]) -> None:
    assert metrics(svg("".join(map(stroke, paths)))) == expected


def test_vector_crossing_alternative_and_overlap_provenance() -> None:
    document = preprocess_image(svg(stroke("M 10 10 L 90 90") + stroke("M 10 90 L 90 10")))
    saved = document.model_dump_json()
    connected = build_geometry_graph(document)
    independent = build_geometry_graph(document, GeometrySettings(crossing_policy="independent"))
    assert nx.number_connected_components(connected.as_multigraph()) == 1
    assert nx.number_connected_components(independent.as_multigraph()) == 2
    assert connected.intersections[0].alternative_available
    assert not independent.intersections[0].connected
    assert document.model_dump_json() == saved

    overlapping = preprocess_image(svg(stroke("M 10 50 L 60 50") + stroke("M 25 50 L 90 50")))
    shared = build_geometry_graph(overlapping)
    assert len(shared.edges) == 3
    assert sum(len(edge.source_refs) == 2 for edge in shared.edges) == 1


def test_native_arc_transform_and_closed_shape() -> None:
    source = svg(
        '<g transform="translate(10 15)"><g transform="scale(2)">'
        '<path id="arc" d="M 5 15 A 10 10 0 0 1 25 15" stroke="black" fill="none"/>'
        "</g></g>"
    )
    document = preprocess_image(source)
    (arc,) = document.paths
    assert arc.origin == "vector" and arc.source_ref.startswith("arc")
    assert arc.points[0] == (0.0, 0.0) and arc.points[-1] == (1.0, 0.0)
    assert max(point[1] for point in arc.points) == pytest.approx(0.5)
    circle = preprocess_image(svg('<circle cx="50" cy="50" r="40"/>'))
    assert circle.paths[0].closed
    assert circle.diagnostics[0].code == "filled_outline"


def raster(image: Image.Image, format: str = "PNG") -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=format)
    return buffer.getvalue()


@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_raster_line_format_sniffing_and_debug_files(tmp_path: Path, format: str) -> None:
    image = Image.new("RGB", (100, 80), "white")
    ImageDraw.Draw(image).line((10, 40, 89, 40), fill="black", width=3)
    path = tmp_path / "mislabeled.svg"
    path.write_bytes(raster(image, format))
    derived = tmp_path / "debug"
    document = preprocess_image(path, debug_directory=derived)
    assert document.image.format == format.lower()
    assert document.image.width == 100 and document.image.height == 80
    assert {file.name for file in derived.iterdir()} == {
        "gray.png",
        "foreground.png",
        "skeleton.png",
        "paths.json",
    }
    assert len(build_geometry_graph(document).edges) == 1
    assert document.paths[0].origin == "skeleton"


def test_alpha_and_isolated_raster_points_are_preserved() -> None:
    image = Image.new("RGBA", (100, 100), (5, 12, 20, 0))
    draw = ImageDraw.Draw(image)
    draw.line((12, 50, 90, 50), fill=(0, 0, 0, 255))
    draw.point((45, 60), fill=(0, 0, 0, 255))
    graph = build_geometry_graph(preprocess_image(raster(image))).as_multigraph()
    assert nx.number_connected_components(graph) == 2
    assert list(nx.isolates(graph))


def test_raster_gap_is_untouched_unless_repair_is_requested() -> None:
    image = Image.new("L", (128, 128), 255)
    draw = ImageDraw.Draw(image)
    draw.line((10, 60, 47, 60), fill=0)
    draw.line((49, 60, 100, 60), fill=0)
    source = raster(image)
    original = preprocess_image(source)
    repaired = preprocess_image(source, PreprocessingSettings(gap_repair=True))
    assert nx.number_connected_components(build_geometry_graph(original).as_multigraph()) == 2
    assert nx.number_connected_components(build_geometry_graph(repaired).as_multigraph()) == 1
    assert repaired.diagnostics[0].code == "gap_repaired"


def test_contour_holes_and_local_svg_fallback() -> None:
    image = Image.new("L", (90, 90), 255)
    draw = ImageDraw.Draw(image)
    draw.ellipse((10, 10, 80, 80), fill=0)
    draw.ellipse((30, 30, 60, 60), fill=255)
    document = preprocess_image(raster(image), PreprocessingSettings(tracing_mode="contour"))
    assert len(document.paths) == 2
    assert all(path.closed and path.origin == "contour" for path in document.paths)
    dashed = preprocess_image(
        svg(
            '<defs><path id="line" d="M 5 50 L 95 50" stroke="black" stroke-width="2"/></defs>'
            '<use href="#line" stroke-dasharray="16 8"/>'
        )
    )
    assert dashed.diagnostics[0].code == "svg_raster_fallback"
    assert dashed.paths and all(path.origin == "skeleton" for path in dashed.paths)


@pytest.mark.parametrize(
    "data",
    [
        svg("<script/>"),
        svg("<foreignObject/>"),
        svg('<use href="https://example.invalid/stroke.svg#path"/>'),
        svg('<g id="a"><use href="#a"/></g>'),
        svg('<path d="M 0 0 L 10 10" onclick="invalid"/>'),
        svg('<path d="M 0 0 L 10 10" style="stroke: url(file:///unavailable.svg)"/>'),
        b"<!DOCTYPE svg>" + svg(stroke("M 0 0 L 10 10")),
        svg(stroke("M 1 1 L 6000 6000"), 6000, 6000),
        b"\x89PNG\r\n\x1a\ntruncated",
        b"plain text with a misleading extension",
    ],
)
def test_rejects_unsafe_or_malformed_inputs(data: bytes) -> None:
    with pytest.raises(ImageInputError):
        preprocess_image(data)


def test_blank_raster_and_unconfigured_svg_text_have_clear_errors() -> None:
    with pytest.raises(ImageInputError) as blank:
        preprocess_image(raster(Image.new("L", (32, 32), 255)))
    assert blank.value.diagnostic.code == "empty_foreground"
    with pytest.raises(ImageInputError) as text:
        preprocess_image(svg('<text x="10" y="25" font-family="sans-serif">Art</text>'))
    assert text.value.diagnostic.code == "svg_text_fonts"


def test_raster_cross_preserves_four_arms_and_one_independent_alternative() -> None:
    image = Image.new("L", (256, 256), 255)
    draw = ImageDraw.Draw(image)
    draw.line((20, 20, 236, 236), fill=0, width=5)
    draw.line((20, 236, 236, 20), fill=0, width=5)
    source = preprocess_image(raster(image))
    graph = build_geometry_graph(source)
    assert graph.components == 1 and graph.cycle_rank == 0
    (cross,) = graph.intersections
    assert cross.alternative_available and len(cross.pairings) == 2
    separate = build_geometry_graph(source, GeometrySettings(crossing_policy="independent"))
    assert separate.components == 2 and separate.cycle_rank == 0
    assert graph.intersections[0].connected


def test_regions_symmetry_importance_and_proposals_are_read_only(tmp_path: Path) -> None:
    from dublbond.geometry_debug import write_geometry_debug

    nested = preprocess_image(
        svg(stroke("M 9 9 H 91 V 91 H 9 Z") + stroke("M 25 25 H 75 V 75 H 25 Z"))
    )
    graph = build_geometry_graph(nested, GeometrySettings(importance_overrides={"e0": 0.95}))
    assert graph.cycle_rank == len(graph.cycle_basis) == 2
    assert len(graph.regions) == 2
    assert graph.regions[1].parent_id == graph.regions[0].id
    assert {relation.axis for relation in graph.symmetry} == {"vertical", "horizontal"}
    assert graph.edges[0].importance == 0.95

    disconnected = preprocess_image(svg(stroke("M 5 50 H 46") + stroke("M 54 50 H 95")))
    with_proposals = build_geometry_graph(disconnected)
    without = build_geometry_graph(disconnected, GeometrySettings(generate_bridge_candidates=False))
    assert with_proposals.components == 2 and with_proposals.edges == without.edges
    assert with_proposals.bridge_candidates[0].cost == pytest.approx(8 / 90)
    assert without.bridge_candidates == ()
    write_geometry_debug(with_proposals, tmp_path)
    assert (tmp_path / "graph.svg").read_text(encoding="utf-8").startswith("<svg")
    assert (tmp_path / "graph.json").is_file()


def test_tiny_svg_point_and_hidden_strokes() -> None:
    source = svg(
        stroke("M 5 50 H 95")
        + '<path d="M 20 30 L 20 30" stroke="black" stroke-linecap="round"/>'
        + '<path d="M 5 17 H 95" stroke="black" opacity="0"/>'
    )
    graph = build_geometry_graph(preprocess_image(source))
    assert graph.components == 2
    assert graph.cycle_rank == 0


def test_simplification_rolls_back_an_introduced_crossing() -> None:
    from benchmarks.fixtures.manual import graph
    from dublbond.geometry_analysis import simplify_graph

    source = graph(
        {"a": (0, 0.1), "b": (1, 0.1), "c": (0.5, 0), "d": (0.5, 0.15)},
        (("a", "b", ((0.5, 0.2),), ()), ("c", "d", (), ())),
    )
    assert simplify_graph(source, 0.2) == source


def test_cleanup_preserves_dark_tiny_features() -> None:
    image = Image.new("L", (100, 100), 255)
    draw = ImageDraw.Draw(image)
    draw.line((10, 40, 90, 40), fill=0)
    draw.point((30, 60), fill=0)
    draw.point((80, 80), fill=240)
    document = preprocess_image(
        raster(image), PreprocessingSettings(threshold_method="manual", manual_threshold=245)
    )
    assert len(document.paths) == 2
    assert document.diagnostics[0].code == "faint_specks_removed"
