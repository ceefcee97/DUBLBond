"""Bounded preparation cache with stage-specific invalidation."""

import hashlib
import json
from collections import OrderedDict
from pathlib import Path
from threading import Lock

from .config import Config
from .geometry import GeometryGraph
from .graph_builder import build_geometry_graph
from .preprocessing import _read_image, preprocess_image
from .preprocessing.models import GeometryDocument


def stage_keys(source_sha256: str, config: Config) -> tuple[str, str]:
    """Derive preparation keys without coupling image detail to display or molecular settings."""
    source = json.dumps(
        ["dublbond-trace-v1", source_sha256, config.preprocessing.model_dump(mode="json")],
        sort_keys=True,
    )
    preprocessing = hashlib.sha256(source.encode("utf-8")).hexdigest()
    graph = json.dumps(
        ["dublbond-geometry-v1", preprocessing, config.geometry.model_dump(mode="json")],
        sort_keys=True,
    )
    return preprocessing, hashlib.sha256(graph.encode("utf-8")).hexdigest()


class PreparationCache:
    """Cache immutable source and graph stages with independent LRU eviction."""

    def __init__(self, capacity: int = 16) -> None:
        if capacity < 1:
            raise ValueError("Cache capacity must be positive.")
        self.capacity = capacity
        self._documents: OrderedDict[str, GeometryDocument] = OrderedDict()
        self._graphs: OrderedDict[str, GeometryGraph] = OrderedDict()
        self._lock = Lock()

    def prepare(
        self, source: str | Path | bytes, config: Config
    ) -> tuple[GeometryDocument, GeometryGraph]:
        """Return cached stages where source bytes and relevant settings match."""
        data = _read_image(source)
        document_key, graph_key = stage_keys(hashlib.sha256(data).hexdigest(), config)
        with self._lock:
            document = self._documents.get(document_key)
            graph = self._graphs.get(graph_key)
            if document is not None:
                self._documents.move_to_end(document_key)
            if graph is not None:
                self._graphs.move_to_end(graph_key)
        if document is None:
            document = preprocess_image(data, config.preprocessing)
            with self._lock:
                self._documents[document_key] = document
                if len(self._documents) > self.capacity:
                    self._documents.popitem(last=False)
        if graph is None:
            graph = build_geometry_graph(document, config.geometry)
            with self._lock:
                self._graphs[graph_key] = graph
                if len(self._graphs) > self.capacity:
                    self._graphs.popitem(last=False)
        return document, graph

    def clear(self) -> None:
        """Drop all cached preparation data."""
        with self._lock:
            self._documents.clear()
            self._graphs.clear()
