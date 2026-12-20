#!/usr/bin/env python3
"""뮤직앱 차트 날짜 신선도 자동 확인 (ticket 261213-140).

- 멜론/벅스/빌보드 차트 파일에서 최신 날짜를 찾아요.
- 곡 목록이 며칠째 똑같은지 세요 (어제, 그제와 비교).
- 2일 이상 그대로면 '차트가 오래됐어요'라고 표시해요.
  (빌보드는 한 주에 한 번 바뀌는 차트라, 8일 이상 그대로일 때만 알려요.)
- 결과를 data/chart_freshness.json에 저장해요.
- 매일 09:00 차트 동기화 뒤에도 돌아요.
- 앱은 /music-app/api/chart/freshness 로 이 결과를 읽어요.
"""
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path("/home/fred9303/.hermes/services/runtime/dashboard/data")
OUT = DATA / "chart_freshness.json"

SOURCES = {
    "melon": ("music_chart_%s.json", "daily"),
    "bugs": ("music_chart_bugs_%s.json", "daily"),
    "billboard": ("music_chart_billboard_%s.json", "weekly"),
}


def _sig(items):
    # 261220-419: 깨진 곡 항목은 건너뛰고 정상 항목만 비교한다
    if not isinstance(items, list):
        return ()
    return tuple((i.get("rank"), i.get("title"), i.get("artist")) for i in items if isinstance(i, dict))


def _load(pattern, day):
    p = DATA / (pattern % day)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    # 261220-419: 목록형 등 사전이 아닌 차트 파일은 없는 것으로 본다
    if not isinstance(d, dict):
        return None
    items = d.get("items")
    if not isinstance(items, list) or not items:
        return None
    return d


def _dates(pattern):
    out = []
    for p in DATA.glob(pattern % "????????"):
        m = re.search(r"(\d{8})\.json$", p.name)
        if m:
            try:
                out.append(datetime.strptime(m.group(1), "%Y%m%d").date())
            except ValueError:
                pass
    return sorted(out)


def check_source(name):
    pattern, kind = SOURCES[name]
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    days = _dates(pattern)
    if not days:
        return {"source": name, "latest_date": "", "days_old": -1,
                "unchanged_days": 0, "old_warning": True,
                "reason": "차트 자료가 없어요.", "count": 0}
    latest = days[-1]
    cur = _load(pattern, latest.strftime("%Y%m%d"))
    if cur is None:
        # 261220-419: 최신 파일이 깨졌으면 오늘 차트로 속이지 않고 오래됨으로 알린다
        return {"source": name, "latest_date": latest.strftime("%Y%m%d"),
                "days_old": (today - latest).days, "unchanged_days": 0,
                "old_warning": True, "reason": "최신 차트 파일을 읽지 못했어요.", "count": 0}
    # 261220-1365: 미래 날짜 차트는 오늘 차트로 속이지 않고 오래됨으로 알린다
    if latest > today:
        return {"source": name, "latest_date": latest.strftime("%Y%m%d"),
                "days_old": (today - latest).days, "unchanged_days": 0,
                "old_warning": True, "reason": "최신 차트 날짜가 미래예요 (%s)." % latest.strftime("%Y%m%d"),
                "count": len(cur.get("items", []))}
    count = len(cur.get("items", [])) if cur else 0
    sig = _sig(cur.get("items", [])) if cur else ()
    # 며칠째 똑같은지: 어제, 그제와 차례로 비교해요.
    unchanged = 1
    d = latest - timedelta(days=1)
    for _ in range(10):
        prev = _load(pattern, d.strftime("%Y%m%d"))
        if prev is None:
            break
        if _sig(prev.get("items", [])) == sig:
            unchanged += 1
            d -= timedelta(days=1)
        else:
            break
    days_old = (today - latest).days
    if kind == "weekly":
        old = days_old >= 8
        if old:
            reason = "최신 차트 날짜가 %d일 전이에요." % days_old
        elif days_old > 0:
            reason = "%d일 전 차트예요 (한 주에 한 번 바뀌어요)." % days_old
        else:
            reason = "이번 주 차트예요."
    else:
        old = (days_old >= 2) or (unchanged >= 2)
        if days_old >= 2:
            reason = "최신 차트 날짜가 %d일 전이에요." % days_old
        elif unchanged >= 2:
            reason = "어제와 곡 목록이 똑같아요 (%d일째)." % unchanged
        else:
            reason = "오늘 차트예요."
    return {"source": name, "latest_date": latest.strftime("%Y%m%d"),
            "days_old": days_old, "unchanged_days": unchanged,
            "old_warning": old, "reason": reason, "count": count}


def check():
    today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    sources = {name: check_source(name) for name in SOURCES}
    result = {
        "checked_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "today": today,
        "sources": sources,
        "any_old": any(s["old_warning"] for s in sources.values()),
    }
    return result


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["-h"], ["--help"]):
        print("사용법: python3 chart_freshness_check.py  (인자 없이 실행하면 차트 신선도를 확인해 저장해요)")
        return 0
    if argv:
        print("모르는 인자예요: %s (인자 없이 실행하거나 --help를 보세요)" % " ".join(argv), file=sys.stderr)
        return 2
    result = check()
    try:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        # 261220-419: 저장 실패는 traceback이 아니라 또렷한 실패로 알린다
        print("저장 실패: %s" % exc, file=sys.stderr)
        return 1
    for name, s in result["sources"].items():
        print("%s: 최신=%s %d일 전, %d일째 똑같음, 오래됨=%s, %s" % (
            name, s["latest_date"] or "없음", s["days_old"],
            s["unchanged_days"], "예" if s["old_warning"] else "아니요", s["reason"]))
    print("저장: %s" % OUT)
    # 261220-md1343: 오래됐거나 날짜 없는 출처가 있으면 성공으로 끝내지 않는다
    if result.get("any_old") or any(not s.get("latest_date") for s in result["sources"].values()):
        print("차트 신선도 실패: 오래됐거나 날짜 없는 출처가 있어요", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
