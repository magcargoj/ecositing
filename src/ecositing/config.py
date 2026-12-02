"""Configuration loading for region YAML files."""

from __future__ import annotations

from pathlib import Path

import yaml

from ecositing.models import AppConfig


def load_config(config_path: str | Path) -> tuple[AppConfig, Path]:
    """Load an AppConfig YAML file and return (config, repo_root)."""
    path = Path(config_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    config = AppConfig.model_validate(raw)
    # Convention: configs live in <repo_root>/configs/<name>.yaml
    repo_root = path.parent.parent if path.parent.name == "configs" else path.parent
    return config, repo_root
