#!/usr/bin/env python3
"""directive_recall.py — 지시가 들어오면 관련 과거기록 5건을 색인에서 바로 붙인다 (261216-91).

색인: Meilisearch(:7700) tickets·investigation·nas_docs (meili-sync 5분 갱신 — 새 타이머 없음)
사용:
  directive_recall.py "지시 문장"            → 상위 5건 출력 (3초 안)
  directive_recall.py --json "지시 문장"     → {"ok":..,"recall_id":..,"items":[...]}
  directive_recall.py --stats                → 총 건수·참고됨 비율
  directive_recall.py --mark <recall_id> <1,3>  → 실제 참고한 항목 표시
"""
import argparse, hashlib, json, os, re, sys, time
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
_DEFAULT_HOME = Path("/home/fred9303/.hermes")
HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (str(Path.home() / ".hermes") if (Path.home() / ".hermes").exists() else str(_DEFAULT_HOME)))
STATE = HERMES_HOME / "state" / "directive_recall_log.jsonl"
TOPIC_CARDS_DIR = HERMES_HOME / "state" / "topic_cards"
KST = timezone(timedelta(hours=9))
PER_INDEX = (("tickets", 6), ("investigation", 4))  # 261230: drop nas_docs (6s timeout -> 0.4s); rollback: restore ("nas_docs", 3)

STOP = set("""그리고 그래서 또한 위해 통해 대한 있다 없다 합니다 하세요 해요 주세요 것들 거야 이거 그거 저거 때를 수를 것을 어떻게 어떤 무엇 왜냐하면 좀 더 잘 안 못 다 다시 한 두 세 네 몇 좀요 근데 그러면 하지만 그리고ㅋㅋㅋㅋ""".split())

def _kw(text):
    words = re.findall(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9_\-]{2,}|\d{6}-\d+", text or "")
    out, seen = [], set()
    for w in words:
        lw = w.lower()
        if lw in STOP or lw in seen:
            continue
        seen.add(lw); out.append(w)
    return out[:12]

def _legacy_err_swallow():
    """261230 P0-1: 예전처럼 검색 실패를 []로 삼키는 1초 롤백 스위치 (DIRECTIVE_RECALL_ERR_V1=0)."""
    return os.environ.get("DIRECTIVE_RECALL_ERR_V1", "1").strip().lower() in {"0", "false", "off", "no"}


def _search(query, limit, index):
    """검색 1회. 261230 P0-1: 실패를 빈 결과([])로 위장하지 않고 예외를 올린다."""
    try:
        sys.path.insert(0, str(HERE))
        import meili_search as _ms
        res = _ms.search(query, limit=limit, index=index)
        if isinstance(res, dict) and res.get("error") and not res.get("hits"):
            raise RuntimeError(str(res.get("error"))[:160])
        return (res or {}).get("hits", []) or []
    except Exception:
        if _legacy_err_swallow():
            return []
        raise

def _match_topic_card(text):
    idx_file = TOPIC_CARDS_DIR / "index.json"
    if not idx_file.exists():
        return None
    try:
        cards = json.loads(idx_file.read_text(encoding="utf-8"))
    except Exception:
        return None
    low = (text or "").lower()
    best, best_score = None, 0
    for c in cards:
        score = sum(1 for kw in (c.get("keywords") or []) if kw.lower() in low)
        if score > best_score:
            best, best_score = c, score
    if not best:
        return None
    p = Path(best.get("path") or "")
    if not p.exists():
        return None
    return {
        "slug": best.get("slug", ""),
        "title": best.get("title", ""),
        "path": str(p),
        "content": p.read_text(encoding="utf-8").strip(),
    }


def recall(text):
    t0 = time.time()
    q = " ".join(_kw(text)[:6]) or (text or "")[:60]
    seen, items, errors = set(), [], []
    for idx, lim in PER_INDEX:
        try:
            hits = _search(q, lim, idx)
        except Exception as exc:
            # 261230 P0-1: 색인 하나가 실패해도 나머지는 계속 찾고, 실패를 errors에 남긴다.
            errors.append({"index": idx, "error": ("%s: %s" % (type(exc).__name__, exc))[:200]})
            hits = []
        for h in hits:
            path = str(h.get("path") or h.get("key") or "")
            title = str(h.get("title") or h.get("question") or "").strip()
            key = (title[:60], path)
            if key in seen:
                continue
            seen.add(key)
            snip = re.sub(r"\s+", " ", str(h.get("snippet") or ""))[:140]
            if idx == "tickets":
                folder = str(h.get("folder") or "")
                tin = str(h.get("id") or "")
                updated = str(h.get("updated") or "")[:10]
                state = str(h.get("state") or "")
                tag = ("이미 함(완료)" if folder == "완료" or state == "완료" else
                       "취소됨" if folder == "취소" or state == "취소" else
                       "진행 중" if folder == "진행중" or state == "진행" else "대기/기타")
                if re.search(r"실패|반려|되돌림|사고", title + " " + snip):
                    tag += " · 실패 이력"
            else:
                folder, tin, updated = idx, str(h.get("key") or "")[:60], ""
                tag = "조사기록" if idx == "investigation" else "문서"
            items.append({"src": idx, "id": tin, "date": updated, "title": title[:120],
                          "snippet": snip, "path": path, "tag": tag})
    items = items[:5]
    card = _match_topic_card(text)
    # 261230 P0-1: 검색 실패(ok=False, errors=[...])와 진짜 0건(ok=True, errors=[])을 구분한다.
    return {"ok": not errors, "q": q, "elapsed": round(time.time() - t0, 2),
            "topic_card": card, "items": items, "errors": errors}

def _log(text, res):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    rid = "r" + hashlib.md5((text + str(time.time())).encode()).hexdigest()[:10]
    row = {"recall_id": rid, "ts": datetime.now(KST).isoformat(timespec="seconds"),
           "text": (text or "")[:300], "q": res["q"], "elapsed": res["elapsed"],
           "ids": [i["id"] for i in res["items"]],
           "titles": [i["title"][:80] for i in res["items"]],
           "used": []}
    if res.get("errors"):
        row["errors"] = res["errors"]
    with STATE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return rid

def strip_log(n=30):
    if not STATE.exists():
        return []
    rows = STATE.read_text(encoding="utf-8").splitlines()[-n:]
    out = []
    for l in rows:
        try: out.append(json.loads(l))
        except Exception: pass
    return out

def mark(rid, picks):
    rows = strip_log(200)
    hit = False
    for r in rows:
        if r.get("recall_id") == rid:
            r["used"] = sorted(set([int(x) for x in picks]), key=int) if picks else []
            hit = True
    if not hit:
        return False
    with STATE.open("w", encoding="utf-8") as fh:
        for r in strip_log(200):
            if r.get("recall_id") == rid:
                r = r
    # rewrite whole file (small, <=200 rows kept)
    all_rows = []
    if STATE.exists():
        for l in STATE.read_text(encoding="utf-8").splitlines():
            try: all_rows.append(json.loads(l))
            except Exception: pass
    for r in all_rows:
        if r.get("recall_id") == rid:
            r["used"] = sorted(set([int(x) for x in picks]), key=int)
    with STATE.open("w", encoding="utf-8") as fh:
        for r in all_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return True

def stats():
    rows = strip_log(1000)
    total = len(rows)
    used = sum(1 for r in rows if r.get("used"))
    return {"total": total, "used": used,
            "used_ratio": round(100.0 * used / total, 1) if total else 0.0,
            "avg_elapsed": round(sum(r.get("elapsed") or 0 for r in rows) / total, 2) if total else 0.0,
            "over_3s": sum(1 for r in rows if (r.get("elapsed") or 0) > 3.0)}

def block(res):
    lines = []
    if res.get("topic_card"):
        lines.append("🗂️ 주제 요약 카드 (%s)" % res["topic_card"].get("title", ""))
        lines.append(res["topic_card"].get("content", ""))
    errs = res.get("errors") or []
    if errs:
        lines.append("⚠️ 과거기록 색인 검색 실패 %d/%d건: %s" % (
            len(errs), len(PER_INDEX),
            "; ".join("%s %s" % (e.get("index", "?"), e.get("error", "")) for e in errs)[:200]))
    lines.append("📚 관련 과거기록 %d건 (%.2fs)%s" % (
        len(res["items"]), res["elapsed"], " · 검색 일부 실패" if errs else ""))
    for n, i in enumerate(res["items"], 1):
        d = (" · " + i["date"]) if i.get("date") else ""
        lines.append("  %d. [%s]%s %s" % (n, i["tag"], d, i["title"]))
        if i.get("snippet"):
            lines.append("     " + i["snippet"][:110])
        if i.get("path"):
            lines.append("     " + i["path"][-110:])
    return "\n".join(lines)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-log", action="store_true")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--mark", nargs=2, metavar=("RECALL_ID", "PICKS"))
    a = ap.parse_args()
    if a.stats:
        print(json.dumps(stats(), ensure_ascii=False)); return 0
    if a.mark:
        ok = mark(a.mark[0], [x for x in a.mark[1].replace(" ", "").split(",") if x])
        print(json.dumps({"ok": ok})); return 0 if ok else 1
    text = " ".join(a.text).strip()
    if not text:
        ap.print_help(); return 2
    res = recall(text)
    rid = None if a.no_log else _log(text, res)
    res["recall_id"] = rid
    rc = 0 if res.get("ok") else 1
    if a.json:
        print(json.dumps(res, ensure_ascii=False)); return rc
    print(block(res)); return rc

if __name__ == "__main__":
    sys.exit(main())
