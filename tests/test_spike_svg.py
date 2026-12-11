"""Verify rasterization and SVG input rejection in the M0 study."""

from pathlib import Path

import pytest
from defusedxml.common import DTDForbidden

from benchmarks.spikes.svg import NATIVE_SOURCE, preflight, run


def test_svg_spike(tmp_path: Path) -> None:
    report = run(tmp_path)
    assert report["native_bounds"] is not None
    assert report["fallback_bounds"] is not None
    assert report["explicit_font"] is None


@pytest.mark.parametrize(
    "body",
    [
        "<script/>",
        "<foreignObject/>",
        '<use href="#node"/>',
        '<path style="stroke:red"/>',
        '<path onload="untrusted"/>',
        '<path clip-path="url(https://example.invalid/clip.svg#clip)"/>',
        '<path clip-path="url(#missing)"/>',
        '<path stroke="url(file:///external.svg)"/>',
        "<g>" * 33 + "</g>" * 33,
    ],
)
def test_svg_preflight_rejects_outside_allowlist(body: str) -> None:
    data = f'<svg xmlns="http://www.w3.org/2000/svg">{body}</svg>'.encode()
    with pytest.raises(ValueError):
        preflight(data, width=1, height=1)


def test_svg_preflight_rejects_dtd_and_excess_pixels() -> None:
    with pytest.raises(DTDForbidden):
        preflight(b"<!DOCTYPE svg>" + NATIVE_SOURCE, width=1, height=1)
    with pytest.raises(ValueError, match="pixel limit"):
        preflight(NATIVE_SOURCE, width=5_001, height=5_000)
