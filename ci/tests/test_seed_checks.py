import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("number,good,expected", [
    (1, True, 0), (1, False, 1), (2, True, 0), (2, False, 1),
    (3, True, 0), (3, False, 1), (3, None, 2), (4, True, 0), (4, False, 1),
])
def test_seed_check(tmp_path, number, good, expected):
    base = ""
    if number == 1:
        target = "contracts/db/migrations/0009_x.up.sql"
        content = f"CREATE INDEX {'CONCURRENTLY ' if good else ''}idx ON t(c);"
    elif number == 2:
        target = "apps/server.go"
        content = f'package main\nimport "net/http"\nvar s = &http.Server{{{"ReadHeaderTimeout: 1" if good else ""}}}'
    else:
        chart = tmp_path / "deploy/monitoring"
        (chart / "templates").mkdir(parents=True)
        metadata = "apiVersion: v2\nname: monitoring\nversion: "
        (chart / "Chart.yaml").write_text(metadata + "0.1.0\n")
        target = "deploy/monitoring/templates/x.yaml"
        if number == 3:
            for site in ("a", "b"):
                (chart / f"values-site-{site}.yaml").write_text("{}\n")
            content = """apiVersion: apps/v1
kind: Deployment
metadata:
  name: exporter
spec:
  replicas: 2
  template:
    metadata:
      labels:
        app: exporter
---
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: exporter
spec:
  selector:
    matchLabels:
      app: """ + ("exporter" if good else "different")
            if good is None:
                content = "{{ fail \"render failure\" }}"
        else:
            def git(*args):
                return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()
            git("init", "-q")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            if good:
                (chart / "Chart.yaml").write_text(metadata + "0.1.1\n")
            content = "{}"
    file = tmp_path / target
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content)
    changed = tmp_path / "changed.txt"
    changed.write_text(target + "\n")
    check_id = f"CI-{number:03}"
    proc = subprocess.run([ROOT / "ci/checks" / f"{check_id}.sh"], cwd=tmp_path,
                          env=dict(os.environ, JAMMY_DOCS=str(ROOT), BASE_SHA=base,
                                   CHANGED_FILES=str(changed), CHECK_ID=check_id),
                          capture_output=True, text=True)
    assert proc.returncode == expected, proc.stderr
    if expected == 1:
        assert proc.stdout.startswith(f"FAIL {check_id}:")
        assert "\nFix:" in proc.stdout and "\nWhy:" in proc.stdout
