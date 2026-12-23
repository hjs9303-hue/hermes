# 2026-08-06 Phase 3-A 검증 및 read_file 오인 사례

## 상황
- Phase 3-A 카나리 마이그레이션 완료 후 `session_start_verify: FAIL (quarantine broken)` 보고 접수
- 운영규칙 파일 `HERMES_OPERATION_RULES.md`를 `read_file`로 읽으려다 바이너리 오인
- 사용자가 용어 혼용 지적 → 표준 용어표 생성

## 교정 포인트
1. quarantine broken 보고를 그대로 확정하지 않고 `find`/`readlink`/`file`로 실제 심링크·디렉터리 상태 확인
2. UTF-8 `.md`도 `read_file`이 바이너리로 오인 가능 → 운영규칙/거버넌스 문서는 `file <path>` 또는 `head`로 1차 확인
3. 운영규칙/운영설명서 분리는 이미 각 규칙의 `> HOW:` 참조로 완료 → 추가 분리 작업 불필요
4. 보고 시 `HERMES_TERMINOLOGY_TABLE.md` 기준으로 `3단계`·`프로파일 경계 검사`·`시작 검사`·`격리`·`변경의사` 표기 통일

## 결과
- `HERMES_OPERATION_RULES.md` 정상 UTF-8 텍스트 확인
- quarantine 경로 실측 결과: profile-local 심링크 존재, 실제 broken 아님
- SESSION_RESUME.md 백로그 업데이트: Phase 3 확대 대상 선정 대기
