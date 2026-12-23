#!/usr/bin/env python3
"""zero_proposal_balance.py — 제안함 생성·결정 속도 균형 판정 (AA060).

제안함 전체 파일 수에는 아카이브·보강요청 같은 하위 폴더가 섞여 있어
순증가를 볼 수 없다. 맨위 제안만 세고, 스냅샷과 견줘 순증가가 양수면
새 제안 생성을 멈추라고 판정한다. 오래된 맨위 제안은 분류 후보로 낸다.
기본은 읽기 전용이며 파일을 옮기지 않는다.
"""
import argparse, datetime, json, pathlib, sys

ROOT = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE = pathlib.Path.home() / ".hermes" / "state" / "proposal_balance.json"

def verdict(top_now, top_before, created_today, decided_today):
    """순증가와 생성 중단 여부. 합성 시험용 순수 함수."""
    net = None if top_before is None else top_now - top_before
    stop = bool((net is not None and net > 0) or created_today > decided_today)
    return {"맨위제안": top_now, "순증가": net, "오늘생성": created_today,
            "오늘결정": decided_today, "생성멈춤권고": stop}

def scan(root=ROOT, now=None):
    now = now or datetime.datetime.now()
    prop = root / "제안함"
    top = sorted(prop.glob("*.md")) if prop.exists() else []
    total = len(list(prop.rglob("*.md"))) if prop.exists() else 0
    created = sum(1 for p in top
                  if datetime.datetime.fromtimestamp(p.stat().st_mtime).date() == now.date())
    old = [{"파일": p.name,
            "나이일": (now - datetime.datetime.fromtimestamp(p.stat().st_mtime)).days}
           for p in top
           if (now - datetime.datetime.fromtimestamp(p.stat().st_mtime)).days >= 2]
    decided = 0
    for st in ("완료", "취소"):
        d = root / st
        if d.exists():
            decided += sum(1 for p in d.rglob("*.md")
                           if datetime.datetime.fromtimestamp(p.stat().st_mtime).date() == now.date()
                           and "제안" in p.name)
    return len(top), total, created, decided, old

def self_test():
    assert verdict(5, 3, 4, 1)["생성멈춤권고"] is True
    assert verdict(2, 5, 1, 4)["순증가"] == -3
    assert verdict(2, 5, 1, 4)["생성멈춤권고"] is False
    assert verdict(2, None, 0, 0)["순증가"] is None
    print("self-test PASS 순증가양수=멈춤, 순증가음수=계속, 첫측정=기준선")
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--record", action="store_true", help="오늘 맨위 수를 스냅샷에 남긴다")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    now = datetime.datetime.now()
    top, total, created, decided, old = scan(now=now)
    state = {}
    if STATE.exists():
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    before = state.get("top")
    if state.get("date") == now.date().isoformat():
        before = state.get("top_start", before)
    r = verdict(top, before, created, decided)
    r.update({"기준시각": now.strftime("%Y-%m-%d %H:%M KST"),
              "제안함전체_하위포함": total, "오래된맨위_분류후보": old})
    if a.record:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(
            {"date": now.date().isoformat(),
             "top_start": state.get("top_start", top) if state.get("date") == now.date().isoformat() else top,
             "top": top}, ensure_ascii=False), encoding="utf-8")
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(f"제안함 균형 {r['기준시각']} · 맨위 {top}건(전체 {total}건 중 하위 제외) · 순증가 {r['순증가']} · 오늘생성 {created} · 오늘결정 {decided} · 생성멈춤권고 {'예' if r['생성멈춤권고'] else '아니오'} · 오래된 분류후보 {len(old)}건")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_proposal_balance', 1, True)
    sys.exit(main())
