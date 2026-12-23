# Phantom Cron vs Broken Symlink 분류 기준

## 발견 배경
세션 2026-08-06: 유령 크론 5WHY 분석 도중 broken 심링크 6건과 유령 크론을 혼동할 뻔함.

## 핵심 교훈
유령 크론과 broken 심링크는 **실행 불가**라는 점에서 증상이 유사하지만,
원인, 검증 방법, 해결 경로가 완전히 다르다.

## 증거
- broken 심링크 6건 확인: `profiles/*/EXISTING_ASSET_MAP.md` → `../../거버넌스/RULE/EXISTING_ASSET_MAP.md`
- `거버넌스/RULE/EXISTING_ASSET_MAP.md` 실제 파일 없음 → broken 심링크 원인
- `cronjob action=list` 결과: 유령 크론 직접 증거 없음
- systemd 유닛: 정상 실행 중, phantom 서비스 없음
- `scripts/phantom_service_alert.sh`: failure 알림 스크립트일 뿐, phantom 생성 스크립트 아님

## 분류 기준

| 항목 | 유령 크론 | broken 심링크 |
|---|---|---|
| 검증 도구 | `cronjob action=list` | `find . -type l ! -exec test -e {} \;` |
| 확인 포인트 | job.script 존재 여부 | readlink target 존재 여부 |
| 해결 | 경로 정규화, wrapper 생성 | target 복원 또는 심링크 재생성 |
| 영향 | 검증 스크립트 오탐 | 실제 파일 접근 불가 |

## 검증 순서
1. 먼저 `cronjob action=list`로 유령 크론 실제 존재 여부 확인
2. 그 다음 `find . -type l ! -exec test -e {} \;`로 broken 심링크 확인
3. 두 증상이 섞여 나와도 원인별로 분리해서 처리
