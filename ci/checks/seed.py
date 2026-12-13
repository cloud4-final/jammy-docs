"""Implement the four initial candidate checks."""
import os
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT = Path(os.environ["JAMMY_DOCS"])
sys.path.insert(0, str(ROOT / "ci"))
from tools.catalog import load_catalog, path_matches

CHART = Path("deploy/monitoring")
VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
SQL = re.compile(
    r"--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|"
    r"(\$(?:[a-z_][a-z_0-9]*)?\$).*?\1|[a-z_][a-z_0-9$]*|[^\s]",
    re.I | re.S,
)


def migration_index(paths):
    for path in paths:
        if not path.endswith(".up.sql"):
            continue
        tokens = (match[0] for match in SQL.finditer(Path(path).read_text()))
        statement = []
        for token in tokens:
            if token.startswith(("--", "/*")):
                continue
            if len(statement) < 4:
                statement.append(token.upper())
            if token == ";":
                statement = []
            if statement[:2] == ["CREATE", "UNIQUE"]:
                prefix = statement[2:]
            elif statement[:1] == ["CREATE"]:
                prefix = statement[1:]
            else:
                continue
            if len(prefix) >= 2 and prefix[0] == "INDEX" and prefix[1] != "CONCURRENTLY":
                return f"{path}에서 CREATE INDEX CONCURRENTLY 필요"
    return None


def go_timeout(paths):
    source = ROOT / "ci/checks/ci002/main.go"
    output = subprocess.check_output(["go", "run", str(source), "--", *paths], text=True).splitlines()
    if output:
        return f"{', '.join(output)}의 http.Server에 ReadHeaderTimeout 필요"
    return None


def deployment_pdb(paths):
    if not (CHART / "Chart.yaml").is_file():
        return None
    for site in ("a", "b"):
        output = subprocess.check_output([
            "helm", "template", str(CHART), "-f", str(CHART / f"values-site-{site}.yaml")
        ], text=True)
        objects = [item for item in yaml.safe_load_all(output) if item]
        pdbs = [item for item in objects if item.get("kind") == "PodDisruptionBudget"]
        for deploy in objects:
            if deploy.get("kind") != "Deployment" or deploy["spec"].get("replicas", 1) < 2:
                continue
            metadata = deploy["metadata"]
            labels = deploy["spec"]["template"]["metadata"].get("labels", {})
            for pdb in pdbs:
                selector = pdb["spec"].get("selector") or {}
                match_labels = selector.get("matchLabels") or {}
                if (pdb["metadata"].get("namespace", "default") == metadata.get("namespace", "default")
                        and not selector.get("matchExpressions")
                        and (match_labels or selector == {} and pdb["spec"].get("selector") == {}
                             and pdb.get("apiVersion") == "policy/v1")
                        and match_labels.items() <= labels.items()):
                    break
            else:
                return f"site-{site} Deployment {metadata['name']}에 일치하는 PDB 필요"
    return None


def version_key(document):
    version = yaml.safe_load(document)["version"]
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError("invalid chart SemVer")
    major, minor, patch, prerelease = match.groups()
    parts = []
    for identifier in prerelease.split(".") if prerelease else []:
        if identifier.isdigit():
            if len(identifier) > 1 and identifier.startswith("0"):
                raise ValueError("invalid numeric prerelease identifier")
            parts.append((0, int(identifier)))
        else:
            parts.append((1, identifier))
    return int(major), int(minor), int(patch), prerelease is None, parts


def chart_version(paths):
    base = os.environ["BASE_SHA"]
    relative = str(CHART / "Chart.yaml")
    files = subprocess.check_output(["git", "ls-tree", "--name-only", base, "--", relative], text=True)
    if not files:
        return None
    previous = subprocess.check_output(["git", "show", f"{base}:{relative}"], text=True)
    if version_key(Path(relative).read_text()) <= version_key(previous):
        return "monitoring Chart.yaml의 version 증가 필요"
    return None


def main():
    functions = dict(zip(
        ("CI-001", "CI-002", "CI-003", "CI-004"),
        (migration_index, go_timeout, deployment_pdb, chart_version),
    ))
    try:
        check_id = os.environ["CHECK_ID"]
        check = next(item for item in load_catalog(ROOT / "ci/catalog.yaml") if item.id == check_id)
        paths = [path for path in Path(os.environ["CHANGED_FILES"]).read_text().splitlines()
                 if any(path_matches(path, glob) for glob in check.paths)]
        problem = functions[check_id](paths) if paths else None
        if problem:
            print(f"FAIL {check_id}: {problem}\nFix: {check.fix}\nWhy: {check.origin['ref']}")
            return 1
        return 0
    except (OSError, TypeError, ValueError, KeyError, StopIteration, subprocess.SubprocessError, yaml.YAMLError):
        print("검사 입력 또는 도구 실행 오류", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
