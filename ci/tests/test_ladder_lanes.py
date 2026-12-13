from dataclasses import replace
from pathlib import Path

from ci.tools.catalog import load_catalog, load_lanes
from ci.tools.ladder import LaneEvidence, collect_lane, decide_lane


LANE = load_lanes(Path("ci/catalog.yaml"))[0]


def collect(*statuses, order=None):
    prs = [
        {"number": number, "merged_at": f"2026-12-14T00:00:{number:02}Z",
         "merge_commit_sha": f"merge-{number}"}
        for number in (order or range(1, len(statuses) + 1))
    ]
    prs += [
        {"number": 80, "merged_at": "2026-12-13T23:59:59Z", "merge_commit_sha": "old"},
        {"number": 81, "merged_at": "2026-12-14T00:00:00Z", "merge_commit_sha": "unrelated"},
        {"number": 82, "merged_at": None, "merge_commit_sha": None},
    ]
    responses = {
        "pulls?state=closed&per_page=100": [prs[:2], prs[2:]],
        "pulls/81/files?per_page=100": [[{"filename": "deploy/helm/Chart.yaml"}]],
    }
    for number, sites in enumerate(statuses, 1):
        responses[f"pulls/{number}/files?per_page=100"] = [
            [{"filename": "README.md"}], [{"filename": "deploy/monitoring/templates/deployment.yaml"}],
        ]
        responses[f"commits/merge-{number}/statuses?per_page=100"] = [
            [{"context": f"flux/monitoring/site-{site}", "state": state}
             for site, state in zip("ab", sites) if state],
        ]

    def gh(endpoint):
        return responses[endpoint.removeprefix("repos/cloud4-final/jammy-k8s/")]

    return collect_lane(LANE, gh)


SUCCESS = ("success", "success")


def test_lane_promotes_after_5():
    assert decide_lane(LANE, collect(*([SUCCESS] * 4))) is None
    evidence = collect(("failure", "success"), *([SUCCESS] * 5))
    assert evidence == LaneEvidence(5, 5, ["jammy-k8s#1"])
    assert decide_lane(LANE, evidence) == "auto"


def test_lane_needs_both_sites():
    evidence = collect(SUCCESS, ("success", "pending"))
    assert evidence == LaneEvidence(1, 1, [])


def test_lane_demotes_on_failure():
    evidence = collect(SUCCESS, (None, "failure"), *([SUCCESS] * 5))
    assert decide_lane(replace(LANE, state="auto"), evidence) == "manual"
    assert decide_lane(replace(LANE, state="auto"), collect(SUCCESS)) is None


def test_lane_missing_status_not_counted():
    assert collect(SUCCESS, (), ("success", None), SUCCESS) == LaneEvidence(2, 2, [])


def test_lane_error_counts_as_failure():
    assert collect(SUCCESS, ("pending", "error")) == LaneEvidence(1, 0, ["jammy-k8s#2"])


def test_lane_sorted_by_merged_at():
    assert collect(SUCCESS, ("failure", "success"), SUCCESS, order=[2, 3, 1]) == (
        LaneEvidence(2, 1, ["jammy-k8s#2"])
    )


def test_load_catalog_ignores_lanes(tmp_path):
    path = tmp_path / "catalog.yaml"
    path.write_text("version: 1\nchecks: []\nlanes: [invalid]\n")
    assert load_catalog(path) == []
