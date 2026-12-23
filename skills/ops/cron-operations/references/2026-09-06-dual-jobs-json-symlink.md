# 2026-09-06 Dual jobs.json → 심링크 전환

## 배경

`jobs.json` 파일이 2개 존재하여 미래 세션에서 "어느 파일을 편집해야 하는지" 혼란이 반복될 수 있었음.

- `~/.hermes/cron/jobs.json` — 실행 정본
- `~/.hermes/resources/cron/jobs.json` — 장부용 (수동 동기화)

## 문제 인식

- 회고 세션에서 resources/cron/jobs.json에 4개 잡을 추가했으나 실행되지 않았던 사례 발생
- 5년 유지보수 관점에서 "기억력에 의존하는 구조"는 약함
- → 심링크로 물리적으로 파일을 1개로 만드는 구조 개선 결정

## 영향도 조사

| 호출자 | 용도 | 경로 타입 |
|--------|------|-----------|
| `libs/core/change_impact_analyzer.py` | 변경 영향도 분석 | 읽기 전용 |
| `scripts/verify_model_consistency.py` | 모델 드리프트 감지 | 읽기 전용 |

- 읽기 호출자 2건 (모두 분석/검증 도구, 실행 경로 아님)
- 쓰기 호출자: 0건
- → 심링크 전환 안전

## 실행

```bash
# 1. 백업
cp ~/.hermes/cron/jobs.json ~/.hermes/cron/jobs.json.bak.20260906

# 2. 심링크 생성
rm ~/.hermes/resources/cron/jobs.json
ln -s ../../cron/jobs.json ~/.hermes/resources/cron/jobs.json

# 3. 검증
readlink ~/.hermes/resources/cron/jobs.json
# → ../../cron/jobs.json
```

## 결과

- 물리적으로 파일 1개 → "엉뚱한 파일 편집" 원천 불가
- `cp` 동기화 불필요
- DECISION 문서 업데이트 완료

## 검증

- 심링크 읽기 테스트: ✅ 원본과 내용 동일
- `verify_model_consistency.py` 정상 동작: ✅
- 백업 존재: ✅ `jobs.json.bak.20260906`
