#!/usr/bin/env python3
"""음악앱 0토큰 경량 추천 스코어링 + track_uid 은닉 (261220-APP3).

설계정본: 공유/제미나이_설계정본/2026-12-20_음악앱_추천알고리즘_설계.md
원칙: 사용자 화면·API 응답·오류 어디에도 NAS 경로·내부 IP·파일 구조를 드러내지 않는다.
LLM 호출 0회, 결정론적 선형 스캔만 쓴다.
"""
from __future__ import annotations
import hashlib, math, re
from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class TrackMeta:
    track_uid: str
    bpm: Optional[float] = None
    mood: Optional[str] = None
    completion_rate: float = 0.0
    liked: bool = False
    hour_affinity: float = 0.0
    hours_since_last_play: float = 0.0
    recent_20_played: bool = False
    consecutive_skips: int = 0

def _num(v, default=0.0):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    f = float(v)
    return f if math.isfinite(f) else default

def _clamp01(v):
    return max(0.0, min(1.0, _num(v)))

def score_track(t, target_bpm=None, target_mood=None, jitter=0.0):
    skips = max(0, int(_num(getattr(t, "consecutive_skips", 0))))
    skip_damp = max(0.2, 1.0 - 0.25 * min(skips, 3))
    h_i = min(1.0, (0.75 * _clamp01(t.completion_rate) + (0.25 if t.liked else 0.0)) * skip_damp)
    t_i = _clamp01(t.hour_affinity)
    if not target_mood or not t.mood:
        m_i = 0.5
    else:
        m_i = 1.0 if t.mood == target_mood else 0.25
    tb = _num(target_bpm, None) if target_bpm is not None else None
    bpm = _num(t.bpm, None) if t.bpm is not None else None
    b_i = 0.5 if (tb is None or bpm is None) else math.exp(-abs(bpm - tb) / 25.0)
    f_i = min(1.0, max(0.0, _num(t.hours_since_last_play)) / (24.0 * 7.0))
    p_i = (0.75 if t.recent_20_played else 0.0) + min(0.25, 0.1 * skips)
    raw = 0.30*h_i + 0.20*t_i + 0.20*m_i + 0.15*b_i + 0.15*f_i - 0.35*p_i
    j = max(0.0, min(0.05, _num(jitter)))
    return round(max(0.0, min(1.0, raw + j)), 4)

def pick_next_queue(catalog, target_bpm=None, target_mood=None, top_k=20):
    rows = [t for t in (catalog or []) if isinstance(getattr(t, "track_uid", None), str) and t.track_uid]
    k = max(0, int(_num(top_k, 20)))
    scored = sorted(rows, key=lambda tr: score_track(tr, target_bpm, target_mood), reverse=True)
    return [tr.track_uid for tr in scored[:k]]

def make_track_uid(internal_id):
    """내부 식별자를 예측 어려운 불투명 ID로 바꾼다. 경로 문자열을 넣어도 밖으로 안 샌다."""
    s = str(internal_id or "")
    return "trk_" + hashlib.sha256(("musewave-track-v1:" + s).encode("utf-8")).hexdigest()[:12]

def stream_url(track_uid):
    uid = re.sub(r"[^A-Za-z0-9_-]", "", str(track_uid or ""))[:64]
    return f"/api/v1/media/{uid}/stream" if uid else ""

def cover_url(track_uid):
    uid = re.sub(r"[^A-Za-z0-9_-]", "", str(track_uid or ""))[:64]
    return f"/api/v1/media/{uid}/cover" if uid else ""

_LEAK = re.compile(r"(/mnt/[^\s\"\']*|/home/[^\s\"\']*|[A-Za-z]:\\\\[^\s\"\']*|\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b|nas_10tb|tail[0-9a-f]+\.ts\.net)", re.I)
def sanitize_public(value):
    """응답에 나갈 값에서 내부 경로·IP·호스트 흔적을 지운다."""
    if isinstance(value, str):
        return _LEAK.sub("", value).strip()
    if isinstance(value, dict):
        return {k: sanitize_public(v) for k, v in value.items()
                if not re.search(r"(path|nas|host|ip|file_?dir)", str(k), re.I)}
    if isinstance(value, (list, tuple)):
        return [sanitize_public(v) for v in value]
    return value

def resolve_track_uid(songs, track_uid):
    """불투명 ID로 곡을 찾는다. 못 찾으면 None. 내부 경로는 호출자만 본다."""
    uid = str(track_uid or "")
    if not uid.startswith("trk_"):
        return None
    for i, s in enumerate(songs or []):
        if not isinstance(s, dict):
            continue
        if make_track_uid(s.get("youtube_id") or s.get("title") or i) == uid:
            return s
    return None

if __name__ == "__main__":
    demo = [TrackMeta("trk_a", 120, "upbeat", 0.9, True, 0.8, 200),
            TrackMeta("trk_b", None, None, 0.1, False, 0.1, 1, True, 3)]
    print(pick_next_queue(demo, 122, "upbeat"))
