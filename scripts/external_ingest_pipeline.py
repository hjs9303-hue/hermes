#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""external_ingest_pipeline.py — 0토큰 외부 유입 → 무료 3줄 요약 → pgvector/Meili 색인
                                   + 제미나이_함 회신 → 지원팀 요약·티켓 초안 폐루프.

무엇을 하나
  1) 유입(ingest)
     - 텔레그램: ~/.hermes/data/tg_realtime.jsonl (새 줄만, chat 별 묶음) → 3줄 요약 → 색인
     - 카페·스레드: ~/.hermes/data/zero_reports/social_compound/raw/*.md (새 파일만) → 3줄 요약 → 색인
     - 중요메일: ~/.hermes/state/mail.json 의 pending / ~/.hermes/data/mail_ingest.jsonl (있을 때만)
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
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timedelta
from typing import Any

SCRIPTS = pathlib.Path("/home/fred9303/.hermes/scripts")
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

HOME = pathlib.Path("/home/fred9303")
HERMES = HOME / ".hermes"
STATE_PATH = HERMES / "state" / "external_ingest_state.json"
TRIAGE_PATH = HERMES / "state" / "gemini_reply_triage.json"

TG_REALTIME = HERMES / "data" / "tg_realtime.jsonl"
TG_REALTIME_NAS = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/tg_realtime.jsonl")
SOCIAL_RAW = HERMES / "data" / "zero_reports" / "social_compound" / "raw"
MAIL_JSON = HERMES / "state" / "mail.json"
MAIL_JSONL = HERMES / "data" / "mail_ingest.jsonl"
GEMINI_BOX = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")

SOURCE_TAG = "external_ingest"
SCHEMA_STATE = "external_ingest.v1"
SCHEMA_TRIAGE = "gemini_reply_triage.v1"

# 한 회차 상한(무료 LLM 호출·색인 부하를 15분 주기에 맞게 묶는다)
DEFAULT_LIMIT_TG = 3
DEFAULT_LIMIT_SOCIAL = 4
DEFAULT_LIMIT_MAIL = 2
DEFAULT_LIMIT_GEMINI = 3
MAX_LLM_CALLS = 8
TG_MIN_CHARS = 60
SOCIAL_MIN_CHARS = 60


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

    def take(self) -> bool:
        if not self.use_llm or self.left <= 0:
            return False
        self.left -= 1
        return True


def summarize_text(text: str, budget: _Budget) -> tuple[str, str]:
    """(요약, 출처). 무료 LLM 실패 시 로컬 발췌 폴백."""
    if budget.take():
        try:
            import free_llm_helper

            s = (free_llm_helper.summarize_3lines(str(text or "")[:2000], public_data=False) or "").strip()
            if len(s) >= 15:
                return s, "free_llm_helper"
        except Exception:
            pass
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


# ───────────────────────── 색인(pgvector + Meili) ─────────────────────────
def index_docs(docs: list[dict]) -> dict:
    """문서들을 Meili(auto_digest) + pgvector(doc_embeddings, source=external_ingest)에 넣는다."""
    out = {"indexed": 0, "meili_ok": 0, "meili_fail": 0, "errors": []}
    if not docs:
        return out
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
                    })
                    out["meili_ok"] += 1
                except Exception as e:
                    out["meili_fail"] += 1
                    out["errors"].append(f"meili:{d['doc_id']}: {type(e).__name__}: {str(e)[:100]}")
            embed_src = f"{d['title']}\n{d['summary']}\n{d['text'][:6000]}"
            meta = dict(d.get("meta") or {})
            meta.update({"summary": d["summary"], "summary_source": d["summary_src"],
                         "kind": d["kind"], "ts": ts})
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


def run_ingest(args, state: dict) -> dict:
    budget = _Budget(MAX_LLM_CALLS, use_llm=(not args.no_llm and not args.dry_run))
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

    res: dict[str, Any] = {"ok": True, "dry_run": bool(args.dry_run), "collected": per, "docs": len(docs)}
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


def triage_text(text: str) -> dict:
    """문서 앞부분 → {summary_3, ticket_drafts, llm_source}."""
    excerpt = (text or "")[:3500]
    try:
        import free_llm_helper

        res = free_llm_helper.call_role_detail("role-2", _TRIAGE_PROMPT + excerpt, max_tokens=900)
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


def run_gemini(args, triage: dict) -> dict:
    _ensure_nas_mounted()
    box = GEMINI_BOX
    out: dict[str, Any] = {"ok": True, "dry_run": bool(args.dry_run), "box": str(box)}
    if not box.exists():
        out["ok"] = False
        out["error"] = "gemini_box_not_found"
        return out
    try:
        files = sorted(box.glob("REPLY_*.md"), key=lambda p: p.stat().st_mtime)
    except OSError as e:
        out["ok"] = False
        out["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return out
    files = [f for f in files if f.name and not f.name.endswith(".md.md")]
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
    pending: list[pathlib.Path] = []
    if args.force_file:
        for f in files:
            if f.name == args.force_file or f.stem == args.force_file:
                pending = [f]
                break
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
        except OSError as e:
            out.setdefault("errors", []).append(f"{f.name}: {type(e).__name__}")
            continue
        sha = hashlib.sha256(raw).hexdigest()
        prev = processed.get(f.name) or {}
        if prev.get("sha256") == sha and prev.get("status") == "triaged" and not args.force_file:
            processed[f.name] = {**prev, "status": "triaged"}
            continue
        if len(raw) == 0:
            processed[f.name] = {"sha256": sha, "size": 0, "mtime": int(f.stat().st_mtime),
                                 "status": "empty", "triaged_at": _now()}
            continue
        text = raw.decode("utf-8", errors="replace")
        if args.dry_run:
            res = _local_triage(text)
            res["llm_source"] = "dry_run_local"
        elif args.no_llm:
            res = _local_triage(text)
            res["llm_source"] = "local_fallback"
        else:
            res = triage_text(text)
        rec = {
            "sha256": sha,
            "size": len(raw),
            "mtime": int(f.stat().st_mtime),
            "status": "triaged",
            "triaged_at": _now(),
            "llm_source": res.get("llm_source"),
            "summary_3": res.get("summary_3") or [],
            "ticket_drafts": res.get("ticket_drafts") or [],
        }
        processed[f.name] = rec
        triaged.append({"file": f.name, **{k: rec[k] for k in ("summary_3", "ticket_drafts", "llm_source")}})

    out["triaged"] = len(triaged)
    out["items"] = triaged
    out["total_seen"] = len(processed)
    if not args.dry_run:
        triage.setdefault("stats", {})["last_run_at"] = _now()
        triage["stats"]["last_run_new"] = len(triaged)
        triage["stats"]["triaged_total"] = sum(
            1 for r in processed.values() if isinstance(r, dict) and r.get("status") == "triaged"
        )
        triage["source_dir"] = str(box)
        save_triage(triage)
    return out


# ───────────────────────── main ─────────────────────────
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="외부 유입 3줄 요약·pgvector 색인 + 제미나이 회신 트리아지")
    ap.add_argument("--mode", choices=["ingest", "gemini", "all"], default="all")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit-tg", type=int, default=DEFAULT_LIMIT_TG)
    ap.add_argument("--limit-social", type=int, default=DEFAULT_LIMIT_SOCIAL)
    ap.add_argument("--limit-mail", type=int, default=DEFAULT_LIMIT_MAIL)
    ap.add_argument("--limit-gemini", type=int, default=DEFAULT_LIMIT_GEMINI)
    ap.add_argument("--force-file", default=None, help="제미나이_함 회신 1건 강제 재분석(파일명)")
    ap.add_argument("--no-bootstrap", action="store_true", help="첫 실행 기준선 채우기 생략")
    args = ap.parse_args(argv)

    has_error = False
    result: dict[str, Any] = {"ts": _now(), "mode": args.mode, "dry_run": bool(args.dry_run)}

    if args.mode in ("ingest", "all"):
        state = load_state()
        work = copy.deepcopy(state) if args.dry_run else state
        try:
            r = run_ingest(args, work)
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

    if args.mode in ("gemini", "all"):
        triage = load_triage()
        work_t = copy.deepcopy(triage) if args.dry_run else triage
        try:
            tr = run_gemini(args, work_t)
            result["gemini"] = tr
            if not tr.get("ok", True):
                has_error = True
        except Exception as e:
            has_error = True
            result["gemini"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        parts = []
        ing = result.get("ingest") or {}
        if ing:
            c = ing.get("collected") or {}
            ix = ing.get("index") or {}
            parts.append(
                "ingest: 새 유입 tg=%s social=%s mail=%s → 색인 %s건(Meili %s/%s)%s"
                % (c.get("telegram"), c.get("social"), c.get("mail"), ix.get("indexed", 0),
                   ix.get("meili_ok", 0), ix.get("meili_ok", 0) + ix.get("meili_fail", 0),
                   " [DRY]" if args.dry_run else "")
            )
        gm = result.get("gemini") or {}
        if gm:
            parts.append(
                "gemini: 회신 %s건 중 새 %s건 분석(누적 %s건)%s"
                % (gm.get("files_found"), gm.get("triaged"), gm.get("total_seen"),
                   " [DRY]" if args.dry_run else "")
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
