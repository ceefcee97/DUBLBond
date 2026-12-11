"""Exercise a freshly installed DUBLBond wheel with only Python on its PATH."""

import argparse
import json
import os
import re
import subprocess
import sys
import sysconfig
from importlib.resources import files
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

import dublbond

SOURCE = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">
  <path d="M 5 30 30 10 55 30 90 10" fill="none" stroke="black"/></svg>"""


def validate_core() -> None:
    """Run actual conversion and exact chemical readback in the installed package."""
    options = dublbond.load_config(
        "generation: {mode: outline, num_candidates: 2}\n"
        "optimization: {effort: quick, evaluation_budget: 8, coordinate_budget: 0}"
    )
    result = dublbond.generate(SOURCE, config=options)
    candidate = result.best_candidate
    assert candidate is not None and candidate.molecule.report.valid
    assert candidate.molecule.report.canonical_smiles
    assert "fastapi" not in sys.modules and "uvicorn" not in sys.modules
    with TemporaryDirectory(prefix="dublbond-core-") as target:
        paths = Path(target)
        dublbond.export_artwork(candidate, paths / "drawing.svg")
        dublbond.export_molecule(candidate, paths / "drawing.smi")
        assert (
            paths / "drawing.smi"
        ).read_text().strip() == candidate.molecule.report.canonical_smiles
        saved = dublbond.save_project(
            dublbond.new_project(SOURCE, result), paths / "drawing.dublbond"
        )
        reopened = dublbond.load_project(saved)
        assert reopened.record.runs[0].candidates[0].report == candidate.molecule.report


def validate_gui() -> None:
    """Boot the installed launcher with a Node-free PATH and complete a worker job."""
    scripts = Path(sysconfig.get_path("scripts"))
    launcher = scripts / ("dublbond.exe" if sys.platform == "win32" else "dublbond")
    assets = files("dublbond.gui").joinpath("static", "assets")
    assert assets.joinpath("BUNDLED_LICENSES.md").is_file()
    assert assets.joinpath("butterfly.dublbond").is_file()
    env = {key: value for key, value in os.environ.items() if key != "DUBLBOND_DEV_ASSETS"}
    env["PATH"] = str(scripts)
    opener = build_opener(ProxyHandler({}))
    with TemporaryDirectory(prefix="dublbond-gui-") as target:
        env["DUBLBOND_GUI_DATA"] = target
        process = subprocess.Popen(
            [str(launcher), "gui", "--no-browser"],
            cwd=target,
            env=env,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            assert process.stdout is not None
            stream = process.stdout
            boot: Queue[str] = Queue()
            reader = Thread(target=lambda: boot.put(stream.readline()), daemon=True)
            reader.start()
            try:
                origin = boot.get(timeout=30).strip()
            except Empty as exc:
                raise RuntimeError("No address was reported by the installed GUI.") from exc
            assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", origin)
            started = monotonic()
            while True:
                try:
                    with opener.open(origin + "/", timeout=3) as response:
                        html = response.read().decode("utf-8")
                    break
                except URLError:
                    if process.poll() is not None or monotonic() - started > 20:
                        raise
                    sleep(0.1)
            token = re.search(r'name="dublbond-session" content="([\w-]+)"', html)
            assert token is not None
            script = re.search(r'<script[^>]+src="\./([^"]+)"', html)
            assert script is not None
            with opener.open(origin + "/" + script[1], timeout=5) as response:
                assert 0 < len(response.read()) < 2_000_000

            def api(path: str, data: bytes | None = None) -> dict[str, object]:
                request = Request(
                    origin + "/api/v1" + path,
                    data=data,
                    headers={"Origin": origin, "X-Dublbond-Session": token[1]},
                )
                with opener.open(request, timeout=12) as response:
                    return json.load(response)

            item = api("/projects", b"{}")
            project = f"/projects/{item['id']}"
            api(project + "/source", SOURCE)
            options = b'{"generation":{"mode":"outline"},"optimization":{"effort":"quick","evaluation_budget":8}}'
            job = api(project + "/generate", options)
            job_path = f"/jobs/{job['id']}"
            deadline = monotonic() + 35
            while monotonic() < deadline:
                job = api(job_path)
                if job["status"] not in {"running", "cancelling"}:
                    break
                sleep(0.2)
            assert job["status"] in {"completed", "partial"} and job["valid_candidates"]
        finally:
            process.terminate()
            process.communicate(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gui", action="store_true")
    options = parser.parse_args()
    validate_core()
    if options.gui:
        validate_gui()
    print(sys.version.split()[0], dublbond.__version__, "core and GUI" if options.gui else "core")
