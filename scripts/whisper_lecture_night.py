#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261223-STUDY-WHISPER1: 새벽 저부하 전용 faster-whisper 강의 음성->텍스트 변환 & NVMe FTS5 색인.

원칙:
- 01:00~05:30 KST 이고 5분 평균 부하(load5) < 15.0 일 때만 1편씩 순차 실행 (낮 주간 대량 변환 차단)
- 인우/ 폴더 절대 조회·접근 금지
- 원본 파일 delete=0 (읽기 전용)
- 부산교통공사 운전직 직접 자료만 포함 (코레일/KORAIL 0건)
"""
import argparse
import json
import math
import os
import sqlite3
import struct
import sys
import tempfile
import wave
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

STUDY_ROOT = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
DASH_DATA = Path("/home/fred9303/.hermes/services/runtime/dashboard/data")
OUT_DIR = DASH_DATA / "study_transcripts"
INDEX_JSON = DASH_DATA / "study_lecture_transcripts.json"
FTS_DB = Path("/home/fred9303/.hermes/data/nvme_fts_index.db")

MEDIA_EXTS = {".mp4", ".mp3", ".m4a", ".wav", ".mkv", ".webm", ".aac"}
SKIP_DIR_KEYWORDS = ("인우", "공부방_음악", "코레일", "korail", "99_중복_임시_정리")
MAX_LOAD5 = 15.0


def _is_forbidden_path(p):
    s = str(p).lower()
    return ("인우" in s) or ("코레일" in s) or ("korail" in s)


def check_night_guard(now_kst=None, load5=None):
    """새벽 저부하 시간대(01:00~05:30 KST) 및 load5 < 15.0 가드 확인."""
    now = now_kst or datetime.now(ZoneInfo("Asia/Seoul"))
    hm = now.hour * 60 + now.minute
    in_window = (60 <= hm <= 330)  # 01:00 ~ 05:30
    if load5 is None:
        try:
            load5 = float(os.getloadavg()[1])
        except OSError:
            load5 = 0.0
    low_load = load5 < MAX_LOAD5
    ok = in_window and low_load
    reason = "ok"
    if not in_window:
        reason = f"outside_night_window({now.strftime('%H:%M')} KST, allowed 01:00~05:30)"
    elif not low_load:
        reason = f"high_load5({load5:.2f} >= {MAX_LOAD5})"
    return {
        "ok": ok,
        "in_window": in_window,
        "low_load": low_load,
        "kst_time": now.strftime("%Y-%m-%d %H:%M:%S KST"),
        "load5": round(load5, 2),
        "reason": reason,
    }


def _fmt_ts_md(sec):
    s = max(0, int(sec))
    m, r = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{r:02d}" if h else f"{m:02d}:{r:02d}"


def _fmt_ts_srt(sec):
    ms_total = max(0, int(round(sec * 1000)))
    s, ms = divmod(ms_total, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def discover_lectures():
    """인우/ 및 코레일/KORAIL 제외 후 부산교통공사 운전직 강의 미디어 탐색 (원본 읽기 전용)."""
    found = []
    if not STUDY_ROOT.is_dir():
        return found
    for root, dirs, files in os.walk(STUDY_ROOT):
        dirs[:] = [
            d for d in sorted(dirs)
            if not any(kw in d.lower() for kw in SKIP_DIR_KEYWORDS)
        ]
        if _is_forbidden_path(root):
            continue
        for fn in sorted(files):
            p = Path(root) / fn
            if p.suffix.lower() not in MEDIA_EXTS:
                continue
            if _is_forbidden_path(p):
                continue
            found.append(p)
    return found


def _index_fts(md_path, title, body, db_path=None):
    """NVMe FTS5 docs_fts 테이블에 타임스탬프 대본 색인."""
    if _is_forbidden_path(md_path) or "코레일" in body.lower() or "korail" in body.lower():
        return False
    target = Path(db_path) if db_path else FTS_DB
    target.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(target), timeout=15)
    try:
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(path, title, body)")
        con.execute("DELETE FROM docs_fts WHERE path=?", (str(md_path),))
        con.execute(
            "INSERT INTO docs_fts(path, title, body) VALUES(?,?,?)",
            (str(md_path), title, body),
        )
        con.commit()
    finally:
        con.close()
    return True


def _update_manifest(entry):
    INDEX_JSON.parent.mkdir(parents=True, exist_ok=True)
    items = []
    if INDEX_JSON.is_file():
        try:
            raw = json.loads(INDEX_JSON.read_text(encoding="utf-8"))
            items = [it for it in (raw.get("items") or []) if isinstance(it, dict)]
        except Exception:
            items = []
    items = [it for it in items if it.get("source_path") != entry.get("source_path")]
    items.insert(0, entry)
    INDEX_JSON.write_text(
        json.dumps({"ok": True, "updated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"), "items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def transcribe_one(media_path, model_size="small", out_dir=None, fts_db=None, update_manifest=True):
    """faster-whisper(compute_type='int8')로 단일 음성/영상 파일을 Markdown + SRT 변환."""
    from faster_whisper import WhisperModel

    src = Path(media_path)
    if _is_forbidden_path(src) or not src.is_file():
        return {"ok": False, "error": "forbidden_or_missing_source"}

    out_base = Path(out_dir) if out_dir else OUT_DIR
    out_base.mkdir(parents=True, exist_ok=True)
    stem = src.stem
    md_path = out_base / f"{stem}.md"
    srt_path = out_base / f"{stem}.srt"

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(src), language="ko", beam_size=1, vad_filter=True)

    md_lines = [f"# {stem}", ""]
    srt_lines = []
    seg_count = 0
    for idx, seg in enumerate(segments, start=1):
        txt = (seg.text or "").strip()
        if not txt:
            continue
        if "코레일" in txt.lower() or "korail" in txt.lower():
            continue
        seg_count += 1
        md_lines.append(f"- [{_fmt_ts_md(seg.start)} - {_fmt_ts_md(seg.end)}] {txt}")
        srt_lines.append(f"{seg_count}\n{_fmt_ts_srt(seg.start)} --> {_fmt_ts_srt(seg.end)}\n{txt}\n")

    md_body = "\n".join(md_lines) + "\n"
    md_path.write_text(md_body, encoding="utf-8")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    _index_fts(md_path, stem, md_body, db_path=fts_db)
    if update_manifest:
        _update_manifest({
            "title": stem,
            "source_path": str(src),
            "md_path": str(md_path),
            "srt_path": str(srt_path),
            "segments": seg_count,
            "duration_sec": round(float(getattr(info, "duration", 0.0) or 0.0), 1),
            "delete": 0,
            "created_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        })
    return {
        "ok": True,
        "source": str(src),
        "md_path": str(md_path),
        "srt_path": str(srt_path),
        "segments": seg_count,
        "delete": 0,
    }


def _make_dummy_wav(wav_path, seconds=2, sr=16000):
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(sr * seconds):
            val = int(800 * math.sin(2 * math.pi * 440 * i / sr))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def run_self_test():
    """더미 2초 WAV로 faster-whisper int8 변환·가드·금지경로 차단·FTS5 색인 검증."""
    guard_day = check_night_guard(
        now_kst=datetime(2026, 12, 23, 14, 0, tzinfo=ZoneInfo("Asia/Seoul")),
        load5=1.0,
    )
    guard_night = check_night_guard(
        now_kst=datetime(2026, 12, 23, 2, 30, tzinfo=ZoneInfo("Asia/Seoul")),
        load5=2.0,
    )
    guard_high_load = check_night_guard(
        now_kst=datetime(2026, 12, 23, 2, 30, tzinfo=ZoneInfo("Asia/Seoul")),
        load5=18.5,
    )
    assert not guard_day["ok"], "주간 시간대 차단이 동작해야 합니다"
    assert guard_night["ok"], "새벽 저부하 시간대는 허용되어야 합니다"
    assert not guard_high_load["ok"], "고부하(load5>=15) 차단이 동작해야 합니다"
    assert _is_forbidden_path("/mnt/nas_10tb/인우/test.mp4")
    assert _is_forbidden_path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습자료/코레일/a.mp4")

    with tempfile.TemporaryDirectory(prefix="whisper_selftest_") as td:
        td_p = Path(td)
        wav_p = td_p / "busan_metro_dummy.wav"
        _make_dummy_wav(wav_p, seconds=2)
        res = transcribe_one(
            wav_p,
            model_size="tiny",
            out_dir=td_p / "out",
            fts_db=td_p / "test_fts.db",
            update_manifest=False,
        )
        assert res["ok"], f"transcribe_one failed: {res}"
        assert Path(res["md_path"]).is_file()
        assert Path(res["srt_path"]).is_file()
        con = sqlite3.connect(str(td_p / "test_fts.db"))
        cnt = con.execute("SELECT count(*) FROM docs_fts").fetchone()[0]
        con.close()
        assert cnt == 1, f"FTS5 row count expected 1, got {cnt}"

    return {
        "ok": True,
        "guard_day_blocked": not guard_day["ok"],
        "guard_night_allowed": guard_night["ok"],
        "guard_high_load_blocked": not guard_high_load["ok"],
        "forbidden_filter_ok": True,
        "whisper_int8_ok": True,
        "fts5_ok": True,
    }


def main():
    ap = argparse.ArgumentParser(description="새벽 저부하 전용 faster-whisper 강의 변환기")
    ap.add_argument("--model", default="small", choices=["tiny", "base", "small"])
    ap.add_argument("--max-files", type=int, default=1)
    ap.add_argument("--check-guard", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        out = run_self_test()
        print(json.dumps(out, ensure_ascii=False))
        return 0

    guard = check_night_guard()
    if args.check_guard:
        print(json.dumps(guard, ensure_ascii=False))
        return 0

    if not guard["ok"]:
        print(json.dumps({"ok": False, "skipped": True, "guard": guard}, ensure_ascii=False))
        return 0

    done_sources = set()
    if INDEX_JSON.is_file():
        try:
            raw = json.loads(INDEX_JSON.read_text(encoding="utf-8"))
            for it in (raw.get("items") or []):
                if isinstance(it, dict) and it.get("source_path"):
                    done_sources.add(it["source_path"])
        except Exception:
            pass

    pending = [p for p in discover_lectures() if str(p) not in done_sources]
    results = []
    for src in pending[:max(1, args.max_files)]:
        results.append(transcribe_one(src, model_size=args.model))

    print(json.dumps({"ok": True, "processed": len(results), "pending_left": max(0, len(pending) - len(results)), "results": results}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
