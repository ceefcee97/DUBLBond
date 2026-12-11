"""Check that the Python core imports independently of the optional GUI."""

import subprocess
import sys
from importlib.metadata import version

import dublbond


def test_public_version_matches_distribution() -> None:
    assert dublbond.__version__ == version("dublbond")


def test_core_import_does_not_load_gui() -> None:
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import dublbond.graph_builder; assert not {'fastapi', 'rdkit'} & sys.modules.keys()",
        ],
        check=True,
    )
