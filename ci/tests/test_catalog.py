from dataclasses import replace

import pytest
import yaml

from ci.tools.catalog import CatalogError, applicable, load_catalog


@pytest.fixture
def entry():
    return dict(id="CI-001", title="Migration", state="warn",
                repos=["jammy-application"], paths=["contracts/db/migrations/**"],
                run="ci/checks/CI-001.sh", origin=dict(type="review", ref="https://example.com", summary="Incident"),
                fix="Use CONCURRENTLY", since="2026-12-13")


def load(tmp_path, *entries):
    path = tmp_path / "catalog.yaml"
    path.write_text(yaml.safe_dump(dict(version=1, checks=list(entries))))
    return load_catalog(path)


def test_loads_valid_catalog(tmp_path, entry):
    assert load(tmp_path, entry)[0].id == "CI-001"


def test_rejects_unknown_state(tmp_path, entry):
    with pytest.raises(CatalogError):
        load(tmp_path, entry | {"state": "maybe"})


def test_rejects_duplicate_id(tmp_path, entry):
    with pytest.raises(CatalogError):
        load(tmp_path, entry, entry)


def test_rejects_missing_origin_ref(tmp_path, entry):
    del entry["origin"]["ref"]
    with pytest.raises(CatalogError):
        load(tmp_path, entry)


def test_applicable_excludes_candidate(tmp_path, entry):
    check, = load(tmp_path, entry)
    assert applicable([replace(check, state="candidate")], "jammy-application", []) == []


def test_applicable_glob_match(tmp_path, entry):
    checks = load(tmp_path, entry)
    assert applicable(checks, "jammy-application", ["contracts/db/migrations/0009_x.up.sql"]) == [(checks[0], True)]
    assert applicable(checks, "jammy-application", ["apps/a.go"]) == [(checks[0], False)]
