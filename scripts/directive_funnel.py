#!/usr/bin/env python3
"""directive_funnel.py — 소통방(events.jsonl) 지시를 제안함에 모아 자동 티켓화하는 3단 거름망 (261216-43).

① 입구: 소통방 메시지 중  (a) '지우님 승인/지시' 표시  (b) '#번호' 지시 해시태그
         (c) 피클1(pickle/pickle_1) → 총괄팀 지시성 메시지  — 셋만 후보. 잡담·질문·보고는 제외.
② 저장: 후보는 제안함에 하루 한 파일(YYYY-MM-DD_소통방_지시.md)로 원문·시각·보낸이 그대로 쌓는다.
         queue_board 중복 거름망과 같은 정규화 제목 비교로 중복을 거른다.
③ 티켓화: 지시·승인 표시가 있으면 queue_board add --source jiwoo --approved(자동 발주),
         없으면 제안함에 남겨 총괄 검토. 하루 5건 상한(초과분은 제안함에만), 같은 대상 3건은 한 장으로 묶는다.

새 타이머 없음 — hermes-reconcile.service ExecStartPost 에서 돈다.
시험: directive_funnel.py --events /tmp/x.jsonl --root /tmp/q --state /tmp/s.json --no-event
"""
import argparse, hashlib, json, os, re, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE = HOME / ".hermes/state/directive_funnel.json"
BOARD = HOME / ".hermes/scripts/queue_board.py"
CAP_RELAX_ENV = "CAP_RELAX_V1"
CAP_LEGACY_DAILY = 5
CAP_DAILY_NORMAL = 50
CAP_BATCH_MAX = 20
CAP_DAILY_BRAKE = 150
KST = timezone(timedelta(hours=9))


def _cap_relax_enabled():
    return os.environ.get(CAP_RELAX_ENV, "1").strip().lower() not in ("0", "false", "no", "off")


def _resolve_caps():
    if not _cap_relax_enabled():
        return CAP_LEGACY_DAILY, CAP_LEGACY_DAILY, CAP_DAILY_BRAKE, False
    return min(CAP_DAILY_NORMAL, CAP_DAILY_BRAKE), CAP_BATCH_MAX, CAP_DAILY_BRAKE, True


DAILY_CAP = CAP_DAILY_NORMAL if _cap_relax_enabled() else CAP_LEGACY_DAILY
BUNDLE_MIN = 3

APPROVAL_RE = re.compile(r"지우(?:님)?\s*(?:승인|지시|결재)")
TAG_RE = re.compile(r"(?<![#\w])#\d{2,5}\b")
NOISE_RE = re.compile(r"(^\s*\[?(?:질문|보고)\]?\s*:)|(\?$)")


def is_candidate(e):
    """① 입구 — 셋 중 하나만 후보. 보고·공지·잡담·질문은 제외."""
    src = str(e.get("source") or "").strip()
    if not src or src in ("queue_board", "queue_watcher", "timer_survival", "broadcast_watch",
                          "coord_duty", "prework_supply", "회고", "curator"):
        return None
    to_raw = e.get("to") or ""
    to = " ".join(to_raw) if isinstance(to_raw, list) else str(to_raw)
    summ = str(e.get("summary") or "").strip()
    task = str(e.get("task") or "").strip()
    text = summ or task
    if not text:
        return None
    st = str(e.get("status") or "").strip().lower()
    if st in ("claiming", "running", "doing", "done", "completed", "canceled", "failed",
              "blocked", "warn", "queued", "assigned", "approved"):
        return None
    # 티켓 상태 보고(큐보드 이벤트 형식)는 지시가 아니다
    if re.search(r"\[\d{6}-\d+\]\s*(완료|보류|진행|반납|가져감|착수|취소)", text):
        return None
    if " · 사람: " in text:
        return None
    # 잡담·질문·보고
    if NOISE_RE.search(text) and not APPROVAL_RE.search(text) and not TAG_RE.search(text):
        return None
    if re.match(r"^(보고|공지|안내|회신|답장)\s*[:：]", text):
        return None
    if text.rstrip().endswith("?"):
        return None

    # (a) '지우님 승인/지시' 표시 — 문장 첫머리에 오는 지시·승인 형태만
    has_approval = bool(re.match(r"^\s*(?:\[)?(?:지우(?:님|\s*김유경(?:님)?)?\s*(?:승인|지시|결재)|승인|지시)(?:\])?\s*[:：\-]?\s*\S", text))
    if has_approval and re.search(r"(입니다|합니다|습니다\.?$)", text[:60]):
        has_approval = False  # 공지·설명문
    # (b) 지시 해시태그(#번호) + 지시하는 말
    has_tag = bool(TAG_RE.search(text)) and bool(re.search(r"(해\s*주세요|해줘|해라|바꿔|고쳐|만들어|넣어|빼|정리해|확인해)", text))
    # (c) 피클1 → 총괄팀 지시성 메시지(보고 아닌 것)
    pick1 = src in ("pickle", "pickle_1", "피클", "피클1")
    to_lead = re.match(r"^\s*(총괄팀|조율팀|coord(\w+)?)\s*$", to) or ("총괄팀" in text and to in ("all", "전체", ""))
    has_pick = bool(pick1 and to_lead and not text.startswith("[")
                    and not re.match(r"^(착수|보고|공지|회신)", text))
    if not (has_approval or has_tag or has_pick):
        return None
    return {"id": str(e.get("id") or ""), "ts": str(e.get("ts") or ""), "source": src,
            "to": to, "task": task, "text": text,
            "kind": "approved" if (has_approval or has_tag) else "proposal",
            "why": "승인표시" if has_approval else ("해시태그" if has_tag else "피클1→총괄팀")}


def target_of(c):
    m = re.search(r"[\w\-./]+\.(?:py|js|html|md|json|css|sh)\b", c["text"])
    if m:
        return "파일:" + m.group(0).rsplit("/", 1)[-1]
    mm = re.search(r"#(\d{1,3})", c["text"])
    if mm:
        return "번호:261216-" + mm.group(1)
    return "보낸사람:" + c["source"]


def norm(s):
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", str(s or "")).lower()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", default=str(EVENTS))
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--no-event", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root); state_p = Path(a.state)
    try:
        st = json.loads(state_p.read_text(encoding="utf-8"))
    except Exception:
        st = {}
    st.setdefault("seen", [])
    st.setdefault("tickets_today", {"date": "", "count": 0})
    seen = set(st["seen"][-500:])

    # ① 입구: events 끝 8MB만 읽는다
    try:
        raw = Path(a.events).read_bytes()
        raw = raw[-8 * 1024 * 1024:].decode("utf-8", "replace").splitlines()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:120]}, ensure_ascii=False)); return 0
    cands = []
    for line in raw:
        line = line.strip()
        if not line: continue
        try: e = json.loads(line)
        except Exception: continue
        if not isinstance(e, dict): continue
        c = is_candidate(e)
        if not c: continue
        key = hashlib.sha1((c["ts"] + "|" + c["source"] + "|" + c["text"]).encode()).hexdigest()[:16]
        if key in seen: continue
        c["key"] = key; cands.append(c)
    # 같은 시각 중복 정리
    uniq = {}
    for c in cands: uniq.setdefault(c["key"], c)
    cands = list(uniq.values())

    now = datetime.now(KST)
    today = now.date().isoformat()
    if st["tickets_today"].get("date") != today:
        st["tickets_today"] = {"date": today, "count": 0}

    # ② 저장: 제안함 하루 한 파일
    prop_dir = root / "제안함"; prop_dir.mkdir(parents=True, exist_ok=True)
    doc = prop_dir / f"{today}_소통방_지시.md"
    added = []
    out = {"ok": True, "candidates": len(cands), "saved": 0, "tickets": [], "proposals": [], "bundled": []}
    if cands:
        head = "" if doc.exists() else f"# 소통방 지시 모음 ({today})\n\n소통방(events.jsonl)에서 3단 거름망 ①입구를 통과한 메시지입니다. 원문·시각·보낸이 그대로.\n"
        lines = [head] if (not doc.exists() and head) else []
        for c in cands:
            lines.append(f"\n## [{c['kind']}] {c['ts']} · {c['source']} → {c['to']}\n- 원문: {c['text']}\n- id: {c['id']}\n- key: {c['key']}\n")
        if not a.dry_run:
            with doc.open("a", encoding="utf-8") as fh:
                fh.write("".join(lines))
        out["saved"] = len(cands); out["doc"] = str(doc)

    # ③ 티켓화: 같은 대상 3건 묶음, 하루 5건 상한, 승인 표시만 자동 발주
    groups = {}
    for c in cands: groups.setdefault(target_of(c), []).append(c)
    bundles, leftovers = [], []
    for tgt, items in groups.items():
        # 보낸사람만 같은 것은 같은 대상이 아니다 — 묶지 않는다
        if len(items) >= BUNDLE_MIN and not tgt.startswith("보낸사람:"):
            bundles.append((tgt, items[:10])); out["bundled"].append({"target": tgt, "n": min(len(items), 10)})
        else:
            leftovers.extend((target_of(x), [x]) for x in items)
    daily_cap, batch_cap, daily_brake, cap_relax = _resolve_caps()
    batch_issued = 0
    for tgt, items in bundles + leftovers:
        c0 = items[0]
        # 제목은 본문의 고유 내용에서 뽑는다(공통 꼬리말이 겹쳐 중복 판정을 피하도록)
        _t = re.sub(r"지우(?:님)?\s*(?:승인|지시|결재)\s*[:\-]?\s*", "", c0["text"])
        _t = re.sub(r"\s+", " ", _t).strip() or c0["text"]
        title = _t[:40]
        content = "\n\n---\n\n".join(
            f"{i['text']}\n\n(소통방 · 보낸 사람 {i['source']} · 받는 사람 {i['to']} · {i['ts']})" for i in items)
        content += "\n\n소통방 3단 거름망(261216-43)이 만든 %s입니다." % ("자동 발주 티켓" if c0["kind"] == "approved" else "제안")
        if c0["kind"] != "approved":
            out["proposals"].append(tgt); continue
        if st["tickets_today"]["count"] >= daily_brake:
            out["proposals"].append(tgt + "(일 브레이크)"); continue
        if st["tickets_today"]["count"] >= daily_cap:
            out["proposals"].append(tgt + "(하루 상한)"); continue
        if batch_issued >= batch_cap:
            out["proposals"].append(tgt + "(배치 상한)"); continue
        if a.dry_run:
            out["tickets"].append(tgt); st["tickets_today"]["count"] += 1; batch_issued += 1; continue
        cmd = [sys.executable, str(BOARD), "--root", str(root)] + (["--no-event"] if a.no_event else []) + ["add", "--title", title,
               "--owner", "any", "--priority", "1", "--source", "jiwoo", "--approved",
               "--content", content]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        outp = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"\[(\d{6}-\d+)\]", outp)
        if m:
            out["tickets"].append(m.group(1)); st["tickets_today"]["count"] += 1; batch_issued += 1
        else:
            out["proposals"].append(tgt + "(거름망: " + outp.strip().splitlines()[-1][:60] + ")")

    for c in cands: st["seen"].append(c["key"])
    st["seen"] = st["seen"][-500:]
    if not a.dry_run:
        state_p.parent.mkdir(parents=True, exist_ok=True)
        state_p.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    out["caps"] = {
        "cap_relax_v1": cap_relax,
        "daily_cap": daily_cap,
        "batch_cap": batch_cap,
        "daily_brake": daily_brake,
        "daily_count": st["tickets_today"]["count"],
        "batch_count": batch_issued,
        "date_kst": today,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
