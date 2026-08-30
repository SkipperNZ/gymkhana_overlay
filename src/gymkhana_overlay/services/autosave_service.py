from __future__ import annotations

import shutil
from pathlib import Path

from gymkhana_overlay.domain.models import Project
from gymkhana_overlay.services.project_service import save_project


def autosave_project(project: Project, project_path: Path) -> Path:
    """Save current project state and retain the previous JSON as a backup."""
    path = Path(project_path)
    backup = Path(f"{path}.bak")
    if path.is_file():
        shutil.copy2(path, backup)
    save_project(project, path)
    return backup
