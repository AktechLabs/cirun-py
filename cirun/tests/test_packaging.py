import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build and install the wheel")
def test_cli_runs_from_wheel_in_clean_environment(tmp_path):
    """The built wheel, installed alone with only its declared dependencies
    resolved fresh, must be able to start the CLI."""
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(REPO_ROOT)],
        check=True,
        capture_output=True,
    )
    wheel = next(tmp_path.glob("cirun-*.whl"))
    result = subprocess.run(
        ["uv", "run", "--isolated", "--no-project", "--with", str(wheel), "cirun", "--help"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert "Cirun CLI" in result.stdout
