"""Fixed-frame source overlays and diagnostic distance maps."""

import io
from typing import Literal

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

from .generation import Outline
from .scoring import _render


def diagnostic_artwork(
    candidate: Outline,
    kind: Literal["overlay", "error-map"],
    *,
    pixels: int = 640,
    tolerance: float = 0.015,
) -> bytes:
    """Encode source/candidate ink and distance thresholds on the scoring canvas."""
    if not 32 <= pixels <= 4096 or not 0 <= tolerance <= 1:
        raise ValueError("Diagnostic canvas and tolerance are outside their supported ranges.")
    source = _render(candidate.source, None, pixels)
    depicted = _render(candidate.source, candidate, pixels)
    image = np.full((pixels, pixels, 3), 255, dtype=np.uint8)
    if kind == "overlay":
        image[source] = (52, 119, 197)
        image[depicted] = (38, 38, 38)
        image[source & depicted] = (83, 55, 130)
    else:
        unit = 1.15 / pixels
        missing = source & (distance_transform_edt(~depicted) * unit > tolerance)
        extra = depicted & (distance_transform_edt(~source) * unit > tolerance)
        image[source | depicted] = (174, 174, 174)
        image[missing] = (197, 54, 33)
        image[extra] = (33, 106, 197)
    stream = io.BytesIO()
    Image.fromarray(image).save(stream, format="PNG")
    return stream.getvalue()
