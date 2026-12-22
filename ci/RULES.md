# 활성 CI 규칙

`python ci/tools/rules_md.py`로 생성합니다.

## 차단

등록된 검사 없음

## 경고

- **CI-001 Migration 인덱스의 CONCURRENTLY**. CREATE INDEX CONCURRENTLY로 변경합니다. [출처](https://github.com/cloud4-final/jammy-application/blob/main/contracts/db/migrations/0008_instruction_idempotency_key.up.sql)
- **CI-002 Go HTTP 서버의 헤더 읽기 타임아웃**. http.Server에 ReadHeaderTimeout을 설정합니다. [출처](https://github.com/cloud4-final/jammy-application/blob/main/docs/backend/FUNDAMENTALS.md)
- **CI-003 Monitoring Deployment의 PDB**. Pod label과 namespace가 일치하는 PDB를 추가합니다. [출처](https://github.com/cloud4-final/jammy-k8s/tree/main/deploy/monitoring/templates)
- **CI-004 Monitoring chart 버전 증가**. Chart.yaml의 version을 기준 버전보다 높입니다. [출처](https://github.com/cloud4-final/jammy-k8s/blob/main/deploy/monitoring/Chart.yaml)
