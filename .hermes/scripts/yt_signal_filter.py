#!/usr/bin/env python3
"""yt_signal_filter.py — 유튜브 메타/자막 수집 전 0토큰 잡음 차단 필터.

설계 정본: ~/.hermes/data/gemini_replies/REPLY_ASK_2026-12-21_유튜브_정예3축_다이어트_신규채널추천_심층자문.md (3-1, 3-2)
지우님 확정 지시(261221-YT-CURATION2):
  - YT_CURATION_V2=1 기본 ON / =0 즉시 롤백 (v1: 필터 없이 전부 통과)
  - 4분류(투자/공부/AI·테크/시사·독서) 정본 유지
  - 3분 미만 쇼츠(공부 P0 예외 60초)·60분 초과 라이브·협찬/자극 키워드·72시간 중복 시황·커뮤니티 120자 미만 차단
LLM 호출 0회. 표준 라이브러리만 사용(redis 있으면 쓰고 없으면 JSON 상태 파일).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# ── 롤백 스위치 ────────────────────────────────────────────────────────────
V2_ENV = "YT_CURATION_V2"


def curation_v2_enabled() -> bool:
    """YT_CURATION_V2=0/false/off 이면 v1(필터 없음)로 즉시 롤백."""
    return os.environ.get(V2_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


# ── 기본 설정 (채널 정본에 설정이 없을 때의 안전한 기본값) ────────────────
DEFAULT_GLOBAL = {
    "min_duration_sec": 180,
    "max_duration_sec": 3600,
    "block_shorts": True,
    "daily_max_videos_per_channel": 2,
    "community_post_daily_cap": 3,
    "community_min_chars": 120,
    "duplicate_window_hours": 72,
    "duplicate_similarity": 0.65,
    "bypass_min_duration_sec": 60,
    # 2026-12-22 keyring_4: YouTube RSS 에는 길이가 없어 Gate 1(쇼츠/장시간)이
    # 운영에서 한 번도 발동하지 않았다. 길이 미확인 항목만 yt-dlp 로 채운다.
    "enrich_duration_via_ytdlp": True,
    "enrich_duration_max_videos": 12,
    "enrich_duration_timeout_sec": 45,
    "global_block_keywords": [
        "브이로그", "vlog", "일상", "먹방", "여행", "Q&A", "구독자 이벤트",
        "협찬", "유료광고", "멤버십 전용", "라이브 풀버전", "다시보기",
        "폭락 임박", "무조건 사세요", "10배 급등", "긴급 속보", "인생 역전",
    ],
}

# 4분류 → 설계 회신의 축 이름 매핑
CAT_TO_AXIS = {
    "투자": "invest_pension_chart",
    "공부": "study_busan_metro_d150",
    "AI·테크": "ai_homeserver_zero_token",
    "시사·독서": "current_affairs_reading",
}

# 축별 시그널 키워드(설계 회신 값 + 시사·독서 신설분). 정본 JSON에 axes 가 있으면 그쪽을 우선한다.
DEFAULT_AXIS_SIGNALS = {
    "invest_pension_chart": [
        "무한매수", "VR", "밸류리밸런싱", "리밸런싱", "ISA", "연금저축", "IRP",
        "배당", "ETF", "SCHD", "TQQQ", "SOXL", "13F", "FOMC", "CPI", "금리",
        "차트", "ICT", "지지", "저항", "추세", "손절", "익절", "비중", "절세", "세금",
    ],
    "study_busan_metro_d150": [
        "공기업", "NCS", "기계", "철도", "전기", "면접", "기출", "운전", "법령",
        "부산교통공사", "도시철도", "철도안전법", "전동차", "제동", "신호",
    ],
    "ai_homeserver_zero_token": [
        "AI", "LLM", "에이전트", "홈서버", "도커", "파이썬", "코딩", "자동화",
        "프롬프트", "n8n", "GPT", "클로드", "Claude", "API",
    ],
    "current_affairs_reading": [
        "경제", "시사", "책", "독서", "세계", "정치", "사회", "역사", "인문",
    ],
}


# ── 유틸 ──────────────────────────────────────────────────────────────────
def tokenize_ko_en(text: str) -> Set[str]:
    cleaned = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", (text or "").lower())
    return {t for t in cleaned.split() if len(t) >= 2}


def jaccard_similarity(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _load_state(path: str) -> Dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(path: str, state: Dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ── 필터 상태 (일일 상한 + 72시간 중복 시황) ──────────────────────────────
class FilterState:
    """일일 채널 상한·커뮤니티 상한·최근 제목(72h)을 담는 작은 상태.

    redis(:6379)가 있으면 해시로 두고, 없으면 JSON 파일로 저장한다.
    """

    def __init__(self, path: str = "~/.hermes/state/yt_signal_filter.json", use_redis: bool = True):
        self.path = str(Path(path).expanduser())
        self.redis = None
        if use_redis:
            try:
                import redis  # type: ignore

                r = redis.Redis(host="127.0.0.1", port=6379, socket_timeout=1, decode_responses=True)
                r.ping()
                self.redis = r
            except Exception:
                self.redis = None
        self.state = _load_state(self.path) if self.redis is None else {}
        if self.redis is None:
            self.state.setdefault("day", _today())
            self.state.setdefault("channel_counts", {})
            self.state.setdefault("community_counts", {})
            self.state.setdefault("recent_titles", {})

    # --- 일일 상한 ---
    def channel_count_today(self, channel_key: str) -> int:
        day = _today()
        if self.redis is not None:
            v = self.redis.hget(f"ytf:chan:{day}", channel_key)
            return int(v or 0)
        if self.state.get("day") != day:
            self.state.update({"day": day, "channel_counts": {}, "community_counts": {}})
        return int(self.state.get("channel_counts", {}).get(channel_key, 0))

    def bump_channel(self, channel_key: str) -> int:
        n = self.channel_count_today(channel_key) + 1
        if self.redis is not None:
            k = f"ytf:chan:{_today()}"
            self.redis.hset(k, channel_key, n)
            self.redis.expire(k, 2 * 86400)
            return n
        self.state.setdefault("channel_counts", {})[channel_key] = n
        return n

    def community_count_today(self, channel_key: str) -> int:
        day = _today()
        if self.redis is not None:
            return int(self.redis.hget(f"ytf:comm:{day}", channel_key) or 0)
        if self.state.get("day") != day:
            self.state.update({"day": day, "channel_counts": {}, "community_counts": {}})
        return int(self.state.get("community_counts", {}).get(channel_key, 0))

    def bump_community(self, channel_key: str) -> int:
        n = self.community_count_today(channel_key) + 1
        if self.redis is not None:
            k = f"ytf:comm:{_today()}"
            self.redis.hset(k, channel_key, n)
            self.redis.expire(k, 2 * 86400)
            return n
        self.state.setdefault("community_counts", {})[channel_key] = n
        return n

    # --- 72시간 중복 시황 ---
    def recent_titles(self, axis: str, window_hours: int = 72) -> List[str]:
        cutoff = time.time() - window_hours * 3600
        if self.redis is not None:
            key = f"ytf:recent:{axis}"
            self.redis.zremrangebyscore(key, 0, cutoff)
            return [x.split("|", 1)[1] for x in self.redis.zrange(key, 0, -1) if "|" in x]
        items = self.state.get("recent_titles", {}).get(axis, [])
        return [t for ts, t in items if ts >= cutoff]

    def add_title(self, axis: str, title: str, window_hours: int = 72) -> None:
        now = time.time()
        if self.redis is not None:
            key = f"ytf:recent:{axis}"
            self.redis.zadd(key, {f"{now}|{title}": now})
            self.redis.expire(key, window_hours * 3600 + 3600)
            return
        items = [x for x in self.state.get("recent_titles", {}).get(axis, []) if x[0] >= now - window_hours * 3600]
        items.append([now, title])
        self.state.setdefault("recent_titles", {})[axis] = items[-200:]

    def save(self) -> None:
        if self.redis is None:
            _save_state(self.path, self.state)


# ── 길이 보강 (RSS 에 duration 이 없을 때만, 실패는 통과) ─────────────────
def enrich_missing_durations(videos: List[Dict], global_cfg: Optional[Dict] = None) -> int:
    """duration_sec 이 없는 항목의 길이를 yt-dlp 한 번 호출로 채운다.

    YouTube RSS(media:content)에는 duration 속성이 없다(실측). 그래서 Gate 1
    (3분 미만 쇼츠 / 60분 초과 라이브)이 운영에서 발동하지 않았다.
    원칙: 실패는 조용히 통과(fail-open) — 길이를 못 재면 예전처럼 둔다.
    반환: 실제로 채운 개수.
    """
    gcfg = dict(DEFAULT_GLOBAL)
    gcfg.update(global_cfg or {})
    if not gcfg.get("enrich_duration_via_ytdlp", True):
        return 0
    targets = [v for v in videos if v.get("duration_sec") is None and v.get("video_id")]
    if not targets:
        return 0
    cap = int(gcfg.get("enrich_duration_max_videos", 12) or 12)
    targets = targets[:cap]
    import shutil as _shutil
    import subprocess
    import sys as _sys
    filled = 0
    # yt-dlp 는 이 서버에서 모듈이 아니라 hermes-agent venv 의 실행 파일이다(실측).
    # 바이너리를 먼저 찾고, 없으면 python -m 으로 한 번 더 시도한다.
    binp = _shutil.which("yt-dlp") or str(Path.home()/".hermes/hermes-agent/.venv/bin/yt-dlp")
    head = [binp] if Path(binp).exists() else [_sys.executable, "-m", "yt_dlp"]
    try:
        cmd = head + ["--no-warnings", "--skip-download",
               "--print", "%(id)s\t%(duration)s"] + [
            "https://www.youtube.com/watch?v=" + str(v["video_id"]) for v in targets]
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=int(gcfg.get("enrich_duration_timeout_sec", 45) or 45))
        table = {}
        for line in (out.stdout or "").splitlines():
            parts = line.split("\t")
            if len(parts) == 2 and parts[1] not in ("", "NA", "None"):
                try:
                    table[parts[0].strip()] = int(float(parts[1]))
                except ValueError:
                    pass
        for v in targets:
            dur = table.get(str(v["video_id"]))
            if dur is not None:
                v["duration_sec"] = dur
                v["duration_source"] = "yt_dlp"
                filled += 1
    except Exception:
        return 0
    return filled


# ── 핵심 판정 ─────────────────────────────────────────────────────────────
def evaluate_video_zero_token(
    video: Dict,
    channel_cfg: Dict,
    axis_cfg: Dict,
    global_cfg: Dict,
    recent_titles: Optional[List[str]] = None,
    channel_key: Optional[str] = None,
    state: Optional[FilterState] = None,
) -> Tuple[bool, str]:
    """반환: (통과 여부, 사유). LLM 호출 0회, 자막 다운로드 전 메타데이터만으로 판정."""
    title = str(video.get("title", "") or "").strip()
    desc = str(video.get("description", "") or "").strip()
    combined = f"{title}\n{desc[:400]}"
    bypass = bool(channel_cfg.get("bypass_keyword_filter", False))

    # Gate 1: 길이 / 쇼츠 컷
    is_short = bool(video.get("is_short", False)) or "#shorts" in title.lower() or "/shorts/" in str(video.get("url", ""))
    duration = video.get("duration_sec")
    if global_cfg.get("block_shorts", True) and is_short and not bypass:
        return False, "DROP_SHORT: 쇼츠 차단"
    if duration is not None:
        duration = int(duration)
        min_dur = int(global_cfg.get("bypass_min_duration_sec", 60)) if bypass else int(global_cfg.get("min_duration_sec", 180))
        max_dur = int(channel_cfg.get("max_duration_sec_override", global_cfg.get("max_duration_sec", 3600)))
        if duration < min_dur:
            return False, f"DROP_TOO_SHORT: {duration}s < {min_dur}s"
        if duration > max_dur:
            return False, f"DROP_TOO_LONG: {duration}s > {max_dur}s (장시간 라이브 컷)"

    # 채널당 일일 상한
    cap = int(global_cfg.get("daily_max_videos_per_channel", 2) or 0)
    if state is not None and cap and channel_key:
        if state.channel_count_today(channel_key) >= cap:
            return False, f"DROP_DAILY_CAP: 채널 일일 상한 {cap}건 초과"

    # Gate 2: 글로벌 노이즈 블랙리스트
    for bad in global_cfg.get("global_block_keywords", []):
        if bad and bad.lower() in combined.lower():
            return False, f"DROP_NOISE_KEYWORD: '{bad}'"

    # Gate 2-2: 채널별 추가 필수 키워드 / 축별 시그널 키워드
    if not bypass:
        extra_req = channel_cfg.get("extra_include_keywords") or channel_cfg.get("filter_keywords")
        if extra_req:
            if not any(str(k).lower() in combined.lower() for k in extra_req):
                return False, "DROP_CHANNEL_FILTER: 채널 필수 키워드 미포함"
        else:
            axis_req = axis_cfg.get("required_signal_keywords", [])
            if axis_req and not any(str(k).lower() in combined.lower() for k in axis_req):
                return False, "DROP_AXIS_SIGNAL: 축별 실전 키워드 미포함"

    # Gate 3: 72시간 내 동일 축 중복 시황 제거
    sim_th = float(global_cfg.get("duplicate_similarity", 0.65))
    cur_tokens = tokenize_ko_en(title)
    for prev in (recent_titles or []):
        sim = jaccard_similarity(cur_tokens, tokenize_ko_en(prev))
        if sim >= sim_th:
            return False, f"DROP_DUPLICATE_TOPIC: 유사도 {sim:.2f} ('{prev[:30]}')"

    return True, "PASS_SIGNAL"


def evaluate_community_post(post: Dict, global_cfg: Dict) -> Tuple[bool, str]:
    """커뮤니티 게시글: 본문 120자 미만·링크만 있는 글 드롭."""
    text = str(post.get("text") or post.get("content") or "").strip()
    min_chars = int(global_cfg.get("community_min_chars", 120))
    if len(text) < min_chars:
        return False, f"DROP_COMMUNITY_SHORT: {len(text)}자 < {min_chars}자"
    stripped = re.sub(r"https?://\S+", "", text).strip()
    if len(stripped) < 20:
        return False, "DROP_COMMUNITY_LINK_ONLY: 링크만 있는 글"
    return True, "PASS_SIGNAL"


def filter_videos(
    videos: List[Dict],
    channels_by_key: Dict[str, Dict],
    channels_cfg: Optional[Dict] = None,
    global_cfg: Optional[Dict] = None,
    state: Optional[FilterState] = None,
    axis_signals: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[Dict], List[Dict]]:
    """RSS 가 뽑은 new_videos 목록을 필터한다. (통과 목록, 드롭 기록 목록)"""
    if not curation_v2_enabled():
        return list(videos), []

    gcfg = dict(DEFAULT_GLOBAL)
    gcfg.update(global_cfg or {})
    sig = dict(DEFAULT_AXIS_SIGNALS)
    sig.update(axis_signals or {})
    if channels_cfg and isinstance(channels_cfg.get("axes"), dict):
        for ax, v in channels_cfg["axes"].items():
            if isinstance(v, dict) and v.get("required_signal_keywords"):
                sig[ax] = v["required_signal_keywords"]

    enrich_missing_durations(videos, gcfg)

    passed, dropped = [], []
    for v in videos:
        key = v.get("channel") or v.get("channel_id") or ""
        ch = channels_by_key.get(key) or {}
        cat = ch.get("cat") or v.get("cat") or ""
        axis = CAT_TO_AXIS.get(cat, cat or "")
        axis_cfg = {"required_signal_keywords": sig.get(axis, [])}
        recent = state.recent_titles(axis) if (state is not None and axis) else []
        ok, reason = evaluate_video_zero_token(
            v, ch, axis_cfg, gcfg, recent, channel_key=key or None, state=state
        )
        if ok:
            if state is not None:
                state.bump_channel(key or "")
                if axis:
                    state.add_title(axis, str(v.get("title", "")))
            v2 = dict(v)
            v2["filter"] = {"pass": True, "reason": reason, "axis": axis}
            passed.append(v2)
        else:
            dropped.append({
                "video_id": v.get("video_id"), "title": v.get("title"),
                "channel": v.get("channel"), "cat": cat, "axis": axis, "reason": reason,
            })
    if state is not None:
        state.save()
    return passed, dropped


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="유튜브 0토큰 잡음 필터 (단독 시험용)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        g = dict(DEFAULT_GLOBAL)
        ax = {"required_signal_keywords": DEFAULT_AXIS_SIGNALS["invest_pension_chart"]}
        ch = {"cat": "투자"}
        cases = [
            ({"title": "TQQQ 무한매수 VR 리밸런싱 전략", "duration_sec": 900}, True),
            ({"title": "오늘 브이로그", "duration_sec": 900}, False),
            ({"title": "짧은 쇼츠", "duration_sec": 40, "is_short": True}, False),
            ({"title": "3시간 라이브", "duration_sec": 10800}, False),
            ({"title": "그냥 잡담", "duration_sec": 900}, False),
        ]
        for v, want in cases:
            ok, why = evaluate_video_zero_token(v, ch, ax, g, [])
            print("OK " if ok == want else "FAIL", ok, why, "|", v["title"])
        print("V2 enabled:", curation_v2_enabled())
