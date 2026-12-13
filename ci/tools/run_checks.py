"""Run matching checks within the caller checkout."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from .catalog import CatalogError, applicable, load_catalog
else:
    from catalog import CatalogError, applicable, load_catalog


def evaluate(check, repo_root, changed_file, base, docs_root):
    env = dict(os.environ, JAMMY_DOCS=str(docs_root), BASE_SHA=base,
               CHANGED_FILES=str(changed_file), CHECK_ID=check.id)
    try:
        proc = subprocess.run([docs_root / check.run], cwd=repo_root, env=env,
                              timeout=300, capture_output=True, text=True, errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "error", str(exc)
    if proc.returncode == 0:
        return "pass", ""
    if proc.returncode == 1:
        return "violation", proc.stdout.strip()
    return "error", f"exit {proc.returncode}"


def annotate(check, result, detail):
    kind = "notice"
    message = result
    if result != "skipped":
        message += f" state={check.state}"
    if result in ("violation", "error"):
        kind = "error" if check.state == "block" else "warning"
        message += f": {detail}"
    message = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::{kind} title={check.id}::{message}")


def run(checks, repo, changed, base, docs_root):
    results = []
    failed = False
    with TemporaryDirectory() as tmp:
        changed_file = Path(tmp) / "changed.txt"
        changed_file.write_text("".join(f"{path}\n" for path in changed))
        for check, matches in applicable(checks, repo, changed):
            result, detail = ("skipped", "")
            if matches:
                result, detail = evaluate(check, Path.cwd(), changed_file, base, docs_root.resolve())
            annotate(check, result, detail)
            results.append(dict(id=check.id, state=check.state, result=result))
            failed |= check.state == "block" and result in ("violation", "error")
    Path("ladder-results.json").write_text(json.dumps(results, indent=2) + "\n")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--changed", type=Path, required=True)
    parser.add_argument("--base", required=True)
    args = parser.parse_args()
    try:
        checks = load_catalog(args.catalog)
    except CatalogError as exc:
        parser.exit(2, f"{exc}\n")
    return run(checks, args.repo, args.changed.read_text().splitlines(),
               args.base, args.catalog.resolve().parents[1])


if __name__ == "__main__":
    raise SystemExit(main())
