#!/usr/bin/env python3
"""gcp_budget_alert.py — GCP/Gemini 사용량 예산 알림 (로컬 선설정판).

배경: N100에는 gcloud·서비스계정·결제계정 OAuth가 없어 Cloud Billing 예산(budgets API)을
직접 만들 수 없다. 그 대신 이 호스트에서 실제로 소비를 통제하는 두 숫자를 감시한다.

  1) Gemini 지원팀 일일 호출 수  ~/.hermes/state/gemini_support_usage.json (DAILY_CAP=200)
  2) GEMINI_API_KEY / PICKLE_BRIDGE_TOKEN 등 핵심 비밀 파일 권한 (600 이어야 함)

임계: 80% 도달 시 warn, 100% 도달 시 critical. 같은 날 같은 단계는 한 번만 알린다.
알림은 n100-notify 로 보낸다(없으면 stdout 만).

사용:
    python3 gcp_budget_alert.py            # 검사 + 필요 시 알림
    python3 gcp_budget_alert.py --dry-run  # 알림 보내지 않고 판정만
    python3 gcp_budget_alert.py --json
종료코드: 0 정상, 2 warn, 3 critical (cron 이 상태를 읽을 수 있게)
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HOME = pathlib.Path.home()
USAGE = HOME / ".hermes/state/gemini_support_usage.json"
NOTIFY_STATE = HOME / ".hermes/state/gcp_budget_alert_state.json"
NOTIFY_BIN = HOME / ".local/bin/n100-notify"
DAILY_CAP = int(os.environ.get("GEMINI_DAILY_CAP", "200"))
WARN_RATIO = 0.8

SECRET_FILES = [
    HOME / ".hermes/.env",
    HOME / ".hermes/profiles/.env.shared",
    HOME / ".hermes/runtime/config/telegram_secrets.env",
    HOME / ".hermes/runtime/config/common.env",
    HOME / ".hermes/runtime/secrets/common.env",
    HOME / ".hermes/runtime/open-webui.env",
    HOME / ".hermes/config/llm-proxy.env",
]


def today_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


def read_usage() -> dict:
    try:
        return json.loads(USAGE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def perm_problems() -> list[str]:
    bad = []
    for p in SECRET_FILES:
        if not p.exists() or p.is_symlink():
            continue
        mode = p.stat().st_mode & 0o777
        if mode & 0o077:
            bad.append(f"{p} mode={oct(mode)}")
    return bad


def decide(count: int, cap: int) -> tuple[str, int]:
    if cap <= 0:
        return "unknown", 0
    ratio = count / cap
    if ratio >= 1.0:
        return "critical", 3
    if ratio >= WARN_RATIO:
        return "warn", 2
    return "ok", 0


def already_sent(level: str) -> bool:
    try:
        st = json.loads(NOTIFY_STATE.read_text(encoding="utf-8"))
    except Exception:
        return False
    return st.get("date") == today_kst() and level in st.get("levels", [])


def mark_sent(level: str) -> None:
    st: dict = {}
    try:
        st = json.loads(NOTIFY_STATE.read_text(encoding="utf-8"))
    except Exception:
        pass
    if st.get("date") != today_kst():
        st = {"date": today_kst(), "levels": []}
    if level not in st["levels"]:
        st["levels"].append(level)
    NOTIFY_STATE.parent.mkdir(parents=True, exist_ok=True)
    NOTIFY_STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def notify(title: str, msg: str, dry: bool) -> str:
    if dry:
        return "dry-run"
    if not NOTIFY_BIN.exists():
        return "no-notify-bin"
    try:
        r = subprocess.run([str(NOTIFY_BIN), title, msg], capture_output=True, timeout=10)
        return "sent" if r.returncode == 0 else f"fail rc={r.returncode}"
    except Exception as e:
        return f"err {type(e).__name__}"


def main() -> int:
    dry = "--dry-run" in sys.argv
    usage = read_usage()
    count = int(usage.get("count", 0)) if usage.get("date") == today_kst() else 0
    level, rc = decide(count, DAILY_CAP)
    perms = perm_problems()

    actions = []
    if level in ("warn", "critical") and not already_sent(level):
        icon = "⚠️" if level == "warn" else "🛑"
        title = f"{icon} Gemini 일일 호출 {level} ({count}/{DAILY_CAP})"
        msg = (f"오늘 Gemini 지원팀 호출 {count}회 / 상한 {DAILY_CAP}회 "
               f"({count / DAILY_CAP:.0%}). 상한에 닿으면 지원팀 호출이 멈춥니다.")
        res = notify(title, msg, dry)
        actions.append(f"notify[{level}]={res}")
        if not dry:
            mark_sent(level)
    if perms:
        title = "⚠️ 비밀 파일 권한 느슨함"
        res = notify(title, "; ".join(perms)[:300], dry)
        actions.append(f"notify[perms]={res}")

    result = {
        "date": today_kst(),
        "gemini_calls": count,
        "daily_cap": DAILY_CAP,
        "level": level,
        "perm_problems": perms,
        "actions": actions,
    }
    if "--json" in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[{result['date']}] Gemini {count}/{DAILY_CAP} → {level}")
        print(f"권한 문제 {len(perms)}건" + (": " + "; ".join(perms) if perms else ""))
        if actions:
            print("조치: " + ", ".join(actions))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
