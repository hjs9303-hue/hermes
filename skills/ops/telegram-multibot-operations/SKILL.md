> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: telegram-multibot-operations
description: "9대 텔레그램 봇 검증·운영 규칙. 게이트웨이 7봇 멀티플렉싱 + 2봇 독립 CLI 브릿지(Antigravity, Codex) 아키텍처 및 세션 팽창 방지, 토큰 라우팅 검증."
index_description: "9대 텔레그램 봇 운영 검증 규칙. 게이트웨이 멀티플렉싱(7봇) 및 독립 CLI 브릿지(2봇), 세션 비대화 방지, Telegram getMe 교차검증."
trigger:
  - "multi-bot telegram"
  - "telegram dispatcher"
  - "9봇 런타임"
  - "텔레그램 다중봇"
  - "gateway multiplexing"
  - "standalone bot bridge"
category: unknown
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - telegram-v2-single-path-ops
  - ops-evidence-based-operations
  - canonical-config-enforcer
  - cron-operations
---

# Telegram Multibot Operations

## 목적
Hermes 9대 텔레그램 봇 체계(게이트웨이 7봇 멀티플렉스 + 2봇 독립 CLI 브릿지)가 충돌 없이 정상 구동되고 세션 토큰 과대화로 인한 침묵 현상을 방지하도록 검증하고 운영하는 규칙.

## 핵심 원칙
1. **번호/경로/설정 오류는 토큰 변경 우선 교정 아님.** 사용자가 "토큰이 아니라 번호구만 수정해"라고 명시한 경우, bot_id·port·경로·환경변수값을 먼저 교정한다.
2. **"N봇 작동" 확인은 단일 관측으로 확정하지 않는다.** `systemctl is-active`만으로는 부족하다.
3. **canonical secret이 진실 원천(SSOT)이다.** Telegram `getMe`로 토큰의 실제 bot_id를 확인하고, YAML `profile_routes[].bot_id`와 교차검증한다.

## 검증 3단계
1. **canonical secrets 로드 확인**: dispatcher 로그의 `Loaded N bot tokens` 확인
2. **Telegram API 유효성 확인**: 각 secret 토큰으로 `getMe` 호출 → 실제 `id` 확인
3. **YAML bot_id 일치 확인**: `profile_routes[].bot_id`가 실제 Telegram `id`와 일치하는지 확인

3단계 중 어느 하나라도 불일치가 있으면 "N봇 작동" 주장은 **미검증**이다.

## 알람봇 경로 (Alert Bot Path)
이 환경에서 크론/시스템 실패 알림은 단일 알람봇으로 집계한다.

- **canonical alert secret**: `~/.hermes/resources/secrets/telegram/bots/dispatch_hermes_bot.secret`
- **실패 알림 서비스**:
  - `hermes-failure-notify@.service` → `HERMES_ALERT_SECRET`로 위 secret 참조
  - `phantom_service_alert@.service` → 동일 secret 참조
- **dispatcher 자체 알림**: `telegram_dispatcher.py`는 같은 디렉토리의 `*.secret`을 로드하므로 알람봇 secret도 자동 포함

**규칙**: 알람 경로는 반드시 위 canonical secret 1개로 통일한다. 개별 서비스에서 다른 secret 파일을 지정하면 드리프트가 생기므로 변경하지 않는다.

## dispatcher 토큰 라우팅 메커니즘
`telegram_dispatcher.py`는 `BOT_TOKEN_MAP[bot_id]`로 토큰을 매칭한다.

- secret 파일 형식: `bot_id:TOKEN`
- 메시지의 `bot_id` 필드로 토큰 선택
- `bot_id` 불일치시: 토큰은 로드되지만 매칭이 깨져 전송 실패

**불일치 발견시 행동 순서:**
1. canonical secret의 실제 Telegram `id` 확인 (`getMe`)
2. YAML `profile_routes[].bot_id`만 수정
3. 토큰 자체는 변경하지 않음

## 6봇 런타임 검증 스크립트
```python
from pathlib import Path
import urllib.request, json, yaml

secrets_dir = Path('~/.hermes/resources/secrets/telegram/bots')
bots = ['supervisor_bot','jiwoo_investing_bot','hermes_gpt3_bot','hermes_gpt4_bot','jiwoo_hermes_bot','hermes_gpt12_bot']
for bot in bots:
    token = <비밀값은 적지 않음> / f'{bot}.secret').read_text().strip().splitlines()[0].strip()
    req = urllib.request.Request(f'https://api.telegram.org/bot{token}/getMe', method='GET')
    with urllib.request.urlopen(req, timeout=10) as r:
        actual_id = str(json.loads(r.read().decode()).get('result', {}).get('id', ''))
    with open(f'~/.hermes/resources/config/bots/{bot}.yaml') as f:
        data = yaml.safe_load(f)
    route_id = ''
    for route in data.get('gateway', {}).get('profile_routes', []):
        if route.get('profile') == bot:
            route_id = str(route.get('bot_id', ''))
            break
    status = 'OK' if actual_id == route_id else f'MISMATCH actual={actual_id} yaml={route_id}'
    print(f'{bot}: {status}')
```

## 로그 검증
```bash
# dispatcher 토큰 로드 수
tail -n 40 /tmp/dispatcher.log | grep -E 'Loaded .* bot tokens'

# gateway 워커 시작
journalctl --user -u hermes-gateway.service --since 'YYYY-MM-DD HH:MM:SS' --no-pager | grep -E 'worker started|multiplex runtime'
```

## 크론 알림 정책 (failure-only)
이 환경의 목표는 **실패시에만 알람봇으로 알림이 오는 것**이다.

- 크론 잡은 기본 `notify_on=failure`로 설정한다. 성공/정상 실행은 알람을 보내지 않는다.
- 알람 라우팅 경로:
  - `hermes-failure-notify@.service` → `HERMES_ALERT_SECRET=<비밀값은 적지 않음>`
  - `phantom_service_alert@.service` → 동일 secret 참조
- 위 두 서비스가 canonical secret을 공유하므로, 알람봇 토큰 변경은 `dispatch_hermes_bot.secret` 1곳만 수정하면 된다.

## 운영 규칙
- dispatcher만 재시작하고 추가 서비스 도입 전 registry/services.yaml과 systemd를 같이 업데이트한다.
- 텔레그램 config 변경은 `telegram_dispatcher.env`만 수정한다.
- watcher 서비스는 이 환경에서 불가하므로 재시도하지 않는다.
- 새 심링크 추가보다 canonical 데이터 이동을 우선한다.
- 알람봇 토큰 교체시 먼저 `dispatch_hermes_bot.secret`만 수정하고, 실패 알림 서비스/디스패처는 같은 canonical secret을 공유하므로 추가 경로 변경은 필요 없다.

## secret 마스킹/검증 주의
일부 환경/도구는 secret 파일 내용을 읽을 때 토큰을 `***`로 가려서 표시한다. 이 경우:
- `read_file`, `write_file` 결과의 `***` 표시는 **파일 내용이 실제로 마스킹된 것**일 수 있다.
- 실제 토큰 유효성은 셸에서 직접 `getMe` 호출로 확인한다.
- 네트워크 경로 자체가 막혔는지 판별하려면 의도적으로 잘못된 토큰(`123:abc`)으로 호출했을 때 401이 뜨는지 확인한다. 404/기타 오류가 나오면 경로 문제이고, 401이 정상이면 경로는 정상이다.
- 검증 스크립트는 `/tmp`에 두고 실행하는 것을 권장한다. 같은 디렉토리에 두면 실행 환경의 경로 규칙에 영향을 받을 수 있다.

## 알람봇 수동 테스트 명령
크론 실패 알림 라우팅 변경 후 다음 명령으로 실제 전송을 확인한다:
```bash
python3 ~/.hermes/scripts/send_telegram_alert.py "Hermes 알람봇 테스트" 5579592681
```

## 관련 스킬
- `telegram-v2-single-path-ops`
- `ops-evidence-based-operations`
- `canonical-config-enforcer`
- `service-preflight-design`

## Pitfalls — bot.py 수정 후 systemd 자동 재시작 실패 (2026-09-19)

AGENTS.md 세션 보호 규칙에 따라 **현재 활성 세션 중 `systemctl restart` 금지**. 
하지만 systemd 서비스가 `Restart=always`로 설정되어 있어, 서비스 중지 없이도 자동 재시작이 시도됨.

**발생 패턴:**
1. bot.py 수정 후 `py_compile` 통과 확인
2. `systemctl --user restart hermes-antigravity-bot.service` 실행
3. systemd가 즉시 실패 후 `auto-restart` 진입 → 무한 루프
4. 로그에 "activating (auto-restart) (Result: exit-code)" 반복

**근본 원인:** 
- 시스템에 현재 세션이 아직 활성 상태에서 restart를 시도하면 시스템이 프로세스를 종료하고 즉시 재시작을 시도하지만, 종료가 깔끔하지 않아 재시작도 실패
- 특히 `bot.py`에 `ImportError`가 있으면 시스템이 계속 재시도를 시도함

**올바른 순서:**
1. bot.py 수정 후 `py_compile`만으로 문법 검증
2. 직접 `python3 bot.py`로 에러 확인 (타임아웃 주의)
3. 사용자에게 재시작 안내하고 `systemctl --user restart`는 사용자가 직접 실행
4. 서비스 상태는 `systemctl --user status`로 확인

**복구 방법:**
- systemd auto-restart 루프가 발생하면 `systemctl --user stop hermes-antigravity-bot.service`로 수동 중지
- 이후 `systemctl --user start`로 깨끗하게 시작
