#!/usr/bin/env python3
"""study_explain_video.py — 공부 자료(기계일반) 한 단원을 짧은 설명 영상으로 (261217-GB17).

explainer-video 방식만 흡수: 글 → 장면 나누기 → 화면 카드(PIL) → 한국어 음성(gTTS) → mp4.
- 유료 가입·외부 업로드 없음. 전부 이 서버 안에서 돈다(비용 0).
- 공부 자료는 기계일반만, 초보 눈높이. 완성본이라 부르지 않는다(시험본).
- 길이는 '장면' 수로 조절한다(--scenes N).

사용:
  python3 study_explain_video.py --unit v1-u1 --scenes 3
  → ~/.hermes/data/study_explain_video/v1-u1_시험본.mp4 + .json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

UNITS = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/study_90units.json")
OUT_DIR = Path("/home/fred9303/.hermes/data/study_explain_video")
FONT_B = "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"
W, H = 1280, 720


def _units():
    # 261220-144: 단원 파일이 없거나 깨지면 빈 목록으로 보고 전체가 죽지 않게 한다
    try:
        d = json.loads(UNITS.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    if not isinstance(d, dict):
        return out
    vols = d.get("volumes")
    for v in vols if isinstance(vols, list) else []:
        if not isinstance(v, dict):
            continue
        units = v.get("units")
        for u in units if isinstance(units, list) else []:
            if not isinstance(u, dict):
                continue
            uid = u.get("unit_id")
            if not uid:
                continue
            out[str(uid)] = (v, u)
    return out


def _clean_internal(text):
    # 261220-2053: 카드·음성에 내부 파일명·경로·내부코드를 그대로 내보내지 않는다
    t = str(text or "")
    t = re.sub(r"~?(?:/[A-Za-z0-9_.\-]+)+/?", " ", t)
    t = re.sub(r"\b[\w\-]+\.(?:json|py|js|html|css|md|mp4|mp3|png|jpe?g|txt|db|sqlite|sh|ya?ml)\b", " ", t, flags=re.I)
    t = re.sub(r"\bv\d+-u\d+\b", " ", t, flags=re.I)
    t = re.sub(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", " ", t)
    return " ".join(t.split())


def _brief(text, n=220):
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 220
    n = max(0, n)
    t = _clean_internal(text)
    t = t.replace("**", "").replace("###", " ")
    return t[:n] + ("…" if len(t) > n else "")


def _sections(body):
    """body_md 를 '### 제목' 으로 나눈다 → [(제목, 본문)]"""
    out, cur_t, cur = [], "", []
    for line in str(body or "").splitlines():
        if line.startswith("### "):
            if cur_t or cur:
                out.append((cur_t, "\n".join(cur).strip()))
            cur_t = line[4:].strip()
            cur = []
        else:
            cur.append(line)
    if cur_t or cur:
        out.append((cur_t, "\n".join(cur).strip()))
    return out


def _wrap(draw, text, font, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _card(path, title, body, idx, total):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (W, H), (18, 24, 38))
    d = ImageDraw.Draw(img)
    f_title = ImageFont.truetype(FONT_B, 56)
    f_body = ImageFont.truetype(FONT_B, 38)
    f_small = ImageFont.truetype(FONT_B, 26)
    d.rectangle([0, 0, W, 12], fill=(250, 204, 21))
    d.text((70, 60), title[:40], font=f_title, fill=(255, 255, 255))
    yy = 170
    for ln in _wrap(d, body, f_body, W - 140):
        if yy > H - 120:
            break
        d.text((70, yy), ln, font=f_body, fill=(226, 232, 240))
        yy += 58
    d.text((70, H - 70), "기계일반 · 초보 눈높이 시험본 · %d/%d" % (idx, total), font=f_small, fill=(148, 163, 184))
    img.save(path)


def _dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True, timeout=20)
    try:
        return float((r.stdout or "0").strip().splitlines()[0])
    except Exception:
        return 0.0


def build(unit_id, n_scenes=3):
    t0 = time.time()
    us = _units()
    if unit_id not in us:
        raise SystemExit("그런 단원이 없어요: %s (예: v1-u1)" % unit_id)
    vol, u = us[unit_id]
    try:
        n_scenes = int(n_scenes)
    except (TypeError, ValueError):
        n_scenes = 3
    secs = _sections(u.get("body_md") or "")
    # 261220-1228: 제목이 없으면 내부 단원코드(unit_id)를 제목·음성으로 노출하지 않는다
    _t = _clean_internal(u.get("title_main") or u.get("title") or "")
    if not _t or _t == unit_id:
        _t = "기계일반 단원"
    scenes = [{"kicker": "오늘의 단원", "title": _t,
               "text": _brief(u.get("summary") or u.get("title_main") or "기계일반 단원", 200)}]
    for t, b in secs[:max(0, n_scenes - 1)]:
        _st = _clean_internal(t or "")
        if not _st or _st == unit_id:
            _st = "본문"
        scenes.append({"kicker": "장면", "title": _st, "text": _brief(b, 200)})
    # 261220-1228: 요청 장면보다 적게 만들면 성공으로 숨기지 않고 음성합성 전에 멈춘다
    if len(scenes) < n_scenes:
        return {"ok": False, "unit": unit_id,
                "notes": ["요청한 장면 %d개 중 %d개만 만들 수 있어요(본문 장 부족). 음성합성 전에 멈춰요"
                          % (n_scenes, len(scenes))],
                "elapsed_sec": round(time.time() - t0, 1)}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    work = OUT_DIR / ("_work_" + unit_id)
    work.mkdir(exist_ok=True)

    from gtts import gTTS
    segs, notes = [], []
    for i, sc in enumerate(scenes, 1):
        mp3 = work / ("s%02d.mp3" % i)
        png = work / ("s%02d.png" % i)
        mp4 = work / ("s%02d.mp4" % i)
        t1 = time.time()
        try:
            gTTS(sc["title"] + ". " + sc["text"], lang="ko").save(str(mp3))
            notes.append("tts %d ok %.1fs" % (i, time.time() - t1))
        except Exception as e:  # noqa: BLE001
            notes.append("tts %d FAIL %s" % (i, str(e)[:80]))
            continue
        dsec = _dur(mp3)
        _card(png, sc["title"], sc["text"], i, len(scenes))
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(png),
                            "-i", str(mp3), "-c:v", "libx264", "-tune", "stillimage", "-r", "25",
                            "-c:a", "aac", "-b:a", "96k", "-pix_fmt", "yuv420p", "-shortest",
                            "-t", "%.2f" % (dsec + 0.4), str(mp4)], capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            notes.append("ffmpeg %d FAIL %s" % (i, (r.stderr or "")[:120]))
            continue
        segs.append(mp4)
        notes.append("scene %d '%s' %.1fs" % (i, sc["title"][:20], dsec))

    # 261220-985: 장면 일부만 성공하면 성공으로 숨기지 않고 기존 시험본을 덮지 않는다
    if len(segs) != len(scenes):
        notes.append("장면 %d/%d만 성공해 기존 시험본을 지키고 멈춰요" % (len(segs), len(scenes)))
        return {"ok": False, "unit": unit_id, "notes": notes, "elapsed_sec": round(time.time() - t0, 1)}
    lst = work / "list.txt"
    lst.write_text("\n".join("file '%s'" % p.name for p in segs), encoding="utf-8")
    final = OUT_DIR / (unit_id + "_시험본.mp4")
    tmp_final = OUT_DIR / (unit_id + "_시험본.tmp.mp4")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                        "-i", str(lst), "-c", "copy", str(tmp_final)],
                       capture_output=True, text=True, cwd=str(work), timeout=120)
    if r.returncode != 0:
        notes.append("concat FAIL " + (r.stderr or "")[:120])
        try: tmp_final.unlink()
        except OSError: pass
        return {"ok": False, "unit": unit_id, "notes": notes}
    os.replace(tmp_final, final)
    meta = {"ok": True, "unit": unit_id, "title": u.get("title"),
            "scenes": len(segs), "duration_sec": round(_dur(final), 1),
            "bytes": final.stat().st_size, "elapsed_sec": round(time.time() - t0, 1),
            "cost": 0, "file": str(final), "notes": notes}
    _meta = OUT_DIR / (unit_id + "_시험본.json")
    _meta_tmp = OUT_DIR / (unit_id + "_시험본.json.tmp")
    _meta_tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(_meta_tmp, _meta)
    return meta


def _scenes_arg(value):
    n = int(value)
    if not 1 <= n <= 10:
        raise argparse.ArgumentTypeError("--scenes는 1~10 사이여야 합니다")
    return n


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument("--unit", default="v1-u1")
    ap.add_argument("--scenes", type=_scenes_arg, default=3, help="장면 수(1~10, 기본 3)")
    a = ap.parse_args()
    if not 1 <= a.scenes <= 10:
        ap.error("--scenes 는 1에서 10 사이여야 합니다 (받은 값: %s)" % a.scenes)
    _result = build(a.unit, a.scenes)
    print(json.dumps(_result, ensure_ascii=False, indent=1))
    # 261220-456: 실패(ok=false)를 성공 종료로 숨기지 않는다
    sys.exit(0 if isinstance(_result, dict) and _result.get("ok") else 1)
