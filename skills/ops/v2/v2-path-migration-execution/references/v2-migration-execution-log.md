# V2 Migration Execution Log

## 날짜: 2026-08-07

## 개요
사용자가 V2 구조로 전환하는 과도기라고 알렸다. 문서와 실제 측정을 기반으로 profile-local 경로를 canonical 경로로 마이그레이션했다.

## 범위
- 대상 bots: hermes_gpt12_bot, hermes_gpt3_bot, hermes_gpt4_bot, jiwoo_hermes_bot, jiwoo_investing_bot, supervisor_bot
- 마이그레이션 항목: skills, memories, state.db

## 실행 내역

### 1. Skills 마이그레이션
- 모든 봇의 profile-local skills를 `/home/fred9303/.hermes/skills/domain/<category>`로 병합
- 기존 canonical에 중복으로 들어가 있던 skills 중복 카테고리를 정리
- 모든 봇의 `profiles/<bot>/skills`를 canonical 심링크로 전환
- 증거:
  - canonical skills: 122개 SKILL.md
  - 모든 봇 skills 심링크 정상
  - broken symlinks: 0

### 2. Memories 마이그레이션
- jiwoo_hermes_bot profile-local memories 2개 파일을 canonical `~/.hermes/memories/jiwoo_hermes_bot/`에 합치고 원본 삭제
- 나머지 봇은 이미 canonical에 있거나 비어있어서 profile-local memories 디렉터리 정리
- 증거: jiwoo_hermes_bot/memories 디렉터리 제거 확인

### 3. State DB 마이그레이션
- jiwoo_hermes_bot state.db, state.db-shm, state.db-wal을 `/home/fred9303/.hermes/runtime/state/jiwoo_hermes_bot_state.db*`로 복사
- 원본을 .migrated로 옮기고 심링크 생성
- hermes_gpt12_bot, hermes_gpt4_bot도 같은 방식으로 symlink 전환
- 나머지 봇은 state.db 파일이 없어서 스킵
- 증거:
  - jiwoo_hermes_bot state.db -> /home/fred9303/.hermes/runtime/state/jiwoo_hermes_bot_state.db (2,060,288 bytes)
  - hermes_gpt12_bot state.db -> /home/fred9303/.hermes/runtime/state/hermes_gpt12_bot_state.db (4,096 bytes)
  - hermes_gpt4_bot state.db -> /home/fred9303/.hermes/runtime/state/hermes_gpt4_bot_state.db (4,096 bytes)

### 4. 서비스 재시작
- 영향 받는 gateway 서비스 재시작
- 결과: 모두 active 상태

## 교훈
1. cp로 카테고리를 복사할 때 같은 이름의 하위 디렉터리가 생기지 않도록 주의
2. skills 심링크 전환은 운영 코드 참조를 깨지 않는 안전한 과도기 패턴
3. state.db WAL 파일 세트는 반드시 .db, .db-shm, .db-wal을 함께 이동해야 함
4. 서비스 재시작 전에 symlink가 정상인지 반드시 검증

## 후속 작업
- hermes_gpt3_bot, jiwoo_investing_bot, supervisor_bot의 state.db가 없음. 필요하면 런타임에 자동 생성되거나 별도 복구 필요
