#!/usr/bin/env python3
"""대기+hold_reason 잔존 자동청소 (2026-12-15, 261215-78 후속).

이유: self_take.py 78행이 (status!=진행중 && hold_reason) 이면 잡기를 막는다.
     격리가 풀려 대기로 돌아왔는데 hold_reason만 안 지워지면 아무도 못 잡는 고리가 된다.
     (261215-78·261215-45 에서 실제로 이 모양이 나왔다.)

안전 조건(모두 만족해야 청소):
  - 폴더가 대기/
  - status == '대기'
  - hold_reason 존재
  - 결정 대기 표시 없음: wait_human / decision_owner / resume_after / blocked_reason 모두 비어 있음
    (이 표시가 있으면 '보류로 가야 할 티켓'이라 hold_reason을 지우면 안 된다)

사용: hold_reason_clean.py [--apply] [--json]
  기본 dry-run. --apply 로 반영(백업 .bak_kr2_holdclean_*).
  --json 은 마지막 줄에 결과 dict 출력(hq_check_all 이 파싱).
"""
import sys, re, argparse, shutil, json
from datetime import datetime
from pathlib import Path
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import queue_board as qb

ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")

def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")

def classify(meta):
    hr = (meta.get("hold_reason") or "").strip()
    st = (meta.get("status") or "").strip()
    if not hr or st != "대기":
        return "not-target"
    # 2026-12-16 (261216-09): 자동 격리(2회 연속 실패/반납) 표시는 진짜 보류
    # 표시다. 지우면 self_take 가 다시 잡아 재배정->반납 고리가 돈다.
    # 지우지 않고 보류/로 옮긴다.
    if any(k in hr for k in ("자동 격리", "자동격리", "2회 연속")):
        # 다시 시작할 날짜가 아직 안 지났으면 격리를 유지한다(보류로).
        # 날짜가 지났으면 factory_supervisor 가 이미 대기로 되돌린 것이라
        # 여기서 또 보류로 옮기면 서로 핑퐁한다 -> 그때는 정상 청소한다.
        ra = (meta.get("resume_after") or "").strip().strip('"').strip("'")
        if ra:
            try:
                import datetime as _dt
                d = _dt.date.fromisoformat(ra[:10])
                if d >= _dt.date.today():
                    return "quarantine"   # 아직 격리 기간 -> 보류 유지
                return "clean"            # 기간 지남 -> 정상 해제(새 시도 허용)
            except Exception:
                return "quarantine"
        return "quarantine"
    blockers = {k: (meta.get(k) or "").strip() for k in
                ("wait_human", "decision_owner", "resume_after", "blocked_reason")}
    has_block = any(v and v.lower() not in ("no", "0", "false") for v in blockers.values())
    return "skip" if has_block else "clean"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    dq = ROOT / "대기"
    clean, skip, held, total = [], [], [], 0
    if dq.exists():
        for p in dq.glob("*.md"):
            if ".bak" in p.name:
                continue
            try:
                meta, body = qb.parse(p)
            except Exception:
                continue
            c = classify(meta)
            if c == "not-target":
                continue
            total += 1
            if c == "clean":
                clean.append((p, meta, body))
            elif c == "quarantine":
                held.append((p, meta, body))
            else:
                skip.append(meta.get("id"))

    done, moved = [], []
    if a.apply:
        for p, meta, body in held:
            bak = p.with_name(p.name + ".bak_kr5_holdmove_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
            shutil.copy2(p, bak)
            txt = p.read_text(encoding="utf-8", errors="ignore")
            try:
                import hold_three as _h3
                _r = (meta.get("hold_reason") or "2회 연속 실패/반납 자동 격리").strip()
                # 261225-STAGE3: decision_owner="총괄팀"(독약 딱지) 자동 부착 금지 → escalated_to="총괄팀"
                _o = (meta.get("decision_owner") or "").strip()
                _esc = "" if _o else _h3.AUTO_DECIDER
                _d = (meta.get("resume_after") or "").strip() or _h3.default_resume()
                txt = _h3.apply_fields(txt, _r, _o, _d, escalated_to=_esc)
            except Exception:
                pass
            txt = re.sub(r"(?m)^status:.*$", 'status: "대기"', txt, count=1)  # 2026-12-22 보류 폐지
            txt = re.sub(r"(?m)^ready:.*$", 'ready: "false"', txt, count=1)
            if "ready:" not in txt[:2000]:
                txt = txt.replace("---\n", '---\nready: "false"\n', 1)
            line = ("\n- " + now_iso() + " hold_reason_clean: 자동 격리 표시를 지우지 않고 "
                    "대기(막힘)로 옮겼습니다(2026-12-22 보류 폐지).\n")
            hold_dir = ROOT / "대기"
            hold_dir.mkdir(parents=True, exist_ok=True)
            dst = hold_dir / p.name
            if dst.exists() and dst.resolve() != p.resolve():
                dst = hold_dir / (p.stem + "_보류이동.md")
            dst.write_text(txt.rstrip() + line, encoding="utf-8")
            if p != dst and p.exists():
                p.unlink()
            moved.append(meta.get("id"))
        for p, meta, body in clean:
            bak = p.with_name(p.name + ".bak_kr2_holdclean_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
            shutil.copy2(p, bak)
            meta2 = {k: v for k, v in meta.items() if k != "hold_reason"}
            line = f"\n- {now_iso()} hold_reason_clean: 대기+hold_reason 잔존 자동청소 — 격리 표시 제거(결정대기 표시 없음). 이제 self_take로 잡힘.\n"
            qb.write_fm(p, meta2, body.rstrip() + line)
            done.append(meta.get("id"))

    result = {"target": total, "cleaned": len(clean) if a.apply else 0,
              "candidates": [m.get("id") for _, m, _ in clean],
              "skipped_decider": skip, "done": done,
              "quarantine_held": [m.get("id") for _, m, _ in held],
              "moved": moved, "apply": a.apply}
    if a.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"=== 대기+hold_reason 잔존 {total}건 · 청소대상 {len(clean)} · 결정대기 건너뜀 {len(skip)} ===")
        for _, m, _ in clean:
            print(f"  [CLEAN] {m.get('id')}")
        for _, m, _ in held:
            print(f"  [대기막힘] {m.get('id')} (자동 격리 표시 유지)")
        for i in skip:
            print(f"  [SKIP 결정대기] {i}")
        if a.apply:
            print(f"적용: {len(done)}건 청소")
        else:
            print("(dry-run — 반영하려면 --apply)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
