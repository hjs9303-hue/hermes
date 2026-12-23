# Investing Bot Identity Pattern

 investing bot은 supervisor_bot과 별개 identity로 취급한다. 다음 두 경로가 모두 동일한 대상에게 가도록 강제한다.

## Context
- Date: 2026-08-06
- Profile: `jiwoo_investing_bot`
- Problem: 텔레그램 발송 공통 모듈(`telegram_sender.py`)은 기본 chat_id=`5579592681` + supervisor_bot env를 사용한다. 투자 알림이 supervisor 계정으로 날아가는 현상이 발생한다.
- Fix 대상: `screening_alert.py`, `pattern_alert.py`, `market_regime_briefing.py`, `investing_chart_sender.py`

## Identity Loader Helper

세 알림 스크립트는 동일한 `_load_investing_identity()` 함수를 사용한다.

```python
def _load_investing_identity():
    from pathlib import Path as _Path
    from dotenv import dotenv_values as _dotenv_values
    _root = _Path(__file__).resolve().parents[1]
    _cfg = {}
    _cfg.update(_dotenv_values(_root / "bot/.env"))
    _cfg.update(_dotenv_values(_root / "profiles/jiwoo_investing_bot/.env"))
    _token = _cfg.get("TELEGRAM_BOT_TOKEN")
    _chat = _cfg.get("TELEGRAM_ALLOWED_USERS") or _cfg.get("HERMES_HOME_CHAT_ID") or "5579592681"
    return _token, _chat
```

## Cron Registration
- `cronjob action=create` with `no_agent=True` + `script=` raises a type comparison error.
- Use prompt-based cron instead, or set `no_agent=False` with `script`.
- Created job `d76f88066274` (`investing daily chart alarm`, schedule `0 7 * * *`, deliver `telegram`).

## Pitfalls
- `jiwoo_investing_bot/.env` only contains `TELEGRAM_BOT_TOKEN=...` and `TELEGRAM_ALLOWED_USERS=...`. `TELEGRAM_ADMIN_CHAT_ID` is absent there; fallback to `TELEGRAM_ALLOWED_USERS` or hardcoded chat ID.
- runner 환경은 `PYTHONPATH`에 `/tmp/hermes_sandbox_*`와 `/home/fred9303/.hermes/hermes-agent`를 주입한다. 이 injected 경로가 `sys.path.insert(0, ...)`보다 우선되어 `import bot.libs.analysis.technical`가 실패할 수 있다. 해결: 절대 경로 기반 `PROJECT_ROOT = Path("/home/fred9303")`로 `sys.path`를 prepend한다.
- `investing_chart_sender.py`는 `matplotlib`, `telebot`, `dotenv`가 필요하다. `/home/fred9303/bot/venv/bin/python3`에는 `matplotlib`이 없다. `/home/fred9303/.hermes/hermes-agent/.venv/bin/python3`에는 모두 있다.
- `market_regime_briefing.py`의 원래 `PROJECT_ROOT = Path(__file__).resolve().parents[3]`는 잘못된 경로로 `ModuleNotFoundError: No module named 'bot.libs.analysis'`를 유발한다. `/home/fred9303` 절대 경로를 사용한다.
- investing bot alias 크론은 `deliver=telegram`으로 등록한다. `origin`이면 현재 채널로 반환되어 investing bot 전용 수신자에게 가지 않을 수 있다.
