"""DUBLBond public scientific foundation."""

from importlib.metadata import version
from typing import TYPE_CHECKING

from .config import Config, load_config
from .models import AtomSpec, BondSpec, OrderedGraph

if TYPE_CHECKING:
    from .api import build_geometry_graph as build_geometry_graph
    from .api import export_artwork as export_artwork
    from .api import export_molecule as export_molecule
    from .api import generate as generate
    from .api import preprocess_image as preprocess_image
    from .api import render_molecule as render_molecule
    from .api import validate_molecule as validate_molecule

_RUNTIME_API = {
    "build_geometry_graph",
    "export_artwork",
    "export_molecule",
    "generate",
    "preprocess_image",
    "render_molecule",
    "validate_molecule",
}

__version__ = version("dublbond")


def __getattr__(name: str) -> object:
    if name in _RUNTIME_API:
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module 'dublbond' has no attribute {name!r}")


__all__ = [
    "AtomSpec",
    "BondSpec",
    "Config",
    "OrderedGraph",
    "__version__",
    "load_config",
    "build_geometry_graph",
    "export_artwork",
    "export_molecule",
    "generate",
    "preprocess_image",
    "render_molecule",
    "validate_molecule",
]
