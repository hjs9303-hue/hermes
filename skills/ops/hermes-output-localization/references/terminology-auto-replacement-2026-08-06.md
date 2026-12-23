# 2026-08-06 Terminology Auto-Replacement Session

## 변경 개요

- `language_output_filter.py`를 용어표 기반 자동 치환으로 전환
- `telegram_sender.py`의 중복 `_to_korean_sentence()` 후처리 제거
- 용어표에 architecture/execution 용어 11건 추가
- 번역투/보고체 교정 로직을 `language_output_filter.py`에 복원

## 실증 결과

```
용어표 파싱=29개
용어 치환: Execution Kernel → 실행 관문, Capability → 권한, Evidence → 증거 기록, EventStore → 이벤트 기록소, quarantine → 격리구역, canonical → 정본
번역투 교정: append했다 → 추가했습니다, path했다 → 경로를 사용했습니다, 신선한 증거 → 새 확인 결과, 완료되었습니다 → 완료됐어
기술 구간 보존: 코드블록/인라인 코드/파일 경로/URL 보존 확인
telegram_sender.py 단일 필터 경로: (한국어) 중복 병기 없음
```

## 용어표 추가 항목

- Execution Kernel → 실행 관문
- Capability → 권한
- Evidence → 증거 기록
- EventStore → 이벤트 기록소
- canonical → 정본
- Intent → 실행 의도
- Worker → 작업자
- Resource Manager → 자원 관리자
- Verification Router → 검증 라우터
- Evidence Writer → 증거 기록기
- registry → 레지스트리
- worker → 작업자
- runtime → 런타임
- session → 세션
- verify → 검증
- verification → 검증

## 파일 경로

- 용어표: `/home/fred9303/.hermes/governance/RULE/HERMES_TERMINOLOGY_TABLE.md`
- 필터: `/home/fred9303/.hermes/governance/scripts/language_output_filter.py`
- 발송 전: `/home/fred9303/.hermes/scripts/telegram_sender.py`

## 참고

- `telegram-korean-filter` 스킬은 현재 user-owned 상태라 직접 수정하지 못함. 용어 치환 방식이 `괄호 병기`에서 `용어표 기반 자동 치환`으로 바뀌었으므로 추후 사용자가 직접 업데이트 필요.
