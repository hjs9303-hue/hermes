#!/usr/bin/env python3
"""261225-STUDY-STAGE2-PARENT — Stage 2 초안 생성기 S03 (어미 혼용·영문 혼입 186건 명료체 교정, 라이브 무수정).

대상 4묶음 (실측 정의, 2026-12-30 기준)
  explain    : study_question_bank.json items[].explain 중 어미 혼용              51건
  concept    : study_jinri_concepts.json concepts[].body_md 중 어미 혼용(S01 제외) 73건
  note_mixed : study_jinri_notes.json notes[].note 중 어미 혼용                   37건
  note_eng   : study_jinri_notes.json notes[].note 중 영문 혼입                   25건
  합계 186건

어미 혼용 = (이다|한다|된다|아니다|있다|없다)([.\\s]|$) 와
            (예요|이에요|어요|아요|해요|돼요|입니다|습니다|니다) 가 같은 글에 함께 있음
영문 혼입 = [가-힣][A-Za-z]{2,}|[A-Za-z]{3,}(하면|해서|하는|한다|하여|이다|이었다|되었다|하고|해)

사용:
  python3 stage2_s03_draft.py [--limit N] [--workers 3] [--dry-run]

특징 (stage2_s02_draft.py 와 같은 폭주 차단 가드)
  - 이어하기: ~/.hermes/state/stage2_draft_progress_S03.json
  - 원자적 쓰기: temp 파일 → os.replace
  - 라이브 JSON 은 읽기만 한다.
  - 롤백: STUDY_STAGE2_S03_ENABLED=0 → 아무 것도 하지 않고 종료
"""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import free_llm_helper as fh  # noqa: E402

DATA_DIR = "/home/fred9303/.hermes/services/runtime/dashboard/data"
QB = os.path.join(DATA_DIR, "study_question_bank.json")
CONCEPTS = os.path.join(DATA_DIR, "study_jinri_concepts.json")
NOTES = os.path.join(DATA_DIR, "study_jinri_notes.json")
OUTDIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/candidates/study_stage2"
STATE_DIR = "/home/fred9303/.hermes/state"
SLICE = "S03"
OUT_NAME = "S03_style_clean.json"
EXPECT = {"explain": 51, "concept": 73, "note_mixed": 37, "note_eng": 25}

CLEAR_RE = re.compile(r"(이다|한다|된다|아니다|있다|없다)([.\s]|$)")
POLITE_RE = re.compile(r"(예요|이에요|어요|아요|해요|돼요|입니다|습니다|니다)")
ENG_RE = re.compile(r"[가-힣][A-Za-z]{2,}|[A-Za-z]{3,}(하면|해서|하는|한다|하여|이다|이었다|되었다|하고|해)")
POLITE_END = re.compile(r"(해요|예요|이에요|어요|아요|돼요|습니다|합니다)(?=[\s.,!?)\n]|$)")
META_EN = re.compile(r"(?i)(\bi'll\b|\bi will\b|\bhere'?s\b|\bsection \d|\blet me\b)")


def is_mixed(t):
    t = t or ""
    return bool(CLEAR_RE.search(t)) and bool(POLITE_RE.search(t))


def is_eng(t):
    return bool(ENG_RE.search(t or ""))


def korean_ratio(t):
    return sum(1 for ch in t if "가" <= ch <= "힣") / max(1, len(t))


RULES = (
    "1. 문체는 '~이다 / ~한다' 명료체다. '해요/예요/이에요/어요/아요/돼요/습니다/합니다/니다' 같은 "
    "존댓말·구어체 어미를 쓰지 않는다.\n"
    "2. 원문의 뜻·숫자·수식·단위·보기 번호·정답 기호·고유명은 그대로 둔다. 새 사실을 지어내지 않는다.\n"
    "3. 사람 이름·가족·기관 언급은 넣지 않는다.\n"
    "4. 다시 쓴 본문만 출력한다. 머리말·설명·코드블록·따옴표·굵게(**)는 붙이지 않는다.\n"
)
GROUP_EXTRA = {
    "explain": "5. 문제 해설의 논지는 그대로 두고 어미만 명료체로 고친다.\n",
    "concept": "5. 마크다운 구조(### 제목, 빈 줄, '·' 목록)는 원문 그대로 유지한다. 길이는 원문과 비슷하게(60~120%) 쓰고 내용을 더하지 않는다. 영어 문장·작업 메모·머리말을 넣지 않는다.\n",
    "note_mixed": "5. '비유: ', '핵심: ', '함정: ' 세 줄 이름표와 줄바꿈을 그대로 유지한다.\n",
    "note_eng": ("5. 한국어 문장에 섞인 영문 단어를 자연스러운 한국어로 바꿔 쓴다. "
                 "단위·화학식·고유명(SiO2, FCC, HCP 등)은 그대로 둔다.\n"
                 "6. '비유: ', '핵심: ', '함정: ' 세 줄 이름표와 줄바꿈을 그대로 유지한다.\n"),
}


def build_prompt(it):
    return (
        "너는 한국 기계 기술사 학습노트의 편집자다. 아래 글을 명료체로 다듬는다.\n\n"
        "규칙:\n" + RULES + GROUP_EXTRA.get(it["group"], "") +
        "\n원문:\n" + it["text"] + "\n"
    )


def clean_text(t):
    t = (t or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t).strip()
    if len(t) > 1 and t[0] == '"' and t[-1] == '"':
        t = t[1:-1].strip()
    return t


def _d10_rules_on(domain):
    """도메인별 0토큰 규칙 스위치. D10_RULES_<DOMAIN>=1 단독 ON, 미설정 시 기존 D10_RULES=1 호환."""
    val = os.getenv("D10_RULES_" + str(domain).upper())
    if val is not None:
        return val.strip() == "1"
    return os.getenv("D10_RULES") == "1"


def d10_edit(item):
    """Only terminal endings in draft prose. Retain the existing review process.

    '해요'는 형용사(중요해요/필요해요/가능해요/피곤해요)에서 '한다'로 치환하면
    비문이 되므로 치환표에서 제외한다. POLITE_RE 에 걸려 최종 거절("")된다.
    """
    import re
    src = item["text"]
    # 아니다 ends with 니다 but is already plain Korean. Preserve it exactly.
    if (item["group"] in ("concept", "explain", "note_mixed") and "아니다" in src
            and not POLITE_RE.search(src.replace("아니다", "")) and quality_ok(src, src)):
        return src
    if item["group"] not in ("concept", "explain", "note_mixed") or re.search(r'["“”\x60]', src):
        return ""
    table = {"입니다": "이다", "합니다": "한다", "됩니다": "된다", "있습니다": "있다",
             "없습니다": "없다", "습니다": "다"}
    result = re.sub(r'(입니다|합니다|됩니다|있습니다|없습니다|(?<=[았었였])습니다)(?=[.!?](?:\s|$)|$)',
                    lambda m: table[m[0]], src)
    # 261230 지뢰수정: '해요'→'한다' 치환 제거(형용사 비문 방지)
    endings = {"씁니다": "쓴다", "나옵니다": "나온다", "있어요": "있다", "다릅니다": "다르다",
               "않습니다": "않는다", "냅니다": "낸다", "갈립니다": "갈린다", "틀립니다": "틀린다",
               "지릅니다": "지른다", "없앱니다": "없앤다", "남습니다": "남는다", "아닙니다": "아니다",
               "남깁니다": "남긴다", "풀립니다": "풀린다", "다집니다": "다진다"}
    result = re.sub("(" + "|".join(endings) + r")(?=[.!?](?:\s|$)|$)", lambda m: endings[m[0]], result)
    if result == src or POLITE_RE.search(result.replace("아니다", "")) or not quality_ok(result, src):
        return ""
    return result


def quality_ok(t, orig):
    if not t or len(t) < max(40, int(len(orig or "") * 0.4)):
        return False
    if POLITE_END.search(t):
        return False
    if korean_ratio(t) < 0.35:
        return False
    if "```" in t:
        return False
    if META_EN.search(t):
        return False
    return True


def style_warnings(t, orig):
    w = []
    if POLITE_END.search(t or ""):
        w.append("polite_ending")
    if len(t or "") < max(40, int(len(orig or "") * 0.4)):
        w.append("too_short")
    if "```" in (t or ""):
        w.append("code_fence")
    return w


def atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def collect():
    """4묶음 186건 수집 — 라이브 JSON 은 읽기만 한다."""
    qb = json.load(open(QB, encoding="utf-8"))["items"]
    con = json.load(open(CONCEPTS, encoding="utf-8"))
    cs = con.get("concepts") or con.get("items") or []
    notes = json.load(open(NOTES, encoding="utf-8"))["notes"]
    out = []
    for c in qb:
        t = c.get("explain") or ""
        if is_mixed(t):
            out.append({"id": str(c.get("id")), "group": "explain", "subject": c.get("subject", ""),
                        "title": (c.get("q") or "")[:80], "text": t})
    for c in cs:
        t = c.get("body_md") or ""
        if is_mixed(t) and not c.get("needs_rewrite"):
            out.append({"id": str(c.get("concept_id")), "group": "concept", "subject": c.get("category", ""),
                        "title": c.get("title", ""), "text": t})
    for n in notes.values():
        t = n.get("note") or ""
        if is_mixed(t):
            out.append({"id": str(n.get("id")), "group": "note_mixed", "subject": n.get("subject", ""),
                        "title": "", "text": t})
        elif is_eng(t):
            out.append({"id": str(n.get("id")), "group": "note_eng", "subject": n.get("subject", ""),
                        "title": "", "text": t})
    _seen = {}
    for _it in out:
        _base = str(_it["group"]) + ":" + str(_it["id"])
        _seen[_base] = _seen.get(_base, 0) + 1
        _it["uid"] = _base + "#" + str(_seen[_base])
    return out


def group_counts(items):
    c = {"explain": 0, "concept": 0, "note_mixed": 0, "note_eng": 0}
    for it in items:
        c[it["group"]] = c.get(it["group"], 0) + 1
    return c


def _int_env(name, default):
    try:
        return int(float(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _float_env(name, default):
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _guard_tripped(agent="study_stage2"):
    try:
        import llm_proxy_guard as _g
        return bool(_g.enabled() and _g.error_loop_tripped(agent))
    except Exception:
        return False


def _circuit_blocked():
    try:
        st = fh.circuit_status() or {}
        prov = st.get("providers") or {}
        if not prov:
            return False
        try:
            _steps = fh.router_primary_steps() if fh.cfnv_first_enabled() else []
        except Exception:
            _steps = []
        eids = [s[0] for s in (_steps or []) if s] or ["cloudflare", "nvidia"]
        eids = [e for e in eids if e in prov]
        if not eids:
            return False
        return all((prov.get(e) or {}).get("state") == "OPEN" for e in eids)
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if os.getenv("STUDY_STAGE2_S03_ENABLED", "1").strip().lower() in ("0", "false", "off", "no"):
        print("[S03] STUDY_STAGE2_S03_ENABLED=0 — 종료(아무 것도 쓰지 않음)", flush=True)
        return

    items = collect()
    gc = group_counts(items)
    print(f"[S03] selected total={len(items)} groups={gc} expect={EXPECT}", flush=True)
    if a.dry_run:
        for it in items[:3]:
            print(" -", it["group"], it["id"], len(it["text"]), flush=True)
        return

    if a.limit:
        items = items[: a.limit]

    outpath = os.path.join(OUTDIR, OUT_NAME)
    statepath = os.path.join(STATE_DIR, f"stage2_draft_progress_{SLICE}.json")

    done = {}
    if os.path.exists(statepath):
        try:
            done = json.load(open(statepath, encoding="utf-8"))
        except Exception:
            done = {}

    lock = threading.Lock()
    results = dict(done)
    total = len(items)
    start = time.time()
    stop_evt = threading.Event()
    fail_streak = {"n": 0}
    _fail_limit = max(1, _int_env("STUDY_STAGE2_FAIL_LIMIT", 3))
    _max_calls = max(1, _int_env("STUDY_STAGE2_MAX_CALLS", 260))
    _cooldown = max(0.0, _float_env("STUDY_STAGE2_COOLDOWN_SEC", 1.5))
    budget = {"calls": 0, "last": 0.0, "why": ""}

    def _should_stop():
        return stop_evt.is_set() or _guard_tripped() or _circuit_blocked()

    def _reserve_call():
        with lock:
            if budget["calls"] >= _max_calls:
                budget["why"] = "호출 상한"
                return False
            now = time.time()
            wait = max(0.0, budget["last"] + _cooldown - now)
            budget["last"] = now + wait
            budget["calls"] += 1
        if wait > 0:
            time.sleep(wait)
        return True

    def work(it):
        cid = it["uid"]
        local = d10_edit(it) if _d10_rules_on("STUDY") else ""
        if not local:
            # 261231-680 p03 실배선: 이미 평문/안전 어미변환/미변경 재사용이면 LLM 생략.
            # PREFILTER_STAGE2_DRAFT_V1=0 이면 call_llm 반환 -> 기존 경로.
            try:
                import sys as _sys
                _zt = os.path.join(os.path.dirname(os.path.abspath(__file__)), "neon_live_c")
                if _zt not in _sys.path:
                    _sys.path.insert(0, _zt)
                from pre_filter_hooks.p03_stage2_draft_prefilter import prefilter_stage2_item
                _pre = prefilter_stage2_item(it, prev_done=results)
                if _pre.get("action") in ("zero_token", "skip_unchanged") and str(_pre.get("text") or "").strip():
                    local = str(_pre["text"])
            except Exception:
                local = ""
        prompt_text = "" if local else build_prompt(it)
        for attempt in range(3):
            if not local and _should_stop():
                time.sleep(4)
                continue
            if not local and not _reserve_call():
                stop_evt.set()
                return cid, None
            try:
                # 261231 SLOT2-GHOST: 출력 레코드의 티켓(261230-154)을 LLM 호출 귀속에도 넘긴다. 롤백 STUDY_STAGE2_TICKET_ATTRIB_V1=0
                _s2_tid = None if os.getenv("STUDY_STAGE2_TICKET_ATTRIB_V1", "1").strip().lower() in ("0", "false", "off", "no") else "261230-154"
                txt = local or fh.free_round_robin(prompt_text, max_tokens=2400, timeout=60,
                                          agent="study_stage2", ticket_id=_s2_tid)
            except Exception:
                txt = ""
            txt = local or clean_text(txt)
            if quality_ok(txt, it["text"]):
                with lock:
                    fail_streak["n"] = 0
                return cid, {
                    "uid": cid,
                    "id": it["id"],
                    "group": it["group"],
                    "subject": it.get("subject", ""),
                    "title": it.get("title", ""),
                    "orig_len": len(it["text"]),
                    "orig_sha1": hashlib.sha1(it["text"].encode("utf-8")).hexdigest()[:12],
                    "draft_text": txt,
                    "model": ("rule_unchanged" if local == it["text"] else "rule_endings") if local else "free_round_robin",
                    "style_warnings": style_warnings(txt, it["text"]),
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
            with lock:
                fail_streak["n"] += 1
            time.sleep(min(12.0, max(2.0, _cooldown * (2 ** attempt))))
        return cid, None

    todo = [it for it in items if it["uid"] not in results]
    print(f"[S03] total={total} done={len(results)} todo={len(todo)}", flush=True)

    def _flush():
        with lock:
            atomic_write(statepath, results)
            out_items = [results[it["uid"]] for it in items if it["uid"] in results]
            atomic_write(outpath, {
                "ticket": "261230-154",
                "slice": SLICE,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "live_untouched": True,
                "count": len(out_items),
                "expected": total,
                "groups": group_counts(items),
                "items": out_items,
            })

    stopped = False
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(work, it): it for it in todo}
        n = 0
        for fut in as_completed(futs):
            cid, rec = fut.result()
            n += 1
            if rec:
                with lock:
                    results[cid] = rec
            if stop_evt.is_set() and not stopped:
                stopped = True
                for _f in futs:
                    _f.cancel()
            if stopped or n % 5 == 0 or n == len(todo):
                _flush()
                print(f"[S03] {n}/{len(todo)} done={len(results)} elapsed={int(time.time()-start)}s", flush=True)
                if stopped:
                    print(f"[S03] STOPPED({budget['why'] or '연속 실패'}) calls={budget['calls']}/{_max_calls}", flush=True)
                    break
    if stopped:
        return

    _flush()
    print(f"[S03] FINAL count={len(results)}/{total} -> {outpath}", flush=True)


if __name__ == "__main__":
    main()
