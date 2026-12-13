# CI 신뢰 사다리

[`catalog.yaml`](catalog.yaml)에 검사 상태, 대상 저장소와 파일, 출처, 수정 방법, 근거 집계 시작일을 등록합니다. [활성 CI 규칙](RULES.md)은 이 파일에서 생성합니다.

| 상태 | 동작 | 다음 단계 |
| --- | --- | --- |
| 후보 (`candidate`) | 과거 PR replay로 검사 결과를 확인합니다. | 검토한 사람이 PR로 경고 전환 |
| 경고 (`warn`) | 위반과 도구 오류를 annotation으로 남기고 job을 통과시킵니다. | 해당 상태에서 검사 대상 파일을 바꾼 merged PR 10건 이상, 오탐 0건, 적발 1건 이상이면 차단 승격 PR 대상 |
| 차단 (`block`) | 위반 또는 도구 오류 시 job이 실패합니다. | 오탐 1건이면 경고 강등 PR 대상 |

근거는 `since` 이후 merge된 PR의 head에서 최신 `ladder-checks` check run을 조회해 계산합니다. 현재 단계와 일치하는 통과·위반 annotation을 PR당 한 번 집계합니다. replay는 [참고 결과](replay/2026-12-13.md)에 기록합니다. 실제 Actions API 집계는 Part B의 첫 연결 PR에서 검증합니다.

## 오탐 표시

위반 annotation이 남은 PR에 `ci:false-positive` label을 붙이고 PR 대화에 `ci:false-positive CI-001 정상인 이유` 형식으로 댓글을 작성합니다. 저장소의 OWNER, MEMBER 또는 COLLABORATOR가 단 댓글을 검사별로 PR당 한 번 집계합니다.

## 후보 제안 및 상태 변경

**CI 후보 검사** 이슈 양식에 사건 링크, 반복 여부, 기계 판정 기준, 제안 검사 내용을 기록합니다. 열린 제안과 replay 건수는 주간 및 수동 실행 보고서에 표시됩니다.

- 보고서 확인은 `python ci/tools/ladder.py --report`로 실행합니다.
- 조건을 충족한 승격·강등 PR 생성은 로컬에서 `python ci/tools/ladder.py --open-prs`로 실행합니다.
- 수동 전환 또는 롤백은 `ci/catalog.yaml`의 `state`와 `since`를 수정하고 `python ci/tools/rules_md.py`로 문서를 재생성합니다. 두 파일을 같은 커밋에 넣어 PR을 엽니다.

## 배포 lane (`lanes:`)

배포 lane은 저장소와 경로별로 merge commit의 배포 결과를 집계합니다. `DEPLOY-monitoring`은 `jammy-k8s`의 `deploy/monitoring/**`를 변경하고 `since` 날짜의 00:00 UTC부터 merge된 PR을 merge 순서로 확인합니다.

- Site A와 Site B가 모두 `success`이면 성공 1건을 집계합니다. 어느 한 사이트라도 `failure` 또는 `error`이면 실패로 기록하고 연속 성공을 0으로 초기화합니다. 그 외 미보고·대기 상태는 건너뜁니다.
- 연속 5회 성공하면 `manual`에서 `auto`로 전환할 수 있습니다. `auto` 상태에서 `since` 이후 실패가 1건이라도 발생하면 `manual`로 전환합니다.
- Flux가 commit status를 기록하려면 GitHub token이 필요합니다. 현재 전환 조건은 보고서에 표시되며, 전환 PR 자동 생성과 GitHub Actions automerge workflow는 다음 단계에서 도입합니다.

## 검사 추가

검사는 호출 저장소 루트에서 실행합니다. 변경 파일 목록은 `CHANGED_FILES`, 비교 기준은 `BASE_SHA`, 검사 ID는 `CHECK_ID`, 공용 코드 경로는 `JAMMY_DOCS`로 받습니다. 종료 코드 0은 통과, 1은 위반, 2는 도구 오류를 뜻합니다. 위반에는 `FAIL <id>`, `Fix`, `Why`를 출력합니다.

GitHub Actions의 step당 notice, warning, error 보관 한도는 각각 10개입니다. 실행기는 검사마다 annotation 하나를 남기고, 테스트는 저장소당 후보를 포함한 검사 수를 10개로 제한합니다.
