#!/usr/bin/env python3
"""gemini_support_helper.py — 0원 무료 티어 Gemini Flash 지원팀 공용 모듈.

- 기본 모델: gemini-3-flash-preview (실패 시 gemini-2.5-flash 폴백)
- 일일 호출 상한(DAILY_CAP=200)으로 과금/폭주 방지
- 용도: 티켓 분류, 요약, 초안 보조, 설계팩 점검
"""
from __future__ import annotations
import json, os, pathlib, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

ENV_PATH = pathlib.Path.home() / ".hermes/.env"
USAGE_PATH = pathlib.Path.home() / ".hermes/state/gemini_support_usage.json"
DEFAULT_MODEL = "gemini-3-flash-preview"
FALLBACK_MODEL = "gemini-2.5-flash"
DAILY_CAP = 200


def _load_key() -> str:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        if line.startswith("GEMINI_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("GEMINI_API_KEY not found")


def _today_kst() -> str:
    return datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")


def _check_and_inc_usage() -> int:
    USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    today = _today_kst()
    try:
        st = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
    except Exception:
        st = {}
    if st.get("date") != today:
        st = {"date": today, "count": 0}
    if st["count"] >= DAILY_CAP:
        raise RuntimeError(f"DAILY_CAP({DAILY_CAP}) reached for {today}")
    st["count"] += 1
    USAGE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    return st["count"]


def ask_support(prompt: str, model: str = DEFAULT_MODEL, timeout: int = 25) -> str:
    key = _load_key()
    _check_and_inc_usage()
    last_err = None
    for m in (model, FALLBACK_MODEL) if model != FALLBACK_MODEL else (model,):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Gemini support call failed: {last_err}")


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "한 줄만 답해줘: 지원팀 연결 OK"
    print(ask_support(q))
