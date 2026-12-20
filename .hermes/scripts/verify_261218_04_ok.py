#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-04 검증: 스냅샷 누적(오늘 1건·멱등), 08시 훅, 30일 차트+MDD 모듈, 거래일지, 200 응답, 계좌번호 미노출."""
import datetime
import glob
import hashlib
import json
import os
import py_compile
import subprocess
import sys
import urllib.request

H = os.path.expanduser("~")
D = os.path.join(H, ".hermes/services/runtime/dashboard")
KST = datetime.timezone(datetime.timedelta(hours=9))
today = datetime.datetime.now(KST).date().isoformat()
ok = True


def chk(name, cond):
    global ok
    print(("OK   " if cond else "FAIL ") + name)
    ok = ok and bool(cond)


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def md5(p):
    return hashlib.md5(open(p, "rb").read()).hexdigest()


# ---------------------------------------------------------- 스냅샷 누적 파일
sp = os.path.join(H, "invest/invest_snapshots.json")
spd = json.load(open(sp, encoding="utf-8"))
snaps = spd.get("snapshots") or []
chk("스냅샷 증분 JSON 존재(%d건)" % len(snaps), os.path.exists(sp) and len(snaps) >= 1)
dates = [s.get("date") for s in snaps]
chk("오늘(%s) 스냅샷 1건" % today, dates.count(today) == 1)
chk("날짜 중복 없음(하루 1건)", len(dates) == len(set(dates)))
tt = [s for s in snaps if s.get("date") == today]
t = tt[0] if tt else {}
chk("오늘 스냅샷 총평가액·매입액·손익 숫자",
    num(t.get("total_value")) and t["total_value"] > 0 and num(t.get("total_buy")) and t["total_buy"] > 0
    and num(t.get("pl")) and num(t.get("pl_pct")))
chk("스냅샷 캡처 시각·원본 state 기준 시각 있음", bool(t.get("captured_at")) and bool(t.get("state_updated")))
chk("첫날은 오늘 값 1건(오늘 기준 누적 %d건)" % len(snaps), len(snaps) >= 1 and dates[0] == today if len(snaps) == 1 else True)

# ---------------------------------------------------------- 저널 JSON + 사본
jp = os.path.join(H, "invest/invest_journal.json")
dp = os.path.join(D, "invest_journal.json")
chk("invest_journal.json + 대시보드 사본 md5 같음",
    os.path.exists(jp) and os.path.exists(dp) and md5(jp) == md5(dp))
d = json.load(open(jp, encoding="utf-8"))
chk("저널에 스냅샷 건수/%d 반영" % len(snaps),
    d.get("snapshots", {}).get("count") == len(snaps)
    and d.get("snapshots", {}).get("last_date") == today)
m = d.get("mdd") or {}
chk("MDD(고점 대비 낙폭) 숫자·계산일수·설명", num(m.get("pct")) and m["pct"] <= 0
    and m.get("days") == len(snaps) and bool(m.get("note")))
# 재계산 대조
peak, worst = None, 0.0
for s in sorted(snaps, key=lambda x: str(x.get("date"))):
    v = float(s["total_value"])
    peak = v if peak is None or v > peak else peak
    if peak:
        worst = min(worst, (v / peak - 1.0) * 100.0)
chk("MDD 재계산 일치(%.2f%%)" % worst, abs(round(worst, 2) - float(m.get("pct", 99))) < 0.01)

tr = d.get("trades") or {}
items = tr.get("items") or []
chk("토스 거래일지 실측 %d건" % len(items), tr.get("count") == len(items) and len(items) > 0)
sample = items[:100]
chk("거래 항목 일시·종목·수량·가격 다 있음",
    all(x.get("time_label") and x.get("symbol") and num(x.get("quantity")) and x["quantity"] > 0
        and num(x.get("price")) and x["price"] > 0 for x in sample))
chk("거래 항목 매수/매도만(취소·입출금·환전 제외)",
    all(x.get("side") in ("BUY", "SELL") and x.get("side_label") in ("매수", "매도") for x in items))
chk("거래일지 기간·기준 문구", bool(tr.get("note")) and tr.get("window_days") == 30 and bool(tr.get("from")))
chk("저널 기준 시각 있음", bool(d.get("updated")))

# ---------------------------------------------------------- 화면 모듈/연결
js = open(os.path.join(D, "invest-journal.js"), encoding="utf-8").read()
chk("invest-journal.js 존재(%dB)" % len(js.encode("utf-8")),
    all(k in js for k in ("수익률 추이", "고점 대비 낙폭 (MDD)", "매매 거래일지", "최근 거래 없음",
                          "polyline", "invest_journal.json", "일시", "종목", "수량", "가격", "30일")))
html = open(os.path.join(D, "invest2.html"), encoding="utf-8").read()
chk("invest2.html 이 invest-journal.js 를 한 번 불러옴", html.count('src="/invest-journal.js"') == 1)
chk("invest2.html 백업 1개 있음", len(glob.glob(os.path.join(D, "invest2.html.bak_pk2_261218-04_*"))) >= 1)

# ---------------------------------------------------------- 08시 훅 (새 타이머 없음)
brief = open(os.path.join(H, ".hermes/scripts/invest_brief.py"), encoding="utf-8").read()
chk("invest_brief.py 에 스냅샷 누적 훅(--snapshot-only)",
    "invest_journal.py" in brief and "--snapshot-only" in brief and "record_snapshot(day)" in brief
    and "now.hour != 8" in brief)
chk("invest_brief.py 백업 1개 있음",
    len(glob.glob(os.path.join(H, ".hermes/scripts/invest_brief.py.bak_pk2_261218-04_*"))) >= 1)
try:
    py_compile.compile(os.path.join(H, "invest/invest_journal.py"), doraise=True)
    py_compile.compile(os.path.join(H, ".hermes/scripts/invest_brief.py"), doraise=True)
    chk("py_compile 통과(invest_journal.py·invest_brief.py)", True)
except Exception as e:  # noqa
    chk("py_compile 통과: %s" % str(e)[:80], False)
tl = subprocess.run(["systemctl", "--user", "list-timers", "--all", "--no-pager"],
                    capture_output=True, text=True).stdout
chk("invest_journal 새 타이머 없음", "invest_journal" not in tl and "invest-journal" not in tl)
hook = open(os.path.expanduser("~/.config/systemd/user/hermes-reconcile.service.d/10-invest-brief.conf"),
            encoding="utf-8").read()
chk("기존 08:00 훅(invest_brief.py) 유지", "invest_brief.py" in hook)

# ---------------------------------------------------------- 계좌번호 미노출
for f in (jp, sp, os.path.join(D, "invest-journal.js")):
    s = open(f, encoding="utf-8").read()
    chk("계좌번호 미노출 " + os.path.basename(f),
        "accountNo" not in s and "계좌번호" not in s and "accountSeq" not in s)

# ---------------------------------------------------------- HTTP 200
for u in ("invest2.html", "invest_journal.json", "invest-journal.js", "invest_state.json",
          "invest_market.json", "invest-news.js"):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082/" + u, timeout=8) as rp:
            body = rp.read()
            chk(u + " 200 (%dB)" % len(body), rp.status == 200 and len(body) > 100)
    except Exception as e:  # noqa
        chk(u + " 200 (%s)" % type(e).__name__, False)

print("VERDICT", "OK" if ok else "FAIL",
      {"snapshots": len(snaps), "snapshot_today": {k: t.get(k) for k in
        ("date", "total_value", "total_buy", "pl", "pl_pct")},
       "mdd_pct": m.get("pct"), "trades": len(items),
       "trades_top": [(x.get("time_label"), x.get("side_label"), x.get("name"), x.get("quantity"), x.get("price")) for x in items[:3]]})
sys.exit(0 if ok else 1)
