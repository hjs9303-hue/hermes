---
name: telegram-telethon-watch
description: N100 공통 텔레그램 Telethon 감시·백필 스킬. 비공개방 포함 93개 가입 채널의 0토큰 증분 감시 및 기간 백필을 수행한다.
---

# 텔레그램 공통 감시·백필 스킬 (`telegram-telethon-watch`)

## 1. 파일 및 비밀값 위치
- **세션 파일**: `~/.hermes/secrets/tg_jiwoo.session` (`chmod 600`, 절대 공유 폴더·깃·대화창 복사 금지)
- **가입 채널 목록**: `~/.hermes/data/tg_joined_channels.json` (93개 채널·그룹)
- **최근 스냅샷**: `~/.hermes/data/tg_recent_93ch.json` (92채널 1,129건)
- **공통 스크립트**: `~/.hermes/scripts/tg_telethon_sync.py`
- **필수 환경변수**: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` (N100 `~/.hermes/.env`에 지우님이 직접 설정 시 0토큰 자동 실행)

## 2. 사용 방법 (0토큰)
- 채널 목록만 갱신: `python3 ~/.hermes/scripts/tg_telethon_sync.py --list`
- 최신 증분 감시(채널당 최근 20건): `python3 ~/.hermes/scripts/tg_telethon_sync.py --watch --limit 20`
- 기간 백필(예: 최근 7일): `python3 ~/.hermes/scripts/tg_telethon_sync.py --backfill --days 7`

## 3. 안전 규칙 (필수)
1. **세션·API 키 보호**: `tg_jiwoo.session`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`를 절대 로그/티켓/NAS에 출력하지 않는다.
2. **부하 및 속도 제한**: `load1 >= 6.0`이면 중단하고, 채널 간 최소 `0.4초` 간격 + `FloodWaitError` 발생 시 즉시 대기 후 재시도한다.
3. **투자 `READ_ONLY`**: 수집된 메시지는 `INVEST-006(거시)·007(종목)·008(차트)` 엔진 입력 JSON으로만 적재하며 실거래 주문에 쓰지 않는다.
