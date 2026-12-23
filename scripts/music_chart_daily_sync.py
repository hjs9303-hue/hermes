#!/usr/bin/env python3
"""매일 09:00 멜론 일간 차트 100곡을 받아 캐시에 채우고, 백그라운드 수집(warmup)을 걸어 둔다.

systemd: music-chart-daily.timer (매일 09:00 KST)
실패하면 종료 코드 1로 알린다 (2026-12-13 muse2: 조용한 실패 제거). 앱은 열릴 때 스스로 차트를 다시 받는다.
"""
import json, sys, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

BASE = "http://127.0.0.1:8082"
LOG = "/home/fred9303/.hermes/logs/music_chart_daily.log"


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={
        "Referer": "http://127.0.0.1:8082/music-app",
        "Origin": "http://127.0.0.1:8082",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def _num(v):
    # 261220-1738B: 참값·소수는 개수로 세지 않는다
    if isinstance(v,bool): return None
    if isinstance(v,int): return v
    if isinstance(v,str) and v.strip().isdigit(): return int(v.strip())
    return None


def _chart_ok(chart):
    return isinstance(chart,dict) and chart.get('ok') is True and (_num(chart.get('count')) or 0) >= 100


def _warmup_ok(w):
    if not isinstance(w,dict) or w.get('ok') is False or (isinstance(w.get('ok'),str) and w.get('ok').strip().lower() in ('false','0','no')):
        return False
    total=_num(w.get('total')); queued=_num(w.get('queued'))
    return total is not None and queued is not None and total>0 and 0<=queued<=total



def _fresh_hard_fail(fr):
    """261221-578: '어제와 목록이 같다'는 경고(unchanged)만으로는 실패로 끝내지 않는다.
    최신 날짜가 실제로 오래됐거나(days_old 초과) 자료가 없을 때만 실패로 본다.
    (music_qa_wide.py 261220-1010 과 같은 기준: melon 1일, bugs 1일, billboard 7일)"""
    sources = (fr or {}).get("sources") or {}
    for name, limit in (("melon", 1), ("bugs", 1), ("billboard", 7)):
        s = sources.get(name) or {}
        days = s.get("days_old")
        if not isinstance(days, int) or days < 0 or days > limit or not (s.get("count") or 0):
            return True
    return False

def main():
    day = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    lines = ["%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), day)]
    try:
        chart = get(BASE + "/music-app/api/chart?date=" + day)
        lines.append("chart ok=%s source=%s count=%s" % (
            chart.get("ok"), chart.get("source"), chart.get("count")))
        if not _chart_ok(chart):
            lines.append("chart fail: ok/count check failed")
            _write(lines)
            return 1
    except Exception as exc:
        lines.append("chart fail: %s" % str(exc)[:200])
        _write(lines)
        return 1
    try:
        w = get(BASE + "/music-app/api/audio/warmup-chart?date=" + day, timeout=120)
        lines.append("warmup queued=%s total=%s" % (w.get("queued"), w.get("total")))
        if not _warmup_ok(w):
            lines.append("warmup fail: ok/queued/total check failed"); _write(lines); return 1
    except Exception as exc:
        lines.append("warmup fail: %s" % str(exc)[:200])
        _write(lines)
        return 1
    failures = []
    # 261219-Z2922: 신선도 검사 전에 벅스 오늘 차트를 새로 받아온다.
    # 예전에는 멜론만 받고 벅스는 새벽에 받아 둔 저장본으로 신선도를 재서,
    # 벅스 차트가 낮에 바뀌어도 09:00 검사가 어제와 똑같다며 실패했다.
    try:
        bugs = get(BASE + "/music-app/api/chart?src=bugs&date=" + day + "&refresh=1", timeout=120)
        lines.append("bugs-chart ok=%s source=%s count=%s" % (
            bugs.get("ok"), bugs.get("source"), bugs.get("count")))
        if not _chart_ok(bugs):
            lines.append("bugs-chart fail: ok/count check failed")
            failures.append("bugs-chart")
    except Exception as exc:
        lines.append("bugs-chart fail: %s" % str(exc)[:200])
        failures.append("bugs-chart")
    # 261213-140: 차트 신선도 자동 확인 (멜론/벅스/빌보드). 실패해도 동기화는 끝내요.
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import chart_freshness_check as _cfc
        _fr = _cfc.check()
        # 261220-1074: 검사 결과 모양이 깨졌거나 any_old가 참/거짓이 아니면 성공으로 끝내지 않는다
        if (not isinstance(_fr, dict) or not isinstance(_fr.get("any_old"), bool)
                or not isinstance(_fr.get("sources"), dict)
                or not isinstance(_fr["sources"].get("bugs"), dict)
                or not isinstance(_fr["sources"].get("melon"), dict)):
            raise ValueError("freshness result malformed: %r" % (_fr,))
        _cfc.OUT.write_text(__import__("json").dumps(_fr, ensure_ascii=False, indent=2), encoding="utf-8")
        lines.append("freshness any_old=%s bugs=%s melon=%s" % (
            _fr.get("any_old"),
            _fr["sources"]["bugs"].get("reason"),
            _fr["sources"]["melon"].get("reason")))
        # 261221-578: any_old 라도 '어제와 목록만 같다'는 경고면 실패로 끝내지 않는다.
        # 진짜로 날짜가 오래됐거나 자료가 없을 때만 실패로 남긴다.
        if _fr.get("any_old") is True:
            if _fresh_hard_fail(_fr):
                failures.append("freshness")
            else:
                lines.append("freshness warn: 목록만 어제와 같음 — 경고만 남김")
    except Exception as exc:
        lines.append("freshness fail: %s" % str(exc)[:120]); failures.append("freshness")
    # 261213 새 앨범 알림: 내 음악 가수들의 새 앨범을 확인해요. 실패해도 동기화는 끝내요.
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import music_new_album_check as _nac
        _nr = _nac.check()
        lines.append("new-albums checked=%s artists=%s new=%s" % (
            _nr.get("checked_at"), _nr.get("artists_checked"), _nr.get("count")))
        if not isinstance(_nr, dict) or _nr.get("ok") is not True:
            failures.append("new-albums")
    except Exception as exc:
        lines.append("new-albums fail: %s" % str(exc)[:120]); failures.append("new-albums")
    # 261219-YTALL: 유튜브 전체 확장 수집 (새 타이머 없이 이 일정에 얹음)
    try:
        import subprocess as _sp
        _r = _sp.run([sys.executable, "/home/fred9303/.hermes/scripts/music_catalog_expand.py", "12"],
                     capture_output=True, text=True, timeout=600)
        lines.append("ytall " + (_r.stdout or _r.stderr).strip()[:300])
        if _r.returncode != 0:
            failures.append("ytall")
    except Exception as exc:
        lines.append("ytall fail: %s" % str(exc)[:120]); failures.append("ytall")
    if failures:
        lines.append("뒷단계 실패: " + ",".join(failures))
    _write(lines)
    return 1 if failures else 0



def _write(lines):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass
    print("\n".join(lines))


USAGE = "사용법: music_chart_daily_sync.py  (인자 없음: 멜론 일간 차트 동기화 실행)"


if __name__ == "__main__":
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print(USAGE)
        sys.exit(0)
    if _args:
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    sys.exit(main())
