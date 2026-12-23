# 재발 방지 3중 자동화 패턴 — Hermes Alert Checker 사례

## 배경

2026-08-06: Hermes Alert Checker cron (`7ff5fecbcc8e`) 이 매 15분마다
"WARNING alert delivered" 메시지를 텔레그램으로 폭발적으로 발송함.
사용자 불만 → "고쳐줘" 요청.

## 표면 증상

`SENT: WARNING alert delivered` 메시지가 짧은 시간에 여러 번 도착.
스크립트 위치: `/home/fred9303/.hermes/scripts/telegram_alert.py send`

## 근본 원인 분석

`telegram_alert.py`는 `evidence_authority.py`의 freshness 체크에 의존하는데,
`evidence_authority`는 각 증거 도메인의 snapshot이 5~10분 이내여야 PASS.
실제 snapshot은 27분 전 → `policy_level: red` → WARNING 트리거.

`hermes-상태-verify.timer`가 매일 0시에 1회만 돌고 있었음. 5~10분 freshness 요구에 비해 갱신 주기가 너무 길었음.

## 적용한 3중 자동화

### Layer 1 — systemd timer (즉시 갱신)

생성 파일:
- `/home/fred9303/.config/systemd/user/hermes-reality-gate-refresh.service`
- `/home/fred9303/.config/systemd/user/hermes-reality-gate-refresh.timer`

timer 설정:
```
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true
```

활성화:
```bash
systemctl --user daemon-reload
systemctl --user enable --now hermes-reality-gate-refresh.timer
```

결과: 5분마다 evidence가 fresh 상태로 유지되어 WARNING 자체가 거의 안 뜸.

### Layer 2 — jobs.json cron 등록 (프로필 복원 대비)

`/home/fred9303/.hermes/profiles/supervisor_bot/cron/jobs.json`에 직접 추가:

```json
{
  "id": "reality_gate_refresh_5m",
  "name": "reality_gate_refresh",
  "script": "reality_gate.py",
  "no_agent": true,
  "schedule": {"display": "every 5m", "expr": "every 5m", "kind": "interval"},
  "enabled": true,
  "상태": "scheduled",
  "deliver": "local",
  "workdir": "/home/fred9303/.hermes"
}
```

목적: jobs.json이 백업/복원되거나 다른 환경에 이식되어도 잡 정의는 살아남음.

### Layer 3 — 가드 cron (unit 자체 복구)

생성 파일:
- `/home/fred9303/.hermes/scripts/ensure_reality_gate_timer.sh`

이 스크립트는:
1. service/timer unit 파일이 없으면 자동 생성
2. `systemctl --user daemon-reload` + enable --now
3. 마지막 reality_gate evidence가 30분 이상 stale이면 즉시 1회 실행

cron 등록:
```bash
cronjob action=create \
  schedule="0 4 * * *" \
  script=ensure_reality_gate_timer.sh \
  no_agent=true \
  deliver=local \
  name=reality_gate_timer_guard
```

## 추가 개선: Alert Dedupe

`telegram_alert.py`에 60분 dedupe 로직을 추가. 진짜 WARNING이 와도 같은 메시지가 1시간 동안 반복되지 않음.

```python
DEDUPE_WINDOW_MIN = 60

def _recent_alert_signature(log_path):
    # 최근 60분 내 같은 tier 알림이 있으면 True
    ...

# main의 send 분기에서 dedupe 체크
if _recent_alert_signature(log_path):
    print(f"DEDUPE: {tier} alert suppressed")
    sys.exit(0)
```

CRITICAL은 dedupe에서 제외 (즉시성 우선).

## 검증

```bash
# 1) timer 작동 확인
systemctl --user list-timers | grep reality

# 2) freshness 확인 (모두 fresh여야 함)
python3 scripts/evidence_authority.py --domain 런타임 service process network filesystem config

# 3) alert 발송 시뮬레이션
python3 scripts/telegram_alert.py check   # ALERT_TIER: NORMAL
python3 scripts/telegram_alert.py send    # silent (NORMAL이라 안 보냄)
```

## 일반화된 교훈

| 인시던트 유형 | 적용 패턴 |
|---|---|
| 알림 폭발 | dedupe + freshness 자동화 |
| 주기 갱신 누락 | systemd timer + jobs.json cron |
| 단발성 수정 | 가드 스크립트로 자동 재실행 |
| unit 파일 부재 | Layer 3 가드가 자동 생성 |

재발 방지 자동화의 핵심은 **단발성 cron 등록이 아니라 3-Layer 구조**라는 점.
systemd timer만 등록하면 → 시스템 리셋 시 사라짐.
jobs.json에만 등록하면 → 어떤 환경에서 jobs.json은 살아있어도 systemd unit은 복원 안 됨.
가드 cron이 마지막 보루 — unit을 재생성하고 활성화함.
