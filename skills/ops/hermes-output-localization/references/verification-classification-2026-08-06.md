# 2026-08-06 Session Reference: quarantine·broken 심링크·검증기 분류 오해 방지

## 확인된 사실

- `session_start_verify.py`의 quarantine 검사는 단일 루트 기준이다.
- `broken_symlinks_non_quarantine`은 quarantine 경로가 아니라, quarantine 외부의 깨진 심링크를 의미한다.
- 보고에 "quarantine broken"만 적으면 실제 원인은 quarantine이 아니라 non-quarantine broken 심링크일 수 있다.

## 사용 패턴

1. 검증 FAIL 시 검사 항목별로 먼저 분리한다.
2. quarantine 단일 루트가 PASS면 "quarantine broken" 표현을 쓰지 않는다.
3. broken 심링크 원인 확인이 필요하면 전체 심링크 스캔 전에 검증기 소스의 분류 기준을 먼저 확인한다.

## 참고 스킬

- `impact-investigation-5why`
- `session-boundary-검증`
