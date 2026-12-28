#!/usr/bin/env python3
"""reading_library_core.py — 독서앱·투자서재 핵심 검증 팩 (261227-P1-READING-APP-LIBRARY-CORE)

왜: 투자서재(99장·교재 카탈로그 30강·심화팩)와 독서리포트(서가 40권)는 이미 데이터가
    있지만, ① 인용 문단이 원문 어디에서 왔는지(해시) ② 같은 원천을 여러 자료가
    재인용한 것을 독립 출처로 부풀리는지 ③ 정정 전/후 주장의 유효기간
    ④ 원·백만원·%·bp 단위 혼동 ⑤ 사용권(SPDX)·재배포 가능 여부
    ⑥ 자신감 vs 실제 정답률, 첫 독립 회상 vs 힌트 후 정답률
    ⑦ 출처·입력·수식으로 재현 가능한 지식 검증 패킷
    을 자동으로 확인하는 곳이 없었다. 이 모듈은 표준 라이브러리만으로 그 7가지를
    검증한다. 외부 패키지 설치 0 · 읽기 전용(파일 쓰기는 --out 을 준 명시 경로만) ·
    네트워크 없음 · 삭제 없음.

항목 매핑 (독서앱·투자서재 100선 중 이번 팩):
  81·82  저자·판본·페이지 식별자 + 인용 문단 원문 SHA-256 해시 연결
  83     같은 원천 재인용의 독립 출처 중복 계산 차단
  84     정정된 자료·이전 주장의 유효기간(valid_from/valid_until/superseded_by)
  87     원 · 백만원 · % · %p · bp 단위 혼동 검출(정규식 + Decimal 환산)
  90     SPDX 사용권 식·재배포 가능 여부 배지 스키마
  95·96  자신감 vs 실제 정답률 일치도(ECE·Brier) · 첫 독립 회상 vs 힌트 후 정답률
  100    출처·입력·수식 기준 지식 검증 패킷 스키마 + 샘플 재현 검증

사용:
  reading_library_core.py --selftest [--json]
  reading_library_core.py --audit-library [--dashboard DIR] [--reports DIR] [--out FILE]
  reading_library_core.py --verify-packet FILE.json [--source-text FILE] [--json]
  reading_library_core.py --emit-sample {ch01,deep_q01,both} [--out DIR]

롤백: 파일을 지우지 않고 env READING_LIBRARY_CORE=0 이면 호출자가 이 모듈을 건너뛴다.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import operator
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

VERSION = "1.0.0"
ALGO = "sha256-nfc-ws1-v1"
KST = timezone(timedelta(hours=9))
SCHEMA_PACKET = "knowledge_verification_packet.v1"

# N100 실데이터 기본 위치 (읽기 전용)
DEFAULT_DASHBOARD = os.path.expanduser("~/.hermes/services/runtime/dashboard")
# 261228 슬롯4: NAS 개편으로 03_소설 → 03_소설과 만화 이동 — 실물 ls 로 확인한 실경로로 정정
DEFAULT_REPORTS = "/mnt/nas_10tb/hermes/03_소설과 만화/독서리포트"

LIBRARY_CHAPTERS_REL = "static/invest_library_chapters.json"
CATALOG_REL = "invest-textbook/INVEST_TEXTBOOK_LIBRARY_CATALOG_V2.json"
DEEP_PACK_REL = "invest_textbook_v2/invest_textbook_deep_pack_v1.json"
SHELF_INDEX_REL = "static/invest_shelf_index.json"

# ─────────────────────────────────────────────────────────────────────────────
# 8대 구역 도서관 색인 연동 · 폴더 참조 정합 (261228-P10-LIB-EXTRA5-SLOT3 · 구조개선-33)
#   · 8대 구역 색인은 library_8zone_tagger.ZONES(8구역→5서가)가 정본이다(읽기 전용 import).
#   · 색인 파일은 ~/.hermes/state/library_catalog_v*.json 중 가장 높은 버전(실측 v2.1 · 711개).
#   · 폴더 참조는 실존 폴더인지 전수 확인하고, NAS 개편(03_소설→03_소설과 만화)처럼
#     이름이 바뀐 폴더는 FOLDER_ALIASES 로 실경로에 정합한다(원본 파일 무수정).
#   · 읽기 전용(파일 쓰기 0) · 네트워크 0 · 롤백(1초): READING_LIBRARY_ZONE_LINK_V1=0.
# ─────────────────────────────────────────────────────────────────────────────
ZONE_LINK_FLAG = "READING_LIBRARY_ZONE_LINK_V1"
ZONE_CATALOG_PREFIX = "library_catalog_v"
ZONE_SHELVES = ("01_research", "02_code", "03_counterexample", "04_dependency", "05_performance")
ZONE_NAMES = ("inspection", "ops", "app", "data", "comms", "work", "tools", "router")
FOLDER_ALIASES = {
    "/mnt/nas_10tb/hermes/03_소설": "/mnt/nas_10tb/hermes/03_소설과 만화",
}


# ─────────────────────────────────────────────────────────────────────────────
# 공통 유틸
# ─────────────────────────────────────────────────────────────────────────────
_WS_RE = re.compile(r"\s+")


def now_kst() -> datetime:
    return datetime.now(KST)


def iso(dt) -> str | None:
    """datetime/문자열 → 'YYYY-MM-DDTHH:MM:SS+09:00' (초 단위)."""
    d = parse_ts(dt)
    if d is None:
        return None
    return d.astimezone(KST).replace(microsecond=0).isoformat()


def parse_ts(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=KST)
    s = str(value).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y.%m.%d %H:%M", "%Y-%m-%d"):
            try:
                d = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
        else:
            raise ValueError(f"시각 형식을 읽을 수 없음: {value!r}")
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d


def _load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _short(text, n=64):
    t = str(text)
    return t if len(t) <= n else t[: n - 1] + "…"


# ─────────────────────────────────────────────────────────────────────────────
# 81·82 — 인용 식별자 + 원문 SHA-256 해시 연결
# ─────────────────────────────────────────────────────────────────────────────
def normalize_quote(text) -> str:
    """인용 비교용 정규화: NFC, NBSP/ZWSP 제거, 연속 공백 1칸, 양끝 제거.
    글자·문장부호는 바꾸지 않는다(해시가 원문에 붙어 있도록)."""
    if text is None:
        return ""
    t = unicodedata.normalize("NFC", str(text))
    t = t.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    return _WS_RE.sub(" ", t).strip()


def quote_sha256(text) -> str:
    """인용 문단 원문의 SHA-256 (정규화 규칙 ALGO 고정)."""
    return hashlib.sha256(normalize_quote(text).encode("utf-8")).hexdigest()


def make_work_ref(author, title=None, *, edition=None, publisher=None, year=None, isbn=None) -> dict:
    """저자·판본 식별자. 판본(edition)이 없으면 출판사+연도+ISBN 으로 만든다.
    최소한 저자와 판본 근거(edition 또는 publisher/year/isbn 중 하나)가 있어야 한다."""
    author_n = normalize_quote(author)
    title_n = normalize_quote(title)
    if not author_n:
        raise ValueError("author 없이는 저작 식별자를 만들 수 없음")
    isbn_n = re.sub(r"[^0-9Xx]", "", str(isbn or "")).upper() or None
    ed = normalize_quote(edition)
    if not ed:
        parts = []
        if publisher:
            parts.append(normalize_quote(publisher))
        if year:
            parts.append(str(year).strip())
        if isbn_n:
            parts.append("ISBN:" + isbn_n)
        ed = "|".join(parts)
    if not ed:
        raise ValueError("판본 근거(edition 또는 publisher/year/isbn)가 필요함")
    canonical = f"{author_n}|{title_n}|{ed}"
    return {
        "author": author_n,
        "title": title_n,
        "edition": ed,
        "publisher": normalize_quote(publisher) or None,
        "year": (str(year).strip() if year not in (None, "") else None),
        "isbn": isbn_n,
        "work_key": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24],
    }


def _locator_value(v):
    if v is None or v == "":
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d{1,5}", s):
        return int(s)
    return s


def make_citation(work: dict, *, quote: str, page=None, chapter=None, paragraph=None, source_ref=None) -> dict:
    """저작 식별자 + 위치(페이지/장/문단) + 인용 문단을 묶어 citation_id 를 만든다.
    citation_id 는 (work_key, 위치, quote_sha256) 의 해시라 문단이 바뀌면 달라진다."""
    if not isinstance(work, dict) or not work.get("work_key"):
        raise ValueError("work 는 make_work_ref() 결과여야 함")
    loc = {"page": _locator_value(page), "chapter": _locator_value(chapter) if chapter is not None else None,
           "paragraph": _locator_value(paragraph) if paragraph is not None else None}
    if all(v is None for v in loc.values()):
        raise ValueError("위치(page/chapter/paragraph) 중 하나는 필요함")
    q_norm = normalize_quote(quote)
    if not q_norm:
        raise ValueError("quote 가 비어 있음")
    qs = quote_sha256(q_norm)
    cid_src = json.dumps({"work_key": work["work_key"], "loc": loc, "quote_sha256": qs},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "citation_id": "cit_" + hashlib.sha256(cid_src.encode("utf-8")).hexdigest()[:20],
        "work": work,
        "locator": loc,
        "quote": q_norm,
        "quote_sha256": qs,
        "quote_chars": len(q_norm),
        "algo": ALGO,
        "source_ref": source_ref,
    }


def _recompute_citation_id(citation: dict) -> str | None:
    wk = (citation.get("work") or {}).get("work_key")
    loc = citation.get("locator")
    qs = citation.get("quote_sha256")
    if not wk or loc is None or not qs:
        return None
    cid_src = json.dumps({"work_key": wk, "loc": loc, "quote_sha256": qs},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "cit_" + hashlib.sha256(cid_src.encode("utf-8")).hexdigest()[:20]


def verify_citation(citation: dict, source_text: str | None = None) -> dict:
    """인용의 원문 해시·식별자를 다시 계산해 대조한다. source_text 를 주면
    정규화된 원문 안에 그 문단이 실제로 있는지(위치 포함)도 확인한다."""
    q = citation.get("quote")
    checks = {"quote_hash": bool(q) and quote_sha256(q) == citation.get("quote_sha256"),
              "citation_id": _recompute_citation_id(citation) == citation.get("citation_id")}
    loc_index = None
    if source_text is not None:
        hay = normalize_quote(source_text)
        needle = normalize_quote(q)
        loc_index = hay.find(needle) if needle else -1
        checks["found_in_source"] = loc_index >= 0
    return {"ok": all(checks.values()), "citation_id": citation.get("citation_id"),
            "checks": checks, "locator_index": loc_index}


# ─────────────────────────────────────────────────────────────────────────────
# 83 — 같은 원천 재인용의 독립 출처 중복 계산 차단
# ─────────────────────────────────────────────────────────────────────────────
# 공개 저자·채널·자료 묶음 이름(실명·가족 정보 없음). 같은 이름의 다른 편/장은
# '같은 원천'으로 본다 — 독립 출처는 같은 화자의 여러 자료를 1개로 센다.
KNOWN_WORKS = (
    "지텐", "차분남", "라오어", "월부", "코봉", "자산제곱",
    "실전 거시경제", "투자 지식팩", "거시지표 실전", "한국 부자보고서",
)
_LOC_RE = re.compile(r"(?:Ch\.?\s*\d+|\d+\s*(?:장|회|강))", re.I)
_SEG_SPLIT_RE = re.compile(r"\s*·\s*|\s*;\s*|\s*&\s*")


def _work_of_segment(seg: str):
    s = normalize_quote(seg)
    if not s:
        return None, ""
    m = _LOC_RE.search(s)
    loc = m.group(0).strip() if m else ""
    for w in KNOWN_WORKS:
        if s.startswith(w):
            return w, loc
    return None, loc


def parse_source_refs(source: str) -> list[dict]:
    """'지텐 Ch.05 · 차분남 Ch.10' 같은 자유 텍스트 출처를 원천 단위로 쪼갠다.
    · 첫 조각의 저자/채널은 반드시 원천으로 센다.
    · 뒤 조각은 KNOWN_WORKS 로 시작할 때만 별도 원천(예: '라오어 · 지텐 통합 주의보').
    · 어느 조각도 KNOWN_WORKS 가 아니면 첫 조각 전체를 원천 이름으로 쓴다."""
    if not source:
        return []
    s = normalize_quote(source)
    segs = [x.strip() for x in _SEG_SPLIT_RE.split(s) if x.strip()]
    refs = []
    for i, seg in enumerate(segs):
        work, loc = _work_of_segment(seg)
        if work:
            refs.append({"raw": seg, "work": work, "locator": loc})
        elif i == 0:
            head = _LOC_RE.split(seg)[0].strip() or seg
            refs.append({"raw": seg, "work": _short(head, 40), "locator": loc})
    # 같은 조각 안 중복 원천 정리
    seen, out = set(), []
    for r in refs:
        if r["work"] not in seen:
            seen.add(r["work"])
            out.append(r)
    return out


def independent_source_count(sources) -> dict:
    """출처 문자열 목록에서 '독립 원천' 수를 센다. 재인용(같은 원천)은 1개로 합산."""
    refs = []
    for s in sources or []:
        refs.extend(parse_source_refs(s))
    counts: dict[str, int] = {}
    for r in refs:
        counts[r["work"]] = counts.get(r["work"], 0) + 1
    return {
        "total_refs": len(refs),
        "independent": len(counts),
        "duplicate_refs": len(refs) - len(counts),
        "works": sorted(counts, key=lambda k: (-counts[k], k)),
        "by_work": counts,
    }


def dedupe_claims(claims) -> dict:
    """여러 자료(claim)가 같은 원천을 인용했을 때, 독립 확인 횟수를 부풀리지 않는다.
    claims: [{'claim_id': str, 'sources': [출처 문자열...]}]"""
    origin_owners: dict[str, list[str]] = {}
    rows = []
    naive = 0
    for c in claims or []:
        cid = str(c.get("claim_id"))
        works = []
        for s in (c.get("sources") or []):
            for r in parse_source_refs(s):
                if r["work"] not in works:
                    works.append(r["work"])
        naive += len(works)
        for w in works:
            origin_owners.setdefault(w, []).append(cid)
        rows.append({"claim_id": cid, "independent_works": works, "count": len(works)})
    shared_pairs = []
    for w, owners in origin_owners.items():
        if len(owners) > 1:
            for i in range(len(owners)):
                for j in range(i + 1, len(owners)):
                    shared_pairs.append({"a": owners[i], "b": owners[j], "work": w})
    return {
        "claims": rows,
        "naive_confirmations": naive,
        "distinct_origins": len(origin_owners),
        "redundant_confirmations": naive - len(origin_owners),
        "shared_origin_pairs": shared_pairs,
    }


def _host_of(url: str) -> str:
    m = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://([^/?#]+)", url.strip())
    host = (m.group(1) if m else url.strip()).lower()
    host = host.split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def dedupe_urls(urls) -> dict:
    """URL 목록을 도메인 단위로 중복 제거 — 같은 사이트 여러 글은 독립 출처 1개."""
    hosts: dict[str, int] = {}
    for u in urls or []:
        h = _host_of(str(u))
        if h:
            hosts[h] = hosts.get(h, 0) + 1
    return {"total_urls": sum(hosts.values()), "independent_domains": len(hosts),
            "duplicate_urls": sum(hosts.values()) - len(hosts), "domains": hosts}


def source_quality_from_report(meta: dict) -> dict:
    """독서리포트 메타.json 의 report_sections.source_quality 요약.
    cache_used=True(캐시 재사용)는 새 독립 출처로 세지 않는다."""
    sq = ((meta or {}).get("report_sections") or {}).get("source_quality") or {}
    domains = int(sq.get("independent_domains") or 0)
    urls = int(sq.get("independent_urls") or 0)
    cache_used = bool(sq.get("cache_used"))
    content_count = int(sq.get("content_count") or 0)
    fresh_content = 0 if cache_used else content_count
    return {
        "independent_domains": domains,
        "independent_urls": urls,
        "content_count": content_count,
        "fresh_content_count": fresh_content,
        "cache_used": cache_used,
        "content_tier": sq.get("content_tier"),
        "content_quorum": bool(sq.get("content_quorum")),
        "single_origin": domains <= 1,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 84 — 정정된 자료·이전 주장의 유효기간
# ─────────────────────────────────────────────────────────────────────────────
def make_validity(*, valid_from=None, valid_until=None, supersedes=None, superseded_by=None,
                  reason=None, recorded_at=None) -> dict:
    """주장/자료의 유효기간 블록."""
    vf = iso(valid_from) if valid_from else iso(now_kst())
    vu = iso(valid_until) if valid_until else None
    return {
        "valid_from": vf,
        "valid_until": vu,
        "supersedes": supersedes,
        "superseded_by": superseded_by,
        "reason": reason,
        "recorded_at": iso(recorded_at) if recorded_at else iso(now_kst()),
    }


def validity_state(rec: dict, at=None) -> str:
    """active · scheduled · expired · superseded · invalid_range."""
    at_d = parse_ts(at) if at else now_kst()
    vf = parse_ts(rec.get("valid_from"))
    vu = parse_ts(rec.get("valid_until"))
    if vf and vu and vu < vf:
        return "invalid_range"
    if rec.get("superseded_by"):
        return "superseded"
    if vf and at_d < vf:
        return "scheduled"
    if vu and at_d >= vu:
        return "expired"
    return "active"


def supersede_claim(prev: dict, new_claim_id: str, effective_from, reason=None) -> dict:
    """이전 주장을 정정: valid_until 을 정정 시점으로 닫고 superseded_by 를 남긴다."""
    out = dict(prev)
    out["superseded_by"] = str(new_claim_id)
    out["valid_until"] = iso(effective_from)
    out["end_reason"] = reason or "superseded"
    return out


def freshness(rec: dict, at=None) -> dict:
    at_d = parse_ts(at) if at else now_kst()
    vf = parse_ts(rec.get("valid_from"))
    vu = parse_ts(rec.get("valid_until"))
    state = validity_state(rec, at_d)
    out = {"state": state, "age_hours": None, "remaining_hours": None}
    if vf:
        out["age_hours"] = round((at_d - vf).total_seconds() / 3600.0, 2)
    if vu:
        out["remaining_hours"] = round((vu - at_d).total_seconds() / 3600.0, 2)
    return out


def validate_validity_chain(records) -> dict:
    """같은 주장 계보의 유효기간 사슬 점검: 기간 겹침·정정 연결 누락·역전 검출.
    records: [{'claim_id', 'validity': {...}}, ...]"""
    problems = []
    rows = []
    for r in records or []:
        v = r.get("validity") or r
        cid = r.get("claim_id", v.get("claim_id"))
        vf, vu = parse_ts(v.get("valid_from")), parse_ts(v.get("valid_until"))
        rows.append({"claim_id": cid, "validity": v, "vf": vf, "vu": vu})
    for row in rows:
        if row["vf"] and row["vu"] and row["vu"] < row["vf"]:
            problems.append({"rule": "range_inverted", "claim_id": row["claim_id"]})
        sb = row["validity"].get("superseded_by")
        if sb:
            succ = next((x for x in rows if str(x["claim_id"]) == str(sb)), None)
            if succ is None:
                problems.append({"rule": "successor_missing", "claim_id": row["claim_id"], "superseded_by": sb})
            else:
                if not row["vu"]:
                    problems.append({"rule": "superseded_without_valid_until", "claim_id": row["claim_id"]})
                elif succ["vf"] and row["vu"].replace(microsecond=0) != succ["vf"].replace(microsecond=0):
                    problems.append({"rule": "handoff_time_mismatch", "claim_id": row["claim_id"],
                                     "valid_until": iso(row["vu"]), "successor_from": iso(succ["vf"])})
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if a["vf"] and b["vf"] and a["vu"] and b["vu"]:
                if a["vf"] < b["vu"] and b["vf"] < a["vu"]:
                    problems.append({"rule": "overlap", "a": a["claim_id"], "b": b["claim_id"]})
    return {"ok": not problems, "problems": problems, "count": len(rows)}


# ─────────────────────────────────────────────────────────────────────────────
# 87 — 원 · 백만원 · % · %p · bp 단위 혼동 검출
# ─────────────────────────────────────────────────────────────────────────────
_MAG = {"천": Decimal("1e3"), "만": Decimal("1e4"), "백만": Decimal("1e6"),
        "천만": Decimal("1e7"), "억": Decimal("1e8"), "조": Decimal("1e12")}
_BASE = {"KRW": Decimal("1"), "USD": Decimal("1"), "PCT": Decimal("0.01"),
         "PCTPOINT": Decimal("0.01"), "BP": Decimal("0.0001")}
_DIM = {"KRW": "money_krw", "USD": "money_usd", "PCT": "ratio", "PCTPOINT": "ratio", "BP": "ratio"}
_UNIT_CANON = {"원": "KRW", "krw": "KRW", "달러": "USD", "usd": "USD", "$": "USD",
               "%": "PCT", "%p": "PCTPOINT", "bp": "BP"}
_QUANTITY_RE = re.compile(
    r"(?P<pre>\$)?\s*(?P<sign>-)?\s*(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(?P<mag>백만|천만|억|조|만|천)?\s*(?P<unit>%p|%|bp|원|달러|USD|KRW|\$)",
    re.IGNORECASE,
)
_DIFF_WORDS = ("변화폭", "증감", "차이", "격차", "금리차", "스프레드", "상승폭", "하락폭", "차이폭")
_MISSING_UNIT_RE = re.compile(
    r"(?<![\d,])(\d[\d,]*(?:\.\d+)?)\s*(백만|천만|억|조|만|천)\s*(?=$|[.,;)]|\s*(?:으로|에서|이|가|은|는|을|를|의))"
)


def parse_quantities(text: str) -> list[dict]:
    """텍스트에서 숫자+단위 토큰을 모두 뽑아 기준 단위(원=KRW, 비율=1.0 기준)로 환산."""
    out = []
    for m in _QUANTITY_RE.finditer(text or ""):
        unit_raw = m.group("unit")
        unit = _UNIT_CANON.get(unit_raw.lower(), _UNIT_CANON.get(unit_raw))
        if not unit:
            continue
        try:
            num = Decimal(m.group("num").replace(",", ""))
        except InvalidOperation:
            continue
        if m.group("sign") == "-":
            num = -num
        mag = m.group("mag") or ""
        mult = _MAG.get(mag, Decimal(1))
        amount = num * mult * _BASE[unit]
        out.append({
            "text": m.group(0).strip(),
            "start": m.start(), "end": m.end(),
            "number": str(num), "magnitude": mag, "unit": unit,
            "dimension": _DIM[unit], "amount": str(amount.normalize() if amount else Decimal(0)),
            "_amount": amount,
        })
    return out


def convert_unit(value, from_unit: str, to_unit: str) -> Decimal | None:
    """같은 차원끼리 환산. 예: convert_unit('10', 'BP', 'PCT') → Decimal('0.1').
    KRW↔USD 처럼 환율이 필요한 변환은 None(추정 금지)."""
    f, t = _UNIT_CANON.get(from_unit, from_unit), _UNIT_CANON.get(to_unit, to_unit)
    if f not in _BASE or t not in _BASE:
        return None
    if _DIM[f] != _DIM[t]:
        return None
    return Decimal(str(value)) * _BASE[f] / _BASE[t]


def ratio_to_pctpoint(r) -> Decimal:
    return Decimal(str(r)) * 100


def pctpoint_to_ratio(pp) -> Decimal:
    return Decimal(str(pp)) / 100


def ratio_to_bp(r) -> Decimal:
    return Decimal(str(r)) * 10000


def bp_to_pct(bp) -> Decimal:
    return Decimal(str(bp)) / 100


def pct_point_diff(a_pct, b_pct) -> Decimal:
    """a% − b% = (a−b)%p (퍼센트포인트)."""
    return Decimal(str(a_pct)) - Decimal(str(b_pct))


def compare_quantities(text_a: str, text_b: str, tol: float = 0.005) -> dict:
    """두 표기가 같은 양인지 단위를 환산해 비교(상대오차 tol)."""
    qa, qb = parse_quantities(text_a), parse_quantities(text_b)
    if len(qa) != 1 or len(qb) != 1:
        return {"consistent": False, "reason": "not_single_quantity", "a": len(qa), "b": len(qb)}
    a, b = qa[0], qb[0]
    if a["dimension"] != b["dimension"]:
        return {"consistent": False, "reason": "dimension_mismatch",
                "dimension_a": a["dimension"], "dimension_b": b["dimension"]}
    va, vb = a["_amount"], b["_amount"]
    denom = max(abs(va), abs(vb), Decimal("1e-18"))
    rel = abs(va - vb) / denom
    consistent = rel <= Decimal(str(tol))
    return {"consistent": bool(consistent), "reason": "ok" if consistent else "value_mismatch",
            "a_base": str(va), "b_base": str(vb), "relative_diff": str(round(rel, 6)),
            "unit_a": a["unit"], "unit_b": b["unit"]}


def detect_unit_confusions(text: str, expected_unit: str | None = None) -> dict:
    """텍스트 안의 단위 혼동 후보를 찾는다.
    규칙: scale_mismatch(괄호·= 쌍의 환산 불일치) · pct_diff_should_be_pctpoint
          · expected_unit_mismatch · missing_unit."""
    findings = []
    qs = parse_quantities(text or "")
    # 1) 같은 양 이중 표기 (A (B) / A = B / A → B)
    used_spans = set()
    for m in re.finditer(r"([^\s()\[\]=→⇔↔]+(?:\s+[^\s()\[\]=→⇔↔]+){0,3})\s*[\(\[=→⇔↔]\s*"
                         r"([^\s()\[\]=→⇔↔]+(?:\s+[^\s()\[\]=→⇔↔]+){0,3})\s*[\)\]]?", text or ""):
        left, right = m.group(1), m.group(2)
        ql, qr = parse_quantities(left), parse_quantities(right)
        if len(ql) == 1 and len(qr) == 1 and ql[0]["dimension"] == qr[0]["dimension"]:
            cmp_res = compare_quantities(ql[0]["text"], qr[0]["text"])
            if not cmp_res.get("consistent"):
                findings.append({"rule": "scale_mismatch", "span": m.group(0)[:80],
                                 "left": ql[0]["text"], "right": qr[0]["text"],
                                 "detail": cmp_res})
            used_spans.add(m.start())
    # 2) 변화·차이 문장에 % 만 쓰고 %p/bp 가 없는 경우 (소수점 '.' 에서 문장을 끊지 않는다)
    for sent in re.split(r"\n|。|(?<!\d)\.(?!\d)", text or ""):
        if not sent.strip():
            continue
        sq = parse_quantities(sent)
        pct = [q for q in sq if q["unit"] == "PCT"]
        pp = [q for q in sq if q["unit"] in ("PCTPOINT", "BP")]
        if len(pct) == 1 and not pp and any(w in sent for w in _DIFF_WORDS):
            findings.append({"rule": "pct_diff_should_be_pctpoint", "token": pct[0]["text"],
                             "sentence": _short(sent.strip(), 90)})
    # 3) 기대 단위와 다른 차원
    if expected_unit:
        exp_dim = _DIM.get(_UNIT_CANON.get(expected_unit, expected_unit))
        for q in qs:
            if exp_dim and q["dimension"] != exp_dim:
                findings.append({"rule": "expected_unit_mismatch", "token": q["text"],
                                 "expected": expected_unit, "found": q["unit"]})
    # 4) 규모 접미사만 있고 화폐 단위가 빠진 경우
    for m in _MISSING_UNIT_RE.finditer(text or ""):
        findings.append({"rule": "missing_unit", "token": m.group(0).strip(),
                         "detail": "규모(만/억/조) 뒤에 원 같은 단위가 없음"})
    # 중복 제거
    uniq, seen = [], set()
    for f in findings:
        key = (f["rule"], f.get("token"), f.get("span"))
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    cleaned = [{k: v for k, v in q.items() if not k.startswith("_")} for q in qs]
    return {"ok": not uniq, "findings": uniq, "quantities": cleaned}


# ─────────────────────────────────────────────────────────────────────────────
# 90 — SPDX 사용권 · 재배포 가능 여부 배지 스키마
# ─────────────────────────────────────────────────────────────────────────────
SPDX_LICENSES = {
    "CC0-1.0": {"name": "CC0 1.0", "redistributable": True, "commercial_use": True,
                "modification_allowed": True, "share_alike": False, "attribution_required": False,
                "url": "https://creativecommons.org/publicdomain/zero/1.0/"},
    "CC-BY-4.0": {"name": "CC BY 4.0", "redistributable": True, "commercial_use": True,
                  "modification_allowed": True, "share_alike": False, "attribution_required": True,
                  "url": "https://creativecommons.org/licenses/by/4.0/"},
    "CC-BY-SA-4.0": {"name": "CC BY-SA 4.0", "redistributable": True, "commercial_use": True,
                     "modification_allowed": True, "share_alike": True, "attribution_required": True,
                     "url": "https://creativecommons.org/licenses/by-sa/4.0/"},
    "CC-BY-NC-4.0": {"name": "CC BY-NC 4.0", "redistributable": True, "commercial_use": False,
                     "modification_allowed": True, "share_alike": False, "attribution_required": True,
                     "url": "https://creativecommons.org/licenses/by-nc/4.0/"},
    "CC-BY-NC-SA-4.0": {"name": "CC BY-NC-SA 4.0", "redistributable": True, "commercial_use": False,
                        "modification_allowed": True, "share_alike": True, "attribution_required": True,
                        "url": "https://creativecommons.org/licenses/by-nc-sa/4.0/"},
    "CC-BY-ND-4.0": {"name": "CC BY-ND 4.0", "redistributable": True, "commercial_use": True,
                     "modification_allowed": False, "share_alike": False, "attribution_required": True,
                     "url": "https://creativecommons.org/licenses/by-nd/4.0/"},
    "CC-BY-NC-ND-4.0": {"name": "CC BY-NC-ND 4.0", "redistributable": True, "commercial_use": False,
                        "modification_allowed": False, "share_alike": False, "attribution_required": True,
                        "url": "https://creativecommons.org/licenses/by-nc-nd/4.0/"},
    "MIT": {"name": "MIT", "redistributable": True, "commercial_use": True,
            "modification_allowed": True, "share_alike": False, "attribution_required": True,
            "url": "https://opensource.org/license/mit/"},
    "Apache-2.0": {"name": "Apache 2.0", "redistributable": True, "commercial_use": True,
                   "modification_allowed": True, "share_alike": False, "attribution_required": True,
                   "url": "https://www.apache.org/licenses/LICENSE-2.0"},
    "BSD-3-Clause": {"name": "BSD 3-Clause", "redistributable": True, "commercial_use": True,
                     "modification_allowed": True, "share_alike": False, "attribution_required": True,
                     "url": "https://opensource.org/license/bsd-3-clause/"},
    "GPL-3.0-only": {"name": "GPL 3.0", "redistributable": True, "commercial_use": True,
                     "modification_allowed": True, "share_alike": True, "attribution_required": True,
                     "url": "https://www.gnu.org/licenses/gpl-3.0.html"},
    "Proprietary": {"name": "독점(All rights reserved)", "redistributable": False, "commercial_use": False,
                    "modification_allowed": False, "share_alike": False, "attribution_required": True,
                    "url": None},
    "LicenseRef-Personal-Use-Only": {"name": "개인 학습용", "redistributable": False, "commercial_use": False,
                                     "modification_allowed": False, "share_alike": False,
                                     "attribution_required": True, "url": None},
    "NOASSERTION": {"name": "사용권 미확인", "redistributable": False, "commercial_use": False,
                    "modification_allowed": False, "share_alike": False, "attribution_required": True,
                    "url": None},
}
_BOOL_KEYS = ("redistributable", "commercial_use", "modification_allowed", "share_alike", "attribution_required")


def _spdx_atoms(expr: str):
    """'CC-BY-NC-4.0 OR MIT' → [{'id','op_with_prev'}] (단순 AND/OR/WITH, 괄호는 평탄화)."""
    s = normalize_quote(expr)
    if not s:
        return []
    s = s.replace("(", " ( ").replace(")", " ) ")
    toks = s.split()
    atoms, pending_op = [], None
    for tk in toks:
        up = tk.upper()
        if tk in "()":
            continue
        if up in ("AND", "OR"):
            pending_op = up
            continue
        if up == "WITH":
            pending_op = "WITH"
            continue
        atoms.append({"id": tk, "op_with_prev": pending_op or "AND"})
    if atoms:
        atoms[0]["op_with_prev"] = None
    return atoms


def _license_valid_id(lid: str) -> bool:
    return lid in SPDX_LICENSES or lid.startswith("LicenseRef-")


def parse_spdx_expression(expr: str) -> dict:
    atoms = _spdx_atoms(expr)
    ids = [a["id"] for a in atoms]
    unknown = [i for i in ids if not _license_valid_id(i)]
    return {"expression": normalize_quote(expr), "ids": ids, "unknown": unknown,
            "valid": bool(ids) and not unknown}


def license_info(expr: str) -> dict:
    """SPDX 식 평가 → 재배포/상업/수정/동일조건/출처표시 + 배지 문자열.
    OR 는 더 허용적인 쪽, AND 는 모든 조건의 교집합으로 보수적으로 계산한다."""
    parsed = parse_spdx_expression(expr)
    out = {"spdx": parsed["expression"], "valid": parsed["valid"], "unknown_ids": parsed["unknown"],
           "ids": parsed["ids"]}
    if not parsed["valid"]:
        for k in _BOOL_KEYS:
            out[k] = False
        out.update({"name": parsed["expression"] or "사용권 미기재", "url": None,
                    "action": "HOLD(사용권 불명)", "badge_ko": "사용권 미확인 · 재배포 보류"})
        return out
    atoms = _spdx_atoms(expr)
    # OR 그룹으로 묶기: 앞 토큰이 OR 이면 같은 그룹
    groups = []
    for a in atoms:
        info = SPDX_LICENSES.get(a["id"]) or SPDX_LICENSES["NOASSERTION"]
        if a["op_with_prev"] == "OR" and groups:
            groups[-1].append(info)
        else:
            groups.append([info])
    # AND 그룹 간 교집합, OR 그룹 내부는 가장 허용적인(True 개수 최대) 선택
    def _score(i):
        return sum(1 for k in _BOOL_KEYS if i.get(k))
    chosen = []
    for g in groups:
        # 재배포가 안 되는 라이선스가 섞인 OR 은 재배포 가능한 쪽을 택한다
        best = max(g, key=_score)
        chosen.append(best)
    eff = {
        # AND: 허용(재배포·상업·수정)은 모두 허락해야 하고, 의무(출처표시·동일조건)는 하나라도 있으면 붙는다.
        "redistributable": all(c.get("redistributable", False) for c in chosen),
        "commercial_use": all(c.get("commercial_use", False) for c in chosen),
        "modification_allowed": all(c.get("modification_allowed", False) for c in chosen),
        "share_alike": any(c.get("share_alike", False) for c in chosen),
        "attribution_required": any(c.get("attribution_required", False) for c in chosen),
    }
    # OR 선택 결과
    names = " OR ".join(sorted({c["name"] for c in chosen}))
    cond = []
    if eff["attribution_required"]:
        cond.append("출처표시")
    if not eff["commercial_use"]:
        cond.append("비상업")
    if eff["share_alike"]:
        cond.append("동일조건")
    if not eff["modification_allowed"]:
        cond.append("변형금지")
    if eff["redistributable"]:
        badge = f"사용권 {names} · 재배포 가능" + (f"({'·'.join(cond)})" if cond else "")
        action = "재배포 가능"
    else:
        badge = f"사용권 {names} · 재배포 불가"
        action = "HOLD(재배포 불가)"
    out.update(eff)
    out.update({"name": names, "url": chosen[0].get("url") if len(chosen) == 1 else None,
                "action": action, "badge_ko": badge, "conditions": cond})
    return out


def rights_block(spdx: str | None, *, holder=None, source_url=None, evidence=None) -> dict:
    """서재 항목에 붙일 사용권 스키마. spdx 가 없으면 NOASSERTION(기본 HOLD)."""
    info = license_info(spdx or "NOASSERTION")
    block = {
        "spdx": info["spdx"] or "NOASSERTION",
        "valid": info["valid"],
        "redistributable": info["redistributable"],
        "commercial_use": info["commercial_use"],
        "modification_allowed": info["modification_allowed"],
        "share_alike": info["share_alike"],
        "attribution_required": info["attribution_required"],
        "badge_ko": info["badge_ko"],
        "action": info["action"],
        "holder": holder,
        "source_url": source_url,
        "evidence": evidence,
        "basis": "spdx-expression",
    }
    return block


def redistribution_gate(spdx: str | None, purpose: str = "share") -> dict:
    """purpose: quote(인용) · share(재배포) · commercial(상업) · modify(변형)."""
    info = license_info(spdx or "NOASSERTION")
    if not info["valid"]:
        return {"allowed": False, "reason": "사용권 미확인(HOLD)", "spdx": info["spdx"]}
    if purpose == "quote":
        allowed = bool(info["valid"])
        reason = "출처표시 필요" if info["attribution_required"] else "제한 없음"
    elif purpose == "share":
        allowed = bool(info["redistributable"])
        reason = info["badge_ko"]
    elif purpose == "commercial":
        allowed = bool(info["redistributable"] and info["commercial_use"])
        reason = info["badge_ko"]
    elif purpose == "modify":
        allowed = bool(info["modification_allowed"])
        reason = info["badge_ko"]
    else:
        return {"allowed": False, "reason": f"알 수 없는 purpose: {purpose}", "spdx": info["spdx"]}
    return {"allowed": allowed, "reason": reason, "spdx": info["spdx"], "badge_ko": info["badge_ko"]}


# ─────────────────────────────────────────────────────────────────────────────
# 95·96 — 자신감 vs 실제 정답률 · 첫 독립 회상 vs 힌트 후 정답률
# ─────────────────────────────────────────────────────────────────────────────
def _conf_frac(confidence) -> Decimal:
    c = Decimal(str(confidence))
    if c > 1:
        c = c / 100
    return min(max(c, Decimal(0)), Decimal(1))


def _truth(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "y", "o", "맞음", "정답")
    return bool(v)


def calibration_metrics(attempts, bins: int = 5) -> dict:
    """95: 자신감(0~100 또는 0~1)과 실제 정답률의 일치도.
    ECE(기대 보정 오차) · Brier · 과신/과소 방향 · 등급."""
    rows = []
    for a in attempts or []:
        rows.append((_conf_frac(a.get("confidence", 0)), Decimal(1 if _truth(a.get("correct")) else 0)))
    n = len(rows)
    if n == 0:
        return {"n": 0, "ok": False, "error": "attempts 비어 있음"}
    acc = sum(s for _, s in rows) / n
    mean_conf = sum(c for c, _ in rows) / n
    brier = sum((c - s) ** 2 for c, s in rows) / n
    edges = [Decimal(i) / bins for i in range(bins + 1)]
    table = []
    ece = Decimal(0)
    for i in range(bins):
        lo, hi = edges[i], edges[i + 1]
        members = [(c, s) for c, s in rows if (lo <= c < hi) or (i == bins - 1 and c == hi)]
        if not members:
            table.append({"lo": float(lo), "hi": float(hi), "n": 0, "avg_conf": None, "acc": None})
            continue
        mc = sum(c for c, _ in members) / len(members)
        ma = sum(s for _, s in members) / len(members)
        ece += (Decimal(len(members)) / n) * abs(mc - ma)
        table.append({"lo": float(lo), "hi": float(hi), "n": len(members),
                      "avg_conf": round(float(mc), 4), "acc": round(float(ma), 4)})
    over = mean_conf - acc
    ece_f = float(ece)
    if ece_f <= 0.05:
        grade = "우수"
    elif ece_f <= 0.10:
        grade = "양호"
    elif ece_f <= 0.20:
        grade = "주의"
    else:
        grade = "재보정 필요"
    direction = "과신" if over > Decimal("0.05") else ("과소" if over < Decimal("-0.05") else "일치")
    return {
        "ok": True, "n": n,
        "accuracy": round(float(acc), 4),
        "mean_confidence": round(float(mean_conf), 4),
        "overconfidence": round(float(over), 4),
        "direction": direction,
        "brier": round(float(brier), 4),
        "ece": round(ece_f, 4),
        "match_score": round(max(0.0, 1.0 - ece_f) * 100, 1),
        "grade": grade,
        "bins": table,
    }


def recall_split(attempts) -> dict:
    """96: 첫 독립 회상(힌트 없음) vs 힌트 후 정답률을 분리 계산.
    attempts: [{'item_id', 'stage': 'first'|'after_hint', 'hint_used': bool, 'correct': bool}]"""
    first, hinted = [], []
    for a in attempts or []:
        stage = str(a.get("stage") or "").strip().lower()
        hint_used = _truth(a.get("hint_used")) if "hint_used" in a else stage in ("hint", "after_hint", "hinted")
        is_first = (stage == "first") or (not stage and not hint_used)
        if stage in ("hint", "after_hint", "hinted"):
            is_first = False
        (first if is_first else hinted).append(1 if _truth(a.get("correct")) else 0)
    n1, n2 = len(first), len(hinted)
    a1 = (sum(first) / n1) if n1 else None
    a2 = (sum(hinted) / n2) if n2 else None
    lift = round((a2 - a1) * 100, 2) if (a1 is not None and a2 is not None) else None
    total = n1 + n2
    return {
        "ok": total > 0,
        "n_first": n1, "first_accuracy": round(a1, 4) if a1 is not None else None,
        "n_hint": n2, "hint_accuracy": round(a2, 4) if a2 is not None else None,
        "hint_lift_pctp": lift,
        "independent_share": round(n1 / total, 4) if total else None,
        "interpretation": (
            "첫 독립 회상만으로 정답률이 높음" if (a1 is not None and a1 >= 0.8) else
            "힌트 의존 신호 — 힌트 후 정답률과 격차 확인 필요" if (lift is not None and lift >= 20) else
            "데이터 부족" if (a1 is None or a2 is None) else "비슷함"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 100 — 지식 검증 패킷(출처·입력·수식 재현) 스키마 + 샘플 검증
# ─────────────────────────────────────────────────────────────────────────────
_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_EXP = 12


def safe_decimal_eval(expr: str, env: dict) -> Decimal:
    """수식 문자열을 Decimal 로 안전하게 계산(ast 허용 목록만, eval/함수 호출 불가)."""
    src = str(expr).replace("×", "*").replace("÷", "/").replace("−", "-")
    tree = ast.parse(src, mode="eval")
    denv = {k: (v if isinstance(v, Decimal) else Decimal(str(v))) for k, v in env.items()}

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return Decimal(str(node.value))
        if isinstance(node, ast.Name):
            if node.id not in denv:
                raise KeyError(f"수식에 없는 입력: {node.id}")
            return denv[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXP:
                raise ValueError("지수 상한 초과")
            return _BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](walk(node.operand))
        raise ValueError(f"허용되지 않은 수식 요소: {type(node).__name__}")

    with localcontext() as ctx:
        ctx.prec = 28
        return walk(tree)


def _quantize(value: Decimal, precision, rounding=ROUND_HALF_UP) -> Decimal:
    p = int(precision or 0)
    q = Decimal(1).scaleb(-p)
    with localcontext() as ctx:
        ctx.prec = 28
        return Decimal(value).quantize(q, rounding=rounding)


def validate_packet_schema(packet: dict) -> list[str]:
    errs = []
    if not isinstance(packet, dict):
        return ["packet 이 dict 가 아님"]
    if packet.get("schema") != SCHEMA_PACKET:
        errs.append(f"schema != {SCHEMA_PACKET}")
    for k in ("packet_id", "statement", "citation", "inputs", "formula", "expected", "license"):
        if k not in packet:
            errs.append(f"필수 키 누락: {k}")
    if not str(packet.get("packet_id") or "").strip():
        errs.append("packet_id 비어 있음")
    if not normalize_quote(packet.get("statement")):
        errs.append("statement 비어 있음")
    cit = packet.get("citation")
    if not isinstance(cit, dict) or not cit.get("quote_sha256") or not cit.get("citation_id"):
        errs.append("citation 에 citation_id/quote_sha256 필요")
    inputs = packet.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        errs.append("inputs 는 비어 있지 않은 list 여야 함")
    else:
        names = set()
        for i, inp in enumerate(inputs):
            if not isinstance(inp, dict):
                errs.append(f"inputs[{i}] dict 아님"); continue
            nm = str(inp.get("name") or "")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", nm):
                errs.append(f"inputs[{i}].name 식별자 아님: {nm!r}")
            if nm in names:
                errs.append(f"inputs 이름 중복: {nm}")
            names.add(nm)
            if "value" not in inp or inp.get("value") in (None, ""):
                errs.append(f"inputs[{i}].value 비어 있음")
            if str(inp.get("unit") or "") not in _BASE:
                errs.append(f"inputs[{i}].unit 알 수 없음: {inp.get('unit')!r}")
    f = packet.get("formula")
    if not isinstance(f, dict) or not f.get("expr"):
        errs.append("formula.expr 필요")
    else:
        if str(f.get("result_unit") or "") not in _BASE:
            errs.append(f"formula.result_unit 알 수 없음: {f.get('result_unit')!r}")
        if not isinstance(f.get("precision", 0), int):
            errs.append("formula.precision 는 정수여야 함")
    e = packet.get("expected")
    if not isinstance(e, dict) or e.get("value") in (None, ""):
        errs.append("expected.value 필요")
    elif str(e.get("unit") or "") not in _BASE:
        errs.append(f"expected.unit 알 수 없음: {e.get('unit')!r}")
    lic = packet.get("license")
    if not isinstance(lic, dict) or not lic.get("spdx"):
        errs.append("license.spdx 필요")
    return errs


def build_knowledge_packet(*, packet_id: str, statement: str, citation: dict, inputs: list,
                           formula: dict, expected: dict, license_spdx: str,
                           validity: dict | None = None, created_at=None, source_ref=None) -> dict:
    """지식 검증 패킷 조립(스키마 고정)."""
    packet = {
        "schema": SCHEMA_PACKET,
        "packet_id": packet_id,
        "created_at": iso(created_at) if created_at else iso(now_kst()),
        "statement": normalize_quote(statement),
        "citation": citation,
        "inputs": inputs,
        "formula": formula,
        "expected": expected,
        "license": rights_block(license_spdx, source_url=source_ref),
        "validity": validity or make_validity(),
        "source_ref": source_ref,
    }
    return packet


def verify_knowledge_packet(packet: dict, source_text: str | None = None) -> dict:
    """패킷 재현 검증: ① 스키마 ② 인용 해시 ③ 입력 단위 ④ 수식 재계산(Decimal)
    ⑤ 표시 단위 환산 일치 ⑥ 사용권 유효."""
    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    schema_errs = validate_packet_schema(packet)
    add("schema", not schema_errs, "; ".join(schema_errs[:6]))
    cit = packet.get("citation") or {}
    vc = verify_citation(cit, source_text=source_text)
    add("citation_hash", vc.get("ok", False), json.dumps(vc.get("checks", {}), ensure_ascii=False))
    # 입력 단위
    unit_issues = [i.get("name") for i in (packet.get("inputs") or [])
                   if str(i.get("unit") or "") not in _BASE]
    add("input_units", not unit_issues, ",".join(map(str, unit_issues)))
    # 수식 재계산
    reproduced = None
    formula_ok = False
    formula_detail = ""
    try:
        f = packet.get("formula") or {}
        env = {i["name"]: Decimal(str(i["value"])) for i in (packet.get("inputs") or [])}
        raw = safe_decimal_eval(f.get("expr"), env)
        reproduced = _quantize(raw, f.get("precision", 0))
        exp_val = Decimal(str((packet.get("expected") or {}).get("value")))
        formula_ok = reproduced == exp_val
        formula_detail = f"계산={reproduced} 기대={exp_val}"
    except Exception as exc:  # noqa: BLE001
        formula_detail = f"수식 오류: {exc}"
    add("formula_reproduced", formula_ok, formula_detail)
    # 표시 단위 환산 일치 (예: -0.0010 RATIO ↔ -0.1000%p ↔ -10bp)
    unit_ok = True
    unit_detail = ""
    exp = packet.get("expected") or {}
    disp = exp.get("display")
    if disp:
        qs = parse_quantities(str(disp))
        if len(qs) == 1:
            exp_unit = str(exp.get("unit") or "")
            same_dim = qs[0]["dimension"] == _DIM.get(exp_unit)
            if same_dim:
                conv = convert_unit(exp.get("value"), exp_unit, qs[0]["unit"])
                if conv is None:
                    unit_ok = False
                    unit_detail = "차원 환산 불가"
                else:
                    target = qs[0]["_amount"]
                    rel = abs(conv - target) / max(abs(conv), abs(target), Decimal("1e-18"))
                    unit_ok = rel <= Decimal("0.0005")
                    unit_detail = f"{exp.get('value')} {exp_unit} → {conv} {qs[0]['unit']} vs 표시 {target}"
            else:
                unit_ok = False
                unit_detail = f"표시 단위 차원 불일치: {qs[0]['unit']} vs {exp_unit}"
        else:
            unit_ok = False
            unit_detail = f"표시 문구에서 단위 토큰 1개를 못 찾음: {disp!r}"
    add("display_unit_equiv", unit_ok, unit_detail)
    # 사용권
    lic = packet.get("license") or {}
    li = license_info(lic.get("spdx"))
    add("license_valid", li["valid"], f"{lic.get('spdx')} · {li['badge_ko']}")
    # 문장 단위 혼동(있으면 정보로)
    uc = detect_unit_confusions(packet.get("statement") or "")
    add("statement_units", uc["ok"], json.dumps(uc["findings"][:3], ensure_ascii=False))
    core = [c for c in checks if c["name"] != "statement_units"]
    return {
        "ok": all(c["ok"] for c in core),
        "packet_id": packet.get("packet_id"),
        "checks": checks,
        "reproduced": {"value": str(reproduced) if reproduced is not None else None,
                       "expected": (packet.get("expected") or {}).get("value"),
                       "display": disp},
        "citation_id": cit.get("citation_id"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 실데이터 로더 · 샘플 패킷 · 감사
# ─────────────────────────────────────────────────────────────────────────────
def load_library_data(dashboard: str | None = None) -> dict:
    """투자서재 실데이터(읽기 전용). 없는 파일은 None."""
    base = dashboard or os.environ.get("READING_LIBRARY_DASHBOARD") or DEFAULT_DASHBOARD
    out = {"dashboard": base, "files": {}}
    for key, rel in (("chapters", LIBRARY_CHAPTERS_REL), ("catalog", CATALOG_REL),
                     ("deep_pack", DEEP_PACK_REL), ("shelf_index", SHELF_INDEX_REL)):
        p = os.path.join(base, rel)
        if os.path.exists(p):
            out[key] = _load_json(p)
            out["files"][key] = {"path": p, "bytes": os.path.getsize(p)}
        else:
            out[key] = None
    return out


def load_reading_reports(reports_dir: str | None = None) -> dict:
    """독서리포트(서가) 메타.json 전수 읽기. 파일은 읽기만 한다."""
    root = resolve_folder_ref(reports_dir or os.environ.get("READING_LIBRARY_REPORTS") or DEFAULT_REPORTS)
    metas = []
    if not os.path.isdir(root):
        return {"root": root, "exists": False, "metas": [], "missing_meta": 0, "dirs": 0}
    dirs = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
    missing = 0
    for d in dirs:
        p = os.path.join(root, d, "메타.json")
        if os.path.exists(p):
            try:
                m = _load_json(p)
                m["_dir"] = d
                metas.append(m)
            except Exception:  # noqa: BLE001
                missing += 1
        else:
            missing += 1
    return {"root": root, "exists": True, "metas": metas, "missing_meta": missing, "dirs": len(dirs)}


def _zone_link_on() -> bool:
    return os.getenv(ZONE_LINK_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _hermes_state_dir() -> str:
    return os.environ.get("HERMES_STATE") or os.path.join(os.path.expanduser("~/.hermes"), "state")


def _zone_catalog_version(name: str):
    """library_catalog_v<ver>_<YYYYMMDD>.json → 버전 비교 키(예: v2_1 > v2 > v1)."""
    m = re.match(r"^library_catalog_v(.+?)(?:_([0-9]{6,8}))?\.json$", name)
    if not m:
        return ((), 0)
    parts = [int(x) for x in re.findall(r"[0-9]+", m.group(1))]
    return (tuple(parts), int(m.group(2) or 0))


def latest_zone_catalog_path() -> str | None:
    """가장 최신 8대 구역 색인 파일 경로(읽기 전용). env READING_LIBRARY_ZONE_CATALOG 우선."""
    env = os.environ.get("READING_LIBRARY_ZONE_CATALOG")
    if env:
        return env
    import glob
    pat = os.path.join(_hermes_state_dir(), ZONE_CATALOG_PREFIX + "*.json")
    cands = [p for p in glob.glob(pat) if os.path.isfile(p)]
    if not cands:
        return None
    return max(cands, key=lambda p: (_zone_catalog_version(os.path.basename(p)), os.path.getmtime(p)))


def _zone_tag_reference():
    """library_8zone_tagger 모듈(읽기 전용) — 없으면 None."""
    try:
        import library_8zone_tagger as _t  # noqa: PLC0415
        return _t
    except Exception:  # noqa: BLE001
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            if here not in sys.path:
                sys.path.insert(0, here)
            import library_8zone_tagger as _t  # noqa: PLC0415
            return _t
        except Exception:  # noqa: BLE001
            return None


def verify_zone_index_mapping(catalog: dict | None, zones: dict | None = None) -> dict:
    """8대 구역 색인(entries)의 domain→8구역 · map_shelf→5서가 매핑 정합 검증(읽기 전용)."""
    if not _zone_link_on():
        return {"enabled": False, "ok": False, "reason": "flag_off_rollback"}
    if not isinstance(catalog, dict) or not isinstance(catalog.get("entries"), dict) or not catalog["entries"]:
        return {"enabled": True, "ok": False, "error": "catalog_empty_or_invalid",
                "mismatch_count": None, "mismatched": [{"path": None, "problems": ["catalog_empty_or_invalid"]}]}
    if zones is None:
        mod = _zone_tag_reference()
        zones = getattr(mod, "ZONES", None) if mod is not None else None
    if not isinstance(zones, dict) or not zones:
        return {"enabled": True, "ok": False, "error": "zone_reference_unavailable",
                "mismatch_count": None, "mismatched": [{"path": None, "problems": ["zone_reference_unavailable"]}]}
    zone_shelves = {z: s["shelf"] for z, s in zones.items() if isinstance(s, dict) and isinstance(s.get("shelf"), str)}
    shelves = set(zone_shelves.values())
    entries = catalog["entries"]
    zone_counts, shelf_counts, bad, overrides = {}, {}, [], 0
    for path, e in entries.items():
        e = e if isinstance(e, dict) else {}
        dom, sh = e.get("domain"), e.get("map_shelf")
        zone_counts[dom] = zone_counts.get(dom, 0) + 1
        shelf_counts[sh] = shelf_counts.get(sh, 0) + 1
        probs = []
        if dom not in zone_shelves:
            probs.append("domain_not_in_8zones")
        if sh not in shelves:
            probs.append("shelf_not_in_5shelves")
        if (not isinstance(path, str) or path.startswith("/") or "\\" in path
                or any(p in ("", ".", "..") for p in path.split("/"))):
            probs.append("path_not_canonical_relative")
        if dom in zone_shelves and sh != zone_shelves[dom]:
            overrides += 1
        if probs:
            bad.append({"path": path, "domain": dom, "map_shelf": sh, "problems": probs})
    summary = catalog.get("summary") if isinstance(catalog.get("summary"), dict) else {}
    summary_mismatch = []
    if isinstance(summary.get("zone_counts"), dict) and dict(summary["zone_counts"]) != zone_counts:
        summary_mismatch.append("zone_counts")
    if isinstance(summary.get("shelf_counts"), dict) and dict(summary["shelf_counts"]) != shelf_counts:
        summary_mismatch.append("shelf_counts")
    if isinstance(summary.get("total_files"), int) and summary["total_files"] != len(entries):
        summary_mismatch.append("total_files")
    if summary.get("unknown_domain") not in (None, 0):
        summary_mismatch.append("unknown_domain")
    ok = (not bad and not summary_mismatch and len(zone_shelves) == 8 and len(shelves) == 5)
    return {"enabled": True, "ok": ok, "catalog_schema": catalog.get("schema"),
            "generated_at": catalog.get("generated_at"), "entries": len(entries),
            "zones": len(zone_shelves), "shelves": len(shelves),
            "zone_counts": zone_counts, "shelf_counts": shelf_counts,
            "zone_shelf_overrides": overrides,
            "mismatch_count": len(bad), "mismatched": bad[:20],
            "summary_mismatch": summary_mismatch}


def resolve_folder_ref(path):
    """폴더 참조를 실존 폴더로 정합 — 그대로 있으면 그대로, 개편 별칭이 실존하면 별칭 경로."""
    if not isinstance(path, str) or not path.strip():
        return path
    if not _zone_link_on():
        return path
    p = path.rstrip("/") or "/"
    if os.path.isdir(p):
        return p
    alt = FOLDER_ALIASES.get(p)
    if alt and os.path.isdir(alt):
        return alt
    return p


def audit_folder_refs(dashboard: str | None = None, reports_dir: str | None = None) -> dict:
    """도서관·독서리포트 폴더 참조 전수 점검(읽기 전용). 깨진 폴더 참조 0건이면 ok."""
    if not _zone_link_on():
        return {"enabled": False, "ok": False, "reason": "flag_off_rollback", "broken_count": None}
    base = dashboard or os.environ.get("READING_LIBRARY_DASHBOARD") or DEFAULT_DASHBOARD
    refs = []

    def _add(name, raw):
        res = resolve_folder_ref(raw)
        raw_norm = raw.rstrip("/") if isinstance(raw, str) and raw != "/" else raw
        refs.append({"name": name, "path": raw, "resolved": res,
                     "exists": os.path.isdir(res) if isinstance(res, str) else False,
                     "alias_used": res != raw_norm})

    _add("dashboard", base)
    for key, rel in (("chapters", LIBRARY_CHAPTERS_REL), ("catalog", CATALOG_REL),
                     ("deep_pack", DEEP_PACK_REL), ("shelf_index", SHELF_INDEX_REL)):
        _add("data:" + key, os.path.dirname(os.path.join(base, rel)))
    shelf_folders = []
    shelf_path = os.path.join(base, SHELF_INDEX_REL)
    if os.path.isfile(shelf_path):
        try:
            sh = _load_json(shelf_path)
            for sname, spec in (sh.get("shelves") or {}).items():
                if isinstance(spec, dict) and spec.get("root"):
                    res = resolve_folder_ref(spec["root"])
                    item = {"shelf": sname, "root": spec["root"], "resolved": res,
                            "exists": os.path.isdir(res), "alias_used": res != spec["root"].rstrip("/"),
                            "items": len(spec.get("items") or []) if isinstance(spec.get("items"), list) else None}
                    shelf_folders.append(item)
                    refs.append({"name": "shelf:" + sname, "path": spec["root"], "resolved": res,
                                 "exists": item["exists"], "alias_used": item["alias_used"]})
        except Exception:  # noqa: BLE001
            pass
    rep_root = reports_dir or os.environ.get("READING_LIBRARY_REPORTS") or DEFAULT_REPORTS
    _add("reading_reports", rep_root)
    rep_res = resolve_folder_ref(rep_root)
    rep_dirs = rep_meta = rep_missing = rep_invalid = 0
    if os.path.isdir(rep_res):
        for d in sorted(os.listdir(rep_res)):
            dp = os.path.join(rep_res, d)
            if not os.path.isdir(dp):
                continue
            rep_dirs += 1
            if os.path.exists(os.path.join(dp, "메타.json")):
                rep_meta += 1
            else:
                rep_missing += 1
                if os.path.exists(os.path.join(dp, ".INVALID")):
                    rep_invalid += 1
    broken = [r for r in refs if not r["exists"]]
    return {"enabled": True, "ok": not broken, "checked": len(refs),
            "broken_count": len(broken), "broken": broken,
            "alias_resolved": [r for r in refs if r["alias_used"]],
            "shelf_folders": shelf_folders,
            "reading_reports": {"root": rep_root, "resolved": rep_res, "exists": os.path.isdir(rep_res),
                                "dirs": rep_dirs, "metas": rep_meta, "missing_meta": rep_missing,
                                "invalid_marker_dirs": rep_invalid}}


def build_sample_packet(kind: str = "ch01", data: dict | None = None, dashboard: str | None = None) -> dict:
    """실데이터에서 지식 검증 패킷 샘플 2종을 만든다.
    ch01     : 투자서재 1장 손절 퀴즈(총 시드 1,000만 원 × 허용손실 2% ÷ 손절폭 10% = 200만 원)
    deep_q01 : 심화팩 DEEP-Q01 현대차 예시(영업이익률 변화폭 -0.0010 = -0.1000%p = -10bp)"""
    data = data or load_library_data(dashboard)
    if kind == "ch01":
        chapters = data.get("chapters") or []
        ch = next((c for c in chapters if c.get("id") == "ch01-stoploss-2pct"), None)
        if ch is None:
            raise ValueError("실데이터에 ch01-stoploss-2pct 가 없음")
        q = ch["quiz_q"]
        work = make_work_ref("투자서재 편집", ch.get("title"), edition="invest_library_chapters.json|" + ch["id"])
        cit = make_citation(work, quote=q, chapter=ch["id"], paragraph="quiz_q",
                            source_ref="/static/invest_library_chapters.json#" + ch["id"])
        packet = build_knowledge_packet(
            packet_id="RC-PKT-CH01-STOPLOSS",
            statement=q,
            citation=cit,
            inputs=[
                {"name": "seed_krw", "value": "10000000", "unit": "KRW", "display": "1,000만 원"},
                {"name": "allowed_loss_rate", "value": "0.02", "unit": "PCT", "display": "2%"},
                {"name": "stop_loss_rate", "value": "0.10", "unit": "PCT", "display": "-10%"},
            ],
            formula={"expr": "seed_krw * (allowed_loss_rate / 100) / (stop_loss_rate / 100)",
                     "precision": 0, "rounding": "ROUND_HALF_UP", "result_unit": "KRW"},
            expected={"value": "2000000", "unit": "KRW", "display": "200만 원"},
            license_spdx="LicenseRef-Personal-Use-Only",
            validity=make_validity(valid_from="2026-12-26T07:48:05+09:00",
                                   valid_until="2027-06-26T07:48:05+09:00", reason="교재 정적 데이터"),
            created_at="2026-12-27T21:40:00+09:00",
            source_ref="/static/invest_library_chapters.json#" + ch["id"],
        )
        packet["answer_ref"] = {"answer": ch.get("quiz_a"), "answer_sha256": quote_sha256(ch.get("quiz_a") or "")}
        return packet
    if kind == "deep_q01":
        deep = data.get("deep_pack") or {}
        dq = next((x for x in (deep.get("deep_questions") or []) if x.get("quiz_id") == "DEEP-Q01"), None)
        if dq is None:
            raise ValueError("실데이터에 DEEP-Q01 이 없음")
        dv = dq.get("decimal_values") or {}
        work = make_work_ref("투자서재 편집", "투자교재 심화팩 V1", edition="invest_textbook_deep_pack_v1|" + deep.get("pack_id", ""))
        cit = make_citation(work, quote=dq["stem"], chapter="DEEP-Q01", paragraph="stem",
                            source_ref="/invest_textbook_v2/invest_textbook_deep_pack_v1.json#DEEP-Q01")
        return build_knowledge_packet(
            packet_id="RC-PKT-DEEP-Q01-OPM",
            statement=dq["stem"],
            citation=cit,
            inputs=[
                {"name": "rev_prev", "value": dv["revenue_prev_krw"], "unit": "KRW"},
                {"name": "oi_prev", "value": dv["operating_income_prev_krw"], "unit": "KRW"},
                {"name": "rev_curr", "value": dv["revenue_curr_krw"], "unit": "KRW"},
                {"name": "oi_curr", "value": dv["operating_income_curr_krw"], "unit": "KRW"},
            ],
            formula={"expr": "(oi_curr / rev_curr) - (oi_prev / rev_prev)",
                     "precision": 4, "rounding": "ROUND_HALF_UP", "result_unit": "PCTPOINT"},
            expected={"value": dv["opm_diff"], "unit": "PCTPOINT", "display": "-0.1000%p"},
            license_spdx="LicenseRef-Personal-Use-Only",
            validity=make_validity(valid_from=deep.get("generated_at"),
                                   valid_until="2026-12-28T13:55:00+09:00", reason="심화팩 48시간 검토 창"),
            created_at="2026-12-27T21:40:00+09:00",
            source_ref="/invest_textbook_v2/invest_textbook_deep_pack_v1.json#DEEP-Q01",
        )
    raise ValueError(f"알 수 없는 sample kind: {kind}")


def audit_real_data(dashboard: str | None = None, reports_dir: str | None = None, at=None) -> dict:
    """실데이터 전수 감사(읽기 전용): 서재 99장 출처 중복 · 카탈로그·심화팩 유효기간
    · 독서리포트 38권 출처 품질/사용권 · 단위 토큰 파싱."""
    at_d = parse_ts(at) if at else now_kst()
    data = load_library_data(dashboard)
    rep = load_reading_reports(reports_dir)
    out = {"at": iso(at_d), "dashboard": data["dashboard"], "files": data["files"]}

    # 83: 99장 출처 문자열
    chapters = data.get("chapters") or []
    srcs = [c.get("source") or "" for c in chapters if c.get("source")]
    ind = independent_source_count(srcs)
    out["library_sources"] = {
        "chapters_total": len(chapters),
        "chapters_with_source": len(srcs),
        "naive_refs": ind["total_refs"],
        "independent_works": ind["independent"],
        "duplicate_refs_blocked": ind["duplicate_refs"],
        "top_works": [{"work": w, "refs": ind["by_work"][w]} for w in ind["works"][:8]],
    }

    # 84: 카탈로그·심화팩 유효기간
    cat = data.get("catalog") or {}
    deep = data.get("deep_pack") or {}
    val_rows = []
    if cat.get("generated_at"):
        v = make_validity(valid_from=cat["generated_at"], valid_until="2027-01-02T07:48:05+09:00", reason="교재 카탈로그 주간 검토")
        val_rows.append({"name": "INVEST_TEXTBOOK_LIBRARY_CATALOG_V2", "validity": v, **freshness(v, at_d)})
    if deep.get("generated_at"):
        v = make_validity(valid_from=deep["generated_at"], valid_until="2026-12-28T13:55:00+09:00", reason="심화팩 48시간 검토 창")
        val_rows.append({"name": "INVEST_TEXTBOOK_DEEP_PACK_V1", "validity": v, **freshness(v, at_d)})
    out["validity"] = val_rows

    # 90 + 83(reading): 독서리포트 메타
    metas = rep.get("metas") or []
    sq_ok, sq_single, cached, domains_sum = 0, 0, 0, 0
    license_counts: dict[str, int] = {}
    for m in metas:
        sq_meta = (m.get("report_sections") or {}).get("source_quality")
        if sq_meta:
            s = source_quality_from_report(m)
            sq_ok += 1
            domains_sum += s["independent_domains"]
            sq_single += 1 if s["single_origin"] else 0
            cached += 1 if s["cache_used"] else 0
        spdx = m.get("license") or m.get("spdx") or "NOASSERTION"
        b = rights_block(spdx)
        license_counts[b["spdx"]] = license_counts.get(b["spdx"], 0) + 1
    out["reading_reports"] = {
        "root": rep["root"], "exists": rep["exists"], "dirs": rep["dirs"],
        "metas_loaded": len(metas), "missing_meta": rep["missing_meta"],
        "with_source_quality": sq_ok, "single_origin": sq_single, "cache_used": cached,
        "avg_independent_domains": round(domains_sum / sq_ok, 2) if sq_ok else None,
        "license_blocks": license_counts,
        "redistributable_items": sum(1 for k, n in license_counts.items() if license_info(k)["redistributable"] for _ in range(n)),
    }

    # 87: 단위 토큰 파싱 실데이터(DEEP-Q01 문장 + 설명)
    dqs = (deep.get("deep_questions") or [])
    if dqs:
        dq = dqs[0]
        conf = detect_unit_confusions(dq.get("stem") or "")
        expl = detect_unit_confusions(dq.get("explanation") or "")
        out["unit_scan"] = {
            "deep_q01_stem_quantities": len(parse_quantities(dq.get("stem") or "")),
            "deep_q01_stem_ok": conf["ok"],
            "deep_q01_explanation_ok": expl["ok"],
            "deep_q01_explanation_findings": expl["findings"][:3],
        }

    # 카탈로그 요약
    out["catalog"] = {
        "books": len(cat.get("books") or []),
        "chapters": sum(len(b.get("chapters") or []) for b in (cat.get("books") or [])),
        "generated_at": cat.get("generated_at"),
    }
    out["deep_pack"] = {
        "questions": len(deep.get("deep_questions") or []),
        "formula_checkcards": len(deep.get("formula_checkcards") or []),
        "generated_at": deep.get("generated_at"),
    }

    # 261228 슬롯3: 8대 구역 도서관 색인 매핑 정합 · 폴더 참조 정합(읽기 전용)
    if _zone_link_on():
        zcat_path = latest_zone_catalog_path()
        zcat = None
        if zcat_path and os.path.isfile(zcat_path):
            try:
                zcat = _load_json(zcat_path)
            except Exception:  # noqa: BLE001
                zcat = None
        zm = verify_zone_index_mapping(zcat)
        zm["path"] = zcat_path
        out["library_zone_index"] = zm
        out["folder_refs"] = audit_folder_refs(dashboard, reports_dir)
    return out


# ─────────────────────────────────────────────────────────────────────────────
# 자가검사 (--selftest) — stdlib only, 전 항목 PASS 여부
# ─────────────────────────────────────────────────────────────────────────────
def selftest(dashboard: str | None = None, reports_dir: str | None = None) -> dict:
    items = []

    def check(code, name, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"예외: {type(exc).__name__}: {exc}"
        items.append({"item": code, "name": name, "status": "PASS" if ok else "FAIL",
                      "detail": _short(detail, 240)})

    # 81·82
    def t_cite():
        quote = "한 번 틀려도 전체 돈의 2%만 깎이게 막아두면 다음 기회가 얼마든지 남아 있어요."
        w = make_work_ref("지텐", "포지션 사이징", publisher="퇴근후스쿨", year="2025", isbn="979-11-0000-0000-0")
        c = make_citation(w, quote=quote, page=52, chapter="Ch.05", paragraph=2)
        src = "앞 문단 ... " + quote.replace(" ", "  ") + " ... 뒤 문단"
        v1 = verify_citation(c, source_text=src)
        v2 = verify_citation(dict(c, quote=quote.replace("2%", "3%")), source_text=src)
        # 공백 정규화가 다르면 같은 해시
        c2 = make_citation(w, quote=quote.replace(" ", "\n  "), page=52, chapter="Ch.05", paragraph=2)
        same = c["quote_sha256"] == c2["quote_sha256"] and c["citation_id"] == c2["citation_id"]
        ok = v1["ok"] and (not v2["ok"]) and same and len(c["quote_sha256"]) == 64
        return ok, f"sha={c['quote_sha256'][:12]}… id={c['citation_id']} 원문일치={v1['ok']} 변조검출={not v2['ok']} 공백정규화동일={same}"
    check("81·82", "인용 식별자 + 원문 SHA-256 해시 연결", t_cite)

    # 83
    def t_dedupe():
        r = parse_source_refs("지텐 Ch.05 · 차분남 Ch.10")
        r2 = parse_source_refs("라오어 · 지텐 통합 주의보")
        g = independent_source_count(["지텐 Ch.05 · 차분남 Ch.10", "차분남 Ch.04", "지텐 거래량"])
        d = dedupe_claims([
            {"claim_id": "A", "sources": ["차분남 Ch.04", "지텐 Ch.05"]},
            {"claim_id": "B", "sources": ["차분남 Ch.04 · 볼린저"]},
            {"claim_id": "C", "sources": ["라오어 VR"]},
        ])
        ok = ([x["work"] for x in r] == ["지텐", "차분남"] and [x["work"] for x in r2] == ["라오어", "지텐"]
              and g["total_refs"] == 4 and g["independent"] == 2
              and d["naive_confirmations"] == 4 and d["distinct_origins"] == 3
              and len(d["shared_origin_pairs"]) == 1)
        return ok, f"지텐·차분남={len(r)} independent {g['total_refs']}→{g['independent']} claims {d['naive_confirmations']}→{d['distinct_origins']}"
    check("83", "독립 출처 중복 계산 차단", t_dedupe)

    # 84
    def t_validity():
        at = "2026-12-27T21:30:00+09:00"
        v1 = make_validity(valid_from="2026-12-20T00:00:00+09:00", reason="초판")
        v1c = supersede_claim(v1, "claim-v2", "2026-12-26T00:00:00+09:00", reason="정정 공시")
        v2 = make_validity(valid_from="2026-12-26T00:00:00+09:00", valid_until="2027-01-02T00:00:00+09:00", supersedes="claim-v1")
        chain = validate_validity_chain([
            {"claim_id": "claim-v1", "validity": v1c},
            {"claim_id": "claim-v2", "validity": v2},
        ])
        v_exp = make_validity(valid_from="2026-12-26T00:00:00+09:00", valid_until="2026-12-27T00:00:00+09:00")
        bad = validate_validity_chain([
            {"claim_id": "x", "validity": make_validity(valid_from="2026-12-01T00:00:00+09:00", valid_until="2026-12-10T00:00:00+09:00")},
            {"claim_id": "y", "validity": make_validity(valid_from="2026-12-05T00:00:00+09:00", valid_until="2026-12-20T00:00:00+09:00")},
        ])
        ok = (validity_state(v1c, at) == "superseded" and validity_state(v2, at) == "active"
              and validity_state(v_exp, at) == "expired" and chain["ok"] and not bad["ok"]
              and any(p["rule"] == "overlap" for p in bad["problems"]))
        return ok, f"v1={validity_state(v1c, at)} v2={validity_state(v2, at)} expired={validity_state(v_exp, at)} 겹침검출={not bad['ok']}"
    check("84", "정정 전/후 주장 유효기간", t_validity)

    # 87
    def t_units():
        good = compare_quantities("42.5조 원", "42500000000000원")
        bad = compare_quantities("42.5조 원", "4250000000원")
        bp = compare_quantities("10bp", "0.10%")
        bp_bad = compare_quantities("10bp", "1.0%")
        f1 = detect_unit_confusions("영업이익률 변화폭은 -1.25% 하락했다.")
        f2 = detect_unit_confusions("한·미 기준금리차 예시 (한국 3.00% - 미국 4.25%) -1.2500%p")
        f3 = detect_unit_confusions("매출 42.5조 원(4250000000원)")
        f4 = detect_unit_confusions("총 시드 1,000만 원, 허용 손실 2%(20만 원)일 때 손절 폭이 -10%인 종목은 최대 얼마까지 매수?")
        pp = pct_point_diff("3.00", "4.25")
        ok = (good["consistent"] and not bad["consistent"] and bp["consistent"] and not bp_bad["consistent"]
              and any(x["rule"] == "pct_diff_should_be_pctpoint" for x in f1["findings"])
              and f2["ok"] and any(x["rule"] == "scale_mismatch" for x in f3["findings"]) and f4["ok"]
              and pp == Decimal("-1.25") and ratio_to_bp(Decimal("-0.0010")) == Decimal("-10"))
        return ok, f"조↔원 {good['consistent']}/{bad['consistent']} bp↔% {bp['consistent']}/{bp_bad['consistent']} %p검출={not f1['ok']} {pp}%p"
    check("87", "원·백만원·%·bp 단위 혼동 검출", t_units)

    # 90
    def t_spdx():
        a = license_info("CC-BY-NC-4.0")
        b = license_info("MIT OR CC-BY-NC-4.0")
        c = license_info("NOASSERTION")
        d = license_info("Not-A-License")
        e = rights_block(None)
        g1 = redistribution_gate("CC-BY-NC-4.0", "commercial")
        g2 = redistribution_gate("CC-BY-SA-4.0", "share")
        ok = (a["valid"] and a["redistributable"] and not a["commercial_use"] and a["attribution_required"]
              and b["redistributable"] and b["commercial_use"] and not c["redistributable"]
              and not d["valid"] and e["action"].startswith("HOLD")
              and not g1["allowed"] and g2["allowed"] and "출처표시" in a["badge_ko"])
        return ok, f"CC-BY-NC={a['badge_ko']} | OR={b['badge_ko']} | 미확인={c['action']}"
    check("90", "SPDX 사용권·재배포 배지 스키마", t_spdx)

    # 95
    def t_calib():
        good = calibration_metrics([{"confidence": 80, "correct": True}] * 4 + [{"confidence": 80, "correct": False}] * 1)
        # 80% 자신감, 정답률 80% → ECE ~0, 과신 0
        over = calibration_metrics([{"confidence": 90, "correct": True}] * 5 + [{"confidence": 90, "correct": False}] * 5)
        low = calibration_metrics([{"confidence": 30, "correct": True}] * 3 + [{"confidence": 30, "correct": False}] * 2)
        ok = (good["ok"] and abs(good["ece"]) <= 0.05 and good["direction"] == "일치"
              and over["direction"] == "과신" and over["overconfidence"] > 0.3
              and low["direction"] == "과소"
              and good["brier"] < over["brier"] and over["grade"] == "재보정 필요")
        return ok, f"정렬 ECE={good['ece']} {good['direction']} / 과신 {over['overconfidence']} {over['grade']} / 과소 {low['direction']}"
    check("95", "자신감 vs 실제 정답률 일치도(ECE·Brier)", t_calib)

    # 96
    def t_recall():
        att = ([{"item_id": f"f{i}", "stage": "first", "hint_used": False, "correct": i < 4} for i in range(10)]
               + [{"item_id": f"h{i}", "stage": "after_hint", "hint_used": True, "correct": i < 8} for i in range(12)])
        r = recall_split(att)
        ok = (r["n_first"] == 10 and r["first_accuracy"] == 0.4 and r["n_hint"] == 12
              and abs(r["hint_accuracy"] - 0.6667) < 0.001 and r["hint_lift_pctp"] > 25)
        return ok, f"첫독립 {r['first_accuracy']} (n={r['n_first']}) vs 힌트후 {r['hint_accuracy']} (n={r['n_hint']}) lift={r['hint_lift_pctp']}%p"
    check("96", "첫 독립 회상 vs 힌트 후 정답률 분리", t_recall)

    # 100 (+ 실데이터 샘플)
    real = None
    try:
        real = load_library_data(dashboard)
    except Exception:  # noqa: BLE001
        real = None
    has_real = bool(real and real.get("chapters") and real.get("deep_pack"))

    def t_packet():
        if not has_real:
            return False, "실데이터(투자서재 chapters/deep_pack) 없음 — N100 에서만 재현 검증 가능"
        p1 = build_sample_packet("ch01", real)
        p2 = build_sample_packet("deep_q01", real)
        v1 = verify_knowledge_packet(p1)
        v2 = verify_knowledge_packet(p2)
        # 변조 검출: 기대값 바꾸면 실패해야 함
        bad = dict(p2, expected=dict(p2["expected"], value="-0.0020"))
        vb = verify_knowledge_packet(bad)
        ok = (v1["ok"] and v2["ok"] and not vb["ok"]
              and v1["reproduced"]["value"] == "2000000"
              and v2["reproduced"]["value"] == "-0.0010")
        return ok, f"ch01→{v1['reproduced']['value']}원 ok={v1['ok']} / deep_q01→{v2['reproduced']['value']}%p ok={v2['ok']} / 변조검출={not vb['ok']}"
    check("100", "지식 검증 패킷 스키마 + 실데이터 샘플 재현", t_packet)

    # 실데이터 전수 감사
    audit = None
    if has_real:
        try:
            audit = audit_real_data(dashboard, reports_dir)
        except Exception as exc:  # noqa: BLE001
            audit = {"error": f"{type(exc).__name__}: {exc}"}

    passed = sum(1 for i in items if i["status"] == "PASS")
    return {"ok": passed == len(items), "version": VERSION, "passed": passed, "total": len(items),
            "items": items, "audit": audit}


def _print_selftest(res: dict, as_json: bool = False) -> int:
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    print(f"reading_library_core v{res['version']} selftest — {res['passed']}/{res['total']} PASS")
    for it in res["items"]:
        print(f"  [{it['status']}] {it['item']:6s} {it['name']} — {it['detail']}")
    if res.get("audit") and "error" not in res["audit"]:
        a = res["audit"]
        ls = a.get("library_sources", {})
        rr = a.get("reading_reports", {})
        print(f"  [AUDIT] 서재 {ls.get('chapters_total')}장 · 출처 {ls.get('naive_refs')}→독립 {ls.get('independent_works')} "
              f"(중복 차단 {ls.get('duplicate_refs_blocked')}) · 독서리포트 {rr.get('metas_loaded')}건 "
              f"(source_quality {rr.get('with_source_quality')}·단일출처 {rr.get('single_origin')}·캐시 {rr.get('cache_used')})")
    return 0 if res.get("ok") else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="독서앱·투자서재 핵심 검증 팩 (81·82·83·84·87·90·95·96·100)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--audit-library", action="store_true")
    ap.add_argument("--verify-packet", metavar="FILE")
    ap.add_argument("--source-text", metavar="FILE")
    ap.add_argument("--emit-sample", choices=["ch01", "deep_q01", "both"])
    ap.add_argument("--dashboard", default=None)
    ap.add_argument("--reports", default=None)
    ap.add_argument("--out", default=None, help="쓰기 경로(지정한 새 경로만)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _print_selftest(selftest(args.dashboard, args.reports), args.json)
    if args.audit_library:
        res = audit_real_data(args.dashboard, args.reports)
        text = json.dumps(res, ensure_ascii=False, indent=1)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"wrote {args.out} ({len(text)}B)")
        else:
            print(text)
        return 0
    if args.verify_packet:
        pkt = _load_json(args.verify_packet)
        src = open(args.source_text, encoding="utf-8").read() if args.source_text else None
        res = verify_knowledge_packet(pkt, source_text=src)
        print(json.dumps(res, ensure_ascii=False, indent=1) if not args.json else json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.emit_sample:
        data = load_library_data(args.dashboard)
        kinds = ["ch01", "deep_q01"] if args.emit_sample == "both" else [args.emit_sample]
        for k in kinds:
            pkt = build_sample_packet(k, data)
            text = json.dumps(pkt, ensure_ascii=False, indent=1)
            if args.out:
                os.makedirs(args.out, exist_ok=True)
                path = os.path.join(args.out, f"knowledge_packet_sample_{k}.json")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
                print(f"wrote {path} ({len(text)}B) verify_ok={verify_knowledge_packet(pkt)['ok']}")
            else:
                print(text)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
