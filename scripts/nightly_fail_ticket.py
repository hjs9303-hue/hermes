#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""야간 검사(nightly_full_qa.py) 실패 → 백로그 큐 티켓 자동 생성 + 재검사 기록 (261213-36, keyring_2)

하는 일
  1) 검사 결과 JSON 을 읽어 실패 항목마다 백로그 큐에 티켓을 만든다.
     - 같은 실패(그룹|이름)로 이미 티켓이 있으면 새로 만들지 않는다(중복 방지).
  2) 그 실패가 다음 검사에서 사라지면 그 티켓의 '진행 기록'에 재검사 통과를 적는다.
  3) 티켓의 verify_cmd 로 쓰는 `check --key` 모드는 검사를 다시 돌려
     그 항목이 아직 실패인지 확인하고 종료코드로 알려 준다.

사용
  python3 nightly_fail_ticket.py sync --report <nightly.json>   # 검사 직후 자동 호출
  python3 nightly_fail_ticket.py check --key 'browser|음악앱'    # 티켓 verify_cmd
  python3 nightly_fail_ticket.py status                        # 지금 열린 자동 티켓 보기

원칙
  - 비밀값(토큰·암호)은 읽지도 적지도 않는다.
  - 티켓 본문에 내부 로그 경로만 적고, 수험생 화면 같은 사용자 화면에는 아무것도 쓰지 않는다.
"""
import argparse
import glob
import hashlib
import json
import re
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.environ.get("NFT_QUEUE_ROOT") or "/home/fred9303/.hermes/local_queue/백로그_큐"
QB = "/home/fred9303/.hermes/scripts/queue_board.py"
QA = "/home/fred9303/.hermes/scripts/nightly_full_qa.py"
LOG_DIR = "/home/fred9303/.hermes/logs/nightly_qa"
STATE = os.environ.get("NFT_STATE") or os.path.join(LOG_DIR, "_auto_tickets.json")

LANES = ("대기", "진행중", "완료")
MAX_TICKETS_PER_RUN = 5
MERGE_GATE_FLAG = "NIGHTLY_TICKET_MERGE_V1"
NFT_DAILY_CAP = 50
NFT_BATCH_CAP = 20
NFT_BRAKE_CAP = 150


def now():
    return datetime.now().astimezone()


def stamp():
    return now().isoformat(timespec="seconds")


def key_of(it):
    """실패 항목 하나를 가리키는 키. 이름이 같으면 같은 고장으로 본다."""
    return "%s|%s" % (it.get("group") or "?", it.get("name") or "?")


def merge_gate_on(env=None):
    """NIGHTLY_TICKET_MERGE_V1 기본 0(기존 5/회 보존). =1이면 동일 원인 자동 병합 + 50/일·배치<=20·브레이크 150."""
    src = os.environ if env is None else env
    if str(src.get("ENV", "1")).strip() == "0":
        return False
    return str(src.get(MERGE_GATE_FLAG, "0")).strip().lower() in ("1", "true", "on", "yes")


def cause_hash_of(it):
    """동일 원인 실패를 하나로 묶기 위한 정규화 원인 해시(숫자·시각 제거)."""
    grp = str(it.get("group") or "?").strip().lower()
    err = str(it.get("error") or it.get("name") or "?").strip().lower()
    norm = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\S*", "", err)
    norm = re.sub(r"\d+", "#", norm)
    norm = " ".join(norm.split())[:200]
    h = hashlib.sha256(("%s|%s" % (grp, norm)).encode("utf-8")).hexdigest()[:12]
    return "%s|cause:%s" % (grp, h)


def compute_run_budget(st, open_total=0, env=None):
    """게이트 OFF=기존 5/회, ON=일 50·배치<=20·브레이크 150 상한 산출."""
    if not merge_gate_on(env):
        return MAX_TICKETS_PER_RUN
    today = now().strftime("%Y-%m-%d")
    keys = (st or {}).get("keys") or {}
    created_today = sum(
        1 for rec in keys.values()
        if isinstance(rec, dict) and str(rec.get("created") or "").startswith(today)
    )
    return max(0, min(NFT_BATCH_CAP, NFT_DAILY_CAP - created_today, NFT_BRAKE_CAP - int(open_total)))


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("keys"), dict):
            return d
    except Exception:
        pass
    return {"keys": {}, "updated": None}


def save_state(st):
    st["updated"] = stamp()
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def find_ticket(tid):
    """티켓 id 로 실제 파일을 찾는다. (대기/진행중/완료)
    자동 생성 티켓은 파일명이 auto_<id>_... 라서 양쪽 모양을 다 본다."""
    if not tid:
        return None, None
    for lane in LANES:
        for pat in ("%s_*.md" % tid, "auto_%s_*.md" % tid, "*%s*.md" % tid):
            hits = sorted(glob.glob(os.path.join(ROOT, lane, pat)))
            if hits:
                return hits[0], lane
    return None, None


def append_note(path, line):
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("- %s %s\n" % (stamp(), line))
        return True
    except Exception:
        return False


def make_content(fails, report_path):
    lines = ["# 야간 검사 실패 — 자동 티켓", ""]
    lines.append("밤 검사(`nightly_full_qa.py`)가 실패해서 시스템이 스스로 만든 티켓이에요. (261213-36)")
    lines.append("")
    lines.append("## 실패한 것")
    for it in fails[:10]:
        lines.append("- [%s] %s — %s" % (it.get("group"), it.get("name"),
                                         (it.get("error") or "")[:300]))
    lines.append("")
    lines.append("## 검사 결과 파일")
    lines.append("- %s" % report_path)
    lines.append("")
    lines.append("## 할 일")
    lines.append("- 위 실패를 고쳐요. 고친 뒤 이 티켓을 완료로 닫으면 재검사가 자동으로 돌아요.")
    lines.append("")
    lines.append("## 완료 기준")
    lines.append("- 재검사에서 이 항목이 더 이상 실패하지 않아요. (verify_cmd 가 검사를 다시 돌려 확인해요)")
    return "\n".join(lines)


def create_ticket(fails, report_path):
    head = fails[0]
    title = "야간검사 실패: %s %s" % (head.get("group") or "", head.get("name") or "")
    title = " ".join(title.split())[:80]
    key = key_of(head)
    cmd = [sys.executable, QB, "--root", ROOT, "add",
           "--title", title,
           "--owner", "any",
           "--priority", "1",
           "--size", "중간",
           "--est", "1시간",
           "--source", "nightly_qa 자동(261213-36)",
           "--verify-cmd", "%s %s check --key '%s'" % (sys.executable, __file__, key),
           "--content", make_content(fails, report_path)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception as e:
        return None, "queue_board 실행 실패: %s" % e
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        return None, out.strip()[:300]
    import re
    m = re.search(r"\[([0-9A-Za-z_\-]+)\] 대기 티켓 생성", out)
    tid = m.group(1) if m else None
    return tid, out.strip()[:300]


def sync(report_path):
    """검사 결과 하나를 받아 티켓 생성/재검사 기록을 맞춘다."""
    with open(report_path, encoding="utf-8") as f:
        rep = json.load(f)
    fails = rep.get("fails") or []
    st = load_state()
    keys = st["keys"]
    created, rechecked, reopened, merged = [], [], [], []
    use_merge = merge_gate_on()
    open_total = sum(
        len(glob.glob(os.path.join(ROOT, ln, "*.md"))) for ln in ("대기", "진행중")
    ) if use_merge else 0
    run_cap = compute_run_budget(st, open_total=open_total)

    if use_merge:
        grouped = {}
        for it in fails:
            grouped.setdefault(cause_hash_of(it), []).append(it)
        group_list = list(grouped.items())
        todo_groups = group_list[:run_cap]
        overflow = [it for _, gits in group_list[run_cap:] for it in gits]
    else:
        todo_groups = [(key_of(it), [it]) for it in fails[:MAX_TICKETS_PER_RUN]]
        overflow = fails[MAX_TICKETS_PER_RUN:]
    if overflow:
        print("[info] 실패 %d건 중 %d건만 개별 티켓으로 만들고 나머지 %d건은 한 장에 모읍니다."
              % (len(fails), len(todo_groups), len(overflow)), file=sys.stderr)

    # 1) 지금 실패한 것 → 티켓 보장 (게이트 ON 시 동일 원인 자동 병합)
    for k, g_items in todo_groups:
        it = g_items[0]
        rec = keys.get(k) or (keys.get(key_of(it)) if use_merge else None)
        if rec:
            path, lane = find_ticket(rec.get("ticket"))
            if path and lane in ("대기", "진행중"):
                rec["last_seen"] = stamp()
                if use_merge:
                    rec["merge_count"] = int(rec.get("merge_count", 1)) + len(g_items)
                    append_note(
                        path,
                        "동일 원인 실패 병합 (+%d건, 누적 %d회) — %s"
                        % (len(g_items), rec["merge_count"], os.path.basename(report_path)),
                    )
                    merged.append(rec.get("ticket"))
                continue
            if path and lane == "완료":
                # 사람이 닫았는데 또 실패 → 새 티켓
                append_note(path, "재검사에서 같은 실패가 다시 나왔어요. 새 티켓을 만듭니다.")
                reopened.append(rec.get("ticket"))
            # 티켓이 사라졌으면 새로 만든다
        tid, msg = create_ticket(g_items, report_path)
        if tid:
            keys[k] = {"ticket": tid, "created": stamp(), "last_seen": stamp(),
                       "title": it.get("name"), "merge_count": len(g_items)}
            created.append(tid)
        else:
            print("[warn] 티켓 생성 실패 %s: %s" % (k, msg), file=sys.stderr)

    # 2) 사라진 실패 → 티켓에 재검사 통과 기록
    live = ({cause_hash_of(it) for it in fails} | {key_of(it) for it in fails}) if use_merge else {key_of(it) for it in fails}
    for k, rec in list(keys.items()):
        if k in live:
            continue
        path, lane = find_ticket(rec.get("ticket"))
        if path and lane in ("대기", "진행중"):
            append_note(path, "재검사 통과 — %s 검사에서 이 항목이 실패하지 않았어요. (%s)"
                        % (rep.get("started", ""), os.path.basename(report_path)))
            rechecked.append(rec.get("ticket"))
            rec["recheck_ok_at"] = stamp()
        elif not path:
            rec["note"] = "티켓 파일 없음"

    if overflow:
        _k = "overflow|묶음"
        _rec = keys.get(_k)
        _path, _lane = find_ticket(_rec.get("ticket")) if _rec else (None, None)
        if not (_path and _lane in ("대기", "진행중")):
            _tid, _msg = create_ticket(overflow, report_path)
            if _tid:
                keys[_k] = {"ticket": _tid, "created": stamp(), "last_seen": stamp(),
                            "title": "야간검사 실패 묶음"}
                created.append(_tid)
        else:
            _rec["last_seen"] = stamp()

    save_state(st)
    return {"created": created, "merged": merged, "rechecked": rechecked, "reopened": reopened,
            "fail_count": len(fails), "run_cap": run_cap, "report": report_path}


def run_check(key):
    """검사를 다시 돌려 key 항목이 아직 실패인지 본다. 0=통과, 1=아직 실패, 2=검사 자체 실패."""
    cmd = [sys.executable, QA, "--no-snapshot", "--label", "recheck"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except Exception as e:
        print("[check] 재검사를 돌리지 못했어요: %s" % e)
        return 2
    out = (r.stdout or "") + (r.stderr or "")
    import re
    m = re.search(r"→\s*(\S+\.md)\s*$", out, re.M)
    report = m.group(1) if m else None
    if not report:
        hits = sorted(glob.glob(os.path.join(LOG_DIR, "*_recheck.json")))
        report = hits[-1] if hits else None
    if not report:
        print("[check] 재검사 결과 파일을 찾지 못했어요.")
        return 2
    jpath = report[:-3] + ".json" if report.endswith(".md") else report
    try:
        with open(jpath, encoding="utf-8") as f:
            rep = json.load(f)
    except Exception as e:
        print("[check] 결과 파일을 읽지 못했어요: %s" % e)
        return 2
    fails = [it for it in (rep.get("fails") or []) if key_of(it) == key]
    if fails:
        print("[check] 아직 실패: %s — %s" % (key, (fails[0].get("error") or "")[:200]))
        return 1
    print("[check] 통과: %s 는 이번 재검사에서 실패하지 않았어요. (%s)" % (key, os.path.basename(jpath)))
    return 0


def status():
    st = load_state()
    if not st["keys"]:
        print("자동 티켓 없음")
        return 0
    for k, rec in st["keys"].items():
        path, lane = find_ticket(rec.get("ticket"))
        print("- %s → %s (%s) 마지막 실패 %s%s" % (
            k, rec.get("ticket"), lane or "파일없음", rec.get("last_seen", "?"),
            " · 재검사통과 " + rec["recheck_ok_at"] if rec.get("recheck_ok_at") else ""))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("sync"); sp.add_argument("--report", required=True)
    sp = sub.add_parser("check"); sp.add_argument("--key", required=True)
    sub.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "sync":
        r = sync(a.report)
        print(json.dumps(r, ensure_ascii=False))
        return 0
    if a.cmd == "check":
        return run_check(a.key)
    return status()


if __name__ == "__main__":
    sys.exit(main())
