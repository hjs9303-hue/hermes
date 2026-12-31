#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261229-250 — 문제은행 해요체 해설 349건 명료체 정화 초안 (라이브 무수정).
S03 초안 생성기와 같은 규칙·검증을 쓰되 대상은 HAEYO_RE(에요|예요|해요|습니다|입니다) explain 349건.
사용: python3 s05_haevo_draft.py [--limit N] [--workers 4] [--dry-run]
"""
import argparse, hashlib, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import free_llm_helper as fh

DATA_DIR = "/home/fred9303/.hermes/services/runtime/dashboard/data"
QB = os.path.join(DATA_DIR, "study_question_bank.json")
OUTDIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/candidates/study_stage2"
STATE_DIR = "/home/fred9303/.hermes/state"
SLICE = "S05"
OUT_NAME = "S05_haevo_clean_261229-250.json"
HAEYO_RE = re.compile(r"(에요|예요|해요|습니다|입니다)")
POLITE_END = re.compile(r"(해요|예요|이에요|어요|아요|돼요|습니다|합니다|입니다|니다)(?=[\s.,!?)\n]|$)")
META_EN = re.compile(r"(?i)(\bi'll\b|\bi will\b|\bhere'?s\b|\bsection \d|\blet me\b)")

RULES = (
    "1. 문체는 '~이다 / ~한다' 명료체다. '해요/예요/이에요/어요/아요/돼요/습니다/합니다/니다' 같은 "
    "존댓말·구어체 어미를 쓰지 않는다.\n"
    "2. 원문의 뜻·숫자·수식·단위·보기 번호·정답 기호·고유명·굵게(**) 표시는 그대로 둔다. 새 사실을 지어내지 않는다.\n"
    "3. 사람 이름·가족·기관 언급은 넣지 않는다.\n"
    "4. 다시 쓴 본문만 출력한다. 머리말·설명·코드블록·따옴표는 붙이지 않는다.\n"
    "5. 문제 해설의 논지는 그대로 두고 어미만 명료체로 고친다. 줄바꿈 구조를 유지한다.\n"
)


def build_prompt(text):
    return ("너는 한국 기계 기술사 학습노트의 편집자다. 아래 문제 해설을 명료체로 다듬는다.\n\n"
            "규칙:\n" + RULES + "\n원문:\n" + text + "\n")


def clean_text(t):
    t = (t or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t).strip()
    if len(t) > 1 and t[0] == '"' and t[-1] == '"':
        t = t[1:-1].strip()
    return t


def korean_ratio(t):
    return sum(1 for ch in t if "가" <= ch <= "힣") / max(1, len(t))


def quality_ok(t, orig):
    if not t or len(t) < max(20, int(len(orig or "") * 0.5)):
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


def _shared_draft(prompt, original):
    if os.getenv("STUDY_HAEVO_SHARED_CACHE_V1", "1") == "0":
        return ""
    import sqlite3
    from contextlib import closing
    try:
        import shared_explain_cache as cache
        # Read the existing cache only. Exact inputs avoid unrelated explanations.
        keys = (cache.source_sha256(prompt, "study_stage2", ""),
                cache.source_sha256(prompt, "easy_korean", ""),
                hashlib.sha256(prompt.encode()).hexdigest())
        uri = cache.resolve_db_path().resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2.0)) as con:
            rows = dict(con.execute("SELECT source_sha256, explain_text FROM explain_cache "
                                    "WHERE source_sha256 IN (?, ?, ?)", keys))
        for key in keys:
            candidate = clean_text(rows.get(key))
            if quality_ok(candidate, original):
                return candidate
    except (ImportError, OSError, sqlite3.Error, TypeError, AttributeError) as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return ""


def collect():
    qb = json.load(open(QB, encoding="utf-8"))["items"]
    out = []
    for c in qb:
        t = c.get("explain") or ""
        if HAEYO_RE.search(t):
            out.append({"uid": "explain:" + str(c.get("id")), "id": str(c.get("id")),
                        "group": "explain", "subject": c.get("subject", ""),
                        "title": (c.get("q") or "")[:80], "text": t})
    return out


def atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if os.getenv("STUDY_S05_ENABLED", "1").strip() == "0":
        print("[S05] disabled"); return
    items = collect()
    print(f"[S05] selected total={len(items)}", flush=True)
    if a.dry_run:
        for it in items[:3]:
            print(" -", it["id"], len(it["text"])); return
    if a.limit:
        items = items[: a.limit]
    outpath = os.path.join(OUTDIR, OUT_NAME)
    statepath = os.path.join(STATE_DIR, "stage2_draft_progress_S05.json")
    results = {}
    if os.path.exists(statepath):
        try:
            results = json.load(open(statepath, encoding="utf-8"))
        except Exception:
            results = {}
    lock = threading.Lock()
    start = time.time()
    max_calls = 900

    def work(it):
        prompt = build_prompt(it["text"])
        shared = _shared_draft(prompt, it["text"])
        for attempt in range(3):
            try:
                # 261231 WAVE2-ATTR: 실제 작업 티켓(261229-250)을 신원으로 실어 llm-usage 귀속을 정직하게 남긴다.
                txt = shared or fh.free_round_robin(prompt, max_tokens=1600, timeout=60,
                                            agent="study_haevo250", ticket_id="261229-250")
            except Exception:
                txt = ""
            txt = clean_text(txt)
            if quality_ok(txt, it["text"]):
                return it["uid"], {
                    "uid": it["uid"], "id": it["id"], "group": "explain",
                    "subject": it.get("subject", ""), "title": it.get("title", ""),
                    "orig_len": len(it["text"]),
                    "orig_sha1": hashlib.sha1(it["text"].encode("utf-8")).hexdigest()[:12],
                    "draft_text": txt, "model": "shared_explain_cache" if shared else "free_round_robin",
                    "style_warnings": [],
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
            if os.getenv("STUDY_HAEVO_SHARED_CACHE_V1", "1") != "0" and fh.caller_cooldown_remaining("study_haevo250") > 0:
                break
            time.sleep(2 + attempt * 2)
        return it["uid"], None

    todo = [it for it in items if it["uid"] not in results]
    print(f"[S05] total={len(items)} done={len(results)} todo={len(todo)}", flush=True)

    def flush():
        with lock:
            atomic_write(statepath, results)
            out_items = [results[it["uid"]] for it in items if it["uid"] in results]
            atomic_write(outpath, {
                "ticket": "261229-250", "slice": SLICE,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "live_untouched": True, "count": len(out_items), "expected": len(items),
                "groups": {"explain": len(items)}, "items": out_items,
            })

    n = 0
    fails = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(work, it): it for it in todo}
        for fut in as_completed(futs):
            uid, rec = fut.result()
            n += 1
            if rec:
                with lock:
                    results[uid] = rec
            else:
                fails += 1
            if n % 5 == 0 or n == len(todo):
                flush()
                print(f"[S05] {n}/{len(todo)} ok={len(results)} fails={fails} elapsed={int(time.time()-start)}s", flush=True)
    flush()
    print(f"[S05] FINAL count={len(results)}/{len(items)} fails={fails} -> {outpath}", flush=True)


if __name__ == "__main__":
    main()
