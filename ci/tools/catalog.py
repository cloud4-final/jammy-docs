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


@dataclass
class Lane:
    id: str
    repo: str
    paths: list[str]
    state: str
    since: str


def read_catalog(path):
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("expected version 1")
    return data


def validate_entry(entry, seen, pattern, states):
    if not re.fullmatch(pattern, entry.id) or entry.id in seen:
        raise ValueError(f"invalid or duplicate id: {entry.id}")
    if entry.state not in states:
        raise ValueError(f"{entry.id}: invalid state")
    if not isinstance(entry.paths, list) or any(not isinstance(x, str) or not x for x in entry.paths):
        raise ValueError(f"{entry.id}: invalid path list")
    entry.since = date.fromisoformat(str(entry.since)).isoformat()
    seen.add(entry.id)


def load_catalog(path: Path) -> list[Check]:
    try:
        data = read_catalog(path)
        if not isinstance(data.get("checks"), list):
            raise ValueError("checks must be a list")
        checks = []
        seen = set()
        for entry in data["checks"]:
            check = Check(**entry)
            validate_entry(check, seen, r"CI-[0-9]{3}", ("candidate", "warn", "block"))
            for value in (check.title, check.run, check.fix):
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"{check.id}: missing text field")
            if not isinstance(check.repos, list) or any(not isinstance(x, str) or not x for x in check.repos):
                raise ValueError(f"{check.id}: invalid repo list")
            script = PurePosixPath(check.run)
            if not check.repos or script.parts[:2] != ("ci", "checks") or ".." in script.parts:
                raise ValueError(f"{check.id}: invalid repo or script")
            if check.origin["type"] not in ("incident", "ai-review", "revert", "review"):
                raise ValueError(f"{check.id}: invalid origin type")
            for key in ("ref", "summary"):
                if not isinstance(check.origin[key], str) or not check.origin[key].strip():
                    raise ValueError(f"{check.id}: invalid origin {key}")
            checks.append(check)
        return checks
    except (OSError, yaml.YAMLError, ValueError, TypeError, KeyError) as exc:
        raise CatalogError(f"{path}: {exc}") from exc


def load_lanes(path: Path) -> list[Lane]:
    try:
        entries = read_catalog(path).get("lanes", [])
        if not isinstance(entries, list):
            raise ValueError("lanes must be a list")
        lanes = []
        seen = set()
        for entry in entries:
            lane = Lane(**entry)
            validate_entry(lane, seen, r"DEPLOY-[a-z0-9]+(?:-[a-z0-9]+)*", ("manual", "auto"))
            if not isinstance(lane.repo, str) or not lane.repo.strip() or not lane.paths:
                raise ValueError(f"{lane.id}: missing repo or paths")
            lanes.append(lane)
        return lanes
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
