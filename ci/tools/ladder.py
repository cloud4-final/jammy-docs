"""Report check evidence and open eligible transitions from a local checkout."""
import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

if __package__:
    from .catalog import Check, Lane, load_catalog, load_lanes, path_matches
    from .rules_md import render
else:
    from catalog import Check, Lane, load_catalog, load_lanes, path_matches
    from rules_md import render

ROOT = Path(__file__).resolve().parents[2]
DOCS_REPO = "cloud4-final/jammy-docs"
FP_LABEL = "ci:false-positive"
FP_COMMENT = re.compile(r"^ci:false-positive (CI-[0-9]{3}) (.+)$")
ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
MONITORING_CONTEXTS = ("flux/monitoring/site-a", "flux/monitoring/site-b")


@dataclass
class Evidence:
    id: str
    runs: int = 0
    catches: list[str] = field(default_factory=list)
    false_positives: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class LaneEvidence:
    deploys: int = 0
    consecutive_success: int = 0
    failures: list[str] = field(default_factory=list)


class ApiError(RuntimeError):
    def __init__(self, endpoint, status=None):
        super().__init__(endpoint)
        self.status = status


@lru_cache(maxsize=None)
def gh_api(endpoint):
    paginated = "per_page=" in endpoint
    args = ["gh", "api", endpoint]
    if paginated:
        args += ["--paginate", "--slurp"]
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode:
        status = re.search(r"\(HTTP ([0-9]+)\)", proc.stderr)
        raise ApiError(endpoint, int(status[1]) if status else None)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ApiError(endpoint) from exc


def rows(pages):
    return (item for page in pages for item in page)


def has_fp_label(repo, gh, notes):
    try:
        gh(f"repos/cloud4-final/{repo}/labels/{quote(FP_LABEL, safe='')}")
        return True
    except ApiError as exc:
        message = "FP label missing" if exc.status == 404 else "FP label API error"
        notes.append(f"{repo}: {message}")
        return False


def annotation(repo, pr, check, gh):
    endpoint = f"repos/cloud4-final/{repo}"
    pages = gh(f"{endpoint}/commits/{pr['head']['sha']}/check-runs?filter=latest&per_page=100")
    runs = [run for page in pages for run in page["check_runs"]
            if run["name"].startswith("ladder-checks")]
    if not runs:
        return None
    latest = max(runs, key=lambda run: run["id"])
    annotations = gh(f"{endpoint}/check-runs/{latest['id']}/annotations?per_page=100")
    return next((item["message"] for item in rows(annotations) if item["title"] == check.id), "")


def collect(check: Check, gh=gh_api) -> Evidence:
    ev = Evidence(check.id)
    for repo in check.repos:
        fp_enabled = has_fp_label(repo, gh, ev.notes)
        if check.state == "candidate":
            continue
        endpoint = f"repos/cloud4-final/{repo}"
        try:
            prs = gh(f"{endpoint}/pulls?state=closed&per_page=100")
        except ApiError:
            ev.notes.append(f"{repo}: PR API error")
            continue
        seen = set()
        for pr in rows(prs):
            number = pr["number"]
            merged_at = pr.get("merged_at")
            if not merged_at or merged_at[:10] <= check.since or number in seen:
                continue
            seen.add(number)
            ref = f"{repo}#{number}"
            try:
                message = annotation(repo, pr, check, gh)
                if message is None:
                    ev.notes.append(f"{ref}: ladder-checks run missing")
                    continue
                violation = message.startswith(f"violation state={check.state}: ")
                if message != f"pass state={check.state}" and not violation:
                    continue
                ev.runs += 1
                if not violation:
                    continue
                ev.catches.append(ref)
                if not fp_enabled or FP_LABEL not in {label["name"] for label in pr["labels"]}:
                    continue
                comments = gh(f"{endpoint}/issues/{number}/comments?per_page=100")
                for comment in rows(comments):
                    match = FP_COMMENT.fullmatch(comment.get("body") or "")
                    if match and match[1] == check.id and comment.get("author_association") in ASSOCIATIONS:
                        ev.false_positives.append(ref)
                        break
            except ApiError:
                ev.notes.append(f"{ref}: evidence API error")
    return ev


def decide(check: Check, ev: Evidence) -> str | None:
    if check.state == "block" and ev.false_positives:
        return "warn"
    if (check.state == "warn" and ev.runs >= 10 and ev.catches and not ev.false_positives
            and not any("API error" in note for note in ev.notes)):
        return "block"
    return None


def collect_lane(lane: Lane, gh=gh_api) -> LaneEvidence:
    ev = LaneEvidence()
    endpoint = f"repos/cloud4-final/{lane.repo}"
    # GitHub returns merged_at in UTC.
    prs = {
        pr["number"]: pr for pr in rows(gh(f"{endpoint}/pulls?state=closed&per_page=100"))
        if pr.get("merged_at") and pr["merged_at"][:10] >= lane.since
    }
    for pr in sorted(prs.values(), key=lambda pr: (pr["merged_at"], pr["number"])):
        number = pr["number"]
        files = gh(f"{endpoint}/pulls/{number}/files?per_page=100")
        if not any(path_matches(path, pattern)
                   for item in rows(files)
                   for path in (item["filename"], item.get("previous_filename", item["filename"]))
                   for pattern in lane.paths):
            continue
        sha = pr["merge_commit_sha"]
        statuses = gh(f"{endpoint}/commits/{sha}/statuses?per_page=100")
        latest = {}
        for status in rows(statuses):
            # The statuses endpoint lists the most recent status first.
            latest.setdefault(status["context"], status["state"])
        site_states = [latest.get(context) for context in MONITORING_CONTEXTS]
        if any(state in ("failure", "error") for state in site_states):
            ev.failures.append(f"{lane.repo}#{number}")
            ev.consecutive_success = 0
        elif all(state == "success" for state in site_states):
            ev.deploys += 1
            ev.consecutive_success += 1
    return ev


def decide_lane(lane: Lane, ev: LaneEvidence) -> str | None:
    if lane.state == "manual" and ev.consecutive_success >= 5:
        return "auto"
    if lane.state == "auto" and ev.failures:
        return "manual"
    return None


def report_lanes(lanes, gh=gh_api):
    if not lanes:
        return
    print("\n## 배포 lane\n")
    for lane in lanes:
        try:
            ev = collect_lane(lane, gh)
        except ApiError:
            print(f"{lane.id}: {lane.state}, GitHub API 조회 오류")
            continue
        statuses = "none yet (token pending)"
        if ev.deploys or ev.failures:
            statuses = f"{ev.deploys} success, {len(ev.failures)} failure"
        print(f"{lane.id}: {lane.state}, {ev.consecutive_success}/5 consecutive, statuses: {statuses}")
        if ev.failures:
            print(f"- 실패 PR: {', '.join(ev.failures)}")
        new_state = decide_lane(lane, ev)
        if new_state:
            print(f"- 전환 조건 충족: {lane.state} → {new_state}")


def replay_counts(root=ROOT):
    counts = defaultdict(lambda: defaultdict(int))
    for path in sorted((root / "ci/replay").glob("*.md")):
        for line in path.read_text().splitlines():
            if not line.startswith("|"):
                continue
            columns = [value.strip() for value in line.strip("|").split("|")]
            if len(columns) == 4 and re.fullmatch(r"CI-[0-9]{3}", columns[2]):
                counts[columns[2]][columns[3].split()[0]] += 1
    return counts


def replay_display(counts):
    total = sum(counts.values())
    return (f"{total} (pass {counts.get('pass', 0)}, violation {counts.get('violation', 0)}, "
            f"skipped {counts.get('skipped', 0)}, error {counts.get('error', 0)})")


def render_pr(check, ev, new_state, replay=None):
    return (ROOT / "ci/templates/promotion.md").read_text().format(
        id=check.id, title=check.title, old=check.state, new=new_state,
        origin=check.origin["ref"], summary=check.origin["summary"], fix=check.fix,
        repos=", ".join(check.repos), paths=", ".join(check.paths) or "전체 경로",
        runs=ev.runs, catches=", ".join(ev.catches) or "0",
        false_positives=", ".join(ev.false_positives) or "0", replay=replay or "0",
    )


def _replace_entry_fields(text: str, entry_id: str, updates: dict[str, str]) -> str:
    lines = text.splitlines(keepends=True)
    header = re.compile(
        rf"^(?P<indent>[ ]*)-[ \t]+id:[ \t]*(?P<q>['\"]?){re.escape(entry_id)}(?P=q)[ \t]*(?:#.*)?\r?\n?$"
    )
    start = next((idx for idx, line in enumerate(lines) if header.match(line)), None)
    if start is None:
        raise ValueError(f"{entry_id}: entry not found in catalog")
    indent = header.match(lines[start]).group("indent")
    key_indent = f"{indent}  "
    end = next(
        (
            idx
            for idx in range(start + 1, len(lines))
            if re.match(rf"^{re.escape(indent)}-[ \t]+", lines[idx])
            or re.match(r"^[A-Za-z0-9_-]+:", lines[idx])
        ),
        len(lines),
    )
    seen = set()
    field_re = re.compile(
        rf"^({re.escape(key_indent)}({'|'.join(map(re.escape, updates))}):[ \t]*)([^#\r\n]*?)([ \t]*(?:#[^\r\n]*)?\r?\n?)$"
    )
    for idx in range(start + 1, end):
        match = field_re.match(lines[idx])
        if not match:
            continue
        key = match.group(2)
        if key in seen:
            raise ValueError(f"{entry_id}: duplicate {key} field")
        seen.add(key)
        lines[idx] = f"{match.group(1)}{updates[key]}{match.group(4)}"
    if seen != set(updates):
        missing = sorted(set(updates) - seen)
        raise ValueError(f"{entry_id}: missing fields {missing}")
    return "".join(lines)


def transition(root, check, new_state, since):
    catalog = root / "ci/catalog.yaml"
    current = next((item for item in load_catalog(catalog) if item.id == check.id), None)
    if current is None or current.state != check.state or current.since != check.since:
        raise ValueError(f"{check.id}: catalog changed while preparing transition")
    original = catalog.read_text()
    updated = _replace_entry_fields(original, check.id, {"state": new_state, "since": since})
    catalog.write_text(updated)
    try:
        checks = load_catalog(catalog)
    except Exception:
        catalog.write_text(original)
        raise
    (root / "ci/RULES.md").write_text(render(checks))


def command(*args, cwd=ROOT):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def open_pr(check, ev, new_state, replay):
    branch = f"ci/ladder/{check.id.lower()}-{check.state}-to-{new_state}"
    existing = json.loads(command("gh", "pr", "list", "-R", DOCS_REPO,
                                  "--head", branch, "--base", "main", "--state", "open", "--json", "url"))
    if existing:
        return existing[0]["url"]
    with TemporaryDirectory() as directory:
        worktree = Path(directory) / "transition"
        command("git", "worktree", "add", "--detach", str(worktree), "origin/main")
        try:
            since = datetime.now(timezone.utc).date().isoformat()
            transition(worktree, check, new_state, since)
            command("git", "add", "ci/catalog.yaml", "ci/RULES.md", cwd=worktree)
            command("git", "commit", "-m", f"chore(ci): transition {check.id} to {new_state}", cwd=worktree)
            ref = f"refs/heads/{branch}"
            command("git", "push", f"--force-with-lease={ref}:", "origin", f"HEAD:{ref}", cwd=worktree)
            try:
                body = Path(directory) / "body.md"
                body.write_text(render_pr(check, ev, new_state, replay))
                return command("gh", "pr", "create", "-R", DOCS_REPO, "--base", "main", "--head", branch,
                               "--title", f"{check.id} 검사 상태 변경 ({check.state} → {new_state})",
                               "--body-file", str(body), cwd=worktree)
            except subprocess.CalledProcessError:
                head = command("git", "rev-parse", "HEAD", cwd=worktree)
                command("git", "push", f"--force-with-lease={ref}:{head}", "origin", f":{ref}", cwd=worktree)
                raise
        finally:
            command("git", "worktree", "remove", "--force", str(worktree))


def report(entries, gh=gh_api):
    print("## 검사별 근거\n")
    print("| 검사 | 상태 | 실행 | 적발 | 오탐 | replay |")
    print("| --- | --- | ---: | ---: | ---: | --- |")
    for check, ev, replay in entries:
        print(f"| {check.id} | {check.state} | {ev.runs} | {len(ev.catches)} | "
              f"{len(ev.false_positives)} | {replay} |")
    print("\nParts B의 첫 연결 PR에서 실제 Actions annotation 집계를 검증할 예정입니다. "
          "(unverified on real Actions)")
    print("\n## 열린 후보 제안\n")
    try:
        issues = gh(f"repos/{DOCS_REPO}/issues?state=open&labels=ci%3Acandidate&per_page=100")
        candidates = [issue for issue in rows(issues) if "pull_request" not in issue]
        for issue in candidates:
            print(f"- [#{issue['number']}]({issue['html_url']})")
        if not candidates:
            print("열린 후보 제안 없음")
    except ApiError:
        print("후보 제안 조회 오류")
    notes = sorted({note for _, ev, _ in entries for note in ev.notes})
    if notes:
        print("\n## 조회 상태\n")
        for note in notes:
            print(f"- {note}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--open-prs", action="store_true")
    args = parser.parse_args()
    if args.open_prs and os_env_actions():
        parser.error("--open-prs is local-only")
    if args.open_prs:
        command("git", "fetch", "origin", "main")
        with TemporaryDirectory() as directory:
            catalog = Path(directory) / "catalog.yaml"
            catalog.write_text(command("git", "show", "origin/main:ci/catalog.yaml"))
            checks = load_catalog(catalog)
            lanes = load_lanes(catalog)
    else:
        catalog = ROOT / "ci/catalog.yaml"
        checks = load_catalog(catalog)
        lanes = load_lanes(catalog)
    counts = replay_counts()
    entries = [(check, collect(check), replay_display(counts[check.id])) for check in checks]
    report(entries)
    report_lanes(lanes)
    if args.open_prs:
        if lanes:
            print("배포 lane 전환 PR 생성은 Flux GitHub token 도입 이후로 보류합니다.")
        for check, ev, replay in entries:
            new_state = decide(check, ev)
            if new_state:
                print(open_pr(check, ev, new_state, replay))


def os_env_actions():
    import os
    return os.environ.get("GITHUB_ACTIONS") == "true"


if __name__ == "__main__":
    main()
