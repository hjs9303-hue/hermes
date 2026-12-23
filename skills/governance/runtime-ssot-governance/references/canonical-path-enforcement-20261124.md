# Canonical Path Enforcement — 2026-11-24 실측 완료 기록

## 개요
이 세션에서 Hermes의 가장 시급한 구조적 문제인 **설정/환경 경로 다중화**를 근본 해결했다. 문서·스킬·설계안은 이미 있었으나 **런타임 강제 게이트가 부재**했던 것을 구현했다.

## 5Why 분석 결과 (재확인)

| Why | 내용 |
|-----|------|
| 1 | `.env` 파일이 6군데(profile-local, runtime/config, resources/secrets, .env.shared, .op.env, managed scope)에 동시 존재 |
| 2 | 코드가 `os.environ.get()`이나 임의 경로로 읽고, 정본 경로(`hermes_canonical_paths.py`)를 import해도 강제하지 않음 |
| 3 | 마이그레이션·신규 봇 추가 시 개발자가 "편한 곳"에 파일을 두고 로더가 그걸 읽어줌 |
| 4 | **로더 자체가 정본 경로를 검증·강제하는 게이트가 없음** — 경로 규칙(YAML)은 있지만 런타임에서 enforce하지 않음 |
| 5 | **헌법 제14조(실측 우선)·제15조(교차검증)가 코드 레벨에서 구현되지 않음** |

## 구현된 강제 게이트

### 1. Canonical Loader (`scripts/canonical_loader.py`)
- 정본 경로 레지스트리 (`CANONICAL` dict)
- `load_env()`, `load_secret()`, `load_profile_config()` — 정본 경로만 읽음
- `forbid_direct_env_access()` — 금지 경로 직접 접근 시 예외
- `verify_all_canonical()` — 전체 시스템 일괄 검증
- 감사 로그 (`runtime/logs/canonical_loader_audit.jsonl`)

### 2. Cron용 환경 로더 (`scripts/load_canonical_env.py`)
- 독립 실행 스크립트 최상단에서 `load_canonical_env("profile")` 호출
- 이후 `os.environ.get()` 사용 시 정본 값 보장
- 5개 핵심 스크립트 적용 완료

### 3. 일일 검증 크론 (`scripts/canonical_verify.py`)
- 매일 02:00 실행 (`canonical-path-daily-verify` job)
- 위반 시 JSON 출력 + exit code 1로 알림
- 검증 항목: 심링크 정합성, 정본 파일 존재, 로컬 실파일 금지, 백업 누수

### 4. 프로필 12개 정본 심링크 완료
```
profiles/{profile}/.env -> runtime/config/bots/{profile}..env
```
- Antigravity 4개, GPT 3개, Codex, jiwoo 2개, supervisor, dispatch

### 5. 정본 `..env` 파일 생성 (12개)
- `runtime/config/bots/{profile}..env` 실파일로 정본 값 저장
- 누락된 `TELEGRAM_CHAT_ID` 등 보완

## 검증 결과
```bash
$ python3 scripts/canonical_verify.py
{"status": "OK", "message": "모든 정본 경로 준수"}
```

## Pitfall 기록

### 역방향 심링크 실수 (이 세션에서 발생)
```
❌ runtime/config/bots/profile.env -> profiles/profile/.env  (역방향, 정본이 프로필에 종속)
✅ profiles/profile/.env -> runtime/config/bots/profile..env  (정방향, 정본이 runtime에 실체)
```
**원칙**: 정본은 `runtime/config/bots/{profile}..env` 실파일. 프로필 로컬이 심링크로 가리킴.

### 환경변수 누락
- `jiwoo_investing_bot..env`에 `TELEGRAM_CHAT_ID` 누락 → 크론 스크립트 실패
- 정본 파일에 크론이 쓰는 키 모두 포함되도록 관리 필요

### 시스템 프로필 제외
- `runtime`, `shared`, `verify_bot`은 봇 프로필이 아니므로 검증 제외 (`EXCLUDE_PROFILES`)

## 향후 적용 가이드

### 신규 봇 추가 시
1. `runtime/config/bots/{new_bot}..env` 생성 (정본)
2. `profiles/{new_bot}/.env` → 정본 심링크 생성
3. `resources/secrets/telegram/bots/{new_bot}.secret` 생성
4. `canonical_verify.py` 자동 통과 확인

### 기존 스크립트 마이그레이션
```python
# 스크립트 최상단에 추가
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from load_canonical_env import load_canonical_env
load_canonical_env("profile_name")

# 이후 os.environ.get() 그대로 사용 — 정본 값 보장
```

### 시스템드 서비스 EnvironmentFile 수정
게이트웨이/워커 서비스들도 정본 경로 직접 참조로 변경 권장:
```
EnvironmentFile=/home/fred9303/.hermes/runtime/config/bots/{profile}..env
```
(심링크 경로가 아닌 정본 실경로 직접 지정 → 심링크 끊어져도 서비스 정상 동작)

## 관련 파일 위치
- `/home/fred9303/.hermes/scripts/canonical_loader.py`
- `/home/fred9303/.hermes/scripts/load_canonical_env.py`
- `/home/fred9303/.hermes/scripts/canonical_verify.py`
- `/home/fred9303/.hermes/runtime/config/bots/*.env` (정본 12개)
- `/home/fred9303/.hermes/profiles/*/.env` (심링크 12개)
- 크론: `canonical-path-daily-verify` (job_id: 50c42311d396)

## 다음 단계 예고
2단계: **State DB 팩토리** (`state_db_factory.py`) — 모든 DB 연결이 정본 경로만 쓰게 강제
3단계: **스킬 그래프 정규화** — 고립 스킬 518개 → 0개, 월간 자동화
4단계: **Telegram 인바운드 단일 오너십** — 게이트웨이 1개만 폴링, 하트비트 검증
5단계: **데이터 수명주기 엔진** — 아카이브/레지스트리 자동 정리