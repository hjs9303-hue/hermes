# Cron jobs.json Symlink Unification (2026-09-06)

> **확정**: `resources/cron/jobs.json`은 더 이상 별도의 관리 복사본이 아니라 `~/.hermes/cron/jobs.json`의 심링크.

## 문제
- **이중 구조**: `~/.hermes/cron/jobs.json` (실행 정본) + `~/.hermes/resources/cron/jobs.json` (관리 복사본)
- **5년 리스크**: 수동 `cp` 동기화 누락 시 드리프트 발생. 미래 세션에서 동일 실수 재현 가능.
- **과거 사례**: Health-Check Suite 4개 잡을 `resources/cron/jobs.json`에 추가했다가 미실행된 사건 발생.

## 원인
- `resources/cron/jobs.json`이 프로필별 크론을 한 곳에서 모아보려는 "중앙 장부" 목적으로 생성됨.
- 그러나 실제 스케줄러는 `~/.hermes/cron/jobs.json`만 읽으므로, 장부는 사실상 이중 관리 부담만 추가.

## 해결
```bash
rm ~/.hermes/resources/cron/jobs.json
ln -s ../../cron/jobs.json ~/.hermes/resources/cron/jobs.json
```

## 영향도 조사 결과
| 호출자 | 용도 | 영향 |
|--------|------|------|
| `libs/core/change_impact_analyzer.py` | 변경 영향도 분석 | ❌ 없음 (읽기 전용) |
| `scripts/verify_model_consistency.py` | 모델 드리프트 감지 | ❌ 없음 (읽기 전용) |
| 쓰기 호출자 | — | 0건 |

## 검증
- `readlink ~/.hermes/resources/cron/jobs.json` → `../../cron/jobs.json`
- `diff ~/.hermes/cron/jobs.json ~/.hermes/resources/cron/jobs.json` → IDENTICAL
- `verify_model_consistency.py` 정상 동작 확인

## 관련 파일
- `governance/DECISION/cron_jobs_canonical_source.md` — 심링크 구조 반영 완료
- `skills/ops/cron-governance-automation/SKILL.md` — 3곳 패치 완료
- `skills/ops/cron-operations/SKILL.md` — 이미 반영됨

## 잔여 리스크
- 프로필별 잡 중복: `dispatch_bot` × `supervisor_bot` 15개 잡 완전 중복 (의도 불명, 별도 조사 필요)
- `state/supervisor_bot/cron/jobs.json`에 1개 잡 (`auto-study-from-phone-sync`)이 있으며, 이 잡은 `next_run_at`이 2026-08-11로 멈춰있고 `last_run_at`이 null — 스케줄러가 이 파일을 읽는지 불명.


---

## 2026-09-07 교정: jobs.json V2 심링크 불가 확인

### 확인 사항
은 V2 심링크 대상이 아니다. 프로필별 이 로 남는 것이 정당한 구조다.

### 근거
-  →  (supervisor_bot 전용)
- , 의 은 프로필로컬이 정당
- 가 프로필별 을 직접 검증
- 을 심링크로 변환하면  잡이 다른 프로필 잡까지 포함되어 구조 오류 발생

### 교정 내용
- 2026-09-07 세션에서  심링크 시도를 시도했다가 즉시 원복
-  SKILL에 V2 jobs.json 정합성 명시 추가
- SESSION_RESUME.md에 기록

### 재발 방지
- 새 V2 migration 세션에서 을 심링크 대상으로 실수로 포함하지 않도록 에 기록
