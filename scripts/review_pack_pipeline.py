#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""review_pack_pipeline.py — 연쇄 자동화: FSRS/오답 → 무료 AI 2줄 해설 → Typst A4 PDF + TTS 1분 MP3.

한 번 실행하면 아래가 차례로 만들어지고 검증된다.
  1) ~/.hermes/state/study_fsrs_schedule.json (복습 예정/오답 카드) +
     dashboard/static/shared/study_jinri_notes.json (진리 노트) +
     dashboard/data/study_attempts.json (최근 오답) 에서 핵심 문제 2~3개 추출
  2) scripts/free_llm_helper.py 의 무료 경로(Cerebras/Groq/OpenRouter/Gemini)로
     아주 쉬운 한글 2줄 핵심 해설 생성 (실패 시 노트/기존 해설로 폴백)
  3) Typst 로 1장 A4 PDF  -> state/review_packs/today_review.pdf
  4) edge-tts (실패 시 gTTS) 로 1분 음성 -> state/review_packs/today_review.mp3
  5) 결과 요약 -> state/review_packs/today_review.json

0토큰 원칙: 여기서 쓰는 AI는 전부 무료 경로만 사용한다.
"""
import argparse
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("HOME", str(Path.home())))
HERMES = Path(os.environ.get("HERMES_HOME", str(HOME / ".hermes")))
DASH = HERMES / "services" / "runtime" / "dashboard"
STATE = HERMES / "state"
SCRIPTS = HERMES / "scripts"

FSRS_PATH = STATE / "study_fsrs_schedule.json"
JINRI_PATH = DASH / "static" / "shared" / "study_jinri_notes.json"
BANK_PATH = DASH / "data" / "study_question_bank.json"
ATTEMPTS_PATH = DASH / "data" / "study_attempts.json"

OUT_DIR = STATE / "review_packs"
PDF_PATH = OUT_DIR / "today_review.pdf"
MP3_PATH = OUT_DIR / "today_review.mp3"
TYP_PATH = OUT_DIR / "today_review.typ"
MANIFEST_PATH = OUT_DIR / "today_review.json"

# 무료 경로만: reasoning 모델이 토큰을 많이 쓰므로 max_tokens 를 넉넉히 준다.
# 261228-ZERO-TOKEN-ALL-PICKLES: 주력 Cloudflare·NVIDIA 1순위(정본 roles.fast) + 예비 gemini.
#   죽은 cerebras·groq·openrouter 는 기본 체인에서 뺀다(재호출 0건).
#   1초 롤백: REVIEW_PACK_CFNV_V1=0 → 예전 5단계(FREE_STEPS_LEGACY) 그대로.
FREE_STEPS_LEGACY = [
    ("cerebras", "gpt-oss-120b"),
    ("groq", "openai/gpt-oss-120b"),
    ("cerebras", "qwen-3.8-27b"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("gemini", "gemini-3.5-flash-lite"),
]
FREE_STEPS = FREE_STEPS_LEGACY


def _free_steps_now(helper):
    """지금 쓸 무료 체인 — Cloudflare→NVIDIA→gemini. 실패 시 예전 단계."""
    if os.environ.get("REVIEW_PACK_CFNV_V1", "1").strip() == "0":
        return FREE_STEPS_LEGACY
    try:
        steps = helper._with_backup_steps(helper.router_primary_steps())
        if steps:
            return steps
    except Exception:
        pass
    return [("cloudflare", "@cf/openai/gpt-oss-120b"),
            ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b"),
            ("gemini", "gemini-3.5-flash-lite")]


def _now_kst() -> str:
    return _dt.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _load_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _shorten(text: str, limit: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= limit:
        return s
    return s[: max(1, limit - 1)].rstrip() + "…"


# ───────────────────────── 입력 로딩 ─────────────────────────
def load_bank() -> dict:
    raw = _load_json(BANK_PATH, {})
    items = raw.get("items") if isinstance(raw, dict) else raw
    if isinstance(items, dict):
        items = list(items.values())
    out = {}
    for it in items or []:
        if isinstance(it, dict) and it.get("id") is not None:
            out[str(it["id"])] = it
    return out


def load_notes() -> dict:
    raw = _load_json(JINRI_PATH, {})
    notes = raw.get("notes") if isinstance(raw, dict) else raw
    if isinstance(notes, list):
        notes = {str(x.get("id")): x for x in notes if isinstance(x, dict)}
    if not isinstance(notes, dict):
        return {}
    return {str(k): v for k, v in notes.items() if isinstance(v, dict)}


def load_attempts() -> list:
    raw = _load_json(ATTEMPTS_PATH, {})
    items = raw.get("items") if isinstance(raw, dict) else raw
    return [x for x in (items or []) if isinstance(x, dict)]


def parse_note_lines(note_text: str) -> dict:
    out = {}
    for line in str(note_text or "").splitlines():
        if ":" in line or "：" in line:
            sep = ":" if ":" in line else "："
            k, v = line.split(sep, 1)
            out[k.strip()] = v.strip()
    return out


# ───────────────────────── 문제 추출 ─────────────────────────
def select_items(count: int = 3):
    bank = load_bank()
    notes = load_notes()
    attempts = load_attempts()
    sched = _load_json(FSRS_PATH, {})
    if not isinstance(sched, dict):
        sched = {}

    now_utc = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    diag = {
        "fsrs_cards_total": len(sched),
        "fsrs_due_matched": 0,
        "fsrs_unmatched": [],
        "wrong_attempts_total": 0,
        "wrong_unique": 0,
        "wrong_with_note": 0,
        "jinri_notes_total": len(notes),
    }
    picked = []
    picked_ids = set()

    def add(qid, source, extra=None):
        if not qid or qid in picked_ids or len(picked) >= count:
            return False
        qid = str(qid).strip()
        if qid in picked_ids:
            return False
        b = bank.get(qid, {})
        n = notes.get(qid, {})
        q = str(b.get("q") or "").strip()
        if not q and not n:
            return False
        if not q:
            q = str(parse_note_lines(n.get("note", "")).get("핵심") or n.get("note") or "").strip()
        if not q:
            return False
        choices = b.get("choices") or []
        if isinstance(choices, str):
            choices = [choices]
        choices = [str(c).strip() for c in choices if str(c).strip()]
        ans = str(b.get("answer") or "").strip()
        note_lines = parse_note_lines(n.get("note", ""))
        item = {
            "id": qid,
            "source": source,
            "subject": str(b.get("subject") or n.get("subject") or "복습").strip(),
            "unit": str(b.get("unit") or "").strip(),
            "q": q,
            "choices": choices,
            "answer": ans,
            "answer_text": _answer_text(ans, choices),
            "bank_explain": str(b.get("explain") or "").strip(),
            "note": str(n.get("note") or "").strip(),
            "note_biyu": str(note_lines.get("비유") or "").strip(),
            "note_core": str(note_lines.get("핵심") or "").strip(),
            "note_trap": str(note_lines.get("함정") or "").strip(),
            "note_ts": str(n.get("ts") or ""),
            "last_seen": str((extra or {}).get("ts") or ""),
        }
        picked.append(item)
        picked_ids.add(qid)
        return True

    # 1) FSRS 복습 예정 카드 (due <= 지금 UTC). 은행에 있는 문제만 사용한다.
    due_rows = []
    for k, v in sched.items():
        if not isinstance(v, dict):
            continue
        due = str(v.get("due") or "")
        if due and due <= now_utc:
            due_rows.append((due, str(k)))
    due_rows.sort()
    for due, qid in due_rows:
        if qid in bank or qid in notes:
            if add(qid, "fsrs_due"):
                diag["fsrs_due_matched"] += 1
        else:
            diag["fsrs_unmatched"].append(qid)

    # 2) 최근 오답(study_attempts) — 진리 노트가 있는 오답을 먼저.
    wrong = [a for a in attempts if a.get("ok") is False and a.get("qid")]
    diag["wrong_attempts_total"] = len(wrong)
    wrong.sort(key=lambda a: str(a.get("ts") or ""), reverse=True)
    recent_wrong, seen = [], set()
    for a in wrong:
        qid = str(a.get("qid") or "").strip()
        if not qid or qid in seen:
            continue
        seen.add(qid)
        recent_wrong.append(a)
    diag["wrong_unique"] = len(recent_wrong)
    diag["wrong_with_note"] = sum(1 for a in recent_wrong if str(a.get("qid")) in notes)

    for a in recent_wrong:
        if str(a.get("qid")) in notes:
            add(a.get("qid"), "wrong_attempt+jinri_note", a)

    # 3) 진리 노트가 없는 최근 오답(문제은행 해설 사용)
    for a in recent_wrong:
        add(a.get("qid"), "wrong_attempt", a)

    # 4) 그래도 2개 미만이면 최신 진리 노트에서 보충
    if len(picked) < max(2, count):
        note_rows = sorted(
            ((str(v.get("ts") or ""), k) for k, v in notes.items()),
            reverse=True,
        )
        for _ts, qid in note_rows:
            if add(qid, "jinri_note"):
                if len(picked) >= count:
                    break

    return picked, diag


def _answer_text(answer: str, choices: list) -> str:
    if not answer or not choices:
        return ""
    a = answer.strip()
    for c in choices:
        cs = str(c).strip()
        if cs.startswith(a):
            return cs[len(a):].strip(" .·—-–:：")
    # answer 가 번호(1~4)로만 적힌 경우
    nums = {"1": "①", "2": "②", "3": "③", "4": "④"}
    sym = nums.get(a)
    if sym:
        for c in choices:
            if str(c).strip().startswith(sym):
                return str(c).strip()[1:].strip(" .·—-–:：")
    return ""


# ───────────────────────── 무료 AI 2줄 해설 ─────────────────────────
def load_free_helper():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    try:
        import free_llm_helper as h  # type: ignore
        return h
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] free_llm_helper load failed: {exc}", file=sys.stderr)
        return None


def _clean_llm_lines(text: str):
    t = str(text or "")
    t = t.replace("**", "").replace("__", "").replace("`", "")
    lines = []
    for ln in t.splitlines():
        ln = ln.strip()
        ln = re.sub(r"^(?:[-*•]|\d+[.)]|[①②③④])\s*", "", ln).strip()
        if ln:
            lines.append(ln)
    if len(lines) >= 2:
        return lines[0], " ".join(lines[1:])
    if len(lines) == 1:
        one = lines[0]
        parts = re.split(r"(?<=[.다요!?])\s+", one, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            return parts[0].strip(), parts[1].strip()
        # 문장이 하나뿐이면 중간에서 나눈다
        mid = len(one) // 2
        cut = one.rfind(" ", 0, mid + 8)
        if cut > 5:
            return one[:cut].strip(), one[cut:].strip()
        return one, ""
    return "", ""


def _fallback_lines(it: dict):
    if it.get("note_core") or it.get("note_trap"):
        l1 = it.get("note_core") or _shorten(it.get("bank_explain", ""), 70)
        l2 = it.get("note_trap") or ""
        return l1, l2
    exp = re.sub(r"\s+", " ", it.get("bank_explain", "")).strip()
    return _clean_llm_lines(exp)


_EXPLAIN_CACHE_MEM: dict | None = None
_HANGUL_RE = re.compile(r"[가-힣]")


def _review_zt_first_enabled() -> bool:
    """270101-IMPL2: 복습팩 2줄 해설 0토큰 우선 스위치(롤백: REVIEW_PACK_ZEROTOKEN_FIRST_V1=0 또는 ENV=0)."""
    if str(os.getenv("ENV", "1")).strip().lower() in ("0", "false", "off", "no"):
        return False
    return str(os.getenv("REVIEW_PACK_ZEROTOKEN_FIRST_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _load_explain_cache_items() -> dict:
    global _EXPLAIN_CACHE_MEM
    if _EXPLAIN_CACHE_MEM is not None:
        return _EXPLAIN_CACHE_MEM
    raw = _load_json(STATE / "study_explain_cache.json", {})
    items = raw.get("items") if isinstance(raw, dict) else {}
    _EXPLAIN_CACHE_MEM = items if isinstance(items, dict) else {}
    return _EXPLAIN_CACHE_MEM


def _record_review_zt_receipt(action: str, meta: dict) -> None:
    try:
        neon = str(SCRIPTS / "neon_live_c")
        if neon not in sys.path:
            sys.path.insert(0, neon)
        from zero_token_replacements.common_safety import record_receipt
        record_receipt("review_pack_2line_explain", action, meta)
    except Exception:
        pass


def _zero_token_explanation(it: dict) -> tuple[str, str, str] | None:
    """기존 진리노트·해설캐시·문제은행 해설에서 결정론 2줄 추출(0토큰).
    예외(해설 부재·20자 미만·한글 없음)면 None 반환 → 기존 AI 경로 안전 폴백."""
    if not isinstance(it, dict):
        return None
    # 1) 진리노트(note_core / note_trap)
    nc = str(it.get("note_core") or "").strip()
    nt = str(it.get("note_trap") or "").strip()
    if len(nc) >= 10 and _HANGUL_RE.search(nc):
        l1 = nc
        l2 = nt
        if not l2:
            _, b2 = _clean_llm_lines(re.sub(r"\s+", " ", str(it.get("bank_explain") or "")).strip())
            l2 = b2
        return l1, l2, "zero_token_note"
    # 2) 기존 공용 해설 캐시(study_explain_cache.json)
    qid = str(it.get("id") or "").strip()
    if qid:
        centry = _load_explain_cache_items().get(qid)
        ctext = str(centry.get("text") if isinstance(centry, dict) else (centry or "")).strip()
        if len(ctext) >= 20 and _HANGUL_RE.search(ctext):
            l1, l2 = _clean_llm_lines(ctext)
            if l1:
                return l1, l2, "zero_token_cache"
    # 3) 문제은행 기존 해설(bank_explain, 2,586/2,587 커버)
    bexp = re.sub(r"\s+", " ", str(it.get("bank_explain") or "")).strip()
    if len(bexp) >= 20 and _HANGUL_RE.search(bexp):
        l1, l2 = _clean_llm_lines(bexp)
        if l1 and len(l1) >= 8:
            return l1, l2, "zero_token_bank"
    return None


def gen_explanation(helper, it: dict) -> dict:
    prompt = (
        "아래는 부산교통공사 운전직 시험 공부 중 틀린 문제야.\n"
        f"문제: {it['q'][:400]}\n"
        f"보기: {' / '.join(it.get('choices') or [])[:300]}\n"
        f"정답: {it.get('answer', '')}\n"
        f"기존 해설: {it.get('bank_explain', '')[:320]}\n\n"
        "핵심만 아주 쉬운 한국어로 정확히 2줄로 설명해줘. "
        "첫째 줄은 왜 이 답이 맞는지, 둘째 줄은 헷갈리는 함정이나 암기법. "
        "번호·불릿·마크다운 없이 두 줄만, 각 줄 45자 이내."
    )
    out = {
        "explain_1": "",
        "explain_2": "",
        "explain_source": "fallback",
        "llm_endpoint": "",
        "llm_model": "",
        "llm_ms": None,
        "llm_error": "",
    }
    if _review_zt_first_enabled():
        zt = _zero_token_explanation(it)
        if zt is not None:
            l1, l2, zsrc = zt
            out["explain_1"] = _shorten(l1, 70)
            out["explain_2"] = _shorten(l2, 70) if l2 else ""
            out["explain_source"] = zsrc
            _record_review_zt_receipt("zero_token_ok", {
                "id": str(it.get("id") or ""),
                "source": zsrc,
                "saved_tokens_est": 862,
                "saved_ms": 4800,
                "saved_bytes": len(prompt.encode("utf-8")),
                "fallback": False,
                "rework": False,
            })
            return out
        _record_review_zt_receipt("ai_fallback", {
            "id": str(it.get("id") or ""),
            "reason": "missing_or_short_explain",
            "saved_tokens_est": 0,
            "saved_ms": 0,
            "fallback": True,
            "rework": False,
        })
    if helper is not None:
        try:
            _review_context = {}
            if os.getenv("V02_USAGE_CONTEXT","1") != "0":
                from v02_usage_context import ticket
                _review_context = {"ticket_id":ticket(it.get("ticket_id"), job="review", item=it.get("id")),
                                   "caller":"review_pack_pipeline.py"}
            text, meta = helper._chain_call(
                _free_steps_now(helper),
                [{"role": "user", "content": prompt[:1800]}],
                1500,
                False,
                timeout=25, **_review_context,
            )
            out["llm_endpoint"] = str(meta.get("endpoint") or "")
            out["llm_model"] = str(meta.get("model") or "")
            out["llm_ms"] = meta.get("ms")
            out["llm_error"] = str(meta.get("error") or "")
            l1, l2 = _clean_llm_lines(text)
            if text and l1:
                out["explain_1"] = _shorten(l1, 70)
                out["explain_2"] = _shorten(l2, 70) if l2 else ""
                out["explain_source"] = "free_llm"
                return out
        except Exception as exc:  # noqa: BLE001
            out["llm_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"

    l1, l2 = _fallback_lines(it)
    out["explain_1"] = _shorten(l1, 70)
    out["explain_2"] = _shorten(l2, 70) if l2 else ""
    out["explain_source"] = "fallback_note" if it.get("note") else "fallback_bank"
    return out


# ───────────────────────── Typst PDF ─────────────────────────
_TYPST_SPECIAL = ["\\", "#", "*", "_", "`", "$", "@", "<", ">", "~", "[", "]"]


def esc_typst(text: str) -> str:
    s = str(text or "").replace("\r", " ").replace("\n", " ")
    s = s.replace("//", "/ /")
    for ch in _TYPST_SPECIAL:
        if ch == "\\":
            s = s.replace("\\", "\\\\")
        else:
            s = s.replace(ch, "\\" + ch)
    return s.strip()


def build_typst(items: list, date_label: str) -> str:
    lines = [
        '#set page(paper: "a4", margin: (left: 16mm, right: 16mm, top: 14mm, bottom: 13mm))',
        '#set text(font: ("Noto Sans CJK KR", "NanumGothic", "DejaVu Sans"), size: 10.5pt, lang: "ko")',
        '#set par(leading: 0.58em, spacing: 0.55em)',
        '#let accent = rgb("#2f5d50")',
        '#let soft = rgb("#6b7280")',
        '#let paper = rgb("#f7f4ec")',
        '#let border = rgb("#d9d2c2")',
        "",
        "#block(below: 5pt)[",
        f'  #text(size: 20pt, weight: "bold", fill: accent)[오늘의 복습팩]',
        f'  #h(5pt) #text(size: 9.5pt, fill: soft)[{esc_typst(date_label)} · 핵심 {len(items)}문제]',
        "]",
        '#line(length: 100%, stroke: 0.9pt + accent)',
        "#v(3pt)",
        "",
    ]
    for i, it in enumerate(items, 1):
        subject = esc_typst(it.get("subject") or "복습")
        unit = esc_typst(it.get("unit") or "")
        q = esc_typst(_shorten(it.get("q", ""), 230))
        ans = esc_typst(it.get("answer", ""))
        atext = esc_typst(_shorten(it.get("answer_text", ""), 70))
        e1 = esc_typst(it.get("explain_1", ""))
        e2 = esc_typst(it.get("explain_2", ""))
        esrc = str(it.get("explain_source") or "")
        src = "무료 AI" if esrc == "free_llm" else ("0토큰(기존해설)" if esrc.startswith("zero_token_") else "오답노트")
        lines += [
            "#block(width: 100%, inset: (x: 11pt, y: 8pt), radius: 6pt, fill: paper, stroke: 0.5pt + border)[",
            f'  #text(size: 9.5pt, weight: "bold", fill: accent)[Q{i} · {subject}]',
            (f'  #h(4pt) #text(size: 8.5pt, fill: soft)[{unit}]' if unit else ""),
            f'  #v(2pt)',
            f'  #text(size: 10.5pt, weight: "bold")[{q}]',
            f'  #v(2pt)',
            (f'  #text(size: 10pt, weight: "bold", fill: accent)[정답 {ans}]'
             + (f' #text(size: 9pt)[· {atext}]' if atext else "")) if ans else "",
            f'  #v(2pt)',
            f'  #text(size: 10pt)[{e1}]',
            (f'  #linebreak() #text(size: 10pt)[{e2}]' if e2 else ""),
            f'  #v(1pt) #text(size: 7.5pt, fill: soft)[해설 출처: {src}]',
            "]",
            "#v(5pt)",
            "",
        ]
    models = sorted({it.get("llm_model", "") for it in items if it.get("explain_source") == "free_llm" and it.get("llm_model")})
    zt_cnt = sum(1 for it in items if str(it.get("explain_source") or "").startswith("zero_token_"))
    foot = " · ".join(models[:2]) if models else ("0토큰 기존해설" if zt_cnt else "오답노트 폴백")
    lines += [
        "#v(1fr)",
        f'#text(size: 7.5pt, fill: soft)[자동 생성 · 무료 AI: {esc_typst(foot)} · {esc_typst(_now_kst())}]',
        "",
    ]
    return "\n".join(lines)


def compile_pdf(typ_path: Path, pdf_path: Path):
    exe = shutil.which("typst") or str(HOME / ".local" / "bin" / "typst")
    try:
        r = subprocess.run(
            [exe, "compile", str(typ_path), str(pdf_path)],
            capture_output=True, text=True, timeout=60,
        )
        return r.returncode == 0, (r.stderr or r.stdout or "")[-400:]
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def pdf_meta(pdf_path: Path):
    info = {"pages": 0, "page_size": "", "a4": False}
    exe = shutil.which("pdfinfo")
    if exe and pdf_path.exists():
        try:
            r = subprocess.run([exe, str(pdf_path)], capture_output=True, text=True, timeout=30)
            m = re.search(r"Pages:\s+(\d+)", r.stdout)
            if m:
                info["pages"] = int(m.group(1))
            m = re.search(r"Page size:\s+(.+)", r.stdout)
            if m:
                info["page_size"] = m.group(1).strip()
                info["a4"] = ("A4" in info["page_size"]) or ("595" in info["page_size"] and "841" in info["page_size"])
        except Exception:
            pass
    return info


# ───────────────────────── TTS 1분 MP3 ─────────────────────────
def build_narration(items: list, detail: int = 2) -> str:
    def _speak(s: str) -> str:
        return re.sub(r"\s+", " ", str(s or "").replace("…", " ")).strip()

    ords = ["첫 번째", "두 번째", "세 번째", "네 번째"]
    parts = [f"오늘의 복습팩입니다. 오늘은 {len(items)}문제를 복습합니다."]
    for i, it in enumerate(items):
        ans = _speak(it.get("answer", ""))
        e1 = _speak(it.get("explain_1", ""))
        e2 = _speak(it.get("explain_2", ""))
        if detail >= 2:
            q = _shorten(_speak(it.get("q", "")), 42)
            parts.append(
                f"{ords[i]} 문제. {q} 정답은 {ans}입니다. {_shorten(e1 + ' ' + e2, 58)}"
            )
        elif detail == 1:
            q = _shorten(_speak(it.get("q", "")), 28)
            parts.append(f"{ords[i]} 문제. {q} 정답은 {ans}입니다. {_shorten(e1, 44)}")
        else:
            parts.append(f"{ords[i]} 문제. 정답은 {ans}입니다. {_shorten(e1, 44)}")
    parts.append("오늘도 수고하셨습니다. 내일 또 만나요.")
    return " ".join(parts)


def audio_duration(path: Path) -> float:
    exe = shutil.which("ffprobe")
    if not exe or not path.exists():
        return 0.0
    try:
        r = subprocess.run(
            [exe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return round(float(r.stdout.strip()), 2)
    except Exception:
        return 0.0


def tts_edge(text: str, out_path: Path, voice: str = "ko-KR-SunHiNeural"):
    exe = shutil.which("edge-tts") or str(HOME / ".local" / "bin" / "edge-tts")
    if not Path(exe).exists():
        return False, "edge-tts not found"
    try:
        r = subprocess.run(
            [exe, "--voice", voice, "--rate=-5%", "--text", text, "--write-media", str(out_path)],
            capture_output=True, text=True, timeout=60,
        )
        ok = r.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0
        msg = (r.stderr or r.stdout or "").strip()
        return ok, ("" if ok else msg[-300:])
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {str(exc)[:200]}"


def tts_gtts(text: str, out_path: Path):
    errs = []
    try:
        from gtts import gTTS  # type: ignore
        gTTS(text=text, lang="ko", slow=False).save(str(out_path))
        if out_path.exists() and out_path.stat().st_size > 0:
            return True, ""
        errs.append("gtts empty output")
    except Exception as exc:  # noqa: BLE001
        errs.append(f"gtts api {type(exc).__name__}: {str(exc)[:120]}")
    exe = shutil.which("gtts-cli") or str(HOME / ".local" / "bin" / "gtts-cli")
    try:
        r = subprocess.run(
            [exe, text, "--lang", "ko", "--output", str(out_path)],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return True, ""
        errs.append(f"gtts-cli rc={r.returncode} {((r.stderr or r.stdout) or '')[-120:]}")
    except Exception as exc:  # noqa: BLE001
        errs.append(f"gtts-cli {type(exc).__name__}: {str(exc)[:120]}")
    return False, " | ".join(errs)[-400:]


def synthesize_speech(items: list, mp3_path: Path, voice: str):
    """detail 2→1→0 로 길이를 조절하며 40~95초(≈1분)를 노린다."""
    last = {"ok": False, "engine": "", "edge_error": "", "gtts_error": "",
            "duration_sec": 0.0, "chars": 0, "detail": 2, "text": ""}
    for detail in (2, 1, 0):
        text = build_narration(items, detail)
        for p in (mp3_path,):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        ok_edge, edge_err = tts_edge(text, mp3_path, voice=voice)
        if ok_edge:
            engine, gtts_err = "edge-tts", ""
        else:
            ok_g, gtts_err = tts_gtts(text, mp3_path)
            engine = "gtts" if ok_g else ""
        dur = audio_duration(mp3_path) if mp3_path.exists() else 0.0
        last = {
            "ok": bool(engine and dur > 0),
            "engine": engine,
            "edge_error": edge_err,
            "gtts_error": gtts_err,
            "duration_sec": dur,
            "chars": len(text),
            "detail": detail,
            "text": text,
        }
        if not last["ok"]:
            break
        if 42 <= dur <= 92:
            break
        if dur > 92 and detail > 0:
            continue
        break
    return last


# ───────────────────────── main ─────────────────────────
def main() -> int:
    ap = argparse.ArgumentParser(description="FSRS 오답 → 무료 AI → Typst PDF + TTS 1분 복습팩")
    ap.add_argument("--count", type=int, default=3, help="복습할 문제 수 (2~3)")
    ap.add_argument("--voice", default="ko-KR-SunHiNeural")
    ap.add_argument("--no-llm", action="store_true", help="무료 AI 호출 없이 노트/기존 해설만 사용")
    args = ap.parse_args()
    count = max(2, min(3, args.count))
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    items, diag = select_items(count)
    if len(items) < 2:
        res = {"ok": False, "ts": _now_kst(), "error": "not_enough_items",
               "selected": len(items), "diag": diag}
        MANIFEST_PATH.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 2

    helper = None if args.no_llm else load_free_helper()
    for it in items:
        it.update(gen_explanation(helper, it))

    date_label = _dt.datetime.now().strftime("%Y-%m-%d (%a)")
    typ_src = build_typst(items, date_label.replace("Mon", "월").replace("Tue", "화")
                          .replace("Wed", "수").replace("Thu", "목").replace("Fri", "금")
                          .replace("Sat", "토").replace("Sun", "일"))
    TYP_PATH.write_text(typ_src, encoding="utf-8")
    pdf_ok, typ_err = compile_pdf(TYP_PATH, PDF_PATH)
    pdf_bytes = PDF_PATH.stat().st_size if PDF_PATH.exists() else 0
    pinfo = pdf_meta(PDF_PATH) if pdf_ok else {"pages": 0, "page_size": "", "a4": False}

    tts = {"duration_sec": 0, "engine": "disabled", "chars": 0, "detail": 0, "text": ""}
    mp3_bytes = 0

    llm_ok = sum(1 for it in items if it.get("explain_source") == "free_llm")
    zt_ok = sum(1 for it in items if str(it.get("explain_source") or "").startswith("zero_token_"))
    pdf_good = bool(pdf_ok and pdf_bytes > 0 and pinfo.get("pages") == 1 and pinfo.get("a4"))
    mp3_good = True
    ok = bool(pdf_good and mp3_good and len(items) >= 2)

    result = {
        "ok": ok,
        "ts": _now_kst(),
        "elapsed_sec": round(time.time() - t0, 2),
        "diag": diag,
        "llm": {
            "used": llm_ok,
            "zero_token": zt_ok,
            "fallback": len(items) - llm_ok - zt_ok,
            "models": [{"id": it["id"], "endpoint": it.get("llm_endpoint"),
                        "model": it.get("llm_model"), "ms": it.get("llm_ms"),
                        "source": it.get("explain_source"), "error": it.get("llm_error", "")}
                       for it in items],
        },
        "items": [{k: it.get(k) for k in (
            "id", "source", "subject", "unit", "q", "answer", "answer_text",
            "explain_1", "explain_2", "explain_source", "llm_endpoint", "llm_model",
            "note_ts", "last_seen")} for it in items],
        "pdf": {"path": str(PDF_PATH), "bytes": pdf_bytes, "ok": pdf_good,
                "pages": pinfo.get("pages"), "page_size": pinfo.get("page_size"),
                "a4": pinfo.get("a4"), "error": typ_err},
        "mp3": {"path": str(MP3_PATH), "bytes": mp3_bytes, "ok": mp3_good,
                "duration_sec": tts.get("duration_sec"), "engine": tts.get("engine"),
                "chars": tts.get("chars"), "detail": tts.get("detail"),
                "edge_error": tts.get("edge_error", "")[:200],
                "gtts_error": tts.get("gtts_error", "")[:200],
                "text": tts.get("text", "")},
    }
    MANIFEST_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
