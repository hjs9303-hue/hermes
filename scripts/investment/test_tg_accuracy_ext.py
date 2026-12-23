#!/usr/bin/env python3
"""합성 시험 — 실데이터/실DB 를 건드리지 않고 tg_accuracy_ext.py 를 검증한다.
만드는 것: 임시 폴더 안의 가짜 base json + 가짜 prices.db → 채점·저장·자체검사·OFF 스위치.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD = HERE / "tg_accuracy_ext.py"


def mkprices(p: Path):
    conn = sqlite3.connect(p, timeout=15)
    conn.execute("CREATE TABLE ohlc(symbol TEXT, date TEXT, open REAL, high REAL, low REAL,"
                 " close REAL, volume REAL, source TEXT, updated_at TEXT)")
    rows = []
    # AAA: 100 에서 꾸준히 오르다 중간에 20% 빠졌다 회복 → long 적중, MDD≈20
    seq = [100, 105, 110, 112, 90, 95, 108, 120]
    d0 = date(2026, 9, 1)
    for i, v in enumerate(seq):
        rows.append(("AAA", (d0 + timedelta(days=i * 6)).isoformat(), v, v, v, v, 1000, "test", "t"))
    # BBB: 계속 하락 → short 적중
    for i in range(8):
        rows.append(("BBB", (d0 + timedelta(days=i * 6)).isoformat(), 100 - i * 3,
                     100 - i * 3, 100 - i * 3, 100 - i * 3, 1000, "test", "t"))
    conn.executemany("INSERT INTO ohlc VALUES(?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def mkbase(p: Path):
    d0 = date(2026, 9, 1)
    recs = [
        {"channel": "자산제곱", "channel_username": "assets_x2", "msg_id": 1,
         "mentioned_at": d0.isoformat() + "T09:00:00+09:00", "date": d0.isoformat(),
         "ticker": "AAA", "direction": "long"},
        {"channel": "지텐", "channel_username": "Ten_level", "msg_id": 2,
         "mentioned_at": d0.isoformat() + "T09:00:00+09:00", "date": d0.isoformat(),
         "ticker": "BBB", "direction": "short"},
        {"channel": "차분남", "channel_username": "chavoonnam", "msg_id": 3,
         "mentioned_at": d0.isoformat() + "T09:00:00+09:00", "date": d0.isoformat(),
         "ticker": "ZZZ", "direction": "long"},          # 가격 없음 → 미확인
        {"channel": "코봉", "channel_username": "cobong_edu", "msg_id": 4,
         "mentioned_at": date.today().isoformat() + "T09:00:00+09:00", "date": date.today().isoformat(),
         "ticker": "AAA", "direction": ""},               # 방향없음 + 대기
    ]
    p.write_text(json.dumps({
        "ok": True, "generated_at": "2026-12-21T00:00:00+09:00", "window_days": 120,
        "channels": [{"label": l, "username": u} for l, u in
                     [("자산제곱", "assets_x2"), ("지텐", "Ten_level"),
                      ("차분남", "chavoonnam"), ("코봉", "cobong_edu")]],
        "records": recs,
    }, ensure_ascii=False), encoding="utf-8")


def run(env_extra, *args):
    env = dict(os.environ)
    env.update(env_extra)
    r = subprocess.run([sys.executable, str(MOD), *args], capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    ok = True
    with tempfile.TemporaryDirectory() as td:
        T = Path(td)
        pr, bj, db = T / "prices.db", T / "base.json", T / "ext.sqlite3"
        mkprices(pr)
        mkbase(bj)
        E = {"ACC_EXT_PRICES": str(pr), "ACC_EXT_BASE": str(bj), "ACC_EXT_DB": str(db)}

        # 1) OFF 스위치 — 아무 것도 만들지 않아야 한다
        rc, out = run({**E, "ACC_EXT_V1": "0"})
        t1 = rc == 0 and "건너뜁니다" in out and not db.exists()
        print(("[OK] " if t1 else "[FAIL] ") + "1) ACC_EXT_V1=0 → 즉시 종료, DB 미생성")
        ok &= t1

        # 2) 드라이런 — 요약은 나오고 채점 결과가 맞아야 한다
        rc, out = run({**E}, "--dry-run")
        t2 = (rc == 0 and "+3d" in out and "주간 결재판 제안" in out
              and "저장 안 함" in out and not db.exists())
        print(("[OK] " if t2 else "[FAIL] ") + "2) --dry-run 요약만, DB 미생성")
        ok &= t2

        # 3) ON — 실제 저장 + 자체검사 통과
        rc, out = run({**E, "ACC_EXT_V1": "1"})
        rc2, out2 = run({**E}, "--selftest")
        t3 = rc == 0 and "저장" in out and rc2 == 0 and "검증 통과" in out2
        print(("[OK] " if t3 else "[FAIL] ") + "3) ACC_EXT_V1=1 저장 + --selftest 통과")
        ok &= t3
        print("    " + out2.strip().replace("\n", "\n    "))

        # 4) 채점 정확성 — AAA long 은 +3/+7 적중, BBB short 적중, ZZZ 는 미확인
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=15)
        rows = conn.execute(
            "SELECT channel, ticker, window, status, pct, mdd FROM ext_rows ORDER BY channel, window"
        ).fetchall()
        conn.close()
        aaa3 = [r for r in rows if r[1] == "AAA" and r[2] == 3 and r[0] == "자산제곱"]
        aaa30 = [r for r in rows if r[1] == "AAA" and r[2] == 30 and r[0] == "자산제곱"]
        bbb7 = [r for r in rows if r[1] == "BBB" and r[2] == 7 and r[0] == "지텐"]
        zzz = [r for r in rows if r[1] == "ZZZ"]
        # AAA +3: 100→105 적중 / AAA +30: 112→90 구간 낙폭이 MDD 에 잡혀야 한다
        t4 = (bool(aaa3) and aaa3[0][3] == "적중"
              and bool(aaa30) and aaa30[0][5] is not None and aaa30[0][5] >= 15
              and bool(bbb7) and bbb7[0][3] == "적중"
              and bool(zzz) and all(r[3] == "미확인" for r in zzz))
        print(("[OK] " if t4 else "[FAIL] ") + f"4) 채점: AAA+3={aaa3[:1]} AAA+30 MDD={aaa30[0][5] if aaa30 else None} BBB+7={bbb7[0][3] if bbb7 else None} ZZZ={[r[3] for r in zzz][:1]}")
        ok &= bool(t4)

        # 5) 미확인 M 집계가 표에 남는지
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=15)
        m = conn.execute("SELECT unverified_m FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()[0]
        conn.close()
        t5 = m >= 3
        print(("[OK] " if t5 else "[FAIL] ") + f"5) 미확인 M 집계 runs.unverified_m={m}")
        ok &= t5

    print("\n결과:", "ALL PASS" if ok else "FAIL 있음")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
