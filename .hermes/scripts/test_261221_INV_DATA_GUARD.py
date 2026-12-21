# -*- coding: utf-8 -*-
"""261221-INV-DATA-GUARD 단위시험: price_guard·tz_killzone"""
import sys, os
sys.path.insert(0, os.path.expanduser("~/.hermes/scripts/investment"))
import price_guard as pg
import tz_killzone as tk

p = f = 0
def ok(name, cond):
    global p, f
    if cond: p += 1; print("PASS " + name)
    else: f += 1; print("FAIL " + name)

# --- guard_split_or_adj_jump ---
ok("정상 갭 OK", pg.guard_split_or_adj_jump(100, 101, 102, "NVDA") == "OK")
ok("10:1 분할 급락 감지", pg.guard_split_or_adj_jump(100, 10, 10.2, "NVDA").startswith("NEED_FULL_ADJ_REFRESH:NVDA"))
ok("역분할 급등 감지", pg.guard_split_or_adj_jump(10, 100, 101, "TQQQ").startswith("NEED_FULL_ADJ_REFRESH"))
ok("경계 0.55 감지", pg.guard_split_or_adj_jump(100, 55, 56, "X").startswith("NEED_FULL_ADJ_REFRESH"))
ok("경계 1.85 감지", pg.guard_split_or_adj_jump(100, 185, 186, "X").startswith("NEED_FULL_ADJ_REFRESH"))
ok("경계 바로 안쪽 OK", pg.guard_split_or_adj_jump(100, 56, 57, "X") == "OK")
ok("prev_close 0 안전", pg.guard_split_or_adj_jump(0, 100, 100, "X") == "OK")
ok("깨진 값 안전", pg.guard_split_or_adj_jump(None, "a", None, "X") == "OK")

# --- find_swings_no_lookahead ---
bars = []
for i, h in enumerate([10, 11, 12, 15, 12, 11, 10, 9, 8, 9, 11, 13, 11, 10, 9]):
    bars.append({"high": h, "low": h - 2, "time": 1000 + i * 86400})
sw = pg.find_swings_no_lookahead(bars, left=2, right=2)
hi = [s for s in sw if s["side"] == "high"]
ok("스윙 고점 탐지", any(s["pivot_idx"] == 3 for s in hi))
s3 = [s for s in hi if s["pivot_idx"] == 3][0]
ok("confirmed_idx = pivot+right", s3["confirmed_idx"] == 5)
ok("confirmed_time 이 pivot_time 뒤", s3["confirmed_time"] > s3["pivot_time"])
ok("confirmed_time 은 bars[5].time", s3["confirmed_time"] == bars[5]["time"])
lo = [s for s in sw if s["side"] == "low"]
ok("스윙 저점 탐지", any(s["pivot_idx"] == 8 for s in lo))
ok("저점 confirmed 10", [s for s in lo if s["pivot_idx"] == 8][0]["confirmed_idx"] == 10)
ok("as_of 4 에선 pivot3 아직 모름", not any(s["pivot_idx"] == 3 for s in pg.swings_usable_as_of(sw, 4)))
ok("as_of 5 에서 pivot3 확정", any(s["pivot_idx"] == 3 for s in pg.swings_usable_as_of(sw, 5)))
ok("빈 입력 []", pg.find_swings_no_lookahead([]) == [])
ok("left/right<1 안전", pg.find_swings_no_lookahead(bars, 0, 2) == [])
ok("깨진 봉 버림", len(pg.find_swings_no_lookahead([{"high": "x", "low": 1}, {"high": 1, "low": 5}], 1, 1)) == 0)

# --- classify_ict_killzone (DST/EST) ---
# 2026-07-15 (EDT, UTC-4) 08:30 ET = 12:30 UTC
ts_edt = tk.et_to_utc_ts(2026, 7, 15, 8, 30)
ok("7월은 EDT(dst True)", tk.is_dst_ny(ts_edt) is True)
ok("7월 08:30 ET = NY_AM_KZ", tk.classify_ict_killzone(ts_edt) == "NY_AM_KZ")
# 2026-01-15 (EST, UTC-5) 08:30 ET = 13:30 UTC
ts_est = tk.et_to_utc_ts(2026, 1, 15, 8, 30)
ok("1월은 EST(dst False)", tk.is_dst_ny(ts_est) is False)
ok("1월 08:30 ET = NY_AM_KZ", tk.classify_ict_killzone(ts_est) == "NY_AM_KZ")
ok("EST/EDT UTC 차이 1시간", (ts_est - ts_edt) != 0 and (tk.et_to_utc_ts(2026, 1, 15, 8, 30) - tk.et_to_utc_ts(2026, 1, 15, 9, 30)) == -3600)
ok("런던킬존 03:00 ET", tk.classify_ict_killzone(tk.et_to_utc_ts(2026, 7, 15, 3, 0)) == "LONDON_KZ")
ok("NY_PM 14:00 ET", tk.classify_ict_killzone(tk.et_to_utc_ts(2026, 7, 15, 14, 0)) == "NY_PM_KZ")
ok("NY_PM 13:29 ET 는 NONE", tk.classify_ict_killzone(tk.et_to_utc_ts(2026, 7, 15, 13, 29)) == "NONE")
ok("ASIA 21:00 ET", tk.classify_ict_killzone(tk.et_to_utc_ts(2026, 7, 15, 21, 0)) == "ASIA_KZ")
ok("점심 12:00 ET NONE", tk.classify_ict_killzone(tk.et_to_utc_ts(2026, 7, 15, 12, 0)) == "NONE")
ok("깨진 ts NONE", tk.classify_ict_killzone(None) == "NONE")
r = tk.killzone_kst_range(ts_edt)
ok("kst_range zone", r.get("zone") == "NY_AM_KZ" and "kst_start" in r)
# EDT 08:30 ET = 21:30 KST
ok("EDT NY_AM 시작 07:00 ET = 20:00 KST", r["kst_start"] == "20:00" and r["kst_end"] == "23:00")
r_est = tk.killzone_kst_range(ts_est)
ok("EST NY_AM 시작 07:00 ET = 21:00 KST", r_est["kst_start"] == "21:00" and r_est["kst_end"] == "00:00")

# --- OFF 스위치 ---
os.environ["DATA_GUARD_V1"] = "0"
ok("OFF guard OK", pg.guard_split_or_adj_jump(100, 10, 10, "X") == "OK")
ok("OFF swings []", pg.find_swings_no_lookahead(bars) == [])
ok("OFF killzone NONE", tk.classify_ict_killzone(ts_edt) == "NONE")
os.environ["DATA_GUARD_V1"] = "1"
ok("다시 ON", tk.classify_ict_killzone(ts_edt) == "NY_AM_KZ")

print("VERDICT %s pass=%d fail=%d" % ("OK" if f == 0 else "FAIL", p, f))
sys.exit(0 if f == 0 else 1)
