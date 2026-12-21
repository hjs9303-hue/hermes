#!/usr/bin/env python3
"""yt_smart_capture.py - VTT transcript timestamp-based selective YouTube frame capture

Principles:
- Never download full MP4 videos.
- Step 1 (0-token): Extract target seconds from VTT subtitles by keywords or manual timestamps.
- Step 2: Resolve stream URL via yt-dlp -g and extract single frames via ffmpeg -ss.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

YTDLP = shutil.which("yt-dlp") or str(Path.home() / ".hermes/hermes-agent/.venv/bin/yt-dlp")
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

DEFAULT_KEYWORDS = [
    "그림", "도식", "차트", "그래프", "표", "보시면", "여기", "화면",
    "사이클", "FVG", "OB", "지지", "저항", "공식", "구조", "원리",
]

def parse_vtt_segments(vtt_text: str):
    segs = []
    cur_start = None
    cur_lines = []
    ts_re = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})\s*-->\s*")
    for line in vtt_text.splitlines():
        s = line.strip()
        m = ts_re.match(s)
        if m:
            if cur_start is not None and cur_lines:
                segs.append({"sec": cur_start, "text": " ".join(cur_lines)})
            cur_start = int(m.group(1))*3600 + int(m.group(2))*60 + int(m.group(3))
            cur_lines = []
        elif s and s != "WEBVTT" and not s.startswith(("NOTE", "Kind:", "Language:")) and not s.isdigit():
            clean = re.sub(r"<[^>]+>", "", s).strip()
            if clean and (not cur_lines or clean != cur_lines[-1]):
                cur_lines.append(clean)
    if cur_start is not None and cur_lines:
        segs.append({"sec": cur_start, "text": " ".join(cur_lines)})
    return segs

def pipe_v2_enabled() -> bool:
    """마스터 롤백 스위치. YT_PIPE_V2=0 이면 기존 V1 경로 100% 유지."""
    return os.getenv("YT_PIPE_V2", "1") != "0"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def merge_vtt_segments(segs, merge_gap_sec: float = 8.0):
    """자동자막 롤링 중복 제거 + 최소 8초 간격 병합 (설계 §4-1 헛점5).

    - 직전 병합 구간과 8초 이내면 같은 구간으로 합치고, 텍스트는
      중복/포함 관계인 조각을 버리고 새 조각만 이어붙인다.
    - 반환 구간: {sec, end_sec, text, merged_count}
    """
    merged = []
    for s in sorted(segs, key=lambda x: x["sec"]):
        text = _norm_text(s["text"])
        if not text:
            continue
        if merged and (s["sec"] - merged[-1]["sec"]) < merge_gap_sec:
            cur = merged[-1]
            cur["end_sec"] = max(cur.get("end_sec", cur["sec"]), s["sec"])
            cur["merged_count"] = cur.get("merged_count", 1) + 1
            if text not in cur["text"]:
                # 롤링 자막: 토큰 단위 최대 겹침(접미사=접두사)을 찾아 새 부분만 추가
                cur_toks, new_toks = cur["text"].split(), text.split()
                overlap = 0
                for k in range(min(len(cur_toks), len(new_toks)), 0, -1):
                    if cur_toks[-k:] == new_toks[:k]:
                        overlap = k
                        break
                rest = new_toks[overlap:]
                if rest:
                    cur["text"] = (cur["text"] + " " + " ".join(rest)).strip()
            continue
        merged.append({"sec": s["sec"], "end_sec": s["sec"], "text": text, "merged_count": 1})
    return merged


def select_targets(segs, keywords, max_frames, min_gap):
    targets = []
    last_sec = -999
    for s in segs:
        matched = [k for k in keywords if k in s["text"]]
        if matched and (s["sec"] - last_sec) >= min_gap:
            targets.append({"sec": s["sec"], "reason": ",".join(matched[:3]),
                            "context": s["text"][:240]})
            last_sec = s["sec"]
            if len(targets) >= max_frames:
                break
    return targets


def run_ocr_gate(img_path, vtt_context, prev_dhash, video_id, category, ts_sec, out_dir):
    """yt_ocr_diagram_gate 훅. 실패해도 캡처 자체는 죽지 않는다.
    반환: (gate_dict 또는 None, cur_dhash 또는 prev_dhash)"""
    try:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import yt_ocr_diagram_gate as gate

        verdict, cur_dhash = gate.classify_slide_stage1(
            Path(img_path), vtt_context or "", prev_dhash)
        ocr_out = Path(out_dir) / f"{video_id}_{ts_sec:05d}s.ocr.md"
        # 캡처 도구는 이미지를 옮기지 않는다(move_image=False): 판정 기록+정제 큐 적재만.
        # 순수텍스트 이미지 정리는 라이프사이클 배치가 담당.
        applied = gate.apply_verdict(
            Path(img_path), ocr_out, verdict, video_id, category, ts_sec, move_image=False)
        return {"verdict": verdict.to_dict(), "apply": applied}, cur_dhash
    except Exception as exc:
        return {"error": str(exc)[:200]}, prev_dhash


def parse_ts_arg(ts_str: str):
    out = []
    for part in ts_str.split(","):
        p = part.strip()
        if not p: continue
        nums = [int(x) for x in p.split(":")]
        if len(nums) == 3:
            out.append(nums[0]*3600 + nums[1]*60 + nums[2])
        elif len(nums) == 2:
            out.append(nums[0]*60 + nums[1])
        else:
            out.append(nums[0])
    return out

def main():
    ap = argparse.ArgumentParser(description="유튜브 대본 기반 선택 장면 캡처")
    ap.add_argument("--url", default="", help="YouTube 영상 URL (--dry-run 시 생략 가능)")
    ap.add_argument("--keywords", default=",".join(DEFAULT_KEYWORDS), help="쉼표 구분 키워드")
    ap.add_argument("--timestamps", default="", help="직접 지정 시각 (예: 02:15,10:30)")
    ap.add_argument("--max-frames", type=int, default=6, help="최대 캡처 장수 (기본 6)")
    ap.add_argument("--min-gap", type=int, default=30, help="캡처 간 최소 간격(초)")
    ap.add_argument("--merge-gap", type=float, default=8.0, help="VTT 병합 최소 간격(초, 기본 8)")
    ap.add_argument("--out-dir", default="", help="출력 디렉토리")
    ap.add_argument("--ocr", action="store_true", help="tesseract 0토큰 OCR 텍스트 추출")
    ap.add_argument("--ocr-gate", action="store_true",
                    help="OCR/도식 2단 게이트 판정+dHash 중복 필터 (YT_PIPE_V2=1 일 때만)")
    ap.add_argument("--category", default="", help="분류 (공부/투자 등, 게이트 큐 우선순위용)")
    ap.add_argument("--dry-run", action="store_true",
                    help="네트워크 없이 VTT 병합·타깃 선별만 검증")
    ap.add_argument("--vtt-file", default="", help="dry-run/오프라인용 로컬 VTT 파일")
    args = ap.parse_args()
    if not args.dry_run and not args.url:
        ap.error("--url 이 필요합니다 (--dry-run 제외)")

    v2 = pipe_v2_enabled()
    out_dir = Path(args.out_dir) if args.out_dir else Path.home() / ".hermes/data/yt_captures"
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.vtt_file:
        segs = parse_vtt_segments(Path(args.vtt_file).read_text(encoding="utf-8", errors="replace"))
    elif args.dry_run:
        segs = []
    else:
        with tempfile.TemporaryDirectory(prefix="ytcap_") as td:
            sub_out = str(Path(td) / "sub.%(ext)s")
            subprocess.run(
                [YTDLP, "--skip-download", "--write-subs", "--write-auto-subs",
                 "--sub-langs", "ko,ko-KR,en", "--sub-format", "vtt", "--no-warnings",
                 "-o", sub_out, args.url],
                capture_output=True, text=True, timeout=45, check=False
            )
            vtts = sorted(Path(td).glob("sub*.vtt"))
            segs = parse_vtt_segments(vtts[0].read_text(encoding="utf-8", errors="replace")) if vtts else []

    raw_seg_count = len(segs)
    if v2:
        segs = merge_vtt_segments(segs, merge_gap_sec=args.merge_gap)

    targets = []
    if args.timestamps:
        for sec in parse_ts_arg(args.timestamps):
            near = " ".join(s["text"] for s in segs if abs(s["sec"] - sec) <= 15)
            targets.append({"sec": sec, "reason": "manual", "context": near[:240]})
    else:
        kws = [k.strip() for k in args.keywords.split(",") if k.strip()]
        targets = select_targets(segs, kws, args.max_frames, args.min_gap)

    if args.dry_run:
        result = {
            "dry_run": True, "pipe_v2": v2, "url": args.url,
            "transcript_segments_raw": raw_seg_count,
            "transcript_segments_merged": len(segs),
            "merge_gap_sec": args.merge_gap if v2 else None,
            "ocr_gate": bool(args.ocr_gate and v2),
            "targets_selected": len(targets), "targets": targets,
            "captured_count": 0, "frames": [],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    stream_res = subprocess.run(
        [YTDLP, "--js-runtimes", "node:/usr/bin/node", "--remote-components", "ejs:github", "--no-update", "-g", "-f", "best[height>=720][height<=1080][ext=mp4]/best[height<=1080]/18/best", "--no-warnings", args.url],
        capture_output=True, text=True, timeout=30, check=False
    )
    stream_url = stream_res.stdout.strip().splitlines()[0] if stream_res.returncode == 0 and stream_res.stdout.strip() else ""

    captured = []
    dedup_dropped = 0
    if stream_url and targets:
        vid_match = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", args.url)
        vid = vid_match.group(1) if vid_match else "video"
        prev_dhash = None
        for t in targets[:args.max_frames]:
            sec = t["sec"]
            img_path = out_dir / f"{vid}_{sec:05d}s.jpg"
            r = subprocess.run(
                [FFMPEG, "-y", "-ss", str(sec), "-i", stream_url, "-frames:v", "1", "-q:v", "2", str(img_path)],
                capture_output=True, text=True, timeout=25, check=False
            )
            if not (r.returncode == 0 and img_path.exists() and img_path.stat().st_size > 1000):
                with tempfile.TemporaryDirectory(prefix="ytsec_") as ctd:
                    ctmpl = str(Path(ctd) / "clip.%(ext)s")
                    subprocess.run(
                        [YTDLP, "--js-runtimes", "node:/usr/bin/node", "--remote-components", "ejs:github",
                         "--no-update", "--no-warnings", "--download-sections", f"*{sec}-{sec+2}",
                         "-f", "best[height>=720][height<=1080][ext=mp4]/best[height<=1080]/18/best",
                         "-o", ctmpl, args.url],
                        capture_output=True, text=True, timeout=35, check=False
                    )
                    clips = sorted(Path(ctd).glob("clip.*"))
                    if clips:
                        subprocess.run(
                            [FFMPEG, "-y", "-i", str(clips[0]), "-frames:v", "1", "-q:v", "2", str(img_path)],
                            capture_output=True, text=True, timeout=20, check=False
                        )
            if img_path.exists() and img_path.stat().st_size > 1000:
                ocr_txt = ""
                if args.ocr:
                    try:
                        or_res = subprocess.run(["tesseract", str(img_path), "stdout", "-l", "kor+eng", "--psm", "6"], capture_output=True, text=True, timeout=15, check=False)
                        ocr_txt = " ".join(or_res.stdout.split())[:350]
                    except Exception:
                        pass
                frame = {**t, "image": str(img_path), "bytes": img_path.stat().st_size, "ocr_text": ocr_txt}
                if v2 and args.ocr_gate:
                    gate_info, prev_dhash = run_ocr_gate(
                        img_path, t.get("context", ""), prev_dhash,
                        vid, args.category, sec, out_dir)
                    frame["ocr_gate"] = gate_info
                    verdict = (gate_info or {}).get("verdict") or {}
                    if verdict.get("classification") == "DUPLICATE_SKIP":
                        dedup_dropped += 1
                        continue
                    if not ocr_txt and verdict.get("ocr_text"):
                        frame["ocr_text"] = verdict["ocr_text"][:350]
                captured.append(frame)

    result = {
        "url": args.url,
        "pipe_v2": v2,
        "transcript_segments": len(segs),
        "transcript_segments_raw": raw_seg_count,
        "targets_selected": len(targets),
        "captured_count": len(captured),
        "dedup_dropped": dedup_dropped,
        "frames": captured,
    }
    (out_dir / "latest_capture.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
