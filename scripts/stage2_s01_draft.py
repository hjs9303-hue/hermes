#!/usr/bin/env python3
"""261225-STUDY-STAGE2-PARENT — Stage 2 초안 생성기 (라이브 무수정, 초안 전용).

무료 LLM(free_llm_helper.free_round_robin)으로 needs_rewrite 항목을
'~이다/~한다' 명료체 초안으로 다시 쓴다. 출력은 candidates/study_stage2/ 에만 쓴다.

사용:
  python3 stage2_s01_draft.py --slice S01 [--limit N] [--workers 3]

특징
  - 이어하기: ~/.hermes/state/stage2_draft_progress_<slice>.json 에 완료 id 기록.
  - 원자적 쓰기: temp 파일에 쓰고 os.replace. 실패하면 기존 출력 파일을 건드리지 않는다.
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

DATA = "/home/fred9303/.hermes/services/runtime/dashboard/data/study_jinri_concepts.json"
OUTDIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/candidates/study_stage2"
STATE_DIR = "/home/fred9303/.hermes/state"

POLITE_RE = re.compile(r"(해요|예요|이에요|습니다|합니다|이죠|하죠|거든요|는데요|네요)(?=[\s.,!?)\n]|$)")


def style_warnings(text, orig_len):
    w = []
    if POLITE_RE.search(text):
        w.append("polite_ending")
    if len(text) < max(80, int(orig_len * 0.4)):
        w.append("too_short")
    if "```" in text:
        w.append("code_fence")
    return w


def build_prompt(c):
    return (
        "너는 한국 기계 기술사 학습 자료의 편집자다. 아래 개념 카드 본문을 다시 쓴다.\n\n"
        "규칙:\n"
        "1. 문체는 '~이다 / ~한다' 명료체다. '해요/예요/습니다/합니다' 같은 존댓말·구어체는 쓰지 않는다.\n"
        "2. 담백한 개조식으로 쓴다. 핵심 요약 1줄과 쉬운 원리나 비유 1줄을 넣는다.\n"
        "3. 숫자·수식·단위·기호·정답 번호·출처 표기는 원문 그대로 둔다. 새 사실을 지어내지 않는다.\n"
        "4. 원문의 내용을 빠뜨리지 않는다. 길이를 억지로 줄이지 않는다.\n"
        "5. 사람 이름·가족·기관 언급은 넣지 않는다.\n"
        "6. 다시 쓴 본문만 출력한다. 머리말·설명·코드블록·따옴표는 붙이지 않는다.\n\n"
        f"제목: {c.get('title', '')}\n"
        "원문:\n"
        f"{c.get('body_md', '')}\n"
    )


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
    """STUDY_STAGE2_BACKOFF_V1=0 이면 예전 동작(연속 실패에도 계속 시도)으로 롤백."""
    return os.getenv("STUDY_STAGE2_BACKOFF_V1", "1").strip() != "0"


def _guard_tripped(agent="study_stage2"):
    """LLM_PROXY_GUARD error_hash_stop(같은 오류 3연속) 상태면 True."""
    try:
        import llm_proxy_guard as _g
        return bool(_g.enabled() and _g.error_loop_tripped(agent))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slice", default="S01")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    sl = a.slice

    src = json.load(open(DATA, encoding="utf-8"))
    items = [c for c in src["concepts"] if c.get("needs_rewrite")]
    if a.limit:
        items = items[: a.limit]

    outpath = os.path.join(OUTDIR, f"{sl}_concepts.json")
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

    def work(c):
        cid = c["concept_id"]
        for attempt in range(3):
            if is_backoff and (stop_evt.is_set() or _guard_tripped()):
                stop_evt.set()
                return cid, None
            try:
                txt = fh.free_round_robin(build_prompt(c), max_tokens=1400, timeout=60,
                                          agent="study_stage2")
            except Exception:
                txt = ""
            txt = clean_text(txt)
            if txt and len(txt) >= 60:
                if is_backoff:
                    with lock:
                        fail_streak["n"] = 0
                return cid, {
                    "id": cid,
                    "title": c.get("title", ""),
                    "reasons": c.get("rewrite_reasons") or [],
                    "orig_len": len(c.get("body_md", "")),
                    "draft_text": txt,
                    "model": "free_round_robin",
                    "style_warnings": style_warnings(txt, len(c.get("body_md", ""))),
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
            if is_backoff:
                with lock:
                    fail_streak["n"] += 1
                    _fs = fail_streak["n"]
                if _fs >= _fail_limit or _guard_tripped():
                    stop_evt.set()
                    return cid, None
            time.sleep(3)
        return cid, None

    todo = [c for c in items if c["concept_id"] not in results]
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
                    out_items = [results[c["concept_id"]] for c in items if c["concept_id"] in results]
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
                    print(f"[{sl}] STOPPED 연속 실패/error_hash_stop 감지 — 남은 작업 중단(완료분 저장)", flush=True)
                    break
    if stopped:
        return

    out_items = [results[c["concept_id"]] for c in items if c["concept_id"] in results]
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
