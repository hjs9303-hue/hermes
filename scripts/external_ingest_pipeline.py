#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""external_ingest_pipeline.py — 0토큰 외부 유입 → 무료 3줄 요약 → pgvector/Meili 색인
                                   + 제미나이_함 회신 → 지원팀 요약·티켓 초안 폐루프.

무엇을 하나
  1) 유입(ingest)
     - 텔레그램: ~/.hermes/data/tg_realtime.jsonl (새 줄만, chat 별 묶음) → 3줄 요약 → 색인
     - 카페·스레드: ~/.hermes/data/zero_reports/social_compound/raw/*.md (새 파일만) → 3줄 요약 → 색인
     - 중요메일: ~/.hermes/state/mail.json 의 pending / ~/.hermes/data/mail_ingest.jsonl (있을 때만)
     - 웹 변경감지: ~/.hermes/state/changedetection_brief.json 의 바뀐 항목(261225 확장)
     - 유튜브 대본: ~/.hermes/data/youtube_archive/**/transcripts 최신 파일(261225 확장)
     - 카라킵 북마크: ~/.hermes/services/karakeep/data/db.db 읽기 전용(261225 확장)
     → free_llm_helper.summarize_3lines (실패 시 로컬 발췌 폴백, 0토큰)
     → auto_digest_pipeline Meili(auto_digest) + pgvector_hybrid_search doc_embeddings(source=external_ingest)
     → state/external_ingest_state.json 에 처리 위치·본 해시 멱등 저장.
  2) 제미나이_함 회신(reply)
     - /mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함/REPLY_*.md 새 회신만
     → free_llm_helper 지원팀 role-2 로 핵심 3선·실행 티켓 초안 JSON 추출(실패 시 로컬 규칙 폴백)
     → state/gemini_reply_triage.json 에 멱등 저장(파일명+sha256; 바뀌면 재분석).
     첫 실행은 기존 회신을 기준선(baseline)으로만 기록하고 가장 최근 1건만 분석한다.

원칙
  - 예외를 밖으로 던지지 않는다(timer_hub 15m/1h 안전 등록). 부분 실패는 결과 JSON에 남긴다.
  - LLM 은 free_llm_helper(무료 경로)만 쓴다. 유료 API 없음.
  - 멱등: 같은 유입/같은 회신은 다시 요약·색인하지 않는다.

사용 예
  python3 external_ingest_pipeline.py --mode=ingest
  python3 external_ingest_pipeline.py --mode=gemini
  python3 external_ingest_pipeline.py --mode=all --json
  python3 external_ingest_pipeline.py --mode=ingest --dry-run
  python3 external_ingest_pipeline.py --mode=gemini --force-file REPLY_....md
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html as _html
import json
import os
import pathlib
import re
import sys
import time
from datetime import datetime, timedelta
from typing import Any

SCRIPTS = pathlib.Path("/home/fred9303/.hermes/scripts")
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

try:  # 261225-P1-TOOLS-ENGINE-WIRE: trafilatura·kiwipiepy 공용 지연 파사드(TOOLS_ENGINE_WIRE_V1=0 롤백)
    from zr_modules import tools_engine as _tools_engine
except Exception:
    _tools_engine = None

HOME = pathlib.Path("/home/fred9303")
HERMES = HOME / ".hermes"
STATE_PATH = HERMES / "state" / "external_ingest_state.json"
TRIAGE_PATH = HERMES / "state" / "gemini_reply_triage.json"

TG_REALTIME = HERMES / "data" / "tg_realtime.jsonl"
TG_REALTIME_NAS = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/tg_realtime.jsonl")
SOCIAL_RAW = HERMES / "data" / "zero_reports" / "social_compound" / "raw"
MAIL_JSON = HERMES / "state" / "mail.json"
MAIL_JSONL = HERMES / "data" / "mail_ingest.jsonl"
CHANGEDETECTION_BRIEF = HERMES / "state" / "changedetection_brief.json"
CHANGEDETECTION_BRIEF_DASH = HERMES / "services" / "runtime" / "dashboard" / "changedetection_brief.json"
YOUTUBE_ARCHIVE = HERMES / "data" / "youtube_archive"
KARAKEEP_DB = HERMES / "services" / "karakeep" / "data" / "db.db"
GEMINI_BOX = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")

SOURCE_TAG = "external_ingest"
SCHEMA_STATE = "external_ingest.v1"
SCHEMA_TRIAGE = "gemini_reply_triage.v1"

# 한 회차 상한(무료 LLM 호출·색인 부하를 15분 주기에 맞게 묶는다)
DEFAULT_LIMIT_TG = 3
DEFAULT_LIMIT_SOCIAL = 4
DEFAULT_LIMIT_MAIL = 2
DEFAULT_LIMIT_CD = 5
DEFAULT_LIMIT_YT = 2
DEFAULT_LIMIT_KK = 3
DEFAULT_LIMIT_GEMINI = 3
MAX_LLM_CALLS = 8
TG_MIN_CHARS = 60
SOCIAL_MIN_CHARS = 60
CD_MIN_CHARS = 40
YT_MIN_CHARS = 80
KK_MIN_CHARS = 30

# 261228 구조개선-8: 0토큰 보물창고 Top-3 수집기 연결 (롤백 TREASURE_TOP3_V1=0)
TREASURE_STAGING_DIR = str(HERMES / "state")
TREASURE_ALLOWED_ROOT = str(HERMES)
TREASURE_FRICTION_LOG = os.environ.get("TREASURE_IMMUNE_FRICTION_LOG") or str(
    HERMES / "state" / "friction_log.jsonl"
)
TREASURE_OUTPUT_FILE = "treasure_top3_ingest.json"
TREASURE_LEDGER_FILE = "treasure_top3_ingest_seen.json"
TREASURE_MIN_CHARS = 40
TREASURE_LIMIT = 3


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_json(path: pathlib.Path, default: Any = None) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _atomic_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def _ensure_nas_mounted() -> None:
    try:
        from zr_modules.zr_core import ensure_nas_mounted

        ensure_nas_mounted("/mnt/nas_10tb")
    except Exception:
        pass


# ───────────────────────── 요약(무료 LLM + 로컬 폴백) ─────────────────────────
def _local_3lines(text: str) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    if not t:
        return ""
    sents = re.split(r"(?<=[.!?。！？])\s+|\n+", text or "")
    out: list[str] = []
    for s in sents:
        s = s.strip(" -•\t#")
        if len(s) >= 12:
            out.append(s[:140] + ("…" if len(s) > 140 else ""))
        if len(out) >= 3:
            break
    if not out:
        out = [t[:140]]
    return "\n".join(f"{i + 1}. {x}" for i, x in enumerate(out))


class _Budget:
    def __init__(self, max_calls: int, use_llm: bool):
        self.left = max(0, int(max_calls))
        self.use_llm = use_llm
        self.guard = None   # 261228 INGEST_TOKEN_GUARD_V1: summarize_text 가 참조(없으면 예전 그대로)
        self.physical = None  # 261228 INGEST_PHYSICAL_CAP_V1: summarize_text 가 참조하는 회차 물리 호출 예산

    def take(self) -> bool:
        if not self.use_llm or self.left <= 0:
            return False
        self.left -= 1
        return True


# ══════════════════ 261228 INGEST_TOKEN_GUARD_V1: 토큰 급증 차단(롤백 =0 → 예전 그대로) ══════════════════
#  실측: 15분마다 같은 채널의 겹치는 25줄 창을 다시 요약(호출≈1,030토큰) + 1분 간격 중복 회차.
#  ① 같은/거의 같은 본문 재사용(0토큰) ② 회차 쿨다운 ③ 시간당 호출 상한. 상태는 기존 state JSON 안에만 둔다(새 DB 0).
INGEST_GUARD_FLAG = "INGEST_TOKEN_GUARD_V1"


def _ingest_guard_on() -> bool:
    return os.getenv(INGEST_GUARD_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _ingest_guard_num(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)) or default)
    except (TypeError, ValueError):
        return float(default)


# ══════════════════ 261228 INGEST_TRIAGE_GUARD_V1: REPLY 트리아지 토큰 상한 가드(롤백 =0 → 예전 그대로) ══════════════════
#  실측: 10:32~10:33 role-2 3콜 ≈ 9.4k 토큰(1건 JSON 파싱 실패). 원인: triage_text 가 _TokenGuard 를 안 거침.
#  ① excerpt 3,500→2,000자 ② 시간당 role-2 3콜 상한(초과 시 로컬 폴백) ③ 짧은 회신(400자 미만·3줄 이하)은 로컬 0토큰 분류.
INGEST_TRIAGE_GUARD_FLAG = "INGEST_TRIAGE_GUARD_V1"


def _ingest_triage_guard_on() -> bool:
    return os.getenv(INGEST_TRIAGE_GUARD_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _ig_sha(text: str, n: int = 16) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8", errors="ignore")).hexdigest()[:n]


class _TokenGuard:
    """요약 LLM 호출의 0토큰 재사용·회차 쿨다운·시간당 상한. 실패해도 본 흐름을 막지 않는다."""

    def __init__(self, state: dict, enabled: bool | None = None):
        self.enabled = _ingest_guard_on() if enabled is None else bool(enabled)
        self.state = state if isinstance(state, dict) else {}
        d = self.state.get("token_guard")
        if not isinstance(d, dict):
            d = {}
        d.setdefault("calls", [])
        d.setdefault("recent", [])
        d.setdefault("stats", {})
        self.state["token_guard"] = d
        self.d = d
        self.deny_reason = ""
        self.used = 0
        self.reused = 0
        self._run_ok = True

    # ── 회차 준비 ──
    def _prune(self, now: float) -> None:
        keep = []
        for t in self.d.get("calls") or []:
            try:
                if now - float(t) < 3600:
                    keep.append(float(t))
            except (TypeError, ValueError):
                continue
        self.d["calls"] = keep[-200:]

    def begin_run(self, now: float | None = None) -> tuple[bool, str]:
        if not self.enabled:
            return True, ""
        now = time.time() if now is None else float(now)
        self._prune(now)
        gap = _ingest_guard_num("INGEST_MIN_GAP_SEC", 600)
        try:
            last = float(self.d.get("last_llm_at") or 0)
        except (TypeError, ValueError):
            last = 0.0
        if last > 0 and gap > 0 and (now - last) < gap:
            self._run_ok = False
            self.deny_reason = "cooldown(%ds<%.0fs)" % (int(now - last), gap)
            self._bump("suppressed_cooldown")
            return False, self.deny_reason
        cap = int(_ingest_guard_num("INGEST_LLM_MAX_HOUR", 10))
        if cap > 0 and len(self.d.get("calls") or []) >= cap:
            self._run_ok = False
            self.deny_reason = "hour_cap(%d)" % cap
            self._bump("suppressed_cap")
            return False, self.deny_reason
        self._run_ok = True
        return True, ""

    def allow(self) -> bool:
        """LLM 호출 허용 여부(카운터는 건드리지 않는다)."""
        if not self.enabled:
            return True
        now = time.time()
        self._prune(now)
        cap = int(_ingest_guard_num("INGEST_LLM_MAX_HOUR", 10))
        if not self._run_ok:
            return False
        if cap > 0 and len(self.d.get("calls") or []) >= cap:
            self.deny_reason = "hour_cap(%d)" % cap
            self._bump("suppressed_cap")
            return False
        return True

    def too_small(self, text: str) -> bool:
        """짧은 본문은 로컬 3줄이면 충분 — LLM 호출 0(토큰 0). 실측: 회차당 채널 새 메시지 2줄·179~621자."""
        if not self.enabled:
            return False
        body = str(text or "").strip()
        if not body:
            return False
        lines = [ln for ln in body.splitlines() if ln.strip()]
        min_chars = int(_ingest_guard_num("INGEST_MIN_LLM_CHARS", 400))
        min_lines = int(_ingest_guard_num("INGEST_MIN_LLM_LINES", 3))
        chars = len(re.sub(r"\s+", "", body))
        is_small = (chars < min_chars) or (len(lines) <= min_lines)
        if is_small:
            self._bump("skipped_small")
        return is_small

    def note_attempt(self, now: float | None = None) -> None:
        if not self.enabled:
            return
        now = time.time() if now is None else float(now)
        self.d.setdefault("calls", []).append(round(now, 3))
        self.d["last_llm_at"] = round(now, 3)
        self.used += 1
        self._bump("llm_calls")

    def _bump(self, key: str, n: int = 1) -> None:
        try:
            st = self.d.setdefault("stats", {})
            st[key] = int(st.get(key) or 0) + n
        except Exception:
            pass

    # ── 0토큰 재사용 ──
    def reuse(self, text: str) -> str:
        """직전에 요약한 본문과 같거나(해시 동일) 75% 이상 겹치면 그 요약을 그대로 쓴다."""
        if not self.enabled:
            return ""
        body = str(text or "")[:2000]
        if not body.strip():
            return ""
        try:
            lines = [_ig_sha(ln.strip(), 8) for ln in body.splitlines() if ln.strip()][:40]
        except Exception:
            lines = []
        key = _ig_sha(body, 16)
        recent = self.d.get("recent") or []
        overlap_min = _ingest_guard_num("INGEST_REUSE_OVERLAP", 0.75)
        max_new = int(_ingest_guard_num("INGEST_REUSE_MAX_NEW", 6))
        reuse_max = int(_ingest_guard_num("INGEST_REUSE_MAX", 3))
        for e in recent:
            if not isinstance(e, dict) or not e.get("s"):
                continue
            if e.get("h") == key:
                self._mark_reuse(e, lines, key)
                return str(e["s"])
            prev = [x for x in (e.get("l") or []) if isinstance(x, str)]
            if len(prev) < 3 or len(lines) < 3:
                continue
            prev_set, cur_set = set(prev), set(lines)
            matched = len(prev_set & cur_set)
            if (matched / float(len(prev_set))) >= overlap_min and (len(cur_set - prev_set) <= max_new)                     and int(e.get("n") or 0) < reuse_max:
                self._mark_reuse(e, lines, key)
                return str(e["s"])
        return ""

    def _mark_reuse(self, e: dict, lines: list, key: str) -> None:
        e["n"] = int(e.get("n") or 0) + 1
        e["h"] = key
        e["l"] = lines
        e["at"] = _now()
        self.reused += 1
        self._bump("reused")

    def remember(self, text: str, summary: str) -> None:
        """성공한 요약을 최근 12건까지 기억(본문 줄 해시만 저장 → state 크기 작음)."""
        if not self.enabled or not str(summary or "").strip():
            return
        body = str(text or "")[:2000]
        try:
            lines = [_ig_sha(ln.strip(), 8) for ln in body.splitlines() if ln.strip()][:40]
        except Exception:
            lines = []
        recent = [e for e in (self.d.get("recent") or []) if isinstance(e, dict)]
        recent = [e for e in recent if e.get("h") != _ig_sha(body, 16)]
        recent.insert(0, {"h": _ig_sha(body, 16), "l": lines, "s": str(summary)[:400], "n": 0, "at": _now()})
        self.d["recent"] = recent[:12]

    def finish(self) -> dict:
        out = {"enabled": self.enabled, "llm_calls": self.used, "reused": self.reused,
               "deny_reason": self.deny_reason}
        if self.enabled:
            self.d["last_run"] = dict(out, at=_now())
        return out


# ══════════════════ 261228 INGEST_PHYSICAL_CAP_V1: 회차당 물리 HTTP/LLM 총호출 상한 ══════════════════
#  왜: MAX_LLM_CALLS(8)은 수집 요약(logical) 예산만 센다. ASK 자문·REPLY 트리아지·실패 시도까지 합치면
#      한 회차에 실제 LLM 호출 시도가 8을 넘을 수 있었다(09:09 1h 48,402 토큰 급증).
#      회차 전체의 물리 호출 총합을 logical 상한과 별도로 묶는다.
#  롤백: INGEST_PHYSICAL_CAP_V1=0 → 예전 그대로(회차 총상한 없음). 상한값 INGEST_PHYSICAL_MAX_CYCLE(기본 8, 0=무제한).
INGEST_PHYSICAL_FLAG = "INGEST_PHYSICAL_CAP_V1"


def _ingest_physical_on() -> bool:
    return os.getenv(INGEST_PHYSICAL_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


class _CyclePhysicalBudget:
    """한 회차(실행 1번) 안에서 실제 LLM 호출 시도의 총합을 세는 별도 상한(논리 예산과 무관)."""

    def __init__(self, max_calls: int | None = None, enabled: bool | None = None):
        self.enabled = _ingest_physical_on() if enabled is None else bool(enabled)
        if max_calls is None:
            max_calls = int(_ingest_guard_num("INGEST_PHYSICAL_MAX_CYCLE", MAX_LLM_CALLS))
        self.max_calls = max(0, int(max_calls))
        self.used = 0
        self.denied = 0
        self.by_kind: dict[str, int] = {}

    def remaining(self) -> int:
        if not self.enabled or self.max_calls <= 0:
            return 999
        return max(0, self.max_calls - self.used)

    def take(self, kind: str = "llm", n: int = 1) -> bool:
        """LLM 호출 직전 1회 예약. 상한이면 False(호출 금지). 실패·폴백 시도도 호출 전에 센다."""
        if not self.enabled or self.max_calls <= 0:
            return True
        n = max(1, int(n))
        if self.used + n > self.max_calls:
            self.denied += 1
            return False
        self.used += n
        self.by_kind[kind] = self.by_kind.get(kind, 0) + n
        return True

    def charge(self, kind: str, extra: int) -> None:
        """체인 폴백으로 실제 공급자 시도가 더 나갔을 때 추가로 청구한다."""
        if not self.enabled or self.max_calls <= 0 or int(extra) <= 0:
            return
        self.used += int(extra)
        self.by_kind[kind] = self.by_kind.get(kind, 0) + int(extra)

    def summary(self) -> dict:
        return {"enabled": self.enabled, "max_per_cycle": self.max_calls, "used": self.used,
                "denied": self.denied, "by_kind": dict(self.by_kind),
                "remaining": self.remaining() if self.enabled else -1}


_Z31_WIRE_STATS = {"checked": 0, "warn": 0}


def _z31_fact_check(source_text: str, summary: str) -> None:
    """261226-ZG-V1-3WIRE: Z31 숫자·날짜 환각 대조(경고 전용)."""
    if os.getenv("Z31_WIRE_V1", "1") == "0":
        return
    try:
        import zero_guards_top10 as zgt
        _Z31_WIRE_STATS["checked"] += 1
        res = zgt.check_z31_fact_num_diff(str(source_text or "")[:6000], str(summary or ""))
        if res.get("status") == "WARN":
            _Z31_WIRE_STATS["warn"] += 1
            print(f"[Z31] {res.get('summary')}", file=sys.stderr)
    except Exception:
        pass


# ══════════════════ 261229 DAY3-B: HTTP 200 위장 오류(Soft-200·Z53) 경고 전용 훅 (롤백: Z53_SOFT200_WARN_V1=0) ══════════════════
#  무료 LLM 응답이 HTTP 200 이어도 본문에 {"error": "rate_limit"} 같은 위장 오류가 숨어 있으면 경고만 남긴다.
#  차단·반환값 변경 0(경고 전용) · 기존 zero_guards_top10_b2.check_z53_soft_200_error 재사용(새 부품 0).
_Z53_WIRE_STATS = {"checked": 0, "warn": 0}
_Z53_SOFT200_CHECK = None


def _z53_soft200_warn(body, url_label="external_ingest:llm_body", status_code=200):
    """261229 DAY3-B: check_z53_soft_200_error 경고 전용 1줄 훅. 롤백: Z53_SOFT200_WARN_V1=0."""
    global _Z53_SOFT200_CHECK
    if os.getenv("Z53_SOFT200_WARN_V1", "1").strip() == "0":
        return None
    try:
        if _Z53_SOFT200_CHECK is None:
            try:
                from zero_guards_b2 import zero_guards_top10_b2 as _zgb
            except Exception:
                import importlib.util as _ilu
                _zpath = SCRIPTS / "zero_guards_b2" / "zero_guards_top10_b2.py"
                _zspec = _ilu.spec_from_file_location("_day3b_zero_guards_top10_b2", str(_zpath))
                _zgb = _ilu.module_from_spec(_zspec)
                _zspec.loader.exec_module(_zgb)
            _Z53_SOFT200_CHECK = _zgb.check_z53_soft_200_error
        _body = str(body or "")
        _ctype = "application/json" if _body.lstrip().startswith("{") else "text/plain"
        _Z53_WIRE_STATS["checked"] += 1
        _res = _Z53_SOFT200_CHECK([{"url_label": url_label, "status_code": int(status_code),
                                    "content_type": _ctype, "body": _body}])
        if _res.get("status") == "ALERT":
            _Z53_WIRE_STATS["warn"] += 1
            _f = (_res.get("findings") or [{}])[0]
            print(f"[Z53] HTTP 200 위장 오류 경고: {url_label} · {_f.get('reason', 'soft_error')} "
                  f"({_f.get('body_bytes', '?')}B)", file=sys.stderr)
        return _res
    except Exception:
        return None


# ══════════════════ 261229 COMBO-B: 무토큰 가드 3종 추가 배선 (4/20 → 7/20 · 전부 경고 전용·차단 0) ══════════════════
#  Z26 프롬프트 비대 경고(기존 가드팩에 함수 없음 → 인라인 15줄) · Z93 중복 덮어쓰기 경고(check_z93_silent_upsert 재사용)
#  · Z07 재시도 폭풍 경고(check_z07_retry_storm 재사용 — free_llm 재시도 원장의 최근 60초 이벤트로 판정)
#  롤백(1초): 각 훅 ENV=0 (Z26_BLOAT_WARN_V1 / Z93_OVERWRITE_WARN_V1 / Z07_RETRY_WARN_V1) · 가드 자체 롤백도 유효.
_Z26_WIRE_STATS = {"checked": 0, "warn": 0}
_Z93_WIRE_STATS = {"checked": 0, "warn": 0}
_Z07_WIRE_STATS = {"checked": 0, "warn": 0}
_Z93_CHECK = None


def _z26_prompt_bloat_warn(prompt, label="external_ingest"):
    """261229 COMBO-B Z26: 프롬프트 비대 경고(차단 아님). 롤백: Z26_BLOAT_WARN_V1=0."""
    if os.getenv("Z26_BLOAT_WARN_V1", "1").strip() == "0":
        return None
    try:
        _lim = int(os.getenv("Z26_INGEST_PROMPT_CHARS_WARN", "6000"))
        _n = len(str(prompt or ""))
        _Z26_WIRE_STATS["checked"] += 1
        if _n > _lim:
            _Z26_WIRE_STATS["warn"] += 1
            print(f"[Z26] 프롬프트 비대 경고: {label} chars={_n} limit={_lim}", file=sys.stderr)
            return {"status": "WARN", "chars": _n, "limit": _lim}
    except Exception:
        pass
    return None


def _z93_dup_overwrite_warn(rows, key_field="doc_id"):
    """261229 COMBO-B Z93: 같은 키(doc_id)에 다른 내용이 겹쳐 조용히 덮어쓰기 직전 경고. 롤백: Z93_OVERWRITE_WARN_V1=0."""
    global _Z93_CHECK
    if os.getenv("Z93_OVERWRITE_WARN_V1", "1").strip() == "0":
        return None
    try:
        if _Z93_CHECK is None:
            try:
                from zero_guards_b2 import zero_guards_top10_b2 as _zgb2
            except Exception:
                import importlib.util as _ilu2
                _zspec2 = _ilu2.spec_from_file_location("_comboB_zero_guards_top10_b2", str(SCRIPTS / "zero_guards_b2" / "zero_guards_top10_b2.py"))
                _zgb2 = _ilu2.module_from_spec(_zspec2)
                _zspec2.loader.exec_module(_zgb2)
            _Z93_CHECK = _zgb2.check_z93_silent_upsert
        _Z93_WIRE_STATS["checked"] += 1
        _rows = [r for r in (rows or []) if isinstance(r, dict)]
        _res = _Z93_CHECK(_rows, key_field=key_field)
        if _res.get("status") == "ALERT":
            _Z93_WIRE_STATS["warn"] += 1
            _f = (_res.get("findings") or [{}])[0]
            print(f"[Z93] 중복 덮어쓰기 경고: key={_f.get('key')} conflicts={len(_res.get('findings') or [])} (같은 {key_field} 에 다른 내용)", file=sys.stderr)
        return _res
    except Exception:
        return None


def _z07_retry_storm_warn(now_ts=None, window_sec=60.0):
    """261229 COMBO-B Z07: 재시도 폭풍 경고(>10회/60초 또는 동시>8). 롤백: Z07_RETRY_WARN_V1=0."""
    if os.getenv("Z07_RETRY_WARN_V1", "1").strip() == "0":
        return None
    try:
        import zero_guards_top10 as _zgt7
        _path = pathlib.Path(os.getenv("FREE_LLM_RETRY_GUARD_PATH") or str(HERMES / "state" / "free_llm_retry_guard.json"))
        if not _path.is_file():
            return None
        _data = json.loads(_path.read_text(encoding="utf-8"))
        _reqs = _data.get("requests") if isinstance(_data, dict) else None
        if not isinstance(_reqs, dict):
            return None
        _now = time.time() if now_ts is None else float(now_ts)
        _events = []
        _by_sha = {}
        for _rid, _rec in _reqs.items():
            if not isinstance(_rec, dict):
                continue
            _att = [a for a in (_rec.get("attempts") or []) if isinstance(a, dict)]
            _sha = _rec.get("input_sha")
            _dup = bool(isinstance(_sha, str) and _sha and _sha in _by_sha)
            if isinstance(_sha, str) and _sha:
                _by_sha.setdefault(_sha, _rid)
            for _i, _a in enumerate(_att):
                if _i >= 1 or _dup:
                    _events.append({"ts": float(_a.get("at") or 0.0), "is_retry": True, "in_flight": False, "user_direct": False})
            _pend = _rec.get("pending")
            if isinstance(_pend, dict) and _pend.get("at") and _att:
                _events.append({"ts": float(_pend.get("at") or 0.0), "is_retry": True, "in_flight": True, "user_direct": False})
        _Z07_WIRE_STATS["checked"] += 1
        _res = _zgt7.check_z07_retry_storm(_events, now_ts=_now, window_sec=window_sec)
        if _res.get("status") == "WARN":
            _Z07_WIRE_STATS["warn"] += 1
            print(f"[Z07] 재시도 폭풍 경고: {_res.get('summary')}", file=sys.stderr)
        return _res
    except Exception:
        return None


def summarize_text(text: str, budget: _Budget) -> tuple[str, str]:
    """(요약, 출처). 무료 LLM 실패 시 로컬 발췌 폴백.
    261228 INGEST_TOKEN_GUARD_V1: 같은/거의 같은 본문 재사용(0토큰) · 회차 쿨다운 · 시간당 상한 · 짧은 본문 스킵. 롤백 =0.
    261228 INGEST_PHYSICAL_CAP_V1: 회차 물리 LLM 총호출 상한(logical MAX_LLM_CALLS 와 별도). 롤백 =0."""
    _g = getattr(budget, "guard", None)
    if _g is not None:
        _hit = _g.reuse(text)
        if _hit:
            return _hit, "guard_reuse"
        if _g.too_small(text):
            return _local_3lines(text), "guard_small"   # 261228 ④ 짧은 본문(400자 미만·3줄 이하) 0토큰
        if not _g.allow():
            return _local_3lines(text), "guard_cap"
    _p = getattr(budget, "physical", None)
    if getattr(budget, "use_llm", False) and getattr(budget, "left", 0) > 0:
        if _p is not None and not _p.take("ingest_summarize"):
            return _local_3lines(text), "physical_cap"
    if budget.take():
        try:
            import free_llm_helper

            _z26_prompt_bloat_warn(str(text or "")[:2000], "summarize_3lines")  # 261229 COMBO-B: Z26 프롬프트 비대 경고 (Z26_BLOAT_WARN_V1=0 롤백)
            s = (free_llm_helper.summarize_3lines(str(text or "")[:2000], public_data=False) or "").strip()
            _z53_soft200_warn(s)  # 261229 DAY3-B: Z53 Soft-200 경고 전용 (Z53_SOFT200_WARN_V1=0 롤백)
            if len(s) >= 15:
                _z31_fact_check(text, s)  # 261226-ZG-V1-3WIRE
                if _g is not None:
                    _g.remember(text, s)
                return s, "free_llm_helper"
        except Exception:
            pass
        finally:
            if _g is not None:
                _g.note_attempt()   # 성공·실패 모두 시도 1회로 센다(시간당 상한의 근거)
    return _local_3lines(text), "local_fallback"


# ───────────────────────── 상태 ─────────────────────────
def load_state() -> dict:
    st = _read_json(STATE_PATH, None)
    if not isinstance(st, dict):
        st = {}
    st.setdefault("schema", SCHEMA_STATE)
    st.setdefault("telegram", {"offset": 0})
    st.setdefault("social", {"seen": {}})
    st.setdefault("mail", {"seen": {}})
    st.setdefault("changedetection", {"seen": {}})
    st.setdefault("youtube", {"seen": {}})
    st.setdefault("karakeep", {"seen": {}})
    st.setdefault("stats", {})
    return st


def save_state(state: dict) -> None:
    state["updated_at"] = _now()
    _atomic_json(STATE_PATH, state)


# ───────────────────────── 수집: 텔레그램 ─────────────────────────
TG_BASELINE_TAIL_LINES = 200
TG_BASELINE_WINDOW_MIN = 30


def _parse_tg_lines(text: str) -> dict[int, list[dict]]:
    chats: dict[int, list[dict]] = {}
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            row = json.loads(ln)
        except Exception:
            continue
        try:
            cid = int(row.get("chat_id"))
        except (TypeError, ValueError):
            continue
        chats.setdefault(cid, []).append(row)
    return chats


def _load_tg_lines(state: dict) -> dict[int, list[dict]]:
    """tg_realtime.jsonl 에서 지난 회차 이후 새 줄만 chat_id 별로 묶어 돌려준다.
    첫 실행은 파일 끝 = 기준선(offset)으로 잡고, 최근 30분(끝 200줄)만 시험 유입으로 돌려준다.
    """
    path = TG_REALTIME if TG_REALTIME.exists() else TG_REALTIME_NAS
    tg = state.setdefault("telegram", {"offset": 0})
    if not path.exists():
        tg["missing"] = True
        return {}
    tg.pop("missing", None)
    try:
        size = path.stat().st_size
    except OSError:
        return {}
    if not tg.get("initialized_at"):
        # 첫 기준선: 기존 적체는 건너뛰고 최근 30분만 처리 대상으로
        try:
            with open(path, "rb") as fh:
                fh.seek(max(0, size - 200_000))
                tail = fh.read().decode("utf-8", errors="replace")
        except OSError:
            tail = ""
        lines = tail.splitlines()[-TG_BASELINE_TAIL_LINES:]
        cutoff = (datetime.now().astimezone() - timedelta(minutes=TG_BASELINE_WINDOW_MIN)).isoformat()
        recent = [ln for ln in lines if ("\"ts\": \"" in ln and ln.split("\"ts\": \"", 1)[1][:25] >= cutoff[:25])]
        tg["offset"] = size
        tg["initialized_at"] = _now()
        tg["baseline_bytes"] = size
        return _parse_tg_lines("\n".join(recent))
    off = int(tg.get("offset") or 0)
    if size < off:  # 파일이 새로 쓰였으면 처음부터
        off = 0
    if size == off:
        return {}
    try:
        with open(path, "rb") as fh:
            fh.seek(off)
            raw = fh.read()
    except OSError:
        return {}
    last_nl = raw.rfind(b"\n")
    if last_nl < 0:  # 아직 완성되지 않은 줄만 있음 → 다음 회차에
        return {}
    complete = raw[: last_nl + 1]
    tg["offset"] = off + len(complete)
    return _parse_tg_lines(complete.decode("utf-8", errors="replace"))


def collect_telegram(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    chats = _load_tg_lines(state)
    docs: list[dict] = []
    # 최근 메시지가 있는 방부터
    ranked = sorted(chats.items(), key=lambda kv: len(kv[1]), reverse=True)
    for cid, rows in ranked:
        if len(docs) >= limit:
            break
        rows = rows[-25:]
        title = str(rows[-1].get("title") or rows[0].get("title") or cid)[:80]
        lines = []
        for r in rows:
            ts = str(r.get("ts") or "")[11:16]
            txt = re.sub(r"\s+", " ", str(r.get("text") or "")).strip()[:300]
            if txt:
                lines.append(f"[{ts}] {txt}")
        body = "\n".join(lines).strip()
        if len(body) < TG_MIN_CHARS:
            continue  # "ㅋㅋ", "47.8" 같은 단발 잡음 방
        first_id = rows[0].get("msg_id")
        last_id = rows[-1].get("msg_id")
        digest = f"텔레그램 · {title}\n{body}"
        if dry_run:
            summary, src = _local_3lines(body), "dry_run_local"
        else:
            summary, src = summarize_text(body, budget)
        docs.append({
            "kind": "telegram",
            "doc_id": f"ext-tg-{abs(cid)}-{_sha(digest)[:10]}",
            "ref_id": f"tg:{cid}:{first_id}-{last_id}",
            "title": f"텔레그램 · {title}",
            "text": body[:6000],
            "summary": summary,
            "summary_src": src,
            "meta": {"source_kind": "telegram", "chat_id": cid, "chat_title": title,
                     "msg_first": first_id, "msg_last": last_id, "msg_count": len(rows)},
        })
    return docs


# ───────────────────────── 수집: 카페·스레드 ─────────────────────────
_SOCIAL_META_RE = re.compile(r"^\s*-\s*(카페|작성자|시각|출처)(?:\([^)]*\))?\s*:")


def _social_body(text: str) -> str:
    """머리말 메타 줄(카페/시각/출처)을 뺀 본문."""
    lines = [ln for ln in text.splitlines() if not _SOCIAL_META_RE.match(ln)]
    out = "\n".join(lines).strip()
    return out or text.strip()


def collect_social(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    soc = state.setdefault("social", {"seen": {}})
    seen: dict = soc.setdefault("seen", {})
    if not SOCIAL_RAW.exists():
        return []
    try:
        files = [p for p in SOCIAL_RAW.glob("*.md") if p.is_file()]
    except OSError:
        return []
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    docs: list[dict] = []
    first_run = not soc.get("initialized_at") and not seen
    for p in files:
        try:
            st = p.stat()
        except OSError:
            continue
        try:
            raw = p.read_bytes()
        except OSError:
            continue
        text = raw.decode("utf-8", errors="replace")
        sig = f"{st.st_size}:{_sha(text)[:16]}"
        if seen.get(p.name) == sig:
            continue
        if first_run and len(docs) >= limit:
            # 첫 기준선: 최신 limit 건을 뺀 기존 적체는 요약하지 않고 본 것만 기록
            seen[p.name] = sig
            continue
        if len(docs) >= limit:
            continue
        body = _social_body(text)
        if len(body) < SOCIAL_MIN_CHARS:
            seen[p.name] = sig
            continue
        first = text.strip().splitlines()[0].lstrip("# ").strip() if text.strip() else p.stem
        title = first[:90] or p.stem
        if dry_run:
            summary, src = _local_3lines(body), "dry_run_local"
        else:
            summary, src = summarize_text(body[:2000], budget)
        docs.append({
            "kind": "social",
            "doc_id": f"ext-social-{_sha(text)[:10]}",
            "ref_id": p.name,
            "title": title,
            "text": body[:6000],
            "summary": summary,
            "summary_src": src,
            "meta": {"source_kind": "social", "file": p.name, "mtime": int(st.st_mtime)},
        })
        seen[p.name] = sig
    soc["initialized_at"] = soc.get("initialized_at") or _now()
    # seen 은 최근 5000개만 유지
    if len(seen) > 5000:
        for k in list(seen.keys())[: len(seen) - 5000]:
            seen.pop(k, None)
    return docs


# ───────────────────────── 수집: 중요메일 ─────────────────────────
def collect_mail(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    """N100 에 있는 메일 유입 파일(있을 때만)에서 pending 항목을 읽는다.
    - ~/.hermes/state/mail.json : {"pending":[{"account","message_id","thread_id","from","subject","date"}]}
    - ~/.hermes/data/mail_ingest.jsonl : 한 줄에 같은 형식 1건
    """
    mail = state.setdefault("mail", {"seen": {}})
    seen: dict = mail.setdefault("seen", {})
    items: list[dict] = []
    d = _read_json(MAIL_JSON, None)
    if isinstance(d, dict):
        for it in d.get("pending") or []:
            if isinstance(it, dict):
                items.append(it)
    if MAIL_JSONL.exists():
        try:
            for ln in MAIL_JSONL.read_text(encoding="utf-8", errors="replace").splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    it = json.loads(ln)
                except Exception:
                    continue
                if isinstance(it, dict):
                    items.append(it)
        except OSError:
            pass
    docs: list[dict] = []
    for it in items:
        if len(docs) >= limit:
            break
        mk = f"{it.get('account', '')}:{it.get('message_id') or it.get('id') or _sha(json.dumps(it, ensure_ascii=False))[:12]}"
        if mk in seen:
            continue
        subject = str(it.get("subject") or "(제목 없음)").strip()
        sender = str(it.get("from") or "").strip()
        date = str(it.get("date") or "").strip()
        account = str(it.get("account") or "").strip()
        body = "\n".join(x for x in [f"제목: {subject}", f"보낸이: {sender}", f"날짜: {date}", f"계정: {account}"] if x)
        if dry_run:
            summary, src = _local_3lines(body), "dry_run_local"
        else:
            summary, src = summarize_text(body, budget)
        docs.append({
            "kind": "mail",
            "doc_id": f"ext-mail-{_sha(mk + subject)[:10]}",
            "ref_id": mk,
            "title": f"메일 · {subject[:80]}",
            "text": body[:4000],
            "summary": summary,
            "summary_src": src,
            "meta": {"source_kind": "mail", "account": account, "message_id": it.get("message_id"),
                     "thread_id": it.get("thread_id"), "from": sender, "date": date},
        })
        seen[mk] = _now()
    if len(seen) > 3000:
        for k in list(seen.keys())[: len(seen) - 3000]:
            seen.pop(k, None)
    return docs


# ───────────────────────── 수집: 웹 변경감지(changedetection) ─────────────────────────
def _cd_items() -> tuple[pathlib.Path | None, list[dict]]:
    for p in (CHANGEDETECTION_BRIEF, CHANGEDETECTION_BRIEF_DASH):
        d = _read_json(p, None)
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return p, [x for x in d["items"] if isinstance(x, dict)]
    return None, []


def collect_changedetection(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    """changedetection_brief.json 의 바뀐 항목을 변경 시그니처(시각·줄수·바뀐줄)마다 1건으로 색인."""
    cd = state.setdefault("changedetection", {"seen": {}})
    seen: dict = cd.setdefault("seen", {})
    path, items = _cd_items()
    if path is None:
        cd["missing"] = True
        return []
    cd.pop("missing", None)
    items.sort(key=lambda x: str(x.get("last_change_at") or ""), reverse=True)
    docs: list[dict] = []
    for it in items:
        if len(docs) >= limit:
            break
        uuid = str(it.get("uuid") or "").strip()
        if not uuid:
            continue
        try:
            added = int(it.get("added_lines") or 0)
            removed = int(it.get("removed_lines") or 0)
        except (TypeError, ValueError):
            added = removed = 0
        top_added = [str(x).strip() for x in (it.get("top_added") or []) if str(x).strip()]
        sig = "%s:%s:%s:%s" % (it.get("last_change_at") or "", added, removed, _sha("|".join(top_added))[:12])
        if seen.get(uuid) == sig:
            continue
        if added == 0 and removed == 0:
            seen[uuid] = sig
            continue
        title = str(it.get("title") or "(제목 없음)").strip()[:90]
        url = str(it.get("url") or "").strip()
        changed_at = str(it.get("last_change_at") or "").strip()
        parts = [f"제목: {title}", (f"URL: {url}" if url else ""),
                 (f"변경시각: {changed_at}" if changed_at else ""), f"변경: +{added} / -{removed}줄"]
        if it.get("summary"):
            parts.append(f"감지요약: {str(it.get('summary')).strip()}")
        if top_added:
            parts.append("바뀐 줄:\n" + "\n".join("- " + x[:200] for x in top_added[:8]))
        body = "\n".join(x for x in parts if x).strip()
        if len(body) < CD_MIN_CHARS:
            seen[uuid] = sig
            continue
        if dry_run:
            summary, src = _local_3lines(body), "dry_run_local"
        else:
            summary, src = summarize_text(body[:2000], budget)
        docs.append({
            "kind": "changedetection",
            "doc_id": f"ext-cd-{_sha(uuid)[:10]}-{_sha(sig)[:8]}",
            "ref_id": f"cd:{uuid}:{changed_at}",
            "title": f"변경감지 · {title}",
            "text": body[:4000],
            "summary": summary,
            "summary_src": src,
            "meta": {"source_kind": "changedetection", "uuid": uuid, "url": url,
                     "last_change_at": changed_at, "added_lines": added, "removed_lines": removed},
        })
        seen[uuid] = sig
    cd["initialized_at"] = cd.get("initialized_at") or _now()
    if len(seen) > 5000:
        for k in list(seen.keys())[: len(seen) - 5000]:
            seen.pop(k, None)
    return docs


# ───────────────────────── 수집: 유튜브 대본 ─────────────────────────
_YT_VID_RE = re.compile(r"^([A-Za-z0-9_-]{11})_(.+)$")


def _yt_paths() -> list[pathlib.Path]:
    """youtube_archive 어느 깊이의 transcripts/*.txt 든 모은다(분류/채널, 채널 바로 아래 둘 다)."""
    if not YOUTUBE_ARCHIVE.exists():
        return []
    out: list[pathlib.Path] = []
    try:
        for cur, _dirs, _files in os.walk(YOUTUBE_ARCHIVE):
            d = pathlib.Path(cur)
            if d.name == "transcripts":
                out.extend(x for x in d.glob("*.txt") if x.is_file())
    except OSError:
        return out
    return out


def collect_youtube(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    """youtube_archive 의 최신 대본(transcripts/*.txt)을 새 파일(크기·해시)마다 1건으로 색인.
    첫 실행은 최신 limit 건만 시험 색인하고 기존 적체는 요약하지 않고 본 것만 기준선으로 기록한다.
    """
    yt = state.setdefault("youtube", {"seen": {}})
    seen: dict = yt.setdefault("seen", {})
    if not YOUTUBE_ARCHIVE.exists():
        yt["missing"] = True
        return []
    yt.pop("missing", None)
    first_run = not yt.get("initialized_at") and not seen
    files = _yt_paths()
    try:
        files.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    except OSError:
        pass
    docs: list[dict] = []
    for p in files:
        try:
            st = p.stat()
            raw = p.read_bytes()
        except OSError:
            continue
        rel = p.relative_to(YOUTUBE_ARCHIVE).as_posix()
        text = raw.decode("utf-8", errors="replace")
        sig = f"{st.st_size}:{_sha(text)[:16]}"
        if seen.get(rel) == sig:
            continue
        body = re.sub(r"\n{3,}", "\n\n", text).strip()
        if len(body) < YT_MIN_CHARS:
            seen[rel] = sig
            continue
        if first_run and len(docs) >= limit:
            seen[rel] = sig
            continue
        if len(docs) >= limit:
            continue
        parts = rel.split("/")
        # <분류>/<채널>/transcripts/x.txt 또는 <채널>/transcripts/x.txt
        if len(parts) >= 4:
            category, channel = parts[0], parts[1]
        else:
            category, channel = "", (parts[0] if parts else "youtube")
        m = _YT_VID_RE.match(p.stem)
        vid = m.group(1) if m else ""
        vtitle = m.group(2) if m else p.stem
        title = f"유튜브 · {channel} · {vtitle}".strip()[:120]
        if dry_run:
            summary, src = _local_3lines(body[:2000]), "dry_run_local"
        else:
            summary, src = summarize_text(body[:2000], budget)
        docs.append({
            "kind": "youtube",
            "doc_id": f"ext-yt-{_sha(rel)[:10]}-{_sha(sig)[:8]}",
            "ref_id": rel,
            "title": title,
            "text": body[:6000],
            "summary": summary,
            "summary_src": src,
            "meta": {"source_kind": "youtube", "channel": channel, "category": category,
                     "file": rel, "video_id": vid, "kind_label": "대본", "mtime": int(st.st_mtime)},
        })
        seen[rel] = sig
    yt["initialized_at"] = yt.get("initialized_at") or _now()
    if len(seen) > 8000:
        for k in list(seen.keys())[: len(seen) - 8000]:
            seen.pop(k, None)
    return docs


# ───────────────────────── 수집: karakeep 북마크(읽기 전용 SQLite) ─────────────────────────
_TAG_RE = re.compile(r"<[^>]+>")


def _kk_rows(db_path: pathlib.Path) -> list[tuple]:
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{str(db_path)}?mode=ro", uri=True, timeout=2.0)
    except Exception:
        conn = sqlite3.connect(f"file:{str(db_path)}?mode=ro&immutable=1", uri=True, timeout=2.0)
    try:
        try:
            cur = conn.execute(
                "SELECT b.id, b.createdAt, b.modifiedAt, b.title, b.type, b.note, b.summary, "
                "l.url, l.description, l.htmlContent, t.text, t.sourceUrl "
                "FROM bookmarks b "
                "LEFT JOIN bookmarkLinks l ON l.id = b.id "
                "LEFT JOIN bookmarkTexts t ON t.id = b.id "
                "ORDER BY b.createdAt DESC"
            )
            return cur.fetchall()
        except Exception:
            cur = conn.execute(
                "SELECT id, createdAt, modifiedAt, title, type, note, summary, "
                "NULL, NULL, NULL, NULL, NULL FROM bookmarks ORDER BY createdAt DESC"
            )
            return cur.fetchall()
    finally:
        try:
            conn.close()
        except Exception:
            pass


def collect_karakeep(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    """karakeep 북마크 SQLite(db.db)를 읽기 전용으로 읽어 새 북마크를 3줄 요약·색인한다.
    북마크 0건·DB 없음·잠김은 모두 조용한 빈 목록(graceful empty)으로 처리한다.
    첫 실행은 최신 limit 건만 시험 색인하고 나머지 기존 북마크는 본 것만 기준선으로 기록한다.
    """
    kk = state.setdefault("karakeep", {"seen": {}})
    seen: dict = kk.setdefault("seen", {})
    if not KARAKEEP_DB.exists():
        kk["missing"] = True
        return []
    kk.pop("missing", None)
    try:
        rows = _kk_rows(KARAKEEP_DB)
    except Exception as e:
        kk["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return []
    kk.pop("last_error", None)
    kk["total_rows"] = len(rows)
    first_run = not kk.get("initialized_at") and not seen
    docs: list[dict] = []
    for row in rows:
        (bid, created, modified, title, btype, note, bsummary,
         url, desc, htmlc, text_body, source_url) = (tuple(row) + (None,) * 12)[:12]
        bid_s = str(bid or "")
        if not bid_s:
            continue
        title_s = str(title or "").strip()
        url_s = str(url or source_url or "").strip()
        txt = str(text_body or "").strip()
        if not txt:
            for cand in (note, desc, bsummary):
                if cand and len(str(cand).strip()) > len(txt):
                    txt = str(cand).strip()
        if not txt and htmlc:
            # 261225-P1-TOOLS-ENGINE-WIRE: trafilatura 본문 추출 1순위, 실패 시 기존 정규식 폴백
            ext = ""
            if _tools_engine is not None:
                try:
                    ext = _tools_engine.extract_main_text(str(htmlc), url=url_s)
                except Exception:
                    ext = ""
            if ext and len(ext) >= 20:
                txt = re.sub(r"\s+", " ", ext)[:20000].strip()
            else:
                clean = _html.unescape(_TAG_RE.sub(" ", str(htmlc)))[:20000]
                txt = re.sub(r"\s+", " ", clean).strip()
        body = "\n".join(x for x in [
            (f"제목: {title_s}" if title_s else ""),
            (f"URL: {url_s}" if url_s else ""),
            (f"메모: {str(note).strip()}" if note and str(note).strip() != txt else ""),
            txt,
        ] if x).strip()
        if len(body) < KK_MIN_CHARS:
            seen[bid_s] = f"{modified or created}:{len(body)}"
            continue
        sig = f"{modified or created}:{len(body)}:{_sha(body[:4000])[:12]}"
        if seen.get(bid_s) == sig:
            continue
        if first_run and len(docs) >= limit:
            seen[bid_s] = sig
            continue
        if len(docs) >= limit:
            continue
        title_out = (f"북마크 · {title_s}" if title_s else (f"북마크 · {url_s}" if url_s else f"북마크 · {bid_s}"))
        if dry_run:
            summary, src = _local_3lines(body[:2000]), "dry_run_local"
        else:
            summary, src = summarize_text(body[:2000], budget)
        docs.append({
            "kind": "karakeep",
            "doc_id": f"ext-kk-{_sha(bid_s)[:10]}-{_sha(sig)[:8]}",
            "ref_id": f"karakeep:{bid_s}",
            "title": title_out[:120],
            "text": body[:6000],
            "summary": summary,
            "summary_src": src,
            "meta": {"source_kind": "karakeep", "bookmark_id": bid_s, "url": url_s,
                     "type": str(btype or ""), "created_at": str(created or "")},
        })
        seen[bid_s] = sig
    kk["initialized_at"] = kk.get("initialized_at") or _now()
    if len(seen) > 5000:
        for k in list(seen.keys())[: len(seen) - 5000]:
            seen.pop(k, None)
    return docs


# ───────────────────────── 색인(pgvector + Meili) ─────────────────────────
def collect_treasure(state: dict, limit: int, budget: _Budget, dry_run: bool) -> list[dict]:
    """261228 구조개선-8: 0토큰 보물창고 Top-3(순수 stdlib·LLM 0회) → 색인 문서.

    - 롤백: TREASURE_TOP3_V1=0 이면 run_treasure_top3 가 DISABLED_ROLLBACK → 빈 목록.
    - dry_run 은 수집기를 다시 돌리지 않고 마지막 결과 파일만 읽는다(쓰기 0).
    """
    if dry_run:
        try:
            payload = json.loads(
                (pathlib.Path(TREASURE_STAGING_DIR) / TREASURE_OUTPUT_FILE).read_text(encoding="utf-8")
            )
            candidates = payload.get("items") or []
        except Exception:
            return []
    else:
        from treasure_top3_0token import run_pipeline as run_treasure_top3

        top3_result = run_treasure_top3(
            staging_dir=TREASURE_STAGING_DIR,
            allowed_root=TREASURE_ALLOWED_ROOT,
            friction_log=TREASURE_FRICTION_LOG,
            output_filename=TREASURE_OUTPUT_FILE,
            ledger_filename=TREASURE_LEDGER_FILE,
        )
        candidates = top3_result.get("items") or []

    docs: list[dict] = []
    for it in candidates[: max(0, int(limit))]:
        title = str(it.get("title") or "").strip()[:120]
        url = str(it.get("url") or "").strip()
        src_name = str(it.get("source") or "").strip()
        sig = str(it.get("signature_key") or url or title)
        parts = [
            f"제목: {title}",
            (f"출처: {src_name}" if src_name else ""),
            (f"URL: {url}" if url else ""),
            f"점수: {it.get('score')}",
            str(it.get("summary") or "").strip(),
        ]
        body = "\n".join(x for x in parts if x).strip()
        if len(body) < TREASURE_MIN_CHARS:
            continue
        docs.append({
            "kind": "treasure_top3",
            "doc_id": f"ext-treasure-{_sha(sig)[:12]}",
            "ref_id": f"treasure:{sig}",
            "title": f"보물창고 · {title}",
            "text": body[:4000],
            "summary": _local_3lines(body),
            "summary_src": "treasure_local_0token",
            "meta": {
                "source_kind": "treasure_top3",
                "source": src_name,
                "url": url,
                "score": it.get("score"),
                "signature_key": it.get("signature_key"),
                "published_at": it.get("published_at"),
            },
        })
    return docs


def index_docs(docs: list[dict]) -> dict:
    """문서들을 Meili(auto_digest) + pgvector(doc_embeddings, source=external_ingest)에 넣는다."""
    out = {"indexed": 0, "meili_ok": 0, "meili_fail": 0, "keywords": 0, "errors": []}
    if not docs:
        return out
    _z93_dup_overwrite_warn(docs)  # 261229 COMBO-B: Z93 중복 덮어쓰기 경고 (Z93_OVERWRITE_WARN_V1=0 롤백)
    import auto_digest_pipeline as adp
    import pgvector_hybrid_search as pgs

    meili_ready = False
    try:
        meili_ready = adp.ensure_meili_index()
    except Exception as e:  # Meili 장애가 색인 전체를 막지 않게
        out["errors"].append(f"meili_index: {type(e).__name__}: {str(e)[:120]}")
    conn = None
    try:
        conn = pgs.db_connect()
        pgs.ensure_schema(conn)
        for d in docs:
            ts = _now()
            # 261225-P1-TOOLS-ENGINE-WIRE: Kiwi 명사 키워드 → Meili 검색 필드 + pgvector meta
            kws: list[str] = []
            if _tools_engine is not None:
                try:
                    kws = _tools_engine.kiwi_keywords(f"{d['title']}\n{d['summary']}\n{d['text'][:1200]}", top_n=8)
                except Exception:
                    kws = []
            if kws:
                out["keywords"] += 1
            if meili_ready:
                try:
                    adp.meili_add_document({
                        "id": d["doc_id"],
                        "title": d["title"],
                        "filename": d["ref_id"],
                        "ext": d["kind"],
                        "summary": d["summary"],
                        "text": d["text"][:8000],
                        "chars": len(d["text"]),
                        "method": d["kind"],
                        "ts": ts,
                        **({"keywords": " ".join(kws)} if kws else {}),
                    })
                    out["meili_ok"] += 1
                except Exception as e:
                    out["meili_fail"] += 1
                    out["errors"].append(f"meili:{d['doc_id']}: {type(e).__name__}: {str(e)[:100]}")
            embed_src = f"{d['title']}\n{d['summary']}\n{d['text'][:6000]}"
            meta = dict(d.get("meta") or {})
            meta.update({"summary": d["summary"], "summary_source": d["summary_src"],
                         "kind": d["kind"], "ts": ts})
            if kws:
                meta["keywords"] = kws
            pgs.upsert_document(
                conn,
                doc_id=d["doc_id"],
                source=SOURCE_TAG,
                ref_id=d["ref_id"],
                title=d["title"],
                content=d["text"][: pgs.CONTENT_MAX],
                meta=meta,
                embed_text_override=embed_src,
            )
            out["indexed"] += 1
        if out["indexed"]:
            try:
                pgs.compute_idf(conn)
            except Exception:
                pass
    except Exception as e:
        out["errors"].append(f"pgvector: {type(e).__name__}: {str(e)[:160]}")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out


def _z17_check_ingest_row_drop(state: dict, current_rows: int) -> None:
    """261226-ZG-V1-3WIRE: Z17 자동 적재 행 수 급감(전회 대비 30%↓) 경고."""
    if os.getenv("Z17_WIRE_V1", "1") == "0":
        return
    try:
        prev = int((state.get("stats") or {}).get("last_ingest_docs") or 0)
        if prev <= 0:
            return
        import zero_guards_top10 as zgt
        res = zgt.check_z17_row_drop(current_rows, 0, prev, 0)
        if res.get("status") == "WARN":
            print(f"[Z17] {res.get('summary')}", file=sys.stderr)
    except Exception:
        pass


def run_ingest(args, state: dict, physical: "_CyclePhysicalBudget | None" = None) -> dict:
    budget = _Budget(MAX_LLM_CALLS, use_llm=(not args.no_llm and not args.dry_run))
    # 261228 INGEST_TOKEN_GUARD_V1: 같은 내용 반복 재요약·중복 회차·시간당 폭주 차단(롤백 =0 → 예전 그대로).
    _guard = _TokenGuard(state, enabled=(_ingest_guard_on() and not args.dry_run))
    _guard.begin_run()
    budget.guard = _guard
    # 261228 INGEST_PHYSICAL_CAP_V1: main 이 준 회차 물리 예산을 공유한다(단독 호출이면 새로 만든다).
    if physical is None:
        physical = _CyclePhysicalBudget(enabled=(_ingest_physical_on() and not args.dry_run))
    budget.physical = physical
    docs: list[dict] = []
    per = {}
    try:
        tg = collect_telegram(state, args.limit_tg, budget, args.dry_run)
        per["telegram"] = len(tg)
        docs.extend(tg)
    except Exception as e:
        per["telegram_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    try:
        so = collect_social(state, args.limit_social, budget, args.dry_run)
        per["social"] = len(so)
        docs.extend(so)
    except Exception as e:
        per["social_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    try:
        ml = collect_mail(state, args.limit_mail, budget, args.dry_run)
        per["mail"] = len(ml)
        docs.extend(ml)
    except Exception as e:
        per["mail_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    try:
        cd = collect_changedetection(state, args.limit_cd, budget, args.dry_run)
        per["changedetection"] = len(cd)
        docs.extend(cd)
    except Exception as e:
        per["changedetection_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    try:
        yt = collect_youtube(state, args.limit_yt, budget, args.dry_run)
        per["youtube"] = len(yt)
        docs.extend(yt)
    except Exception as e:
        per["youtube_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    try:
        kk = collect_karakeep(state, args.limit_kk, budget, args.dry_run)
        per["karakeep"] = len(kk)
        docs.extend(kk)
    except Exception as e:
        per["karakeep_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    try:
        tr = collect_treasure(state, TREASURE_LIMIT, budget, args.dry_run)
        per["treasure_top3"] = len(tr)
        docs.extend(tr)
    except Exception as e:
        per["treasure_top3_error"] = f"{type(e).__name__}: {str(e)[:120]}"

    res: dict[str, Any] = {"ok": True, "dry_run": bool(args.dry_run), "collected": per, "docs": len(docs)}
    if not args.dry_run:
        res["token_guard"] = _guard.finish()   # 261228 INGEST_TOKEN_GUARD_V1 (결과 JSON·state 에 남긴다)
    res["physical_calls"] = physical.summary()  # 261228 INGEST_PHYSICAL_CAP_V1 (회차 물리 호출 집계)
    _z17_check_ingest_row_drop(state, len(docs))  # 261226-ZG-V1-3WIRE
    if args.dry_run:
        res["preview"] = [{"doc_id": d["doc_id"], "title": d["title"], "summary": d["summary"]} for d in docs]
    else:
        try:
            res["index"] = index_docs(docs)
        except Exception as e:
            res["ok"] = False
            res["index_error"] = f"{type(e).__name__}: {str(e)[:160]}"
        state.setdefault("stats", {})["last_ingest_at"] = _now()
        state["stats"]["last_ingest_docs"] = len(docs)
        recent = state.setdefault("recent_docs", [])
        for d in docs:
            recent.append({"doc_id": d["doc_id"], "kind": d["kind"], "title": d["title"], "ts": _now()})
        state["recent_docs"] = recent[-80:]
    return res


# ───────────────────────── 제미나이_함 회신 트리아지 ─────────────────────────
def load_triage() -> dict:
    st = _read_json(TRIAGE_PATH, None)
    if not isinstance(st, dict):
        st = {}
    st.setdefault("schema", SCHEMA_TRIAGE)
    st.setdefault("processed", {})
    st.setdefault("stats", {})
    return st


def save_triage(st: dict) -> None:
    st["updated_at"] = _now()
    st["stats"]["total_seen"] = len(st.get("processed", {}))
    _atomic_json(TRIAGE_PATH, st)


_TRIAGE_PROMPT = (
    "너는 지원팀 요약 담당이다. 아래는 제미나이 자문 회신 문서의 앞부분이다.\n"
    "규칙:\n"
    "1) '핵심3선'은 쉬운 한글 3문장(각 1줄).\n"
    "2) '티켓초안'은 바로 실행할 수 있는 것 1~3건. 각 항목은 제목(60자 이내)·할일(2줄 이내)·검증(1줄)로.\n"
    "3) 문서에 없는 내용은 지어내지 않는다.\n"
    '반드시 아래 JSON 형식만 출력(설명·코드펜스 금지):\n'
    '{"핵심3선": ["...","...","..."], "티켓초안": [{"제목":"...","할일":"...","검증":"..."}]}\n\n'
    "문서:\n"
)


def _parse_triage_json(text: str) -> dict | None:
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?", "", t).strip()
    t = re.sub(r"```$", "", t).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        d = json.loads(t[i : j + 1])
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    lines = d.get("핵심3선") or d.get("핵심_3선") or d.get("summary_3") or []
    drafts = d.get("티켓초안") or d.get("ticket_drafts") or []
    if isinstance(lines, str):
        lines = [lines]
    out_lines = [str(x).strip() for x in lines if str(x).strip()][:3]
    out_drafts = []
    for it in drafts if isinstance(drafts, list) else []:
        if isinstance(it, dict):
            title = str(it.get("제목") or it.get("title") or "").strip()[:80]
            todo = str(it.get("할일") or it.get("할_일") or it.get("todo") or "").strip()[:240]
            verify = str(it.get("검증") or it.get("검증방법") or it.get("verify") or "").strip()[:120]
            if title or todo:
                out_drafts.append({"제목": title or todo[:60], "할일": todo, "검증": verify})
        elif isinstance(it, str) and it.strip():
            out_drafts.append({"제목": it.strip()[:60], "할일": it.strip()[:240], "검증": ""})
    if not out_lines and not out_drafts:
        return None
    return {"summary_3": out_lines, "ticket_drafts": out_drafts[:3]}


def _local_triage(text: str) -> dict:
    """LLM 실패 시 로컬 규칙 폴백: 제목·굵은 줄에서 핵심 3선과 티켓 초안을 뽑는다."""
    lines = [re.sub(r"^[#>\-*\d.\s]+", "", x).replace("**", "").strip() for x in (text or "").splitlines()]
    keys = ("권고", "핵심", "결론", "요약", "우선", "적용", "도입", "추가", "개선", "티켓", "다음")
    scored = [x for x in lines if 18 <= len(x) <= 200 and any(k in x for k in keys)]
    if len(scored) < 3:
        scored += [x for x in lines if 18 <= len(x) <= 200]
    seen: set[str] = set()
    top: list[str] = []
    for x in scored:
        if x in seen:
            continue
        seen.add(x)
        top.append(x[:160])
        if len(top) >= 3:
            break
    drafts = []
    for x in top[:3]:
        drafts.append({"제목": x[:56], "할일": x[:200], "검증": "실행 증거·테스트 후 done 게이트"})
    return {"summary_3": top, "ticket_drafts": drafts}


def triage_text(text: str, physical: "_CyclePhysicalBudget | None" = None, ticket_id=None) -> dict:
    """문서 앞부분 → {summary_3, ticket_drafts, llm_source}.
    261228 INGEST_PHYSICAL_CAP_V1: 회차 물리 LLM 총호출 예산을 여기서도 소비한다(상한이면 로컬 폴백).
    261228 INGEST_TRIAGE_GUARD_V1: excerpt 3,500→2,000자(롤백 =0).
    261231 L6-SET2: ticket_id 를 받아 role-2 호출에 실는다(기본 OFF — INGEST_TRIAGE_TICKET_ATTRIB_V1=1)."""
    if os.getenv("REPLY_TRIAGE_LLM_V1", "0").strip().lower() in ("0", "false", "off", "no"):  # 261228 PROJ1: role-2 LLM 대신 0원 _local_triage 우선 · 롤백: REPLY_TRIAGE_LLM_V1=1
        out = _local_triage(text)
        out["llm_source"] = "local_0token"
        return out
    if _ingest_triage_guard_on():
        excerpt = (text or "")[:int(_ingest_guard_num("INGEST_TRIAGE_EXCERPT_CHARS", 2000))]
    else:
        excerpt = (text or "")[:3500]
    if physical is not None and not physical.take("reply_triage"):
        out = _local_triage(text)
        out["llm_source"] = "physical_cap"
        return out
    try:
        import free_llm_helper

        _z26_prompt_bloat_warn(_TRIAGE_PROMPT + excerpt, "role-2:triage")  # 261229 COMBO-B: Z26 프롬프트 비대 경고 (Z26_BLOAT_WARN_V1=0 롤백)
        _l6_tid = None
        if ticket_id and os.getenv("INGEST_TRIAGE_TICKET_ATTRIB_V1", "0").strip().lower() in ("1", "true", "on", "yes"):
            _l6_tid = str(ticket_id)
        res = free_llm_helper.call_role_detail("role-2", _TRIAGE_PROMPT + excerpt, max_tokens=900, ticket_id=_l6_tid)
        try:
            _tried = res.get("tried") or []
            if physical is not None and isinstance(_tried, list) and len(_tried) > 1:
                physical.charge("reply_triage", len(_tried) - 1)  # 체인 폴백 실제 공급자 시도만큼 더 센다
        except Exception:
            pass
        if res.get("ok"):
            parsed = _parse_triage_json(res.get("text", ""))
            if parsed:
                parsed["llm_source"] = f"role-2/{res.get('endpoint')}:{res.get('model')}"
                return parsed
    except Exception:
        pass
    out = _local_triage(text)
    out["llm_source"] = "local_fallback"
    return out


# ══════════════════ 261228 INGEST_CONTENT_SHA_REUSE_V1: 내용 SHA256 + source_id/scope 재사용 ══════════════════
#  왜: 예전 REPLY 트리아지는 ①파일명별 size+mtime 이 그대로면 건넌띄고 ②파일명별 sha256 이 같을 때만 재사용했다.
#      그래서 이름이 바뀌면 같은 내용도 다시 LLM 을 부르고, 같은 크기·mtime 에서 바이트만 바뀌면 놓쳤다.
#      이제 실제 내용 SHA256 + source_id/scope 가 모두 같을 때만 재사용한다(이름 바뀜 재호출 0 · 내용 바뀜 재호출).
#  롤백: INGEST_CONTENT_SHA_REUSE_V1=0 → 예전 파일명+size+mtime 방식 그대로.
INGEST_CONTENT_REUSE_FLAG = "INGEST_CONTENT_SHA_REUSE_V1"
_REPLY_IDENTITY_KEYS = ("source_id", "scope", "source_rev", "schema_rev", "task_id")


def _ingest_content_reuse_on() -> bool:
    return os.getenv(INGEST_CONTENT_REUSE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _reply_source_id(raw: bytes) -> str:
    """REPLY 문서 내용에서 나오는 이름 독립 출처 식별자: 대상 질문 참조 우선, 없으면 첫 제목 줄."""
    try:
        text = (raw or b"")[:4000].decode("utf-8", errors="replace")
    except Exception:
        text = ""
    m = re.search(r"대상\s*질문\s*[:：]\s*(\S+)", text)
    if m and m.group(1).strip():
        return m.group(1).strip()[:200]
    for ln in text.splitlines():
        s = ln.strip().lstrip("\ufeff").strip("#* ").strip()
        if s:
            return s[:200]
    return "unknown"


def _reply_identity(raw: bytes, box: pathlib.Path) -> dict:
    """재사용 판정용 식별자. source_rev=실제 내용 sha256, scope=이 박스 폴더."""
    sha = hashlib.sha256(raw or b"").hexdigest()
    sid = _reply_source_id(raw)
    return {"source_id": sid, "scope": "gemini_box:" + str(box), "source_rev": sha,
            "schema_rev": SCHEMA_TRIAGE, "task_id": sid}


def _identity_same(rec: dict, identity: dict) -> bool:
    if not isinstance(rec, dict) or not isinstance(identity, dict):
        return False
    if not all(isinstance(identity.get(k), str) and identity.get(k) for k in _REPLY_IDENTITY_KEYS):
        return False
    return all(rec.get(k) == identity.get(k) for k in _REPLY_IDENTITY_KEYS)


def _content_reuse_index(processed: dict) -> dict:
    """(sha256, source_id, scope) → (파일명, triaged 레코드). identity 가 저장된 triaged 레코드만."""
    idx: dict = {}
    for _n, _r in (processed or {}).items():
        if not isinstance(_r, dict) or _r.get("status") != "triaged":
            continue
        _sha = _r.get("sha256")
        if not (isinstance(_sha, str) and len(_sha) == 64):
            continue
        if not all(isinstance(_r.get(k), str) and _r.get(k) for k in _REPLY_IDENTITY_KEYS):
            continue
        idx[(_sha, _r["source_id"], _r["scope"])] = (_n, _r)
    return idx


def _reply_reuse_record(prec: dict, pname: str, raw: bytes, st: os.stat_result, identity: dict) -> dict:
    """다른 이름으로 이미 triaged 된 같은 내용 레코드를 이 파일명 자리에 복사(LLM 호출 0)."""
    return {
        "sha256": hashlib.sha256(raw or b"").hexdigest(),
        "size": len(raw or b""),
        "mtime": int(st.st_mtime),
        "status": "triaged",
        "triaged_at": _now(),
        "llm_source": "sha256_reuse",
        "reused_from": pname,
        "summary_3": list(prec.get("summary_3") or []),
        "ticket_drafts": list(prec.get("ticket_drafts") or []),
        **{k: identity[k] for k in _REPLY_IDENTITY_KEYS},
    }


def _collect_gemini_reply_files(box: pathlib.Path) -> list[pathlib.Path]:
    """REPLY_*.md 수집 + GPRO_REORDER_LOOP_V1 활성 시 구글독스 내보내기 REPLY_GPRO_*.txt(.md.txt) 함께 수집."""
    found: dict[str, pathlib.Path] = {}
    for p in box.glob("REPLY_*.md"):
        if p.name and not p.name.endswith(".md.md"):
            found[p.name] = p
    if os.getenv("GPRO_REORDER_LOOP_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        for p in box.glob("REPLY_GPRO_*.txt"):
            if p.name:
                found[p.name] = p
    return sorted(found.values(), key=lambda p: p.stat().st_mtime)


def run_gemini(args, triage: dict, physical: "_CyclePhysicalBudget | None" = None) -> dict:
    _ensure_nas_mounted()
    box = GEMINI_BOX
    out: dict[str, Any] = {"ok": True, "dry_run": bool(args.dry_run), "box": str(box)}
    if not box.exists():
        out["ok"] = False
        out["error"] = "gemini_box_not_found"
        return out
    # 261228 INGEST_PHYSICAL_CAP_V1: main 이 준 회차 물리 예산을 ASK 자문·REPLY 트리아지에도 건다.
    if physical is None:
        physical = _CyclePhysicalBudget(enabled=(_ingest_physical_on() and not args.dry_run))
    # 261226-226: ASK_*.md 자동 자문 접수·실행·회신 폐루프 (GEMINI_ADVICE_LOOP_V1=0 롤백)
    try:
        import gemini_advice_loop as _gal

        _ask_kw: dict | None = {}
        if physical.enabled and not args.dry_run and not args.no_llm:
            if physical.remaining() <= 0:
                out["advice_loop"] = {"ok": True, "skipped": "cycle_physical_cap",
                                      "limit_per_cycle": physical.max_calls}
                _ask_kw = None
            else:
                def _phys_llm_fn(_prompt: str, _p=physical, _gal_mod=_gal):
                    if not _p.take("ask_advice"):
                        return {"ok": False, "status": None, "error": "cycle_physical_cap"}
                    return _gal_mod.call_free_gemini(_prompt)
                _ask_kw = {"llm_fn": _phys_llm_fn}
        if _ask_kw is not None:
            out["advice_loop"] = _gal.process_asks(
                box_dirs=[box, box / "사내연락망_질문답변"],
                dry_run=bool(args.dry_run),
                no_llm=bool(args.no_llm),
                limit=max(1, int(getattr(args, "limit_ask", 1))),
                force_ask=getattr(args, "force_ask", None),
                no_bootstrap=bool(args.no_bootstrap),
                **_ask_kw,
            )
    except Exception as e:
        out["advice_loop"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    try:
        files = _collect_gemini_reply_files(box)
    except OSError as e:
        out["ok"] = False
        out["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return out
    processed: dict = triage.setdefault("processed", {})
    out["files_found"] = len(files)

    # 첫 실행: 기존 파일은 기준선으로만 기록, 가장 최근 비어있지 않은 1건만 분석 대상으로.
    if not processed and not args.no_bootstrap and files:
        latest: pathlib.Path | None = None
        for f in files:
            try:
                raw = f.read_bytes()
            except OSError:
                continue
            sha = hashlib.sha256(raw).hexdigest()
            rec = {"sha256": sha, "size": len(raw), "mtime": int(f.stat().st_mtime),
                   "status": "empty" if len(raw) == 0 else "baseline"}
            processed[f.name] = rec
            if len(raw) > 0 and (latest is None or f.stat().st_mtime >= latest.stat().st_mtime):
                latest = f
        triage["baseline_bootstrapped_at"] = _now()
        if latest is not None:
            processed[latest.name]["status"] = "pending_triage"
        out["bootstrapped"] = len(processed)

    # 분석 대상: 새 파일 / 내용이 바뀐 파일 / pending_triage / --force-file
    _reuse_on = _ingest_content_reuse_on()
    _content_index = _content_reuse_index(processed) if _reuse_on else {}
    out["reused"] = 0
    pending: list[pathlib.Path] = []
    if args.force_file:
        for f in files:
            if f.name == args.force_file or f.stem == args.force_file:
                pending = [f]
                break
    elif _reuse_on:
        # 261228 INGEST_CONTENT_SHA_REUSE_V1: 파일명·size·mtime 이 아니라 실제 내용 SHA256(+source_id/scope)으로 판정한다.
        for f in files:
            try:
                st = f.stat()
                raw = f.read_bytes()
            except OSError:
                continue
            sha = hashlib.sha256(raw).hexdigest()
            ident = _reply_identity(raw, box)
            rec = processed.get(f.name)
            if rec and rec.get("status") not in ("pending_triage", "error"):
                if rec.get("sha256") == sha:
                    # 같은 파일명·같은 내용. 예전 레코드(식별자 없음)는 식별자를 백필해 이후 이름 변경에도 재사용되게 한다.
                    if not all(rec.get(k) for k in _REPLY_IDENTITY_KEYS):
                        rec.update({k: ident[k] for k in _REPLY_IDENTITY_KEYS})
                    if _identity_same(rec, ident):
                        if rec.get("status") == "triaged":
                            _content_index[(sha, ident["source_id"], ident["scope"])] = (f.name, rec)
                        continue
            hit = _content_index.get((sha, ident["source_id"], ident["scope"]))
            if hit and hit[0] != f.name:
                processed[f.name] = _reply_reuse_record(hit[1], hit[0], raw, st, ident)
                out["reused"] = int(out.get("reused") or 0) + 1
                _content_index[(sha, ident["source_id"], ident["scope"])] = (f.name, processed[f.name])
                continue
            pending.append(f)
    else:
        for f in files:
            try:
                st = f.stat()
            except OSError:
                continue
            rec = processed.get(f.name)
            if rec and rec.get("status") not in ("pending_triage", "error"):
                # 크기·mtime 이 그대로면 읽지 않고 넘어간다(0비용)
                if rec.get("size") == st.st_size and rec.get("mtime") == int(st.st_mtime):
                    continue
            pending.append(f)
    pending = pending[-max(1, args.limit_gemini):] if not args.force_file else pending
    out["pending"] = len(pending)

    triaged: list[dict] = []
    for f in pending:
        try:
            raw = f.read_bytes()
            st = f.stat()
        except OSError as e:
            out.setdefault("errors", []).append(f"{f.name}: {type(e).__name__}")
            continue
        sha = hashlib.sha256(raw).hexdigest()
        ident = _reply_identity(raw, box) if _reuse_on else {}
        prev = processed.get(f.name) or {}
        if prev.get("sha256") == sha and prev.get("status") == "triaged" and not args.force_file:
            processed[f.name] = {**prev, "status": "triaged"}
            continue
        if _reuse_on and not args.force_file:
            # 같은 내용이 이미 다른 이름으로 triaged 돠 있으면 LLM 재호출 없이 재사용한다(이름 바뀜 재호출 0).
            hit = _content_index.get((sha, ident["source_id"], ident["scope"]))
            if hit and hit[1].get("sha256") == sha:
                processed[f.name] = _reply_reuse_record(hit[1], hit[0], raw, st, ident)
                out["reused"] = int(out.get("reused") or 0) + 1
                _content_index[(sha, ident["source_id"], ident["scope"])] = (f.name, processed[f.name])
                continue
        if len(raw) == 0:
            processed[f.name] = {"sha256": sha, "size": 0, "mtime": int(st.st_mtime),
                                 "status": "empty", "triaged_at": _now()}
            continue
        text = raw.decode("utf-8", errors="replace").lstrip("\ufeff")
        if args.dry_run:
            res = _local_triage(text)
            res["llm_source"] = "dry_run_local"
        elif args.no_llm:
            res = _local_triage(text)
            res["llm_source"] = "local_fallback"
        else:
            # 261228 INGEST_TRIAGE_GUARD_V1(=0 롤백): 짧은 회신 0토큰 로컬 분류 + role-2 시간당 상한(기본 3콜)
            if not _ingest_triage_guard_on():
                res = triage_text(text, physical=physical, ticket_id=((ident or {}).get("task_id") or None))
            else:
                _tg_text = (text or "").strip()
                _tg_lines = len([ln for ln in _tg_text.splitlines() if ln.strip()])
                if len(_tg_text) < int(_ingest_guard_num("INGEST_TRIAGE_MIN_CHARS", 400)) and _tg_lines <= 3:
                    res = _local_triage(text)
                    res["llm_source"] = "short_local"
                else:
                    _tg_hist = triage.setdefault("stats", {}).setdefault("triage_llm_calls", [])
                    _tg_now = time.time()
                    _tg_hist[:] = [t for t in _tg_hist if isinstance(t, (int, float)) and -1 <= _tg_now - t < 3600]
                    _tg_cap = int(_ingest_guard_num("INGEST_TRIAGE_MAX_HOUR", 3))
                    if _tg_cap > 0 and len(_tg_hist) >= _tg_cap:
                        res = _local_triage(text)
                        res["llm_source"] = "triage_hour_cap"
                    else:
                        if _tg_cap > 0:
                            _tg_hist.append(round(_tg_now, 3))
                        res = triage_text(text, physical=physical, ticket_id=((ident or {}).get("task_id") or None))
        rec = {
            "sha256": sha,
            "size": len(raw),
            "mtime": int(st.st_mtime),
            "status": "triaged",
            "triaged_at": _now(),
            "llm_source": res.get("llm_source"),
            "summary_3": res.get("summary_3") or [],
            "ticket_drafts": res.get("ticket_drafts") or [],
        }
        if _reuse_on:
            rec.update({k: ident[k] for k in _REPLY_IDENTITY_KEYS})
            _content_index[(sha, ident["source_id"], ident["scope"])] = (f.name, rec)
        processed[f.name] = rec
        triaged.append({"file": f.name, **{k: rec[k] for k in ("summary_3", "ticket_drafts", "llm_source")}})

    out["triaged"] = len(triaged)
    out["items"] = triaged
    out["total_seen"] = len(processed)
    out["physical"] = physical.summary()  # 261228 INGEST_PHYSICAL_CAP_V1
    if not args.dry_run:
        triage.setdefault("stats", {})["last_run_at"] = _now()
        triage["stats"]["last_run_new"] = len(triaged)
        triage["stats"]["triaged_total"] = sum(
            1 for r in processed.values() if isinstance(r, dict) and r.get("status") == "triaged"
        )
        triage["source_dir"] = str(box)
        save_triage(triage)
    # 270102-GPRO-LOOP-09: 수거된 REPLY_GPRO_* 기반 4영역 자문 재발주 폐루프 (GPRO_REORDER_LOOP_V1=0 1초 롤백)
    try:
        from zr_modules import gpro_reorder_loop as _grl

        out["gpro_reorder"] = _grl.run_reorder_cycle(
            triage_data=triage,
            box_dir=box,
            dry_run=bool(args.dry_run),
        )
    except Exception as e:
        out["gpro_reorder"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    return out


# ───────────────────────── main ─────────────────────────
def selftest_gemini_advice() -> int:
    """261226-226 자가시험: 합성 ASK 1건 접수→실행→동일 ID REPLY·검증, 중복/429/타임아웃/롤백 fixture.

    외부 호출 없이 임시 폴더와 stub(llm_fn·bus_fn)만 쓴다. 실제 NAS·state 는 건드리지 않는다.
    """
    import tempfile
    import gemini_advice_loop as gal

    results: list[tuple[str, bool, str]] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        results.append((name, bool(cond), detail))

    with tempfile.TemporaryDirectory(prefix="gal_selftest_") as td:
        root = pathlib.Path(td)
        box = root / "box"
        box.mkdir(parents=True)
        spath = root / "state.json"

        ask = box / "ASK_261226-226-selftest.md"
        ask.write_text(
            "# 자문 요청\n- 티켓 ID: 261226-226\n- 요청 ID: ASK-SELFTEST-001\n\n"
            "## 질문\n합성 자문 요청: 접수→실행→회신 루프가 도는지 확인한다.\n",
            encoding="utf-8",
        )

        calls = {"llm": 0, "bus": 0}

        def fake_llm(prompt: str) -> dict:
            calls["llm"] += 1
            return {"ok": True, "text": "합성 자문 회신 본문입니다.", "endpoint": "stub", "status": 200}

        def fake_bus(meta: dict, reply_path: pathlib.Path, dry_run: bool) -> dict:
            calls["bus"] += 1
            return {"ok": True, "stub": True}

        # 1) 합성 ASK 1건 → 접수→실행→REPLY(같은 ID)→verified
        out1 = gal.process_asks(box_dirs=[box], state_path=spath, limit=1,
                                llm_fn=fake_llm, bus_fn=fake_bus, no_bootstrap=True)
        reply = box / "REPLY_ASK_261226-226-selftest.md"
        proc = out1.get("processed") or []
        check("ask_to_reply_verified",
              reply.is_file() and proc and proc[0].get("status") == "verified",
              f"processed={proc[:1]}")
        if reply.is_file():
            body = reply.read_text(encoding="utf-8")
            _aid = (proc[0].get("ask_id") if proc else "") or ""
            check("reply_same_ask_id", bool(_aid) and _aid in body, f"ask_id={_aid}")
        check("llm_called_once", calls["llm"] == 1, f"llm={calls['llm']}")
        check("bus_called_once", calls["bus"] == 1, f"bus={calls['bus']}")

        # 2) 중복: 같은 ASK 다시 → 새 실행 없음
        out2 = gal.process_asks(box_dirs=[box], state_path=spath, limit=1,
                                llm_fn=fake_llm, bus_fn=fake_bus, no_bootstrap=True)
        check("duplicate_no_reexec", calls["llm"] == 1 and (out2.get("processed") or []) == [],
              f"llm={calls['llm']} processed={len(out2.get('processed') or [])}")

        # 3) 429 → rate_limited + cooldown
        ask2 = box / "ASK_261226-226-rate.md"
        ask2.write_text("# 자문 요청\n- 요청 ID: ASK-SELFTEST-429\n\n질문: 429 시험\n", encoding="utf-8")

        def llm_429(prompt: str) -> dict:
            return {"ok": False, "status": 429, "error": "429 Too Many Requests"}

        out3 = gal.process_asks(box_dirs=[box], state_path=spath, limit=1,
                                llm_fn=llm_429, bus_fn=fake_bus, no_bootstrap=True)
        p3 = (out3.get("processed") or [{}])[0]
        check("rate_limit_classified", p3.get("status") == "rate_limited", f"status={p3.get('status')}")
        st3 = json.loads(spath.read_text(encoding="utf-8"))
        rec3 = st3["requests"].get("ASK-SELFTEST-429", {})
        check("rate_limit_cooldown_set", float(rec3.get("cooldown_until") or 0) > 0,
              f"cooldown={rec3.get('cooldown_until')}")

        # 4) 타임아웃 → timeout
        ask3 = box / "ASK_261226-226-timeout.md"
        ask3.write_text("# 자문 요청\n- 요청 ID: ASK-SELFTEST-TIMEOUT\n\n질문: 타임아웃 시험\n", encoding="utf-8")

        def llm_timeout(prompt: str) -> dict:
            return {"ok": False, "status": None, "error": "read timed out"}

        out4 = gal.process_asks(box_dirs=[box], state_path=spath, limit=1,
                                llm_fn=llm_timeout, bus_fn=fake_bus, no_bootstrap=True)
        p4 = (out4.get("processed") or [{}])[0]
        check("timeout_classified", p4.get("status") == "timeout", f"status={p4.get('status')}")

        # 5) 롤백 스위치 GEMINI_ADVICE_LOOP_V1=0 → 비활성
        old = os.environ.get("GEMINI_ADVICE_LOOP_V1")
        os.environ["GEMINI_ADVICE_LOOP_V1"] = "0"
        try:
            out5 = gal.process_asks(box_dirs=[box], state_path=spath, limit=1,
                                    llm_fn=fake_llm, bus_fn=fake_bus, no_bootstrap=True)
            check("rollback_switch_off", out5.get("enabled") is False, str(out5.get("skipped")))
        finally:
            if old is None:
                os.environ.pop("GEMINI_ADVICE_LOOP_V1", None)
            else:
                os.environ["GEMINI_ADVICE_LOOP_V1"] = old

        # 6) dry_run 은 REPLY 를 쓰지 않는다
        ask4 = box / "ASK_261226-226-dry.md"
        ask4.write_text("# 자문 요청\n- 요청 ID: ASK-SELFTEST-DRY\n\n질문: 드라이런\n", encoding="utf-8")
        out6 = gal.process_asks(box_dirs=[box], state_path=spath, limit=1, dry_run=True,
                                llm_fn=fake_llm, bus_fn=fake_bus, no_bootstrap=True)
        check("dry_run_no_reply_file",
              not (box / "REPLY_ASK_261226-226-dry.md").exists(),
              f"processed={len(out6.get('processed') or [])}")

    # 7) 실제 state 기록: 무료·무민감 실증 1건(verified) 있는지
    try:
        st = json.loads(gal.DEFAULT_STATE_PATH.read_text(encoding="utf-8"))
        ver = [k for k, v in (st.get("requests") or {}).items()
               if isinstance(v, dict) and v.get("status") == "verified"]
        check("real_state_has_verified", len(ver) > 0, f"verified={len(ver)}")
    except Exception as e:  # noqa: BLE001
        check("real_state_has_verified", False, f"{type(e).__name__}")

    ok_n = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + (" · " + detail if detail else ""))
    print(f"SELFTEST {'OK' if ok_n == len(results) else 'FAIL'} {ok_n}/{len(results)}")
    return 0 if ok_n == len(results) else 1


def selftest_gpro_reorder() -> int:
    """270102-GPRO-LOOP-09 자가시험: 4영역 분류·재발주·중복/역압/회신재개방·롤백·안전차단 격리 검증."""
    _tests_dir = str(SCRIPTS / "tests")
    if _tests_dir not in sys.path:
        sys.path.insert(0, _tests_dir)
    import test_gpro_reorder_loop as _tgr

    res = _tgr.run_tests()
    return 0 if res.get("passed") == res.get("total") and res.get("total", 0) > 0 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="외부 유입 3줄 요약·pgvector 색인 + 제미나이 회신 트리아지")
    ap.add_argument("--mode", choices=["ingest", "gemini", "all"], default="all")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit-tg", type=int, default=DEFAULT_LIMIT_TG)
    ap.add_argument("--limit-social", type=int, default=DEFAULT_LIMIT_SOCIAL)
    ap.add_argument("--limit-mail", type=int, default=DEFAULT_LIMIT_MAIL)
    ap.add_argument("--limit-cd", type=int, default=DEFAULT_LIMIT_CD)
    ap.add_argument("--limit-yt", type=int, default=DEFAULT_LIMIT_YT)
    ap.add_argument("--limit-kk", type=int, default=DEFAULT_LIMIT_KK)
    ap.add_argument("--limit-gemini", type=int, default=DEFAULT_LIMIT_GEMINI)
    ap.add_argument("--limit-ask", type=int, default=1, help="회차당 자동 자문 실행 상한")
    ap.add_argument("--force-file", default=None, help="제미나이_함 회신 1건 강제 재분석(파일명)")
    ap.add_argument("--force-ask", default=None, help="제미나이_함 ASK 1건 강제 자문 실행(파일명)")
    ap.add_argument("--no-bootstrap", action="store_true", help="첫 실행 기준선 채우기 생략")
    ap.add_argument("--selftest-gemini-advice", action="store_true",
                    help="261226-226 자가시험: 합성 ASK 접수→실행→회신·중복/429/타임아웃/롤백")
    ap.add_argument("--selftest-gpro-reorder", action="store_true",
                    help="270102-GPRO-LOOP-09 자가시험: REPLY_GPRO 기반 4영역 재발주 폐루프·역압·롤백·안전선")
    args = ap.parse_args(argv)

    if args.mode == "ingest" and not args.no_llm and os.getenv("INGEST_LLM_V1", "0").strip().lower() in ("0", "false", "off", "no"):  # 261228 PROJ1: ingest 0원(로컬 3줄) 기본 · 롤백: INGEST_LLM_V1=1
        args.no_llm = True

    if args.selftest_gemini_advice:
        return selftest_gemini_advice()
    if args.selftest_gpro_reorder:
        return selftest_gpro_reorder()

    has_error = False
    result: dict[str, Any] = {"ts": _now(), "mode": args.mode, "dry_run": bool(args.dry_run)}
    # 261228 INGEST_PHYSICAL_CAP_V1: 한 회차(실행 1번) 전체가 공유하는 물리 LLM 총호출 예산.
    _physical = _CyclePhysicalBudget(enabled=(_ingest_physical_on() and not args.dry_run))
    _z07_retry_storm_warn()  # 261229 COMBO-B: Z07 재시도 폭풍 경고 (Z07_RETRY_WARN_V1=0 롤백)

    if args.mode in ("ingest", "all"):
        state = load_state()
        work = copy.deepcopy(state) if args.dry_run else state
        try:
            r = run_ingest(args, work, _physical)
            result["ingest"] = r
            if r.get("collected", {}).get("telegram_error") and r.get("collected", {}).get("telegram") is None:
                has_error = True
            if not r.get("ok", True):
                has_error = True
        except Exception as e:  # 절대 밖으로 던지지 않는다
            has_error = True
            result["ingest"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        if not args.dry_run:
            try:
                save_state(work)
            except Exception as e:
                has_error = True
                result["state_save_error"] = f"{type(e).__name__}: {str(e)[:120]}"
            # 261225-P1-INVEST-FULL-LOOP: 외부 유입 → 투자 신호등 갱신·알림·복습 추천 훅 (INVEST_LOOP_V1=0 롤백)
            try:
                _inv_dir = str(pathlib.Path(__file__).resolve().parent / "investment")
                if _inv_dir not in sys.path:
                    sys.path.insert(0, _inv_dir)
                import invest_full_loop as _ifl
                if _ifl.enabled():
                    _ing = result.get("ingest") or {}
                    _ifl.record_ingest(int(_ing.get("docs") or 0), _ing.get("collected") or {})
            except Exception:
                pass

    if args.mode in ("gemini", "all"):
        triage = load_triage()
        work_t = copy.deepcopy(triage) if args.dry_run else triage
        try:
            tr = run_gemini(args, work_t, _physical)
            result["gemini"] = tr
            if not tr.get("ok", True):
                has_error = True
        except Exception as e:
            has_error = True
            result["gemini"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}

    result["physical_calls"] = _physical.summary()  # 261228 INGEST_PHYSICAL_CAP_V1 (회차 물리 호출 집계)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        parts = []
        ing = result.get("ingest") or {}
        if ing:
            c = ing.get("collected") or {}
            ix = ing.get("index") or {}
            parts.append(
                "ingest: 새 유입 tg=%s social=%s mail=%s cd=%s yt=%s kk=%s → 색인 %s건(Meili %s/%s)%s"
                % (c.get("telegram"), c.get("social"), c.get("mail"), c.get("changedetection"),
                   c.get("youtube"), c.get("karakeep"), ix.get("indexed", 0),
                   ix.get("meili_ok", 0), ix.get("meili_ok", 0) + ix.get("meili_fail", 0),
                   " [DRY]" if args.dry_run else "")
            )
        gm = result.get("gemini") or {}
        if gm:
            gr = gm.get("gpro_reorder") or {}
            gr_part = ""
            if gr.get("skipped"):
                gr_part = f" · 재발주({gr.get('skipped')})"
            elif gr.get("generated"):
                gr_part = f" · 재발주 {len(gr.get('generated') or [])}건"
            parts.append(
                "gemini: 회신 %s건 중 새 %s건 분석(누적 %s건)%s%s"
                % (gm.get("files_found"), gm.get("triaged"), gm.get("total_seen"),
                   gr_part, " [DRY]" if args.dry_run else "")
            )
        print("🌐 external_ingest " + " · ".join(parts))
        for it in (gm.get("items") or [])[:3]:
            print("  - %s [%s]" % (it.get("file"), it.get("llm_source")))
            for ln in (it.get("summary_3") or []):
                print("      · " + str(ln)[:140])
            for d in (it.get("ticket_drafts") or [])[:3]:
                print("      ▸ 티켓초안: %s" % d.get("제목"))
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
