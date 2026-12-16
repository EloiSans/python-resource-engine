"""``resource_engine.__version__`` follows the package's own version."""

import tomllib
from pathlib import Path

import resource_engine


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    expected = tomllib.loads(pyproject.read_text())["project"]["version"]

    assert resource_engine.__version__ == expected
