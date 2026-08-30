from __future__ import annotations

import json
import os
import filecmp
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from gymkhana_overlay.domain.models import Project


def load_project(project_path: Path) -> Project:
    path = Path(project_path)
    with path.open("r", encoding="utf-8") as project_file:
        return Project.model_validate(json.load(project_file))


def save_project(project: Project, project_path: Path) -> None:
    path = Path(project_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = project.model_dump_json(indent=2) + "\n"
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_file.write(payload)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
            temporary_path = Path(temporary_file.name)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def resolve_project_asset(project_path: Path, relative_asset_path: str) -> Path:
    project_directory = Path(project_path).resolve().parent
    candidate = (project_directory / Path(relative_asset_path)).resolve()
    if candidate != project_directory and project_directory not in candidate.parents:
        raise ValueError("Project asset path escapes the project directory.")
    return candidate


def copy_asset_into_project(
    source_path: Path,
    project_path: Path,
    *,
    subdirectory: str = "assets",
) -> str:
    """Copy an asset beside a project and return its portable relative path."""
    source = Path(source_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    project_directory = Path(project_path).resolve().parent
    destination_directory = project_directory / subdirectory if subdirectory else project_directory
    destination_directory.mkdir(parents=True, exist_ok=True)
    destination = destination_directory / source.name
    if source != destination.resolve():
        if destination.is_file() and filecmp.cmp(source, destination, shallow=False):
            return destination.relative_to(project_directory).as_posix()
        counter = 1
        while destination.exists():
            candidate = destination_directory / f"{source.stem}_{counter}{source.suffix}"
            if candidate.is_file() and filecmp.cmp(source, candidate, shallow=False):
                return candidate.relative_to(project_directory).as_posix()
            destination = candidate
            counter += 1
        shutil.copy2(source, destination)
    return destination.relative_to(project_directory).as_posix()
