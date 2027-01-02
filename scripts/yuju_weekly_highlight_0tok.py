#!/usr/bin/env python3
"""yuju_weekly_highlight_0tok.py v2 — 유주(2024-05-21생) 주간 하이라이트 자동 제작 (0토큰).
롤백: YUJU_WEEKLY_HL_V1=0
v2 변경 (2027-01-02 지우 피드백 반영):
  - 뿌연 블러 배경 제거 -> 선명한 원본 비율(가로는 깔끔한 딥차콜 레터박스, 세로는 풀화면) + crf 20 고화질
  - 길이 24초 -> 약 55~60초 (영상 6컷×5.5s + 사진 8컷×3.2s, 총 14컷)
  - 자막: 투박한 borderw=3 제거 -> 애플 '추억' 스타일 작고 단정한 그림자 자막(30~36px)
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, pathlib, re, subprocess, sys, tempfile

ENABLED = os.environ.get("YUJU_WEEKLY_HL_V1", "1").strip().lower() not in ("0", "false", "off", "no")
BIRTH = dt.date(2024, 5, 21)
ALBUM_ROOT = pathlib.Path("/mnt/nas_10tb/패밀리앨범_이유주")
OUT_DIR = ALBUM_ROOT / "주간_하이라이트"
FONT_B = "/usr/share/fonts/truetype/nanum/NanumSquareB.ttf"
FONT_R = "/usr/share/fonts/truetype/nanum/NanumSquareR.ttf"
DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T")
WEEKDAYS_KO = ("월", "화", "수", "목", "금", "토", "일")

def months_old(d: dt.date) -> int:
    m = (d.year - BIRTH.year) * 12 + (d.month - BIRTH.month)
    if d.day < BIRTH.day:
        m -= 1
    return max(0, m)

def pick_evenly(items: list, k: int) -> list:
    if len(items) <= k:
        return items
    step = len(items) / float(k)
    return [items[int(i * step)] for i in range(k)]

def scan_week(end_date: dt.date, days: int = 7):
    start_date = end_date - dt.timedelta(days=days - 1)
    months = sorted({(start_date.year, start_date.month), (end_date.year, end_date.month)})
    vids, pics = [], []
    for y, mo in months:
        mdir = ALBUM_ROOT / f"{y:04d}" / f"{y:04d}-{mo:02d}"
        for kind, target in (("영상", vids), ("사진", pics)):
            d = mdir / kind
            if not d.is_dir():
                continue
            with os.scandir(d) as it:
                for e in it:
                    if not e.is_file():
                        continue
                    m = DATE_RE.match(e.name)
                    if not m:
                        continue
                    fd = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                    if start_date <= fd <= end_date:
                        target.append((fd, e.name, e.path, kind))
    vids.sort(key=lambda x: x[1])
    pics.sort(key=lambda x: x[1])
    return start_date, end_date, vids, pics

def probe_info(path: str):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", path],
        capture_output=True, text=True, timeout=10
    )
    if r.returncode != 0:
        return False, 1080, 1920
    streams = json.loads(r.stdout or "{}").get("streams", [])
    has_a = any(s.get("codec_type") == "audio" for s in streams)
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    return has_a, int(v.get("width") or 1080), int(v.get("height") or 1920)

def esc_txt_file(work: pathlib.Path, idx: int, text: str) -> str:
    fp = work / f"cap_{idx:02d}.txt"
    fp.write_text(text, encoding="utf-8")
    return str(fp).replace("\\", "/").replace(":", "\\:")


def measure_luma(path: str, kind: str) -> float:
    cmd = [
        "ffmpeg", "-v", "error", "-ss", "0.3" if kind == "영상" else "0",
        "-i", path, "-frames:v", "1",
        "-vf", "scale=64:64,signalstats,metadata=print:file=-",
        "-f", "null", "-"
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
    for line in (r.stdout or "").splitlines():
        if "lavfi.signalstats.YAVG=" in line:
            try:
                return float(line.split("=", 1)[1].strip())
            except ValueError:
                pass
    return 128.0

def auto_brightness_filter(yavg: float) -> str:
    # 목표 평균 밝기 ~132 기준, 과보정 방지(-0.06 ~ +0.10)
    delta = max(-0.06, min(0.10, (132.0 - yavg) / 360.0))
    gamma = max(0.92, min(1.18, 1.0 + delta * 1.4))
    return f"eq=brightness={delta:.3f}:gamma={gamma:.3f}:saturation=1.06"

def build_vf(cap_file: str, w: int, h: int, font: str, fontsize: int, y_expr: str = "h*0.86", yavg: float = 128.0, fade_in: bool = False, fade_out_st: float = 0.0) -> str:
    if h >= w:
        base = "scale=1080:1920:force_original_aspect_ratio=increase:flags=bicubic,crop=1080:1920"
    else:
        base = "scale=1080:1080:force_original_aspect_ratio=increase:flags=bicubic,crop=1080:1080,pad=1080:1920:0:300:color=0x111113"
    eq_f = auto_brightness_filter(yavg)
    fades = ""
    if fade_in:
        fades += ",fade=t=in:st=0:d=0.45"
    if fade_out_st > 0.1:
        fades += f",fade=t=out:st={fade_out_st:.2f}:d=1.20"
    return (
        f"{base},setsar=1,fps=30,{eq_f},format=yuv420p,"
        f"drawtext=fontfile={font}:textfile={cap_file}:fontsize={fontsize}:"
        "fontcolor=0xFFF8EC:borderw=0:shadowx=0:shadowy=3:shadowcolor=black@0.55:"
        "box=1:boxcolor=black@0.35:boxborderw=18:"
        f"x=(w-tw)/2:y={y_expr}{fades}"
    )

def main():
    if not ENABLED:
        print(json.dumps({"ok": False, "reason": "disabled_by_env"}, ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--end-date", default="")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max-vids", type=int, default=6)
    ap.add_argument("--max-pics", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    end_d = dt.date.fromisoformat(args.end_date) if args.end_date else dt.date.today()
    start_d, end_d, vids, pics = scan_week(end_d, args.days)
    chosen = sorted(pick_evenly(vids, args.max_vids) + pick_evenly(pics, args.max_pics), key=lambda x: x[1])
    m_old = months_old(end_d)

    if args.dry_run:
        print(json.dumps({
            "ok": True, "dry_run": True,
            "week": f"{start_d}~{end_d}", "months_old": m_old,
            "found_vids": len(vids), "found_pics": len(pics),
            "selected": len(chosen),
        }, ensure_ascii=False, indent=2))
        return 0

    if not chosen:
        print(json.dumps({"ok": False, "reason": "no_media_in_week", "week": f"{start_d}~{end_d}"}, ensure_ascii=False))
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"유주_주간하이라이트_{end_d.strftime('%Y%m%d')}_v4.mp4"
    out_path = OUT_DIR / out_name

    with tempfile.TemporaryDirectory(prefix="yuju_wk2_") as td:
        work = pathlib.Path(td)
        segs = []
        total = len(chosen)
        for i, (fd, nm, path, kind) in enumerate(chosen):
            seg = work / f"seg_{i:02d}.mp4"
            has_a, w, h = probe_info(path)
            wd = WEEKDAYS_KO[fd.weekday()]
            yavg = measure_luma(path, kind)
            if kind == "영상":
                dur = 5.5 if i < total - 1 else 6.0
            else:
                dur = 3.2 if i < total - 1 else 4.2
            if i == 0:
                cap = f"{start_d.strftime('%Y.%m.%d')} – {end_d.strftime('%m.%d')}\n유주 {m_old}개월"
                fs, font, y_e = 68, FONT_B, "h*0.74"
            elif i == total - 1:
                cap = f"{fd.year}.{fd.month:02d}.{fd.day:02d} ({wd})"
                fs, font, y_e = 60, FONT_B, "h*0.78"
            else:
                cap = f"{fd.month}월 {fd.day}일 ({wd})"
                fs, font, y_e = 54, FONT_B, "h*0.79"
            cap_f = esc_txt_file(work, i, cap)
            is_first = (i == 0)
            fout_st = max(0.2, dur - 1.25) if (i == total - 1) else 0.0
            vf = build_vf(cap_f, w, h, font, fs, y_e, yavg=yavg, fade_in=is_first, fade_out_st=fout_st)
            if kind == "영상":
                af_out = 1.20 if (i == total - 1) else 0.45
                if has_a:
                    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                           "-i", path, "-t", str(dur), "-vf", vf,
                           "-af", f"afade=t=in:st=0:d=0.30,afade=t=out:st={max(0.3,dur-af_out):.2f}:d={af_out:.2f}",
                           "-ar", "44100", "-ac", "2",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           "-c:a", "aac", "-b:a", "128k", str(seg)]
                else:
                    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                           "-i", path, "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                           "-t", str(dur), "-vf", vf, "-shortest",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           "-c:a", "aac", "-b:a", "128k", str(seg)]
            else:
                vf_pic = vf.replace("fps=30", f"tpad=stop_mode=clone:stop_duration={dur},fps=30")
                cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                       "-i", path,
                       "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                       "-t", str(dur), "-vf", vf_pic, "-shortest",
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                       "-c:a", "aac", "-b:a", "128k", str(seg)]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if r.returncode == 0 and seg.exists() and seg.stat().st_size > 10000:
                    segs.append(seg)
                else:
                    print(f"[skip] {i} {nm}: {r.stderr[:120]}", file=sys.stderr)
            except subprocess.TimeoutExpired:
                print(f"[skip-timeout] {i} {nm}", file=sys.stderr)

        if not segs:
            print(json.dumps({"ok": False, "reason": "no_segments_rendered"}, ensure_ascii=False))
            return 1

        lst = work / "concat.txt"
        lst.write_text("\n".join(f"file '{s}'" for s in segs) + "\n", encoding="utf-8")
        r2 = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
             "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c", "copy", "-movflags", "+faststart", str(out_path)],
            capture_output=True, text=True, timeout=30
        )
        if r2.returncode != 0:
            print(json.dumps({"ok": False, "reason": "concat_failed", "err": r2.stderr[:200]}, ensure_ascii=False))
            return 1

    pr = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size", "-of", "json", str(out_path)],
        capture_output=True, text=True, timeout=15
    )
    info = json.loads(pr.stdout or "{}").get("format", {})
    print(json.dumps({
        "ok": True,
        "week": f"{start_d}~{end_d}",
        "months_old": m_old,
        "found_vids": len(vids),
        "found_pics": len(pics),
        "cuts": len(segs),
        "out_path": str(out_path),
        "size_mb": round(int(info.get("size", 0)) / 1048576, 2),
        "duration_s": round(float(info.get("duration", 0)), 1),
    }, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
