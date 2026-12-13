from dataclasses import replace
import difflib
from pathlib import Path

import pytest

from ci.tools.catalog import CatalogError, Check, load_catalog
from ci.tools.ladder import Evidence, collect, decide, render_pr, transition
from ci.tools.rules_md import render


@pytest.fixture
def check():
    return Check("CI-001", "Example", "warn", ["example"], [], "ci/checks/CI-001.sh",
                 {"type": "review", "ref": "https://example.com", "summary": "Example"},
                 "Fix it", "2026-12-13")


def test_warn_to_block_when_thresholds_met(check):
    assert decide(check, Evidence(check.id, 10, ["#1"], [])) == "block"


def test_no_promotion_with_9_runs(check):
    assert decide(check, Evidence(check.id, 9, ["#1"], [])) is None


def test_fp_blocks_promotion(check):
    assert decide(check, Evidence(check.id, 10, ["#1"], ["#1"])) is None


def test_block_demoted_on_fp(check):
    assert decide(replace(check, state="block"), Evidence(check.id, 10, ["#1"], ["#1"])) == "warn"


def test_candidate_never_auto_promoted(check):
    assert decide(replace(check, state="candidate"), Evidence(check.id, 100, ["#1"], [])) is None


def test_render_pr_contains_origin_evidence_rollback(check):
    body = render_pr(check, Evidence(check.id, 10, ["#1"], []), "block")
    assert all(piece in body for piece in ("https://example.com", "| runs |", "state: warn"))


@pytest.fixture
def transition_catalog(tmp_path):
    (tmp_path / "ci").mkdir()
    catalog = tmp_path / "ci/catalog.yaml"
    fixture = Path(__file__).with_name("fixtures") / "ladder_catalog.yaml"
    catalog.write_text(fixture.read_text())
    return catalog


def test_transition_regenerates_rules(tmp_path, transition_catalog):
    catalog = transition_catalog
    check = load_catalog(catalog)[0]
    transition(tmp_path, check, "warn", "2026-12-14")
    updated = load_catalog(catalog)
    assert updated[0].state == "warn"
    assert updated[0].since == "2026-12-14"
    assert (tmp_path / "ci/RULES.md").read_text() == render(updated)


def _changed_lines(before: str, after: str) -> tuple[list[str], list[str]]:
    diff = list(difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True), n=0
    ))
    removed = [line[1:] for line in diff if line.startswith("-") and not line.startswith("---")]
    added = [line[1:] for line in diff if line.startswith("+") and not line.startswith("+++")]
    return removed, added


def test_transition_changes_only_state_and_since_lines(tmp_path, transition_catalog):
    catalog = transition_catalog
    original = catalog.read_text()
    check = load_catalog(catalog)[0]
    assert check.id == "CI-001"
    transition(tmp_path, check, "warn", "2026-12-14")
    removed, added = _changed_lines(original, catalog.read_text())
    assert removed == ["    state: candidate\n", "    since: 2020-01-01\n"]
    assert added == ["    state: warn\n", "    since: 2026-12-14\n"]


def test_transition_last_check_preserves_lanes_and_rejects_stale_or_invalid(tmp_path, transition_catalog):
    catalog = transition_catalog
    original = catalog.read_text()
    last_check = load_catalog(catalog)[-1]
    assert last_check.id == "CI-004"

    with pytest.raises(ValueError, match="catalog changed"):
        transition(tmp_path, replace(last_check, state="warn"), "block", "2026-12-14")
    with pytest.raises(CatalogError):
        transition(tmp_path, last_check, "invalid", "2026-12-14")
    assert catalog.read_text() == original

    transition(tmp_path, last_check, "warn", "2026-12-14")
    removed, added = _changed_lines(original, catalog.read_text())
    assert removed == ["    state: candidate\n", "    since: 2020-01-01\n"]
    assert added == ["    state: warn\n", "    since: 2026-12-14\n"]


def test_collect_filters_stale_runs_and_dedupes_member_comments(check):
    repo = "repos/cloud4-final/example"
    def pr(number):
        return {"number": number, "merged_at": "2026-12-14T00:00:00Z",
                "head": {"sha": f"head{number}"}, "labels": [{"name": "ci:false-positive"}]}
    run = lambda n: {"id": n, "name": "ladder-checks / run"}
    def anno(message):
        return {"title": check.id, "message": message}
    member = {"body": "ci:false-positive CI-001 reason", "author_association": "MEMBER"}
    outsider = member | {"author_association": "NONE"}
    responses = {
        f"{repo}/labels/ci%3Afalse-positive": {"name": "ci:false-positive"},
        f"{repo}/pulls?state=closed&per_page=100": [[pr(1), pr(2)], [pr(3), pr(4)]],
        f"{repo}/commits/head1/check-runs?filter=latest&per_page=100": [{"check_runs": [run(1)]}],
        f"{repo}/commits/head2/check-runs?filter=latest&per_page=100": [{"check_runs": [run(2), run(20)]}],
        f"{repo}/commits/head3/check-runs?filter=latest&per_page=100": [{"check_runs": []}],
        f"{repo}/commits/head4/check-runs?filter=latest&per_page=100": [{"check_runs": [run(4)]}],
        f"{repo}/check-runs/1/annotations?per_page=100": [[anno("violation state=block: stale")]],
        f"{repo}/check-runs/20/annotations?per_page=100": [[], [anno("violation state=warn: current")]],
        f"{repo}/check-runs/4/annotations?per_page=100": [[anno("pass state=warn")]],
        f"{repo}/issues/2/comments?per_page=100": [[outsider], [member, member]],
    }
    ev = collect(check, responses.__getitem__)
    assert ev.runs == 2
    assert ev.catches == ev.false_positives == ["example#2"]
    assert any("example#3" in note for note in ev.notes)
