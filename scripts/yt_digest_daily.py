#!/usr/bin/env python3
import json, pathlib, subprocess, sys

SRC = pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/yt_rss_watch.json"
DIGEST = pathlib.Path.home() / ".hermes/scripts/yt_digest.py"
CARDS = pathlib.Path.home() / ".hermes/scripts/yt_3line_cards.py"

def main():
    if not SRC.exists():
        print(json.dumps({"ok": False, "error": "missing yt_rss_watch.json"}))
        return 0
    data = json.loads(SRC.read_text(encoding="utf-8"))
    vids = data.get("new_videos") or []
    done, errs = 0, []
    for v in vids[:10]:
        url = v.get("url")
        if not url:
            continue
        p = subprocess.run([sys.executable, str(DIGEST), url], capture_output=True, text=True, timeout=120)
        if p.returncode == 0:
            done += 1
        else:
            errs.append({"url": url, "rc": p.returncode})
    if CARDS.exists():
        subprocess.run([sys.executable, str(CARDS)], capture_output=True, text=True, timeout=60)
    if done > 0:
        try:
            from zr_modules.digest_and_alert import digest_and_alert
            _titles = [v.get("title") or v.get("url") for v in vids[:done]]
            digest_and_alert("yt_daily", f"유튜브 새 영상 {done}편 요약", _titles, lines=3, push_feed=True, index_inbox=True)
        except Exception:
            pass
    print(json.dumps({"ok": True, "processed": done, "total": len(vids), "errors": errs}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
