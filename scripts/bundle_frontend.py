"""Copy the precompiled local GUI into the Python distribution."""

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Stage Vite's production application and assets, excluding the feasibility study."""
    frontend = ROOT / "frontend" / "dist"
    index = frontend / "index.html"
    assets = frontend / "assets"
    licenses = frontend / "BUNDLED_LICENSES.md"
    if not index.is_file() or not assets.is_dir() or not licenses.is_file():
        raise SystemExit("Build the frontend first with npm ci and npm run build.")
    if "__DUBLBOND_SESSION__" not in index.read_text(encoding="utf-8"):
        raise SystemExit("The built frontend is missing the local session placeholder.")

    target = ROOT / "src" / "dublbond" / "gui" / "static"
    destination = target / "assets"
    destination.mkdir(parents=True, exist_ok=True)
    if destination.resolve() != destination or target.resolve() != target:
        raise SystemExit("The packaged assets directory must reside inside this checkout.")
    for item in destination.iterdir():
        if not item.is_file() or item.is_symlink():
            raise SystemExit(f"Unexpected asset at {item}")
        item.unlink()
    shutil.copyfile(index, target / "index.html")
    shutil.copyfile(licenses, destination / "BUNDLED_LICENSES.md")
    for item in sorted(assets.iterdir()):
        if not item.is_file() or item.is_symlink():
            raise SystemExit(f"Unexpected frontend asset at {item}")
        if not item.name.startswith("spike-"):
            shutil.copyfile(item, destination / item.name)
    print(f"Staged {sum(1 for _ in destination.iterdir())} offline frontend assets.")


if __name__ == "__main__":
    main()
