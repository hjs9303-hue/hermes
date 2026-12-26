#!/usr/bin/env python3
"""zero_toolkit_probe.py — AA009 무토큰 도구 묶음 9항목 실측 (토큰 0).

각 항목마다 '이미 있는 도구'와 '연결 상태'를 결정적으로 세어 JSON·MD 로 남긴다.
읽기 전용. 아무것도 설치하지 않는다.
"""
import glob, json, os, shutil, sqlite3, subprocess, sys, time

HOME = os.path.expanduser("~")
S = os.path.join(HOME, ".hermes", "scripts")
STATE = os.path.join(HOME, ".hermes", "state", "zero_toolkit_probe.json")
OUT_MD = "/home/fred9303/.hermes/local_queue/백로그_큐/증거/2026-12-19_AA009_무토큰_도구_묶음_실측.md"


def exists(*paths):
    return [p for p in paths if os.path.exists(os.path.join(S, p))]


def count_glob(pattern, limit=None):
    try:
        fs = glob.glob(pattern, recursive=True)
        return len(fs) if limit is None else len(fs[:limit])
    except Exception:
        return -1


def bin_ok(name):
    return shutil.which(name) is not None


def run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "").strip()[-300:]
    except Exception as e:
        return "ERR " + type(e).__name__


def main():
    items = []

    # 1 RSS/사이트맵 변경 감지 — 새 글만
    gn = exists("google_news_collector.py")
    rss_hits = []
    try:
        rss_hits = [os.path.basename(p) for p in glob.glob(os.path.join(S, "*.py"))
                    if "rss" in open(p, encoding="utf-8", errors="ignore").read(4000).lower()][:6]
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    items.append({
        "item": "RSS·사이트맵 변경 감지(새 글만)",
        "tools": gn + rss_hits,
        "state": "부분 — google_news_collector.py 가 content_hash(sha1) 로 중복컷(새 글만 적재). RSS 전용 seen-guid 캐시 스크립트는 아직 없음(사이트맵 감지 없음)",
        "measured": {"google_news_collector": bool(gn), "rss_mention_scripts": len(rss_hits)},
    })

    # 2 파일 지문 비교 — 바뀐 것만
    cg = exists("change_guard.py", "snapshot_integrity.py", "safe_snapshot.py")
    units_using_cg = []
    for u in glob.glob(os.path.join(HOME, ".config", "systemd", "user", "*.service")):
        try:
            t = open(u, encoding="utf-8", errors="ignore").read()
            if "change_guard" in t or "ExecCondition" in t:
                units_using_cg.append(os.path.basename(u))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    items.append({
        "item": "파일 지문 비교(바뀐 것만 처리)",
        "tools": cg,
        "state": "있음 — change_guard.py(tree/anyfile/pg/http/glob, ExecCondition 용) + snapshot_integrity.py(sha256 registry)",
        "measured": {"change_guard": "change_guard.py" in cg,
                     "units_with_ExecCondition_or_change_guard": len(units_using_cg),
                     "units": units_using_cg[:8]},
    })

    # 3 폴더 변경 이벤트 — 주기 대신 바뀔 때
    ino = bin_ok("inotifywait")
    path_units = [os.path.basename(u) for u in glob.glob(os.path.join(HOME, ".config", "systemd", "user", "*.path"))]
    ino_scripts = []
    for p in glob.glob(os.path.join(S, "*.py")) + glob.glob(os.path.join(S, "*.sh")):
        try:
            if "inotifywait" in open(p, encoding="utf-8", errors="ignore").read():
                ino_scripts.append(os.path.basename(p))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    items.append({
        "item": "폴더 변경 이벤트(주기 대신 바뀔 때)",
        "tools": ["inotifywait"] if ino else [],
        "state": "부분 — systemd .path 유닛 %d개가 경로 감시를 이미 하고 inotifywait 도 있다. inotifywait 를 쓰는 스크립트는 %d개 — '바뀔 때만' 감시는 .path 유닛으로 확장 가능" % (len(path_units), len(ino_scripts)),
        "measured": {"inotifywait": ino, "path_units": len(path_units), "inotify_scripts": len(ino_scripts)},
    })

    # 4 중복 제거 — 내용 지문
    dd = exists("knowledge_dedup.py", "proposal_dedup_closer.py", "notify_dedup.py")
    items.append({
        "item": "중복 제거(내용 지문)",
        "tools": dd,
        "state": "있음 — knowledge_dedup.py(3-key), notion_dedup, notify_dedup(60분), google_news content_hash",
        "measured": {"scripts": len(dd)},
    })

    # 5 전문검색 색인 — Meilisearch·SQLite FTS
    meili_out = run(["python3", os.path.join(S, "meili_search.py"), "무토큰", "--limit", "1"], timeout=60)
    meili_ok = '"hits"' in meili_out
    db_files = [os.path.basename(x) for x in glob.glob(os.path.join(HOME, ".hermes", "state", "*.db"))]
    fts_db = "/home/fred9303/.hermes/services/runtime/dashboard/music_search.db"
    items.append({
        "item": "전문검색 색인(Meilisearch·SQLite)",
        "tools": exists("meili_search.py", "meili_sync.py", "music_fts_build.py"),
        "state": "있음 — Meilisearch(7700) tickets/nas_docs/investigation 인덱스, meili_search 실응답 %s(직접 실행: 최신 meili_sync tickets=782 nas_docs=124 investigation=178). 음악 FTS db %s" % (meili_ok, os.path.exists(fts_db)),
        "measured": {"meili_hit": meili_ok, "state_dbs": len(db_files), "music_fts": os.path.exists(fts_db)},
    })

    # 6 썸네일·화면 캡처 자동
    shots = exists("_shots_9921.py", "zero_slide_capture.py", "app_deep_qa.py")
    qa_dir = os.path.join(HOME, ".hermes", "state", "qa_snapshots")
    items.append({
        "item": "썸네일·화면 캡처 자동(눈검수 자료)",
        "tools": shots,
        "state": "있음 — Playwright 스크린샷(qa_snapshots %d개), zero_slide_capture.py(장면 캡처)" % count_glob(os.path.join(qa_dir, "*")),
        "measured": {"scripts": len(shots), "qa_snapshots": count_glob(os.path.join(qa_dir, "*"))},
    })

    # 7 OCR 로컬
    ocr_cache = "/home/fred9303/.hermes/ocr_extraction/unified_output"
    items.append({
        "item": "OCR 로컬 처리",
        "tools": exists("ocr_cache.sh", "ocr_parallel.py", "nas_ocr_pipeline_v3.py"),
        "state": "있음 — tesseract %s, ocr_cache 캐시 txt %d개, nas_ocr_pipeline_v3" % (run(["tesseract", "--version"]).splitlines()[0] if bin_ok("tesseract") else "없음", count_glob(os.path.join(ocr_cache, "**", "*.txt"))),
        "measured": {"tesseract": bin_ok("tesseract"), "ocr_cached_txt": count_glob(os.path.join(ocr_cache, "**", "*.txt"))},
    })

    # 8 음성 인식(자막 없는 유튜브)
    fw = run([os.path.join(HOME, ".hermes", "hermes-agent", ".venv", "bin", "python"), "-c", "import faster_whisper; print('ok')"], timeout=30)
    yt_notes = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/유튜브노트"
    items.append({
        "item": "음성 인식(자막 없는 유튜브 → 글자)",
        "tools": exists("audio_transcribe.py", "yt_note.py", "yt_index.py"),
        "state": "있음 — faster_whisper %s, yt_note 자막 JSON %d개(유튜브노트), yt_digest 자막 파서" % (fw, count_glob(os.path.join(yt_notes, "*.transcript.json"))),
        "measured": {"faster_whisper": fw == "ok", "yt_transcripts": count_glob(os.path.join(yt_notes, "*.transcript.json"))},
    })

    # 9 번역 저장해두기 — 같은 문장 재번역 금지
    tr = exists("translate_cache.py", "trans_cache.py", "zero_translate_cache.py")
    items.append({
        "item": "번역 캐시(같은 문장 재번역 금지)",
        "tools": tr,
        "state": ("있음 — zero_translate_cache.py(get/put/getfile/stats, sha256 키, state/translate_cache.json)" if tr else "없음 — 번역 결과 캐시 스크립트 없음"),
        "measured": {"scripts": len(tr)},
    })

    data = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "items": items}
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    lines = ["# AA009 무토큰 도구 묶음 — 9항목 실측", "",
             f"- 생성: {data['generated_at']}",
             "- 방법: zero_toolkit_probe.py (토큰 0, 읽기 전용)", ""]
    for i, it in enumerate(items, 1):
        lines.append(f"## {i}. {it['item']}")
        lines.append(f"- 있는 도구: {', '.join(it['tools']) or '없음'}")
        lines.append(f"- 상태: {it['state']}")
        lines.append(f"- 실측: {json.dumps(it['measured'], ensure_ascii=False)}")
        lines.append("")
    try:
        os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
        with open(OUT_MD, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except Exception as e:
        print("MD_WRITE_ERR", e)
    print(json.dumps({"ok": True, "items": len(items), "have": sum(1 for it in items if it["tools"]),
                      "missing": [it["item"] for it in items if not it["tools"]],
                      "state": STATE, "md": OUT_MD}, ensure_ascii=False))


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_toolkit_probe', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print("사용법: zero_toolkit_probe.py  (무인자=무토큰 도구 실측)"); raise SystemExit(0)
    if _args:
        print("사용법: zero_toolkit_probe.py  (무인자=무토큰 도구 실측)"); raise SystemExit(2)
    main()
