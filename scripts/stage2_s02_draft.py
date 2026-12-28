#!/usr/bin/env python3
"""261225-STUDY-STAGE2-PARENT — Stage 2 초안 생성기 S02 (문제은행 해설 다시쓰기, 라이브 무수정).

무료 LLM(free_llm_helper.free_round_robin)으로 study_question_bank.json 의
needs_rewrite 94건(explain_truncated/tiny/empty/answer_missing) 해설을
'~이다/~한다' 명료체 초안으로 다시 쓴다. 출력은 candidates/study_stage2/ 에만 쓴다.

사용:
  python3 stage2_s02_draft.py --slice S02 [--limit N] [--workers 3]

특징 (stage2_s01_draft.py 와 동일한 폭주 차단 가드)
  - 이어하기: ~/.hermes/state/stage2_draft_progress_<slice>.json 에 완료 id 기록.
  - 원자적 쓰기: temp 파일에 쓰고 os.replace.
  - 라이브 JSON 은 읽기만 한다.
"""
import argparse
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

DATA = "/home/fred9303/.hermes/services/runtime/dashboard/data/study_question_bank.json"
OUTDIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/candidates/study_stage2"
STATE_DIR = "/home/fred9303/.hermes/state"

POLITE_RE = re.compile(r"(해요|예요|이에요|습니다|합니다|이죠|하죠|거든요|는데요|네요)(?=[\s.,!?)\n]|$)")


def style_warnings(text, orig_len):
    w = []
    if POLITE_RE.search(text):
        w.append("polite_ending")
    if len(text) < max(60, int(orig_len * 0.4)):
        w.append("too_short")
    if "```" in text:
        w.append("code_fence")
    return w


def build_prompt(c):
    q = c.get("q", "")
    ch = c.get("choices") or []
    ans = (c.get("answer") or "").strip()
    ex = (c.get("explain") or "").strip()
    return (
        "너는 한국 기계 기술사 기출 문제 해설의 편집자다. 아래 문제의 해설(explain)을 다시 쓴다.\n\n"
        "규칙:\n"
        "1. 문체는 '~이다 / ~한다' 명료체다. '해요/예요/습니다/합니다' 같은 존댓말·구어체는 쓰지 않는다.\n"
        "2. 담백한 개조식으로, 왜 그 답인지 풀이를 핵심 1~3줄로 정리하고 쉬운 비유 1줄을 넣는다.\n"
        "3. 숫자·수식·단위·보기 번호·정답 기호는 원문 그대로 둔다. 새 사실을 지어내지 않는다.\n"
        "4. 정답 칸이 비어 있으면 정답을 지어내지 말고 '정답 미표기(검수 필요)'라고만 적는다.\n"
        "5. 사람 이름·가족·기관 언급은 넣지 않는다.\n"
        "6. 다시 쓴 해설만 출력한다. 머리말·설명·코드블록·따옴표는 붙이지 않는다.\n\n"
        f"문제: {q}\n"
        f"보기: {' / '.join(str(x) for x in ch) if ch else '(없음)'}\n"
        f"정답(원본): {ans if ans else '(비어 있음)'}\n"
        "원문 해설:\n"
        f"{ex if ex else '(비어 있음)'}\n"
    )


META_MARKERS = ("Choices:", "Original answer", "Original explanation", "Deconstruct",
                "Reasoning", "Final answer", "Instructions", "```", "**")


def korean_ratio(t):
    return sum(1 for ch in t if "가" <= ch <= "힣") / max(1, len(t))


def quality_ok(t):
    if not t or len(t) < 40:
        return False
    if korean_ratio(t) < 0.45:
        return False
    if any(m in t for m in META_MARKERS):
        return False
    return True


def clean_text(t):
    t = (t or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t).strip()
    return t


def atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _backoff_enabled():
    return os.getenv("STUDY_STAGE2_BACKOFF_V1", "1").strip() != "0"


def _guard_tripped(agent="study_stage2"):
    try:
        import llm_proxy_guard as _g
        return bool(_g.enabled() and _g.error_loop_tripped(agent))
    except Exception:
        return False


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
    ap.add_argument("--slice", default="S02")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    sl = a.slice

    src = json.load(open(DATA, encoding="utf-8"))
    items = [c for c in src["items"] if c.get("needs_rewrite")]
    if a.limit:
        items = items[: a.limit]

    outpath = os.path.join(OUTDIR, f"{sl}_question_bank.json")
    statepath = os.path.join(STATE_DIR, f"stage2_draft_progress_{sl}.json")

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
    is_backoff = _backoff_enabled()
    stop_evt = threading.Event()
    fail_streak = {"n": 0}
    try:
        _fail_limit = max(1, int(os.getenv("STUDY_STAGE2_FAIL_LIMIT", "3")))
    except ValueError:
        _fail_limit = 3
    _max_calls = max(1, _int_env("STUDY_STAGE2_MAX_CALLS", 150))
    _cooldown = max(0.0, _float_env("STUDY_STAGE2_COOLDOWN_SEC", 2.0))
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

    def work(c):
        cid = c["id"]
        for attempt in range(3):
            if is_backoff and _should_stop():
                stop_evt.set()
                return cid, None
            if is_backoff and not _reserve_call():
                stop_evt.set()
                return cid, None
            if is_backoff and _should_stop():
                stop_evt.set()
                return cid, None
            try:
                txt = fh.free_round_robin(build_prompt(c), max_tokens=1200, timeout=60,
                                          agent="study_stage2")
            except Exception:
                txt = ""
            txt = clean_text(txt)
            if quality_ok(txt):
                if is_backoff:
                    with lock:
                        fail_streak["n"] = 0
                return cid, {
                    "id": cid,
                    "q": (c.get("q") or "")[:120],
                    "answer_orig": c.get("answer") or "",
                    "reasons": c.get("rewrite_reasons") or [],
                    "orig_len": len(c.get("explain") or ""),
                    "draft_text": txt,
                    "model": "free_round_robin",
                    "style_warnings": style_warnings(txt, len(c.get("explain") or "")),
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
            if is_backoff:
                with lock:
                    fail_streak["n"] += 1
                    _fs = fail_streak["n"]
                if _fs >= _fail_limit or _should_stop():
                    if not budget["why"]:
                        budget["why"] = "연속 실패/회로 열림/error_hash_stop"
                    stop_evt.set()
                    return cid, None
                if _cooldown > 0:
                    time.sleep(min(30.0, _cooldown * (2 ** min(attempt, 3))))
                continue
            time.sleep(3)
        return cid, None

    todo = [c for c in items if c["id"] not in results]
    print(f"[{sl}] total={total} done={len(results)} todo={len(todo)}", flush=True)

    stopped = False
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(work, c): c for c in todo}
        n = 0
        for fut in as_completed(futs):
            cid, rec = fut.result()
            n += 1
            if rec:
                with lock:
                    results[cid] = rec
            if is_backoff and stop_evt.is_set() and not stopped:
                stopped = True
                for _f in futs:
                    _f.cancel()
            if stopped or n % 5 == 0 or n == len(todo):
                with lock:
                    atomic_write(statepath, results)
                    out_items = [results[c["id"]] for c in items if c["id"] in results]
                    atomic_write(outpath, {
                        "ticket": "261225-STUDY-STAGE2-PARENT",
                        "slice": sl,
                        "generated_at": datetime.now().isoformat(timespec="seconds"),
                        "live_untouched": True,
                        "count": len(out_items),
                        "expected": total,
                        "items": out_items,
                    })
                print(f"[{sl}] {n}/{len(todo)} done={len(results)} elapsed={int(time.time()-start)}s", flush=True)
                if stopped:
                    print(f"[{sl}] STOPPED({budget['why'] or '연속 실패/error_hash_stop'}) calls={budget['calls']}/{_max_calls} — 남은 작업 중단(완료분 저장)", flush=True)
                    break
    if stopped:
        return

    out_items = [results[c["id"]] for c in items if c["id"] in results]
    atomic_write(outpath, {
        "ticket": "261225-STUDY-STAGE2-PARENT",
        "slice": sl,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "live_untouched": True,
        "count": len(out_items),
        "expected": total,
        "items": out_items,
    })
    print(f"[{sl}] FINAL count={len(out_items)}/{total} -> {outpath}", flush=True)


if __name__ == "__main__":
    main()
