#!/usr/bin/env python3
# 261221 muse_4 폐루프 수리(8·9): 결정 기록 동결 감지 + 설계 적용률 실측 (무토큰)
# - 결정: ~/.hermes/state/decision_5why.jsonl 건수·마지막 기록·동결일수
# - 설계 적용률: queue.db 설계 티켓 완료/(완료+대기+진행중+보류) 실측. 0% 고정값 금지.
#   분모 0이면 null(미측정)로 보고한다 — 0%로 위장하지 않는다.
import json, pathlib, sqlite3, subprocess, sys, time
from datetime import datetime
HOME = pathlib.Path.home()
if str(HOME / ".hermes/scripts") not in sys.path:
    sys.path.insert(0, str(HOME / ".hermes/scripts"))
import queue_db as _qdb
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
    # 20261221 갈래D: 결정 기록 3원화 — 정본=공유/결정기록/, 기계미러=decision_5why.jsonl,
    # 결정장부.md는 보류결정 대기 장부(결정기록 아님). 동결은 세 곳 전원 확인 후에만 판정.
    SHARE = pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유')
    def _src_age_days(p):
        try: return round((time.time() - p.stat().st_mtime) / 86400, 1)
        except Exception: return None
    _dec_dir = SHARE / '결정기록'
    _dec_files = sorted([x for x in _dec_dir.glob('D-*.md')]) if _dec_dir.is_dir() else []
    _ledger = SHARE / '결정장부.md'
    _sources = {
        '정본_결정기록': {'건수': len(_dec_files),
                          '마지막수정_일전': _src_age_days(max(_dec_files, key=lambda x: x.stat().st_mtime)) if _dec_files else None},
        '미러_decision_5why': {'건수': len(rows), '마지막': last_ts, '마지막_일전': age_days},
        '대기장부_결정장부': {'존재': _ledger.exists(), '마지막수정_일전': _src_age_days(_ledger),
                              '주의': '보류결정 대기 목록이지 결정기록 정본이 아님'},
    }
    _ages = [v.get('마지막수정_일전', v.get('마지막_일전')) for v in _sources.values()]
    frozen = all((a is None or a > 7) for a in _ages)  # 전원 7일 넘게 조용할 때만 동결
    try:
        _idx = _dec_dir / '_동기화_색인.md'
        _idx.write_text(
            '# 결정 기록 동기화 색인 (자동 생성, decision_design_metrics.py)\n\n'
            '> 정본: 이 폴더(공유/결정기록/) · 기계 미러: ~/.hermes/state/decision_5why.jsonl · '
            '공유/결정장부.md는 보류결정 대기 장부로 결정기록이 아니다.\n'
            '> 새 결정은 정본에 D-YYYYMMDD-제목.md로 쓰고, 5Why가 필요하면 decision_5why.py record도 함께 남긴다.\n\n'
            + '\n'.join(f"- {k}: {v}" for k, v in _sources.items())
            + f"\n- 동결판정(전원 확인): {frozen}\n- 갱신: {time.strftime('%Y-%m-%d %H:%M:%S')}\n",
            encoding='utf-8')
    except Exception:
        pass
    con = sqlite3.connect(f"file:{_qdb.DB_PATH}?mode=ro", uri=True, timeout=15)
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
    m = {"schema_version": 2, "source": "decision_design_metrics",
         "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
         "설계적용률기준": "정본: queue.db 설계 티켓 완료/(완료+대기+진행중+보류) (metrics_canon)", 
         "결정기록수": len(rows), "결정마지막": last_ts, "결정동결일수": age_days,
         "결정동결": frozen, "결정원천3곳": _sources,
         "설계티켓": design, "설계적용률_실측": dr, "설계분모": dd,
         "제미나이설계티켓": gemini, "제미나이적용률_실측": gr, "제미나이분모": gd,
         "제미나이설계문서처리수": len(seen),
         "측정원천": "queue.db tickets(title 설계) + decision_5why.jsonl"}
    out = HOME / ".hermes/state/design_adoption.json"
    out.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    with (HOME / ".hermes/state/design_adoption.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(m, ensure_ascii=False) + "\n")
    pct = f"{dr:.0%}" if dr is not None else "미측정(분모0)"
    print(f"결정 정본 {_sources['정본_결정기록']['건수']}건·미러 {len(rows)}건·장부수정 {_sources['대기장부_결정장부']['마지막수정_일전']}일전 동결(전원) {frozen} · "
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
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
