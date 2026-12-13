from pathlib import Path
import re

import yaml


def test_workflow_shape():
    directory = Path(".github/workflows")
    checks = yaml.load((directory / "ci-checks.yml").read_text(), Loader=yaml.BaseLoader)
    assert checks["on"]["workflow_call"]["inputs"]["repo"] == {"required": "true", "type": "string"}
    for path in directory.glob("ci-*.yml"):
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        for job in workflow["jobs"].values():
            assert job.get("permissions", workflow.get("permissions")) == {"contents": "read"}
            for step in job["steps"]:
                if "uses" in step:
                    assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"])
                assert "${{" not in step.get("run", "")
