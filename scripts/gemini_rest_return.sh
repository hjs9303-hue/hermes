#!/bin/bash
# 2026-12-17 20:00 제미나이 휴먼 해제: 상태 idle + AUTO 타이머 재시작
python3 - <<'PY'
import json
from datetime import datetime, timezone, timedelta
now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%dT%H:%M:%S+09:00")
for w in ("gemini_agent", "gemini_auto", "gemini_auto_2"):
    data = {"worker": w, "status": "idle", "ticket": None, "reset_at": None,
            "updated_at": now, "last_seen": now, "source": "muse",
            "note": "20:00 충전 뒤 자동 복귀"}
    with open(f"/home/fred9303/.hermes/worker_status/{w}.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
PY
systemctl --user start hermes-gemini-worker.timer hermes-gemini-worker-2.timer
