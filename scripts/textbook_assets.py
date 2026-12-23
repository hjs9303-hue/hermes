#!/usr/bin/env python3
"""textbook_assets.py — 0토큰 SVG 도식 6종 + 캔들 SVG + ffmpeg 1프레임 + LRU 캐시.

261221-TB-ASSET1. LLM 호출 없음. textbook_engine_v2.py 를 건드리지 않는다.

- SVG 6종: fvg / order_block / liquidity_sweep / bos_choch / ote_fib / killzone_bar
  + prices.db ohlc 캔들 SVG. 웜아이보리 팔레트, viewBox 640x360 고정.
- 대표 [MM:SS] 프레임: yt-dlp --download-sections + ffmpeg -frames:v 1
  -vf scale=480:-1 -q:v 70 WebP(<=60KB, 영상당 최대 3프레임, 60초 타임아웃,
  동시성 1). 실패 시 조용히 svg_only 폴백 + textbook_failures.jsonl 5-Why 기록.
- assets_manifest.json + TEXTBOOK_ASSET_MAX_MB(기본 500) 초과 시 자산 캐시만
  LRU 정리(원본 대본·교재·DB는 캐시 폴더 밖이라 절대 대상이 아니다).
- load1 > 12.0 이면 자산 작업 skip. 끄기: TEXTBOOK_SVG_V1=0, FRAME_CAPTURE_V1=0.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
SVG_KINDS = ("fvg", "order_block", "liquidity_sweep", "bos_choch", "ote_fib", "killzone_bar")
# 웜아이보리 (hermes-paper-ui 토큰과 같은 계열)
C = {"bg": "#fffdf7", "soft": "#fbf8f1", "ink": "#1b1913", "muted": "#5c574b",
     "line": "#d8d2c4", "accent": "#2f5d8c", "accent2": "#a04a22",
     "up": "#b3261e", "down": "#1b64da", "calm": "#2f5d3a", "warn": "#8a5a00"}
MAX_FRAME_BYTES = 60 * 1024
MAX_FRAMES_PER_VIDEO = 3
FRAME_TIMEOUT = 60


def _flag(name):
    return os.environ.get(name, "1").strip() not in ("0", "false", "False", "off", "")


def svg_enabled():
    return _flag("TEXTBOOK_SVG_V1")


def frame_enabled():
    return _flag("FRAME_CAPTURE_V1")


def base_dir():
    env = os.environ.get("TEXTBOOK_ASSET_DIR", "").strip()
    if env:
        return Path(env)
    return Path.home() / ".hermes" / "state" / "textbook_assets"


def cache_dir():
    return base_dir() / "cache"


def manifest_path():
    return base_dir() / "assets_manifest.json"


def failures_path():
    return base_dir() / "textbook_failures.jsonl"


def max_bytes():
    raw = str(os.environ.get("TEXTBOOK_ASSET_MAX_MB", "500")).strip().upper()
    raw = raw[:-2] if raw.endswith("MB") else raw
    try:
        return int(float(raw) * 1024 * 1024)
    except ValueError:
        return 500 * 1024 * 1024


def load_limit():
    try:
        return float(os.environ.get("TEXTBOOK_ASSET_LOAD_LIMIT", "12.0"))
    except ValueError:
        return 12.0


def load_too_high():
    try:
        return os.getloadavg()[0] > load_limit()
    except OSError:
        return False


def cache_key(kind, params=None):
    payload = json.dumps({"kind": kind, "params": params or {}},
                         ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- SVG 도식
def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _svg_open(title, subtitle=""):
    return [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" '
        'width="640" height="360" role="img" aria-label="%s">' % _esc(title),
        '<rect x="0" y="0" width="640" height="360" fill="%s"/>' % C["bg"],
        '<text x="24" y="36" font-size="19" font-weight="800" fill="%s">%s</text>'
        % (C["ink"], _esc(title)),
        '<text x="24" y="58" font-size="12.5" fill="%s">%s</text>'
        % (C["muted"], _esc(subtitle)),
    ]


def _candle(parts, x, o, h, l, c, w=26):
    top, bot = min(o, c), max(o, c)
    color = C["up"] if c <= o else C["down"]  # y축 아래가 큼: c<o 이면 상승
    parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>'
                 % (x + w / 2, h, x + w / 2, l, color))
    parts.append('<rect x="%.1f" y="%.1f" width="%d" height="%.1f" fill="%s" rx="2"/>'
                 % (x, top, w, max(3.0, bot - top), color))


def _label(parts, x, y, text, color=None, anchor="middle", size=12.5, weight=700):
    parts.append('<text x="%.1f" y="%.1f" font-size="%s" font-weight="%d" '
                 'fill="%s" text-anchor="%s">%s</text>'
                 % (x, y, size, weight, color or C["ink"], anchor, _esc(text)))


def _zone(parts, x, y, w, h, fill, opacity=0.16):
    parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" '
                 'fill-opacity="%.2f" stroke="%s" stroke-dasharray="5 4" rx="4"/>'
                 % (x, y, w, h, fill, opacity, fill))


def _arrow(parts, x1, y1, x2, y2, color):
    parts.append('<defs><marker id="ah" markerWidth="8" markerHeight="8" refX="6" refY="3" '
                 'orient="auto"><path d="M0,0 L7,3 L0,6 z" fill="%s"/></marker></defs>' % color)
    parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
                 'stroke-width="2.5" marker-end="url(#ah)"/>' % (x1, y1, x2, y2, color))


def svg_diagram(kind, title=None):
    """6종 도식 SVG 문자열. 결정적(같은 입력=같은 출력)이라 캐시 키가 안정적이다."""
    if kind not in SVG_KINDS:
        raise ValueError("알 수 없는 도식: %r (가능: %s)" % (kind, ", ".join(SVG_KINDS)))
    if kind == "fvg":
        p = _svg_open(title or "FVG (공정가치갭)", "급등 뒤 빈 구간 — 되돌림에서 메워지려는 자리")
        _candle(p, 120, 260, 240, 285, 215)
        _candle(p, 190, 215, 120, 230, 135)
        _candle(p, 260, 150, 105, 165, 118)
        _zone(p, 105, 150, 420, 65, C["accent"])
        _label(p, 430, 140, "FVG 구간", C["accent"])
        _candle(p, 360, 118, 100, 175, 160)
        _arrow(p, 470, 120, 430, 175, C["accent2"])
        _label(p, 500, 115, "되돌림 진입", C["accent2"])
    elif kind == "order_block":
        p = _svg_open(title or "오더블록 (Order Block)", "큰 움직임 직전 마지막 반대 캔들 = 기관 주문 자리")
        _candle(p, 110, 180, 160, 215, 200)
        _candle(p, 175, 200, 185, 240, 228)
        _zone(p, 165, 180, 90, 68, C["accent2"], 0.20)
        _label(p, 210, 270, "오더블록", C["accent2"])
        _candle(p, 270, 228, 150, 240, 165)
        _candle(p, 340, 165, 105, 178, 120)
        _candle(p, 440, 120, 108, 205, 195)
        _arrow(p, 520, 150, 480, 205, C["accent"])
        _label(p, 530, 140, "재방문 시 반응", C["accent"])
    elif kind == "liquidity_sweep":
        p = _svg_open(title or "유동성 스윕 (Liquidity Sweep)", "전저점을 살짝 깨고 손절을 걷은 뒤 반전")
        p.append('<line x1="70" y1="250" x2="560" y2="250" stroke="%s" '
                 'stroke-dasharray="6 5" stroke-width="2"/>' % C["muted"])
        _label(p, 90, 240, "전저점", C["muted"], anchor="start")
        _candle(p, 130, 190, 175, 248, 235)
        _candle(p, 210, 235, 220, 252, 242)
        _candle(p, 300, 242, 225, 295, 238)  # 긴 아래꼬리
        _label(p, 313, 322, "스윕(꼬리)", C["up"])
        _candle(p, 390, 238, 165, 250, 180)
        _candle(p, 465, 180, 120, 192, 135)
        _arrow(p, 500, 210, 520, 140, C["calm"])
        _label(p, 520, 128, "반전", C["calm"])
    elif kind == "bos_choch":
        p = _svg_open(title or "BOS / CHoCH", "구조 돌파(BOS)는 추세 지속, 성격 변화(CHoCH)는 전환 신호")
        pts = [(90, 270), (170, 190), (240, 235), (330, 140), (400, 185), (500, 105)]
        p.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="3" '
                 'stroke-linejoin="round"/>'
                 % (" ".join("%d,%d" % q for q in pts), C["accent"]))
        for x, y in pts:
            p.append('<circle cx="%d" cy="%d" r="5" fill="%s"/>' % (x, y, C["accent"]))
        p.append('<line x1="150" y1="190" x2="560" y2="190" stroke="%s" '
                 'stroke-dasharray="6 5"/>' % C["muted"])
        _label(p, 355, 128, "BOS: 전고점 돌파", C["accent"])
        p.append('<polyline points="500,105 555,170 600,150" fill="none" stroke="%s" '
                 'stroke-width="3" stroke-dasharray="7 5"/>' % C["up"])
        _label(p, 545, 205, "CHoCH?", C["up"])
        _label(p, 170, 215, "HH", C["muted"]); _label(p, 240, 262, "HL", C["muted"])
    elif kind == "ote_fib":
        p = _svg_open(title or "OTE 피보나치 되돌림", "0.62~0.79 구간이 최적 진입(OTE) 자리")
        _candle(p, 110, 280, 265, 295, 250)
        _candle(p, 180, 250, 150, 262, 170)
        _candle(p, 250, 170, 95, 182, 110)
        levels = [(0.0, 110), (0.382, 175), (0.5, 195), (0.62, 216), (0.705, 230),
                  (0.79, 245), (1.0, 280)]
        _zone(p, 330, 216, 240, 29, C["calm"], 0.20)
        for ratio, y in levels:
            p.append('<line x1="330" y1="%d" x2="570" y2="%d" stroke="%s" '
                     'stroke-dasharray="4 4"/>' % (y, y, C["line"]))
            _label(p, 585, y + 4, "%.3f" % ratio, C["muted"], anchor="start", size=11.5)
        _label(p, 450, 208, "OTE 0.62~0.79", C["calm"])
        _candle(p, 400, 130, 118, 228, 218)
        _arrow(p, 470, 250, 500, 165, C["accent"])
        _label(p, 515, 155, "반등 기대", C["accent"])
    else:  # killzone_bar
        p = _svg_open(title or "킬존 시간대 (KST)", "변동성이 몰리는 시간대에만 진입을 노린다")
        zones = [("아시아", 0, 8, C["soft"]), ("런던 킬존", 16, 19, C["accent"]),
                 ("뉴욕 킬존", 21, 24, C["accent2"])]
        x0, x1, y = 60, 580, 150
        p.append('<rect x="%d" y="%d" width="%d" height="54" fill="%s" stroke="%s" rx="8"/>'
                 % (x0, y, x1 - x0, C["soft"], C["line"]))
        for name, h0, h1, color in zones:
            zx = x0 + (x1 - x0) * h0 / 24.0
            zw = (x1 - x0) * (h1 - h0) / 24.0
            if color != C["soft"]:
                p.append('<rect x="%.1f" y="%d" width="%.1f" height="54" fill="%s" '
                         'fill-opacity="0.28"/>' % (zx, y, zw, color))
            _label(p, zx + zw / 2, y + 33, name, C["ink"], size=12)
        for h in range(0, 25, 3):
            hx = x0 + (x1 - x0) * h / 24.0
            _label(p, hx, y + 78, "%02d시" % h, C["muted"], size=11)
        _label(p, 320, 285, "킬존 밖에서는 관망이 기본", C["muted"], size=13)
    p.append("</svg>")
    return "\n".join(p)


def candle_svg(rows, title="캔들 차트", width=640, height=360):
    """rows: [(date, open, high, low, close), ...] -> 캔들 SVG."""
    rows = [r for r in rows if r and None not in r[1:5]]
    if not rows:
        raise ValueError("캔들 데이터가 비었습니다")
    hi = max(float(r[2]) for r in rows)
    lo = min(float(r[3]) for r in rows)
    span = (hi - lo) or 1.0
    top, bot, left, right = 78, height - 42, 24, width - 76
    def Y(v):
        return top + (hi - float(v)) / span * (bot - top)
    p = _svg_open(title, "%s ~ %s · %d봉" % (rows[0][0], rows[-1][0], len(rows)))
    step = (right - left) / max(1, len(rows))
    w = max(2.0, min(18.0, step * 0.62))
    for i, r in enumerate(rows):
        x = left + step * i + (step - w) / 2
        _candle(p, x, Y(r[1]), Y(r[2]), Y(r[3]), Y(r[4]), w=w)
    for v in (hi, (hi + lo) / 2, lo):
        _label(p, width - 8, Y(v) + 4, "%.4g" % v, C["muted"], anchor="end", size=11)
    p.append("</svg>")
    return "\n".join(p)


def ohlc_rows(symbol, limit=60, db_path=None):
    db = Path(db_path) if db_path else Path.home() / ".hermes" / "data" / "prices.db"
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=15)
    try:
        rows = con.execute(
            "SELECT date, open, high, low, close FROM ohlc WHERE symbol=? "
            "ORDER BY date DESC LIMIT ?", (symbol, int(limit))).fetchall()
    finally:
        con.close()
    return list(reversed(rows))


# ---------------------------------------------------------------- 캐시/LRU
def _load_manifest():
    p = manifest_path()
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("assets"), dict):
                return d
        except Exception:
            pass
    return {"assets": {}, "updated_at": None}


def _save_manifest(m):
    base_dir().mkdir(parents=True, exist_ok=True)
    m["updated_at"] = datetime.now(KST).isoformat(timespec="seconds")
    tmp = manifest_path().with_suffix(".json.tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(manifest_path())


def _inside_cache(path):
    try:
        return Path(path).resolve().is_relative_to(cache_dir().resolve())
    except AttributeError:  # py<3.9 폴백
        return str(Path(path).resolve()).startswith(str(cache_dir().resolve()) + os.sep)


def prune_lru(limit_bytes=None):
    """캐시 폴더 안 자산만 오래된 접근 순으로 지워 상한 아래로. 삭제 목록 반환."""
    limit = max_bytes() if limit_bytes is None else int(limit_bytes)
    m = _load_manifest()
    total = sum(int(a.get("bytes", 0)) for a in m["assets"].values())
    removed = []
    if total <= limit:
        return removed
    for key, a in sorted(m["assets"].items(),
                         key=lambda kv: kv[1].get("last_access", "")):
        if total <= limit:
            break
        path = Path(a.get("path", ""))
        if not _inside_cache(path):
            continue  # 캐시 밖(원본·DB)은 절대 지우지 않는다
        try:
            if path.exists():
                path.unlink()
        except OSError:
            continue
        total -= int(a.get("bytes", 0))
        removed.append(key)
        del m["assets"][key]
    if removed:
        _save_manifest(m)
    return removed


def _store(key, kind, filename, data_bytes, meta=None):
    cache_dir().mkdir(parents=True, exist_ok=True)
    path = cache_dir() / filename
    path.write_bytes(data_bytes)
    now = datetime.now(KST).isoformat(timespec="seconds")
    m = _load_manifest()
    m["assets"][key] = {"kind": kind, "path": str(path), "bytes": len(data_bytes),
                        "created_at": m["assets"].get(key, {}).get("created_at", now),
                        "last_access": now, "meta": meta or {}}
    _save_manifest(m)
    prune_lru()
    return path


def get_svg(kind, title=None, force=False):
    """도식 SVG 캐시 경로. 꺼짐/과부하면 {ok:False, skipped:...}."""
    if not svg_enabled():
        return {"ok": False, "skipped": "TEXTBOOK_SVG_V1=0", "mode": "svg_only"}
    if load_too_high() and not force:
        return {"ok": False, "skipped": "load1>%.1f" % load_limit(), "mode": "svg_only"}
    key = cache_key(kind, {"title": title})
    m = _load_manifest()
    hit = m["assets"].get(key)
    if hit and Path(hit["path"]).exists() and not force:
        hit["last_access"] = datetime.now(KST).isoformat(timespec="seconds")
        _save_manifest(m)
        return {"ok": True, "key": key, "path": hit["path"], "cached": True}
    svg = svg_diagram(kind, title=title)
    path = _store(key, kind, "%s_%s.svg" % (kind, key[:12]), svg.encode("utf-8"))
    return {"ok": True, "key": key, "path": str(path), "cached": False,
            "bytes": len(svg.encode("utf-8"))}


def get_candle_svg(symbol, limit=60, db_path=None, force=False):
    if not svg_enabled():
        return {"ok": False, "skipped": "TEXTBOOK_SVG_V1=0", "mode": "svg_only"}
    if load_too_high() and not force:
        return {"ok": False, "skipped": "load1>%.1f" % load_limit(), "mode": "svg_only"}
    rows = ohlc_rows(symbol, limit=limit, db_path=db_path)
    if not rows:
        return {"ok": False, "skipped": "ohlc 없음: %s" % symbol, "mode": "svg_only"}
    key = cache_key("candle", {"symbol": symbol, "limit": limit, "last": rows[-1][0]})
    svg = candle_svg(rows, title="%s 캔들" % symbol)
    path = _store(key, "candle", "candle_%s_%s.svg" % (re.sub(r"[^A-Za-z0-9]+", "_", symbol),
                                                       key[:12]),
                  svg.encode("utf-8"), meta={"symbol": symbol, "rows": len(rows)})
    return {"ok": True, "key": key, "path": str(path), "rows": len(rows)}


# ---------------------------------------------------------------- 프레임 캡쳐
def _log_failure(stage, reason, context=None):
    base_dir().mkdir(parents=True, exist_ok=True)
    rec = {"ts": datetime.now(KST).isoformat(timespec="seconds"), "stage": stage,
           "reason": str(reason)[:300], "context": context or {},
           "why5": "왜: %s → 프레임은 보조 자산이라 교재 생성을 막지 않고 svg_only로 폴백" % stage}
    with open(failures_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def parse_mmss(mmss):
    m = re.fullmatch(r"(?:(\d+):)?([0-5]?\d):([0-5]\d)", str(mmss).strip())
    if not m:
        raise ValueError("[MM:SS] 형식이 아닙니다: %r" % (mmss,))
    h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
    return h * 3600 + mi * 60 + s


def _ffmpeg_frame(src, seconds, dest, timeout=FRAME_TIMEOUT):
    """ffmpeg 1프레임 WebP. 60KB 초과면 품질 낮춰 한 번 더."""
    for q in ("70", "45"):
        cmd = ["/usr/bin/ffmpeg", "-y", "-ss", str(seconds), "-i", str(src),
               "-frames:v", "1", "-vf", "scale=480:-1", "-q:v", q, str(dest)]
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if cp.returncode != 0 or not Path(dest).exists():
            raise RuntimeError("ffmpeg 실패 rc=%s %s" % (cp.returncode, (cp.stderr or "")[-200:]))
        if Path(dest).stat().st_size <= MAX_FRAME_BYTES:
            return Path(dest).stat().st_size
    raise RuntimeError("프레임이 60KB를 초과합니다: %d" % Path(dest).stat().st_size)


def capture_frame(url, mmss, video_id, force=False):
    """대표 구간 1프레임. 어떤 실패든 예외 없이 svg_only 폴백 dict 반환."""
    if not frame_enabled():
        return {"ok": False, "mode": "svg_only", "skipped": "FRAME_CAPTURE_V1=0"}
    if load_too_high() and not force:
        return {"ok": False, "mode": "svg_only", "skipped": "load1>%.1f" % load_limit()}
    try:
        seconds = parse_mmss(mmss)
    except ValueError as e:
        _log_failure("mmss_parse", e, {"video_id": video_id})
        return {"ok": False, "mode": "svg_only", "error": str(e)}
    m = _load_manifest()
    mine = [a for a in m["assets"].values()
            if a.get("kind") == "frame" and a.get("meta", {}).get("video_id") == video_id]
    if len(mine) >= MAX_FRAMES_PER_VIDEO:
        return {"ok": False, "mode": "svg_only",
                "skipped": "영상당 최대 %d프레임" % MAX_FRAMES_PER_VIDEO}
    key = cache_key("frame", {"video_id": video_id, "mmss": mmss})
    if key in m["assets"] and Path(m["assets"][key]["path"]).exists():
        return {"ok": True, "key": key, "path": m["assets"][key]["path"], "cached": True}
    # 동시성 1: 잠금 파일이 있으면 기다리지 않고 폴백
    base_dir().mkdir(parents=True, exist_ok=True)
    lock = base_dir() / ".frame.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - lock.stat().st_mtime < FRAME_TIMEOUT + 30:
            return {"ok": False, "mode": "svg_only", "skipped": "프레임 캡쳐 동시성 1"}
        lock.unlink(missing_ok=True)
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        with tempfile.TemporaryDirectory(prefix="tb_frame_") as td:
            clip = Path(td) / "clip.mp4"
            start = "%02d:%02d:%02d" % (seconds // 3600, seconds % 3600 // 60, seconds % 60)
            end_s = seconds + 2
            end = "%02d:%02d:%02d" % (end_s // 3600, end_s % 3600 // 60, end_s % 60)
            yt = subprocess.run(
                ["yt-dlp", "--no-playlist", "--download-sections",
                 "*%s-%s" % (start, end), "-f", "bv*[height<=480]/b[height<=480]/b",
                 "-o", str(clip), str(url)],
                capture_output=True, text=True, timeout=FRAME_TIMEOUT)
            if yt.returncode != 0 or not clip.exists():
                raise RuntimeError("yt-dlp 실패 rc=%s %s"
                                   % (yt.returncode, (yt.stderr or "")[-200:]))
            dest = Path(td) / "frame.webp"
            size = _ffmpeg_frame(clip, 0, dest)
            path = _store(key, "frame", "frame_%s_%s.webp" % (
                re.sub(r"[^A-Za-z0-9]+", "_", str(video_id))[:40], key[:12]),
                dest.read_bytes(), meta={"video_id": video_id, "mmss": mmss})
            return {"ok": True, "key": key, "path": str(path), "bytes": size}
    except Exception as e:  # 타임아웃 포함 전부 조용한 폴백
        _log_failure("frame_capture", e, {"video_id": video_id, "mmss": mmss})
        return {"ok": False, "mode": "svg_only", "error": str(e)[:200]}
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)


def self_test():
    checks = []

    def chk(name, cond, detail=""):
        checks.append(bool(cond))
        print("%s %s %s" % ("PASS" if cond else "FAIL", name, detail))

    with tempfile.TemporaryDirectory(prefix="tb_assets_") as td:
        os.environ["TEXTBOOK_ASSET_DIR"] = td
        os.environ["TEXTBOOK_ASSET_LOAD_LIMIT"] = "9999"  # 실서버 부하와 무관하게 검증
        for v in ("TEXTBOOK_SVG_V1", "FRAME_CAPTURE_V1"):
            os.environ.pop(v, None)
        for kind in SVG_KINDS:
            r = get_svg(kind)
            body = Path(r["path"]).read_text(encoding="utf-8") if r.get("ok") else ""
            chk("svg_%s" % kind, r.get("ok") and body.startswith("<svg")
                and 'viewBox="0 0 640 360"' in body and C["bg"] in body,
                "%sB" % len(body.encode()))
            r2 = get_svg(kind)
            chk("svg_%s_cache" % kind, r2.get("cached") is True and r2["key"] == r["key"])
        chk("cache_key_sha1_stable",
            cache_key("fvg", {"a": 1}) == cache_key("fvg", {"a": 1})
            and len(cache_key("fvg")) == 40
            and cache_key("fvg") != cache_key("ote_fib"))
        try:
            svg_diagram("nope")
            chk("bad_kind_reject", False)
        except ValueError:
            chk("bad_kind_reject", True)
        # 캔들: 합성 행 + 실 prices.db
        rows = [("2026-12-%02d" % (i + 1), 100 + i, 108 + i, 96 + i, 104 + i)
                for i in range(20)]
        chk("candle_synthetic", candle_svg(rows).count("<rect") >= 20)
        db = Path.home() / ".hermes" / "data" / "prices.db"
        if db.exists():
            real = get_candle_svg("NVDA", limit=30)
            chk("candle_prices_db", real.get("ok") and real.get("rows") == 30, str(real.get("rows")))
        else:
            chk("candle_prices_db", True, "prices.db 없는 환경이라 건너뜀")
        chk("candle_missing_symbol", (not db.exists()) or get_candle_svg("NO_SUCH_SYMBOL_XYZ").get("ok") is False)
        # LRU: 상한을 작게 잡으면 오래된 것부터 캐시 안에서만 삭제
        m = _load_manifest()
        total = sum(a["bytes"] for a in m["assets"].values())
        removed = prune_lru(limit_bytes=total // 3)
        m2 = _load_manifest()
        left = sum(a["bytes"] for a in m2["assets"].values())
        chk("lru_prune", bool(removed) and left <= total // 3,
            "removed=%d left=%d" % (len(removed), left))
        outside = Path(td) / "원본_교재.md"
        outside.write_text("지우면 안 됨", encoding="utf-8")
        prune_lru(limit_bytes=0)
        chk("lru_never_outside_cache", outside.exists())
        # 프레임: 로컬 합성 영상으로 ffmpeg 경로 검증 (네트워크 없음)
        src = Path(td) / "src.mp4"
        cp = subprocess.run(["/usr/bin/ffmpeg", "-y", "-f", "lavfi",
                             "-i", "testsrc=duration=3:size=640x360:rate=10",
                             "-pix_fmt", "yuv420p", str(src)],
                            capture_output=True, text=True, timeout=60)
        dest = Path(td) / "f.webp"
        size = _ffmpeg_frame(src, 1, dest) if cp.returncode == 0 else -1
        chk("ffmpeg_frame_webp_le60kb", 0 < size <= MAX_FRAME_BYTES, "%sB" % size)
        chk("mmss_parse", parse_mmss("03:25") == 205 and parse_mmss("1:02:03") == 3723)
        bad = capture_frame("https://127.0.0.1:9/v", "99:99", "vid_bad")
        chk("frame_bad_mmss_fallback", bad["ok"] is False and bad["mode"] == "svg_only")
        fail = capture_frame("https://127.0.0.1:9/v", "00:01", "vid_fail")
        chk("frame_fail_svg_only", fail["ok"] is False and fail["mode"] == "svg_only")
        chk("failures_logged", failures_path().exists()
            and "why5" in failures_path().read_text(encoding="utf-8"))
        # 영상당 3프레임 상한
        for i in range(3):
            _store(cache_key("frame", {"video_id": "vid_cap", "mmss": "00:0%d" % i}),
                   "frame", "cap%d.webp" % i, b"x" * 10,
                   meta={"video_id": "vid_cap", "mmss": "00:0%d" % i})
        cap = capture_frame("https://127.0.0.1:9/v", "00:09", "vid_cap")
        chk("frame_cap_3", cap["ok"] is False and "최대" in cap.get("skipped", ""))
        # 끄기/과부하 스위치
        os.environ["TEXTBOOK_SVG_V1"] = "0"
        chk("svg_off", get_svg("fvg").get("skipped") == "TEXTBOOK_SVG_V1=0")
        os.environ.pop("TEXTBOOK_SVG_V1", None)
        os.environ["FRAME_CAPTURE_V1"] = "0"
        chk("frame_off", capture_frame("u", "00:01", "v").get("skipped") == "FRAME_CAPTURE_V1=0")
        os.environ.pop("FRAME_CAPTURE_V1", None)
        os.environ["TEXTBOOK_ASSET_LOAD_LIMIT"] = "-1"
        chk("load_skip", get_svg("fvg").get("skipped", "").startswith("load1"))
        os.environ["TEXTBOOK_ASSET_LOAD_LIMIT"] = "9999"
        chk("max_mb_parse", max_bytes() == 500 * 1024 * 1024)
        os.environ["TEXTBOOK_ASSET_MAX_MB"] = "500MB"
        chk("max_mb_parse_suffix", max_bytes() == 500 * 1024 * 1024)
        os.environ.pop("TEXTBOOK_ASSET_MAX_MB", None)
    ok = all(checks)
    print("SELF-TEST %s (%d/%d)" % ("OK" if ok else "FAIL", sum(checks), len(checks)))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="교재 0토큰 자산 (261221-TB-ASSET1)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--svg", choices=SVG_KINDS)
    ap.add_argument("--candle", metavar="SYMBOL")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--frame-url")
    ap.add_argument("--mmss")
    ap.add_argument("--video-id", default="")
    ap.add_argument("--prune", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.svg:
        print(json.dumps(get_svg(a.svg), ensure_ascii=False))
    elif a.candle:
        print(json.dumps(get_candle_svg(a.candle, a.limit), ensure_ascii=False))
    elif a.frame_url:
        print(json.dumps(capture_frame(a.frame_url, a.mmss or "00:00", a.video_id),
                         ensure_ascii=False))
    elif a.prune:
        print(json.dumps({"removed": prune_lru()}, ensure_ascii=False))
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
