"""Load and validate the CI check catalog."""
from dataclasses import dataclass
from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
import re

import yaml


class CatalogError(ValueError):
    pass


@dataclass
class Check:
    id: str
    title: str
    state: str
    repos: list[str]
    paths: list[str]
    run: str
    origin: dict
    fix: str
    since: str


def load_catalog(path: Path) -> list[Check]:
    try:
        data = yaml.safe_load(path.read_text())
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("expected version 1")
        if not isinstance(data.get("checks"), list):
            raise ValueError("checks must be a list")
        checks = []
        seen = set()
        for entry in data["checks"]:
            check = Check(**entry)
            if not re.fullmatch(r"CI-[0-9]{3}", check.id) or check.id in seen:
                raise ValueError(f"invalid or duplicate id: {check.id}")
            if check.state not in ("candidate", "warn", "block"):
                raise ValueError(f"{check.id}: invalid state")
            for value in (check.title, check.run, check.fix):
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{check.id}: missing text field")
            for values in (check.repos, check.paths):
                if not isinstance(values, list) or any(not isinstance(x, str) or not x for x in values):
                    raise ValueError(f"{check.id}: invalid repo or path list")
            script = PurePosixPath(check.run)
            if not check.repos or script.parts[:2] != ("ci", "checks") or ".." in script.parts:
                raise ValueError(f"{check.id}: invalid repo or script")
            if check.origin["type"] not in ("incident", "ai-review", "revert", "review"):
                raise ValueError(f"{check.id}: invalid origin type")
            for key in ("ref", "summary"):
                if not isinstance(check.origin[key], str) or not check.origin[key].strip():
                    raise ValueError(f"{check.id}: invalid origin {key}")
            check.since = date.fromisoformat(str(check.since)).isoformat()
            seen.add(check.id)
            checks.append(check)
        return checks
    except (OSError, yaml.YAMLError, ValueError, TypeError, KeyError) as exc:
        raise CatalogError(f"{path}: {exc}") from exc


def path_matches(path: str, pattern: str) -> bool:
    def match(parts, patterns):
        if not patterns:
            return not parts
        if patterns[0] == "**":
            return match(parts, patterns[1:]) or bool(parts and match(parts[1:], patterns))
        return bool(parts and fnmatchcase(parts[0], patterns[0]) and match(parts[1:], patterns[1:]))

    return match(path.split("/"), pattern.split("/"))


def applicable(checks: list[Check], repo: str, changed: list[str]) -> list[tuple[Check, bool]]:
    return [
        (check, not check.paths or any(path_matches(path, glob) for path in changed for glob in check.paths))
        for check in checks if repo in check.repos and check.state != "candidate"
    ]
