#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""정보 신선도 지도 · 지식 충돌 탐지기 (19번 + 20번 · 0원 · 읽기 전용 · 순수 stdlib).

[19번 정보 신선도 지도]
  영구 지식(원칙·표준·규칙·조사 지식 카드 → 갱신 불필요)과
  휘발 정보(스냅샷·실측 수치 → 1일 / 티켓 사건·교훈 기록 → 7일)를
  자동 분류하고, TTL 이 지난 항목과 실물과 어긋난(stale drift) 항목을 추출한다.

[20번 지식 충돌 탐지기]
  같은 환경변수(*_V1=0 vs =1), 같은 숫자 지표(파일 수·줄 수·기준 줄 수 등),
  경로, 규칙(대체됐다는 옛 규칙이 다른 문서에 그대로 남음)이
  서로 다른 문서에서 반대 값으로 적힌 충돌 후보를 정본 근거와 함께 추출한다.

입력(기본 · 모두 읽기만 함):
  ~/.hermes/state/research_map_slim_toc.md
  ~/.hermes/state/library_map_5shelves.md
  ~/.hermes/state/lessons_work_core.md
  ~/.hermes/local_rules/*.txt  (+ 같은 규칙 폴더의 *.md · references/*.md = 규칙 문서)

쓰기: 기본 0. --out PATH 를 명시했을 때만 그 파일 하나를 원자적으로 쓴다.
롤백: FRESHNESS_CONFLICT_V1=0 → 아무것도 읽지 않고 rc=0으로 즉시 종료.

사용:
  python3 freshness_and_conflict_scan.py                 # 스캔 JSON 출력
  python3 freshness_and_conflict_scan.py --quiet         # 핵심 숫자만
  python3 freshness_and_conflict_scan.py --out report.json
  python3 freshness_and_conflict_scan.py --selftest      # 격리 자체시험
  FRESHNESS_CONFLICT_V1=0 python3 freshness_and_conflict_scan.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOOL_VERSION = "1.0.0"
SCHEMA = "FRESHNESS_CONFLICT_SCAN_V1"
ROLLBACK_ENV = "FRESHNESS_CONFLICT_V1"
KST = timezone(timedelta(hours=9))

STATE_FILES = (
    ("research_map_slim_toc.md", "state_map"),
    ("library_map_5shelves.md", "state_map"),
    ("lessons_work_core.md", "lessons"),
)
TTL_DAYS = {"volatile_1d": 1, "volatile_7d": 7}
MAX_FILE_BYTES = 2_000_000
SECRET_NAME_RE = re.compile(
    r"(^|[._-])(env|secret|credential|id_rsa|id_ed25519|token|passwd|password)([._-]|$)", re.I
)

TS_RE = r"(20\d{2}-\d{2}-\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?"
SNAP_RE = re.compile(r"(?:생성|스냅샷|갱신|기준|실측)\s*[:：]?\s*(" + TS_RE + r")(?:\s*KST)?")
LESSON_RE = re.compile(r"^\s*[-+]\s*\[(" + TS_RE + r")\]\s*(.*)$")
CARD_RE = re.compile(r"^\s*-\s*(20\d{2}-\d{2}-\d{2})\s+[·\[]")
NUM_UNIT_RE = re.compile(
    r"(?<![\w.])(\d[\d,]*)\s*(줄|개|건|파일|종|KB|MB|B|%|자|초|분|시간|일)"
)
NORMATIVE_WORDS = (
    "원칙", "규칙", "표준", "금지", "필수", "정본", "롤백", "상한",
    "허용", "제한", "철칙", "의무",
)
STRONG_STATUS_WORDS = ("TODO", "진행 중", "진행중", "미실행")
ENV_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9_]{2,})\s*=\s*([A-Za-z0-9_./:-]+)")
ENV_PLACEHOLDERS = {"FLAG"}
SUPERSEDE_RE = re.compile(
    r"([가-힣A-Za-z0-9]+(?:\s+[가-힣A-Za-z0-9]+){0,3})\s*규칙[은는이가]?[^\n]{0,40}?(?:대체|폐기)"
)
MODIFIER_WORDS = {"상세본의", "상세본", "과거", "옛", "기존", "이전", "구", "작은"}
BACKTICK_RE = re.compile(r"`([^`\n]{2,140})`")
PATH_EXT = (".md", ".py", ".json", ".jsonl", ".txt", ".sh", ".html", ".css", ".js", ".yaml", ".yml")
# "미실행" 이라고 적혀 있지만 실물이 생기면 낡은 주장이 되는 대상(대상 파일은 root 기준)
ABSENT_TARGETS = (
    (re.compile(r"목차\s*뷰|research_map_slim_toc"), "state/research_map_slim_toc.md", "~100줄 목차 뷰"),
)
FLAG_RE = re.compile(r"\b([A-Z][A-Z0-9_]{3,}_V\d+)\b")
PY_RE = re.compile(r"([A-Za-z0-9_./-]+\.py)")


# ────────────────────────────────────────────────────────────── 시간·기본 도우미
def parse_ts(text: str):
    """문자열 안의 첫 YYYY-MM-DD[ HH:MM[:SS]] 를 KST 시각으로."""
    if not text:
        return None
    m = re.search(TS_RE, text)
    if not m:
        return None
    y, mo, d = map(int, m.group(1).split("-"))
    hh = int(m.group(2) or 0)
    mi = int(m.group(3) or 0)
    ss = int(m.group(4) or 0)
    try:
        return datetime(y, mo, d, hh, mi, ss, tzinfo=KST)
    except ValueError:
        return None


def iso(dt):
    return dt.astimezone(KST).isoformat(timespec="seconds") if dt else None


def _rel_name(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


# ────────────────────────────────────────────────────────────── 입력 수집(읽기만)
def _read_doc(path: Path, name: str, role: str) -> dict:
    rec = {
        "name": name, "role": role, "path": str(path), "exists": False,
        "bytes": 0, "lines": [], "sha256": None, "mtime": None, "mtime_dt": None,
        "skipped": None, "snapshot_ts": None, "snapshot_source": None,
    }
    if SECRET_NAME_RE.search(path.name):
        rec["skipped"] = "secret_like_name"
        return rec
    try:
        if path.is_symlink():
            rec["skipped"] = "symlink"
            return rec
        if not path.is_file():
            rec["skipped"] = "missing"
            return rec
        st = path.stat()
        if st.st_size > MAX_FILE_BYTES:
            rec["skipped"] = "too_large"
            return rec
        data = path.read_bytes()
        rec["exists"] = True
        rec["bytes"] = len(data)
        rec["sha256"] = hashlib.sha256(data).hexdigest()
        rec["mtime_dt"] = datetime.fromtimestamp(st.st_mtime, KST)
        rec["mtime"] = iso(rec["mtime_dt"])
        rec["lines"] = data.decode("utf-8", errors="replace").splitlines()
    except OSError as exc:
        rec["skipped"] = "oserror:" + type(exc).__name__
        return rec
    for ln in rec["lines"][:15]:
        m = SNAP_RE.search(ln)
        if m:
            t = parse_ts(m.group(1))
            if t:
                rec["snapshot_ts"] = t
                rec["snapshot_source"] = "content"
                break
    if rec["snapshot_ts"] is None:
        rec["snapshot_ts"] = rec["mtime_dt"]
        rec["snapshot_source"] = "mtime"
    return rec


def collect_inputs(root: Path, state_dir: Path, rules_dir: Path, include_rule_md: bool = True):
    docs = []
    for fn, role in STATE_FILES:
        docs.append(_read_doc(state_dir / fn, f"state/{fn}", role))
    if rules_dir.is_dir():
        for p in sorted(rules_dir.glob("*.txt")):
            docs.append(_read_doc(p, f"local_rules/{p.name}", "rule_txt"))
        if include_rule_md:
            for p in sorted(rules_dir.glob("*.md")):
                docs.append(_read_doc(p, f"local_rules/{p.name}", "rule_md"))
            ref = rules_dir / "references"
            if ref.is_dir():
                for p in sorted(ref.glob("*.md")):
                    docs.append(_read_doc(p, f"local_rules/references/{p.name}", "rule_md"))
    return docs


# ────────────────────────────────────────────────────────────── 19번: 신선도 분류
def classify_items(docs, now: datetime):
    items = []
    for doc in docs:
        if not doc["exists"]:
            continue
        role = doc["role"]
        snap = doc["snapshot_ts"]
        for idx, raw in enumerate(doc["lines"], 1):
            line = raw.strip()
            if not line:
                continue
            it = {"file": doc["name"], "line": idx, "quote": line[:200]}
            lm = LESSON_RE.match(raw)
            if lm:
                ts = parse_ts(lm.group(1))
                rest = raw.split("]", 1)[1].strip() if "]" in raw else ""
                head = rest.split("|", 1)[0].strip()
                it.update(
                    cls="volatile", ttl_class="volatile_7d", ttl_days=TTL_DAYS["volatile_7d"],
                    timestamp=iso(ts), reason="티켓 사건·교훈 기록(7일 후 낡음)",
                    ticket=head[:120],
                )
            elif SNAP_RE.search(line):
                ts = parse_ts(SNAP_RE.search(line).group(1))
                it.update(
                    cls="volatile", ttl_class="volatile_1d", ttl_days=TTL_DAYS["volatile_1d"],
                    timestamp=iso(ts), reason="생성·스냅샷 기준 시각(1일)",
                )
            elif CARD_RE.match(line):
                ts = parse_ts(CARD_RE.match(line).group(1))
                it.update(
                    cls="permanent", ttl_class="permanent", ttl_days=None,
                    timestamp=iso(ts), reason="조사 지식 카드(영구)",
                )
            elif role in ("rule_txt", "rule_md") and re.match(r"^\s*(\d+\.\s|[-*]\s)", raw):
                it.update(
                    cls="permanent", ttl_class="permanent", ttl_days=None,
                    timestamp=None, reason="원칙·표준·규칙 항목(영구)",
                )
            elif any(w in line for w in STRONG_STATUS_WORDS):
                it.update(
                    cls="volatile", ttl_class="volatile_1d", ttl_days=TTL_DAYS["volatile_1d"],
                    timestamp=iso(snap), reason="상태·할 일 메모(1일)",
                )
            elif role in ("rule_txt", "rule_md"):
                it.update(
                    cls="permanent", ttl_class="permanent", ttl_days=None,
                    timestamp=None, reason="원칙·표준·규칙 문서(영구)",
                )
            elif any(w in line for w in NORMATIVE_WORDS):
                it.update(
                    cls="permanent", ttl_class="permanent", ttl_days=None,
                    timestamp=None, reason="규칙·롤백 문구(영구)",
                )
            elif NUM_UNIT_RE.search(line):
                it.update(
                    cls="volatile", ttl_class="volatile_1d", ttl_days=TTL_DAYS["volatile_1d"],
                    timestamp=iso(snap), reason="스냅샷 수치·목록(1일)",
                )
            else:
                it.update(
                    cls="permanent", ttl_class="permanent", ttl_days=None,
                    timestamp=None, reason="정적 지식·설명(영구)",
                )
            ts = parse_ts(it.get("timestamp")) if it.get("timestamp") else None
            age = round((now - ts).total_seconds() / 3600.0, 2) if ts else None
            it["age_hours"] = age
            it["stale_ttl"] = bool(
                it["ttl_days"] is not None and age is not None and age > it["ttl_days"] * 24
            )
            it["stale_drift"] = False
            it["drift_reasons"] = []
            items.append(it)
    return items


# ────────────────────────────────────────────────────────────── 20번: 충돌 탐지
def detect_env_conflicts(docs):
    groups = {}
    assignments = 0
    excluded = 0
    for doc in docs:
        if not doc["exists"]:
            continue
        for idx, raw in enumerate(doc["lines"], 1):
            for m in ENV_RE.finditer(raw):
                name, val = m.group(1), m.group(2).rstrip(".,;)`")
                if name in ENV_PLACEHOLDERS:
                    excluded += 1
                    continue
                if name in ("DELETE", "RC", "KST"):
                    excluded += 1
                    continue
                groups.setdefault(name, []).append({
                    "value": val, "file": doc["name"], "line": idx, "quote": raw.strip()[:200],
                })
                assignments += 1
    out = []
    for name in sorted(groups):
        vals = groups[name]
        distinct = sorted({v["value"].lower() for v in vals})
        out.append({
            "name": name,
            "distinct_values": distinct,
            "verdict": "CONFLICT" if len(distinct) > 1 else "AGREE",
            "mentions": vals,
        })
    return out, assignments, excluded


def live_metrics(rules_dir: Path, state_dir: Path):
    out = {}
    rd = rules_dir / "조사지도"
    if rd.is_dir():
        try:
            out["research_local_files"] = sum(
                1 for p in rd.rglob("*") if p.is_file() and not p.is_symlink()
            )
        except OSError:
            pass
        idx = rd / "조사지도_INDEX_로컬.md"
        if idx.is_file():
            try:
                b = idx.read_bytes()
                out["research_index_lines"] = len(b.decode("utf-8", "replace").splitlines())
                out["research_index_bytes"] = len(b)
            except OSError:
                pass
    cat = state_dir / "library_catalog_v1.json"
    if cat.is_file():
        try:
            d = json.loads(cat.read_text(encoding="utf-8"))
            e = d.get("entries")
            if isinstance(e, (dict, list)):
                out["library_catalog_total"] = len(e)
        except Exception:
            pass
    return out


METRIC_LABELS = {
    "research_local_files": "로컬 조사지도 파일 수",
    "research_index_lines": "조사지도 INDEX 줄 수",
    "research_index_bytes": "조사지도 INDEX 바이트",
    "big_file_read_threshold_lines": "큰 파일 통째 읽기 기준(줄)",
    "library_catalog_total": "library_catalog 항목 수",
}


def detect_metric_conflicts(docs, live):
    claims = []

    def add(key, doc, idx, raw, val):
        try:
            v = int(str(val).replace(",", ""))
        except ValueError:
            return
        claims.append({
            "key": key, "label": METRIC_LABELS.get(key, key), "value": v,
            "file": doc["name"], "line": idx, "quote": raw.strip()[:200],
        })

    for doc in docs:
        if not doc["exists"]:
            continue
        for idx, raw in enumerate(doc["lines"], 1):
            line = raw
            for m in re.finditer(r"local_rules/조사지도/?[`\s]*([\d,]+)\s*개", line):
                add("research_local_files", doc, idx, raw, m.group(1))
            for m in re.finditer(r"스캔\s*([\d,]+)\s*파일", line):
                add("research_local_files", doc, idx, raw, m.group(1))
            if "조사지도_INDEX_로컬.md" in line or "원본 INDEX" in line:
                for m in re.finditer(r"조사지도_INDEX_로컬\.md`?\s*([\d,]+)\s*줄", line):
                    add("research_index_lines", doc, idx, raw, m.group(1))
                for m in re.finditer(r"원본\s+INDEX\s*([\d,]+)\s*줄", line):
                    add("research_index_lines", doc, idx, raw, m.group(1))
                for m in re.finditer(r"조사지도_INDEX_로컬\.md`?[^\n]{0,24}?([\d,]+)\s*B(?![A-Za-z])", line):
                    add("research_index_bytes", doc, idx, raw, m.group(1))
                for m in re.finditer(r"원본\s+INDEX[^\n]{0,24}?([\d,]+)\s*B(?![A-Za-z])", line):
                    add("research_index_bytes", doc, idx, raw, m.group(1))
            if re.search(r"\d+\s*줄\)?\s*이상", line) and any(
                k in line for k in ("큰 파일", "파일·로그", "파일·설계서", "로그는")
            ):
                m = re.search(r"(\d+)\s*줄\)?\s*이상", line)
                if m:
                    add("big_file_read_threshold_lines", doc, idx, raw, m.group(1))
            if ("library_catalog" in line or "색인" in line or "총 " in line) and "개" in line:
                m = re.search(r"(?:총\s*|\(\s*)([\d,]+)\s*개", line)
                if m:
                    add("library_catalog_total", doc, idx, raw, m.group(1))
    # 그룹핑
    by_key = {}
    for c in claims:
        by_key.setdefault(c["key"], []).append(c)
    groups = []
    for key in sorted(by_key):
        cs = by_key[key]
        distinct = sorted({c["value"] for c in cs})
        live_val = live.get(key)
        if live_val is None:
            live_status = "NO_LIVE"
        elif all(c["value"] == live_val for c in cs):
            live_status = "MATCH"
        else:
            live_status = "DRIFT"
        groups.append({
            "key": key, "label": METRIC_LABELS.get(key, key),
            "distinct_values": distinct,
            "verdict": "CONFLICT" if len(distinct) > 1 else "AGREE",
            "live": live_val, "live_status": live_status,
            "claims": cs,
        })
    return groups


def check_file_claims(docs, root: Path):
    """지도 표의 `active 0 · HH:MM 이후 무수정 · NKB·N줄` 주장을 실물과 대조."""
    findings = []
    for doc in docs:
        if not doc["exists"] or doc["role"] != "state_map":
            continue
        snap_date = (doc["snapshot_ts"] or doc["mtime_dt"]).date()
        for idx, raw in enumerate(doc["lines"], 1):
            s = raw.strip()
            if not (s.startswith("|") and ".py" in s and "KB" in s and "줄" in s):
                continue
            if not ("이후 무수정" in s or re.search(r"active\s+0\s*·?\s*\d{2}:\d{2}", s)):
                continue
            parts = [c.strip() for c in s.strip("|").split("|")]
            if len(parts) < 5 or not parts[0].isdigit():
                continue
            path_rel = parts[1].strip("`").strip()
            if not path_rel.endswith(".py"):
                continue
            wl_cell = parts[2]
            m_kb = re.search(r"([\d.]+)\s*KB", wl_cell)
            m_ln = re.search(r"([\d,]+)\s*줄", wl_cell)
            m_tm = re.search(r"(\d{2}):(\d{2})(?:\s*이후\s*무수정)?", parts[4] if len(parts) > 4 else s)
            if not (m_kb and m_ln and m_tm):
                continue
            claimed_kb = float(m_kb.group(1))
            claimed_lines = int(m_ln.group(1).replace(",", ""))
            hh, mm = int(m_tm.group(1)), int(m_tm.group(2))
            if hh > 23 or mm > 59:
                continue
            claimed_dt = datetime(snap_date.year, snap_date.month, snap_date.day, hh, mm, tzinfo=KST)
            cands = [
                root / "scripts" / path_rel,
                root / path_rel,
                root / "scripts" / "zr_modules" / Path(path_rel).name,
            ]
            tgt = next((p for p in cands if p.is_file() and not p.is_symlink()), None)
            if tgt is None:
                continue
            try:
                st = tgt.stat()
                data = tgt.read_bytes()
                live_lines = len(data.decode("utf-8", "replace").splitlines())
            except OSError:
                continue
            live_kb = st.st_size / 1024.0
            live_dt = datetime.fromtimestamp(st.st_mtime, KST)
            live_min = live_dt.replace(second=0, microsecond=0)
            reasons = []
            if live_min > claimed_dt:
                reasons.append(f"mtime {live_dt.strftime('%H:%M')} > 기준 {hh:02d}:{mm:02d}")
            if abs(live_kb - claimed_kb) > 0.3:
                reasons.append(f"크기 {live_kb:.1f}KB ≠ {claimed_kb:.1f}KB")
            if live_lines != claimed_lines:
                reasons.append(f"줄수 {live_lines} ≠ {claimed_lines}")
            if reasons:
                findings.append({
                    "type": "stale_file_claim",
                    "verdict": "STALE_DRIFT",
                    "file": doc["name"], "line": idx, "quote": s[:200],
                    "claim": f"{path_rel} · {claimed_kb:.1f}KB·{claimed_lines}줄 · {hh:02d}:{mm:02d} 이후 무수정",
                    "live": f"{live_kb:.1f}KB·{live_lines}줄·mtime {live_dt.strftime('%Y-%m-%d %H:%M')}",
                    "drift": reasons,
                    "stale_refs": [{"file": doc["name"], "line": idx}],
                })
    return findings


def check_status_claims(docs, root: Path, state_dir: Path):
    """`미실행`·`진행 중` 이라고 적힌 상태 주장이 실물과 어긋나는지."""
    findings = []
    for doc in docs:
        if not doc["exists"]:
            continue
        for idx, raw in enumerate(doc["lines"], 1):
            line = raw.strip()
            if not line:
                continue
            if "미실행" in line:
                for pat, rel, label in ABSENT_TARGETS:
                    if not pat.search(line):
                        continue
                    tgt = state_dir / Path(rel).name if rel.startswith("state/") else root / rel
                    if tgt.is_file():
                        try:
                            b = tgt.read_bytes()
                            ln = len(b.decode("utf-8", "replace").splitlines())
                            mt = datetime.fromtimestamp(tgt.stat().st_mtime, KST)
                        except OSError:
                            continue
                        findings.append({
                            "type": "stale_status_claim",
                            "verdict": "STALE_DRIFT",
                            "file": doc["name"], "line": idx, "quote": line[:200],
                            "claim": f"{label} 신설(미실행)",
                            "live": f"state/{tgt.name} 이미 존재 · {ln}줄·{len(b)}B·생성 {mt.strftime('%Y-%m-%d %H:%M')}",
                            "drift": ["문서는 미실행이라 하지만 실물 파일이 이미 생성됨"],
                            "stale_refs": [{"file": doc["name"], "line": idx}],
                        })
            if doc["role"] not in ("rule_txt", "rule_md"):
                continue
            if ("진행 중" in line or "진행중" in line) and ".py" in line:
                fm = FLAG_RE.search(line)
                pm = PY_RE.search(line)
                if not (fm and pm):
                    continue
                name = pm.group(1)
                cands = [root / "scripts" / name, root / "scripts" / "zr_modules" / name, root / name]
                tgt = next((p for p in cands if p.is_file() and not p.is_symlink()), None)
                if tgt is None:
                    continue
                try:
                    tlines = tgt.read_bytes().decode("utf-8", "replace").splitlines()
                except OSError:
                    continue
                hits = [i + 1 for i, t in enumerate(tlines) if fm.group(1) in t]
                if hits:
                    findings.append({
                        "type": "stale_status_claim",
                        "verdict": "STALE_DRIFT",
                        "file": doc["name"], "line": idx, "quote": line[:200],
                        "claim": f"{tgt.name} {fm.group(1)} 배선 진행 중",
                        "live": f"{tgt.name} {hits[0]}번째 줄에 {fm.group(1)} 이미 있음(배선 완료)",
                        "drift": ["진행 중이라 적혀 있지만 대상 코드에 이미 배선돼 있음"],
                        "stale_refs": [{"file": doc["name"], "line": idx}],
                    })
    return findings


def check_superseded_rules(docs):
    """A문서가 '옛 X 규칙은 대체됐다'고 했는데 B문서에 X가 필수로 남아 있는 충돌 후보."""
    findings = []
    for doc in docs:
        if not doc["exists"]:
            continue
        for idx, raw in enumerate(doc["lines"], 1):
            for m in SUPERSEDE_RE.finditer(raw):
                phrase = m.group(1).strip()
                toks = phrase.split()
                while toks and toks[0] in MODIFIER_WORDS:
                    toks.pop(0)
                if not toks:
                    continue
                core = " ".join(toks[-2:]) if len(toks) >= 2 else toks[0]
                if len(core) < 2:
                    continue
                for other in docs:
                    if not other["exists"] or other["name"] == doc["name"]:
                        continue
                    for oi, oraw in enumerate(other["lines"], 1):
                        if core not in oraw:
                            continue
                        if "대체" in oraw or "폐기" in oraw:
                            continue
                        if not any(w in oraw for w in ("필수", "반드시", "표준", "의무", "금지")):
                            continue
                        findings.append({
                            "type": "superseded_rule_conflict",
                            "verdict": "CONFLICT",
                            "file": doc["name"], "line": idx, "quote": raw.strip()[:200],
                            "other_file": other["name"], "other_line": oi,
                            "other_quote": oraw.strip()[:200],
                            "phrase": core,
                            "claim": f"{doc['name']}는 '{core}' 규칙이 대체됐다고 명시",
                            "live": f"{other['name']}에는 '{core}'가 아직 필수 규칙으로 남아 있음",
                            "drift": ["옛 규칙이 다른 문서에 그대로 필수로 남아 있음(정본 대조 필요)"],
                            "stale_refs": [{"file": other["name"], "line": oi}],
                        })
    # 같은 쌍 중복 제거
    seen = set()
    out = []
    for f in findings:
        k = (f["file"], f["other_file"], f["phrase"])
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out


def _looks_like_path(tok: str) -> bool:
    if any(ch in tok for ch in "<>*?[]{}…"):
        return False
    if " " in tok or "\t" in tok:
        return False
    if tok.startswith(("http://", "https://", "www.")):
        return False
    if tok.startswith("-") or "=" in tok:
        return False
    if tok.startswith(("~/", "/home/", "/workspace/", "state/", "tools/", "scripts/",
                       "local_rules/", "조사지도/", "./", "../")):
        return True
    return False


def check_paths(docs, root: Path, state_dir: Path, rules_dir: Path):
    home = root.parent if root.name == ".hermes" else Path.home()
    verified = 0
    unverifiable = 0
    relative_unverified = 0
    skipped = 0
    dangling = []
    seen = set()
    for doc in docs:
        if not doc["exists"]:
            continue
        doc_dir = Path(doc["path"]).parent
        for idx, raw in enumerate(doc["lines"], 1):
            for m in BACKTICK_RE.finditer(raw):
                tok = m.group(1).strip()
                if not _looks_like_path(tok):
                    continue
                if re.search(r"(YYYY|MM|DD|XXXX)", tok):
                    skipped += 1
                    continue
                if tok.startswith("/workspace/") or tok.startswith("/mnt/"):
                    unverifiable += 1
                    continue
                rel = None
                base = None
                if tok.startswith("~/.hermes/"):
                    base, rel = root, tok[len("~/.hermes/"):]
                elif tok.startswith("~/"):
                    base, rel = home, tok[2:]
                elif tok.startswith(str(root) + "/"):
                    base, rel = root, tok[len(str(root)) + 1:]
                elif tok.startswith(str(home) + "/.hermes/"):
                    base, rel = root, tok[len(str(home)) + len("/.hermes/"):]
                elif tok.startswith("state/"):
                    base, rel = state_dir, tok[len("state/"):]
                elif tok.startswith("tools/"):
                    base, rel = root / "tools", tok[len("tools/"):]
                elif tok.startswith("scripts/"):
                    base, rel = root / "scripts", tok[len("scripts/"):]
                elif tok.startswith("local_rules/"):
                    base, rel = rules_dir, tok[len("local_rules/"):]
                elif tok.startswith("조사지도/"):
                    base, rel = rules_dir / "조사지도", tok[len("조사지도/"):]
                elif tok.startswith("./") or tok.startswith("../"):
                    base, rel = None, tok
                else:
                    skipped += 1
                    continue
                if base is not None:
                    cands = [base / rel.rstrip("/")]
                else:
                    r = rel.rstrip("/")
                    if r.startswith("./"):
                        r = r[2:]
                    cands = [state_dir / r, rules_dir / r, rules_dir / "조사지도" / r, doc_dir / r]
                if any(p.exists() for p in cands):
                    verified += 1
                    continue
                if tok.startswith("../"):
                    # 상위 폴더(예: NAS 공유/증거) 기준 상대경로 — 로컬 미러엔 없을 수 있음
                    relative_unverified += 1
                    continue
                key = (doc["name"], idx, tok)
                if key in seen:
                    continue
                seen.add(key)
                dangling.append({
                    "type": "dangling_path",
                    "verdict": "CONFLICT_CANDIDATE",
                    "file": doc["name"], "line": idx, "quote": raw.strip()[:200],
                    "path": tok,
                    "claim": f"`{tok}` 경로를 가리킴",
                    "live": "실물 없음(확인한 경로: " + ", ".join(str(c) for c in cands[:2]) + ")",
                })
    return dangling, verified, unverifiable, relative_unverified, skipped


# ────────────────────────────────────────────────────────────── 스캔 본체
def run_scan(root, state_dir=None, rules_dir=None, now=None, include_rule_md=True):
    root = Path(root).expanduser().resolve()
    state_dir = Path(state_dir).expanduser().resolve() if state_dir else root / "state"
    rules_dir = Path(rules_dir).expanduser().resolve() if rules_dir else root / "local_rules"
    if now is None:
        now = datetime.now(KST)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    else:
        now = now.astimezone(KST)

    docs = collect_inputs(root, state_dir, rules_dir, include_rule_md=include_rule_md)
    items = classify_items(docs, now)
    item_idx = {(it["file"], it["line"]): it for it in items}

    env_groups, env_assignments, env_excluded = detect_env_conflicts(docs)
    live = live_metrics(rules_dir, state_dir)
    metric_groups = detect_metric_conflicts(docs, live)

    candidates = []

    # 20-a 환경변수 반대 값
    for g in env_groups:
        if g["verdict"] == "CONFLICT":
            candidates.append({
                "type": "env_value_conflict",
                "verdict": "CONFLICT",
                "env": g["name"],
                "values": g["distinct_values"],
                "claim": f"{g['name']} 값이 문서마다 다름: " + " vs ".join(g["distinct_values"]),
                "live": "정본 대조 필요(같은 환경변수에 반대 값)",
                "mentions": g["mentions"],
            })

    # 20-b 숫자 지표 반대 값 + 실물 drift
    for g in metric_groups:
        if g["verdict"] == "CONFLICT":
            candidates.append({
                "type": "metric_value_conflict",
                "verdict": "CONFLICT",
                "metric": g["key"], "label": g["label"],
                "values": g["distinct_values"], "live": g["live"], "live_status": g["live_status"],
                "claim": f"{g['label']} 값이 문서마다 다름: " + " vs ".join(str(v) for v in g["distinct_values"]),
                "live_detail": f"실물 {g['live']}" if g["live"] is not None else "실물 대조 대상 아님(규칙 기준)",
                "claims": g["claims"],
            })
        if g["live"] is not None and g["live_status"] == "DRIFT":
            for c in g["claims"]:
                if c["value"] != g["live"]:
                    candidates.append({
                        "type": "stale_number_claim",
                        "verdict": "STALE_DRIFT",
                        "metric": g["key"], "label": g["label"],
                        "file": c["file"], "line": c["line"], "quote": c["quote"],
                        "claim": f"{g['label']} {c['value']}",
                        "live": f"실물 {g['live']}",
                        "drift": [f"{c['value']} ≠ 실물 {g['live']}"],
                        "stale_refs": [{"file": c["file"], "line": c["line"]}],
                    })

    # 20-c 표의 '이후 무수정·크기·줄수' 주장 vs 실물
    candidates.extend(check_file_claims(docs, root))
    # 20-d '미실행·진행 중' 상태 주장 vs 실물
    candidates.extend(check_status_claims(docs, root, state_dir))
    # 20-e 대체된 옛 규칙이 다른 문서에 남음
    candidates.extend(check_superseded_rules(docs))
    # 20-f 경로 실물 확인
    dangling, paths_verified, paths_unverifiable, paths_relative_unverified, paths_skipped = check_paths(
        docs, root, state_dir, rules_dir
    )
    candidates.extend(dangling)

    # drift 표시를 신선도 항목에 반영
    for c in candidates:
        for ref in c.get("stale_refs", []) or []:
            it = item_idx.get((ref["file"], ref["line"]))
            if not it:
                continue
            it["stale_drift"] = True
            reason = c["type"]
            if reason not in it["drift_reasons"]:
                it["drift_reasons"].append(reason)

    # 신선도 집계
    by_file = {}
    summary = {
        "items": len(items), "permanent": 0, "volatile_1d": 0, "volatile_7d": 0,
        "fresh": 0, "stale_total": 0, "stale_ttl": 0, "stale_drift": 0,
    }
    for it in items:
        s = by_file.setdefault(it["file"], {
            "items": 0, "permanent": 0, "volatile_1d": 0, "volatile_7d": 0,
            "stale_ttl": 0, "stale_drift": 0,
        })
        s["items"] += 1
        s[it["ttl_class"]] += 1
        summary[it["ttl_class"]] += 1
        if it["stale_ttl"]:
            s["stale_ttl"] += 1
            summary["stale_ttl"] += 1
        if it["stale_drift"]:
            s["stale_drift"] += 1
            summary["stale_drift"] += 1
        if it["stale_ttl"] or it["stale_drift"]:
            summary["stale_total"] += 1
        else:
            summary["fresh"] += 1
    stale_items = [
        {
            "file": it["file"], "line": it["line"], "cls": it["cls"], "ttl_class": it["ttl_class"],
            "ttl_days": it["ttl_days"], "timestamp": it.get("timestamp"), "age_hours": it.get("age_hours"),
            "stale_ttl": it["stale_ttl"], "stale_drift": it["stale_drift"],
            "drift_reasons": it["drift_reasons"], "reason": it["reason"], "quote": it["quote"],
        }
        for it in items if it["stale_ttl"] or it["stale_drift"]
    ]

    # 충돌 집계
    by_type = {}
    for c in candidates:
        by_type[c["type"]] = by_type.get(c["type"], 0) + 1
    conflict_only = [c for c in candidates if c.get("verdict") == "CONFLICT"]
    drift_only = [c for c in candidates if c.get("verdict") == "STALE_DRIFT"]
    other_candidates = [c for c in candidates if c.get("verdict") == "CONFLICT_CANDIDATE"]
    conflict_summary = {
        "total_candidates": len(candidates),
        "conflicts": len(conflict_only),
        "stale_drifts": len(drift_only),
        "conflict_candidates": len(other_candidates),
        "by_type": by_type,
        "env_assignments": env_assignments,
        "env_names": len(env_groups),
        "env_conflicts": sum(1 for g in env_groups if g["verdict"] == "CONFLICT"),
        "env_agree_groups": sum(1 for g in env_groups if g["verdict"] == "AGREE"),
        "env_excluded_placeholders": env_excluded,
        "metric_groups": len(metric_groups),
        "metric_conflicts": sum(1 for g in metric_groups if g["verdict"] == "CONFLICT"),
        "metric_agree_groups": sum(1 for g in metric_groups if g["verdict"] == "AGREE"),
        "paths_verified": paths_verified,
        "paths_unverifiable_external": paths_unverifiable,
        "paths_relative_unverified": paths_relative_unverified,
        "paths_skipped_nonpath_or_placeholder": paths_skipped,
    }

    inputs = [
        {
            "name": d["name"], "role": d["role"], "path": d["path"], "exists": d["exists"],
            "skipped": d["skipped"], "bytes": d["bytes"], "lines": len(d["lines"]),
            "sha256": d["sha256"], "mtime": d["mtime"],
            "snapshot_ts": iso(d["snapshot_ts"]) if d["exists"] else None,
            "snapshot_source": d["snapshot_source"],
        }
        for d in docs
    ]

    seen = sum(1 for d in docs if d["exists"])
    hits = summary["stale_total"] + conflict_summary["total_candidates"]
    errors = [] if seen else ["NOT_SEEN:no_input_docs"]
    status = "NOT_SEEN" if not seen else ("HITS" if hits else "OK")
    report = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "mode": "READ_ONLY",
        "ok": status == "OK",
        "status": status,
        "hits": hits,
        "seen": seen,
        "errors": errors,
        "generated_at": iso(now),
        "rollback_env": f"{ROLLBACK_ENV}=0",
        "delete_count": 0,
        "write_count": 0,
        "root": str(root),
        "state_dir": str(state_dir),
        "rules_dir": str(rules_dir),
        "inputs": inputs,
        "freshness": {
            "policy": {
                "permanent": "갱신 불필요(원칙·표준·규칙·조사 지식 카드)",
                "volatile_1d_seconds": TTL_DAYS["volatile_1d"] * 86400,
                "volatile_7d_seconds": TTL_DAYS["volatile_7d"] * 86400,
            },
            "summary": summary,
            "by_file": by_file,
            "stale_items": stale_items,
            "items": items,
        },
        "conflicts": {
            "summary": conflict_summary,
            "env_groups": env_groups,
            "metric_groups": metric_groups,
            "candidates": candidates,
        },
    }
    return report


# ────────────────────────────────────────────────────────────── 자체시험
def _write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def run_selftest():
    checks = 0
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=KST)
    with tempfile.TemporaryDirectory(prefix="fc_selftest_") as td:
        root = Path(td) / ".hermes"
        st = root / "state"
        rules = root / "local_rules"
        rd = rules / "조사지도"
        _write(st / "research_map_slim_toc.md", "\n".join([
            "# 조사지도 얇은 목차",
            "> 스캔 10파일 · 생성 2026-12-28 11:46 · 롤백 `TEST_SLIM_V1=0`",
            "- 2026-12-27 · `card.md` — 카드",
            "- 롤백: `TEST_SLIM_V1=0` → rc=0",
        ]))
        _write(st / "library_map_5shelves.md", "\n".join([
            "# 도서관 지도",
            "> 스냅샷 2026-12-28 10:00:00 KST",
            "- **연결 포인터**: 로컬 `~/.hermes/local_rules/조사지도/` 9개",
            "- **TODO-01-P1**: ~100줄 목차 뷰 신설(미실행)",
            "| 1 | `zr_modules/tool_a.py` | 0.1KB · 31줄 | 검수대 | active 0 · 04:00 이후 무수정 | 분리 |",
            "| 2 | `zr_modules/tool_b.py` | 0.0KB · 20줄 | 검수대 | active 0 · 05:00 이후 무수정 | 분리 |",
            "`state/nope_missing.json` 를 본다",
        ]))
        _write(st / "lessons_work_core.md", "\n".join([
            "- [2026-12-27 10:00] T-1 | CANDIDATE_DONE",
            "- [2026-12-10 10:00] T-OLD | BLOCKED_VERIFY",
        ]))
        _write(rules / "a_rules.txt", "\n".join([
            "1) 원칙: 롤백 `BOARD_OPT_V1=0`",
            "(작업코어 tool_a.py TEST_WASTE_V1 배선 진행 중)",
        ]))
        _write(rules / "b_rules.md", "\n".join([
            "1. 표준: `BOARD_OPT_V1=1` 켬",
            "- 150줄 이상 파일·로그는 cat 금지",
            "- 과거 동시 발송 규칙은 현행 원칙으로 대체하며 중복 금지",
        ]))
        _write(rules / "c_rules.md", "\n".join([
            "1. 큰 파일 200줄 이상 읽지 않는다",
            "- 진행중 티켓은 ① 기록 + ② 알림 + ③ 동시 발송을 필수 표준으로 한다",
        ]))
        # 조사지도: 파일 10개 (INDEX 포함)
        idx_lines = ["a", "b", "c"]
        _write(rd / "조사지도_INDEX_로컬.md", "\n".join(idx_lines))
        for i in range(9):
            _write(rd / f"c{i}.md", "x")
        # 도구: tool_a 는 기준 시각 뒤 수정됨, TEST_WASTE_V1 이미 배선
        _write(root / "scripts" / "zr_modules" / "tool_a.py", "TEST_WASTE_V1 = 1\n" + "x\n" * 30)
        _write(root / "scripts" / "zr_modules" / "tool_b.py", "y\n" * 20)
        os.utime(root / "scripts" / "zr_modules" / "tool_a.py",
                 (datetime(2026, 12, 28, 11, 30, tzinfo=KST).timestamp(),) * 2)
        os.utime(root / "scripts" / "zr_modules" / "tool_b.py",
                 (datetime(2026, 12, 28, 3, 0, tzinfo=KST).timestamp(),) * 2)

        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in st.glob("*.md")}
        rep = run_scan(root, now=now)
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in st.glob("*.md")}
        assert before == after, "read-only violated"
        checks += 1

        fs = rep["freshness"]["summary"]
        assert fs["permanent"] > 0 and fs["volatile_1d"] > 0 and fs["volatile_7d"] > 0, fs
        checks += 1
        items = rep["freshness"]["items"]
        rule_item = next(i for i in items if i["file"].endswith("a_rules.txt") and "원칙" in i["quote"])
        assert rule_item["ttl_class"] == "permanent", rule_item
        checks += 1
        snap_item = next(i for i in items if "생성 2026-12-28" in i["quote"])
        assert snap_item["ttl_class"] == "volatile_1d", snap_item
        checks += 1
        lesson_old = next(i for i in items if "T-OLD" in i["quote"])
        assert lesson_old["ttl_class"] == "volatile_7d" and lesson_old["stale_ttl"], lesson_old
        checks += 1
        card = next(i for i in items if "card.md" in i["quote"])
        assert card["ttl_class"] == "permanent", card
        checks += 1

        cs = rep["conflicts"]
        env_conf = [c for c in cs["candidates"] if c["type"] == "env_value_conflict"]
        assert len(env_conf) == 1 and env_conf[0]["env"] == "BOARD_OPT_V1", env_conf
        checks += 1
        metric_conf = [c for c in cs["candidates"] if c["type"] == "metric_value_conflict"
                       and c["metric"] == "research_local_files"]
        assert len(metric_conf) == 1 and sorted(metric_conf[0]["values"]) == [9, 10], metric_conf
        checks += 1
        big_conf = [c for c in cs["candidates"] if c["type"] == "metric_value_conflict"
                    and c["metric"] == "big_file_read_threshold_lines"]
        assert len(big_conf) == 1 and sorted(big_conf[0]["values"]) == [150, 200], big_conf
        checks += 1
        st_num = [c for c in cs["candidates"] if c["type"] == "stale_number_claim"
                  and c["metric"] == "research_local_files"]
        assert len(st_num) == 1 and st_num[0]["claim"].endswith("9"), st_num
        checks += 1
        file_claim = [c for c in cs["candidates"] if c["type"] == "stale_file_claim"]
        assert len(file_claim) == 1 and "tool_a.py" in file_claim[0]["claim"], file_claim
        checks += 1
        status_claims = [c for c in cs["candidates"] if c["type"] == "stale_status_claim"]
        assert len(status_claims) == 2, status_claims
        checks += 1
        sup = [c for c in cs["candidates"] if c["type"] == "superseded_rule_conflict"]
        assert len(sup) == 1 and sup[0]["phrase"] == "동시 발송", sup
        checks += 1
        dang = [c for c in cs["candidates"] if c["type"] == "dangling_path"]
        assert any("nope_missing.json" in c["path"] for c in dang), dang
        checks += 1
        assert rep["conflicts"]["summary"]["paths_verified"] > 0, cs["summary"]
        checks += 1

        # 롤백
        old_env = os.environ.get(ROLLBACK_ENV)
        os.environ[ROLLBACK_ENV] = "0"
        try:
            import io
            import contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(root)])
            out = json.loads(buf.getvalue())
            assert rc == 0 and out.get("disabled") is True and out.get("env") == "FRESHNESS_CONFLICT_V1=0"
            checks += 1
        finally:
            if old_env is None:
                os.environ.pop(ROLLBACK_ENV, None)
            else:
                os.environ[ROLLBACK_ENV] = old_env

        # 정상(충돌 없는) 픽스처
        with tempfile.TemporaryDirectory(prefix="fc_clean_") as td2:
            r2 = Path(td2) / ".hermes"
            _write(r2 / "state" / "research_map_slim_toc.md", "# 목차\n> 생성 2026-12-28 11:00\n")
            _write(r2 / "state" / "library_map_5shelves.md", "# 지도\n> 스냅샷 2026-12-28 10:00\n- 규칙: delete=0\n")
            _write(r2 / "state" / "lessons_work_core.md", "- [2026-12-27 10:00] T-1 | CANDIDATE_DONE\n")
            _write(r2 / "local_rules" / "r.txt", "1) 원칙: `SAME_V1=0`\n")
            clean = run_scan(r2, now=now)
            assert clean["conflicts"]["summary"]["total_candidates"] == 0, clean["conflicts"]["summary"]
            assert clean["freshness"]["summary"]["stale_total"] == 0, clean["freshness"]["summary"]
            checks += 1

    print(json.dumps({"selftest": "PASS", "count": checks, "tool_version": TOOL_VERSION}, ensure_ascii=False))
    return 0


# ────────────────────────────────────────────────────────────── CLI
def _write_out(path: Path, text: str):
    path = Path(path).expanduser()
    if path.is_symlink():
        raise SystemExit("refuse_output_symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".fc_scan_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="정보 신선도 지도 + 지식 충돌 탐지기 (0원 · 읽기 전용 · 순수 stdlib)"
    )
    ap.add_argument("--root", default=str(Path.home() / ".hermes"), help="기본 ~/.hermes")
    ap.add_argument("--state-dir", default=None)
    ap.add_argument("--rules-dir", default=None)
    ap.add_argument("--now", default=None, help="기준 시각(YYYY-MM-DD[ HH:MM[:SS]]) 고정")
    ap.add_argument("--out", default=None, help="이 경로 1개에만 JSON 저장(생략 시 stdout만)")
    ap.add_argument("--no-rule-md", action="store_true", help="local_rules 는 *.txt 만 스캔")
    ap.add_argument("--quiet", action="store_true", help="핵심 숫자만 한 줄 JSON")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if os.environ.get(ROLLBACK_ENV, "1") == "0":
        print(json.dumps({
            "ok": True, "disabled": True, "env": f"{ROLLBACK_ENV}=0",
            "tool_version": TOOL_VERSION, "written": False, "rc": 0,
        }, ensure_ascii=False))
        return 0

    if args.selftest:
        return run_selftest()

    now = parse_ts(args.now) if args.now else datetime.now(KST)
    if now is None:
        print(json.dumps({"ok": False, "error": "bad_now"}, ensure_ascii=False))
        return 1
    report = run_scan(
        args.root, state_dir=args.state_dir, rules_dir=args.rules_dir,
        now=now, include_rule_md=not args.no_rule_md,
    )
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        _write_out(Path(args.out), text + "\n")
    honest = os.environ.get("FRESHNESS_HONEST_V1", "1").strip() != "0"
    rc = 0
    if honest:
        rc = 2 if report["status"] == "NOT_SEEN" else (1 if report["hits"] else 0)
    if args.quiet:
        fs = report["freshness"]["summary"]
        cs = report["conflicts"]["summary"]
        print(json.dumps({
            "ok": report["ok"] if honest else True,
            "status": report["status"], "hits": report["hits"],
            "seen": report["seen"], "errors": report["errors"],
            "freshness": fs, "conflicts": cs,
            "out": args.out, "exit": rc,
        }, ensure_ascii=False))
    else:
        print(text)
    return rc


if __name__ == "__main__":
    sys.exit(main())
