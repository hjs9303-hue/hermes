#!/usr/bin/env python3
import datetime, json, os, pathlib, subprocess, sys

SRC = pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/yt_rss_watch.json"
OUT = pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/yt_digest_daily_last.json"
DIGEST = pathlib.Path.home() / ".hermes/scripts/yt_digest.py"
CARDS = pathlib.Path.home() / ".hermes/scripts/yt_3line_cards.py"
FIX_ON = os.environ.get("YT_DIGEST_DAILY_FIX_V1", "1") != "0"

def main():
    if not SRC.exists():
        print(json.dumps({"ok": False, "error": "missing yt_rss_watch.json"}))
        return 0
    data = json.loads(SRC.read_text(encoding="utf-8"))
    vids = data.get("new_videos") or []
    done, errs, saved = 0, [], []
    for v in vids[:10]:
        url = v.get("url")
        if not url:
            continue
        if FIX_ON:
            try:
                p = subprocess.run([sys.executable, str(DIGEST), url], capture_output=True, text=True, timeout=120)
                if p.returncode == 0:
                    done += 1
                    _out = (p.stdout or "").strip()
                    _sum = ""
                    try:
                        _jd = json.loads(_out.splitlines()[-1]) if _out else {}
                        _sum = _jd.get("summary") or ""
                    except Exception:
                        _sum = ""
                    saved.append({
                        "url": url,
                        "video_id": v.get("video_id", ""),
                        "title": v.get("title", ""),
                        "channel": v.get("channel", ""),
                        "summary": _sum[:4000],
                        "digest_out": _out[:4000],
                    })
                else:
                    errs.append({"url": url, "rc": p.returncode, "err": (p.stderr or "")[-200:]})
            except subprocess.TimeoutExpired:
                errs.append({"url": url, "rc": -1, "err": "timeout_120s"})
            except Exception as exc:
                errs.append({"url": url, "rc": -2, "err": f"{type(exc).__name__}: {exc}"[:200]})
        else:
            p = subprocess.run([sys.executable, str(DIGEST), url], capture_output=True, text=True, timeout=120)
            if p.returncode == 0:
                done += 1
            else:
                errs.append({"url": url, "rc": p.returncode})
    if FIX_ON:
        try:
            OUT.parent.mkdir(parents=True, exist_ok=True)
            tmp = OUT.with_suffix(".json.tmp")
            tmp.write_text(json.dumps({
                "updated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                "processed": done,
                "total": len(vids),
                "deferred_over_10": max(0, len(vids) - 10),
                "items": saved,
                "errors": errs,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(OUT)
        except Exception:
            pass
    if CARDS.exists():
        try:
            if FIX_ON:
                # 오늘 새 영상 요약을 3줄 카드 입력으로 연결 (INGEST1_digest.json 고정 해소)
                if saved:
                    _ci = pathlib.Path.home() / ".hermes/data/yt_captures/yt_digest_daily_cards.json"
                    _ci.parent.mkdir(parents=True, exist_ok=True)
                    _ci_tmp = _ci.with_suffix(".json.tmp")
                    _ci_tmp.write_text(json.dumps({"items": [
                        {"video_id": s.get("video_id"), "title": s.get("title"),
                         "lead": s.get("summary") or s.get("digest_out", ""),
                         "keyword_hits": {}}
                        for s in saved]}, ensure_ascii=False), encoding="utf-8")
                    _ci_tmp.replace(_ci)
                    _env = dict(os.environ)
                    _env["YT_CARDS_SRC"] = str(_ci)
                    subprocess.run([sys.executable, str(CARDS)], capture_output=True, text=True, timeout=60, env=_env)
            else:
                subprocess.run([sys.executable, str(CARDS)], capture_output=True, text=True, timeout=60)
        except Exception:
            pass
    if done > 0:
        try:
            from zr_modules.digest_and_alert import digest_and_alert
            _titles = [s.get("title") or s.get("url") for s in saved] if (FIX_ON and saved) else [v.get("title") or v.get("url") for v in vids[:done]]
            digest_and_alert("yt_daily", f"유튜브 새 영상 {done}편 요약", _titles, lines=3, push_feed=True, index_inbox=True)
        except Exception:
            pass
    print(json.dumps({"ok": True, "processed": done, "total": len(vids), "errors": errs, "fix_on": FIX_ON}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
