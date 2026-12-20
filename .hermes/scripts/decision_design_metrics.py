#!/usr/bin/env python3
# 261221 muse_4 폐루프 수리(8·9): 결정 기록 동결 감지 + 설계 적용률 실측 (무토큰)
# - 결정: ~/.hermes/state/decision_5why.jsonl 건수·마지막 기록·동결일수
# - 설계 적용률: queue.db 설계 티켓 완료/(완료+대기+진행중+보류) 실측. 0% 고정값 금지.
#   분모 0이면 null(미측정)로 보고한다 — 0%로 위장하지 않는다.
import json, pathlib, sqlite3, subprocess, sys, time
from datetime import datetime
HOME = pathlib.Path.home()
def main():
    alert = "--alert" in sys.argv
    rows = []
    p = HOME / ".hermes/state/decision_5why.jsonl"
    if p.exists():
        for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try: rows.append(json.loads(ln))
            except ValueError: pass
    last_ts = rows[-1].get("ts", "") if rows else ""
    age_days = None
    try:
        age_days = round((datetime.now() - datetime.strptime(last_ts, "%Y-%m-%d %H:%M:%S")).total_seconds() / 86400, 1)
    except Exception:
        pass
    frozen = (not rows) or (age_days is not None and age_days > 7)
    con = sqlite3.connect(f"file:{HOME}/.hermes/state/queue.db?mode=ro", uri=True)
    def counts(cond):
        return dict(con.execute(f"select status,count(*) from tickets where {cond} group by status").fetchall())
    design = counts("title like '%설계%'")
    gemini = counts("title like '제미나이 설계%'")
    def rate(c):
        denom = sum(c.get(s, 0) for s in ("완료", "대기", "진행중", "보류"))
        return (round(c.get("완료", 0) / denom, 3) if denom else None), denom
    dr, dd = rate(design); gr, gd = rate(gemini)
    seen_p = HOME / ".hermes/state/gemini_design_seen.json"
    seen = json.loads(seen_p.read_text()) if seen_p.exists() else []
    m = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
         "결정기록수": len(rows), "결정마지막": last_ts, "결정동결일수": age_days,
         "결정동결": frozen,
         "설계티켓": design, "설계적용률_실측": dr, "설계분모": dd,
         "제미나이설계티켓": gemini, "제미나이적용률_실측": gr, "제미나이분모": gd,
         "제미나이설계문서처리수": len(seen),
         "측정원천": "queue.db tickets(title 설계) + decision_5why.jsonl"}
    out = HOME / ".hermes/state/design_adoption.json"
    out.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    with (HOME / ".hermes/state/design_adoption.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(m, ensure_ascii=False) + "\n")
    pct = f"{dr:.0%}" if dr is not None else "미측정(분모0)"
    print(f"결정기록 {len(rows)}건 마지막 {last_ts or '없음'} 동결 {frozen}({age_days}일) · "
          f"설계 적용률 실측 {pct} (완료 {design.get('완료',0)}/{dd}) · 제미나이 설계문서 {len(seen)}건 처리")
    if alert and frozen:
        msg = (f"[결정기록 동결] 마지막 기록 {last_ts or '없음'} ({age_days}일 전), 총 {len(rows)}건. "
               f"온보딩 절차: decision_5why.py record 로 오늘 결정 1건 이상 기록 필요. "
               f"설계 적용률 실측 {pct}.")
        subprocess.run([sys.executable, str(HOME / ".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"],
                       capture_output=True, text=True, timeout=60)
        print("동결 알림 발송 #총괄")
    return 0
if __name__ == "__main__":
    sys.exit(main())
