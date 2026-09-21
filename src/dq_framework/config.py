"""Loading & parsing of dataset validation config files (YAML).

A config file declares: where the data lives, which contract governs its
schema, and which row-level checks to run against it. Keeping this
declarative (rather than hand-writing Python for each dataset) is what lets
the same CLI validate any number of datasets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class CheckSpec:
    """One entry under `checks:` in a config file, before being instantiated."""

    type: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationConfig:
    """Fully parsed contents of a dataset validation config file."""

    dataset: str
    source: str
    contract: str | None
    row_count_bounds: dict[str, int] | None
    checks: list[CheckSpec]
    config_path: Path

    def resolve_path(self, relative: str) -> Path:
        """Resolve a path in the config relative to the config file's own directory,
        falling back to the current working directory if that doesn't exist.
        """
        candidate = (self.config_path.parent / relative).resolve()
        if candidate.exists():
            return candidate
        return Path(relative).resolve()


def load_config(path: str | Path) -> ValidationConfig:
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    checks_raw = raw.get("checks", []) or []
    checks = [
        CheckSpec(type=c["type"], params={k: v for k, v in c.items() if k != "type"})
        for c in checks_raw
    ]

    return ValidationConfig(
        dataset=raw["dataset"],
        source=raw["source"],
        contract=raw.get("contract"),
        row_count_bounds=raw.get("row_count_bounds"),
        checks=checks,
        config_path=path,
    )
