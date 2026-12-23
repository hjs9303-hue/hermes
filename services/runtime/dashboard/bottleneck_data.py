#!/usr/bin/env python3
"""bottleneck_data.py — 병목 대시보드 데이터를 큐 파일에서 직접 만든다. LLM 토큰 0.

측정 정의(모두 티켓 앞머리(created/claimed_at/completed_at/approved_at)만 쓴다):
  승인 대기 = approved_at - created        (승인 기록이 있는 티켓만. 없으면 '기록 없음'으로 센다)
  선점 대기 = claimed_at - approved_at      (승인 기록이 없으면 claimed_at - created 를 상한으로 센다)
  보류     = 지금 - 보류 진입 시각(created를 대신 사용, 진입 기록이 없어 하한)
  실행     = completed_at - claimed_at     (진행중 티켓은 지금 - claimed_at)

결과는 bottleneck_data.json 으로 저장하고 화면이 30초마다 읽는다.
LLM/외부 호출이 없으므로 토큰 비용은 0원이다.
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

QUEUE_DEFAULT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
DASH_DEFAULT = Path.home() / ".hermes" / "services/runtime/dashboard"
MEMO_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/소통메모.md")
# 지우님 지시(2026-12-16)에 적힌 개선 전 숫자 — 화면에서 비교 표시용
BASELINE = {"승인 대기": 226.7, "선점 대기": 107.5, "보류": 73.5, "실행": 2.1}


def fm(path):
    """frontmatter 파싱. 닫는 --- 가 없어도(신형식) 읽는다."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    meta = {}
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for ln in lines[1:]:
            if ln.strip() == "---" or not ln.strip():
                break
            if ":" in ln:
                k, v = ln.split(":", 1)
                meta[k.strip()] = v.split("#")[0].strip().strip('"')
    else:
        for ln in lines[:30]:
            m = re.match(r"^(\w+):\s*(.+)$", ln)
            if m:
                meta[m.group(1)] = m.group(2).split("#")[0].strip().strip('"')
    return meta


def dt(s):
    try:
        d = datetime.fromisoformat(str(s).strip())
        return d if d.tzinfo else d.astimezone()
    except Exception:
        return None


def mins(a, b):
    if not a or not b:
        return None
    return (a - b).total_seconds() / 60.0


def stats(vals):
    vals = [v for v in vals if v is not None and v >= 0]
    if not vals:
        return {"avg": 0.0, "median": 0.0, "min": 0.0, "max": 0.0, "n": 0}
    return {"avg": round(sum(vals) / len(vals), 1),
            "median": round(statistics.median(vals), 1),
            "min": round(min(vals), 1), "max": round(max(vals), 1),
            "n": len(vals)}


def collect(root):
    now = datetime.now().astimezone()
    folders = {}
    for sub in ("대기", "진행중", "보류", "완료", "취소"):
        d = root / sub
        files = []
        if d.is_dir():
            for p in sorted(d.rglob("*.md")):
                if p.name.endswith(".bak") or p.name.startswith("."):
                    continue
                files.append((p, fm(p)))
        folders[sub] = files

    counts = {k: len(v) for k, v in folders.items()}

    # 완료 표본: created/claimed_at 이 있는 최근 200건
    done = []
    for p, m in folders["완료"]:
        c = dt(m.get("created"))
        cl = dt(m.get("claimed_at"))
        co = dt(m.get("completed_at")) or datetime.fromtimestamp(p.stat().st_mtime).astimezone()
        if c and cl and co:
            done.append({"created": c, "claimed": cl, "completed": co,
                         "approved": dt(m.get("approved_at")), "title": m.get("title", "")[:60]})
    done = done[-200:]

    # 승인 대기: approved_at 이 있는 티켓(완료+대기)
    approved_seen = [d_["approved"] for d_ in done if d_["approved"]]
    for _, m in folders["대기"]:
        a = dt(m.get("approved_at"))
        if a:
            approved_seen.append(a)
    n_no_record = (len(done) - len([d_ for d_ in done if d_["approved"]])
                   + len(folders["대기"]))
    approval_wait = []
    for d_ in done:
        if d_["approved"]:
            approval_wait.append(mins(d_["approved"], d_["created"]))
    for _, m in folders["대기"]:
        a = dt(m.get("approved_at"))
        if a:
            approval_wait.append(mins(a, dt(m.get("created"))))
    # 승인 기록이 없는 옛 티켓은 '기록 없음'으로 세고 승인 대기 통계에서 뺀다.
    stage_approval = stats(approval_wait)
    stage_approval["n_no_record"] = max(0, n_no_record - len(approval_wait))
    stage_approval["n_total"] = n_no_record

    # 선점 대기: approved_at 있으면 claim - approved, 없으면 claim - created(상한)
    claim_wait = []
    for d_ in done:
        if d_["approved"]:
            claim_wait.append(mins(d_["claimed"], d_["approved"]))
        else:
            claim_wait.append(mins(d_["claimed"], d_["created"]))
    for _, m in folders["대기"]:
        c = dt(m.get("created"))
        a = dt(m.get("approved_at"))
        if a:
            claim_wait.append(0.0)   # 아직 선점 안 된 승인분
        elif c:
            claim_wait.append(mins(now, c))
    stage_claim = stats(claim_wait)
    stage_claim["n_no_record"] = stage_approval["n_no_record"]

    # 실행: 완료는 completed - claimed, 진행중은 지금 - claimed
    exec_wait = [mins(d_["completed"], d_["claimed"]) for d_ in done]
    active_wait = []
    for p, m in folders["진행중"]:
        cl = dt(m.get("claimed_at"))
        if cl:
            active_wait.append(mins(now, cl))
    stage_exec = stats(exec_wait)
    stage_exec["active_avg"] = round(sum(active_wait) / len(active_wait), 1) if active_wait else 0.0
    stage_exec["active_n"] = len(active_wait)

    # 보류: 진입 기록이 없어 created(또는 returned_at/escalated_at) 기준 하한
    hold_wait = []
    for p, m in folders["보류"]:
        entered = dt(m.get("returned_at")) or dt(m.get("escalated_at")) or dt(m.get("created"))
        hold_wait.append(mins(now, entered))
    stage_hold = stats(hold_wait)

    stages = [
        {"stage": "승인 대기", "color": "#f39c12", **stage_approval, "baseline": BASELINE["승인 대기"]},
        {"stage": "선점 대기", "color": "#e67e22", **stage_claim, "baseline": BASELINE["선점 대기"]},
        {"stage": "보류", "color": "#9b59b6", **stage_hold, "baseline": BASELINE["보류"]},
        {"stage": "실행", "color": "#27ae60", **stage_exec, "baseline": BASELINE["실행"]},
    ]

    # 흐름(오늘 24시간 기준)
    day_ago = now - timedelta(hours=24)
    created_24h = done_24h = approved_24h = 0
    for p, m in folders["완료"] + folders["대기"] + folders["진행중"] + folders["보류"] + folders["취소"]:
        c = dt(m.get("created"))
        if c and c >= day_ago:
            created_24h += 1
        a = dt(m.get("approved_at"))
        if a and a >= day_ago:
            approved_24h += 1
    for p, m in folders["완료"]:
        co = dt(m.get("completed_at")) or datetime.fromtimestamp(p.stat().st_mtime).astimezone()
        if co >= day_ago:
            done_24h += 1
    flow = [
        {"step": "발행", "n": created_24h, "unit": "24h"},
        {"step": "승인", "n": approved_24h, "unit": "24h"},
        {"step": "선점", "n": counts["진행중"], "unit": "현재"},
        {"step": "완료", "n": done_24h, "unit": "24h"},
    ]

    # 에이전트 연결망: 일꾼 상태 → 노드, 일하는 일꾼 → 실행 단계로 선
    agents = []
    st_dir = Path.home() / ".hermes" / "worker_status"
    if st_dir.is_dir():
        for f in st_dir.glob("*.json"):
            try:
                d_ = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            w = d_.get("worker") or f.stem
            if w.startswith("_") or ".bak" in w:
                continue
            st = str(d_.get("status") or "").lower()
            agents.append({"who": w, "status": st,
                           "ticket": d_.get("ticket") or "",
                           "last_seen": str(d_.get("last_seen") or d_.get("updated_at") or "")[:16]})
    network = {
        "nodes": [
            {"id": "create", "label": "발행", "x": 8, "y": 50},
            {"id": "approve", "label": "승인", "x": 28, "y": 24},
            {"id": "queue", "label": "대기", "x": 28, "y": 50},
            {"id": "hold", "label": "보류", "x": 28, "y": 78},
            {"id": "claim", "label": "선점", "x": 50, "y": 50},
            {"id": "exec", "label": "실행", "x": 72, "y": 50},
            {"id": "done", "label": "완료", "x": 92, "y": 24},
            {"id": "retry", "label": "반납", "x": 72, "y": 78},
        ],
        "edges": [
            {"from": "create", "to": "approve"}, {"from": "approve", "to": "queue"},
            {"from": "create", "to": "hold"}, {"from": "hold", "to": "queue"},
            {"from": "queue", "to": "claim"}, {"from": "claim", "to": "exec"},
            {"from": "exec", "to": "done"}, {"from": "exec", "to": "retry"},
            {"from": "retry", "to": "queue"},
        ],
        "agents": agents,
    }

    # 소통메모 흐름(최근 12줄)
    memo = []
    if MEMO_PATH.exists():
        lines = [l.rstrip() for l in MEMO_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
                 if l.strip().startswith("- ")]
        for l in lines[-12:]:
            m = re.match(r"-\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\s+([^:]+):\s*(.*)", l)
            if m:
                memo.append({"time": m.group(1), "who": m.group(2).strip(), "text": m.group(3)[:200]})
            else:
                memo.append({"time": "", "who": "-", "text": l[2:200]})

    # 대기 상위(오래 순) 10건 + 막힌 이유
    pending_rows = []
    for p, m in folders["대기"]:
        c = dt(m.get("created"))
        wait = mins(now, c)
        reason = "없음"
        if m.get("decision_owner"):
            reason = "결정 대기: " + str(m.get("decision_owner"))
        elif m.get("blocked_reason"):
            reason = "차단: " + str(m.get("blocked_reason"))[:40]
        elif m.get("hold_reason"):
            reason = "보류: " + str(m.get("hold_reason"))[:40]
        elif m.get("gate_reason"):
            reason = "게이트: " + str(m.get("gate_reason"))[:40]
        elif not m.get("approved_at"):
            reason = "승인 기록 없음"
        pending_rows.append({"id": m.get("id") or p.stem, "title": m.get("title", "")[:50],
                             "owner": m.get("owner", "any"), "wait_min": round(wait, 1) if wait else 0,
                             "approved": bool(m.get("approved_at")), "reason": reason})
    pending_rows.sort(key=lambda r: -r["wait_min"])

    return {"updated_at": now.isoformat(timespec="seconds"),
            "root": str(root), "counts": counts, "stages": stages, "flow": flow,
            "network": network, "memo": memo, "pending_top": pending_rows[:10],
            "method": ("승인 대기=approved_at-created, 선점 대기=claimed_at-approved_at(기록 없으면 claimed_at-created 상한), "
                       "보류=지금-진입(하한), 실행=completed_at-claimed_at. 승인 기록이 없는 옛 티켓은 '기록 없음'으로 센다."),
            "token_cost": 0,
            "sources": [str(root), str(MEMO_PATH), str(st_dir)]}


def main():
    ap = argparse.ArgumentParser(description="병목 대시보드 데이터 생성(토큰 0)")
    ap.add_argument("--root", default=str(QUEUE_DEFAULT))
    ap.add_argument("--out", default=str(DASH_DEFAULT / "bottleneck_data.json"))
    a = ap.parse_args()
    data = collect(Path(a.root))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, out)
    print(f"[bottleneck_data] {out} ({out.stat().st_size}B) · updated {data['updated_at']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
