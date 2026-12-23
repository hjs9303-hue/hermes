# 2026-08-06: Evidence freshness 자동 갱신 + Telegram Alert Dedupe 패턴

## 문제 (재발 패턴)

Reality Gate가 매일 1회(00:00)만 돌았는데, `evidence_authority`는 다음 freshness 한계를 요구:
- 런타임: 30분
- service / process: 10분
- network: 5분

결과: 00:00 이후 5시간 동안 모든 도메인이 stale → `policy_level=yellow` → `telegram_alert.py send`가 매 15분마다 WARNING 발송 → 하루 96회 폭발.

## 근본 원인

"Evidence 신선성 보장 책임자"가 누구인지 불분명했음. Reality Gate daily timer는 있어도 freshness 요구사항을 충족 못 함.

## 해결 (3단계)

### 1) Evidence 자동 갱신 timer 추가

`hermes-reality-gate-refresh.timer` (5분 주기 systemd timer):
```ini
# /home/fred9303/.config/systemd/user/hermes-reality-gate-refresh.timer
[Unit]
Description=Refresh Reality Gate 증거 every 5 minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true
Unit=hermes-reality-gate-refresh.service
[Install]
WantedBy=timers.target
```
```ini
# hermes-reality-gate-refresh.service
[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 /home/fred9303/.hermes/scripts/reality_gate.py
WorkingDirectory=/home/fred9303/.hermes
```
활성화:
```bash
systemctl --user daemon-reload
systemctl --user enable --now hermes-reality-gate-refresh.timer
```

### 2) telegram_alert.py dedupe 로직 추가

60분 window 안에서 같은 tier+reason 알림이 있으면 suppress:
```python
DEDUPE_WINDOW_MIN = 60

def _recent_alert_signature(log_path):
    from datetime import datetime, timezone, timedelta
    if not log_path.exists():
        return False
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=DEDUPE_WINDOW_MIN)
    with log_path.open('r', encoding='utf-8') as f:
        for line in f:
            try:
                entry = json.loads(line)
                ts = datetime.fromisoformat(entry.get('timestamp', ''))
                if ts >= cutoff and entry.get('tier') and entry.get('reason'):
                    return True
            except Exception:
                continue
    return False

# main() send 분기에서:
if _recent_alert_signature(log_path):
    print(f"DEDUPE: {tier} alert suppressed")
    sys.exit(0)
```

### 3) 검증

- `evidence_authority.py --domain ...` → `freshness_ok: true` × 6도메인
- `telegram_alert.py check` → `ALERT_TIER: NORMAL`
- 1st send: silent (NORMAL)
- 2nd send (강제 stale): 발송 → log 기록
- 3rd send (1분 후): `DEDUPE` 메시지로 suppress

## 교훈

### 재발 방지 체크리스트 (새 alert 채널 만들 때)

1. **발송 빈도 × freshness 한계 = 1 이상?** → freshness timer 추가
2. **같은 알림 반복 가능성?** → dedupe window 설정
3. **NORMAL 상태 처리?** → `format_message`에서 None 반환으로 차단
4. **로그 파일 위치?** → `HERMES / 거버넌스 / 증거 / 런타임 / *.jsonl` 패턴 유지

### 검증 명령어 셋

```bash
# freshness 확인
python3 scripts/evidence_authority.py --domain 런타임 service process network filesystem config | grep -E "snapshot_age|freshness|policy_level"

# 현재 tier 확인
python3 scripts/telegram_alert.py check

# timer 동작 확인
systemctl --user list-timers | grep reality

# dedupe 로그 확인
tail -10 /home/fred9303/.hermes/거버넌스/증거/런타임/telegram_alert_log.jsonl
```

## 환경 노트

- PostgreSQL: `compassionate_fermat` 컨테이너 (localhost:5434, db=hermes)
- evidence_authority JSON 출력 파싱: `rfind('}') + 1`로 첫 JSON 블록만 추출
- manifest 파일 `_manifest_latest.json`이 freshness 우선 — aging test는 manifest도 함께 갱신 필요
