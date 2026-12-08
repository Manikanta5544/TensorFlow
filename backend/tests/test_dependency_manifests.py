"""Vercel installs from pyproject.toml when it declares [project]; CI and local
dev use requirements.txt. If they drift, production runs different versions
than the tests did. This test makes drift a failing build."""

import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def _norm(spec: str) -> str:
    return spec.strip().replace(" ", "").lower()


def test_pyproject_dependencies_match_requirements_txt():
    requirements = {
        _norm(line)
        for line in (BACKEND / "requirements.txt").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]
    assert {_norm(d) for d in project["dependencies"]} == requirements


def test_every_dependency_is_pinned():
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text())["project"]
    assert all("==" in d for d in project["dependencies"])
