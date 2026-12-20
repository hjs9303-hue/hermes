#!/usr/bin/env python3
"""Append daily invest prices to a time-series jsonl (idempotent by date+symbol).

261220-1310: 이력이 깨졌으면 중복 적재하지 않고 멈추고, 숫자가 아닌 가격·깨진 날짜는 넣지 않는다.
261220-1825A: 깨진 종목이 섞이면 일부만 적재하지 않고, 0원·미래 날짜 가격은 넣지 않는다.
"""
import datetime, json, math, pathlib, sys
USAGE = chr(10).join(["사용법: invest_timeseries_append.py (인자 없이 실행하면 오늘 가격을 시계열에 적재)","  -h, --help  이 도움말만 보여주고 아무것도 쓰지 않음"])
if sys.argv[1:] in (["-h"], ["--help"]):
    print(USAGE); raise SystemExit(0)
if sys.argv[1:]:
    print(USAGE, file=sys.stderr); raise SystemExit(2)
base = pathlib.Path.home() / "invest"
src = base / "price_daily.json"
dst = base / "price_history.jsonl"
try:
    data = json.loads(src.read_text(encoding="utf-8"))
except Exception as exc:
    print(json.dumps({"ok": False, "error": f"가격 파일을 읽을 수 없음, 적재하지 않음: {exc}"}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(1)
if not isinstance(data, dict) or not isinstance(data.get("prices"), dict):
    print(json.dumps({"ok": False, "error": "prices가 객체가 아님, 적재하지 않음"}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(1)
seen = set()
if dst.exists():
    for line in dst.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except Exception:
            print(json.dumps({"ok": False, "error": "이력 파일 깨짐, 중복 적재 막고 멈춤"}, ensure_ascii=False), file=sys.stderr)
            raise SystemExit(1)
        if not isinstance(r, dict) or not r.get("date") or not r.get("symbol"):
            print(json.dumps({"ok": False, "error": "이력 줄 모양 깨짐, 중복 적재 막고 멈춤"}, ensure_ascii=False), file=sys.stderr)
            raise SystemExit(1)
        seen.add((r.get("date"), r.get("symbol")))
def _valid(sym, v):
    if not isinstance(v, dict) or not sym.strip():
        return False
    price = v.get("price")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
        return False
    try:
        day = datetime.date.fromisoformat(str(v.get("date") or ""))
    except ValueError:
        return False
    if day > datetime.date.today():
        return False
    return True
valid, invalid = [], []
for sym, v in sorted(data["prices"].items()):
    (valid if _valid(sym, v) else invalid).append((sym, v))
if invalid:
    names = ", ".join(str(sym) for sym, _ in invalid[:10])
    print(json.dumps({"ok": False, "error": f"깨진 종목 {len(invalid)}개({names}), 일부만 적재하지 않음"}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(1)
if not valid:
    print(json.dumps({"ok": False, "error": "prices 비었거나 쓸 수 있는 종목 0개, 적재하지 않음"}, ensure_ascii=False), file=sys.stderr)
    raise SystemExit(1)
added = 0
with dst.open("a", encoding="utf-8") as f:
    for sym, v in valid:
        key = (v["date"], sym)
        if key in seen:
            continue
        f.write(json.dumps({"date": v["date"], "symbol": sym, "price": v["price"], "updated": data.get("updated")}, ensure_ascii=False) + "\n")
        seen.add(key)
        added += 1
print(f"appended={added} total_keys={len(seen)} file={dst}")
