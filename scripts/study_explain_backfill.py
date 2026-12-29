#!/usr/bin/env python3
"""《기계의 진리》 1,493문제 무료 AI 1~2줄 핵심 해설 사전 생성 배치.

티켓: 261225-P2-STUDY-JINRI-EXPLAIN-BACKFILL
  - 대상: services/runtime/dashboard/data/study_question_bank.json 의 기계의진리 1,493문항
  - 출력: state/study_explain_cache.json  (id -> {text, len, source, ts})
  - 방식: 무료 LLM(0원)만 사용. free_llm_helper.explain_wrong_item() →
          free_llm_helper.free_round_robin()(무료 4종 라운드로빈) →
          로컬 무료 프록시(127.0.0.1:18081, model=auto: nvidia 무료 키풀 라운드로빈) 순서로 폴백.
  - 공용 해설 캐시(261228 실배선): call_explain 이 shared_explain_cache.explain(app_id='study_backfill') 를 먼저 거친다.
          같은 문제·오답 해시면 LLM 0회(cache_hit), 처음이면 위 무료 경로 1회 결과를 공용 DB에 저장.
          롤백(1초): SHARED_EXPLAIN_STUDY_HOOK_V1=0 → 예전 call_explain 그대로.
  - 멱등: 캐시에 있고 품질검증(len>=15 등)을 통과한 항목은 건너뛴다.
  - 품질: len>=15, 문장 종결부호/어미로 끝(잘림 거부), 자리표시 문구 거부, 마크다운 정리.
  - --apply-gaps: 빈/부실 해설(원문 explain 이 비었거나 15자 미만)과 자리표시 노트(19건)를
                 캐시 해설로 보강한다(정상 해설은 건드리지 않음). 실행 전 백업 필수.
  - --backup: 대상 파일을 scripts/backups/jinri_explain_261225/ 에 백업한다.

사용:
  python3 study_explain_backfill.py --limit 20            # 20건만 생성
  python3 study_explain_backfill.py --workers 4           # 남은 전부 생성(멱등)
  python3 study_explain_backfill.py --apply-gaps --backup # 부실 해설/노트 보강
  python3 study_explain_backfill.py --status              # 현황 출력
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

H = pathlib.Path("/home/fred9303/.hermes")
DASH = H / "services/runtime/dashboard"
QBANK = DASH / "data" / "study_question_bank.json"
NOTES_DATA = DASH / "data" / "study_jinri_notes.json"
NOTES_STATIC = DASH / "static/shared/study_jinri_notes.json"
CACHE = H / "state" / "study_explain_cache.json"
STATUS = H / "state" / "study_explain_backfill_status.json"
BACKUP_DIR = H / "scripts/backups/jinri_explain_261225"
PROXY_URL = "http://127.0.0.1:18081/v1/chat/completions"
AGENT = "study_explain_backfill"
TICKET = "261225-P2-STUDY-JINRI-EXPLAIN-BACKFILL"
MIN_LEN = 15
MAX_LEN = 340
GAP_EXPLAIN_MAX = 15  # 원문 해설이 이 길이 미만이면 '빈/부실'로 본다

# 직전 배치(batch_study_1039)가 프롬프트 예시 문구를 그대로 뱉은 자리표시 노트
_HOLLOW_PAT = re.compile(
    r"(정답이 되는 이유와 원리|헷갈리기 쉬운 개념·보기 차이|일상 사물에 빗댄 쉬운 설명 1줄)"
)
_BAD_TEXT_PAT = re.compile(
    r"(정답이 되는 이유와 원리|헷갈리기 쉬운 개념·보기 차이|일상 사물에 빗댄|이 문제에서 헷갈리기|"
    r"문제/개념:|오답/헷갈린점:)"
)
_END_OK_CHARS = set(".?!~)]}\"'”’")
_END_OK_TAIL = re.compile(r"(다|요|음|함|됨|임|람|큼|듦|냄|씀|짐|봄|죠|네|래|대)$")

_HELPER_LOCK = threading.Lock()
_IO_LOCK = threading.Lock()
_FH = None
_FH_TRIED = False


# ───────────────────────── 공용 유틸 ─────────────────────────
def now_iso() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def load_json(path: pathlib.Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json_atomic(path: pathlib.Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _helper():
    global _FH, _FH_TRIED
    if _FH_TRIED:
        return _FH
    with _HELPER_LOCK:
        if not _FH_TRIED:
            try:
                scripts_dir = str(H / "scripts")
                if scripts_dir not in sys.path:
                    sys.path.insert(0, scripts_dir)
                import free_llm_helper as _fh  # noqa: PLC0415

                _FH = _fh
            except Exception:
                _FH = None
            _FH_TRIED = True
    return _FH


# ───────────────────────── 품질 검증 ─────────────────────────
def clean_text(text) -> str:
    if not isinstance(text, str):
        return ""
    s = text.replace("\u202f", " ").replace("\u00a0", " ")
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = s.replace("```", " ")
    s = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", s)
    s = s.replace("**", "").replace("__", "")
    s = re.sub(r"\\\(|\\\)|\\\[|\\\]|\\,|\\;", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip("\"'“”‘’ ")
    return s


def is_valid_explain(text: str) -> bool:
    s = clean_text(text)
    if not (MIN_LEN <= len(s) <= MAX_LEN):
        return False
    if _BAD_TEXT_PAT.search(s):
        return False
    # "비유: ... 핵심: ... 함정:" 3줄 노트 형식이 그대로 오면 해설이 아니라 거부
    if s.startswith("비유:") and "핵심:" in s:
        return False
    if "\\" in s:  # LaTeX 잔여물은 평문 앱에서 깨지므로 거부
        return False
    last = s[-1]
    if last in _END_OK_CHARS or last.isdigit():
        return True
    return bool(_END_OK_TAIL.search(s))


def is_hollow_note(note: str) -> bool:
    return bool(note) and bool(_HOLLOW_PAT.search(note))


# ───────────────────────── 입력 데이터 ─────────────────────────
def load_jinri():
    bank = load_json(QBANK, {})
    items = [x for x in (bank.get("items") or []) if x.get("source_kind") == "기계의진리"]
    notes = (load_json(NOTES_STATIC, {}) or {}).get("notes") or {}
    return bank, items, notes


def answer_choice_text(it: dict) -> str:
    a = str(it.get("answer") or "").strip()
    if not a:
        return ""
    for c in it.get("choices") or []:
        if isinstance(c, str) and c.strip().startswith(a[0]):
            return c.strip()
    return ""


def build_prompt(it: dict, notes: dict) -> tuple[str, str]:
    qid = str(it.get("id"))
    stem = str(it.get("q") or "").strip()
    choices = " ".join(str(c).strip() for c in (it.get("choices") or []) if str(c).strip())
    ans = str(it.get("answer") or "").strip()
    act = answer_choice_text(it)
    exp = str(it.get("explain") or "").strip()
    note = str((notes.get(qid) or {}).get("note") or "").strip()
    hint = ""
    if len(exp) >= GAP_EXPLAIN_MAX:
        hint = "원문 해설: " + re.sub(r"\s+", " ", exp)[:280]
    elif note and not is_hollow_note(note):
        hint = "참고 메모: " + re.sub(r"\s+", " ", note)[:240]
    question = re.sub(r"\s+", " ", f"{stem} {choices}").strip()[:800]
    if ans:
        wrong = f"정답은 {ans} {act}.".strip()
        if hint:
            wrong += " " + hint
        ask = "핵심 원인을 쉬운 한글 1~2줄로 설명해 줘."
    else:
        # 원본 해설에 정답이 없는 문항(보기 모두 맞음 등) — 정답을 단정하지 말고 개념만 설명
        wrong = "정답 없음(원본에 보기 모두 맞음으로 표시). " + hint
        ask = "이 문항의 핵심 개념을 쉬운 한글 1~2줄로 설명해 줘. 없는 정답을 지어내지 마."
    wrong = wrong[:600]
    prompt = f"문제/개념: {question}\n오답/헷갈린점: {wrong}\n{ask}"
    return prompt[:1500], wrong


# ───────────────────────── 무료 LLM 호출 ─────────────────────────
def _helper_has_open_circuit(fh) -> bool:
    # 261228-ZERO-TOKEN-ALL-PICKLES: 주력 Cloudflare·NVIDIA(지금 체인) 회로를 본다.
    #   죽은 cerebras·groq·openrouter 대신 _explain_steps_now() 의 레인 전부가 열려 있을 때만 건넌다.
    #   1초 롤백: STUDY_EXPLAIN_CFNV_V1=0 → 예전 3종(any open) 그대로.
    try:
        if os.environ.get("STUDY_EXPLAIN_CFNV_V1", "1").strip() == "0":
            for eid in ("cerebras", "groq", "openrouter"):
                if fh.circuit_open(eid):
                    return True
            return False
        ids = []
        try:
            ids = [str(s[0]) for s in fh._explain_steps_now()]
        except Exception:
            ids = ["cloudflare", "nvidia", "gemini", "gemini_2"]
        ids = list(dict.fromkeys(ids))
        if not ids:
            return False
        return all(fh.circuit_open(eid) for eid in ids)
    except Exception:
        return False


def _proxy_call(prompt: str, timeout: int = 60) -> tuple[str, str]:
    body = json.dumps({
        "model": "auto",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 500,
        "temperature": 0.2,
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        PROXY_URL, data=body,
        headers={"Content-Type": "application/json", "x-hermes-agent": AGENT},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    ch = (data.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    text = msg.get("content") or msg.get("reasoning_content") or ""
    return str(text), str(data.get("model") or "")


SHARED_EXPLAIN_HOOK_FLAG = "SHARED_EXPLAIN_STUDY_HOOK_V1"


def _shared_explain_hook_on() -> bool:
    """261228 공용 해설 캐시 실배선 스위치(기본 1). 0/false/off 면 예전 call_explain 100% 그대로."""
    return os.getenv(SHARED_EXPLAIN_HOOK_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def call_explain(prompt: str, question: str, wrong: str, use_helper: bool = True,
                 use_proxy: bool = True) -> tuple[str, str]:
    """[261228 공용 해설 캐시 실배선] 해시 일치 캐시 히트 → LLM 0회(0원), 미스 → 기존 무료 경로 1회.

    공용 엔진 shared_explain_cache.explain(app_id="study_backfill") 를 거친다.
    롤백(1초): SHARED_EXPLAIN_STUDY_HOOK_V1=0 → 예전 call_explain 그대로.
    """
    if _shared_explain_hook_on():
        try:
            scripts_dir = "/home/fred9303/.hermes/scripts"
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            import shared_explain_cache as _sec
            res = _sec.explain(
                "study_backfill",
                str(question or "")[:64],
                str(prompt or ""),
                "",
                style="exam_explain",
                prompt_hint="study_jinri",
                timeout=15,
                llm_fn=lambda _p: _call_explain_legacy(prompt, question, wrong,
                                                       use_helper=use_helper, use_proxy=use_proxy)[0],
            )
            if res.get("source") in ("cache_hit", "llm_generated") and res.get("text"):
                _text = str(res["text"])
                _compound_receipt_explain(prompt, _text, 1 if res.get("source") == "llm_generated" else 0)
                return _text, "shared_explain_cache:" + str(res["source"])
            if res.get("source") == "zero_token_fallback":
                return str(res.get("text") or ""), "shared_explain_cache:zero_token_fallback"
        except Exception:
            pass
    _text, _src = _call_explain_legacy(prompt, question, wrong, use_helper=use_helper, use_proxy=use_proxy)
    _compound_receipt_explain(prompt, _text, 1)
    return _text, _src


# ── COMPOUND_LOOP_V1 훅(영수증 기록 전용) · 롤백: COMPOUND_LOOP_V1=0 ──
def _compound_receipt_explain(prompt: str, text: str, llm_calls: int) -> None:
    """검증 통과한 해설 1건을 compound_receipt_v1(source=support, kind=explain)에 영수증으로만 남긴다.
    조회·캐시 대체·반환값 변경 없음. 스위치 OFF(기본)·검증 실패·오류면 조용히 지나간다."""
    try:
        if os.getenv("COMPOUND_LOOP_V1", "0") != "1":
            return
        if llm_calls != 1 or not is_valid_explain(text):
            return
        scripts_dir = "/home/fred9303/.hermes/scripts"
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import hashlib
        from compound_modules.compound_router_data import reuse_key, remember_explain
        key = reuse_key(
            "explain",
            input_sha=hashlib.sha256(str(prompt or "").encode()).hexdigest(),
            version="study_explain_backfill/v1",
            dependency_sha=hashlib.sha256(b"exam_explain|study_jinri").hexdigest(),
            scope="study_backfill",
        )
        remember_explain(
            key,
            "backfill:%s:%d" % (key[:16], int(time.time())),
            answer=str(text),
            verified=True,
            llm_calls=1,
        )
    except Exception:
        pass


def _call_explain_legacy(prompt: str, question: str, wrong: str, use_helper: bool = True,
                         use_proxy: bool = True) -> tuple[str, str]:
    """무료 경로로 1~2줄 해설을 만든다. (정제된 text, source) — 전부 실패면 ("", "")."""
    fh = _helper() if use_helper else None
    if fh is not None:
        # 1) 티켓 지정 함수: free_llm_helper.explain_wrong_item() — 회로가 모두 열려 있으면 건너뜀
        try:
            if not _helper_has_open_circuit(fh):
                with _HELPER_LOCK:
                    raw = fh.explain_wrong_item(question, wrong)
                s = clean_text(raw)
                if is_valid_explain(s):
                    return s, "free_llm_helper.explain_wrong_item"
        except Exception:
            pass
        # 2) 무료 4종 라운드로빈(cerebras·groq·gemini·openrouter, max_tokens>=600)
        try:
            rr = getattr(fh, "free_round_robin", None)
            if callable(rr):
                raw = rr(prompt, max_tokens=500, timeout=15, agent=AGENT, max_tries=2)
                s = clean_text(raw)
                if is_valid_explain(s):
                    return s, "free_llm_helper.free_round_robin"
        except Exception:
            pass
    if use_proxy:
        # 3) 로컬 무료 프록시 라운드로빈(model=auto: nvidia 무료 키풀)
        for attempt in range(2):
            try:
                raw, model = _proxy_call(prompt)
                s = clean_text(raw)
                if is_valid_explain(s):
                    return s, "proxy_auto:" + (model or "unknown")
            except Exception:
                pass
            if attempt == 0:
                time.sleep(1.5)
    return "", ""


# ───────────────────────── 캐시·상태 ─────────────────────────
def load_cache() -> dict:
    d = load_json(CACHE, {})
    if not isinstance(d, dict) or not isinstance(d.get("items"), dict):
        d = {}
    d.setdefault("schema", "study_explain_cache/v1")
    d.setdefault("ticket", TICKET)
    d.setdefault("items", {})
    return d


def save_cache(cache: dict) -> None:
    cache["count"] = len(cache["items"])
    cache["updated_at"] = now_iso()
    with _IO_LOCK:
        save_json_atomic(CACHE, cache)


def write_status(**kw) -> None:
    st = load_json(STATUS, {}) or {}
    st.update(kw)
    st["updated_at"] = now_iso()
    with _IO_LOCK:
        save_json_atomic(STATUS, st)


def cached_ok(cache: dict, qid: str) -> bool:
    rec = cache.get("items", {}).get(qid)
    if not isinstance(rec, dict):
        return False
    return is_valid_explain(str(rec.get("text") or ""))


# ───────────────────────── 백업 ─────────────────────────
def do_backup() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    pairs = [
        (QBANK, "study_question_bank.json.bak_261225"),
        (NOTES_DATA, "study_jinri_notes.data.json.bak_261225"),
        (NOTES_STATIC, "study_jinri_notes.static_shared.json.bak_261225"),
        (CACHE, "study_explain_cache.json.bak_261225"),
    ]
    for src, name in pairs:
        if src.exists():
            dst = BACKUP_DIR / name
            if not dst.exists():
                shutil.copy2(src, dst)
                print(f"BACKUP {src} -> {dst}")
            else:
                print(f"BACKUP exists {dst}")


# ───────────────────────── 본 배치 ─────────────────────────
def run_backfill(args) -> int:
    bank, items, notes = load_jinri()
    total = len(items)
    cache = load_cache()
    todo = []
    for it in items:
        qid = str(it.get("id"))
        if cached_ok(cache, qid) and not args.refresh:
            continue
        todo.append(it)
    if args.gap_only:
        todo = [
            it for it in todo
            if len(str(it.get("explain") or "").strip()) < GAP_EXPLAIN_MAX
            or is_hollow_note(str((notes.get(str(it.get("id"))) or {}).get("note") or ""))
        ]
    print(f"total={total} cached_ok={total - len(todo) if not args.gap_only else 'n/a'} todo={len(todo)}")
    if args.limit and args.limit > 0:
        todo = todo[: args.limit]
    if args.dry_run:
        for it in todo[:10]:
            print("DRY", it.get("id"), len(str(it.get("explain") or "")))
        return 0

    lock = threading.Lock()
    done = [0]
    failed = []
    t_start = time.time()
    write_status(state="running", total=total, cached=len(cache["items"]), todo=len(todo),
                 done=0, fail=0, started_at=now_iso(), agent=AGENT)

    def work(it):
        qid = str(it.get("id"))
        prompt, wrong = build_prompt(it, notes)
        question = prompt.split("\n")[0].replace("문제/개념: ", "", 1)
        text, source = call_explain(prompt, question, wrong,
                                    use_helper=not args.no_helper, use_proxy=not args.no_proxy)
        if not text:
            return qid, None, None
        return qid, text, source

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(work, it): it for it in todo}
        for fut in as_completed(futs):
            it = futs[fut]
            qid = str(it.get("id"))
            try:
                qid, text, source = fut.result()
            except Exception as e:  # noqa: BLE001
                text, source = None, None
                failed.append({"id": qid, "error": str(e)[:120]})
            with lock:
                done[0] += 1
                if text:
                    cache["items"][qid] = {
                        "text": text, "len": len(text), "source": source, "ts": now_iso(),
                    }
                    if qid in {f.get("id") for f in failed}:
                        failed[:] = [f for f in failed if f.get("id") != qid]
                else:
                    if not any(f.get("id") == qid for f in failed):
                        failed.append({"id": qid, "error": "all_free_paths_failed"})
                if done[0] % 10 == 0 or done[0] == len(todo):
                    save_cache(cache)
                    write_status(state="running", total=total, cached=len(cache["items"]),
                                 todo=len(todo), done=done[0], fail=len(failed),
                                 elapsed_s=round(time.time() - t_start, 1),
                                 last_id=qid)
            if args.sleep and args.sleep > 0:
                time.sleep(args.sleep)

    save_cache(cache)
    failed_ids = [f["id"] for f in failed]
    write_status(state="done" if not failed else "done_with_fail",
                 total=total, cached=len(cache["items"]), todo=len(todo),
                 done=done[0], fail=len(failed), failed_ids=failed_ids[:50],
                 elapsed_s=round(time.time() - t_start, 1), finished_at=now_iso())
    print(f"FINISHED done={done[0]} ok={done[0] - len(failed)} fail={len(failed)} "
          f"cached={len(cache['items'])} elapsed={round(time.time() - t_start, 1)}s")
    if failed:
        print("FAILED_IDS", failed_ids[:30])
        return 1
    return 0


# ───────────────────────── 부실 해설·노트 보강 ─────────────────────────
def apply_gaps(backup: bool = False) -> int:
    if backup:
        do_backup()
    _, items, _ = load_jinri()
    cache = load_cache()
    citems = cache.get("items", {})
    bank = load_json(QBANK, {})
    bank_changed = 0
    gaps = 0
    for it in bank.get("items") or []:
        if it.get("source_kind") != "기계의진리":
            continue
        qid = str(it.get("id"))
        cur = str(it.get("explain") or "").strip()
        if len(cur) >= GAP_EXPLAIN_MAX:
            continue
        gaps += 1
        rec = citems.get(qid)
        txt = clean_text(str((rec or {}).get("text") or ""))
        if rec and is_valid_explain(txt):
            if cur != txt:
                it["explain"] = txt
                bank_changed += 1
    if bank_changed:
        save_json_atomic(QBANK, bank)
    print(f"QBANK gaps={gaps} filled={bank_changed}")

    # 자리표시 노트(19건) 보강 — 두 사본 모두
    notes_changed = 0
    notes_gaps = 0
    for pth in (NOTES_STATIC, NOTES_DATA):
        nd = load_json(pth, {})
        nmap = nd.get("notes") or {}
        ch = 0
        for qid, rec in nmap.items():
            note = str(rec.get("note") or "")
            if not is_hollow_note(note):
                continue
            if pth == NOTES_STATIC:
                notes_gaps += 1
            cr = citems.get(qid)
            txt = clean_text(str((cr or {}).get("text") or ""))
            if cr and is_valid_explain(txt):
                new_note = "핵심: " + txt
                if note != new_note:
                    rec["note"] = new_note
                    rec["ts"] = now_iso()
                    rec["model"] = "free-llm-roundrobin-261225"
                    ch += 1
        if ch:
            nd["updated_at"] = now_iso()
            save_json_atomic(pth, nd)
        if pth == NOTES_STATIC:
            notes_changed = ch
        print(f"NOTES {pth.name} changed={ch}")
    print(f"NOTES hollow={notes_gaps} filled={notes_changed}")
    return 0


def polish_cache() -> int:
    cache = load_cache()
    n = 0
    for qid, rec in cache.get("items", {}).items():
        t = str((rec or {}).get("text") or "")
        t2 = re.sub(r"^[\s*•·\-]+", "", t).strip()
        if t2 and t2 != t and is_valid_explain(t2):
            rec["text"] = t2
            rec["len"] = len(t2)
            n += 1
    save_cache(cache)
    print(f"POLISHED {n} / cached={cache['count']}")
    return 0


def print_status() -> int:
    bank, items, notes = load_jinri()
    cache = load_cache()
    citems = cache.get("items", {})
    ok = sum(1 for it in items if cached_ok(cache, str(it.get("id"))))
    gap_explain = sum(1 for it in items if len(str(it.get("explain") or "").strip()) < GAP_EXPLAIN_MAX)
    hollow = sum(1 for it in items if is_hollow_note(str((notes.get(str(it.get("id"))) or {}).get("note") or "")))
    srcs = {}
    for it in items:
        r = citems.get(str(it.get("id"))) or {}
        s = str(r.get("source") or "")
        key = s.split(":")[0] if s else "none"
        srcs[key] = srcs.get(key, 0) + 1
    print(json.dumps({
        "total": len(items), "cache_count": len(citems), "cache_valid": ok,
        "cache_missing": len(items) - ok,
        "explain_gaps_lt15": gap_explain, "hollow_notes": hollow,
        "sources": srcs, "cache_updated_at": cache.get("updated_at"),
        "status": load_json(STATUS, {}),
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="《기계의 진리》 무료 AI 1~2줄 해설 사전 생성 배치")
    ap.add_argument("--limit", type=int, default=0, help="이번 실행에서 생성할 최대 건수(0=전부)")
    ap.add_argument("--workers", type=int, default=3, help="동시 호출 수(기본 3)")
    ap.add_argument("--sleep", type=float, default=0.0, help="건당 추가 대기(초)")
    ap.add_argument("--refresh", action="store_true", help="캐시가 있어도 다시 생성")
    ap.add_argument("--gap-only", action="store_true", help="빈/부실 해설·자리표시 노트만 대상")
    ap.add_argument("--no-helper", action="store_true", help="free_llm_helper 경로 끔(프록시만)")
    ap.add_argument("--no-proxy", action="store_true", help="로컬 무료 프록시 경로 끔")
    ap.add_argument("--apply-gaps", action="store_true", help="캐시로 부실 해설·노트 보강")
    ap.add_argument("--backup", action="store_true", help="대상 파일 백업")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true", help="현황만 출력")
    ap.add_argument("--polish", action="store_true", help="캐시 본문 앞의 *·• 같은 잡기호만 정리")
    ap.add_argument("--drop", default="", help="캐시에서 지울 id 들(쉼표 구분) — 재생성용")
    args = ap.parse_args()
    if args.backup:
        do_backup()
    if args.drop:
        cache = load_cache()
        n = 0
        for qid in [x.strip() for x in args.drop.split(",") if x.strip()]:
            if qid in cache["items"]:
                del cache["items"][qid]
                n += 1
        save_cache(cache)
        print(f"DROPPED {n} / cached={cache['count']}")
    if args.polish:
        return polish_cache()
    if args.status:
        return print_status()
    if args.apply_gaps:
        return apply_gaps(backup=args.backup)
    return run_backfill(args)


if __name__ == "__main__":
    sys.exit(main())
