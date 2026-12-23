# 2026-08-06 quarantine canonical fix

## 결정
canonical quarantine = `/home/fred9303/.hermes/runtime/quarantine`
- `/home/fred9303/.hermes/governance/quarantine` = alias 심링크
- 모든 profile-local quarantine = `profiles/<bot>/governance/quarantine -> governance/quarantine`

## 교훈
- quarantine canonical target을 반복 변경하면 profile-local 심링크가 연쇄 깨진다.
- enforce/audit/new_bot_setup/cleanup_ttl 스크립트는 `runtime/quarantine` 기준이다.
- `governance/quarantine -> governance/quarantine` self-ref 심링크는 금지.
- 디렉터리를 심링크로 전환할 때 내용이 남아 있으면 `rmdir` 가 실패한다. staging 이동 -> 비우기 -> unlink -> 심링크 -> readlink -f 검증 순서를 고정한다.

## 검증
- quarantine 단일 루트 확인: `find profiles -maxdepth 3 -type d -name quarantine`
- profile-local 심링크 일괄 확인: 각 `profiles/<bot>/governance/quarantine` 의 readlink == governance/quarantine
- broken realpath 0 이어야 함.
