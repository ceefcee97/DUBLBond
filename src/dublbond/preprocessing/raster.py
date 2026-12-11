"""Bounded raster decoding and deterministic pixel-path tracing."""

import io
from collections.abc import Iterable
from itertools import combinations
from math import dist, hypot

import numpy as np
from networkx.utils import UnionFind
from numpy.typing import NDArray
from PIL import Image, ImageOps
from scipy.ndimage import label
from skimage.filters import threshold_otsu, threshold_sauvola
from skimage.measure import find_contours
from skimage.morphology import skeletonize

from ..config import PreprocessingSettings
from ..models import Diagnostic, Point2D
from .models import ImageInputError

type Pixel = tuple[int, int]
type Mask = NDArray[np.bool_]
type Gray = NDArray[np.uint8]
type RasterPath = tuple[tuple[Point2D, ...], bool]

MAX_PIXELS = 25_000_000
MAX_SKELETON_PIXELS = 400_000
OFFSETS = tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


def decode(data: bytes, expected: str) -> Gray:
    """Load one bounded raster, apply EXIF orientation, and composite transparency."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != expected or getattr(image, "n_frames", 1) != 1:
                raise ImageInputError("invalid_raster", "Expected one PNG or JPEG image.")
            if image.width * image.height > MAX_PIXELS:
                raise ImageInputError("image_pixel_limit", "The raster exceeds 25 megapixels.")
            if image.mode not in {"1", "L", "LA", "P", "RGB", "RGBA", "CMYK"}:
                raise ImageInputError("raster_mode", f"Raster mode {image.mode} is unsupported.")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            oriented = ImageOps.exif_transpose(image).convert("RGBA")
            background = Image.new("RGBA", oriented.size, "white")
            return np.asarray(
                Image.alpha_composite(background, oriented).convert("L"), dtype=np.uint8
            )
    except (OSError, Image.DecompressionBombError) as exc:
        raise ImageInputError(
            "invalid_raster", "The raster is malformed, truncated, or too large."
        ) from exc


def threshold_image(gray: Gray, settings: PreprocessingSettings) -> Mask:
    """Threshold using source polarity or a deterministic border estimate."""
    if gray.min() == gray.max():
        raise ImageInputError("empty_foreground", "No foreground contrast was detected.")
    border = np.concatenate((gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]))
    inverted = settings.polarity == "light_on_dark" or (
        settings.polarity == "auto" and np.median(border) < (int(gray.min()) + int(gray.max())) / 2
    )
    normalized = 255 - gray if inverted else gray
    if settings.threshold_method == "sauvola":
        threshold = threshold_sauvola(normalized, window_size=15)
    elif settings.threshold_method == "manual":
        assert settings.manual_threshold is not None
        threshold = settings.manual_threshold
    else:
        threshold = threshold_otsu(normalized)
    mask: Mask = np.asarray(normalized <= threshold, dtype=np.bool_)
    if not mask.any() or mask.all():
        raise ImageInputError(
            "empty_foreground", "The threshold did not separate foreground and background."
        )
    return mask


def clean_mask(
    gray: Gray, mask: Mask, settings: PreprocessingSettings
) -> tuple[Mask, Diagnostic | None]:
    """Remove only isolated, very small components with low background contrast."""
    if settings.noise_removal == "off":
        return mask, None
    border = np.concatenate((gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]))
    labels, _ = label(mask, structure=np.ones((3, 3), dtype=np.uint8))
    sizes = np.bincount(labels.ravel())
    low_contrast = np.abs(gray.astype(np.int16) - np.median(border)) <= 24
    faint = np.bincount(labels[mask & low_contrast], minlength=len(sizes))
    rejected = (sizes <= 2) & (sizes == faint)
    rejected[0] = False
    count = int(np.count_nonzero(rejected))
    if not count:
        return mask, None
    cleaned = np.asarray(mask & ~rejected[labels], dtype=np.bool_)
    return cleaned, Diagnostic(
        code="faint_specks_removed", message=f"Removed {count} low-contrast raster specks."
    )


def _pixel_graph(mask: Mask) -> dict[Pixel, set[Pixel]]:
    ys, xs = np.nonzero(mask)
    if len(ys) > MAX_SKELETON_PIXELS:
        raise ImageInputError("skeleton_limit", "The skeleton exceeds the tracing pixel budget.")
    pixels = {(int(x), int(y)) for x, y in zip(xs, ys, strict=True)}
    graph: dict[Pixel, set[Pixel]] = {pixel: set() for pixel in pixels}
    for x, y in pixels:
        for dx, dy in OFFSETS:
            neighbor = (x + dx, y + dy)
            if neighbor not in pixels:
                continue
            if dx and dy and ((x + dx, y) in pixels or (x, y + dy) in pixels):
                continue
            graph[(x, y)].add(neighbor)
    return graph


def _consolidate_junctions(graph: dict[Pixel, set[Pixel]]) -> dict[Pixel, set[Pixel]]:
    remaining = {point for point, adjacent in graph.items() if len(adjacent) > 2}
    representative: dict[Pixel, Pixel] = {}
    for start in sorted(remaining):
        if start not in remaining:
            continue
        remaining.remove(start)
        cluster = {start}
        pending = [start]
        while pending:
            point = pending.pop()
            found = graph[point] & remaining
            remaining.difference_update(found)
            cluster.update(found)
            pending.extend(found)
        if len(cluster) < 2:
            continue
        internal = sum(len(graph[point] & cluster) for point in cluster) // 2
        exterior = [near for point in cluster for near in graph[point] if near not in cluster]
        solid_square = (
            len(cluster) == 4
            and internal == 4
            and max(x for x, _ in cluster) - min(x for x, _ in cluster) == 1
            and max(y for _, y in cluster) - min(y for _, y in cluster) == 1
        )
        if (internal != len(cluster) - 1 and not solid_square) or len(exterior) != len(
            set(exterior)
        ):
            continue
        center = tuple(sum(point[i] for point in cluster) / len(cluster) for i in (0, 1))
        selected = min(cluster, key=lambda point: (dist(point, center), point))
        representative.update((point, selected) for point in cluster)
    if not representative:
        return graph
    collapsed: dict[Pixel, set[Pixel]] = {}
    for point, adjacent in graph.items():
        start = representative.get(point, point)
        ends = {representative.get(near, near) for near in adjacent}
        collapsed.setdefault(start, set()).update(ends - {start})
    return collapsed


def _repair_gaps(graph: dict[Pixel, set[Pixel]], image_shape: tuple[int, ...]) -> list[Diagnostic]:
    endpoints = sorted(point for point, neighbors in graph.items() if len(neighbors) == 1)
    if len(endpoints) > 400:
        return [
            Diagnostic(code="gap_repair_limit", message="Gap repair skipped due to endpoint count.")
        ]
    max_gap = max(2.0, min(12.0, min(image_shape) * 0.015))
    candidates = sorted(
        (distance, first, second)
        for first, second in combinations(endpoints, 2)
        if 1.5 < (distance := dist(first, second)) <= max_gap
    )
    diagnostics = []
    components = UnionFind(graph)
    for start, neighbors in graph.items():
        for neighbor in neighbors:
            components.union(start, neighbor)
    for gap, first, second in candidates:
        if len(graph[first]) != 1 or len(graph[second]) != 1:
            continue
        aligned = True
        for start, end in ((first, second), (second, first)):
            neighbor = next(iter(graph[start]))
            ux, uy = start[0] - neighbor[0], start[1] - neighbor[1]
            dx, dy = end[0] - start[0], end[1] - start[1]
            aligned &= (ux * dx + uy * dy) / (hypot(ux, uy) * gap) >= 0.8
        points = (
            (
                round(first[0] + (second[0] - first[0]) * step / gap),
                round(first[1] + (second[1] - first[1]) * step / gap),
            )
            for step in range(1, int(gap))
        )
        if not aligned or any(point in graph and point not in {first, second} for point in points):
            continue
        change = (
            "created a cycle"
            if components[first] == components[second]
            else "connected two components"
        )
        components.union(first, second)
        graph[first].add(second)
        graph[second].add(first)
        diagnostics.append(
            Diagnostic(
                code="gap_repaired",
                message=f"Joined raster endpoints {first} and {second}, which {change}.",
            )
        )
    return diagnostics


def _trace_graph(graph: dict[Pixel, set[Pixel]]) -> Iterable[tuple[tuple[Pixel, ...], bool]]:
    seen: set[tuple[Pixel, Pixel]] = set()

    def edge(a: Pixel, b: Pixel) -> tuple[Pixel, Pixel]:
        return (a, b) if a <= b else (b, a)

    def walk(start: Pixel, following: Pixel) -> tuple[Pixel, ...]:
        path = [start, following]
        seen.add(edge(start, following))
        while len(graph[path[-1]]) == 2 and path[-1] != start:
            previous, current = path[-2:]
            (next_point,) = graph[current] - {previous}
            key = edge(current, next_point)
            if key in seen:
                break
            seen.add(key)
            path.append(next_point)
        return tuple(path)

    for point, adjacent in sorted(graph.items()):
        if not adjacent:
            yield (point,), False
        elif len(adjacent) != 2:
            for neighbor in sorted(adjacent):
                if edge(point, neighbor) not in seen:
                    path = walk(point, neighbor)
                    yield path, path[0] == path[-1]
    for point, adjacent in sorted(graph.items()):
        for neighbor in sorted(adjacent):
            if edge(point, neighbor) not in seen:
                path = walk(point, neighbor)
                yield path, path[0] == path[-1]


def trace_raster(
    mask: Mask, settings: PreprocessingSettings
) -> tuple[list[RasterPath], Mask | None, tuple[Diagnostic, ...]]:
    """Trace contour boundaries or walk the processed centerline pixel multigraph."""
    if settings.tracing_mode == "contour":
        contours = find_contours(np.pad(mask, 1), 0.5, fully_connected="high")
        if sum(len(contour) for contour in contours) > MAX_SKELETON_PIXELS:
            raise ImageInputError(
                "contour_limit", "The raster contours exceed the tracing sample budget."
            )
        return (
            [
                (tuple((float(x - 1), float(y - 1)) for y, x in contour), True)
                for contour in contours
                if len(contour) >= 4
            ],
            None,
            (),
        )
    skeleton: Mask = np.asarray(skeletonize(mask), dtype=np.bool_)
    graph = _consolidate_junctions(_pixel_graph(skeleton))
    diagnostics = _repair_gaps(graph, mask.shape) if settings.gap_repair else []
    paths = [
        (tuple((float(x), float(y)) for x, y in path), closed)
        for path, closed in _trace_graph(graph)
    ]
    return paths, skeleton, tuple(diagnostics)


def debug_png(pixels: Gray | Mask) -> bytes:
    """Serialize a grayscale or mask diagnostic without external resources."""
    buffer = io.BytesIO()
    if pixels.dtype == np.bool_:
        pixels = pixels.astype(np.uint8) * 255
    Image.fromarray(pixels).save(buffer, format="PNG")
    return buffer.getvalue()
