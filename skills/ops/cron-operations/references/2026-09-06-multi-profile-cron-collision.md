# 2026-09-06 다중 프로필 크론 충돌 및 죽은 저장소 탐지

## 조사 배경

cron 5년 유지 10/10 완성을 위해 2개 OPEN RISK 조사:
1. dispatch × supervisor 잡 15개 중복 실행 여부
2. `state/supervisor_bot/cron/jobs.json` 죽은 잔재 여부

## 발견 1: supervisor_bot과 dispatch_bot이 동일한 jobs.json을 중복 읽음

### 실행 구조

| 프로세스 | HERMES_HOME | HERMES_STATE_HOME | 실제 읽는 jobs.json | 잡 수 |
|----------|-------------|-------------------|-------------------|-------|
| supervisor_bot (PID 1279609) | `~/.hermes` | **없음** | `~/.hermes/cron/jobs.json` | 13 |
| dispatch_bot (PID 1279610) | `~/.hermes` | **없음** | `~/.hermes/cron/jobs.json` | 13 |

### 증거
```
stat -c '%i %n' ~/.hermes/cron/ticker_heartbeat \
  ~/.hermes/profiles/supervisor_bot/cron/ticker_heartbeat \
  ~/.hermes/profiles/dispatch_bot/cron/ticker_heartbeat

67126205 /home/fred9303/.hermes/cron/ticker_heartbeat
68054669 /home/fred9303/.hermes/profiles/supervisor_bot/cron/ticker_heartbeat
68180342 /home/fred9303/.hermes/profiles/dispatch_bot/cron/ticker_heartbeat
```
→ 3개 파일 inode 다름 = 각 프로세스가 별도 파일 사용 중

### 역설
- `~/.hermes/cron/jobs.json` → jiwoo_hermes_bot 소속 13잡
- `~/.hermes/profiles/supervisor_bot/cron/jobs.json` → supervisor_bot 소속 15잡 (실행 안 됨)
- `~/.hermes/profiles/dispatch_bot/cron/jobs.json` → supervisor_bot와 **동일 내용** (diff 결과 4줄 차이만 존재: completed 수, last_run_at, updated_at)

### 결론
- supervisor_bot 소속 15잡은 `profiles/supervisor_bot/cron/jobs.json`에만 존재하고 **실행되지 않고 있음**
- dispatch_bot은 supervisor_bot과 동일한 파일을 읽어 **중복 실행** 상태

## 발견 2: state/supervisor_bot/cron/jobs.json은 죽은 잔재

```
next_run_at: 2026-08-11 (26일 전 멈춤)
last_run_at: null (한 번도 실행 안 됨)
```

유일한 잡: `auto-study-from-phone-sync`
- 스크립트 `nas_phone_sync_auto_study.py` 존재하지 않음
- 이 잡의 id `f596aa13d6db`는 다른 어떤 정본에도 존재하지 않음
- ticker_heartbeat: 2026-08-11 19:08 (26일 전)

→ **삭제 대상** (또는 보존 원하면 별도 이관)

## 부가 발견: ticker_heartbeat 3중 분리

과거에 supervisor_bot과 dispatch_bot이 각자의 `profiles/<bot>/cron/`을 사용하다가, 현재는 `~/.hermes/cron/`으로 통합된 흔적. 그러나 아직 3파일이 공존.

## 권장 조치

### A. 중복 실행 해소
- supervisor_bot과 dispatch_bot 중 하나에서 `~/.hermes/cron/jobs.json` 잡들을 disable
- 또는 `HERMES_STATE_HOME`을 프로필별로 분리하여 각자 자기 저장소 사용

### B. 죽은 저장소 정리
- `profiles/supervisor_bot/cron/jobs.json` (15잡) → 불필요 잡 삭제 또는 이관
- `profiles/dispatch_bot/cron/jobs.json` (15잡) → 중복이므로 삭제 (supervisor_bot 것과 동일)
- `state/supervisor_bot/cron/jobs.json` (1잡) → 삭제 (스크립트도 없음)
