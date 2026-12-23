# 2026-08-06 Canary Migration Execution Notes

## 대상
- profile: `hermes_gpt3_bot`
- 전환: `skills/`, `scripts/`, `governance/RULE/` 심링크
- 제외: `runtime/` (7개 profile-local 운영 데이터 존재)

## 실행 명령
```bash
cd ~/.hermes/profiles/hermes_gpt3_bot
ln -s ../../skills skills
ln -s ../../scripts scripts
ln -s ../../governance/RULE governance/RULE
```

## 검증 결과
- `profile_boundary_check.py --baseline-check`: PASS
- `session_start_verify.py`: FAIL (quarantine broken 심링크 93건)
- Canary 마이그레이션 자체는 성공

## quarantine broken 심링크
- 위치: `governance/verification/quarantine/` 내부
- 수: 93건
- 원인: 과거 migration/snapshot으로 생성된 심링크가 원본 파일 없이 남아있음
- 판단: Canary와 무관. 별도 정리 필요

## 실험적 발견
- `skills/`가 비어있으면 의도된 최소 프로파일 가능성 → 검증기 false positive 원인
- `governance/RULE/` 심링크는 기존 `RULE -> ../../governance/RULE` 심링크가 이미 존재했음
- `scripts/` 심링크는 `shared/scripts -> ../../scripts` 를 거치는 2-hop이었음. profile-local 심링크로 직접 연결하도록 변경 필요 가능성 있음
