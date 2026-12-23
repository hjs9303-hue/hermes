# 의도 기반 심링크 복구 패턴

2026-08-06 supervisor_bot 세션에서 발생한 broken 심링크 복구 사례.

## 사례 요약

- `profiles/*/EXISTING_ASSET_MAP.md` 6개가 `../../거버넌스/RULE/EXISTING_ASSET_MAP.md`를 타겟으로 생성됨
- `거버넌스/RULE/EXISTING_ASSET_MAP.md` 실제 파일 없음 → broken
- 원본은 `거버넌스/reclassification_queue/pending/EXISTING_ASSET_MAP.md`로 이동한 상태
- 해결: 심링크 타겟을 의도된 이동 경로로 변경

- `profiles/*/거버넌스/RULE/GOVERNANCE_NAV.md` 7개가 `../../거버넌스/RULE/GOVERNANCE_NAV.md`를 타겟으로 생성됨
- `거버넌스/RULE/GOVERNANCE_NAV.md` 실제 파일 없음 → broken
- 원본은 `거버넌스/GOVERNANCE_NAV.md` → `거버넌스/정책/GOVERNANCE_NAV.md`로 정본 통합된 상태
- 해결: 심링크 타겟을 `거버넌스/GOVERNANCE_NAV.md`로 변경

## 핵심 원칙

> broken 심링크를 발견하면 무조건 타겟을 재생성하거나 심링크를 삭제하지 말고, 먼저 작업 기록에서 이동 의도를 확인한다.

## 절차

1. 작업 기록 검색: DECISION, LESSON, INCIDENT, RETRO, P2_BACKLOG에서 관련 파일명 검색
2. 의도 확인: "파일이 이동된 이유", "새 표준 경로" 직접 인용
3. 타겟 경로 결정:
   - 의도된 이동 경로가 있으면 그 경로로 심링크 재설정
   - 의도된 삭제면 심링크 삭제
   - 의도 불명확하면 사용자 확인
4. 심링크 재설정: `rm 심링크 && ln -s 새타겟 심링크`
5. 검증: `python3 scripts/session_start_verify.py`로 깨진 심링크 PASS 확인

## 분류 기준

| 상태 | 처리 |
|---|---|
| 파일이 다른 위치로 이동됨 | 심링크 타겟을 새 위치로 변경 |
| 파일이 삭제됨 | 심링크 삭제 |
| 파일이 존재하지 않고 의도 불명 | 사용자 확인 후 진행 |
| quarantine 내부 broken 심링크 | 허용, 조치 대상 아님 |

## 주의

- `거버넌스/RULE/`에 파일이 없어도 `거버넌스/정책/`나 `거버넌스/reclassification_queue/pending/`에 있을 수 있다.
- `런타임/snapshots/`는 과거 스냅샷일 뿐 현재 정본이 아니다.
- `archive/사용 중지_*`는 이미 사용 중지된 파일이므로 복원하지 않는다.
