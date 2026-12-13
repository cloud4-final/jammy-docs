from collections import Counter
from pathlib import Path

from ci.tools.catalog import load_catalog
from ci.tools.rules_md import render


def test_rules_md_up_to_date():
    checks = load_catalog(Path("ci/catalog.yaml"))
    assert Path("ci/RULES.md").read_text() == render(checks)


def test_annotation_budget():
    checks = load_catalog(Path("ci/catalog.yaml"))
    counts = Counter(repo for check in checks for repo in check.repos)
    assert all(count <= 10 for count in counts.values()), counts
