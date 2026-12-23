# 2026-09-06 Cron 정리 — 중복 실행 확정 및 죽은 잔재 제거

## 발견 사항

### 1. supervisor_bot × dispatch_bot × jiwoo_hermes_bot — 3중 중복 실행

**증거:**
```
프로세스                    HERMES_HOME            HERMES_STATE_HOME  실제 읽는 jobs.json
supervisor_bot (1279609)   ~/.hermes              없음               ~/.hermes/cron/jobs.json (13잡)
dispatch_bot  (1279610)    ~/.hermes              없음               ~/.hermes/cron/jobs.json (13잡)
jiwoo_hermes_bot (1279604) ~/.hermes              없음               ~/.hermes/cron/jobs.json (13잡)
```

3개 프로세스 모두 동일 `HERMES_HOME`에 `HERMES_STATE_HOME` 없음 → 동일 `~/.hermes/cron/jobs.json`을 읽어 동일 13잡을 3중 실행.

**ticker_heartbeat 3개 파일 (inode 다름):**
- `~/.hermes/cron/ticker_heartbeat` (67126205)
- `~/.hermes/profiles/supervisor_bot/cron/ticker_heartbeat` (68054669)
- `~/.hermes/profiles/dispatch_bot/cron/ticker_heartbeat` (68180342)

### 2. 죽은 jobs.json 3개 확인 및 제거

| 파일 경로 | 잡 수 | 상태 | 조치 |
|-----------|-------|------|------|
| `profiles/supervisor_bot/cron/jobs.json` | 15 | 미실행 (참조자 0) | 삭제 ✅ |
| `profiles/dispatch_bot/cron/jobs.json` | 15 | 미실행 (참조자 0) | 삭제 ✅ |
| `state/supervisor_bot/cron/jobs.json` | 1 | 미실행 (next_run_at 2026-08-11, last_run_at null) | 삭제 ✅ |

**백업:** `archive/dead-cron-20260906-1505/`

### 3. dispatch_bot = gateway.main 자식 프로세스

- `systemctl --user` 서비스가 아님
- `gateway.main`이 직접 `hermes_cli.main --profile dispatch_bot gateway run` 실행
- `kill` 후 자동 재시작 (부모가 살아있으면 재시작)
- **개별 중단 불가** → `gateway.yaml` 설정 수정 + 게이트웨이 전체 재시작 필요

### 4. 미해결: ticker_heartbeat 3중 분리

삭제 후 프로세스가 다시 생성함. 프로세스가 살아있는 한 파일은 계속 재생성됨.
→ HERMES_STATE_HOME 분리 후 게이트웨이 재시작으로 해결 가능.

## 최종 목표 구조

```
~/.hermes/cron/jobs.json ← supervisor_bot 전용 (유일 실행자)
~/.hermes/state/supervisor_bot/cron/ ← supervisor_bot cron store
~/.hermes/state/dispatch_bot/cron/ ← 비어있음 (cron 0개)
~/.hermes/state/jiwoo_hermes_bot/cron/ ← 비어있음 (cron 0개)
```

## 다음 세션 백로그

- [ ] gateway.yaml 설정 수정 (HERMES_STATE_HOME 프로필별 분리)
- [ ] 게이트웨이 재시작
- [ ] ticker_heartbeat 파일이 1개인지 확인
- [ ] dispatch_bot이 cron을 읽지 않는지 확인
- [ ] supervisor_bot이 단독으로 정본을 실행하는지 확인
