#!/usr/bin/env python3
"""0-token notification collector from droidpod-2 tablet (card/delivery/bank/clinic alerts)."""
import datetime, json, os, sys
sys.path.insert(0, "/home/fred9303/.hermes/scripts/zr_modules")
import device_core

TOKEN_FILE = "/home/fred9303/.hermes/state/.droidpod2_token.json"
OUT_FILE = "/home/fred9303/.hermes/state/droidpod2_notifications.json"
ENABLED = os.environ.get("DEVICE_NOTIF_INBOX_V1", "1") != "0"
KEYWORDS = ("결제", "승인", "입금", "출금", "배송", "도착", "병원", "보험", "약국", "예약", "취소", "보안", "인증")

def main():
    if not ENABLED:
        print(json.dumps({"ok": True, "skipped": True, "reason": "DEVICE_NOTIF_INBOX_V1=0"}))
        return 0
    r = device_core.run_ts(TOKEN_FILE, "return phone.notifications ? phone.notifications() : { unsupported: true };", timeout=25)
    raw_res = r.get("result")
    items = []
    if isinstance(raw_res, dict) and isinstance(raw_res.get("notifications"), list):
        items = raw_res["notifications"]
    elif isinstance(raw_res, list):
        items = raw_res
    matched = []
    for it in items:
        blob = json.dumps(it, ensure_ascii=False)
        hits = [k for k in KEYWORDS if k in blob]
        if hits:
            matched.append({"hits": hits, "pkg": it.get("package"), "title": str(it.get("title") or "")[:80], "text": str(it.get("text") or "")[:140]})
    out = {
        "ok": bool(r.get("ok")),
        "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "total_seen": len(items),
        "matched_count": len(matched),
        "matched": matched[:30],
    }
    device_core.atomic_write_json(OUT_FILE, out, mode=0o600)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
