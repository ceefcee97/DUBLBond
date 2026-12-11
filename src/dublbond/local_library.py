"""Local reusable fragment, palette, and settings libraries."""

import hashlib
from pathlib import Path
from typing import Literal

from platformdirs import user_data_path

from .config import Config
from .fragments import FragmentTemplate, compile_fragment
from .libraries import PALETTES, Palette, builtin_fragments, palette_smarts
from .models import SchemaModel, SchemaVersion, StableId
from .projects import atomic_write

type LibraryKind = Literal["fragments", "palettes", "presets"]
type Entry = FragmentTemplate | Palette | Preset


class Preset(SchemaModel):
    """Named snapshot of the shared DUBLBond configuration."""

    schema_version: SchemaVersion = 1
    id: StableId
    config: Config


class LocalLibrary:
    """Manage independent user library entries without mutating saved projects."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root if root is not None else user_data_path("DUBLBond") / "library"

    @staticmethod
    def _builtins(kind: LibraryKind) -> dict[str, Entry]:
        if kind == "fragments":
            return {item.template.id: item.template for item in builtin_fragments()}
        if kind == "palettes":
            return dict(PALETTES)
        return {}

    def _file(self, kind: LibraryKind, identifier: str) -> Path:
        digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
        return self.root / kind / f"{digest}.json"

    @staticmethod
    def parse(kind: LibraryKind, payload: bytes) -> Entry:
        """Read and validate a reusable library entry."""
        if len(payload) > 128 * 1024:
            raise ValueError("Library entry exceeds its JSON limit.")
        if kind == "fragments":
            item = FragmentTemplate.model_validate_json(payload)
            compile_fragment(item)
            return item
        if kind == "palettes":
            palette = Palette.model_validate_json(payload)
            palette_smarts(palette)
            return palette
        return Preset.model_validate_json(payload)

    def list(self, kind: LibraryKind) -> dict[str, Entry]:
        """List built-in entries followed by readable custom entries."""
        entries = self._builtins(kind)
        for path in sorted((self.root / kind).glob("*.json")):
            item = self.parse(kind, path.read_bytes())
            if item.id in entries or path != self._file(kind, item.id):
                raise ValueError("Library record has a conflicting or mismatched ID.")
            entries[item.id] = item
        return dict(sorted(entries.items()))

    def get(self, kind: LibraryKind, identifier: str) -> Entry:
        """Read a stable local entry by its public ID."""
        builtin = self._builtins(kind).get(identifier)
        if builtin is not None:
            return builtin
        path = self._file(kind, identifier)
        if not path.is_file():
            raise ValueError(f"Unknown {kind} item {identifier}.")
        item = self.parse(kind, path.read_bytes())
        if item.id != identifier:
            raise ValueError("Library entry ID does not match the requested item.")
        return item

    def put(self, kind: LibraryKind, item: Entry, *, overwrite: bool = False) -> Path:
        """Save a validated custom item, preserving built-ins and prior snapshots."""
        data = item.model_dump_json(indent=2).encode("utf-8")
        validated = self.parse(kind, data)
        if validated.id in self._builtins(kind):
            raise ValueError("Built-in entries are read-only.")
        target = self._file(kind, validated.id)
        atomic_write(target, data, overwrite=overwrite)
        return target

    def delete(self, kind: LibraryKind, identifier: str) -> None:
        """Remove an explicitly requested custom item by its stable ID."""
        if identifier in self._builtins(kind):
            raise ValueError("Built-in entries are read-only.")
        self.get(kind, identifier)
        self._file(kind, identifier).unlink()
