# 활성 CI 규칙

`python ci/tools/rules_md.py`로 생성합니다.

## 차단

등록된 검사 없음

## 경고

- **CI-001 Migration 인덱스의 CONCURRENTLY**. CREATE INDEX CONCURRENTLY로 변경합니다. [출처](https://github.com/cloud4-final/jammy-application/blob/main/contracts/db/migrations/0008_instruction_idempotency_key.up.sql)
