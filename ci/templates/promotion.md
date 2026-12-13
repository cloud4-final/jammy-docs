## 개요

{title} 검사 상태를 `{old}`에서 `{new}`로 변경합니다.
{summary} [출처]({origin})

## 변경 사항

- 검사 `{id}`의 상태와 근거 집계 시작일을 갱신하고 `ci/RULES.md`를 다시 생성합니다.
- 영향 저장소는 {repos}입니다.
- 검사 경로는 {paths}입니다.
- 수정 방법은 {fix}

## 검증

| runs | 적발 | 오탐 | replay |
| --- | --- | --- | --- |
| {runs} | {catches} | {false_positives} | {replay} |

## 참고

되돌릴 때 `ci/catalog.yaml`에 `state: {old}`를 설정하고 집계 시작일을 갱신합니다. `python ci/tools/rules_md.py`를 실행하고 두 파일을 같은 커밋에 넣습니다.
