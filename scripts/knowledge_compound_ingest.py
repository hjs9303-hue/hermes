#!/usr/bin/env python3
"""knowledge_compound_ingest.py — 4종 지식 API(ChatPDF·Anara·Recall·SciSpace) 지식 복리 입구 (261219-884)

무엇을 하나
  환경변수에 키가 있는 서비스만 호출해 논문 검색(Anara)·논문 검색/설명(SciSpace)·PDF 질문(ChatPDF)·
  저장소 검색(Recall) 결과를 모아 ① 핵심 요약 3줄 ② OX·문항 초안 ③ 지식카드 1장으로 만들고
  공유/조사지도/ 에 1장 저장한다. 필요 시 study-app OX 초안·후속 티켓을 연결한다.

키 규칙 (절대)
  키는 환경변수 ANARA_API_KEY · RECALL_API_KEY · CHATPDF_API_KEY · SCISPACE_API_KEY 에서만 읽는다.
  (피클1 vault 가 환경변수로 주입하는 방식과 호환 — 파일에 적지 않고, 화면·로그·문서에 값을 찍지 않는다.)
  키가 없는 서비스는 조용히 skip하고 종료 코드는 0이다.
  선택: KNOWLEDGE_COMPOUND_ENV_FILE 또는 --env-file 로 KEY=VALUE 파일을 주입받을 수 있다(환경변수가 우선).

사용
  python3 knowledge_compound_ingest.py --dry-run                 # 키 유무·계획만 (저장·호출 없음)
  python3 knowledge_compound_ingest.py --dry-run --sample        # 샘플로 생성·레시피-8 검수 시연(저장 없음)
  python3 knowledge_compound_ingest.py --topic "..." --query "..." [--pdf-url ...] [--question "..."] [--ticket ...]
  python3 knowledge_compound_ingest.py --self-test               # /tmp 격리 자가검증

무료 사용량 원칙: Anara type=instant 가 가장 싸다, SciSpace 검색은 회당 과금, ChatPDF 는 PDF 추가 1회.
  NAS 원본 PDF 는 절대 올리지 않는다 — --pdf-url 은 공개 http(s) 주소만 받는다.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

HOME = pathlib.Path.home()
SHARE_DEFAULT = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
KST = datetime.timezone(datetime.timedelta(hours=9))

# (서비스키, 표시이름, 환경변수, 역할)
SERVICES = (
    ("anara", "Anara", "ANARA_API_KEY", "논문 검색"),
    ("scispace", "SciSpace", "SCISPACE_API_KEY", "논문 검색·설명"),
    ("chatpdf", "ChatPDF", "CHATPDF_API_KEY", "PDF 질문"),
    ("recall", "Recall", "RECALL_API_KEY", "저장소 검색"),
)
ENV_KEYS = {svc: env for svc, _, env, _ in SERVICES}
LABELS = {svc: name for svc, name, _, _ in SERVICES}
ROLES = {svc: role for svc, _, _, role in SERVICES}

API = {
    "anara": "https://api.anara.com/v1/search",
    "scispace_base": "https://api.scispace.com/v1",
    "scispace_version": "2026-10-19",
    "chatpdf_base": "https://api.chatpdf.com/v1",
    "recall_base": "https://backend.recall.it/api/v1",
}
USER_AGENT = "pickle4-knowledge-compound/1.0"
CONSOLE_NAME = "pickle_2"


# ---------------------------------------------------------------- 시간·문자 유틸
def now_kst() -> datetime.datetime:
    return datetime.datetime.now(KST)


def now_iso() -> str:
    return now_kst().isoformat(timespec="seconds")


def _norm(s) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


_SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+|\n+")
_LEAD_RE = re.compile(r"^[\s\-•*·\d①-⑳.)]+")


def split_sentences(text, lo=12, hi=170):
    out = []
    for part in _SENT_SPLIT.split(str(text or "")):
        s = _LEAD_RE.sub("", part).strip()
        s = re.sub(r"[ \t]+", " ", s)
        if lo <= len(s) <= hi:
            out.append(s)
    return out


# ---------------------------------------------------------------- 키 처리 (값은 절대 출력하지 않는다)
def parse_env_file(path):
    out = {}
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_keys(env_file=None):
    """환경변수 우선, 없으면 주입 파일(KNOWLEDGE_COMPOUND_ENV_FILE 또는 --env-file)."""
    f = env_file or os.environ.get("KNOWLEDGE_COMPOUND_ENV_FILE") or ""
    file_vals = parse_env_file(f) if f else {}
    keys = {}
    for svc, env_name in ENV_KEYS.items():
        v = os.environ.get(env_name) or file_vals.get(env_name) or ""
        keys[svc] = v.strip()
    return keys


def redact(text, keys):
    """혹시 섞여 들어온 키 값이 있으면 [REDACTED] 로 가린다."""
    if text is None:
        return text
    s = str(text)
    for v in keys.values():
        if v and len(v) >= 6 and v in s:
            s = s.replace(v, "[REDACTED]")
    return s


def key_report(keys):
    """이름과 유무만 — 값은 찍지 않는다."""
    return " · ".join(f"{LABELS[svc]}={'set' if keys.get(svc) else 'unset'}" for svc, *_ in SERVICES)


# ---------------------------------------------------------------- HTTP
def http_json(method, url, headers=None, payload=None, timeout=45):
    hdrs = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if headers:
        hdrs.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="replace")
            body = json.loads(raw) if raw.strip() else {}
            return {"ok": 200 <= r.status < 300, "status": r.status, "body": body, "error": ""}
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", errors="replace")[:200].replace("\n", " ")
        except Exception:
            detail = ""
        return {"ok": False, "status": e.code, "body": None, "error": f"HTTP {e.code} {detail}".strip()}
    except Exception as e:  # timeout, DNS, TLS ...
        return {"ok": False, "status": None, "body": None, "error": f"{type(e).__name__}: {str(e)[:160]}"}


def _result(svc, status, reason="", summary=None, sources=None, detail=""):
    return {"service": svc, "label": LABELS[svc], "status": status, "reason": reason,
            "summary": summary or [], "sources": sources or [], "detail": detail}


def _first_list(body, keys):
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for k in keys:
            v = body.get(k)
            if isinstance(v, list):
                return v
    return []


# ---------------------------------------------------------------- 4종 어댑터
def call_anara(key, params, timeout=45):
    query = (params.get("query") or params.get("topic") or "").strip()
    if not query:
        return _result("anara", "skipped", "검색어(--query) 없음")
    url = os.environ.get("ANARA_API_URL") or API["anara"]
    r = http_json("POST", url, headers={"Authorization": f"Bearer {key}"},
                  payload={"query": query, "maxResults": int(params.get("max_results") or 5), "type": "instant"},
                  timeout=timeout)
    if not r["ok"]:
        return _result("anara", "error", r["error"])
    body = r.get("body") or {}
    papers = body.get("papers") if isinstance(body, dict) else []
    summary, sources = [], []
    for p in (papers or [])[:5]:
        if not isinstance(p, dict):
            continue
        title = str(p.get("title") or "").strip()
        if not title:
            continue
        year = p.get("year") or ""
        authors = p.get("authors") or []
        a1 = ", ".join(str(x) for x in authors[:2]) + (" 외" if len(authors) > 2 else "")
        line = title + (f" ({year})" if year else "") + (f" — {a1}" if a1 else "")
        ab = str(p.get("abstract") or "").strip()
        if ab:
            line += f": {ab[:160]}"
        summary.append(line)
        sources.append({"title": title, "year": year,
                        "url": ("https://doi.org/" + str(p.get("doi"))) if p.get("doi") else "",
                        "id": str(p.get("id") or "")})
    charge = (body.get("charge") or {}) if isinstance(body, dict) else {}
    detail = f"papers {len(papers or [])}"
    if charge.get("costMicroUsd") is not None:
        try:
            detail += f" · cost ${float(charge.get('costMicroUsd') or 0) / 1e6:.4f}"
        except Exception:
            pass
    return _result("anara", "ok", summary=summary, sources=sources, detail=detail)


def call_scispace(key, params, timeout=45):
    query = (params.get("query") or params.get("topic") or "").strip()
    if not query:
        return _result("scispace", "skipped", "검색어(--query) 없음")
    base = (os.environ.get("SCISPACE_BASE_URL") or API["scispace_base"]).rstrip("/")
    version = os.environ.get("SCISPACE_VERSION") or API["scispace_version"]
    r = http_json("POST", base + "/search", headers={"api-key": key, "SciSpace-Version": version},
                  payload={"query": query, "entity_type": "paper", "page": 1,
                           "page_size": int(params.get("max_results") or 5)}, timeout=timeout)
    if not r["ok"]:
        return _result("scispace", "error", r["error"])
    body = r.get("body") or {}
    rows = _first_list(body, ("data", "results", "papers"))
    summary, sources = [], []
    for p in rows[:5]:
        if not isinstance(p, dict):
            continue
        title = str(p.get("title") or "").strip()
        if not title:
            continue
        year = p.get("year") or ""
        journal = p.get("journal") if isinstance(p.get("journal"), dict) else {}
        jname = str(journal.get("name") or p.get("venue") or "").strip()
        line = title + (f" ({year})" if year else "") + (f" — {jname}" if jname else "")
        ab = str(p.get("abstract") or "").strip()
        if ab:
            line += f": {ab[:160]}"
        summary.append(line)
        url = str(p.get("open_access_url") or "")
        if not url and p.get("doi"):
            url = "https://doi.org/" + str(p.get("doi"))
        sources.append({"title": title, "year": year, "url": url, "id": str(p.get("id") or "")})
    total = body.get("total") if isinstance(body, dict) else None
    return _result("scispace", "ok", summary=summary, sources=sources,
                   detail=f"papers {len(rows)}" + (f" / total {total}" if total is not None else ""))


def call_chatpdf(key, params, timeout=60):
    pdf_url = (params.get("pdf_url") or "").strip()
    source_id = (params.get("pdf_source_id") or "").strip()
    question = (params.get("question") or params.get("topic") or "이 문서의 핵심 내용을 3줄로 정리해 주세요.").strip()
    base = (os.environ.get("CHATPDF_BASE_URL") or API["chatpdf_base"]).rstrip("/")
    headers = {"x-api-key": key}
    if not source_id:
        if not pdf_url:
            return _result("chatpdf", "skipped", "공개 PDF URL(--pdf-url) 또는 source id 없음")
        if not re.match(r"^https?://", pdf_url):
            # NAS/로컬 원본은 밖으로 올리지 않는다
            return _result("chatpdf", "skipped", "공개 http(s) URL 만 허용 — NAS/로컬 PDF 는 올리지 않음")
        r = http_json("POST", base + "/sources/add-url", headers=headers, payload={"url": pdf_url}, timeout=timeout)
        if not r["ok"]:
            return _result("chatpdf", "error", r["error"])
        source_id = str((r.get("body") or {}).get("sourceId") or "").strip()
        if not source_id:
            return _result("chatpdf", "error", "add-url 응답에 sourceId 없음")
    r = http_json("POST", base + "/chats/message", headers=headers,
                  payload={"sourceId": source_id, "referenceSources": True,
                           "messages": [{"role": "user", "content": question}]}, timeout=timeout)
    if not r["ok"]:
        return _result("chatpdf", "error", r["error"])
    body = r.get("body") or {}
    content = str(body.get("content") or "").strip()
    refs = [x.get("pageNumber") for x in (body.get("references") or [])
            if isinstance(x, dict) and x.get("pageNumber")]
    summary = split_sentences(content, lo=6, hi=200)[:6] or ([content[:200]] if content else [])
    title = f"PDF: {pdf_url or source_id}"
    detail = "PDF 질문 성공" + (f" · 쪽 {refs}" if refs else "")
    return _result("chatpdf", "ok", summary=summary,
                   sources=[{"title": title, "url": pdf_url, "pages": refs}], detail=detail)


def call_recall(key, params, timeout=45):
    query = (params.get("query") or params.get("topic") or "").strip()
    if not query:
        return _result("recall", "skipped", "검색어(--query) 없음")
    base = (os.environ.get("RECALL_BASE_URL") or API["recall_base"]).rstrip("/")
    url = base + "/search?" + urllib.parse.urlencode({"q": query, "mode": "focused"})
    r = http_json("GET", url, headers={"Authorization": f"Bearer {key}"}, timeout=timeout)
    if not r["ok"]:
        return _result("recall", "error", r["error"])
    body = r.get("body") or {}
    rows = _first_list(body, ("results", "chunks", "items", "cards", "data"))
    summary, sources = [], []
    for it in rows[:5]:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or it.get("card_title") or "").strip()
        snip = str(it.get("text") or it.get("chunk") or it.get("content") or it.get("snippet") or "").strip()
        snip = re.sub(r"\s+", " ", snip)[:200]
        line = (title + " — " if title else "") + snip
        if line.strip():
            summary.append(line.strip())
        if title or it.get("source_url") or it.get("url"):
            sources.append({"title": title or "Recall 카드", "url": str(it.get("source_url") or it.get("url") or ""),
                            "id": str(it.get("card_id") or it.get("id") or "")})
    return _result("recall", "ok", summary=summary, sources=sources, detail=f"results {len(rows)}")


ADAPTERS = {"anara": call_anara, "scispace": call_scispace, "chatpdf": call_chatpdf, "recall": call_recall}


def run_services(keys, params, dry_run=False, timeout=45):
    """키 있는 서비스만 호출. 키 없으면 skipped. dry-run 이면 호출 계획만(planned)."""
    results = {}
    for svc, _label, env_name, _role in SERVICES:
        key = keys.get(svc, "")
        if not key:
            results[svc] = _result(svc, "skipped", f"{env_name} 없음")
            continue
        if dry_run:
            results[svc] = _result(svc, "planned", "dry-run: 호출 계획만")
            continue
        try:
            results[svc] = ADAPTERS[svc](key, params, timeout=timeout)
        except Exception as e:
            results[svc] = _result(svc, "error", f"{type(e).__name__}: {str(e)[:140]}")
    return results


# ---------------------------------------------------------------- 생성 (0원 규칙)
STOPWORDS = {
    "있습니다", "합니다", "이라고", "에서는", "그리고", "때문에", "같은", "저는", "대한", "통해",
    "경우", "따르면", "한다", "된다", "이다", "있다", "한다는", "위해", "에서", "으로", "하는",
    "것을", "수가", "등을", "및", "또는", "대해", "따라", "이런", "그런", "어떤", "모든",
    "가운데", "뜻한다", "뜻은", "때", "것", "수", "등", "위", "점", "면",
}
_JOSA_TAIL = re.compile(r"(에서는|으로는|으로|에서|에게|부터|까지|보다|처럼|이랑|하고|이나|이든|에는|에도|와|과|은|는|이|가|을|를|의|에|로|도|만)$")
_BAD_TAILS = ("한다", "된다", "이다", "있다", "없다", "하다", "되다", "하는", "되는", "해서", "되어",
              "습니", "다", "한", "된", "인", "을", "를")


def collect_claims(results):
    """성공한 서비스의 요약 문장을 claim 목록으로."""
    claims, seen = [], set()
    for svc, _label, _env, _role in SERVICES:
        r = results.get(svc) or {}
        if r.get("status") != "ok":
            continue
        for line in r.get("summary") or []:
            for s in split_sentences(line):
                n = _norm(s)
                if not n or n in seen:
                    continue
                seen.add(n)
                claims.append({"text": s, "service": r.get("label") or LABELS[svc]})
    return claims


def make_ox_items(claims, date_compact, cap=14):
    """문장 그대로 O + 숫자 바꿈 X (yt_quiz 와 같은 0원 규칙)."""
    items, seen = [], set()
    def add(q, ans, why, src):
        n = _norm(q)
        if not n or n in seen:
            return
        seen.add(n)
        items.append({"id": f"kc-{date_compact}-{len(items) + 1:03d}", "kind": "ox", "q": q,
                      "choices": [], "answer": ans, "explain": why, "source": src})
    for c in claims:
        if len(items) >= cap:
            break
        t = c["text"]
        add(t, "O", "원문 그대로", c["service"])
        m = re.search(r"(\d+)", t)
        if m and len(items) < cap:
            n0 = int(m.group(1))
            q = t[:m.start(1)] + str(n0 + 1) + t[m.end(1):]
            add(q, "X", f"숫자 {n0}→{n0 + 1} 바꿈", c["service"])
    return items


def _keyword(tok):
    """토큰 하나에서 조사 꼬리를 떼고 용언 꼬리는 버린다."""
    w = _JOSA_TAIL.sub("", tok)
    if len(w) < 2:
        w = tok
    if w in STOPWORDS or len(w) < 2:
        return ""
    if w.endswith(_BAD_TAILS):
        return ""
    return w


def make_cards(claims, cap=8):
    words = collections.Counter()
    for c in claims:
        for tok in re.findall(r"[가-힣]{2,12}", c["text"]):
            w = _keyword(tok)
            if w:
                words[w] += 1
    cards, seen = [], set()
    for w, _n in words.most_common(60):
        for c in claims:
            if w in c["text"] and w not in seen:
                cards.append({"front": w, "back": c["text"][:160], "source": c["service"]})
                seen.add(w)
                break
        if len(cards) >= cap:
            break
    return cards


def pick_summary_lines(claims, n=3):
    lines = []
    for c in claims:
        if c["text"] not in lines:
            lines.append(c["text"])
        if len(lines) >= n:
            break
    if not lines:
        lines = ["(수집된 결과 없음 — 키 설정 후 다시 실행)"]
    return lines


# ---------------------------------------------------------------- 레시피-8 · 0원 문항 전수 검수
_CIRCLED = {"①": 1, "②": 2, "③": 3, "④": 4, "⑤": 5}
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _answer_ok(ans, n):
    """4지선다 정답: ①~④(1부터) 또는 0~3(0부터) / 1~4 를 모두 허용하되 범위 밖은 오류."""
    if isinstance(ans, bool) or ans is None:
        return False
    if isinstance(ans, int):
        return 0 <= ans <= n
    s = str(ans).strip()
    if not s:
        return False
    if s[0] in _CIRCLED:
        return 1 <= _CIRCLED[s[0]] <= n
    if s.isdigit():
        v = int(s)
        return 0 <= v <= n
    return False


def recipe8_review(items, expected_total=None):
    """레시피-8 · 공부문항 0원 전수검수 (보기4·정답·중복·깨진문자·문항수)."""
    errors = collections.Counter()
    stems = collections.defaultdict(list)
    for i, it in enumerate(items or [], 1):
        iid = str(it.get("id") or f"#{i}")
        kind = str(it.get("kind") or "").strip().lower()
        q = str(it.get("q") or it.get("question") or "").strip()
        ans = it.get("answer")
        choices = it.get("choices")
        is_ox = kind == "ox" or (not choices and str(ans or "").strip() in ("O", "X"))
        blob = q + " " + " ".join(str(c) for c in (choices or [])) + " " + str(it.get("explain") or "")
        if not q:
            errors["문항_본문_누락"] += 1
        if is_ox:
            if str(ans or "").strip() not in ("O", "X"):
                errors["OX_정답_오류"] += 1
        else:
            if not isinstance(choices, list) or len(choices) != 4:
                errors["보기_4개_아님"] += 1
            else:
                if any(not str(c).strip() for c in choices):
                    errors["빈_보기"] += 1
                if len({_norm(c) for c in choices}) != 4:
                    errors["보기_중복"] += 1
            if not _answer_ok(ans, 4 if isinstance(choices, list) else 0):
                errors["정답_오류"] += 1
        if "\u22ef" in blob:
            errors["깨진문자_⋯"] += 1
        if "\ufffd" in blob:
            errors["깨진문자_U+FFFD"] += 1
        if _CTRL_RE.search(blob):
            errors["제어문자"] += 1
        nq = _norm(q)
        if nq:
            stems[nq].append(iid)
    dup = sum(1 for v in stems.values() if len(v) > 1)
    if dup:
        errors["지문_중복"] += dup
    if expected_total is not None and len(items or []) != expected_total:
        errors["문항수_불일치"] += 1
    total_err = sum(errors.values())
    detail = ", ".join(f"{k} {v}" for k, v in errors.items())
    line = f"문항 {len(items or [])} · 오류 {total_err}" + (f" ({detail})" if total_err else "")
    return {"ok": total_err == 0, "total": len(items or []), "errors": dict(errors), "line": line}


# ---------------------------------------------------------------- 카드 렌더·저장
def _status_kr(r):
    st = r.get("status")
    if st == "ok":
        return f"성공({r.get('detail') or len(r.get('summary') or [])})"
    if st == "skipped":
        return f"skip({r.get('reason') or '키 없음'})"
    if st == "planned":
        return "예정(dry-run)"
    if st == "error":
        return f"오류({r.get('reason')})"
    return str(st)


def slugify(topic):
    s = re.sub(r"[^\w가-힣]+", "_", str(topic)).strip("_")
    return (s[:40] or "지식카드")


def render_card(topic, ticket, date_str, results, summary_lines, questions, cards, review):
    w = [f"# 지식카드 · {topic} ({ticket})", ""]
    w.append(f"- 만든 날: {date_str} · 만든 주체: {CONSOLE_NAME} (knowledge_compound_ingest.py)")
    w.append("- 원천: " + " · ".join(f"{r['label']} {_status_kr(r)}" for r in results.values()))
    w.append(f"- 레시피-8 0원 문항 검수: {review['line']}")
    w.append("")
    w.append("## 핵심 요약 (3줄)")
    for i, line in enumerate(summary_lines, 1):
        w.append(f"{i}. {line}")
    w.append("")
    w.append(f"## OX·문항 초안 ({len(questions)}문항)")
    if not questions:
        w.append("- (초안 없음)")
    for i, it in enumerate(questions, 1):
        if str(it.get("kind") or "").lower() == "ox":
            w.append(f"{i}. [OX] {it['q']} → 정답 **{it['answer']}** · {it.get('explain', '')} · 출처: {it.get('source', '')}")
        else:
            ch = " | ".join(str(c) for c in (it.get("choices") or []))
            w.append(f"{i}. [4지선다] {it['q']} / {ch} → 정답 **{it.get('answer', '')}** · 출처: {it.get('source', '')}")
    w.append("")
    w.append("## 지식카드 (앞면 → 뒷면)")
    if not cards:
        w.append("- (카드 없음)")
    for c in cards:
        w.append(f"- **{c['front']}** → {c['back']} · 출처: {c.get('source', '')}")
    w.append("")
    w.append("## 출처")
    src_lines = []
    for r in results.values():
        for s in (r.get("sources") or [])[:5]:
            title = s.get("title") or ""
            url = s.get("url") or ""
            src_lines.append(f"- {r['label']}: {title}" + (f" — {url}" if url else ""))
    w.extend(src_lines or ["- (수집된 출처 없음)"])
    w.append("")
    w.append("## 다음")
    w.append("- 이 파일은 초안이다. study-app 반영은 레시피-8 검수 0오류일 때만 별도 단계로 한다.")
    w.append("- 다시 만들기: `python3 ~/.hermes/scripts/knowledge_compound_ingest.py --topic ... --query ... --ticket ...`")
    w.append("")
    return "\n".join(w)


def save_card(card_md, topic, date_str, out_root, ticket="", dry_run=False):
    d = pathlib.Path(out_root) / "조사지도"
    stem = f"{date_str}_지식복리_{slugify(topic)}"
    path = d / f"{stem}.md"
    if path.exists():
        try:
            old = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            old = ""
        if ticket and ticket not in old:
            path = d / f"{stem}_{ticket}.md"
    if dry_run:
        return {"path": str(path), "written": False}
    d.mkdir(parents=True, exist_ok=True)
    path.write_text(card_md, encoding="utf-8")
    return {"path": str(path), "written": True}


def study_ox_draft(topic, ticket, date_str, items, review):
    """레시피-8 통과(0 오류)일 때만 study_ox 호환 초안(set) — 라이브 study_ox.json 은 건드리지 않는다."""
    if not review.get("ok"):
        return None
    ox = [it for it in items if str(it.get("kind") or "").lower() == "ox"]
    if not ox:
        return None
    compact = date_str.replace("-", "")
    qs = []
    for i, it in enumerate(ox, 1):
        qs.append({"id": f"kc-{compact}-{(ticket or 'x').replace('-', '')}-{i}", "no": i,
                   "q": it["q"], "a": it["answer"], "why": it.get("explain", "")})
    return {"schema": "study_ox/v1", "generated_at": now_iso(),
            "generator": f"knowledge_compound_ingest.py · {CONSOLE_NAME}",
            "purpose": f"지식복리 초안 — {topic} ({ticket})",
            "review": review["line"],
            "sets": [{"key": f"kc-{compact}", "title": f"지식복리 · {topic[:30]}", "subject": "machine",
                      "count": len(qs), "source": f"조사지도 지식카드 ({ticket})", "questions": qs}]}


def save_study_draft(draft, topic, date_str, out_root, dry_run=False):
    d = pathlib.Path(out_root) / "지식창고" / "study_ox_drafts"
    path = d / f"{date_str}_지식복리_{slugify(topic)}.study_ox.json"
    if dry_run:
        return {"path": str(path), "written": False}
    d.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"path": str(path), "written": True}


def followup_ticket_plan(topic, ticket, card_path, review, out_root):
    title = f"[지식복리 후속] {str(topic)[:40]} 지식카드 검토·study-app 반영"
    content = (f"원천 지식카드: {card_path}\n레시피-8 검수: {review['line']}\n"
               f"원 티켓: {ticket}\n확인 뒤 study_ox 초안 연결 여부 결정.")
    qb = HOME / ".hermes" / "scripts" / "queue_board.py"
    cmd = [sys.executable, str(qb), "add", "--title", title, "--owner", "any", "--priority", "2",
           "--source", "knowledge_compound_ingest", "--content", content, "--file", str(card_path)]
    return cmd


def create_followup_ticket(cmd, dry_run=False, timeout=120):
    if dry_run:
        return {"planned": True, "cmd": cmd, "id": ""}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        m = re.search(r"\b(\d{6}-[A-Za-z0-9]+)\b", out) or re.search(r"(\d{6}-\w+)", out)
        return {"planned": False, "rc": p.returncode, "id": m.group(1) if m else "", "out": out[:300]}
    except Exception as e:
        return {"planned": False, "rc": -1, "id": "", "out": f"{type(e).__name__}: {e}"}


def survey_ingest(topic, ticket, results, summary_lines, card_path, keys):
    """기존 4종 자동적재 입구(survey_tool_ingest)와 호환 — 성공한 도구만 3줄 적재."""
    try:
        if str(HOME / ".hermes" / "scripts") not in sys.path:
            sys.path.insert(0, str(HOME / ".hermes" / "scripts"))
        import survey_tool_ingest  # type: ignore
    except Exception:
        return []
    out = []
    for svc, label, _env, _role in SERVICES:
        r = results.get(svc) or {}
        if r.get("status") != "ok" or label not in survey_tool_ingest.TOOLS:
            continue
        try:
            res = survey_tool_ingest.ingest(label, ticket, topic, summary_lines[:3], source=card_path)
            out.append(redact(res, keys))
        except Exception as e:
            out.append(f"{label}: {type(e).__name__}")
    return out


# ---------------------------------------------------------------- 입력(캡처 결과)·샘플
SAMPLE = {
    "topic": "샘플 — 열역학 제1법칙과 제동 기초",
    "claims": [
        {"text": "열효율은 투입한 열량 가운데 일로 바꾼 비율을 뜻한다.", "service": "Anara"},
        {"text": "카르노 기관의 최대 효율은 열원의 절대온도 두 값만으로 정해진다.", "service": "Anara"},
        {"text": "정적 과정에서는 부피가 일정하게 유지되므로 외부에 한 일은 0이다.", "service": "SciSpace"},
        {"text": "단열 과정은 외부와 열을 주고받지 않는 과정이다.", "service": "SciSpace"},
        {"text": "터빈 시험에서 배기가스 온도가 100도 오르면 손실이 커진다.", "service": "ChatPDF"},
        {"text": "오답노트에는 틀린 이유를 한 줄로 적는다.", "service": "Recall"},
    ],
    "sources": {
        "Anara": [{"title": "샘플 논문 A (열역학 기초)", "url": "https://example.org/anara-sample"}],
        "SciSpace": [{"title": "샘플 논문 B (공기제동)", "url": "https://example.org/scispace-sample"}],
        "ChatPDF": [{"title": "PDF: https://example.org/sample.pdf", "url": "https://example.org/sample.pdf"}],
        "Recall": [{"title": "Recall 샘플 카드", "url": "https://example.org/recall-sample"}],
    },
}


def results_from_claims(sample, status="ok"):
    by_service = collections.defaultdict(list)
    for c in sample.get("claims") or []:
        if isinstance(c, str):
            c = {"text": c, "service": "입력"}
        by_service[str(c.get("service") or "입력")].append(c["text"])
    results = {}
    for svc, label, _env, _role in SERVICES:
        lines = by_service.get(label, [])
        if lines:
            results[svc] = _result(svc, status, summary=lines,
                                   sources=(sample.get("sources") or {}).get(label, []),
                                   detail="입력/샘플")
        else:
            results[svc] = _result(svc, "skipped", "결과 없음")
    return results


def pipeline(topic, ticket, date_str, results, input_items=None, expected_total=None):
    claims = collect_claims(results)
    if input_items:
        questions = list(input_items)
    else:
        questions = make_ox_items(claims, date_str.replace("-", ""))
    cards = make_cards(claims)
    summary_lines = pick_summary_lines(claims, 3)
    review = recipe8_review(questions, expected_total=expected_total)
    card_md = render_card(topic, ticket, date_str, results, summary_lines, questions, cards, review)
    return {"claims": claims, "questions": questions, "cards": cards,
            "summary_lines": summary_lines, "review": review, "card_md": card_md}


# ---------------------------------------------------------------- CLI 모드
def cmd_dry_run(args, keys, date_str, out_root):
    """--dry-run: 키 유무·호출 계획·저장 예정 경로만. 호출·저장·연결 없음."""
    topic = args.topic or args.query or "미지정"
    params = {"topic": args.topic or "", "query": args.query or "", "pdf_url": args.pdf_url or "",
              "pdf_source_id": args.pdf_source_id or "", "question": args.question or "",
              "max_results": args.max_results}
    results = run_services(keys, params, dry_run=True, timeout=args.timeout)
    print(f"[knowledge_compound] {now_iso()} mode=dry-run · 주제={args.topic or args.query or '(미지정)'} · 티켓={args.ticket}")
    print("키 상태:", key_report(keys))
    print("계획:")
    for svc, _label, env_name, role in SERVICES:
        r = results[svc]
        if r["status"] == "skipped":
            print(f"  - {LABELS[svc]:<9} skip — {r['reason']} ({role})")
        else:
            print(f"  - {LABELS[svc]:<9} 호출 예정 — {role} (키 set, 값은 출력하지 않음)")
    if args.sample:
        res = results_from_claims(SAMPLE, status="ok")
        plan = pipeline(SAMPLE["topic"], args.ticket, date_str, res)
        print("\n[샘플 시연 · 저장 없음]")
        print("  핵심 요약:", " / ".join(plan["summary_lines"])[:200])
        print("  OX 문항 초안:", len(plan["questions"]), "개")
        print("  지식카드:", len(plan["cards"]), "장")
        print("  레시피-8 검수:", plan["review"]["line"])
        print("  저장 예정 경로:", save_card("", SAMPLE["topic"], date_str, out_root, args.ticket, dry_run=True)["path"])
        if args.connect_study:
            print("  study-app 연결 예정: 레시피-8 통과 시 study_ox 초안 JSON 저장 (dry-run 이라 생략)")
        if args.followup_ticket:
            print("  후속 티켓 예정: queue_board.py add (dry-run 이라 생략)")
    else:
        print("\n저장 예정(계획만):", save_card("", topic, date_str, out_root, args.ticket, dry_run=True)["path"])
    ok_n = sum(1 for r in results.values() if r["status"] == "ok")
    skip_n = sum(1 for r in results.values() if r["status"] == "skipped")
    err_n = sum(1 for r in results.values() if r["status"] == "error")
    planned_n = sum(1 for r in results.values() if r["status"] == "planned")
    print(f"결과: 호출 0 · 예정 {planned_n} · skip {skip_n} · 오류 {err_n} · 성공 {ok_n}")
    return 0


def cmd_sample(args, keys, date_str, out_root):
    """--sample: 내장 샘플로 생성→레시피-8→카드(→study 초안) 시연. out-root 없으면 /tmp 격리."""
    res = results_from_claims(SAMPLE, status="ok")
    plan = pipeline(SAMPLE["topic"], args.ticket, date_str, res)
    print(f"[knowledge_compound] {now_iso()} mode=sample · 주제={SAMPLE['topic']}")
    print("키 상태:", key_report(keys))
    print("  레시피-8 검수:", plan["review"]["line"])
    if args.dry_run and not args.out_root:
        print("  (dry-run: 파일 저장 없음)")
        print("  만들 카드 미리보기 첫 5줄:")
        for ln in plan["card_md"].splitlines()[:5]:
            print("   ", ln)
        return 0
    tmp = None
    if not args.out_root:
        tmp = tempfile.TemporaryDirectory(prefix="kc_sample_")
        root = pathlib.Path(tmp.name)
    else:
        root = pathlib.Path(args.out_root)
    card = save_card(plan["card_md"], SAMPLE["topic"], date_str, root, args.ticket, dry_run=args.dry_run)
    print("  카드:", card["path"], "(written)" if card["written"] else "(dry-run)")
    if args.connect_study:
        draft = study_ox_draft(SAMPLE["topic"], args.ticket, date_str, plan["questions"], plan["review"])
        if draft is None:
            print("  study-app 연결 건너뜀 — 레시피-8 오류가 있어 연결하지 않음")
        else:
            sd = save_study_draft(draft, SAMPLE["topic"], date_str, root, dry_run=args.dry_run)
            print("  study_ox 초안:", sd["path"], "(written)" if sd["written"] else "(dry-run)")
    if tmp is not None:
        tmp.cleanup()
    return 0


def cmd_normal(args, keys, date_str, out_root):
    params = {"topic": args.topic or "", "query": args.query or "", "pdf_url": args.pdf_url or "",
              "pdf_source_id": args.pdf_source_id or "", "question": args.question or "",
              "max_results": args.max_results}
    input_items = None
    expected_total = None

    if args.input:
        try:
            data = json.loads(pathlib.Path(args.input).read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[knowledge_compound] 입력 파일을 읽지 못함: {e}")
            return 2
        sample_like = {"topic": data.get("topic") or args.topic or "",
                       "claims": data.get("claims") or [],
                       "sources": data.get("sources") or {}}
        results = results_from_claims(sample_like, status="ok")
        input_items = data.get("items") or None
        expected_total = data.get("expected_total")
        if not args.topic:
            args.topic = sample_like["topic"]
    else:
        results = run_services(keys, params, dry_run=False, timeout=args.timeout)

    topic = args.topic or args.query or "지식복리"
    if not args.topic and not args.query and not args.pdf_url and not args.pdf_source_id and not args.input:
        print("[knowledge_compound] 주제/검색어가 없습니다 — 사용법: --help 또는 --dry-run")
        print("키 상태:", key_report(keys))
        return 0

    plan = pipeline(topic, args.ticket, date_str, results, input_items=input_items, expected_total=expected_total)
    print(f"[knowledge_compound] {now_iso()} · 주제={topic} · 티켓={args.ticket}")
    print("키 상태:", key_report(keys))
    for svc, _label, _env, _role in SERVICES:
        r = results[svc]
        if r["status"] != "skipped":
            print(f"  - {LABELS[svc]:<9} {r['status']} — {_status_kr(r)}")
    print("  레시피-8 검수:", plan["review"]["line"])
    ok_n = sum(1 for r in results.values() if r["status"] == "ok")
    skip_n = sum(1 for r in results.values() if r["status"] == "skipped")
    err_n = sum(1 for r in results.values() if r["status"] == "error")
    print(f"  결과: 성공 {ok_n} · skip {skip_n} · 오류 {err_n}")
    if ok_n == 0 and not args.input:
        print("  호출된 서비스가 없어 저장을 건너뜁니다 (키가 생기면 같은 명령으로 카드가 만들어집니다).")
        return 0

    card_md = redact(plan["card_md"], keys)
    card = save_card(card_md, topic, date_str, out_root, args.ticket, dry_run=args.dry_run)
    print("  카드:", card["path"], "(written)" if card["written"] else "(dry-run)")

    if not args.dry_run:
        for line in survey_ingest(topic, args.ticket, results, plan["summary_lines"], card["path"], keys):
            print("  survey_ingest:", line)

    if args.connect_study:
        draft = study_ox_draft(topic, args.ticket, date_str, plan["questions"], plan["review"])
        if draft is None:
            print("  study-app 연결 건너뜀 — 레시피-8 오류가 있어 연결하지 않음")
        else:
            sd = save_study_draft(draft, topic, date_str, out_root, dry_run=args.dry_run)
            print("  study_ox 초안:", sd["path"], "(written)" if sd["written"] else "(dry-run)")

    if args.followup_ticket:
        cmd = followup_ticket_plan(topic, args.ticket, card["path"], plan["review"], out_root)
        ft = create_followup_ticket(cmd, dry_run=args.dry_run)
        if ft.get("planned"):
            print("  후속 티켓(예정):", " ".join(cmd[1:4]), "...")
        else:
            print("  후속 티켓:", ft.get("id") or "(id 미확인)", "rc=", ft.get("rc"))

    if args.json:
        print(json.dumps({"topic": topic, "ticket": args.ticket, "card": card,
                          "review": plan["review"],
                          "counts": {"claims": len(plan["claims"]), "questions": len(plan["questions"]),
                                     "cards": len(plan["cards"])}}, ensure_ascii=False))
    return 0


def self_test():
    """ /tmp 격리 자가검증 — 실제 NAS·API 안 건드림. """
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))
        print(("PASS " if cond else "FAIL ") + name)

    # 1) 레시피-8: 정상 OX 초안 → 0 오류
    res = results_from_claims(SAMPLE, status="ok")
    plan = pipeline(SAMPLE["topic"], "261219-884", "2026-12-19", res)
    ok("샘플 OX 문항 생성", len(plan["questions"]) >= 4)
    ok("레시피-8 정상 초안 0 오류 (" + plan["review"]["line"] + ")", plan["review"]["ok"])

    # 2) 레시피-8: 결함 검출 (보기 3개 · 중복 · 깨진문자 · 정답 오류)
    bad = [
        {"id": "b1", "kind": "choice", "q": "보기가 3개인 문항?", "choices": ["① a", "② b", "③ c"], "answer": "①"},
        {"id": "b2", "kind": "ox", "q": "같은 지문이다.", "answer": "O"},
        {"id": "b3", "kind": "ox", "q": "같은 지문이다.", "answer": "O"},
        {"id": "b4", "kind": "ox", "q": "깨진 문자 ⋯ 들어간 문장이다.", "answer": "O"},
        {"id": "b5", "kind": "choice", "q": "정답 범위 밖 문항?", "choices": ["① a", "② b", "③ c", "④ d"], "answer": "⑤"},
    ]
    r = recipe8_review(bad, expected_total=5)
    ok("레시피-8 결함 검출", (not r["ok"]) and r["errors"].get("보기_4개_아님") == 1
       and r["errors"].get("지문_중복") == 1 and r["errors"].get("깨진문자_⋯") == 1
       and r["errors"].get("정답_오류") == 1)

    # 3) redact: 가짜 키가 출력·카드에 새지 않음
    fake = {"anara": "sk-FAKEKEY-1234567890", "scispace": "sp-FAKEKEY-0987654321",
            "chatpdf": "cp-FAKEKEY-abcdefghij", "recall": "sk_recall_FAKEKEY_x"}
    txt = redact("키 sk-FAKEKEY-1234567890 가섞임", fake)
    ok("redact 가 키를 가림", "sk-FAKEKEY" not in txt and "[REDACTED]" in txt)

    # 4) 키 없는 dry-run: 모두 skip, 오류 0, 파일 0
    with tempfile.TemporaryDirectory(prefix="kc_st_") as td:
        res_missing = run_services({}, {"topic": "t", "query": "q"}, dry_run=False)
        ok("키 없음 → 4종 모두 skipped, error 0",
           all(res_missing[s]["status"] == "skipped" for s in res_missing)
           and sum(1 for x in res_missing.values() if x["status"] == "error") == 0)
        # 5) 격리 경로에 카드 1장 + study 초안 저장, NAS 안 건드림
        card = save_card(plan["card_md"], SAMPLE["topic"], "2026-12-19", td, "261219-884")
        ok("격리 경로 카드 1장 저장", pathlib.Path(card["path"]).is_file()
           and pathlib.Path(card["path"]).stat().st_size > 100)
        draft = study_ox_draft(SAMPLE["topic"], "261219-884", "2026-12-19", plan["questions"], plan["review"])
        sd = save_study_draft(draft, SAMPLE["topic"], "2026-12-19", td)
        ok("격리 경로 study_ox 초안 저장", pathlib.Path(sd["path"]).is_file() and draft is not None)
        ok("레시피-8 실패면 study 초안 없음",
           study_ox_draft("x", "t", "2026-12-19", plan["questions"], r) is None)
        # 6) 카드 안에 키 값이 없다
        card_txt = pathlib.Path(card["path"]).read_text(encoding="utf-8")
        ok("카드에 키 값 없음", "FAKEKEY" not in card_txt and "API_KEY=" not in card_txt)

    passed = sum(1 for _n, c in checks if c)
    print(f"self-test {'PASS' if passed == len(checks) else 'FAIL'} {passed}/{len(checks)}")
    return 0 if passed == len(checks) else 1


def build_parser():
    ap = argparse.ArgumentParser(
        prog="knowledge_compound_ingest.py",
        description="4종 지식 API(ChatPDF·Anara·Recall·SciSpace) → 핵심 요약·OX 초안·지식카드 → 조사지도 1장 저장.",
        epilog="키는 환경변수(ANARA_API_KEY·RECALL_API_KEY·CHATPDF_API_KEY·SCISPACE_API_KEY)로만 받는다. "
               "피클1 vault 주입 호환: 키가 없으면 skip(종료코드 0).")
    ap.add_argument("--topic", default="", help="지식카드 주제")
    ap.add_argument("--query", default="", help="검색어 (Anara·SciSpace·Recall)")
    ap.add_argument("--pdf-url", default="", help="ChatPDF 에 넣을 공개 http(s) PDF URL (NAS 원본 금지)")
    ap.add_argument("--pdf-source-id", default="", help="이미 ChatPDF 에 올라간 source id")
    ap.add_argument("--question", default="", help="ChatPDF 에 물을 질문 (기본: --topic)")
    ap.add_argument("--ticket", default="261219-884", help="출처 티켓 id")
    ap.add_argument("--date", default="", help="날짜 override (YYYY-MM-DD, 기본: 오늘 KST)")
    ap.add_argument("--out-root", default="", help="산출물 루트 (기본: 공유, 격리 테스트용)")
    ap.add_argument("--env-file", default="", help="KEY=VALUE 키 주입 파일 (환경변수 우선)")
    ap.add_argument("--max-results", type=int, default=5, help="서비스당 결과 수 (기본 5)")
    ap.add_argument("--timeout", type=int, default=45, help="HTTP 타임아웃 초")
    ap.add_argument("--input", default="", help="미리 받은 결과 JSON(claims/items) 사용")
    ap.add_argument("--dry-run", action="store_true", help="저장·호출·연결 없이 계획만")
    ap.add_argument("--sample", action="store_true", help="내장 샘플로 생성·레시피-8 검수 시연")
    ap.add_argument("--self-test", action="store_true", help="/tmp 격리 자가검증")
    ap.add_argument("--connect-study", action="store_true", help="레시피-8 통과 시 study_ox 초안 JSON 저장")
    ap.add_argument("--followup-ticket", action="store_true", help="카드 저장 뒤 후속 티켓 발급")
    ap.add_argument("--json", action="store_true", help="기계용 요약 JSON 출력")
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    keys = load_keys(args.env_file or None)
    date_str = args.date or now_kst().strftime("%Y-%m-%d")
    out_root = pathlib.Path(args.out_root) if args.out_root else SHARE_DEFAULT
    try:
        if args.self_test:
            return self_test()
        if args.sample:
            return cmd_sample(args, keys, date_str, out_root)
        if args.dry_run:
            return cmd_dry_run(args, keys, date_str, out_root)
        return cmd_normal(args, keys, date_str, out_root)
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
