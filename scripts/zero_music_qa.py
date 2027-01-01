#!/usr/bin/env python3
import json, re, sys, time, urllib.request, glob, os
from datetime import date, timedelta
BASE = "http://127.0.0.1:8082"
DASH = os.path.expanduser("~/.hermes/services/runtime/dashboard")
checks = []
def add(name, ok, detail):
    checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:200]})
def get(path, timeout=10):
    t0 = time.time()
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        body = r.read()
        st = r.status
    return st, body, round((time.time() - t0) * 1000)
def _items(d):
    # 261220-230: 깨진 차트 항목만 빼고 정상 곡으로 검수
    items = d.get("items") if isinstance(d, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
def get_json(path):
    st, body, ms = get(path)
    return st, json.loads(body.decode("utf-8", "ignore")), ms
USAGE = "사용법: zero_music_qa.py [--json] [--apply]\n  인자 없이 실행하면 음악앱 검수를 돌립니다. --json: 결과를 JSON 으로 출력합니다.\n  --apply: 정기검사(zero_routines)가 붙여 보내는 인자 — 읽기 전용 검사라 결과는 같습니다.\n  -h/--help: 이 도움말만 보여주고 검수 없이 끝납니다."
def main():
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); return 0
    # 261220-84: zero_routines._run_zero_script 가 모든 자식에게 --apply 를 붙인다.
    # 이 검사는 읽기 전용이라 --apply 는 받아들이고 결과는 같다.
    known, unknown = [], []
    for a in args:
        (known if a in ("--json", "--apply") else unknown).append(a)
    if unknown:
        print(USAGE, file=sys.stderr); return 2
    today = date.today()
    yday = today - timedelta(days=1)
    charts = {}
    for src in ("melon", "bugs"):
        try:
            st, d, ms = get_json("/music-app/api/chart?src=%s&date=%s" % (src, today.strftime("%Y%m%d")))
            items = _items(d)
            charts[src] = items
            add("자료개수_" + src, st == 200 and len(items) >= 50, "%d곡 · %dms" % (len(items), ms))
            add("응답속도_" + src, ms < 2000, "%dms" % ms)
        except Exception as e:
            add("자료개수_" + src, False, e)
    movers = 0
    yday_fails = 0  # 261220-MD1855D: 어제 차트 실패를 숨기지 않는다
    for src, items in charts.items():
        try:
            _, d, _ = get_json("/music-app/api/chart?src=%s&date=%s" % (src, yday.strftime("%Y%m%d")))
            old = {(i.get("title"), i.get("artist")): i.get("rank") for i in _items(d)}
            for i in items:
                o = old.get((i.get("title"), i.get("artist")))
                # 261220-1800C: bool·NaN 순위는 숫자로 세지 않는다
                def _rank_ok(v):
                    return isinstance(v,(int,float)) and not isinstance(v,bool) and v == v and abs(v) != float("inf")
                if o is None or (_rank_ok(o) and _rank_ok(i.get("rank")) and o > i["rank"]):
                    movers += 1
        except Exception:
            yday_fails += 1
    add("차트상승폭_계산", movers > 0 and yday_fails == 0, "상승·신규 %d곡 · 어제조회실패 %d건" % (movers, yday_fails))
    dirty = 0
    total = 0
    for items in charts.values():
        for i in items:
            total += 1
            t = str(i.get("title", "")) + " " + str(i.get("artist", ""))
            # 261219-ZMQ1 검수 패턴: music_qa_wide BAD_TITLE_KEYWORDS와 동일 (1109·MPAT2)
            if re.search(r"official\s*(music\s*)?video|가수확인필요|수트댄스|suit\s*dance|performance|퍼포먼스|예매\s*관심|관심\s*속|케이팝\s*트렌드|kpop\s*trend|하이라이트|한도초과|직캠|fancam|티저|teaser|속보|화제|근황|실시간\s*검색|검색어\s*순위|모아보기|몰아보기|됐다며|비주얼\s*쇼크|관심도", t, re.I):
                dirty += 1
    add("제목태그_깔끔함", total > 0 and dirty == 0, "표본 %d곡 중 지저분 %d곡" % (total, dirty))
    bundle = ""
    bundle_read_fails = 0
    # 261220 muse_4: 옛 dist 자산까지 읽으면 지운 기능이 남아 있는 것처럼 오탐 — 라이브가 참조하는 자산만 읽는다
    _live = ""
    try:
        _live = open(os.path.join(DASH, "music.html"), encoding="utf-8", errors="ignore").read()
    except OSError:
        bundle_read_fails += 1
    bundle += _live
    # 261228: 라이브(music.html)가 실제로 참조하는 로컬 js/css 자산 전부를 읽는다.
    #   2026-12-27 app_builder 조립 전환 뒤 자산이 /static/shared/*.js|css 로 옮겨져,
    #   옛 mw-app-*/mw-style-* + music_src/template.html 만 읽던 방식은 통과 18·실패 10을 냈다.
    #   롤백: MUSIC_QA_LIVE_ASSETS_V1=0 → 옛 dist/template 수집만.
    _bundle_files = set()
    if os.environ.get("MUSIC_QA_LIVE_ASSETS_V1", "1").strip() != "0":
        for _u in sorted(set(re.findall(r"""(?:src|href)=["']([^"']+)["']""", _live))):
            if not _u.startswith("/") or _u.startswith("//"):
                continue
            _p = _u.split("#", 1)[0].split("?", 1)[0].lstrip("/")
            if not _p.endswith((".js", ".css")):
                continue
            _fp = os.path.join(DASH, _p)
            if os.path.isfile(_fp):
                _bundle_files.add(os.path.realpath(_fp))
            else:
                bundle_read_fails += 1
    if not _bundle_files:
        _assets = sorted(set(re.findall(r"mw-(?:app|style)-[A-Za-z0-9-]+\.(?:js|css)", _live)))
        for pat in [os.path.join("music_src/dist", a) for a in _assets] + ["music_src/template.html"]:
            for f in sorted(glob.glob(os.path.join(DASH, pat))):
                _bundle_files.add(os.path.realpath(f))
    for _f in sorted(_bundle_files):
        try:
            bundle += open(_f, encoding="utf-8", errors="ignore").read()
        except OSError:
            # 261220-1800C: 조립본 읽기 실패를 조용히 빼지 않는다
            bundle_read_fails += 1
    add("조립본_읽기", len(bundle) > 10000 and bundle_read_fails == 0, "%d자 · 자산 %d개 · 읽기실패 %d건" % (len(bundle), len(_bundle_files), bundle_read_fails))
    add("버튼_있음", bundle.count("data-act=") >= 20, "버튼 동작 %d곳" % bundle.count("data-act="))
    add("급상승버튼_있음", "ex-play-trending" in bundle, "전체 듣기 버튼")
    add("영상탭_있음", "영상" in bundle, "영상 문구")
    vert = len(re.findall(r"writing-mode\s*:\s*vertical", bundle))
    add("세로표기_없음", vert == 0, "세로쓰기 %d곳" % vert)
    # 261221: 문구가 "관리자 모드에서만 보임"으로 숨기는 코드 안에 들어 있으면 화면에 안 보이므로 통과.
    # (regex 로 감싸 display:none 처리하는 줄은 사용자에게 노출되지 않는다)
    _vis_nas = 0
    for _ln in bundle.splitlines():
        if "NAS에 있는 곡" in _ln or "오프라인 보관 곡" in _ln:
            if "관리자 모드에서만" in _ln or "display = 'none'" in _ln or 'display = "none"' in _ln:
                continue
            _vis_nas += 1
    add("NAS표시_없음", _vis_nas == 0, "NAS·오프라인 구역 노출 %d곳" % _vis_nas)
    # 261220-MD1855D: 문구만이 아니라 내부 경로·IP 자체가 조립본에 새면 실패
    _leaks = len(re.findall(r"/mnt/|/home/[A-Za-z0-9_.-]+/|nas_10tb|\b(?!127\.0\.0\.1\b)(?!0\.0\.0\.0\b)(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b|tail[0-9a-f]+\.ts\.net", bundle))  # 127.0.0.1 자기기기 주석은 제외
    add("내부경로IP_없음", _leaks == 0, "경로·IP 흔적 %d곳" % _leaks)
    wide = [int(x) for x in re.findall(r"(?:^|[;{])\s*(?:min-)?width\s*:\s*(\d{3,})px", bundle)]
    over = [w for w in wide if w > 430]
    add("정렬_가로넘침위험", len(over) <= 5, "430px 넘는 고정 너비 %d곳" % len(over))
    small = [int(x) for x in re.findall(r"font-size\s*:\s*(\d+)px", bundle) if int(x) < 11]
    add("글자_너무작음", len(small) <= 10, "11px 미만 글자 %d곳" % len(small))

    # 261220 muse_4: 지우님 지적 사항 검수 패턴 (재생바·영상가사·가사정렬·다음곡가수·정주행·차트사진·재생실패·대시보드스크롤)
    add("재생바_부드러움", 'step="0.01"' in bundle and "Math.round(pct)" not in bundle, "소수점 재생바·반올림 튐 없음")
    add("영상가사버튼_없음", "가사 끄기" not in bundle and "가사 켜기" not in bundle and "mw-vid-lyr" not in bundle, "영상 위 가사 끄기/켜기 잔여 없음")
    add("가사_가운데정렬", bool(re.search(r"\.f-lyr[^}]*text-align\s*:\s*center", bundle)), "가사 가운데 정렬 규칙")
    add("이전다음곡_가수표시", bool(re.search(r"\.pn-artist\{display:block", bundle)), "이전·다음 곡 가수 표시 규칙")
    add("정주행_중복제거", "seenTitle" in bundle, "정주행 같은 무대 중복 제거")
    add("정주행_스크롤", "overscroll-behavior:contain" in bundle and "scrollbar-width:none" in bundle, "정주행 시트 스크롤·스크롤바 숨김")
    _img_ok = _dup = 0; _tot = 0
    for items in charts.values():
        _seen = set()
        for i in items:
            _tot += 1
            if i.get("img"): _img_ok += 1
            _k = (i.get("title"), i.get("artist"))
            if _k in _seen: _dup += 1
            _seen.add(_k)
    add("차트_앨범사진", _tot > 0 and _img_ok == _tot, "앨범사진 %d/%d곡" % (_img_ok, _tot))
    add("차트_중복곡없음", _tot > 0 and _dup == 0, "중복 %d곡" % _dup)
    try:
        _yt = open(os.path.join(DASH, "study_audio/youtube.py"), encoding="utf-8", errors="ignore").read()
    except OSError:
        _yt = ""
    add("재생실패_변수방어", "info = {}" in _yt, "다운로드 마무리 info 변수 초기화")
    try:
        _idx = open(os.path.join(DASH, "index.html"), encoding="utf-8", errors="ignore").read()
        _boot = open(os.path.join(DASH, "static/js/boot-pwa-theme.js"), encoding="utf-8", errors="ignore").read()
    except OSError:
        _idx = _boot = ""
    # 261228: index.html 슬림화(_slim_externalize)로 세로 스크롤 규칙이 외부 CSS(index-app-11.css)로 옮겨졌다
    #   → index.html 이 실제로 참조하는 로컬 css/js 자산까지 본다(롤백: MUSIC_QA_LIVE_ASSETS_V1=0).
    _idx_bundle = _idx
    if os.environ.get("MUSIC_QA_LIVE_ASSETS_V1", "1").strip() != "0":
        for _u in sorted(set(re.findall(r"""(?:src|href)=["']([^"']+)["']""", _idx))):
            if _u.startswith("/") and not _u.startswith("//"):
                _p = _u.split("#", 1)[0].split("?", 1)[0].lstrip("/")
                if _p.endswith((".js", ".css")):
                    try:
                        _idx_bundle += open(os.path.join(DASH, _p), encoding="utf-8", errors="ignore").read()
                    except OSError:
                        pass
    add("대시보드_스크롤", "overflow-y:scroll" in _idx_bundle and "disableVerticalSwipes" in _boot, "메인 대시보드 세로 스크롤 규칙")
    # 261221 muse_4: 토글 알약 얇게 (터치 44px 일괄 규칙이 토글을 원형으로 키운 사용자 지적 재발 방지)
    _tg = re.search(r"button\.set-toggle\{width:(\d+)px!important;height:(\d+)px!important;min-height:(\d+)px!important", bundle)
    add("토글_알약얇게", bool(_tg) and int(_tg.group(2)) <= 28 and int(_tg.group(3)) <= 28 and int(_tg.group(1)) > int(_tg.group(2)), "토글 %s" % ((_tg.group(1) + "x" + _tg.group(2)) if _tg else "규칙 없음"))
    # 261222 muse_4: 앨범 깨짐(초록 플레이스홀더) 재발 방지.
    # 놓친 이유: 차트_앨범사진은 img 칸 존재만 봤고, 유튜브 곡·공개 프록시 403은 안 봤다.
    # 공개 프록시로 표본을 실제 받아 보고, 실패하면 직접 주소 폴백까지 성공해야 통과.
    _ph_tot = _ph_bad = _ph_proxy_fail = 0
    try:
        import urllib.parse as _up
        _, _ld, _ = get_json("/music-app/api/audio/list")
        _sample = []
        for _t in (_ld.get("youtube") or []):
            _v = _t.get("video_id") or _t.get("videoId")
            if _v: _sample.append("https://i.ytimg.com/vi/%s/mqdefault.jpg" % _v)
            if len(_sample) >= 12: break
        for _u in _sample:
            _ph_tot += 1
            _ok = False
            for _url in ("https://musewave-music.pages.dev/music-app/api/cover?u=" + _up.quote(_u, safe=""), _u):
                try:
                    _req = urllib.request.Request(_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(_req, timeout=6) as _r:
                        _ct = _r.headers.get("content-type") or ""
                        _body = _r.read(64)
                    if _r.status == 200 and _ct.startswith("image/") and len(_body) > 10:
                        _ok = True; break
                    if "pages.dev" in _url: _ph_proxy_fail += 1
                except Exception:
                    if "pages.dev" in _url: _ph_proxy_fail += 1
            if not _ok: _ph_bad += 1
    except Exception as _e:
        _ph_tot = 0
    _ph_ratio = (_ph_bad / _ph_tot) if _ph_tot else 1
    add("앨범깨짐_플레이스홀더비율", _ph_tot >= 8 and _ph_ratio <= 0.1 and "앨범깨짐" in bundle,
        "표본 %d곡 중 플레이스홀더 %d곡(%.0f%%) · 공개프록시실패 %d · 직접폴백 %s" % (_ph_tot, _ph_bad, _ph_ratio * 100, _ph_proxy_fail, "있음" if "앨범깨짐" in bundle else "없음"))
    # 261222 재생화면 플레이스홀더 재발 방지: maxres 없는 옛 영상(거미 그대라서)은
    # 유튜브가 404+회색 120x90 플레이스홀더를 줘 error가 안 뜬다. load 크기 감지 폴백이
    # 번들에 있고, 실제 maxres가 플레이스홀더이며 mq 폴백이 진짜 그림인지 실측한다.
    def _jpeg_dims(b):
        i = 2
        while i < len(b) - 9:
            if b[i] != 0xFF:
                i += 1; continue
            m = b[i+1]
            if m in (0xC0, 0xC1, 0xC2):
                import struct as _st
                h, w = _st.unpack(">HH", b[i+5:i+9]); return w, h
            if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
                i += 2; continue
            import struct as _st
            i += 2 + _st.unpack(">H", b[i+2:i+4])[0]
        return 0, 0
    _ph2 = {}
    for _name in ("maxresdefault", "mqdefault"):
        try:
            _req = urllib.request.Request("https://i.ytimg.com/vi/JDUBMM9nskM/%s.jpg" % _name, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(_req, timeout=6) as _r:
                _ph2[_name] = (_r.status, _jpeg_dims(_r.read()))
        except urllib.error.HTTPError as _e:
            _ph2[_name] = (_e.code, _jpeg_dims(_e.read()))
        except Exception as _e:
            _ph2[_name] = (0, (0, 0))
    _mx = _ph2.get("maxresdefault", (0, (0, 0))); _mq = _ph2.get("mqdefault", (0, (0, 0)))
    add("재생화면_플레이스홀더감지", "재생화면플레이스홀더" in bundle and _mx[1] == (120, 90) and _mq[0] == 200 and _mq[1][0] > 120,
        "maxres %s %s · mq폴백 %s %s · 크기감지 %s" % (_mx[0], _mx[1], _mq[0], _mq[1], "있음" if "재생화면플레이스홀더" in bundle else "없음"))
    # 270101-APPQA1: CSS 겹침 역엔트로피 가드 — !important 총량이 기준선(6397)을 넘으면 실패.
    # 새 층을 얹어 덮지 말고 겹친 층을 걷어내 하나로 합칠 것. 기준선은 통합으로 줄 때만 내린다.
    try:
        _root = os.environ.get("MUSIC_QA_CSS_ROOT") or DASH
        _html = open(os.path.join(_root, "music.html"), encoding="utf-8").read()
        _css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", _html, flags=re.S | re.I))
        for _href in re.findall(r'href="(/[^"]+\.css)(?:\?[^"]*)?"', _html):
            for _cand in (_root + _href, _root + "/static" + _href, _root + _href.replace("/shared/", "/static/shared/", 1)):
                if os.path.isfile(_cand):
                    _css += "\n" + open(_cand, encoding="utf-8", errors="ignore").read()
                    break
        _imp = re.sub(r"/\*.*?\*/", "", _css, flags=re.S).count("!important")
        add("CSS_important_증가차단", _imp <= 6397, "!important %d개 · 기준선 6397개 이하" % _imp)
    except Exception as _e:
        add("CSS_important_증가차단", False, str(_e)[:120])
    ok = sum(1 for c in checks if c["ok"])
    out = {"ok": ok == len(checks), "pass": ok, "fail": len(checks) - ok, "checks": checks}
    if "--json" in sys.argv:
        print(json.dumps(out, ensure_ascii=False))
    else:
        for c in checks:
            print(("통과 " if c["ok"] else "실패 ") + c["name"] + " · " + c["detail"])
        print("결과: 통과 %d · 실패 %d" % (ok, len(checks) - ok))
    return 0 if out["ok"] else 1
if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_music_qa', 1, True)
    sys.exit(main())
