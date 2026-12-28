#!/usr/bin/env python3
"""결정 5Why · 부작용 기록 (261217-OS05, 기존 problem-solving 스킬의 5Why 방식 재사용).

새 서비스·타이머 없음. ~/.hermes/state/decision_5why.jsonl 에 한 줄씩 더한다.

쓰는 법:
  decision_5why.py record --decision "티켓 마감 자동화" \
      --why "결과 없음" --why "요약 칸 비어 있음" --why "체크가 모양만 봄" \
      --why "결과를 읽는 자리가 없음" --why "기록 형식이 자유로움" \
      --side-effect "기존 티켓 3건 재검수 필요" --revisit 2027-01-15 --by keyring1
  # 261228 종결 티켓 5Why 참조(선택): --ticket 261228-XX --source <티켓경로> --status closed_5why --prevention-guard "..."
  decision_5why.py list [--limit 5]
  decision_5why.py stats
"""
import argparse, json, sys, time
from pathlib import Path

PATH = Path.home() / ".hermes" / "state" / "decision_5why.jsonl"


def _load():
    out = []
    if PATH.exists():
        for ln in PATH.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def cmd_record(a):
    whys = [w.strip() for w in (a.why or []) if w.strip()][:6]
    sides = [s.strip() for s in (a.side_effect or []) if s.strip()][:6]
    rec = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "by": a.by or "keyring",
        "decision": a.decision.strip(),
        "whys": whys,
        "root_cause": (str(getattr(a, "root_cause", "") or "").strip() or (whys[-1] if whys else "")),
        "side_effects": sides,
        "revisit": a.revisit or "",
    }
    # 261228 CLOSE_5WHY_LINK_V1: 종결 티켓 5Why 참조(선택 필드 · 없으면 예전과 똑같음)
    for _k in ("ticket", "source", "status", "prevention_guard"):
        _v = str(getattr(a, _k, "") or "").strip()
        if _v:
            rec[_k] = _v
    if not rec["decision"]:
        print("decision 이 비어 있어요", file=sys.stderr)
        return 2
    PATH.parent.mkdir(parents=True, exist_ok=True)
    with PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps({"ok": True, "saved": rec["decision"], "whys": len(whys), "side_effects": len(sides),
                      "root_cause": rec["root_cause"]}, ensure_ascii=False))
    return 0


def cmd_list(a):
    rows = _load()[-a.limit:]
    for r in rows:
        print("%s | %s | 근본원인: %s | 부작용 %d | 재검토 %s" % (
            r.get("ts"), r.get("decision"), r.get("root_cause"), len(r.get("side_effects") or []), r.get("revisit") or "-"))
    if not rows:
        print("(기록 0건)")
    return 0


def cmd_stats(a):
    rows = _load()
    print(json.dumps({"total": len(rows), "with_root": sum(1 for r in rows if r.get("root_cause")),
                      "with_side_effects": sum(1 for r in rows if r.get("side_effects"))}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--decision", required=True)
    r.add_argument("--why", action="append", default=[])
    r.add_argument("--root-cause", default="")
    r.add_argument("--side-effect", action="append", default=[])
    r.add_argument("--revisit", default="")
    r.add_argument("--by", default="keyring")
    r.add_argument("--ticket", default="")
    r.add_argument("--source", default="")
    r.add_argument("--status", default="")
    r.add_argument("--prevention-guard", dest="prevention_guard", default="")
    r.set_defaults(func=cmd_record)
    l = sub.add_parser("list")
    l.add_argument("--limit", type=int, default=5)
    l.set_defaults(func=cmd_list)
    s = sub.add_parser("stats")
    s.set_defaults(func=cmd_stats)
    a = ap.parse_args()
    sys.exit(a.func(a))


if __name__ == "__main__":
    main()
