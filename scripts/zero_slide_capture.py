#!/usr/bin/env python3
"""슬라이드 장면 캡처를 노트 구간 옆에 자동 삽입 (261217-RR02).

- 기본 실행: 장면 전환 감지 + 중복 제거 결과만 출력(읽기 전용, 캡처 파일 안 만듦).
- --apply: 캡처 jpg와 노트 삽입용 마크다운 조각을 --out 폴더에 쓴다.
- --note <파일>: --apply와 함께 쓰면 노트 끝에 캡처 구간을 붙인다(백업 후).
개인 학습용 로컬 영상 파일만 대상으로 한다. 다운로드 기능 없음.
"""
import argparse, json, re, shutil, subprocess, sys
from pathlib import Path

def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)

def duration(video):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(video)])
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0

def scene_times(video, threshold):
    """ffmpeg scene 필터로 장면 전환 시각(초) 목록을 얻는다."""
    r = run(["ffmpeg", "-i", str(video), "-filter:v",
             f"select='gt(scene,{threshold})',showinfo",
             "-f", "null", "-"])
    times = []
    for m in re.finditer(r"pts_time:([0-9.]+)", r.stderr):
        times.append(round(float(m.group(1)), 2))
    return times

def ahash(video, t):
    """t초 프레임을 8x8 흑백으로 줄여 평균 해시(64비트)를 만든다."""
    r = subprocess.run(
        ["ffmpeg", "-ss", str(t), "-i", str(video), "-frames:v", "1",
         "-vf", "scale=8:8,format=gray", "-f", "rawvideo", "-"],
        capture_output=True, timeout=60)
    data = r.stdout[:64]
    if len(data) < 64:
        return None
    avg = sum(data) / 64
    bits = 0
    for b in data:
        bits = (bits << 1) | (1 if b >= avg else 0)
    return bits

def dedup(video, times, max_dist):
    kept, hashes, removed = [], [], 0
    for t in times:
        h = ahash(video, t)
        if h is None:
            continue
        if any(bin(h ^ k).count("1") <= max_dist for k in hashes):
            removed += 1
            continue
        hashes.append(h)
        kept.append(t)
    return kept, removed

def ts(sec):
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

def main():
    p = argparse.ArgumentParser(description="슬라이드 장면 캡처 자동 삽입")
    p.add_argument("video", type=Path)
    p.add_argument("--threshold", type=float, default=0.4, help="장면 전환 민감도")
    p.add_argument("--max-dist", type=int, default=5, help="중복 해시 거리 상한")
    p.add_argument("--out", type=Path, default=Path("slide_captures"))
    p.add_argument("--note", type=Path, help="캡처 구간을 붙일 노트 파일")
    p.add_argument("--apply", action="store_true", help="캡처 파일과 마크다운을 실제로 쓴다")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if not a.video.exists():
        print(f"[error] 영상 파일이 없습니다: {a.video}")
        return 2
    dur = duration(a.video)
    times = [0.0] + scene_times(a.video, a.threshold)
    kept, removed = dedup(a.video, times, a.max_dist)
    result = {"video": str(a.video), "duration_sec": round(dur, 1),
              "scene_candidates": len(times), "captures": len(kept),
              "dedup_removed": removed,
              "capture_times": [ts(t) for t in kept], "applied": False}
    if a.apply:
        a.out.mkdir(parents=True, exist_ok=True)
        lines = ["", "## 슬라이드 캡처", ""]
        for i, t in enumerate(kept, 1):
            name = f"slide_{i:02d}_{ts(t).replace(':', '')}.jpg"
            run(["ffmpeg", "-y", "-ss", str(t), "-i", str(a.video),
                 "-frames:v", "1", "-q:v", "3", str(a.out / name)])
            lines += [f"### {ts(t)}", "", f"![슬라이드 {i}]({a.out.name}/{name})", ""]
        snippet = "\n".join(lines)
        (a.out / "captures.md").write_text(snippet, encoding="utf-8")
        result["applied"] = True
        result["out"] = str(a.out)
        if a.note and a.note.exists():
            shutil.copy2(a.note, str(a.note) + ".bak_rr02")
            with a.note.open("a", encoding="utf-8") as f:
                f.write(snippet)
            result["note"] = str(a.note)
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f"영상 {dur:.0f}초 · 장면 후보 {len(times)}개 · 캡처 {len(kept)}장 · "
              f"중복 제거 {removed}장 · 시각 {', '.join(result['capture_times'])}")
        print("적용함" if result["applied"] else "미리보기(읽기 전용, --apply로 캡처 생성)")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_slide_capture', 1, True)
    sys.exit(main())
