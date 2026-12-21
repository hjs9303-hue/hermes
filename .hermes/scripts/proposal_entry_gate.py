#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""제안함 입구 상한·근거누락 0토큰 격리 (261220-TOKEN3, 2026-12-21 keyring_4).

자율 제안이 하루에 쏟아져 검토·토큰을 잡아먹는 것을 막는다.
- 오늘(파일 mtime 날짜) 들어온 제안이 하루 상한(--cap, 기본 3)을 넘으면 넘치는 것을 `아카이브/_상한초과/`로 옮긴다.
- 근거(## 왜·## 근거·증거·실측·재현)도 체감효과(체감·효과·절약·줄어·감소)도 없는 제안은 `아카이브/_근거누락/`으로 옮긴다.
- 삭제(rm) 없음. 옮기기만 하므로 되돌릴 수 있다.
- 결정·승인·결제·보안 같은 민감 낱말이 이름이나 앞부분에 있으면 손대지 않는다.
기본은 미리보기(dry-run). 실제 이동은 --apply.
"""
import argparse
import json
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE = Path.home() / ".hermes/state/proposal_entry_gate.json"
SENSITIVE = ("결정", "비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "보안", "승인")
EV_WORDS = ("## 왜", "## 근거", "증거", "실측", "재현", "5-why", "5why", "원인")
FX_WORDS = ("체감", "효과", "절약", "줄어", "감소", "토큰")


def head_meta(txt):
    head = txt[:2000]
    m = re.search(r"^title:\s*(.+)$", head, re.M)
    return (m.group(1).strip().strip('"') if m else "")


def _state(path=STATE):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(st, path=STATE):
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def run(box, cap, apply, day=None, since=None):
    box = Path(box)
    q_cap = box.parent / "아카이브" / "_상한초과"
    q_ev = box.parent / "아카이브" / "_근거누락"
    today = day or datetime.now().strftime("%Y-%m-%d")
    res = {"box": str(box), "cap": cap, "today": today, "apply": apply,
           "today_new": 0, "capped": [], "no_evidence": [], "skipped_sensitive": 0}
    if not box.exists():
        res["error"] = "box_missing"
        return res
    files = sorted([p for p in box.glob("*.md")
                    if not p.name.startswith("_") and ".bak" not in p.name],
                   key=lambda x: (x.stat().st_mtime, x.name))
    fresh = []
    for f in files:
        if since and f.stat().st_mtime <= since:
            continue
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if any(k in f.name or k in txt[:2000] for k in SENSITIVE):
            res["skipped_sensitive"] += 1
            continue
        has_ev = any(k in txt for k in EV_WORDS)
        has_fx = any(k in txt for k in FX_WORDS)
        if not (has_ev or has_fx):
            res["no_evidence"].append(f.name)
            if apply:
                q_ev.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(q_ev / f.name))
            continue
        if datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d") == today:
            fresh.append(f)
    res["today_new"] = len(fresh)
    for f in fresh[cap:]:
        res["capped"].append(f.name)
        if apply:
            q_cap.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(q_cap / f.name))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", default=str(BASE / "제안함"))
    ap.add_argument("--cap", type=int, default=3)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--day", default="")
    ap.add_argument("--since", default="", help="이 시각(epoch초) 이후 만들어진 제안만 본다")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    since = float(a.since) if a.since else None
    r = run(a.box, a.cap, a.apply, a.day or None, since)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print("PROPOSAL_ENTRY_GATE cap=%d today_new=%d capped=%d no_evidence=%d sensitive_skip=%d apply=%s"
              % (r["cap"], r["today_new"], len(r["capped"]), len(r["no_evidence"]),
                 r["skipped_sensitive"], r["apply"]))
        for n in r["capped"]:
            print("  CAP:", n)
        for n in r["no_evidence"]:
            print("  NOEV:", n)


if __name__ == "__main__":
    main()
