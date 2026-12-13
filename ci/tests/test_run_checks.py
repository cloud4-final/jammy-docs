import json
from pathlib import Path

import pytest

from ci.tools.catalog import Check
from ci.tools.run_checks import run


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    docs = Path(__file__).parent / "fixtures"
    return docs


def invoke(docs, number, state, script, changed=("a.go",)):
    check = Check(f"CI-{number}", "Test", state, ["repo"], ["*.go"], f"ci/checks/{script}.sh",
                  {}, "Fix", "2026-12-13")
    return run([check], "repo", list(changed), "base", docs)


def test_warn_violation_passes_job(sample, capsys):
    assert invoke(sample, 901, "warn", "fail") == 0
    assert "::warning title=CI-901::violation state=warn" in capsys.readouterr().out


def test_block_violation_fails_job(sample, capsys):
    assert invoke(sample, 902, "block", "fail") == 1
    assert "::error title=CI-902::violation state=block" in capsys.readouterr().out


def test_pass_emits_notice(sample, capsys):
    assert invoke(sample, 903, "warn", "pass") == 0
    assert "::notice title=CI-903::pass state=warn" in capsys.readouterr().out


def test_skip_when_no_matching_paths(sample, capsys):
    assert invoke(sample, 903, "warn", "fail", ["README.md"]) == 0
    assert "::notice title=CI-903::skipped" in capsys.readouterr().out


def test_missing_script_is_tool_error(sample, capsys):
    assert invoke(sample, 904, "warn", "absent") == 0
    assert "::warning title=CI-904::error state=warn" in capsys.readouterr().out


def test_block_tool_error_fails_job(sample):
    assert invoke(sample, 904, "block", "boom") == 1


def test_results_json_written(sample):
    assert invoke(sample, 903, "warn", "pass") == 0
    assert json.loads(Path("ladder-results.json").read_text()) == [
        {"id": "CI-903", "state": "warn", "result": "pass"}
    ]
