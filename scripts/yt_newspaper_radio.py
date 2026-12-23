#!/usr/bin/env python3
"""아침 유튜브 핵심 신문 1장 + 2분 라디오 MP3 (0토큰, 261223-YT-NEWSPAPER-RADIO).

입력: dashboard/data/yt_rss_watch.json 의 new_videos (07:30 yt-0token-daily 수집)
출력:
  - dashboard/static/data/yt_newspaper.json   (/brief 카드가 읽음)
  - ~/.hermes/state/briefings/yt_radio_YYYYMMDD.{mp3,txt,json}
  - dashboard/static/audio/yt_radio_YYYYMMDD.mp3  (/brief 오디오 재생)
  - ~/.hermes/services/runtime/dashboard/data/study_music/yt_radio_YYYYMMDD.mp3 (+ .json)  /music '아침 라디오' 트랙
  - Syncthing 공유 폴더(Sync/아침라디오) 사본 (있을 때만)
외부 LLM 호출 없음. 무료 TTS(edge_tts -> gtts).
"""
import argparse, asyncio, datetime, json, os, pathlib, re, shutil, sys

HOME = pathlib.Path.home()
DASH = HOME / ".hermes/services/runtime/dashboard"
SRC = DASH / "data/yt_rss_watch.json"
OUT_JSON = DASH / "static/data/yt_newspaper.json"
BRIEF_DIR = HOME / ".hermes/state/briefings"
STATIC_AUDIO = DASH / "static/audio"
UPLOAD_DIR = DASH / "data/study_music"
SYNC_DIRS = [pathlib.Path("/proc/8736/root/var/syncthing/Sync/아침라디오"),
             pathlib.Path("/var/syncthing/Sync/아침라디오")]
KST = datetime.timezone(datetime.timedelta(hours=9))
CAT_KO = {"투자": "투자", "시사·독서": "시사·독서", "AI·테크": "AI·테크", "공부": "공부",
          "생활·쇼핑": "생활·쇼핑", "youtube": "유튜브"}


def _write_atomic(path: pathlib.Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def pick_items(new_videos, limit=5):
    rows = [v for v in (new_videos or []) if isinstance(v, dict) and v.get("title")]
    rows.sort(key=lambda v: str(v.get("published") or ""), reverse=True)
    per, picked = {}, []
    for v in rows:
        c = str(v.get("cat") or "기타")
        if per.get(c, 0) >= 2:
            continue
        seen = any(p["title"] == v.get("title") for p in picked)
        if seen:
            continue
        per[c] = per.get(c, 0) + 1
        picked.append({
            "video_id": v.get("video_id") or "",
            "title": re.sub(r"\s+", " ", str(v.get("title"))).strip()[:120],
            "channel": str(v.get("channel") or "")[:60],
            "cat": c,
            "url": v.get("url") or "",
            "published": str(v.get("published") or "")[:16].replace("T", " "),
        })
        if len(picked) >= limit:
            break
    return picked


def build_script(items, now):
    d = now.strftime("%m월 %d일")
    lines = [f"{d} 아침, 유튜브 핵심 신문 라디오입니다. 오늘 새로 올라온 영상 {len(items)}개만 짧게 전해 드립니다."]
    for i, it in enumerate(items, 1):
        label = CAT_KO.get(it["cat"], "주요")
        ch = (it["channel"] or "").replace(" - ", " ").strip()
        lines.append(f"{i}번, {label} 소식. {ch} 채널의 '{it['title']}'.")
    lines.append("자세한 내용은 오늘의 핵심 신문 카드에서 확인하세요. 좋은 하루 되세요.")
    return " ".join(lines)


def tts(text, path: pathlib.Path):
    try:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, "ko-KR-SunHiNeural", rate="+8%").save(str(path)))
        if path.exists() and path.stat().st_size > 0:
            return "edge"
    except Exception:
        pass
    from gtts import gTTS
    gTTS(text, lang="ko").save(str(path))
    return "gtts"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-tts", action="store_true")
    a = ap.parse_args()
    now = datetime.datetime.now(KST)
    stamp = now.strftime("%Y%m%d")

    try:
        src = json.loads(SRC.read_text(encoding="utf-8"))
    except Exception as e:
        print(json.dumps({"ok": False, "why": "yt_rss_watch.json 못 읽음", "error": type(e).__name__}, ensure_ascii=False))
        return 1
    items = pick_items(src.get("new_videos") or [], max(1, min(a.limit, 8)))
    if not items:
        print(json.dumps({"ok": False, "why": "new_videos 비어 기존 신문을 지키고 멈춰요", "src_generated_at": src.get("generated_at")}, ensure_ascii=False))
        return 1

    script = build_script(items, now)
    payload = {
        "ok": True,
        "date": now.strftime("%Y-%m-%d"),
        "weekday": "월화수목금토일"[now.weekday()],
        "generated_at": now.strftime("%Y-%m-%d %H:%M"),
        "src_generated_at": src.get("generated_at") or "",
        "headline": items[0]["title"],
        "items": items,
        "radio": {"script": script, "chars": len(script), "mp3": "", "url": "", "seconds": 0},
    }
    if a.dry_run:
        print(json.dumps({"ok": True, "dry_run": True, "items": len(items), "chars": len(script),
                          "script": script}, ensure_ascii=False))
        return 0

    BRIEF_DIR.mkdir(parents=True, exist_ok=True)
    mp3 = BRIEF_DIR / f"yt_radio_{stamp}.mp3"
    txt = BRIEF_DIR / f"yt_radio_{stamp}.txt"
    meta = BRIEF_DIR / f"yt_radio_{stamp}.json"
    engine = ""
    if not a.no_tts:
        tmp = BRIEF_DIR / f"yt_radio_{stamp}.mp3.tmp"
        try:
            engine = tts(script, tmp)
            if tmp.stat().st_size <= 0:
                raise RuntimeError("empty mp3")
            os.replace(tmp, mp3)
        except Exception as e:
            try:
                tmp.unlink()
            except OSError:
                pass
            print(json.dumps({"ok": False, "why": "TTS 실패 — 기존 라디오를 지켰어요", "error": type(e).__name__}, ensure_ascii=False))
            return 1
    if mp3.is_file():
        payload["radio"]["mp3"] = str(mp3)
        payload["radio"]["url"] = f"/static/audio/yt_radio_{stamp}.mp3"
        payload["radio"]["bytes"] = mp3.stat().st_size
        payload["radio"]["engine"] = engine
        try:
            _write_atomic(STATIC_AUDIO / f"yt_radio_{stamp}.mp3", mp3.read_bytes())
        except Exception as e:
            payload["radio"]["static_copy_error"] = type(e).__name__
        try:
            UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(mp3, UPLOAD_DIR / f"yt_radio_{stamp}.mp3")
            side = {"title": f"아침 라디오 브리핑 ({now.month}월 {now.day}일)", "artist": "유튜브 핵심 신문",
                    "kind": "brief", "icon": "📰", "duration": 120}
            _write_atomic(UPLOAD_DIR / f"yt_radio_{stamp}.json", json.dumps(side, ensure_ascii=False).encode())
        except Exception as e:
            payload["radio"]["music_copy_error"] = type(e).__name__
        for sd in SYNC_DIRS:
            try:
                if sd.parent.is_dir():
                    sd.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(mp3, sd / f"yt_radio_{stamp}.mp3")
                    _write_atomic(sd / f"yt_radio_{stamp}.txt", (script + "\n").encode("utf-8"))
                    payload["radio"]["sync_dir"] = str(sd)
                    break
            except Exception:
                continue
        try:
            txt.write_text(script + "\n", encoding="utf-8")
            meta.write_text(json.dumps({"date": stamp, "items": items, "script": script,
                                        "mp3": str(mp3), "engine": engine}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    _write_atomic(OUT_JSON, json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8"))
    print(json.dumps({"ok": True, "items": len(items), "date": payload["date"], "chars": len(script),
                      "mp3": payload["radio"].get("mp3", ""), "bytes": payload["radio"].get("bytes", 0),
                      "engine": engine, "json": str(OUT_JSON)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
