"""Generate the human-readable list of active checks."""
from pathlib import Path

if __package__:
    from .catalog import load_catalog
else:
    from catalog import load_catalog


def render(checks):
    lines = ["# 활성 CI 규칙", "", "`python ci/tools/rules_md.py`로 생성합니다.", ""]
    for state, heading in (("block", "차단"), ("warn", "경고")):
        lines += [f"## {heading}", ""]
        enabled = [check for check in checks if check.state == state]
        if not enabled:
            lines += ["등록된 검사 없음", ""]
        for check in enabled:
            lines.append(f"- **{check.id} {check.title}**. {check.fix} [출처]({check.origin['ref']})")
        if enabled:
            lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    ci_root = Path(__file__).resolve().parents[1]
    (ci_root / "RULES.md").write_text(render(load_catalog(ci_root / "catalog.yaml")))
