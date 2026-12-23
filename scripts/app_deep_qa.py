#!/usr/bin/env python3
"""무토큰 Playwright 실사 검수기: 화면 내 버튼 전수 클릭 + 뮤직앱 1,826곡 가사·싱크·영상·제목·음원 전수 스캔 + 3일 PASS 캐시

261217-GB09 로 여정 검수(journey) 모드를 이 파일에 합쳤다.
  - 화면을 '누르는 순서'로 검사한다: 음악앱 검색→재생→가사, 대시보드 홈 오늘, 교번앱 오늘.
  - 새 스크립트·새 서비스를 만들지 않고 이 파일 하나에서 `--journey all` 로 세 여정을 돈다.
  - 오류 수집기·PIN 잠금 판정·합격 영수증은 위쪽 실사 검수와 같은 것을 쓴다(절차 중복 없음).
  - 비밀값은 화면에 채워진 채로 찍지 않는다(_safe_shot). 여정은 인증 없는 읽기 경로만 쓴다.
"""
import sys, json, re, os, time, urllib.request, urllib.error, hashlib
from pathlib import Path

CACHE_PATH = Path("/home/fred9303/.hermes/state/deep_qa_pass_cache.json")
# 261217-104 (agent-browser 방식 흡수): 검수 합격 영수증 + 페이지 스냅샷.
#  - 스냅샷: aria 스냅샷(역할·이름 트리)을 글로 떠서 사람 눈확인 전에 구조를 읽는다.
#  - 영수증: 합격한 검수만 qa_receipts/<프리셋>.json 에 남긴다. release.py promote 가 이걸 본다.
RECEIPT_DIR = Path("/home/fred9303/.hermes/state/qa_receipts")
SNAP_DIR = Path("/home/fred9303/.hermes/state/qa_snapshots")


def write_receipt(preset, route, status, ts_epoch, buttons=0, snap_md5="", snap_path=""):
    try:
        RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        rec = {"preset": preset, "route": route, "status": status, "ts": ts_epoch,
               "ts_str": time.strftime("%Y-%m-%d %H:%M", time.localtime(ts_epoch)),
               "buttons_tested": buttons, "snapshot_md5": snap_md5, "snapshot": snap_path}
        (RECEIPT_DIR / (str(preset) + ".json")).write_text(
            json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass

DASH_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")
TTL_SEC = 3 * 24 * 3600

# 앱 검수 프리셋 (261215-86): 이름으로 부르면 주소·가로스크롤 기준이 정해진다.
# invest 는 별도 주소가 없어 대시보드 홈(/)의 투자 탭을 기준으로 본다(2026-12-15 실측 /invest 404).
PRESETS = {
    "music": {"route": "/music-app", "label": "음악앱", "overflow_max_px": 0},
    "study": {"route": "/study-app", "label": "공부방", "overflow_max_px": 0},
    "collab": {"route": "/collab", "label": "협업관제", "overflow_max_px": 0},
    "shift": {"route": "/shift-app", "label": "교번앱", "overflow_max_px": 0},
    "invest": {"route": "/", "label": "투자(대시보드 홈 탭)", "overflow_max_px": 0},
    # qa-miss-20261218121011: 업무앱은 프리셋이 없어 검사 대상에서 통째로 빠져 있었고,
    # 주소를 통째로 넘기면 404 쪽을 검사해 가짜 놓친버그를 찍었다.
    "work-app": {"route": "/work-app/index.html", "label": "업무앱", "overflow_max_px": 0},
}

# 261218 qa-miss-20261217234901/235043: 음악앱 탭 6개를 차례로 눌러 탭마다 오류를 센다.
# 홈 한 화면만 보고 끝내면 다른 탭에서 나는 스크립트 오류·4xx 를 놓친다.
MUSIC_TABS = [
    ("home", "홈"), ("explore", "탐색"), ("chart", "차트"),
    ("video", "영상"), ("ai", "인공지능"), ("mymusic", "내 음악"),
]

# 261218 qa-miss-20261218002039: invest 프리셋은 대시보드 홈의 첫 화면만 보고 PASS 로
# 통과시켰다. 투자 화면은 탭을 눌러야 열리므로 두 탭을 차례로 눌러 오류를 센다.
INVEST_TABS = [
    ("tab-charts", "차트·타점"),
    ("tab-investment", "투자연구소"),
]

# qa-miss-20261221154407: 화면이 안 부르는 종목의 차트 API 도 살아 있어야 한다.
# (검수 때 이 세 주소가 무응답이었는데 화면이 안 불러서 '놓친 버그'로 남았다)
INVEST_CHART_BASELINE = [
    "/api/charts/daily-series?ticker=BTC-USD&timeframe=1d",
    "/api/charts/artifacts?ticker=BTC-USD",
    "/api/charts/history?ticker=BTC-USD",
]

# qa-miss-20261218121011: 업무앱(#tabbar) 탭 8개. 탭을 눌러야 그려지는 화면이라
# 홈 한 장만 보면 탭 안의 스크립트 오류·4xx 를 놓친다.
WORKAPP_TABS = [
    ("home", "홈"), ("days", "일차별"), ("system", "원리·구조"), ("fault", "고장 찾기"),
    ("gloss", "용어 사전"), ("emg", "비상 대응"), ("library", "자료실"), ("interview", "면접"),
]
# qa-miss-20261220201546: 교번앱은 탭 훑기가 없어 홈 한 장만 보고 통과시켰다.
# 탭(홈·달력·2호선·식사·집계·더보기)을 눌러야 그려지는 화면의 스크립트 오류를 놓친다.
SHIFT_TABS = [
    ("home", "홈"), ("cal", "달력"), ("line2", "2호선"),
    ("meal", "식사"), ("stat", "집계"), ("set", "더보기"),  # 261222-SWIPE1: 더보기 첫 화면이 설정(set)으로 바뀜
]
# 이름으로 부를 때의 다른 표기(업무앱/workapp/work_app).
WORKAPP_ALIASES = {"work", "workapp", "work_app", "업무앱"}
# qa-miss-20261220183138: 협업관제는 탭(홈·생활앱·작업·소통·에이전트·시스템)을 눌러야
# 그려지는데 탭 훑기가 없어 시스템(설정) 탭 클릭 실패를 놓쳤다.
COLLAB_TABS = [
    ("home", "홈"), ("life", "생활앱"), ("tasks", "작업"),
    ("comm", "소통"), ("agents", "에이전트"), ("system", "시스템"),
]

# qa-miss-20261220214106: 공부앱은 과목 탭(#subjectTabs)을 눌러야 법령·면접 화면이
# 그려지는데 탭 훑기가 없어 '버튼 클릭 실패(법령, 면접)'을 검수가 통과시켰다.
STUDY_TABS = [
    ("law", "법령"), ("interview", "면접"),
]

QA_MISS_LOG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/qa_miss_log.jsonl")
PAIN_PATTERNS_PATH = Path("/home/fred9303/.hermes/scripts/pain_patterns.json")
QA_PATTERN_GATE_V1 = str(os.environ.get("QA_PATTERN_GATE_V1", "1")).strip().lower() not in ("0", "false", "no", "off")
AUTO_PATTERNS_V1 = str(os.environ.get("AUTO_PATTERNS_V1", "1")).strip().lower() not in ("0", "false", "no", "off")
# 261219-MQA2: 사용자 캡처로 발견된 유형 — 같은 제목·문구가 다시 새지 않게 키워드로 막는다.
QA_KEYWORD_PATTERNS = ["빈 본문", "빈 화면", "탭 아이콘 안 보임", "밝은 화면에 검정 탭바",
                       "어두운 화면에 흰 탭바", "본문이 비", "탭바 검정", "홈 안 보임",
                       "그림 안 나옴", "도식 안 보임", "도식 모음에만", "단원에 그림 없음", "뒤로 버튼 가림", "선택탭 구별 안 됨", "하단탭 선택 안 보임"]
if QA_PATTERN_GATE_V1 and PAIN_PATTERNS_PATH.exists():
    try:
        _pp = json.loads(PAIN_PATTERNS_PATH.read_text(encoding="utf-8"))
        for _pat in _pp.get("patterns", []):
            if _pat.get("promoted"):
                for _kw in _pat.get("keywords", []):
                    if _kw and _kw not in QA_KEYWORD_PATTERNS:
                        QA_KEYWORD_PATTERNS.append(_kw)
    except Exception:
        pass
QUEUE_WAIT = Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")


def _normalize_route(raw):
    """주소를 통째로 줘도 경로만 남긴다.

    qa-miss-20261218121011: 'http://127.0.0.1:8082/work-app/index.html' 처럼 주소를 넘기면
    앞에 '/'가 붙어 '/http://127.0.0.1:8082/work-app/index.html' 가 되고, 실제로는
    'http://127.0.0.1:8082/http://...' 를 열어 404 화면을 검사했다(가짜 놓친버그).
    앞에 슬래시가 붙은 형태까지 함께 받는다.
    """
    s = str(raw or "").strip()
    m = re.match(r"^/*([A-Za-z][A-Za-z0-9+.\-]*://[^/]*)(/.*)?$", s)
    if m:
        s = m.group(2) or "/"
    elif s.startswith("//"):
        s = re.sub(r"^//[^/]*", "", s) or "/"
    if not s.startswith("/"):
        s = "/" + s
    s = re.sub(r"/{2,}", "/", s)
    return s or "/"


def resolve_preset(name_or_route):
    """프리셋 이름이면 (이름, 설정), 주소면 (None, 기본 설정)을 돌려준다.

    이름(music)·경로(/work-app/index.html)·주소(http://127.0.0.1:8082/work-app/index.html)
    셋 다 같은 프리셋으로 모인다.
    """
    raw = str(name_or_route or "music").strip()
    route = _normalize_route(raw)
    key = route.strip("/").lower()
    if route != "/" and key in PRESETS:
        return key, PRESETS[key]
    if key in WORKAPP_ALIASES:
        return "work-app", PRESETS["work-app"]
    if route != "/":
        for _n, _c in PRESETS.items():
            if _normalize_route(_c["route"]).lower() == route.lower():
                return _n, _c
    return None, {"route": route, "label": route, "overflow_max_px": 0}


def _miss_categories(description):
    """놓친 버그 설명에서 괄호 속 세부(탭 이름·주소 등)를 빼고 종류만 묶음으로 돌려준다.

    qa-miss-20261218161109: 같은 오류라도 탭 이름이 붙느냐에 따라 설명이 달라져
    같은 오류로 로그·티켓이 거듭 생겼다. 종류가 앞선 기록에 다 들어 있으면 같은 오류로 본다.
    """
    out = set()
    # ' · ' 로 이어진 항목 단위로 나눈다. 괄호 안의 '차트·타점' 처럼 붙은 가운뎃점은 자르지 않는다.
    for p in re.split(r"\s+·\s+", str(description or "")):
        p = re.sub(r"\([^)]*\)", "", p).strip()
        if p:
            out.add(p)
    return out


def log_qa_miss(preset, description, make_ticket=True):
    """검수 통과 뒤 발견된 버그를 qa_miss_log에 남기고, 프리셋 체크 추가 소형 티켓을 자동 발행한다.

    같은 종류의 놓친 버그가 이미 기록됐거나, 같은 프리셋의 체크 추가 티켓이 대기/진행중/보류에
    있으면 새로 만들지 않는다(중복 방지 — 261218 qa-miss-20261218161109).
    """
    name, cfg = resolve_preset(preset)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    entry = {"ts": ts, "preset": name or cfg["route"], "route": cfg["route"],
             "description": str(description)[:300]}
    QA_MISS_LOG.parent.mkdir(parents=True, exist_ok=True)
    # 같은 프리셋에서 같은 종류의 설명이 이미 기록됐으면 로그를 또 늘리지 않는다(261215-86).
    _dup = False
    try:
        if QA_MISS_LOG.exists():
            _tail = QA_MISS_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-80:]
            for _ln in reversed(_tail):
                try:
                    _e = json.loads(_ln)
                except Exception:
                    continue
                if _e.get("preset") != entry["preset"]:
                    continue
                _old = _e.get("description") or ""
                if _old == entry["description"]:
                    _dup = True
                    break
                _a, _b = _miss_categories(_old), _miss_categories(entry["description"])
                if _a and _a <= _b:
                    _dup = True
                    break
    except OSError:
        _dup = False
    if not _dup:
        with QA_MISS_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    ticket_path = None
    if make_ticket and not _dup:
        title = f"QA 놓친 버그 프리셋 체크 추가 ({entry['preset']}): {str(description)[:40]}"
        slug = re.sub(r"[^0-9A-Za-z가-힣]+", "_", title).strip("_")[:80]
        # 대기만 보면, 원래 티켓이 진행중일 때 같은 프리셋 체크 추가 티켓이 또 생긴다(17:46 중복의 원인).
        _pslug = re.sub(r"[^0-9A-Za-z가-힣]+", "_", str(entry["preset"]))
        existing = []
        _qroot = QUEUE_WAIT.parent
        for _sub in ("대기", "진행중", "보류"):
            _d = _qroot / _sub
            if _d.exists():
                existing += list(_d.rglob(f"*QA_놓친_버그_프리셋_체크_추가_{_pslug}_*.md"))
        if QUEUE_WAIT.exists():
            existing += list(QUEUE_WAIT.glob(f"*{slug[:40]}*"))
        if not existing:
            try:
                from ticket_dedup_merge import gate_or_append
                _g = gate_or_append(title, files="app_deep_qa.py", body_line=f"[{entry['preset']}] {description}", cluster_key=f"qa-miss:{entry['preset']}")
            except Exception:
                _g = {"merged": False}
            if _g.get("merged"):
                return {"logged": str(QA_MISS_LOG), "ticket": None, "merged": _g, "entry": entry}
            tid = "qa-miss-" + time.strftime("%Y%m%d%H%M%S")
            ticket_path = QUEUE_WAIT / f"auto_{tid}_{slug}.md"
            ticket_path.write_text(
                "---\n"
                f'id: "{tid}"\nowner: "any"\npriority: 3\nstatus: "대기"\n'
                'size: "작음"\nest: "15분"\n'
                f'created: "{ts}"\ntitle: "{title}"\n'
                'source: "app_deep_qa qa_miss_log 자동 발행 (261215-86)"\n'
                'files: "app_deep_qa.py"\n---\n\n'
                f"검수 통과 뒤 발견된 버그: {description}\n\n"
                f"할 일: app_deep_qa.py {entry['preset']} 프리셋에 이 버그를 잡는 체크를 추가하고, "
                "전후 실행 결과(overflow_px·오류 수)를 증거로 남긴다.\n"
                f"기록 자리: qa_miss_log.jsonl {ts}\n",
                encoding="utf-8")
    return {"logged": str(QA_MISS_LOG), "ticket": str(ticket_path) if ticket_path else None,
            "entry": entry}

def _attach_error_listeners(page, console_errs, page_errs, http_fails, thumb_404s=None, net_fails=None):
    """화면 오류 수집기 — 실사 검수와 여정 검수가 같은 규칙을 쓰도록 한 곳에 둔다(261217-GB09).

    유튜브 썸네일 규격 404 는 music.html 이 onerror 로 다음 규격에 폴백하는 정상 동작이라
    화면 오류로 세지 않고 thumb_404s 에만 남긴다.
    """
    thumb_404s = thumb_404s if thumb_404s is not None else []

    def _on_console(m):
        if m.type != "error":
            return
        try:
            _u = (m.location or {}).get("url", "") or ""
        except Exception:
            _u = ""
        if _is_yt_thumb_404(m.text, _u):
            thumb_404s.append(_u[:120])
            return
        # 261218 qa-miss-20261218072326: 대시보드 재시작·순간 끊김 중의
        # "Failed to load resource: net::ERR_*" 는 화면 스크립트 오류가 아니다.
        # 여기 담아 두고, 나중에 그 주소를 한 번 더 불러 200 이면 일시 끊김으로 뺀다.
        if net_fails is not None and "Failed to load resource: net::ERR_" in (m.text or ""):
            if _u:
                net_fails.append(_u)
            return
        console_errs.append(m.text[:140] + (" @ " + _u.split("/")[-1][:60] if _u else ""))

    def _on_response(r):
        if r.status < 400:
            return
        if _is_yt_thumb_404("", r.url):
            thumb_404s.append(f"{r.status} {r.url.split('/')[-1][:40]}")
            return
        http_fails.append(f"{r.status} {r.url.split('8082')[-1][:60]}")

    def _on_request_failed(req):
        # qa-miss-20261218130905: 응답 자체가 오지 못한 요청(requestfailed)은
        # response 수집기에 걸리지 않아 화면 오류로 안 셌다. 썸네일 폴백은 빼고,
        # 순간 끊김 재확인 흐름(net_fails)이 있으면 그쪽으로 보내 다시 불러 본 뒤
        # 판정하고, 없으면 요청 실패로 바로 센다.
        try:
            _u = req.url or ""
        except Exception:
            _u = ""
        if _is_yt_thumb_404("", _u):
            thumb_404s.append("FAILED " + _u.split("/")[-1][:40])
            return
        if net_fails is not None and _u:
            net_fails.append(_u)
            return
        try:
            _f = req.failure
            _f = _f.get("errorText", "") if isinstance(_f, dict) else str(_f or "")
        except Exception:
            _f = ""
        http_fails.append(("FAILED " + _f[:40] + " " + _u.split("8082")[-1][:60]).strip())

    page.on("console", _on_console)
    page.on("pageerror", lambda e: page_errs.append(str(e)[:140]))
    page.on("response", _on_response)
    page.on("requestfailed", _on_request_failed)
    return thumb_404s


def _pin_locked(page):
    """PIN 잠금 화면인지 본다(261217-136). 잠금이면 클릭 0건을 PASS 로 오판하지 않는다."""
    try:
        return bool(page.evaluate(
            """() => Boolean(document.querySelector('input[type="password"][name="pin"], form[action*="/login"] input[type="password"]'))
               || /잠금/.test(document.title || '')"""
        ))
    except Exception:
        return False


def _latest_code_mtime(route):
    latest = 0.0
    key = route.strip("/").split("-")[0]
    for p in DASH_DIR.rglob("*"):
        if p.suffix in (".py", ".js", ".html", ".css") and "backups" not in p.parts:  # 261219-MQA2 CSS 포함
            if not key or key in p.name.lower() or key in str(p).lower() or "server" in p.name.lower():
                try:
                    latest = max(latest, p.stat().st_mtime)
                except Exception:
                    pass
    return latest

def _video_expected(s):
    """이 곡에 유튜브 영상(video_id)이 있어야 하는지.

    2026-12-19 qa-miss-20261219090841: 시놀로지에 직접 올린 로컬 파일(scope=l)은
    유튜브 영상이 없는 게 정상인데 no_video_count 로 세어 music 프리셋이 늘 ISSUES_FOUND 였다.
    """
    scope = str(s.get("scope") or "").strip().lower()
    origin = str(s.get("origin") or "")
    if scope == "l":
        return False
    if "시놀로지" in origin:
        return False
    return True


def _check_music_quality():
    try:
        d = json.loads(urllib.request.urlopen("http://127.0.0.1:8082/music-app/api/audio/list", timeout=10).read())
    except Exception as e:
        return {"api_error": str(e)}

    lyr_cache_path = Path("/mnt/nas_10tb/music/cache/lyrics_cache.json")
    lyr_cache = {}
    if lyr_cache_path.exists():
        try:
            lyr_cache = json.loads(lyr_cache_path.read_text(encoding="utf-8"))
        except Exception:
            lyr_cache = {}
    # lyrics_cache.json 은 list[{artist,title,data}] 형식이다(2026-12-14 확인).
    # dict/list 둘 다 받아 "아티스트 - 제목" 키로 정규화한다.
    lyr_norm = {}
    if isinstance(lyr_cache, dict):
        lyr_norm = {str(k).lower(): v for k, v in lyr_cache.items()}
        for k, v in lyr_cache.items():
            if isinstance(v, dict) and v.get("artist") and v.get("title"):
                lyr_norm.setdefault(f"{str(v['artist']).strip().lower()} - {str(v['title']).strip().lower()}", v)
    elif isinstance(lyr_cache, list):
        for e in lyr_cache:
            if not isinstance(e, dict):
                continue
            a = str(e.get("artist") or "").strip().lower()
            t = str(e.get("title") or "").strip().lower()
            if a and t:
                lyr_norm[f"{a} - {t}"] = e.get("data") if e.get("data") is not None else e

    tracks = d.get("tracks") or []
    songs = [t for t in tracks if t.get("scope") not in ("b",) and t.get("origin") != "기본"]
    no_video, bad_audio, bad_meta, no_lyrics, bad_sync = [], [], [], [], []
    local_no_video = []  # 로컬(시놀로지) 파일이라 영상이 없는 게 정상인 곡
    unsynced = []  # 가사는 있는데 싱크 데이터가 아예 없는 곡 (깨진 게 아니라 '싱크 없음')

    for s in songs:
        title = str(s.get("title") or "").strip()
        artist = str(s.get("artist") or "").strip()
        label = f"{artist} - {title}"[:45]
        if not title or not artist or any(k in artist for k in ("미상", "Unknown", "unknown", "Various")) or "http" in title.lower():
            bad_meta.append(label)
        if not s.get("video_id"):
            # 로컬 파일은 영상이 없는 게 정상 — 검수 실패로 세지 않는다(2026-12-19 qa-miss-20261219090841).
            if _video_expected(s):
                no_video.append(label)
            else:
                local_no_video.append(label)
        if not s.get("size") or (s.get("duration") is not None and float(s.get("duration") or 0) <= 1):
            bad_audio.append(label)

        entry = None
        for cand in (f"{artist} - {title}".lower(), s.get("id"), s.get("video_id"), f"{artist} - {title}", f"{title} {artist}", title):
            if cand and str(cand).lower() in lyr_norm:
                entry = lyr_norm[str(cand).lower()]
                break
        if not entry:
            no_lyrics.append(label)
        else:
            # 싱크 데이터가 비어 있으면 '싱크 없음'이지 '깨짐'이 아니다(2026-12-15 오탐 수정).
            _syn = entry.get("synced") if isinstance(entry, dict) else None
            if isinstance(_syn, list) and not _syn:
                unsynced.append(label)
                continue
            txt = json.dumps(entry, ensure_ascii=False) if isinstance(entry, dict) else str(entry)
            # synced 는 [[3.27, "가사"], ...] 형식(초.소수)이다. "1:23" 콜론 표기만 보면
            # 정상 싱크도 전부 '깨짐'으로 잡힌다(2026-12-14 실측 16건 오탐).
            if not re.search(r'"?(?:time|t|ms|start)"?\s*:|\[\d{1,2}:\d{2}|\[\s*\d+(?:\.\d+)?\s*,', txt):
                bad_sync.append(label)

    return {
        "total_songs": len(songs),
        "lyrics_cache_entries": len(lyr_norm),
        "bad_audio_count": len(bad_audio),
        "no_video_count": len(no_video),
        "local_no_video_count": len(local_no_video),
        "bad_meta_count": len(bad_meta),
        "no_lyrics_count": len(no_lyrics),
        "bad_sync_count": len(bad_sync),
        "unsynced_count": len(unsynced),
        "samples": {
            "bad_meta": bad_meta[:5],
            "no_lyrics": no_lyrics[:5],
            "bad_sync": bad_sync[:5],
            "local_no_video": local_no_video[:5],
        },
    }

def _is_yt_thumb_404(text, url=""):
    """유튜브 썸네일 규격(mqdefault 등) 404 는 화면이 onerror 로 다음 규격에 폴백하는 정상 동작이다.
    화면 오류로 세지 않고 thumb_404_ignored 에만 남긴다(261218 qa-miss-20261218001826)."""
    u = str(url or "")
    if "i.ytimg.com" in u:
        return True
    return False


# qa-miss-20261218193318: 음악 탭 훑기가 탭을 누르고 600ms 만 세고 넘어가서,
# 그 창 밖에서 늦게 도착한 응답(차트·영상 목록 API)의 오류를 놓쳤다.
# invest 탭과 같은 방식으로 '요청이 잦아들 때까지' 기다리고, 화면이 실제로 부른
# 읽기 전용 API 를 직접 한 번 더 불러 4xx/5xx·무응답도 잡는다.
MUSIC_API_RECHECK = (
    "/api/chart", "/api/audio/videos", "/api/audio/stage-videos",
    "/api/audio/list", "/api/audio/new-albums", "/api/audio/warmup-chart",
    "/api/chart/freshness", "/api/music/history", "/api/admin/status",
)
# 부작용이 있는 주소는 다시 부르지 않는다(yt-save 는 저장, yt-search 는 외부 호출).
MUSIC_API_SKIP = ("yt-save", "yt-search")


def _music_net_tracker(page):
    """음악 탭을 누르는 동안 나간 요청·끝난 요청을 주소별로 세어 '잦아들 때'를 잰다."""
    from collections import Counter
    started, done = Counter(), Counter()
    last = [time.time()]
    api_urls = []

    def _keep(u):
        if u in api_urls:
            return
        if any(s in u for s in MUSIC_API_SKIP):
            return
        if any(p in u for p in MUSIC_API_RECHECK):
            api_urls.append(u)

    def _on_req(req):
        try:
            started[req.url] += 1
            if getattr(req, "method", "GET") == "GET":
                _keep(req.url)
            if "/api/" in req.url:
                last[0] = time.time()
        except Exception:
            pass

    def _on_end(req):
        try:
            done[req.url] += 1
            if "/api/" in req.url:
                last[0] = time.time()
        except Exception:
            pass

    page.on("request", _on_req)
    page.on("requestfinished", _on_end)
    page.on("requestfailed", _on_end)

    def snapshot():
        return Counter(started), Counter(done)

    def pending(s0, d0):
        # 261219-POPUP1: 썸네일·음원 미리받기 같은 오래 사는 요청까지 세면 pending이
        # 0이 안 돼 탭마다 상한까지 기다린다. 오류를 잡으려는 목적인 API 요청만 센다.
        n = 0
        for u in set(started) | set(done):
            if "/api/" not in u:
                continue
            n += max(0, (started.get(u, 0) - s0.get(u, 0)) - (done.get(u, 0) - d0.get(u, 0)))
        return n

    def wait_settle(s0, d0, min_ms=800, idle_ms=350, max_ms=8000):
        t0 = time.time()
        while True:
            el = int((time.time() - t0) * 1000)
            if el >= max_ms:
                return el, pending(s0, d0)
            if el >= min_ms and pending(s0, d0) == 0 and int((time.time() - last[0]) * 1000) >= idle_ms:
                return el, 0
            page.wait_for_timeout(100)

    def stop():
        for ev, fn in (("request", _on_req), ("requestfinished", _on_end), ("requestfailed", _on_end)):
            try:
                page.remove_listener(ev, fn)
            except Exception:
                pass

    return snapshot, wait_settle, api_urls, stop


def _collect_tab_ui(page, label, tab_ui):
    """탭을 눌러야 그려지는 화면의 공통 UI 결함을 tab_ui 에 모은다.

    홈 한 장만 훑으면 탭 안에서만 보이는 dup_num·badge_wrap·md_leak·
    img_404·long_list 를 놓친다(qa-miss-20261222003916 study 에서 시작).
    검사 자체가 실패해도 탭 검사를 막지 않는다(조용히 건너뜀).
    """
    try:
        _ui = _common_ui_patterns(page) or {}
    except Exception:
        _ui = {}
    for _k in UI_PATTERN_KEYS:
        _v = _ui.get(_k)
        if isinstance(_v, list) and _v:
            tab_ui.setdefault(_k, []).extend("%s: %s" % (label, _s) for _s in _v[:2])


def _music_tab_sweep(page, console_errs, page_errs, http_fails, net_fails=None, wait_max_ms=12000):
    """음악앱 탭 6개를 차례로 눌러 탭마다 오류·넘침·빈 화면을 기록한다(261218 qa-miss).

    탭 클릭 구간에 새로 쌓인 콘솔 오류·페이지 오류·4xx 만 그 탭 몫으로 센다.
    끝나면 홈 탭으로 되돌려 다음 단계(버튼 전수 클릭)가 홈에서 시작하게 한다.

    qa-miss-20261218193318: 예전에는 탭을 누르고 600ms 만 보고 넘어가서, 응답이 늦게
    도착하는 탭(차트·영상 목록 API)의 오류를 창 밖에서 놓쳤다. 이제 그 창에서 시작한
    요청이 잦아들 때까지(최대 12초) 기다렸다가 세고, 탭이 실제로 부른 읽기 전용 API 를
    직접 한 번 더 불러 4xx/5xx·무응답도 잡는다.
    """
    tabs, problems, tab_ui = [], [], {}
    # qa-miss-20261219150840: 홈을 처음 열 때 난 오류는 탭 클릭 구간 밖이라 놓쳤다.
    if console_errs or page_errs:
        problems.append("화면 스크립트 오류(홈)")
    snapshot, wait_settle, api_urls, stop_tracker = _music_net_tracker(page)
    for key, label in MUSIC_TABS:
        before = (len(console_errs), len(page_errs), len(http_fails))
        before_net = len(net_fails) if net_fails is not None else None
        s0, d0 = snapshot()
        clicked = True
        click_err = ""
        try:
            btn = page.locator('#tabbar button[data-tab="%s"]' % key)
            if btn.count() == 0:
                tabs.append({"tab": key, "label": label, "found": False})
                problems.append("탭 없음(%s)" % label)
                continue
            try:
                btn.first.click(timeout=1200)
            except Exception as e1:
                # 하단 미니플레이어·토스트가 탭바를 덮으면 일반 클릭이 막힌다.
                # 실제로는 눌리는 자리이므로 강제 클릭으로 한 번 더 시도한다(261218 qa-miss).
                try:
                    btn.first.click(timeout=1200, force=True)
                except Exception as e2:
                    # 탭을 그리며 DOM 이 갈아 끼워지면 locator 가 잠깐 어긋난다(261218 qa-miss-...01344).
                    # 화면의 실제 버튼을 찾아 JS 로 누른다. 없을 때만 실패로 남긴다.
                    hit = page.evaluate(
                        "() => { var b=document.querySelector('#tabbar button[data-tab=\"%s\"]'); if(!b) return false; b.click(); return true; }"
                        % key)
                    if not hit:
                        raise e2
                    click_err = "JS click fallback: " + str(e1).splitlines()[0][:80]
        except Exception as e:
            clicked = False
            click_err = str(e).splitlines()[0][:120]
            problems.append("탭 클릭 실패(%s)" % label)
        waited_ms, pending_left = wait_settle(s0, d0, max_ms=wait_max_ms)
        _collect_tab_ui(page, label, tab_ui)  # qa-miss-20261222004029 badge_wrap
        c_errs = console_errs[before[0]:]
        p_errs = page_errs[before[1]:]
        h_errs = http_fails[before[2]:]
        try:
            ovf = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        except Exception:
            ovf = 0
        try:
            tlen = int(page.evaluate("() => (document.body.innerText || '').length") or 0)
        except Exception:
            tlen = 0
        # 261219-MQA2: 본문(#view)이 비어도 로고·검색·탭 글자만으로 빈 화면 검사를 통과했다.
        try:
            _view_len = int(page.evaluate(
                "() => ((document.getElementById('view') || {}).innerText || '').trim().length") or 0)
        except Exception:
            _view_len = 0
        if _view_len < 20:
            problems.append("빈 본문(%s)" % label)
        # 261219-MQA2: 밝은 화면에 검정 탭바 / 탭 아이콘 안 보임(글자색=탭바색) 검사
        try:
            _contrast = page.evaluate("""() => {
              const nav = document.querySelector('.tabbar'); if (!nav) return null;
              const lum = c => { const m = c.match(/[0-9.]+/g).map(Number);
                return (0.2126*m[0] + 0.7152*m[1] + 0.0722*m[2]) / 255; };
              const bodyL = lum(getComputedStyle(document.body).backgroundColor);
              const navL = lum(getComputedStyle(nav).backgroundColor);
              const btns = [...nav.querySelectorAll('button')].map(b => ({
                label: (b.innerText || '').trim(), diff: Math.abs(lum(getComputedStyle(b).color) - navL)}));
              return {bodyL, navL, btns};
            }""")
        except Exception:
            _contrast = None
        if _contrast:
            if _contrast["bodyL"] > 0.7 and _contrast["navL"] < 0.3:
                problems.append("밝은 화면에 검정 탭바(%s)" % label)
            if _contrast["bodyL"] < 0.3 and _contrast["navL"] > 0.7:
                problems.append("어두운 화면에 흰 탭바(%s)" % label)
            for _b in _contrast["btns"]:
                if _b["diff"] < 0.25:
                    problems.append("탭 아이콘 안 보임(%s)" % _b["label"])
        rec = {"tab": key, "label": label, "clicked": clicked, "overflow_px": ovf,
               "text_len": tlen, "console_errors": len(c_errs),
               "page_errors": len(p_errs), "http_4xx_5xx": len(h_errs),
               "waited_ms": waited_ms, "pending_requests": pending_left}
        if net_fails is not None and before_net is not None and len(net_fails) > before_net:
            rec["net_failed"] = len(net_fails) - before_net
        if click_err:
            rec["click_err"] = click_err
        tabs.append(rec)
        if c_errs or p_errs:
            problems.append("화면 스크립트 오류(%s)" % label)
        if h_errs:
            problems.append("요청 4xx/5xx(%s)" % label)
        if ovf > 0:
            problems.append("가로 넘침(%s)" % label)
        if tlen < 20:
            problems.append("빈 화면(%s)" % label)
    try:
        page.locator('#tabbar button[data-tab="home"]').first.click(timeout=2000)
        page.wait_for_timeout(300)
    except Exception:
        pass

    # 탭이 실제로 부른 읽기 전용 API 를 직접 한 번 더 불러 본다(응답이 늦거나 묻혀도 잡게).
    api_checks = []
    # 261219-POPUP1: API 재확인을 한 줄로 돌리면 느린 주소마다 시간이 쌓인다. 동시에 부른다.
    from concurrent.futures import ThreadPoolExecutor as _TPE
    _urls8 = api_urls[:8]
    with _TPE(max_workers=8) as _ex:
        _stats = list(_ex.map(lambda _u: _route_status(_u, timeout=6), _urls8))
    for _u, _st in zip(_urls8, _stats):
        _path = _u.split("8082")[-1][:90]
        api_checks.append({"url": _path, "status": _st, "ok": 0 < _st < 400})
        if _st == 0 or _st >= 400:
            _name = _path.split("/api/")[-1][:44]
            _msg = "음악 API %s(%s)" % (_st if _st else "무응답", _name)
            if _msg not in problems:
                problems.append(_msg)
    # qa-miss-20261219150840: 탭 순회 뒤 늦게 도착한 오류도 잡는다.
    _late_before=(len(console_errs),len(page_errs))
    _s0,_d0=snapshot()
    wait_settle(_s0,_d0,max_ms=4000)
    if len(console_errs)>_late_before[0] or len(page_errs)>_late_before[1]:
        problems.append("화면 스크립트 오류(늦게 도착)")
    try:
        stop_tracker()
    except Exception:
        pass
    return {"tabs": tabs, "problems": problems, "api_checks": api_checks, "tab_ui": tab_ui}


def _invest_net_tracker(page):
    """invest 탭을 연 동안 나가는 요청·끝난 요청을 주소별로 세어 '잦아들 때'를 잰다.

    qa-miss-20261218161109: 차트 API 응답이 늦게(실측 9초대) 도착하면 탭을 누르고
    900ms 만 세고 넘어가던 예전 창 밖에서 오류가 났다. 응답이 올 때까지 기다리려고 둔다.
    """
    from collections import Counter
    started, done = Counter(), Counter()
    last = [time.time()]
    chart_urls = []

    def _on_req(req):
        try:
            started[req.url] += 1
            if "/api/charts/" in req.url and getattr(req, "method", "GET") == "GET" and req.url not in chart_urls:
                chart_urls.append(req.url)
        except Exception:
            pass
        last[0] = time.time()

    def _on_end(req):
        try:
            done[req.url] += 1
        except Exception:
            pass
        last[0] = time.time()

    page.on("request", _on_req)
    page.on("requestfinished", _on_end)
    page.on("requestfailed", _on_end)

    def snapshot():
        return Counter(started), Counter(done)

    def pending(s0, d0):
        n = 0
        for u in set(started) | set(done):
            n += max(0, (started.get(u, 0) - s0.get(u, 0)) - (done.get(u, 0) - d0.get(u, 0)))
        return n

    def wait_settle(s0, d0, min_ms=800, idle_ms=350, max_ms=8000):
        """최소 min_ms 기다린 뒤, 이 창에서 시작한 요청이 다 끝나고 idle_ms 조용하면 끝낸다."""
        t0 = time.time()
        while True:
            el = int((time.time() - t0) * 1000)
            if el >= max_ms:
                return el, pending(s0, d0)
            if el >= min_ms and pending(s0, d0) == 0 and int((time.time() - last[0]) * 1000) >= idle_ms:
                return el, 0
            page.wait_for_timeout(100)

    def stop():
        try:
            page.remove_listener("request", _on_req)
            page.remove_listener("requestfinished", _on_end)
            page.remove_listener("requestfailed", _on_end)
        except Exception:
            pass

    return snapshot, wait_settle, chart_urls, stop


def _invest_tab_sweep(page, console_errs, page_errs, http_fails, net_fails=None, wait_max_ms=12000):
    """대시보드 홈의 투자 탭 2개를 차례로 열어 오류·넘침·빈 화면을 기록한다(261218 qa-miss).

    첫 화면(홈)에는 투자 위젯이 거의 없어 그냥 두면 버튼 클릭 실패·스크립트 오류를 놓친다.
    탭 구간에 새로 쌓인 콘솔 오류·페이지 오류·4xx 만 그 탭 몫으로 센다.
    qa-miss-20261218161109: 예전에는 탭을 누르고 900ms 만 보고 넘어가서, 차트 API 응답이
    늦게 오면(실측 9초대) 오류가 창 밖에서 잡혀 invest 탭 기록은 0 인데 전체 오류만 남았다.
    이제 그 창에서 시작한 요청이 잦아들 때까지(최대 12초) 기다렸다가 세고,
    invest 화면이 부른 차트 API(artifacts/history 등)를 직접 한 번 더 불러 4xx/5xx·무응답도 잡는다.
    """
    tabs, problems = [], []
    snapshot, wait_settle, chart_urls, stop_tracker = _invest_net_tracker(page)

    def _mark(tab_label, c_errs, p_errs, h_errs):
        if c_errs or p_errs:
            msg = "화면 스크립트 오류(%s)" % tab_label
            if msg not in problems:
                problems.append(msg)
        if h_errs:
            msg = "요청 4xx/5xx(%s)" % tab_label
            if msg not in problems:
                problems.append(msg)

    for tab_id, label in INVEST_TABS:
        before = (len(console_errs), len(page_errs), len(http_fails))
        before_net = len(net_fails) if net_fails is not None else None
        s0, d0 = snapshot()
        opened = True
        try:
            page.evaluate(
                "() => { if (typeof switchTab === 'function') switchTab('%s'); else { var t=document.getElementById('%s'); if(t) t.classList.add('active'); } }"
                % (tab_id, tab_id)
            )
        except Exception:
            opened = False
            problems.append("투자 탭 열기 실패(%s)" % label)
        waited_ms, pending_left = wait_settle(s0, d0, max_ms=wait_max_ms)
        c_errs = console_errs[before[0]:]
        p_errs = page_errs[before[1]:]
        h_errs = http_fails[before[2]:]
        try:
            ovf = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        except Exception:
            ovf = 0
        try:
            tlen = int(page.evaluate("() => { var v=document.getElementById('%s'); return v ? (v.innerText||'').length : 0; }" % tab_id) or 0)
        except Exception:
            tlen = 0
        # qa-miss-20261223070712: invest 탭별 세로 스크롤 먹통 여부(scroll-behavior: smooth 오탐 방지 포함)
        try:
            _sc = page.evaluate("""() => {
                const sh = Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0);
                const ch = document.documentElement.clientHeight || window.innerHeight || 844;
                if (sh <= ch + 24) return {locked: false, detail: ""};
                const hOy = getComputedStyle(document.documentElement).overflowY;
                const bOy = document.body ? getComputedStyle(document.body).overflowY : "visible";
                if (hOy === "hidden" || hOy === "clip" || bOy === "hidden" || bOy === "clip") {
                    return {locked: true, detail: `overflowY=${hOy}/${bOy} scrollHeight=${sh} clientHeight=${ch}`};
                }
                const y0 = window.scrollY;
                window.scrollTo({top: 120, behavior: "instant"});
                const y1 = window.scrollY;
                window.scrollTo({top: y0, behavior: "instant"});
                if (y1 === y0) return {locked: true, detail: `scrollHeight=${sh} clientHeight=${ch} scrollY=${y0}->${y1}`};
                return {locked: false, detail: ""};
            }""") or {}
        except Exception:
            _sc = {}
        tab_scroll_locked = bool(_sc.get("locked"))
        rec = {"tab": tab_id, "label": label, "opened": opened, "overflow_px": ovf,
               "text_len": tlen, "scroll_locked": tab_scroll_locked,
               "console_errors": len(c_errs),
               "page_errors": len(p_errs), "http_4xx_5xx": len(h_errs),
               "waited_ms": waited_ms, "pending_requests": pending_left}
        if tab_scroll_locked and _sc.get("detail"):
            rec["scroll_detail"] = _sc["detail"]
        if net_fails is not None and before_net is not None and len(net_fails) > before_net:
            rec["net_failed"] = len(net_fails) - before_net
        tabs.append(rec)
        _mark(label, c_errs, p_errs, h_errs)
        if ovf > 0:
            problems.append("가로 넘침(%s)" % label)
        if tlen < 20:
            problems.append("빈 화면(%s)" % label)
        if tab_scroll_locked:
            problems.append("세로 스크롤 먹통(%s)" % label)

    # 첫 탭으로 돌아가며 생기는 차트 API 요청도 같은 탭 몫으로 세고 기다린다.
    try:
        if tabs:
            before = (len(console_errs), len(page_errs), len(http_fails))
            s0, d0 = snapshot()
            page.evaluate("() => { if (typeof switchTab === 'function') switchTab('%s'); }" % INVEST_TABS[0][0])
            waited_ms, pending_left = wait_settle(s0, d0, max_ms=wait_max_ms)
            c_errs = console_errs[before[0]:]
            p_errs = page_errs[before[1]:]
            h_errs = http_fails[before[2]:]
            tabs[0]["console_errors"] += len(c_errs)
            tabs[0]["page_errors"] += len(p_errs)
            tabs[0]["http_4xx_5xx"] += len(h_errs)
            tabs[0]["return_waited_ms"] = waited_ms
            tabs[0]["return_pending_requests"] = pending_left
            _mark(tabs[0]["label"], c_errs, p_errs, h_errs)
    except Exception:
        pass

    # invest 화면이 실제로 부른 차트 API 를 직접 한 번 더 불러 본다(응답이 늦거나 묻혀도 잡게).
    # qa-miss-20261221154407: 화면이 그 종목을 안 부르면 그 API 가 죽어 있어도 검사에 안 걸렸다.
    # 그래서 '화면이 부른 것' + '기준선(꼭 살아 있어야 하는 것)'을 합쳐 검사한다.
    api_checks = []
    _probe_urls = [x for x in chart_urls if "/api/charts/" in x][:6]
    for _b in INVEST_CHART_BASELINE:
        _bu = BASE_URL + _b
        if _bu not in _probe_urls:
            _probe_urls.append(_bu)
    _seen_paths = set()
    _uniq = []
    for _u in _probe_urls:
        _p = _u.split("8082")[-1][:90]
        if _p in _seen_paths:
            continue
        _seen_paths.add(_p)
        _uniq.append((_u, _p))
    from concurrent.futures import ThreadPoolExecutor as _TPE2
    with _TPE2(max_workers=8) as _ex2:
        _stats2 = list(_ex2.map(lambda _t: _route_status(_t[0], timeout=15), _uniq))
    for (_u, _path), _st in zip(_uniq, _stats2):
        _is_base = _u.startswith(BASE_URL) and _u[len(BASE_URL):] in INVEST_CHART_BASELINE
        api_checks.append({"url": _path, "status": _st, "ok": 0 < _st < 400,
                           "baseline": bool(_is_base)})
        if _st == 0 or _st >= 400:
            _name = _path.split("/api/charts/")[-1][:44]
            _msg = "차트 API %s(%s)" % (_st if _st else "무응답", _name)
            if _msg not in problems:
                problems.append(_msg)
    try:
        stop_tracker()
    except Exception:
        pass
    return {"tabs": tabs, "problems": problems, "api_checks": api_checks,
            "late_errors": {"console_errors": [], "page_errors": [], "http_4xx_5xx": []}}


def _invest_late_attribute(tab_q, console_errs, page_errs, http_fails, after_sweep):
    """탭 훑기가 끝난 뒤(버튼 클릭 중·net 재확인 중) 새로 잡힌 오류도 invest 몫으로 남긴다.

    qa-miss-20261218161109: 탭 창 밖에서 난 오류가 invest_tabs.problems 에는 없고 전체 오류에만
    있어 'invest 체크는 통과한 것처럼' 보이던 엇갈림을 없앤다.
    """
    if not isinstance(tab_q, dict):
        return
    try:
        c0, p0, h0 = after_sweep
    except Exception:
        return
    late_c = list(dict.fromkeys(console_errs[c0:]))[:5]
    late_p = list(dict.fromkeys(page_errs[p0:]))[:5]
    late_h = list(dict.fromkeys(http_fails[h0:]))[:5]
    tab_q["late_errors"] = {"console_errors": late_c, "page_errors": late_p, "http_4xx_5xx": late_h}
    probs = tab_q.setdefault("problems", [])
    if (late_c or late_p) and "화면 스크립트 오류(invest 화면·탭 밖)" not in probs:
        probs.append("화면 스크립트 오류(invest 화면·탭 밖)")
    if late_h and "요청 4xx/5xx(invest 화면·탭 밖)" not in probs:
        probs.append("요청 4xx/5xx(invest 화면·탭 밖)")


def _music_late_attribute(tab_q, console_errs, page_errs, http_fails, after_sweep):
    """음악 탭 훑기가 끝난 뒤(버튼 클릭 중·홈 복귀 중) 새로 잡힌 오류도 음악 탭 몫으로 남긴다.

    qa-miss-20261218193318: 탭 창 밖에서 난 오류(예: /music-app/mw-app-*.js 404)가
    전체 오류에는 남는데 music_tabs.problems 는 [] 로 비어 '탭 검사는 깨끗하다'처럼
    보이던 엇갈림을 없앤다. invest 의 _invest_late_attribute 와 같은 규칙.
    """
    if not isinstance(tab_q, dict):
        return
    try:
        c0, p0, h0 = after_sweep
    except Exception:
        return
    late_c = list(dict.fromkeys(console_errs[c0:]))[:5]
    late_p = list(dict.fromkeys(page_errs[p0:]))[:5]
    late_h = list(dict.fromkeys(http_fails[h0:]))[:5]
    tab_q["late_errors"] = {"console_errors": late_c, "page_errors": late_p, "http_4xx_5xx": late_h}
    probs = tab_q.setdefault("problems", [])
    if (late_c or late_p) and "화면 스크립트 오류(음악 화면·탭 밖)" not in probs:
        probs.append("화면 스크립트 오류(음악 화면·탭 밖)")
    if late_h and "요청 4xx/5xx(음악 화면·탭 밖)" not in probs:
        probs.append("요청 4xx/5xx(음악 화면·탭 밖)")


def _route_status(url, timeout=8):
    """이 주소가 실제로 열리는지 본다(200대면 0 이상 400 미만)."""
    try:
        rq = urllib.request.urlopen(url, timeout=timeout)
        st = getattr(rq, "status", 200) or 200
        rq.close()
        return st
    except urllib.error.HTTPError as e:
        return int(getattr(e, "code", 0) or 0)
    except Exception:
        return 0


# 업무앱 탭 줄: index.html 은 위쪽 #nav 에 TABS 8개를 그리고, 하단 탭바(#tabbar)는 없다.
# 나중에 하단 탭바가 생겨도 잡히도록 후보를 차례로 본다.
WORKAPP_TAB_SELECTORS = ("#tabbar button.tab", "#tabbar button", "#nav button")


def _workapp_tab_buttons(page):
    """업무앱 탭 버튼 묶음 — 있는 첫 후보를 (선택자, locator) 로 돌려준다."""
    for sel in WORKAPP_TAB_SELECTORS:
        try:
            loc = page.locator(sel)
            if loc.count():
                return sel, loc
        except Exception:
            continue
    return None, None


def _workapp_tab_sweep(page, console_errs, page_errs, http_fails):
    """업무앱 탭 8개를 차례로 눌러 탭마다 오류·넘침·빈 화면을 센다(qa-miss-20261218121011).

    업무앱은 탭을 눌러 render() 가 그리는 구조라 홈 한 장만 보면 나머지 탭의
    스크립트 오류·4xx 를 놓친다. 탭 구간에 새로 쌓인 것만 그 탭 몫으로 센다.
    """
    tabs, problems = [], []
    sel, loc = _workapp_tab_buttons(page)
    n_btn = loc.count() if loc is not None else 0
    if not n_btn:
        problems.append("탭 줄 없음")
    for idx, (key, label) in enumerate(WORKAPP_TABS):
        if idx >= n_btn:
            tabs.append({"tab": key, "label": label, "found": False})
            problems.append("탭 없음(%s)" % label)
            continue
        before = (len(console_errs), len(page_errs), len(http_fails))
        clicked = True
        seen = ""
        try:
            btn = loc.nth(idx)
            try:
                seen = (btn.inner_text(timeout=800) or "").strip().replace("\n", " ")[:20]
            except Exception:
                seen = ""
            # 업무앱 아래쪽 탭 줄 가운데는 떠 있는 'PWA로 열기' 버튼(BUTTON#pwa-go)이 덮고 있어
            # 좌표 클릭은 타임아웃하고 force 클릭도 같은 자리를 때린다(20261218 실측).
            # 화면의 버튼을 직접 눌러 우회하고, 그것도 안 되면 좌표 클릭으로 한 번 더 시도한다.
            ok_click = False
            try:
                btn.evaluate("b => b.click()")
                ok_click = True
            except Exception:
                try:
                    btn.click(timeout=2500, force=True)
                    ok_click = True
                except Exception:
                    ok_click = False
            if not ok_click:
                clicked = False
                problems.append("탭 클릭 실패(%s)" % label)
        except Exception:
            clicked = False
            problems.append("탭 클릭 실패(%s)" % label)
        page.wait_for_timeout(500)
        c_errs = console_errs[before[0]:]
        p_errs = page_errs[before[1]:]
        h_errs = http_fails[before[2]:]
        try:
            ovf = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        except Exception:
            ovf = 0
        try:
            tlen = int(page.evaluate("() => ((document.getElementById('view') || document.body).innerText || '').length") or 0)
        except Exception:
            tlen = 0
        try:
            head = page.evaluate("() => (((document.getElementById('view') || document.body).innerText || '').trim().slice(0, 30).split(\"\\n\").join(' / '))") or ""
        except Exception:
            head = ""
        rec = {"tab": key, "label": label, "found": True, "clicked": clicked,
               "view_head": head,
               "overflow_px": ovf, "text_len": tlen,
               "console_errors": len(c_errs), "page_errors": len(p_errs),
               "http_4xx_5xx": len(h_errs),
               "samples": list(dict.fromkeys(c_errs + p_errs + h_errs))[:2]}
        if seen and seen != label:
            rec["seen_label"] = seen
        tabs.append(rec)
        if c_errs or p_errs:
            problems.append("화면 스크립트 오류(%s)" % label)
        if h_errs:
            problems.append("요청 4xx/5xx(%s)" % label)
        if ovf > 0:
            problems.append("가로 넘침(%s)" % label)
        if tlen < 20:
            problems.append("빈 화면(%s)" % label)
    try:
        if n_btn:
            loc.nth(0).evaluate("b => b.click()")
            page.wait_for_timeout(300)
    except Exception:
        pass
    return {"selector": sel, "buttons": n_btn, "tabs": tabs, "problems": problems}


def _study_tab_sweep(page, console_errs, page_errs, http_fails):
    """공부앱 과목 탭(법령·면접)을 실제로 눌러 클릭 실패·오류·넘침·빈 화면을 센다.

    qa-miss-20261220214106: 홈 한 장만 보고 끝내면 과목 탭을 눌러야 그려지는
    법령·면접 화면의 클릭 실패를 놓친다. 화면에 실제로 있는 버튼을 읽어 누른다.
    """
    tabs, problems, tab_ui = [], [], {}
    tab_overlay = []  # qa-miss-20261223072237: 탭 화면 투명 오버레이 클릭 가로채기
    try:
        found = page.evaluate("""() => [...document.querySelectorAll('#subjectTabs button')]
          .map(b => [b.getAttribute('data-k') || '', (b.innerText || '').trim().slice(0, 12)])
          .filter(([k]) => k)""") or []
    except Exception:
        found = []
    have = {str(k): str(lbl) for k, lbl in found}
    if not found:
        problems.append("과목 탭 줄 없음")
    for key, label in STUDY_TABS:
        if key not in have:
            tabs.append({"tab": key, "label": label, "found": False})
            problems.append("탭 없음(%s)" % label)
            continue
        before = (len(console_errs), len(page_errs), len(http_fails))
        clicked = True
        try:
            btn = page.locator('#subjectTabs button[data-k="%s"]' % key)
            if not btn.count():
                tabs.append({"tab": key, "label": label, "found": False})
                problems.append("탭 없음(%s)" % label)
                continue
            ok_click = False
            try:
                btn.first.click(timeout=2500)
                ok_click = True
            except Exception:
                try:
                    btn.first.evaluate("b => b.click()")
                    ok_click = True
                except Exception:
                    ok_click = False
            if not ok_click:
                clicked = False
                problems.append("탭 클릭 실패(%s)" % label)
        except Exception:
            clicked = False
            problems.append("탭 클릭 실패(%s)" % label)
        # qa-miss-20261223072237: 과목 탭 화면에서 투명 오버레이가 버튼 클릭을 가로채는지 본다.
        #  261223-CORE-062: 열려 있는 디자인 시트(.ds-sheet.on) / 모달은 먼저 닫고(.22s 전환 대기) 판정한다.
        try:
            _closed_tab_modal = page.evaluate("""() => {
              const b = document.querySelector('.ds-sheet.on [data-ds-close], .ds-sheet.on .ds-close, .ds-sheet.on .close, [role="dialog"] [aria-label*="닫기"]');
              if (b) { b.click(); return true; }
              return !!document.querySelector('.ds-sheet.on');
            }""")
            if _closed_tab_modal:
                page.keyboard.press("Escape")
                page.wait_for_timeout(280)
            _ovs = page.evaluate("""() => {
              const out = [];
              const els = Array.from(document.querySelectorAll("button, [role='tab'], nav a, [role='button']"));
              for (const e of els) {
                const st = getComputedStyle(e);
                if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity) === 0) continue;
                const r = e.getBoundingClientRect();
                if (r.width < 4 || r.height <= 0) continue;
                const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
                if (cx < 0 || cy < 0 || cx >= 390 || cy >= 844) continue;
                const t = document.elementFromPoint(cx, cy);
                if (!t || t === e || e.contains(t) || t.contains(e)) continue;
                if (t.closest('.ds-sheet.on, .ds-sheet, [role="dialog"], [aria-modal="true"]')) continue;
                const tst = getComputedStyle(t); const tr = t.getBoundingClientRect();
                const transparent = parseFloat(tst.opacity) === 0 || tst.backgroundColor === "rgba(0, 0, 0, 0)" || tst.backgroundColor === "transparent";
                if (transparent && tr.width >= 195 && tr.height >= 420) {
                  out.push((e.innerText || e.getAttribute("aria-label") || "btn").trim().replace(/\\s+/g, " ").slice(0, 24) + "@" + t.tagName + (t.id ? "#" + t.id : ""));
                }
              }
              return out.slice(0, 5);
            }""") or []
        except Exception:
            _ovs = []
        if isinstance(_ovs, list) and _ovs:
            tab_overlay.extend("%s: %s" % (label, _s) for _s in _ovs[:2])
            if QA_PATTERN_GATE_V1:
                problems.append("투명 오버레이 클릭 가로채기(%s)" % label)
        # qa-miss-20261222003916: 탭을 눌러야 그려지는 화면의 공통 UI 결함(dup_num·badge_wrap)도 본다.
        #  홈 한 장만 훑으면 과목 탭 안에서만 보이는 중복 숫자·배지 줄바꿈을 놓친다.
        try:
            _ui = _common_ui_patterns(page) or {}
        except Exception:
            _ui = {}
        for _k in UI_PATTERN_KEYS:
            _v = _ui.get(_k)
            if isinstance(_v, list) and _v:
                tab_ui.setdefault(_k, []).extend("%s: %s" % (label, _s) for _s in _v[:2])
        c_errs = console_errs[before[0]:]
        p_errs = page_errs[before[1]:]
        h_errs = http_fails[before[2]:]
        try:
            ovf = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        except Exception:
            ovf = 0
        try:
            tlen = int(page.evaluate("() => ((document.getElementById('view') || document.body).innerText || '').length") or 0)
        except Exception:
            tlen = 0
        tabs.append({"tab": key, "label": label, "found": True, "clicked": clicked,
                     "overflow_px": ovf, "text_len": tlen,
                     "console_errors": len(c_errs), "page_errors": len(p_errs),
                     "http_4xx_5xx": len(h_errs),
                     "samples": list(dict.fromkeys(c_errs + p_errs + h_errs))[:2],
                     "overlay_intercepts": _ovs[:5] if isinstance(_ovs, list) else []})
        if c_errs or p_errs:
            problems.append("화면 스크립트 오류(%s)" % label)
        if h_errs:
            problems.append("요청 4xx/5xx(%s)" % label)
        if ovf > 0:
            problems.append("가로 넘침(%s)" % label)
        if tlen < 20:
            problems.append("빈 화면(%s)" % label)
    try:
        if page.locator('#subjectTabs button').count():
            page.locator('#subjectTabs button').first.evaluate("b => b.click()")
            page.wait_for_timeout(300)
    except Exception:
        pass
    return {"buttons": len(found), "tabs": tabs, "problems": problems,
            "tab_ui": tab_ui, "overlay_intercepts": tab_overlay[:5]}


def _shift_tab_sweep(page, console_errs, page_errs, http_fails):
    """교번앱 탭 6개를 실제로 눌러 클릭 실패·스크립트 오류·넘침·빈 화면을 센다.

    qa-miss-20261220201546: shift 프리셋만 탭 훑기가 없어 달력·집계 등
    탭을 눌러야 그려지는 화면의 스크립트 오류가 검수를 통과했다.
    """
    tabs, problems = [], []
    try:
        found = page.evaluate("""() => [...document.querySelectorAll('nav button[data-p]')]
          .map(b => [b.getAttribute('data-p') || '', (b.innerText || '').trim().slice(0, 12)])
          .filter(([k]) => k)""") or []
    except Exception:
        found = []
    have = {str(k): str(lbl) for k, lbl in found}
    if not found:
        problems.append("교번 탭 줄 없음")
    for key, label in SHIFT_TABS:
        if key not in have:
            tabs.append({"tab": key, "label": label, "found": False})
            problems.append("탭 없음(%s)" % label)
            continue
        before = (len(console_errs), len(page_errs), len(http_fails))
        clicked = True
        try:
            btn = page.locator('nav button[data-p="%s"]' % key)
            if not btn.count():
                tabs.append({"tab": key, "label": label, "found": False})
                problems.append("탭 없음(%s)" % label)
                continue
            ok_click = False
            try:
                btn.first.click(timeout=2500)
                ok_click = True
            except Exception:
                try:
                    btn.first.evaluate("b => b.click()")
                    ok_click = True
                except Exception:
                    ok_click = False
            if not ok_click:
                clicked = False
                problems.append("탭 클릭 실패(%s)" % label)
        except Exception:
            clicked = False
            problems.append("탭 클릭 실패(%s)" % label)
        page.wait_for_timeout(500)
        c_errs = console_errs[before[0]:]
        p_errs = page_errs[before[1]:]
        h_errs = http_fails[before[2]:]
        try:
            ovf = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        except Exception:
            ovf = 0
        # qa-miss-20261223111543: 교번 탭마다 세로 스크롤 먹통 검사.
        # 교번앱은 window 가 아니라 <main> 이 스크롤러다(window overflowY=hidden, main overflowY=auto).
        # body/html scrollHeight 는 고정요소(온보딩 오버레이·pwa 카드) 때문에 길게 잡히므로 주 스크롤러만 본다.
        try:
            _sc = page.evaluate("""() => {
                const main = document.querySelector('main');
                const isScroller = (el) => {
                    if (!el) return false;
                    const st = getComputedStyle(el);
                    return (st.overflowY === 'auto' || st.overflowY === 'scroll');
                };
                const el = isScroller(main) ? main : document.scrollingElement || document.documentElement;
                const sh = el.scrollHeight, ch = el.clientHeight || window.innerHeight || 844;
                if (sh <= ch + 24) return {locked: false, detail: `fits ${el.tagName.toLowerCase()} ${sh}/${ch}`};
                const st = getComputedStyle(el);
                if (st.overflowY === 'hidden' || st.overflowY === 'clip') {
                    return {locked: true, detail: `overflowY=${st.overflowY} ${el.tagName.toLowerCase()} ${sh}/${ch}`};
                }
                const y0 = el.scrollTop;
                // 261223-PRIV001: html{scroll-behavior:smooth} 이면 scrollTop 대입이 비동기라 즉시 읽으면 0(오탐)
                try { el.scrollTo({top: y0 + 120, behavior: "instant"}); } catch(e) { el.scrollTop = y0 + 120; }
                const y1 = el.scrollTop;
                try { el.scrollTo({top: y0, behavior: "instant"}); } catch(e) { el.scrollTop = y0; }
                if (y1 <= y0) return {locked: true, detail: `못 움직임 ${el.tagName.toLowerCase()} ${sh}/${ch} ${y0}->${y1}`};
                return {locked: false, detail: `moves ${el.tagName.toLowerCase()} ${sh}/${ch}`};
            }""") or {}
        except Exception:
            _sc = {}
        _scroll_locked = bool(_sc.get("locked"))
        try:
            tlen = int(page.evaluate("() => (document.body.innerText || '').length") or 0)
        except Exception:
            tlen = 0
        tabs.append({"tab": key, "label": label, "found": True, "clicked": clicked,
                     "overflow_px": ovf, "text_len": tlen,
                     "scroll_locked": _scroll_locked,
                     "console_errors": len(c_errs), "page_errors": len(p_errs),
                     "http_4xx_5xx": len(h_errs),
                     "samples": list(dict.fromkeys(c_errs + p_errs + h_errs))[:2]})
        if _scroll_locked:
            tabs[-1]["scroll_detail"] = _sc.get("detail") or ""
        if c_errs or p_errs:
            problems.append("화면 스크립트 오류(%s)" % label)
        if h_errs:
            problems.append("요청 4xx/5xx(%s)" % label)
        if ovf > 0:
            problems.append("가로 넘침(%s)" % label)
        if tlen < 20:
            problems.append("빈 화면(%s)" % label)
        if _scroll_locked:
            problems.append("세로 스크롤 먹통(%s)" % label)
    try:
        if page.locator('nav button[data-p="home"]').count():
            page.locator('nav button[data-p="home"]').first.evaluate("b => b.click()")
            page.wait_for_timeout(300)
    except Exception:
        pass
    return {"buttons": len(found), "tabs": tabs, "problems": problems}

def _collab_tab_sweep(page, console_errs, page_errs, http_fails):
    """협업관제 탭을 화면에 실제로 있는 대로 차례로 눌러 클릭 실패·오류·넘침을 센다.

    qa-miss-20261220183138: 버튼 훑기는 첫 화면 25개까지만 눌러 설정 탭 클릭
    실패가 검수를 통과했다. 정적 HTML 탭 목록과 실행 중 JS가 다시 그리는 탭이
    달라(생활앱·시스템 → 설정) 하드코딩하면 헛실패가 나므로 실제 버튼을 읽는다.
    설정 탭이 없거나 못 누르면 문제로 센다.
    """
    tabs, problems, tab_ui = [], [], {}
    try:
        found = page.evaluate("""() => [...document.querySelectorAll('#tabs button')]
          .map(b => [b.getAttribute('data-tab') || b.id, (b.innerText || '').trim().slice(0, 20)])
          .filter(([k]) => k)""") or []
    except Exception:
        found = []
    if len(found) < 5:
        problems.append("탭 줄 부족(%d개)" % len(found))
    if not any(("설정" in str(lbl) or "시스템" in str(lbl)) for _k, lbl in found):
        problems.append("탭 없음(설정)")
    for key, label in found:
        label = str(label or key)
        before = (len(console_errs), len(page_errs), len(http_fails))
        clicked = True
        try:
            btn = page.locator('#tabs button[data-tab="%s"], #tabs button#%s' % (key, key))
            if not btn.count():
                tabs.append({"tab": key, "label": label, "found": False})
                problems.append("탭 없음(%s)" % label)
                continue
            ok_click = False
            try:
                btn.first.click(timeout=2500)
                ok_click = True
            except Exception:
                try:
                    btn.first.evaluate("b => b.click()")
                    ok_click = True
                except Exception:
                    ok_click = False
            if not ok_click:
                clicked = False
                problems.append("탭 클릭 실패(%s)" % label)
        except Exception:
            clicked = False
            problems.append("탭 클릭 실패(%s)" % label)
        page.wait_for_timeout(500)
        _collect_tab_ui(page, label, tab_ui)  # qa-miss-20261222004042 dup_num·badge_wrap·long_list
        c_errs = console_errs[before[0]:]
        p_errs = page_errs[before[1]:]
        h_errs = http_fails[before[2]:]
        try:
            ovf = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        except Exception:
            ovf = 0
        try:
            tlen = int(page.evaluate("() => (document.body.innerText || '').length") or 0)
        except Exception:
            tlen = 0
        tabs.append({"tab": key, "label": label, "found": True, "clicked": clicked,
                     "overflow_px": ovf, "text_len": tlen,
                     "console_errors": len(c_errs), "page_errors": len(p_errs),
                     "http_4xx_5xx": len(h_errs),
                     "samples": list(dict.fromkeys(c_errs + p_errs + h_errs))[:2]})
        if c_errs or p_errs:
            problems.append("화면 스크립트 오류(%s)" % label)
        if h_errs:
            problems.append("요청 4xx/5xx(%s)" % label)
        if ovf > 0:
            problems.append("가로 넘침(%s)" % label)
        if tlen < 20:
            problems.append("빈 화면(%s)" % label)
    try:
        page.locator('#tabs button[data-tab="home"]').first.evaluate("b => b.click()")
        page.wait_for_timeout(300)
    except Exception:
        pass
    return {"selector": "#tabs button", "buttons": len(found),
            "tabs": tabs, "problems": problems, "tab_ui": tab_ui}

# ══════════════════════════════════════════════════════════════════════════
# 261221-QA-PATTERN1 공통 UI 검수 패턴 5종 (0토큰, 화면은 읽기만)
#  1) 이미지 404/빈 그림  2) 카드 안 숫자·건수 중복  3) 마크다운 원문 누수
#  4) 상단 배지·칩 줄바꿈/넘침  5) 긴 줄글 텍스트 나열
#  검출 결과는 report["ui_patterns"] 에 남기고 err_total 에 합산한다.
# ══════════════════════════════════════════════════════════════════════════
UI_PATTERN_KEYS = ("img_404", "dup_num", "md_leak", "badge_wrap", "long_list")


def _common_ui_patterns(page):
    """공통 UI 결함 5종을 한 번에 훑는다. 화면을 누르거나 바꾸지 않는다."""
    js = r"""
    () => {
      const out = {img_404: [], img_checked: 0, dup_num: [], md_leak: [], badge_wrap: [], long_list: []};
      // 1) 이미지: 주소는 있는데 실제로 못 그린 그림(naturalWidth 0)
      const basePath = location.origin + "/";
      for (const im of Array.from(document.images || [])) {
        const s = (im.currentSrc || im.src || "").trim();
        if (!s || s.startsWith("data:")) continue;
        // 261221-QA-PATTERN1: 빈 src 는 문서 주소로 풀려 naturalWidth 0 이 된다(그림 404 아님).
        if (s === basePath || s === location.href || (im.getAttribute("src") || "").trim() === "") continue;
        if (im.loading === "lazy" && !im.complete) continue;
        out.img_checked++;
        if (im.complete && im.naturalWidth === 0) {
          out.img_404.push(s.split("/").slice(-2).join("/").slice(0, 80));
        }
      }
      const SEL = ".card, .item, .row, .tile, .panel, [class*='card'], [class*='item'], [class*='summary']";
      // 261221-QA-PATTERN1: 부모 카드가 자식 카드 글자를 함께 담아 같은 숫자를 두 번 세지 않도록
      // 후보 중 안쪽(자손 후보가 없는) 카드만 센다.
      const cards = Array.from(document.querySelectorAll(SEL))
        .filter(el => !el.querySelector(SEL)).slice(0, 400);
      const numRe = /(\d[\d,.]*)\s*(개|건|장|단원|%|점|명|회|곡|종|과|시간|분)/g;
      const mdRes = [/^#{2,6}\s+\S/m, /\|\s*-{3,}\s*\|/, /^\s*\|[^|\n]+\|[^|\n]+\|\s*$/m];
      for (const c of cards) {
        const t = (c.innerText || "").trim();
        if (!t) continue;
        // 2) 한 카드 안 같은 숫자+단위 2회 이상
        const seen = {}, dup = [];
        let m;
        numRe.lastIndex = 0;
        while ((m = numRe.exec(t)) !== null) {
          const k = m[1] + m[2];
          seen[k] = (seen[k] || 0) + 1;
          if (seen[k] === 2) dup.push(k);
        }
        if (dup.length) out.dup_num.push(dup.slice(0, 3).join(",") + " @ " + t.replace(/\s+/g, " ").slice(0, 50));
        // 3) 마크다운 원문 누수
        for (const re of mdRes) {
          if (re.test(t)) { out.md_leak.push(t.replace(/\s+/g, " ").slice(0, 60)); break; }
        }
        // 5) 긴 줄글: '·' 로 이어진 조각 10개 이상 + 300자 초과
        const parts = t.split("·").map(x => x.trim()).filter(Boolean);
        if (parts.length >= 10 && t.length > 300) out.long_list.push(t.replace(/\s+/g, " ").slice(0, 50));
      }
      // 4) 상단 배지·칩 줄바꿈/넘침
      const badges = Array.from(document.querySelectorAll(
        ".dday, .badge, .chip, [class*='badge'], [class*='chip'], [class*='pill']"
      )).slice(0, 200);
      const vh = window.innerHeight || 844;
      for (const b of badges) {
        const txt = (b.innerText || "").trim();
        if (!txt || txt.length > 24) continue;   // 배지가 아니라 문장 블록은 제외
        const rc = b.getBoundingClientRect();
        if (rc.top > vh * 0.45) continue;        // 상단 배지만 본다(아래쪽은 카드 본문)
        if (b.closest("button, a, [role=button], [onclick]")) continue;  // 누르는 버튼은 배지가 아니다
        const h = rc.height;
        const ws = getComputedStyle(b).whiteSpace;
        if (h > 34) out.badge_wrap.push(txt.replace(/\s+/g, " ").slice(0, 30) + " h=" + Math.round(h));
        else if (ws !== "nowrap" && txt.split("\n").length > 1) {
          out.badge_wrap.push(txt.replace(/\s+/g, " ").slice(0, 30) + " 줄바꿈");
        }
      }
      for (const k of Object.keys(out)) {
        if (Array.isArray(out[k])) out[k] = Array.from(new Set(out[k])).slice(0, 6);
      }
      return out;
    }
    """
    try:
        return page.evaluate(js) or {}
    except Exception as e:
        return {"error": str(e).splitlines()[0][:80]}


# 261221-QA-PATTERN1: 404(빈 그림)만 '실패'로 센다. 나머지 4종은 경고로 남긴다.
#  이유: 경고까지 실패로 세면 모든 앱이 늘 ISSUES_FOUND 가 되어 화면 티켓의 완료 게이트가
#  영구히 막힌다(음악앱 no_video_count 로 겪은 것과 같은 함정).
UI_HARD_KEYS = ("img_404",)
UI_WARN_KEYS = ("dup_num", "md_leak", "badge_wrap", "long_list")


def _ui_pattern_errs(ui_q):
    """ui_patterns 결과에서 실패로 셀 건수(하드 결함만)."""
    if not ui_q or ui_q.get("error"):
        return 0
    n = 0
    for k in UI_HARD_KEYS:
        v = ui_q.get(k)
        if isinstance(v, list):
            n += len(v)
    return n


def _ui_pattern_warns(ui_q):
    """경고로만 남길 결함 수와 유형 이름."""
    if not ui_q or ui_q.get("error"):
        return 0, []
    n, hit = 0, []
    for k in UI_WARN_KEYS:
        v = ui_q.get(k)
        if isinstance(v, list) and v:
            n += len(v)
            hit.append(k)
    return n, hit


def _ui_absolute_criteria(page, preset_name=""):
    """261223-CORE-035/039: 지우님 UI 절대 검수 6대 기준 + 33탄 데이터·과목오염 런타임 검사."""
    if not QA_PATTERN_GATE_V1:
        return {"enabled": False, "rollback": "QA_PATTERN_GATE_V1=0"}
    js = r"""
    ([preset, autoPatterns]) => {
      const res = {
        enabled: true,
        auto_patterns: !!autoPatterns,
        empty_body: false,
        raw_iso_date: [],
        text_squish: [],
        bad_button_size: [],
        grid_misalign: [],
        scroll_locked: false,
        scroll_detail: "",
        jinri_contamination: [],
        study_link_warns: [],
        invest_contradictions: [],
        zero_price_bugs: [],
      };
      const bodyTxt = (document.body && document.body.innerText ? document.body.innerText : "").trim();
      if (bodyTxt.length < 20) res.empty_body = true;

      // 4) ISO 풀타임 생문자열 노출 금지 (예: 2026-12-23T06:34:55+09:00)
      const isoRe = /\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b/g;
      const isoHits = bodyTxt.match(isoRe) || [];
      if (isoHits.length) res.raw_iso_date = Array.from(new Set(isoHits)).slice(0, 5);

      // 2) 진리 1493제 과목 오염 검사 (33탄 정밀화: 플랜지/플랜저 오탐 방지 부정전방탐색 + 위험물/건설안전)
      if (preset === "study") {
        const studyRules = autoPatterns
          ? [
              ["산안산기", /산안산기/],
              ["산업안전", /산업\s*안전/],
              ["건설안전", /건설\s*안전/],
              ["위험물", /위험물/],
              ["플랜_오염", /플랜(?!(지|저))/],
            ]
          : [["산안산기", /산안산기/], ["산업안전산업기사", /산업안전산업기사/]];
        for (const [label, re] of studyRules) {
          if (re.test(bodyTxt)) res.jinri_contamination.push(label);
        }
        // 공부앱 연결 검수: 해설·요약에 텍스트만 덩그러니 있고 도식화/연관 개념 링크가 0개인 화면 경고
        if (autoPatterns) {
          const explainEls = Array.from(document.querySelectorAll('.explain, .explanation, .summary, .answer-box, .concept-desc, [data-role="explain"], [data-role="summary"]')).slice(0, 40);
          for (const el of explainEls) {
            const st = getComputedStyle(el);
            if (st.display === "none" || st.visibility === "hidden") continue;
            const txt = (el.innerText || "").trim();
            if (txt.length < 80) continue;
            const hasVisual = el.querySelectorAll('svg, img, canvas, .diagram, .mermaid').length > 0;
            const hasLink = el.querySelectorAll('a[href], [data-concept], [data-related], .related-link, .concept-link').length > 0;
            if (!hasVisual && !hasLink) {
              res.study_link_warns.push(txt.slice(0, 24));
            }
          }
        }
      }

      // 33탄+0755 데이터 모순 검수 (SOXL vs XLK 동일 변동률 복사 버그 · 0.00 · 미집계 0점 뭉개기 차단)
      if (autoPatterns && (preset === "invest" || preset === "home" || preset === "")) {
        const tickerRe = /\b(SOXL|XLK|TQQQ|QQQ|NVDA|SPY|AAPL|TSLA|MSFT|SOXS|QLD)\b/;
        const pctRe = /([+-]?\d{1,3}\.\d{2})\s*%/;
        const priceRe = /(?:\$|₩)?\b(\d{1,5}\.\d{2})\b(?!\s*%)/;
        const tickerRows = {};
        const cards = Array.from(document.querySelectorAll(".card, .ticker-card, .stock-card, tr, .item, [data-ticker]")).slice(0, 120);
        for (const el of cards) {
          const st = getComputedStyle(el);
          if (st.display === "none" || st.visibility === "hidden") continue;
          const txt = (el.innerText || "").trim();
          if (!txt || txt.length > 260) continue;
          const tm = txt.match(tickerRe);
          if (!tm) continue;
          const sym = tm[1];
          if (/미집계|NaN|undefined/.test(txt)) {
            res.zero_price_bugs.push(`${sym}:미집계`);
          }
          const pm = txt.match(priceRe);
          const pctM = txt.match(pctRe);
          if (pm && pm[1] === "0.00") {
            res.zero_price_bugs.push(`${sym}:0.00`);
          }
          if (!tickerRows[sym] && (pm || pctM)) {
            tickerRows[sym] = {
              price: pm ? pm[1] : null,
              pct: pctM ? pctM[1].replace(/^\+/, "") : null,
            };
          }
        }
        const byPct = {};
        for (const [sym, row] of Object.entries(tickerRows)) {
          if (row.pct !== null && parseFloat(row.pct) !== 0.0) {
            (byPct[row.pct] = byPct[row.pct] || []).push(sym);
          }
        }
        for (const [pct, syms] of Object.entries(byPct)) {
          if (syms.length >= 2) {
            res.invest_contradictions.push(`${syms.join("==")}(${pct}%)`);
          }
        }
      }

      // 1) 글자 삐뚤/뭉개짐 (세로 한 글자 줄바꿈 / 비스크롤 박스 탈출)
      const txtEls = Array.from(document.querySelectorAll(".card, .item, .btn, button, h1, h2, h3, .badge, .chip")).slice(0, 180);
      for (const el of txtEls) {
        const st = getComputedStyle(el);
        if (st.display === "none" || st.visibility === "hidden") continue;
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) continue;
        const t = (el.innerText || "").trim();
        if (!t) continue;
        if (st.overflowX !== "auto" && st.overflowX !== "scroll" && el.scrollWidth > el.clientWidth + 6 && el.clientWidth > 16) {
          res.text_squish.push("overflow:" + t.slice(0, 20));
        }
        const lh = parseFloat(st.lineHeight) || 20;
        if (r.width < 42 && t.length >= 3 && !/^[\d.,:%+-]+$/.test(t) && el.scrollHeight > lh * 2.5) {
          res.text_squish.push("wrap:" + t.slice(0, 16));
        }
      }

      // 2) 버튼 적정 크기 (28px 미만 극소 / 72px 초과 대왕 버튼)
      const btns = Array.from(document.querySelectorAll("button, [role='button'], .btn")).slice(0, 120);
      for (const b of btns) {
        const st = getComputedStyle(b);
        if (st.display === "none" || st.visibility === "hidden") continue;
        const r = b.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) continue;
        const lbl = (b.innerText || b.getAttribute("aria-label") || "").trim().replace(/\s+/g, " ").slice(0, 18);
        if (!lbl) continue;
        if (r.height < 28) res.bad_button_size.push(`small(${Math.round(r.height)}px):${lbl}`);
        else if (r.height > 72 && lbl.length < 24) res.bad_button_size.push(`giant(${Math.round(r.height)}px):${lbl}`);
      }

      // 3) 오와열(격자 정렬) 일치 — 같은 줄 형제 카드/버튼 높이 편차 > 14px
      const grids = Array.from(document.querySelectorAll(".grid, [class*='grid'], .tabs, .tabbar")).slice(0, 40);
      for (const g of grids) {
        const kids = Array.from(g.children).filter(c => {
          const st = getComputedStyle(c);
          const rc = c.getBoundingClientRect();
          return st.display !== "none" && rc.width > 0 && rc.height > 0;
        });
        if (kids.length < 2) continue;
        const rows = {};
        for (const k of kids) {
          const rc = k.getBoundingClientRect();
          const rowKey = Math.round(rc.top / 10);
          (rows[rowKey] = rows[rowKey] || []).push(rc.height);
        }
        for (const hs of Object.values(rows)) {
          if (hs.length >= 2 && (Math.max(...hs) - Math.min(...hs)) > 14) {
            res.grid_misalign.push(`${Math.round(Math.min(...hs))}~${Math.round(Math.max(...hs))}px`);
            break;
          }
        }
      }

      // 5) 세로 스크롤 먹통 검사
      // qa-miss-20261223111543-ABS: 주 스크롤러가 <main> 인 앱(교번앱)은 window 기준으로 재면 오탐이다.
      // main 이 overflowY auto/scroll 이면 main 을 스크롤러로 보고 잰다.
      const _mainEl = document.querySelector('main');
      const _useMain = !!_mainEl && (() => { const s = getComputedStyle(_mainEl); return s.overflowY === 'auto' || s.overflowY === 'scroll'; })();
      const _scEl = _useMain ? _mainEl : document.scrollingElement || document.documentElement;
      const sh = _scEl.scrollHeight;
      const ch = _scEl.clientHeight || window.innerHeight || 844;
      if (sh > ch + 24) {
        const sOy = getComputedStyle(_scEl).overflowY;
        if (sOy === "hidden" || sOy === "clip") {
          res.scroll_locked = true;
          res.scroll_detail = `overflowY=${sOy} ${_scEl.tagName.toLowerCase()} scrollHeight=${sh} clientHeight=${ch}`;
        } else {
          const y0 = _scEl.scrollTop;
          try { _scEl.scrollTo({top: y0 + 120, behavior: "instant"}); } catch(e) { _scEl.scrollTop = y0 + 120; }
          const y1 = _scEl.scrollTop;
          try { _scEl.scrollTo({top: y0, behavior: "instant"}); } catch(e) { _scEl.scrollTop = y0; }
          if (y1 <= y0) {
            res.scroll_locked = true;
            res.scroll_detail = `${_scEl.tagName.toLowerCase()} scrollHeight=${sh} clientHeight=${ch} scrollTop=${y0}->${y1}`;
          }
        }
      }
      for (const k of ["raw_iso_date", "text_squish", "bad_button_size", "grid_misalign", "jinri_contamination", "study_link_warns", "invest_contradictions", "zero_price_bugs"]) {
        res[k] = Array.from(new Set(res[k])).slice(0, 6);
      }
      return res;
    }
    """
    try:
        return page.evaluate(js, [preset_name, AUTO_PATTERNS_V1]) or {"enabled": True}
    except Exception as e:
        return {"enabled": True, "error": str(e).splitlines()[0][:80]}


def run_deep_qa(route="/music-app", force=False, preset=None):
    from playwright.sync_api import sync_playwright
    preset_name, preset_cfg = resolve_preset(preset or route)
    route = preset_cfg["route"]
    overflow_max = preset_cfg["overflow_max_px"]
    cache = {}
    if CACHE_PATH.exists():
        try:
            cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    now = time.time()
    code_mt = _latest_code_mtime(route)
    ent = cache.get(route)
    if not force and ent and (now - ent.get("ts", 0)) < TTL_SEC and code_mt <= ent.get("code_mtime", 0):
        write_receipt(preset_name or route, route, "PASS_3DAY_CACHED", ent.get("ts", now),
                      ent.get("buttons_tested", 0) or 0)
        print(json.dumps({"route": route, "status": "SKIP_3DAY_PASS", "passed_at": ent.get("ts_str")}, ensure_ascii=False, indent=2))
        return

    url = f"http://127.0.0.1:8082{route}"
    # qa-miss-20261218121011: 없는 경로나 주소 오기를 그대로 열면 404 화면을 검사해
    # "화면 스크립트 오류 · 요청 4xx/5xx" 가짜 놓친버그를 찍었다. 먼저 열리는지 본다.
    _st = _route_status(url)
    if _st == 0 or _st >= 400:
        _hint = ""
        if "://" in route or route.startswith("/http"):
            _hint = " — 주소가 아니라 경로(예: /work-app/index.html)로 넘긴다"
        print(json.dumps({
            "preset": preset_name,
            "route": route,
            "status": "ROUTE_NOT_FOUND",
            "http_status": _st,
            "note": "이 경로가 열리지 않아 검사하지 않았다(가짜 오류·티켓을 만들지 않음)" + _hint,
        }, ensure_ascii=False, indent=2))
        return
    _qa_t0 = time.time(); _qa_marks = {}
    console_errs, page_errs, http_fails = [], [], []
    thumb_404s = []  # 261218 qa-miss-20261218001826: 유튜브 썸네일 404 는 화면이 onerror 로 다음 규격에 폴백한다
    net_fails = []   # 261218 qa-miss-20261218072326: 일시적 net::ERR_* (재시작·끊김)
    clicked, click_fails = [], []
    skip_pressable = 0  # qa-miss-20261219175049: 가려져 건너뛴 버튼 수(조용히 사라지지 않게)
    skipped_labels = []
    skip_moving = 0   # 261218 qa-miss-20261218081526: 움직여서 좌표를 못 잡아 건너뛴 버튼 수
    ui_q = None  # 261221-QA-PATTERN1 공통 UI 결함 5종 결과
    ui_abs = None  # 261223-CORE-035 지우님 UI 절대 검수 6대 기준 결과
    overlay_intercepts = []  # 투명 오버레이 클릭 가로채기 적발 목록

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        # 261217-GB09: 오류 수집기는 위쪽 _attach_error_listeners 한 곳으로 합쳤다(여정 검수와 공용).
        _attach_error_listeners(page, console_errs, page_errs, http_fails, thumb_404s, net_fails)

        try:
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
        except Exception:
            # 261219-POPUP1: 부하가 클 때 첫 열기가 15초를 넘겨 검수 전체가 죽었다. 한 번만 다시 연다.
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(800)
        # 261219-POPUP1: 검수 중 다른 작업이 화면 묶음을 갈아 끼우면 옛 묶음 주소가 404가 돼
        # 빈 화면을 검사하게 된다. 그때만 한 번 새로 불러와 실제 화면으로 검사한다(전체 재실행 방지).
        if any("mw-app-" in h and "404" in h for h in http_fails):
            console_errs.clear(); page_errs.clear(); http_fails.clear(); net_fails.clear()
            page.reload(wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(800)

        # 261217-136 (제안 186): PIN 잠금 화면이면 클릭 0건을 PASS 로 오판하지 않고 BLOCKED_BY_PIN 으로 보고한다.
        pin_locked = _pin_locked(page)
        if pin_locked:
            overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
            browser.close()
            cache[route] = {
                "ts": now,
                "ts_str": time.strftime("%Y-%m-%d %H:%M"),
                "code_mtime": code_mt,
                "status": "BLOCKED_BY_PIN",
            }
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({
                "preset": preset_name,
                "route": route,
                "status": "BLOCKED_BY_PIN",
                "pin_locked": True,
                "overflow_px": overflow,
                "overflow_max_px": overflow_max,
                "overflow_ok": overflow <= overflow_max,
                "buttons_tested": 0,
                "note": "PIN 잠금 화면이라 자동 클릭 검수 불가 — 사람 확인 필요",
            }, ensure_ascii=False, indent=2))
            return

        overflow = page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
        _qa_marks["goto_ms"] = int((time.time()-_qa_t0)*1000)
        # 261218 qa-miss: 음악 프리셋은 탭 6개를 먼저 훑어 탭 뒤 오류를 잡는다.
        tab_q = (_study_tab_sweep(page, console_errs, page_errs, http_fails) if preset_name == "study"
                 else _music_tab_sweep(page, console_errs, page_errs, http_fails, net_fails) if preset_name == "music"
                 else _invest_tab_sweep(page, console_errs, page_errs, http_fails, net_fails) if preset_name == "invest"
                 else _workapp_tab_sweep(page, console_errs, page_errs, http_fails) if preset_name == "work-app"
                 else _collab_tab_sweep(page, console_errs, page_errs, http_fails) if preset_name == "collab"
                 else _shift_tab_sweep(page, console_errs, page_errs, http_fails) if preset_name == "shift"
                 else None)
        # qa-miss-20261223072237: study 탭 안에서 잡은 투명 오버레이도 전체 목록에 합친다.
        if isinstance(tab_q, dict) and tab_q.get("overlay_intercepts"):
            overlay_intercepts.extend(tab_q["overlay_intercepts"])
        # qa-miss-20261218161109: 투자 탭 훑기 뒤(버튼 클릭·net 재확인)에 새로 쌓인 오류를 가리기 위한 지점.
        _invest_after_sweep = (len(console_errs), len(page_errs), len(http_fails)) if preset_name == "invest" else None
        # qa-miss-20261218193318: 음악 탭 훑기 뒤(버튼 클릭·홈 복귀)에 새로 쌓인 오류를 탭 몫으로 귀속.
        _music_after_sweep = (len(console_errs), len(page_errs), len(http_fails)) if preset_name == "music" else None
        _qa_marks["tabs_ms"] = int((time.time()-_qa_t0)*1000)
        btns = page.locator("button, [role='tab'], nav a")  # qa-miss-20261219170259: 아래 JS 번호와 같은 전체 목록이어야 nth가 어긋나지 않는다
        # 261219-POPUP1: 화면 밖 버튼까지 하나씩 재면 부하가 클 때 버튼마다 수백ms씩 쌓인다.
        # 한 번의 조회로 화면 안 버튼 번호만 골라 그 버튼만 누른다.
        try:
            _idx = page.evaluate("""() => { const all=[...document.querySelectorAll("button, [role='tab'], nav a")];
              const out=[]; all.forEach((e,i)=>{ const r=e.getBoundingClientRect(); const st=getComputedStyle(e);
                if(st.display!=="none" && st.visibility!=="hidden" && r.width>=4 && r.height>0 && r.x>=0 && r.y>=0 && r.x<390 && r.y<844)
                  out.push([i, (e.innerText||e.getAttribute("aria-label")||"").trim().replace(/\\s+/g," ").slice(0,24)]); });
              return out; }""")
            _all = btns.count()
            _pairs = [(i,l) for i,l in (_idx or []) if i < _all][:25]
            _idx = [i for i,l in _pairs]
            _labels = dict(_pairs)
        except Exception:
            _idx = list(range(min(btns.count(), 25)))
            _labels = {}
        for i in _idx:
            # 261219-POPUP1: 미리 받은 이름이 있으면 조회 없이 바로 눌러 본다.
            if i in _labels:
                lbl = _labels[i] or f"btn#{i}"
                # qa-miss-20261219174124: 빠른 길은 한 번만 눌러 보고 실패로 세어
                # invest 의 '6·시스템 정상·검색'처럼 움직이거나 가려진 버튼을 헛실패로 남겼다.
                # 느린 길과 같은 순서(재시도→좌표 클릭)를 거친 뒤에만 실패로 센다.
                # 앞 버튼을 눌러 화면이 바뀌면 미리 잰 번호의 버튼이 가려지거나 사라진다.
                # 지금 실제로 눌리는 자리인지 먼저 보고, 아니면 실패가 아니라 건너뛴다.
                try:
                    _pressable = page.evaluate("""(i) => { const e=[...document.querySelectorAll("button, [role='tab'], nav a")][i];
                      if(!e) return {ok: false, overlay: "", self_modal: false}; const r=e.getBoundingClientRect(); const st=getComputedStyle(e);
                      if(st.display==="none"||st.visibility==="hidden"||r.width<4||r.height<=0) return {ok: false, overlay: "", self_modal: false};
                      const cx=r.x+r.width/2, cy=r.y+r.height/2;
                      if(cx<0||cy<0||cx>=390||cy>=844) return {ok: false, overlay: "", self_modal: false};
                      const t=document.elementFromPoint(cx,cy);
                      if(t && (t===e || e.contains(t))) return {ok: true, overlay: "", self_modal: false};
                      if(t) {
                        const _modal = t.closest('.ds-sheet.on, .ds-sheet, [role="dialog"], [aria-modal="true"]');
                        if(_modal) {
                          return {ok: false, overlay: "", self_modal: true};
                        }
                        const tst=getComputedStyle(t); const tr=t.getBoundingClientRect();
                        const transparent = parseFloat(tst.opacity) === 0 || tst.backgroundColor === "rgba(0, 0, 0, 0)" || tst.backgroundColor === "transparent";
                        if(transparent && tr.width >= 195 && tr.height >= 420) {
                          return {ok: false, overlay: t.tagName + (t.id ? "#" + t.id : "") + (t.className ? "." + String(t.className).split(" ")[0] : ""), self_modal: false};
                        }
                      }
                      return {ok: false, overlay: "", self_modal: false}; }""", i)
                    if isinstance(_pressable, dict) and _pressable.get("self_modal"):
                        # 261223-CORE-062: QA가 클릭해 연 디자인 시트(.ds-sheet.on) / 모달 닫고(.22s 전환 대기) 재측정
                        try:
                            page.evaluate("""() => {
                              const closeBtn = document.querySelector('.ds-sheet.on [data-ds-close], .ds-sheet.on .ds-close, .ds-sheet.on .close, [role="dialog"] [aria-label*="닫기"]');
                              if (closeBtn) closeBtn.click();
                            }""")
                            page.keyboard.press("Escape")
                            page.wait_for_timeout(280)
                            _pressable = page.evaluate("""(i) => { const e=[...document.querySelectorAll("button, [role='tab'], nav a")][i];
                              if(!e) return {ok: false, overlay: "", self_modal: true}; const r=e.getBoundingClientRect();
                              const cx=r.x+r.width/2, cy=r.y+r.height/2;
                              const t=document.elementFromPoint(cx,cy);
                              if(t && (t===e || e.contains(t))) return {ok: true, overlay: "", self_modal: false};
                              if(t) {
                                if(t.closest('.ds-sheet.on, .ds-sheet, [role="dialog"], [aria-modal="true"]')) {
                                  return {ok: false, overlay: "", self_modal: true};
                                }
                                const tst=getComputedStyle(t); const tr=t.getBoundingClientRect();
                                const transparent = parseFloat(tst.opacity) === 0 || tst.backgroundColor === "rgba(0, 0, 0, 0)" || tst.backgroundColor === "transparent";
                                if(transparent && tr.width >= 195 && tr.height >= 420) {
                                  return {ok: false, overlay: t.tagName + (t.id ? "#" + t.id : "") + (t.className ? "." + String(t.className).split(" ")[0] : ""), self_modal: false};
                                }
                              }
                              return {ok: false, overlay: "", self_modal: true}; }""", i)
                        except Exception:
                            pass
                except Exception:
                    _pressable = {"ok": True, "overlay": "", "self_modal": False}
                if not (_pressable.get("ok") if isinstance(_pressable, dict) else _pressable):
                    _ov = _pressable.get("overlay", "") if isinstance(_pressable, dict) else ""
                    if _ov and QA_PATTERN_GATE_V1:
                        overlay_intercepts.append(f"{lbl}@{_ov}")
                    skip_pressable += 1
                    skipped_labels.append(lbl)
                    continue
                _ok = False
                _err = ""
                for _attempt in range(2):
                    try:
                        btns.nth(i).click(timeout=900, force=True)
                        _ok = True
                        break
                    except Exception as e:
                        _err = str(e).splitlines()[0][:45] if str(e) else "click timeout"
                        page.wait_for_timeout(200)
                if not _ok:
                    try:
                        _b = btns.nth(i).bounding_box(timeout=600)
                    except Exception:
                        _b = None
                    if _b and _b.get("width", 0) >= 4 and 0 <= _b["x"] < 390 and 0 <= _b["y"] < 844:
                        try:
                            page.mouse.click(_b["x"] + _b["width"] / 2, _b["y"] + _b["height"] / 2)
                            _ok = True
                        except Exception as e:
                            _err = str(e).splitlines()[0][:45] if str(e) else _err
                if _ok:
                    page.wait_for_timeout(50)
                    clicked.append(lbl)
                else:
                    click_fails.append(f"{lbl}: {_err}")
                continue
            try:
                el = btns.nth(i)
                try:
                    box = el.bounding_box(timeout=200)
                except Exception:
                    # 계속 움직이는 요소(이퀄라이저 막대 등)는 위치가 잡히지 않는다.
                    # 실제로 눌리지도 않으므로 실패가 아니라 '건너뜀'으로 센다(261215-86).
                    continue
                if not box or box["x"] < 0 or box["y"] < 0 or box["x"] >= 390 or box["y"] >= 844 or box["width"] < 4:
                    continue
                try:
                    lbl = (el.inner_text(timeout=200) or el.get_attribute("aria-label", timeout=200) or f"btn#{i}").strip().replace("\n", " ")[:24]
                except Exception:
                    try:
                        lbl = (el.get_attribute("aria-label", timeout=200) or el.text_content(timeout=200) or f"btn#{i}").strip().replace("\n", " ")[:24]
                    except Exception:
                        lbl = f"btn#{i}"
                _lbl_saved = lbl
                # 계속 움직이는 요소(접기 토글 등)는 is_enabled 조회 자체가 타임아웃한다.
                # 그건 '클릭 실패'가 아니므로 건너뛰지 말고 아래 클릭 시도로 넘긴다(261218 qa-miss).
                try:
                    if not el.is_enabled(timeout=200):
                        continue
                except Exception:
                    pass
                try:
                    el.scroll_into_view_if_needed(timeout=500)
                except Exception:
                    pass
                # 실제로 누를 수 있는 자리인지 본다(2026-12-14 why5_qa_and_hotreload).
                # bounding_box 는 "보이는" 요소에도 값을 주지만, 모달·오버레이가 위를 덮고 있으면
                # 클릭은 그 위 요소로 간다. 그때 실패로 세면 숨은 모달 헛경보가 된다.
                try:
                    b2 = el.bounding_box(timeout=200)
                    if b2:
                        cx = int(b2["x"] + b2["width"] / 2)
                        cy = int(b2["y"] + b2["height"] / 2)
                        covered = page.evaluate(
                            """([x, y]) => {
                                const t = document.elementFromPoint(x, y);
                                if (!t) return 'none';
                                return t.tagName + '|' + (t.id || '') + '|' + (t.className || '').toString().slice(0, 40);
                            }""",
                            [cx, cy],
                        )
                        if covered == 'none':
                            continue
                except Exception:
                    pass
                try:
                    el.click(timeout=900)
                except Exception:
                    # 이퀄라이저 막대처럼 계속 움직이는 요소는 playwright 가 "안정될 때까지" 기다리다
                    # 타임아웃한다. 실제로는 눌리므로 강제 클릭으로 한 번 더 시도한다.
                    # 261218 qa-miss: 강제 클릭도 애니메이션 중 타임아웃하면 0.2초 뒤 한 번 더.
                    try:
                        el.click(timeout=900, force=True)
                    except Exception:
                        page.wait_for_timeout(200)
                        try:
                            el.click(timeout=700, force=True)
                        except Exception:
                            # 261218 qa-miss-20261218020127: 세 번 다 타임아웃이면 마지막으로
                            # 좌표로 직접 누른다(요소가 움직여 playwright 안정화 대기가 끝나지 않을 때).
                            # 261218 qa-miss-20261218081526: 계속 움직이는 요소(이퀄라이저 등)는
                            # bounding_box 조회 자체가 타임아웃한다 → 잠깐 쉬고 3번까지 다시 재 본다.
                            # 그래도 좌표를 못 잡으면 '누를 수 없는 요소'로 건너뛴다(실패 아님).
                            _b = None
                            for _try in range(3):
                                try:
                                    _b = el.bounding_box(timeout=600)
                                except Exception:
                                    _b = None
                                if _b and _b.get("width", 0) >= 4:
                                    break
                                page.wait_for_timeout(150)
                            if _b and _b.get("width", 0) >= 4:
                                page.mouse.click(_b["x"] + _b["width"] / 2, _b["y"] + _b["height"] / 2)
                            else:
                                skip_moving += 1
                                continue
                page.wait_for_timeout(50)
                clicked.append(lbl or f"btn#{i}")
            except Exception as e:
                click_fails.append(f"{lbl if 'lbl' in locals() else f'btn#{i}'}: {str(e).splitlines()[0][:45]}")
        try:
            _snap = page.locator("body").aria_snapshot(timeout=2500) or ""
        except Exception:
            _snap = ""
        try:
            _title = page.title()
        except Exception:
            _title = ""
        snap_text = "# " + _title + "\n" + _snap
        snap_path, snap_md5 = "", ""
        try:
            SNAP_DIR.mkdir(parents=True, exist_ok=True)
            _sp = SNAP_DIR / ((preset_name or route.strip("/").replace("/", "_")) + ".txt")
            _sp.write_text(snap_text[:40000], encoding="utf-8")
            snap_path = str(_sp)
            snap_md5 = hashlib.md5(snap_text.encode("utf-8", "ignore")).hexdigest()
        except Exception:
            pass
        ui_q = _common_ui_patterns(page)  # 261221-QA-PATTERN1
        ui_abs = _ui_absolute_criteria(page, preset_name or "")  # 261223-CORE-035
        browser.close()
        _qa_marks["buttons_ms"] = int((time.time()-_qa_t0)*1000)

    music_q = _check_music_quality() if "music" in route else None
    mq_errs = 0
    if music_q:
        # 261217-52: 바로 아래 주석대로 가사 없음(no_lyrics)은 곡 수집 범위 문제라 검수 실패로 세지 않는다.
        # (합계에 넣고 있어 music 프리셋이 늘 ISSUES_FOUND 였다 — 1990곡이면 영원히 실패)
        mq_errs = sum(music_q.get(k, 0) for k in ("bad_audio_count", "no_video_count", "bad_meta_count", "bad_sync_count"))

    # 261218 qa-miss-20261218072326: net::ERR_* 로 실패한 주소를 한 번 더 불러 본다.
    # 지금 200 이면 대시보드 재시작 중 순간 끊김이었으므로 오류로 세지 않는다(net_transient).
    # 아직 실패하면 진짜 오류이므로 console_errs 에 넣는다.
    net_transient = []
    if net_fails:
        import urllib.request as _urq
        import time as _time
        _seen = []
        for _nu in net_fails:
            if _nu in _seen:
                continue
            _seen.append(_nu)
            # 261218 qa-miss-20261218090816: 대시보드 재시작(09:07:52) 중에는 한 번의
            # 재확인으로는 200 을 못 받았다(재시작 창 1~2초). 재시작이 끝날 시간을
            # 주려고 재확인을 최대 4번, 1.5초 간격으로 해 본다.
            _st = 0
            for _try in range(3):
                try:
                    _rq = _urq.urlopen(_nu, timeout=3)
                    _st = getattr(_rq, "status", 200)
                    _rq.close()
                except Exception as _ue:
                    _st = int(getattr(_ue, "code", 0) or 0)
                if 0 < _st < 400:
                    break
                if 400 <= _st < 500:
                    break  # 261219-POPUP1: 4xx는 확정 응답이라 기다려도 안 바뀐다
                if _try < 2:
                    _time.sleep(0.8)
            if 0 < _st < 400:
                net_transient.append(_nu.split("/")[-1][:60])
            else:
                console_errs.append("net error @ " + _nu.split("/")[-1][:60])
    if preset_name == "invest" and tab_q is not None and _invest_after_sweep is not None:
        _invest_late_attribute(tab_q, console_errs, page_errs, http_fails, _invest_after_sweep)
    if preset_name == "music" and tab_q is not None and _music_after_sweep is not None:
        _music_late_attribute(tab_q, console_errs, page_errs, http_fails, _music_after_sweep)
    # qa-miss-20261222003916: 과목 탭에서만 보이는 공통 UI 결함을 홈 결과에 합친다.
    if isinstance(tab_q, dict) and tab_q.get("tab_ui"):
        for _k, _v in tab_q["tab_ui"].items():
            _old_v = ui_q.get(_k)
            if isinstance(_old_v, list) and _v:
                ui_q[_k] = list(dict.fromkeys(list(_old_v) + list(_v)))[:6]
    ui_errs = _ui_pattern_errs(ui_q)  # 261221-QA-PATTERN1
    ui_warns, ui_warn_keys = _ui_pattern_warns(ui_q)
    abs_hard_fails = []
    if QA_PATTERN_GATE_V1 and isinstance(ui_abs, dict) and ui_abs.get("enabled"):
        if ui_abs.get("empty_body"):
            abs_hard_fails.append("빈 본문(가짜완료)")
        if ui_abs.get("scroll_locked"):
            abs_hard_fails.append("세로 스크롤 먹통")
        if ui_abs.get("raw_iso_date"):
            abs_hard_fails.append("ISO 날짜 생문자열 노출")
        if ui_abs.get("jinri_contamination"):
            abs_hard_fails.append("진리 1493제 과목 오염")
        if AUTO_PATTERNS_V1 and ui_abs.get("invest_contradictions"):
            abs_hard_fails.append("종목 동일 수치 모순(" + ",".join(ui_abs["invest_contradictions"][:2]) + ")")
        if AUTO_PATTERNS_V1 and ui_abs.get("zero_price_bugs"):
            abs_hard_fails.append("0.00 오표시(" + ",".join(ui_abs["zero_price_bugs"][:2]) + ")")
        if overlay_intercepts:
            abs_hard_fails.append("투명 오버레이 클릭 가로채기")
        for _wk in ("text_squish", "bad_button_size", "grid_misalign", "study_link_warns"):
            if ui_abs.get(_wk):
                ui_warns += len(ui_abs[_wk])
                ui_warn_keys.append(_wk)
    err_total = len(click_fails) + len(console_errs) + len(page_errs) + len(http_fails) + mq_errs + len((tab_q or {}).get("problems") or []) + ui_errs + len(abs_hard_fails)  # qa-miss-20261220183138: 탭 문제만 있어도 통과 캐시 금지
    overflow_ok = overflow <= overflow_max
    if err_total == 0 and overflow_ok:
        cache[route] = {"ts": now, "ts_str": time.strftime("%Y-%m-%d %H:%M"), "code_mtime": code_mt,
                        "buttons_tested": len(clicked)}
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        write_receipt(preset_name or route, route, "PASS_3DAY_CACHED", now, len(clicked), snap_md5, snap_path)

    # 261215-86: 검수에서 실제로 걸린 것을 qa_miss_log 에 남기고 프리셋 체크 추가 티켓을 자동 발행한다.
    # 가사 없음(no_lyrics)은 곡 수집 범위 문제라 별도 티켓(261215-85)이 맡으므로 여기서 세지 않는다.
    hard = {k: v for k, v in (music_q or {}).items()
            if k in ("bad_audio_count", "no_video_count", "bad_meta_count", "bad_sync_count")
            and isinstance(v, int) and v > 0}
    miss_parts = []
    if tab_q and tab_q.get("problems"):
        miss_parts.extend(tab_q["problems"])
    if not overflow_ok:
        miss_parts.append("가로스크롤 넘침")
    if click_fails:
        # 261218 qa-miss-20261218020127: 어느 버튼이 왜 실패했는지 이름을 남긴다(다음 사람이 바로 찾게).
        _cl = ", ".join(str(x).split(":")[0][:18] for x in click_fails[:3])
        miss_parts.append("버튼 클릭 실패" + (("(" + _cl + ")") if _cl else ""))
    if console_errs or page_errs:
        miss_parts.append("화면 스크립트 오류")
    if http_fails:
        miss_parts.append("요청 4xx/5xx")
    if ui_errs:  # 261221-QA-PATTERN1: 이미지 404 는 실패로 남긴다
        miss_parts.append("공통UI 이미지404")
    if abs_hard_fails:
        miss_parts.extend(abs_hard_fails)
    if hard:
        miss_parts.append("음악 품질 " + ",".join(sorted(hard)))
    miss_result = None
    if miss_parts:
        try:
            miss_result = log_qa_miss(preset_name or route, " · ".join(miss_parts))
        except Exception as _e:
            miss_result = {"error": str(_e)}

    report = {
        "preset": preset_name,
        "route": route,
        "status": "PASS_3DAY_CACHED" if (err_total == 0 and overflow_ok) else "ISSUES_FOUND",
        "overflow_px": overflow,
        "overflow_max_px": overflow_max,
        "overflow_ok": overflow_ok,
        "buttons_tested": len(clicked),
        # qa-miss-20261219175049: shift '등록하러 가기·‹·›'처럼 이름으로 다시 확인할 수 있게
        # 실제로 눌린 버튼 이름을 남긴다. 건너뛴 수는 따로 세어 조용한 누락을 막는다.
        "clicked_labels": clicked[:25],
        "click_skipped_pressable": skip_pressable,
        "click_skipped_labels": skipped_labels[:25],
        "click_fails": click_fails[:5],
        "console_errors": list(dict.fromkeys(console_errs))[:5],
        "page_errors": list(dict.fromkeys(page_errs))[:5],
        "http_4xx_5xx": list(dict.fromkeys(http_fails))[:5],
        "thumb_404_ignored": list(dict.fromkeys(thumb_404s))[:5],
        "net_transient": net_transient[:5],
        "thumb_404_count": len(thumb_404s),
        "click_skipped_moving": skip_moving,
        "music_quality": music_q,
        "music_tabs": tab_q if preset_name == "music" else None,
        "invest_tabs": tab_q if preset_name == "invest" else None,
        "workapp_tabs": tab_q if preset_name == "work-app" else None,
        "collab_tabs": tab_q if preset_name == "collab" else None,
        "study_tabs": tab_q if preset_name == "study" else None,  # qa-miss-20261220214106
        "shift_tabs": tab_q if preset_name == "shift" else None,  # qa-miss-20261220201546
        "ui_patterns": ui_q,  # 261221-QA-PATTERN1
        "ui_absolute": ui_abs,  # 261223-CORE-035
        "overlay_intercepts": overlay_intercepts[:5],
        "ui_errs": ui_errs + len(abs_hard_fails),
        "ui_warns": ui_warns,
        "ui_warn_keys": ui_warn_keys,
        "miss_log": miss_result,
        "snapshot": snap_path,
        "snapshot_md5": snap_md5,
        "qa_timing_ms": {**_qa_marks, "total_ms": int((time.time()-_qa_t0)*1000)},
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))

# ══════════════════════════════════════════════════════════════════════════
# 261217-GB09 여정 검수(journey) — 화면을 '누르는 순서'로 검사한다.
#
# Approxima 같은 자연어 여정 실행기를 통째로 들이지 않고, 이미 있는 Playwright +
# 이 스크립트에 여정 3개를 붙였다. 새 파일·새 서비스·새 비밀값이 늘지 않는다.
#  - music     : 검색 → 재생 → 가사
#  - dashboard : 홈 오늘 카드 → 바로가기 → 뉴스
#  - shift     : 첫 방문 안내 닫기 → 홈 오늘 → 오늘 버튼 → 달력 오늘 칸
# ══════════════════════════════════════════════════════════════════════════

BASE_URL = "http://127.0.0.1:8082"
JOURNEY_SHOTS_DIR = Path("/home/fred9303/.hermes/local_queue/백로그_큐/증거/261217-GB09")
JOURNEY_RECEIPT_DIR = RECEIPT_DIR
# 비밀값 규칙(261217-GB09):
#  1) 여정은 127.0.0.1:8082 의 인증 없는 읽기 경로만 쓴다. 로그인·PIN 화면이 나오면 뚫지 않고 멈춘다.
#  2) 코드·티켓·로그·증거에 비밀값을 적지 않는다. 필요하면 qa_secret() 이 환경변수나
#     ~/.hermes/.env(600)에서만 읽고, 값은 인쇄하지 않는다.
#  3) 화면에 비밀값이 채워진 상태면 스크린샷을 찍지 않는다(_safe_shot).
SECRET_ENV_FILE = Path(os.environ.get("QA_ENV_FILE", str(Path.home() / ".hermes" / ".env")))
_SECRET_PATTERNS = [
    r"(?:password|passwd|pwd)\s*=\s*['\"][^'\"]{3,}['\"]",
    r"\bpin\s*=\s*['\"]\d{4,}['\"]",
    r"Bearer\s+[A-Za-z0-9_\-\.]{16,}",
    r"\bpk_[a-z0-9]{16,}",
    r"\bAKIA[0-9A-Z]{12,}",
    r"\b(?:ghp|gho|ghs)_[A-Za-z0-9]{20,}",
    r"\bxox[baprs]-[A-Za-z0-9\-]{10,}",
    r"\bsk-[A-Za-z0-9]{20,}",
]


def qa_secret(name):
    """비밀값을 환경변수나 ~/.hermes/.env 에서만 가져온다. 값은 밖으로 내보내지 않는다.

    지금 여정 3개는 비밀값을 쓰지 않는다(인증 없는 읽기 경로).
    나중에 로그인이 필요한 여정을 붙일 때도 이 함수 밖으로 값이 새지 않게 쓴다.
    """
    val = os.environ.get(name) or ""
    if not val:
        try:
            if SECRET_ENV_FILE.exists():
                for line in SECRET_ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    if k.strip() == name:
                        val = v.strip().strip('"').strip("'")
                        break
        except Exception:
            val = ""
    return val


def secret_scan(paths):
    """코드·문서에 비밀값이 박혀 있는지 검사한다(261217-GB09 3단 검증의 grep 단계).

    값이 걸리면 값 자체는 출력하지 않고 파일:줄:종류만 알린다.
    """
    hits, checked = [], []
    for p in paths:
        p = Path(p)
        if not p.is_file():
            continue
        checked.append(str(p))
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for pat in _SECRET_PATTERNS:
                if re.search(pat, line):
                    hits.append({"file": p.name, "line": i, "kind": pat.split("\\b")[-1][:18]})
                    break
    env_note = {"path": str(SECRET_ENV_FILE), "exists": SECRET_ENV_FILE.exists()}
    if env_note["exists"]:
        try:
            env_note["mode"] = oct(SECRET_ENV_FILE.stat().st_mode & 0o777)
            env_note["private"] = (SECRET_ENV_FILE.stat().st_mode & 0o077) == 0
        except Exception:
            env_note["mode"] = "?"
    return {"status": "CLEAN" if not hits else "SECRET_FOUND", "hits": hits[:10],
            "files_checked": len(checked), "env_file": env_note}


def _secret_state(page):
    """화면에 비밀값이 '채워져' 있는지만 본다. 값은 읽지 않는다."""
    try:
        return page.evaluate(
            """() => {
              var filled = 0, visible = 0;
              document.querySelectorAll('input[type="password"]').forEach(function(el){
                var r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) visible++;
                if (el.value && String(el.value).length) filled++;
              });
              return {filled: filled, visible: visible};
            }"""
        )
    except Exception:
        return {"filled": 0, "visible": 0}


def _safe_shot(page, path, rec):
    """비밀값이 채워진 화면은 찍지 않는다. 찍었으면 경로를 돌려준다."""
    st = _secret_state(page)
    if st.get("filled"):
        rec.setdefault("shots_skipped", []).append("비밀값 채워짐 — 캡처 안 함")
        return None
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), full_page=False)
        return str(path)
    except Exception as e:
        rec.setdefault("shot_errors", []).append(str(e).splitlines()[0][:80])
        return None


def _jwait(page, js, timeout_ms=12000, poll=250):
    """화면 상태가 될 때까지 기다린다. 걸린 시간(초)을 같이 돌려준다."""
    t0 = time.time()
    end = t0 + timeout_ms / 1000.0
    val = None
    while time.time() < end:
        try:
            val = page.evaluate(js)
            if val:
                return True, round(time.time() - t0, 2), val
        except Exception:
            val = None
        page.wait_for_timeout(poll)
    return False, round(time.time() - t0, 2), val


def _jclick(page, selector, check_js=None, label=""):
    """사람처럼 누르되, 막히면 강제 클릭 → 화면 안 버튼 직접 누르기 순으로 시도한다.

    교번앱은 첫 방문 안내(#diaGuideOv)가 화면을 덮어 일반 클릭이 오버레이로 간다.
    그래서 '눌렀다'가 아니라 '눌러서 화면이 바뀌었다'를 check_js 로 확인한다(261217-GB09 실측).
    """
    def _ok():
        if not check_js:
            return True
        try:
            return bool(page.evaluate(check_js))
        except Exception:
            return False

    for how, kw in (("click", {"timeout": 2500}), ("force", {"timeout": 1500, "force": True})):
        try:
            page.locator(selector).first.click(**kw)
            page.wait_for_timeout(300)
            if _ok():
                return True, how
        except Exception:
            continue
    try:
        hit = page.evaluate("(s)=>{var e=document.querySelector(s); if(!e) return false; e.click(); return true;}", selector)
        page.wait_for_timeout(400)
        if hit and _ok():
            return True, "js"
    except Exception:
        pass
    return False, (label or selector) + " 못 누름"


def _step(steps, name, ok, secs, detail=""):
    steps.append({"step": name, "ok": bool(ok), "secs": round(float(secs), 2), "detail": str(detail)[:220]})
    return bool(ok)


def _lyrics_probe_terms(limit=2):
    """가사가 실제로 있는 곡 이름을 가사 캐시에서 골라 검색어로 쓴다.

    검색으로 나온 곡은 가사가 없을 때가 많아(캐시 256곡/보관 1,826곡), 첫 곡만 보면
    '가사가 글자로 그려지는지'를 확인하지 못한다. 캐시에 있는 곡을 하나 골라 한 번 더 본다.
    """
    terms = []
    try:
        d = json.loads(Path("/mnt/nas_10tb/music/cache/lyrics_cache.json").read_text(encoding="utf-8", errors="ignore"))
        for e in (d if isinstance(d, list) else []):
            if not isinstance(e, dict):
                continue
            data = e.get("data")
            if not (isinstance(data, dict) and data.get("synced")):
                continue
            a = str(e.get("artist") or "").strip()
            t = str(e.get("title") or "").strip()
            if a and t and 2 < len(t) < 40 and not re.search(r"[가-힣]{12,}", t):
                terms.append(f"{a} {t}"[:40])
            if len(terms) >= limit:
                break
    except Exception:
        return []
    return terms


def _music_search(page, term, timeout_ms=15000):
    """검색어를 넣고 결과 줄이 뜰 때까지 기다린다. 결과 곡 수를 돌려준다."""
    try:
        page.fill("#qInput", term)
        page.press("#qInput", "Enter")
    except Exception:
        return 0
    _jwait(page, "()=>document.querySelectorAll('[data-act=\"play\"]').length", timeout_ms=timeout_ms)
    return page.locator('[data-act="play"]').count()


PLAYING_JS = ("()=>{var a=document.querySelectorAll('audio'); for (var i=0;i<a.length;i++){"
             " if(a[i] && !a[i].paused && a[i].currentTime>0) return Math.round(a[i].currentTime);} return 0;}")


def _music_play_first(page, timeout_ms=15000):
    """첫 결과를 눌러 실제로 소리가 나는지(오디오 currentTime>0) 본다.

    검색으로 처음 듣는 곡은 서버가 받아 오는 동안 첫 요청이 404 로 떨어지고 앱이 다시 받는다.
    그래서 15초를 기다려도 소리가 안 나면 한 번 더 눌러 본다(사람도 안 나면 다시 누른다).
    """
    ok, how = _jclick(page, '[data-act="play"]', None, "첫 곡 듣기")
    playing, secs, val = _jwait(page, PLAYING_JS, timeout_ms=timeout_ms)
    if not playing:
        ok2, how2 = _jclick(page, '[data-act="play"]', None, "첫 곡 다시 듣기")
        p2, s2, v2 = _jwait(page, PLAYING_JS, timeout_ms=8000)
        playing, val, secs, how = (playing or p2), (val or v2), secs + s2, how + ("+다시누름" if ok2 else "")
    now = page.evaluate("()=>{var e=document.getElementById('mTitle');return e?e.innerText.trim():''}")
    return (ok and playing), how, now, val, secs


def _music_open_lyrics(page, attempts=3):
    """큰 플레이어를 열고 '가사 보기'로 넘어가며, 가사 글자가 실제로 그려지는지 본다.

    돌려주는 값: (찾은가사, 시도곡수, 마지막 안내문, 누른방법)
    """
    how = ""
    ok, how = _jclick(page, "#mOpen", "()=>{var f=document.getElementById('full');return !!(f&&/open/.test(f.className))}", "플레이어 열기")
    empty_note, lyrics = "", ""
    tried = 0
    for i in range(attempts):
        if i:
            _jclick(page, "#fNext", None, "다음 곡")
            page.wait_for_timeout(1200)
        _jclick(page, "#fLyricsBtn", "()=>{var e=document.getElementById('fLyr');return !!(e&&/open/.test(e.className))}", "가사 보기")
        _jwait(
            page,
            """()=>{var e=document.getElementById('fLyrBody'); if(!e) return 0; var t=(e.innerText||'').trim();
                 if (/가사가 없어요|찾을 수 없어요/.test(t)) return 1; if (t.length>=20) return 2; return 0;}""",
            timeout_ms=6000)
        tried += 1
        txt = page.evaluate("()=>{var e=document.getElementById('fLyrBody');return e?(e.innerText||'').trim():''}")
        if txt and not re.search(r"가사가 없어요|찾을 수 없어요", txt) and len(txt) >= 20:
            lyrics = txt
            break
        empty_note = txt.replace("\n", " ")[:60] or empty_note
    return lyrics, tried, empty_note, how


def _journey_music(page, steps, shots, tag, rec):
    """음악앱: 검색 → 재생 → 가사. (가사가 없는 곡은 캐시에 있는 곡으로 한 번 더 확인)"""
    t = time.time()
    page.goto(BASE_URL + "/music-app", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_timeout(1600)
    ok_open = ("MuseWave" in page.title()) and page.locator("#tabbar").count() > 0
    _step(steps, "앱 열림", ok_open, time.time() - t, page.title())
    shots("01_home")

    # 1) 검색 화면
    t = time.time()
    ok, how = _jclick(page, "#qInput", "()=>document.activeElement && document.activeElement.id==='qInput'", "검색창")
    _step(steps, "검색창 열기", ok, time.time() - t, how)

    # 2) 검색 결과 (앱 서버가 대신 찾으므로 최대 15초)
    t = time.time()
    n_res = _music_search(page, "아이유")
    _step(steps, "검색 결과", n_res > 0, time.time() - t, f"검색어 '아이유' · 결과 {n_res}곡")
    shots("02_results")

    # 3) 재생
    t = time.time()
    ok, how, now, audio_t, secs = _music_play_first(page)
    _step(steps, "재생", ok, time.time() - t, f"{how} · {now[:40] or '-'} · 오디오 {audio_t or 0}초 · {secs}초 대기")
    shots("03_playing")

    # 4) 가사
    t = time.time()
    lyrics, tried, empty_note, lhow = _music_open_lyrics(page, attempts=3)
    if not lyrics:
        # 검색 곡에 가사가 없으면, 가사 캐시에 있는 곡으로 한 번 더 (검색→재생→가사 그대로 다시)
        for term in _lyrics_probe_terms(2):
            _jclick(page, "#fBack", None, "플레이어 닫기")
            page.wait_for_timeout(500)
            if _music_search(page, term, timeout_ms=12000) <= 0:
                continue
            if not _music_play_first(page)[0]:
                continue
            lyrics, tried2, empty_note2, _ = _music_open_lyrics(page, attempts=1)
            tried += tried2
            empty_note = empty_note2 or empty_note
            if lyrics:
                now = page.evaluate("()=>{var e=document.getElementById('fTitle');return e?e.innerText.trim():''}")
                _step(steps, "가사(가사 있는 곡으로 재확인)", True, 0, f"검색어 '{term}' → 가사 {len(lyrics)}자")
                break
    _step(steps, "가사", bool(lyrics) or bool(empty_note), time.time() - t,
          ("가사 " + str(len(lyrics)) + "자: " + lyrics.replace("\n", " / ")[:80]) if lyrics
          else (f"{tried}곡 모두 '가사가 없어요' 안내(정상 응답·가사 데이터 없음): {empty_note}"))
    shots("04_lyrics")

def _journey_dashboard(page, steps, shots, tag, rec):
    """대시보드 홈: 오늘 카드가 실제로 채워지는지 → 바로가기 → 뉴스. 인증 없이 읽기만 한다."""
    t = time.time()
    page.goto(BASE_URL + "/", wait_until="domcontentloaded", timeout=25000)
    page.wait_for_timeout(2000)
    ok_open = ("HERMES" in page.title()) and page.evaluate(
        "()=>{var e=document.getElementById('tab-home');return !!(e&&e.className.indexOf('active')>=0)}")
    _step(steps, "홈 열림", ok_open, time.time() - t, page.title())
    shots("01_home")

    # 1) '오늘' 카드가 실제 자료 시각으로 채워지는지.
    #    숨은 카드에도 "불러오는 중입니다"가 남아 있어 본문 전체로 보면 영원히 로딩으로 읽힌다
    #    (261217-GB09 실측: 타점·모닝브리핑·차트·교재·시세 카드가 display:none 안에 문구를 갖고 있음).
    t = time.time()
    got, secs, val = _jwait(
        page,
        "()=>{var NL=String.fromCharCode(10);var ls=(document.body.innerText||'').split(NL);for(var i=0;i<ls.length;i++){if(ls[i].indexOf('저장 자료 표시 기준')>=0)return ls[i].slice(0,70);}return 0;}",
        timeout_ms=20000, poll=200)
    home_loading = page.evaluate(
        "()=>{var e=document.getElementById('tab-home');var t=e?e.innerText:'';return t.indexOf('조회하는 중')>=0||t.indexOf('불러오고 있어요')>=0;}")
    _step(steps, "오늘 카드 로드", got and not home_loading, time.time() - t,
          f"{val or '-'} · {secs}초 · 홈 로딩문구 남음={home_loading}")
    shots("02_today")

    # 2) 바로가기 카드가 실제로 보이는지
    t = time.time()
    n = page.evaluate(
        "()=>{var c=0;Array.from(document.querySelectorAll('#tab-home *')).forEach(function(e){var s=e.innerText||'';if(s.indexOf('열기')>=0&&s.length<12)c++;});return c;}")
    _step(steps, "바로가기 카드", n >= 3, time.time() - t, f"열기 카드 {n}개")

    # 3) 뉴스 화면
    t = time.time()
    ok, how = _jclick(page, "nav button:has-text('뉴스')",
                      "()=>{var b=document.body.innerText||'';return b.indexOf('핵심 뉴스')>=0||b.indexOf('뉴스 흐름')>=0;}",
                      "뉴스 탭")
    got, secs, val = _jwait(page, "()=>{var b=document.body.innerText||'';return b.indexOf('핵심 뉴스')>=0||b.indexOf('뉴스 흐름')>=0;}", timeout_ms=12000)
    _step(steps, "뉴스 화면", ok and got, time.time() - t, f"{how} · {secs}초")
    shots("03_news")

    # 4) 비밀값 노출 점검 — 홈에는 채워진 비밀칸이 없어야 한다.
    t = time.time()
    st = _secret_state(page)
    _step(steps, "비밀값 채워짐 없음", st.get("filled", 0) == 0, time.time() - t,
          f"password 칸 보임 {st.get('visible',0)}개 · 채워짐 {st.get('filled',0)}개")


SHIFT_BADGE_KEYWORDS = ["주1","주2","야간","비번","휴","휴1","휴2","S","대기1","퐁당휴"]
SHIFT_BADGE_CLASSES = {"주1":"k-day","주2":"k-day","야간":"k-night","비번":"k-rest","휴":"k-d2","휴1":"k-off","휴2":"k-off","S":"k-standby","대기1":"k-d1","퐁당휴":"k-off"}
def _shift_badge_qa(page):
    """교번 달력 배지 검수패턴: 글자잘림·색대비·범례불일치·빈칸·시간/DIA누락·홈배지·메모점·~숫자."""
    js = """() => {
      const bad=[]; const allowed=new Set(ALLOWED); const cls=CLS;
      const legend=[...document.querySelectorAll('#pane-cal .legend .bdg')].map(e=>e.innerText.trim()).join(' ');
      ALLOWED.forEach(k=>{if(!legend.includes(k))bad.push('범례누락:'+k)});
      const lum=c=>{const m=c.match(/\\d+(\\.\\d+)?/g).map(Number);const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(m[0])+.7152*f(m[1])+.0722*f(m[2])};
      document.querySelectorAll('#days .day:not(.empty)').forEach((d,i)=>{
        const b=d.querySelector('.bdg'), dn=d.querySelector('.dn');
        if(!dn||!dn.innerText.trim())bad.push('날짜빈칸:'+i);
        if(!b||!b.innerText.trim()){bad.push('배지빈칸:'+(dn?dn.innerText:i));return}
        const t=b.innerText.trim();
        if(!allowed.has(t))bad.push('모르는배지:'+t);
        if(cls[t]&&!b.classList.contains(cls[t]))bad.push('범례색불일치:'+t);
        if(b.scrollWidth>b.clientWidth+1||b.scrollHeight>b.clientHeight+2)bad.push('글자잘림:'+t);
        const cs=getComputedStyle(b), ratio=(Math.max(lum(cs.color),lum(cs.backgroundColor))+.05)/(Math.min(lum(cs.color),lum(cs.backgroundColor))+.05);
        if(ratio<3)bad.push('색대비:'+t+ratio.toFixed(1));
        const tm=d.querySelector('.tm'), sc=d.querySelector('.sc');
        if((t==='주1'||t==='주2'||t==='야간')&&(!tm||!/^\\d{1,2}:\\d{2}$/.test(tm.innerText.trim())))bad.push('시간누락:'+dn.innerText+t);
        if((t==='주1'||t==='주2'||t==='야간')&&(!sc||!/^\\d{2}DIA$/.test(sc.innerText.trim())))bad.push('DIA누락:'+dn.innerText+t);
        if(t==='비번'&&sc&&sc.innerText.trim()&&!/^~\\d+$/.test(sc.innerText.trim()))bad.push('비번표시:'+sc.innerText.trim());
        const memo=d.querySelector('.memo2'), dot=d.querySelector('.memo-dot');
        if(memo&&memo.innerText.trim()&&!dot)bad.push('메모점누락:'+dn.innerText);
        if(dot&&(!memo||!memo.innerText.trim()))bad.push('메모점만있음:'+dn.innerText);
      });
      if(document.querySelector('nav button[data-p="home"] .wl-nav-dot'))bad.push('홈생활배지남음');
      const nav=[...document.querySelectorAll('nav button')].map(b=>b.innerText.trim());
      if(nav.join(',')!=='홈,달력,2호선,식사,집계,더보기')bad.push('상위6탭불일치:'+nav.join(','));
      const body=document.body.innerText;
      ['기념일 · D-day','생활체크','놓침 '].forEach(k=>{if(body.includes(k))bad.push('제거문구남음:'+k)});
      return {bad:bad.slice(0,20),cells:document.querySelectorAll('#days .day:not(.empty)').length,legend};
    }"""
    import json as _json
    js = js.replace('ALLOWED', _json.dumps(SHIFT_BADGE_KEYWORDS, ensure_ascii=False)).replace('CLS', _json.dumps(SHIFT_BADGE_CLASSES, ensure_ascii=False))
    return page.evaluate(js)

def _journey_shift(page, steps, shots, tag, rec):
    """교번앱: 첫 방문 안내 닫기 → 홈 오늘 → 오늘 버튼 → 달력 오늘 칸."""
    t = time.time()
    page.goto(BASE_URL + "/shift-app", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_timeout(1600)
    ok_open = ("교번표" in page.title()) and page.locator("nav button[data-p]").count() == 6
    _step(steps, "앱 열림", ok_open, time.time() - t, page.title())
    shots("01_open")

    # 1) 첫 방문 안내(다이아 노선 그림) — 이걸 안 닫으면 아래 클릭이 전부 안내에 먹힌다.
    t = time.time()
    GUIDE_UP = "()=>{var g=document.getElementById('diaGuideOv');return !!g&&g.getBoundingClientRect().width>0;}"
    had = page.evaluate(GUIDE_UP)
    if had:
        for _ in range(4):
            if not page.evaluate(GUIDE_UP):
                break
            page.evaluate(
                "()=>{var g=document.getElementById('diaGuideOv');if(!g)return;"
                "var b=Array.from(g.querySelectorAll('button')).filter(function(x){var t=x.innerText||'';return t.indexOf('확인했어요')>=0||t.indexOf('다음')>=0;});"
                "if(b.length)b[b.length-1].click();}")
            page.wait_for_timeout(500)
    closed = not page.evaluate(GUIDE_UP)
    _step(steps, "첫 방문 안내 닫기", closed, time.time() - t, "안내 있었음" if had else "안내 없음")
    shots("02_after_guide")

    # 1-1) 첫 실행 '내 교번 등록' 창 — 이 기기에 내 정보가 없으면 화면을 덮는다.
    #      사람은 여기에 이름을 넣고 '등록하고 시작하기'를 누른다. 검수도 같은 길로 지나가되,
    #      사번은 비워 둔다(사번이 있으면 서버 shift_dia.db 로 올라가므로 남의 기록을 건드린다).
    t = time.time()
    ONB_UP = "()=>{var g=document.getElementById('onboardOv');return !!g&&g.getBoundingClientRect().width>0;}"
    onb = page.evaluate(ONB_UP)
    onb_done = True
    if onb:
        try:
            # 261219-1121: 오버레이 안 칸으로 한정하고, 닫힘을 확인하며 재시도한다.
            page.fill("#onboardOv #onbName", "화면검수")
            onb_done = False
            for _try in range(3):
                _jclick(page, "#onboardOv #onbSave", None, "등록하고 시작하기")
                onb_done, _, _ = _jwait(page, "()=>{var g=document.getElementById('onboardOv');return !g||g.getBoundingClientRect().width===0;}", timeout_ms=2500)
                if onb_done:
                    break
                page.evaluate("()=>{var b=document.querySelector('#onboardOv #onbSave'); if(b)b.click();}")
        except Exception:
            onb_done = False
    _step(steps, "내 교번 등록 창", onb_done, time.time() - t,
          ("등록 창 있었음 → 이름만 넣고 통과(사번 비움)" if onb else "등록 창 없음(이미 등록된 기기)"))
    # 화면 아래 안내 토스트가 있으면 닫아 사진을 가리지 않게 한다(사람도 닫는다).
    page.evaluate("()=>{var tw=document.querySelector('.toast,#toast');if(!tw)return;"
                  "var b=Array.from(tw.querySelectorAll('button')).filter(function(x){return (x.innerText||'').trim()==='닫기';});"
                  "if(b.length)b[0].click();}")
    page.wait_for_timeout(400)
    shots("02b_after_onboard")

    # 2) 홈 화면 오늘 칸
    t = time.time()
    home = page.evaluate(
        "()=>{var NL=String.fromCharCode(10);var on=document.querySelector('nav button.on');var c=document.querySelector('.today');"
        "return {pane:on?on.innerText.trim():'',today:c?c.innerText.split(NL).join('/'):''};}")
    # 등록 뒤에는 탭 이름에 알림 숫자가 붙는다(예: "홈4"). 앞 글자로 판정한다.
    _step(steps, "홈 오늘 칸", str(home.get("pane") or "").startswith("홈") and bool(home.get("today")), time.time() - t,
          f"화면={home.get('pane')} · 오늘={home.get('today') or '없음'}")
    shots("03_home_today")

    # 3) 오늘 버튼
    t = time.time()
    ok, how = _jclick(page, "#btnToday",
                      "()=>{var on=document.querySelector('nav button.on');return !!(on&&on.innerText.trim().indexOf('홈')===0)}",
                      "오늘 버튼")
    _step(steps, "오늘 버튼", ok, time.time() - t, how)

    # 4) 달력 화면 + 오늘 칸
    t = time.time()
    ok, how = _jclick(page, "nav button[data-p='cal']",
                      "()=>{var on=document.querySelector('nav button.on');return !!(on&&on.innerText.trim().indexOf('달력')===0)}",
                      "달력 탭")
    page.wait_for_timeout(800)
    cal = page.evaluate(
        "()=>{var NL=String.fromCharCode(10);var c=document.querySelector('.day.today');"
        "return {today:c?c.innerText.split(NL).join('/'):'',cells:document.querySelectorAll('.day').length,"
        "shifts:document.querySelectorAll('.day .sc2,.day .bdg').length};}")
    _step(steps, "달력 오늘 칸", ok and bool(cal.get("today")) and cal.get("cells", 0) >= 20,
          time.time() - t, f"{how} · 칸 {cal.get('cells')}개 · 근무표시 {cal.get('shifts')}개 · 오늘={cal.get('today') or '없음'}")
    shots("04_calendar")
    t = time.time()
    bq = _shift_badge_qa(page)
    _step(steps, '달력 배지 검수패턴', not bq.get('bad'), time.time() - t, '칸 %s개 · 범례=%s · 문제=%s' % (bq.get('cells'), bq.get('legend'), bq.get('bad') or '없음'))

JOURNEYS = {
    "music": {"route": "/music-app", "label": "음악앱 검색→재생→가사", "fn": _journey_music},
    "dashboard": {"route": "/", "label": "대시보드 홈 오늘 여정", "fn": _journey_dashboard},
    "shift": {"route": "/shift-app", "label": "교번앱 오늘 화면", "fn": _journey_shift},
}
VIEWPORTS = {"mobile": {"width": 390, "height": 844}, "pc": {"width": 1280, "height": 800}}


def run_journey(name, viewport="mobile", shots_dir=None):
    """여정 하나를 한 화면 크기에서 실제로 돌린다. 단계별 통과/실패·근거·스크린샷을 돌려준다."""
    from playwright.sync_api import sync_playwright
    if name not in JOURNEYS:
        raise SystemExit(f"여정 이름이 없습니다: {name} (있는 것: {', '.join(JOURNEYS)})")
    cfg = JOURNEYS[name]
    vp = VIEWPORTS.get(viewport, VIEWPORTS["mobile"])
    out_dir = Path(shots_dir) if shots_dir else JOURNEY_SHOTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = f"{name}_{viewport}"
    steps, console_errs, page_errs, http_fails = [], [], [], []
    rec = {"journey": name, "label": cfg["label"], "route": cfg["route"], "viewport": viewport,
           "vp": vp, "shots": [], "steps": steps}
    started = time.time()

    def shots(suffix):
        # 화면 아래 안내 토스트가 사진을 가리면 사람이 보는 화면과 달라진다 — 닫고 찍는다.
        try:
            page.evaluate("()=>{document.querySelectorAll('.toast,[class*=toast]').forEach(function(t){"
                          "var b=Array.from(t.querySelectorAll('button')).filter(function(x){return (x.innerText||'').trim()==='닫기';});"
                          "if(b.length)b[0].click();});}")
            page.wait_for_timeout(150)
        except Exception:
            pass
        p = out_dir / f"{tag}_{suffix}.png"
        got = _safe_shot(page, p, rec)
        if got:
            rec["shots"].append(got)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport=vp)
        page = ctx.new_page()
        _attach_error_listeners(page, console_errs, page_errs, http_fails)
        try:
            cfg["fn"](page, steps, shots, tag, rec)
        except Exception as e:
            _step(steps, "여정 중단", False, 0, str(e).splitlines()[0][:160])
        finally:
            browser.close()

    errs = {"console": list(dict.fromkeys(console_errs))[:6],
            "page": list(dict.fromkeys(page_errs))[:6],
            "http": list(dict.fromkeys(http_fails))[:6]}
    # 261217-GB09 실측: 검색으로 처음 듣는 곡은 서버가 아직 안 받아 둔 상태라
    # /api/audio/stream 이 404 를 먼저 내고, music.html 이 handlePlayFail→startStream 으로
    # 다시 받아 재생한다(미리 받기 warm=1 도 같은 404). 소리가 실제로 났을 때만 이 404 를 뺀다.
    # 재생이 실패했으면 그대로 오류로 남겨 FAIL 이 된다.
    played = any(s["step"] in ("재생", "가사(가사 있는 곡으로 재확인)") and s["ok"] for s in steps)
    stream_404 = [h for h in http_fails if "/api/audio/stream" in h]
    stream_console = [c for c in console_errs if "stream?id=" in c and "404" in c]
    if played and stream_404:
        for h in stream_404:
            if h in http_fails:
                http_fails.remove(h)
        for c in stream_console:
            if c in console_errs:
                console_errs.remove(c)
        rec["stream_warm_404"] = {"count": len(stream_404), "note": "재생 성공 뒤 폴백으로 받은 404(미리받기 포함)",
                                  "samples": list(dict.fromkeys(stream_404))[:2]}
    errs = {"console": list(dict.fromkeys(console_errs))[:6],
            "page": list(dict.fromkeys(page_errs))[:6],
            "http": list(dict.fromkeys(http_fails))[:6]}
    n_err = len(console_errs) + len(page_errs) + len(http_fails)
    failed = [s for s in steps if not s["ok"]]
    rec["errors"] = errs
    rec["status"] = "PASS" if (not failed and n_err == 0) else "FAIL"
    rec["failed_steps"] = [s["step"] for s in failed]
    rec["total_secs"] = round(time.time() - started, 2)
    try:
        write_receipt("journey_" + tag, cfg["route"], rec["status"], time.time(), len(steps))
    except Exception:
        pass
    return rec


UI6_ISO_RAW_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b")
UI6_VIEWPORTS = (
    ("mobile_390", 390, 844),
    ("ipad_768", 768, 1024),
    ("ipad_1024", 1024, 768),
)


def _ui6_enabled() -> bool:
    """QA_UI6_V1=0 이면 31탄 UI6 런타임/정적 검수를 즉시 롤백(비활성)한다."""
    return str(os.environ.get("QA_UI6_V1", "1")).strip().lower() not in ("0", "false", "no", "off")


def _ui6_atomic_write_json(path: Path, data: dict) -> None:
    import fcntl
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.parent / f".{path.name}.lock"
    with lock.open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_name, path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def static_fallback_check(html_path: Path) -> dict:
    """Playwright 미설치 환경에서도 즉시 동작하는 0토큰 UI6 정적 보조 검사."""
    if not _ui6_enabled():
        return {"ok": True, "skipped": True, "reason": "QA_UI6_V1=0"}
    if not html_path.exists():
        return {"ok": False, "error": f"missing:{html_path}"}
    txt = html_path.read_text(encoding="utf-8", errors="replace")
    raw_iso_hits = UI6_ISO_RAW_RE.findall(txt)
    has_locked_scroll = bool(
        re.search(r"(?:html|body)\s*\{[^}]*overflow\s*:\s*hidden", txt, flags=re.IGNORECASE | re.DOTALL)
    )
    return {
        "mode": "static_fallback",
        "html": str(html_path),
        "raw_iso_count": len(raw_iso_hits),
        "raw_iso_samples": raw_iso_hits[:5],
        "has_body_overflow_hidden": has_locked_scroll,
        "ok": (len(raw_iso_hits) == 0 and not has_locked_scroll),
    }


def run_ui6_runtime_qa(url: str, max_btn_h: float = 44.0, min_btn_h: float = 36.0) -> dict:
    """31탄 Playwright UI 6대 절대 기준 런타임 검수 (390px·768px·1024px)."""
    if not _ui6_enabled():
        return {"ok": True, "skipped": True, "reason": "QA_UI6_V1=0"}

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "playwright_not_installed", "hint": "use static_fallback_check"}

    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        _sys_pw = Path("/home/fred9303/.cache/ms-playwright")
        if _sys_pw.exists():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_sys_pw)

    report = {"mode": "ui6_runtime", "url": url, "viewports": {}, "console_errors": [], "http_404s": [], "ok": True}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for label, w, h in UI6_VIEWPORTS:
                page = browser.new_page(viewport={"width": w, "height": h})
                console_errs = []
                http_404s = []
                page.on("console", lambda msg: console_errs.append(msg.text) if msg.type == "error" else None)
                if AUTO_PATTERNS_V1:
                    page.on("response", lambda r: http_404s.append(f"{r.status} {r.url.split('8082')[-1][:60]}") if r.status >= 400 and not _is_yt_thumb_404("", r.url) else None)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(400)

                # 1. 가로 스크롤 0px & 세로 스크롤(scrollY) 검증
                scroll_res = page.evaluate(
                    """() => {
                      const doc = document.documentElement;
                      const hOverflow = doc.scrollWidth > window.innerWidth + 1;
                      const canScroll = doc.scrollHeight > window.innerHeight + 10;
                      const beforeY = window.scrollY;
                      if (canScroll) window.scrollTo({top: 200, behavior: "instant"});
                      const afterY = window.scrollY;
                      window.scrollTo({top: beforeY, behavior: "instant"});
                      return { hOverflow, scrollWidth: doc.scrollWidth, innerWidth: window.innerWidth, canScroll, movedY: afterY - beforeY };
                    }"""
                )

                # 2. 버튼 높이(36~44px) & 오와열 & 투명 오버레이(elementFromPoint) 가로채기
                btn_res = page.evaluate(
                    """([minH, maxH]) => {
                      const els = Array.from(document.querySelectorAll("button, [role='button'], nav a")).slice(0, 40);
                      const oversized = [];
                      const blocked = [];
                      const clickableIdx = [];
                      els.forEach((el, idx) => {
                        const cs = window.getComputedStyle(el);
                        if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) === 0) return;
                        const r = el.getBoundingClientRect();
                        if (r.width < 12 || r.height < 12) return;
                        if (r.height > maxH || r.height < minH) {
                          oversized.push({ text: (el.innerText || "").trim().slice(0, 20), h: Math.round(r.height) });
                        }
                        const cx = r.left + r.width / 2;
                        const cy = r.top + r.height / 2;
                        if (cx >= 0 && cy >= 0 && cx < window.innerWidth && cy < window.innerHeight) {
                          const topEl = document.elementFromPoint(cx, cy);
                          if (topEl && topEl !== el && !el.contains(topEl)) {
                            blocked.push({ text: (el.innerText || "").trim().slice(0, 20), blocker: topEl.tagName });
                          } else if (clickableIdx.length < 3 && el.tagName === "BUTTON") {
                            clickableIdx.push(idx);
                          }
                        }
                      });
                      const grids = Array.from(document.querySelectorAll(".grid, [class*='grid'], .tabs, .tabbar")).slice(0, 30);
                      const misalign = [];
                      for (const g of grids) {
                        const kids = Array.from(g.children).filter(c => {
                          const st = getComputedStyle(c);
                          const rc = c.getBoundingClientRect();
                          return st.display !== "none" && rc.width > 0 && rc.height > 0;
                        });
                        if (kids.length < 2) continue;
                        const rows = {};
                        for (const k of kids) {
                          const rc = k.getBoundingClientRect();
                          const rowKey = Math.round(rc.top / 10);
                          (rows[rowKey] = rows[rowKey] || []).push(rc.height);
                        }
                        for (const hs of Object.values(rows)) {
                          if (hs.length >= 2 && (Math.max(...hs) - Math.min(...hs)) > 14) {
                            misalign.push(`${Math.round(Math.min(...hs))}~${Math.round(Math.max(...hs))}px`);
                            break;
                          }
                        }
                      }
                      return { oversized: oversized.slice(0, 10), blocked: blocked.slice(0, 10), misalign: misalign.slice(0, 6), clickableIdx };
                    }""",
                    [min_btn_h, max_btn_h],
                )

                # 2b. 실제 클릭 변화 점검(최대 3개 버튼)
                click_checked = 0
                click_changed = 0
                for idx in (btn_res.get("clickableIdx") or [])[:3]:
                    try:
                        before_sig = page.evaluate(
                            """(i) => {
                              const el = document.querySelectorAll("button, [role='button'], nav a")[i];
                              return el ? [location.href, (document.body.innerText || "").length, el.className, el.getAttribute("aria-selected"), el.getAttribute("aria-pressed")].join("|") : "";
                            }""",
                            idx,
                        )
                        page.locator("button, [role='button'], nav a").nth(idx).click(timeout=1200)
                        page.wait_for_timeout(120)
                        after_sig = page.evaluate(
                            """(i) => {
                              const el = document.querySelectorAll("button, [role='button'], nav a")[i];
                              return el ? [location.href, (document.body.innerText || "").length, el.className, el.getAttribute("aria-selected"), el.getAttribute("aria-pressed")].join("|") : "";
                            }""",
                            idx,
                        )
                        click_checked += 1
                        if after_sig != before_sig:
                            click_changed += 1
                    except Exception:
                        click_checked += 1

                # 3. ISO 풀타임 날짜 생문자열 노출 & 글자 넘침
                text_res = page.evaluate(
                    """() => {
                      const bodyText = document.body.innerText || "";
                      const isoMatches = bodyText.match(/\\b\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d+)?(?:Z|[+-]\\d{2}:?\\d{2})?\\b/g) || [];
                      const overflows = [];
                      document.querySelectorAll("h1,h2,h3,p,span,td,div").forEach((el) => {
                        if (el.children.length > 0) return;
                        if (el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0) {
                          overflows.push((el.innerText || "").trim().slice(0, 24));
                        }
                      });
                      return { isoCount: isoMatches.length, isoSamples: isoMatches.slice(0, 5), textOverflowCount: overflows.length, overflowSamples: overflows.slice(0, 5) };
                    }"""
                )

                vp_fail = []
                if scroll_res["hOverflow"]:
                    vp_fail.append(f"h_overflow:{scroll_res['scrollWidth']}>{scroll_res['innerWidth']}")
                if scroll_res["canScroll"] and scroll_res["movedY"] <= 0:
                    vp_fail.append("scroll_locked")
                if btn_res["blocked"]:
                    vp_fail.append(f"blocked_buttons:{len(btn_res['blocked'])}")
                if btn_res["oversized"]:
                    vp_fail.append(f"oversized_buttons:{len(btn_res['oversized'])}")
                if btn_res["misalign"]:
                    vp_fail.append(f"grid_misalign:{len(btn_res['misalign'])}")
                if text_res["isoCount"] > 0:
                    vp_fail.append(f"raw_iso_date:{text_res['isoCount']}")
                if text_res["textOverflowCount"] > 0:
                    vp_fail.append(f"text_overflow:{text_res['textOverflowCount']}")
                if console_errs:
                    vp_fail.append(f"console_errors:{len(console_errs)}")
                if AUTO_PATTERNS_V1 and http_404s:
                    vp_fail.append(f"http_404s:{len(http_404s)}")

                if vp_fail:
                    report["ok"] = False
                report["viewports"][label] = {
                    "ok": len(vp_fail) == 0,
                    "fails": vp_fail,
                    "scroll": scroll_res,
                    "buttons": {
                        "oversized": btn_res["oversized"],
                        "blocked": btn_res["blocked"],
                        "misalign": btn_res["misalign"],
                        "click_checked": click_checked,
                        "click_changed": click_changed,
                    },
                    "text": text_res,
                }
                report["console_errors"].extend(console_errs[:5])
                if AUTO_PATTERNS_V1:
                    report["http_404s"].extend(http_404s[:5])
                page.close()
        finally:
            browser.close()
    return report


# ══════════════════════════════════════════════════════════════════════════
# 261222-83 (261222-OSS-W2-QA): 완료 전 검수 — karpathy 범위외 수정 · ponytail 중복 스크립트
# ══════════════════════════════════════════════════════════════════════════

def _pre_done_enabled() -> bool:
    return str(os.environ.get("QA_PRE_DONE_V1", "1")).strip().lower() not in ("0", "false", "no", "off")


def _extract_ticket_allowed_files(ticket_path: Path) -> list:
    """티켓 마크다운의 files / target_file / 대상 파일 메타에서 허용 파일 목록을 추출한다."""
    if not ticket_path or not ticket_path.is_file():
        return []
    text = ticket_path.read_text(encoding="utf-8", errors="replace")
    found = []
    # 1) frontmatter 내 files / target_file / target_files
    fm = re.match(r"^---\s*\n(.*?)\n---", text, flags=re.DOTALL)
    if fm:
        for line in fm.group(1).splitlines():
            m = re.match(r"^(?:files|target_files?)\s*:\s*(.+)$", line.strip(), flags=re.IGNORECASE)
            if m:
                raw = m.group(1).strip().strip("[]'\"")
                for part in re.split(r"[,;\s]+", raw):
                    p = part.strip("`'\" ")
                    if p and ("." in p or "/" in p):
                        found.append(p)
    # 2) 본문의 '대상 파일:' 라인
    for m in re.finditer(r"^\s*[-*]?\s*대상\s*파일\s*:\s*(.+)$", text, flags=re.MULTILINE):
        for part in m.group(1).split(","):
            p = part.strip("`'\" \t")
            if p and not p.startswith("~") and ("." in p or "/" in p):
                found.append(p)
            elif p and ("." in p or "/" in p):
                found.append(p)
    return list(dict.fromkeys(found))


def _git_changed_files(repo_dir: Path, include_deleted: bool = False) -> tuple:
    """git status --porcelain 으로 변경된 파일 목록과(신규 추가 .py 목록)을 반환한다."""
    import subprocess
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "status", "--porcelain"],
            capture_output=True, text=True, timeout=8, check=False,
        )
        if proc.returncode != 0:
            return [], [], f"git_rc_{proc.returncode}"
    except Exception as e:
        return [], [], str(e)

    changed, added_py = [], []
    for raw in proc.stdout.splitlines():
        if len(raw) < 4:
            continue
        code = raw[:2]
        path_part = raw[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        path_part = path_part.strip('"')
        if not include_deleted and code.strip() == "D":
            continue
        changed.append(path_part)
        if path_part.endswith(".py") and ("?" in code or "A" in code):
            added_py.append(path_part)
    return changed, added_py, ""


def _path_matches_allowed(changed_path: str, allowed_list: list) -> bool:
    """변경 경로가 허용 목록의 경로(전체 또는 basename)와 일치하는지 판정한다."""
    c_norm = changed_path.replace("\\", "/").lstrip("./")
    c_name = Path(c_norm).name
    for allow in allowed_list:
        a_norm = str(allow).replace("\\", "/").lstrip("./")
        if not a_norm:
            continue
        if c_norm == a_norm or c_norm.endswith("/" + a_norm) or a_norm.endswith("/" + c_norm):
            return True
        if Path(a_norm).name == c_name and ("/" not in a_norm):
            return True
    return False


def check_karpathy_scope(allowed_files=None, changed_files=None, ticket_path=None, repo_dir=None) -> dict:
    """Karpathy 범위 외 수정 경고: 허용된 파일 목록 밖의 수정/추가가 있으면 경고한다."""
    if not _pre_done_enabled():
        return {"ok": True, "skipped": True, "reason": "QA_PRE_DONE_V1=0"}

    allowed = list(allowed_files or [])
    if ticket_path:
        allowed.extend(_extract_ticket_allowed_files(Path(ticket_path)))
    allowed = list(dict.fromkeys(str(x).strip() for x in allowed if str(x).strip()))

    repo = Path(repo_dir) if repo_dir else Path(__file__).resolve().parent
    git_err = ""
    if changed_files is None:
        changed, _, git_err = _git_changed_files(repo)
    else:
        changed = [str(x).strip() for x in changed_files if str(x).strip()]

    if git_err:
        return {"ok": True, "warn": False, "skipped": True, "reason": f"git_unavailable:{git_err}"}
    if not allowed:
        return {"ok": True, "warn": False, "skipped": True, "reason": "no_allowed_files", "changed_count": len(changed)}

    in_scope, out_of_scope = [], []
    for p in changed:
        if _path_matches_allowed(p, allowed):
            in_scope.append(p)
        else:
            out_of_scope.append(p)

    warn = len(out_of_scope) > 0
    msg = (
        f"범위 외 수정 {len(out_of_scope)}건 감지: {', '.join(out_of_scope[:5])}"
        if warn else f"허용 범위 내 변경만 존재 ({len(in_scope)}건)"
    )
    return {
        "ok": not warn,
        "warn": warn,
        "allowed": allowed,
        "changed_count": len(changed),
        "in_scope": in_scope,
        "out_of_scope": out_of_scope,
        "message": msg,
    }


_PONYTAIL_STOP_TOKENS = {
    "zero", "py", "check", "checker", "util", "utils", "helper", "helpers",
    "script", "scripts", "tool", "tools", "v2", "v3", "new", "my", "tmp", "test",
}
_PONYTAIL_GENERIC_FUNCS = {"main", "run", "cli", "parse_args", "setup", "help", "init"}


def _script_tokens(filename: str) -> set:
    stem = Path(filename).stem.lower()
    parts = [p for p in re.split(r"[^a-z0-9]+", stem) if p and p not in _PONYTAIL_STOP_TOKENS]
    return set(parts)


def _extract_public_funcs(py_path: Path) -> set:
    import ast
    if not py_path.is_file():
        return set()
    try:
        src = py_path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src)
        return {
            n.name for n in tree.body
            if isinstance(n, ast.FunctionDef)
            and not n.name.startswith("_")
            and n.name not in _PONYTAIL_GENERIC_FUNCS
        }
    except Exception:
        return set()


def _index_zero_utils(scripts_dir: Path) -> dict:
    """scripts_dir 내 기존 zero_*.py 유틸의 토큰·공용 함수 인덱스를 생성한다."""
    idx = {}
    if not scripts_dir.is_dir():
        return idx
    for p in sorted(scripts_dir.glob("zero_*.py")):
        if not p.is_file():
            continue
        idx[p.name] = {
            "path": str(p),
            "stem": p.stem.lower(),
            "tokens": _script_tokens(p.name),
            "funcs": _extract_public_funcs(p),
        }
    return idx


def check_ponytail_dup_scripts(candidate_files=None, scripts_dir=None, repo_dir=None) -> dict:
    """Ponytail 중복 스크립트 검사: 신규 스크립트가 기존 zero_* 유틸과 중복되는지 체크한다."""
    if not _pre_done_enabled():
        return {"ok": True, "skipped": True, "reason": "QA_PRE_DONE_V1=0"}

    sdir = Path(scripts_dir) if scripts_dir else Path(__file__).resolve().parent
    repo = Path(repo_dir) if repo_dir else sdir
    zero_idx = _index_zero_utils(sdir)

    if candidate_files is None:
        _, added_py, git_err = _git_changed_files(repo)
        if git_err:
            return {"ok": True, "warn": False, "skipped": True, "reason": f"git_unavailable:{git_err}"}
        candidates = added_py
    else:
        candidates = [str(x).strip() for x in candidate_files if str(x).strip().endswith(".py")]

    duplicates = []
    checked = []
    for cand in candidates:
        cpath = Path(cand)
        if not cpath.is_absolute():
            # repo 기준 또는 scripts_dir 기준 해석
            cpath = (repo / cand) if (repo / cand).exists() else (sdir / Path(cand).name)
        cname = cpath.name
        cstem = cpath.stem.lower()
        ctoks = _script_tokens(cname)
        cfuncs = _extract_public_funcs(cpath)
        checked.append(cname)

        for zname, zinfo in zero_idx.items():
            # 기존 zero_* 파일 자체를 가리키는 경우는 제외
            if cname == zname and cpath.resolve() == Path(zinfo["path"]).resolve():
                continue
            reasons = []
            zstem = zinfo["stem"]
            ztoks = zinfo["tokens"]
            if cstem == zstem or cstem == zstem.removeprefix("zero_") or (
                len(ctoks) >= 1 and ctoks == ztoks
            ):
                reasons.append("동일/유사 파일명")
            elif len(ctoks) >= 2 and len(ctoks & ztoks) >= 2:
                reasons.append(f"역할 토큰 중복({','.join(sorted(ctoks & ztoks))})")
            overlap_funcs = sorted(cfuncs & zinfo["funcs"])
            if overlap_funcs:
                reasons.append(f"공용 함수 중복({','.join(overlap_funcs[:3])})")
            if reasons:
                duplicates.append({
                    "file": str(cand),
                    "existing_zero_util": zname,
                    "reasons": reasons,
                })

    warn = len(duplicates) > 0
    msg = (
        f"기존 zero_* 유틸 중복 의심 {len(duplicates)}건: "
        + ", ".join(f"{Path(d['file']).name}↔{d['existing_zero_util']}" for d in duplicates[:3])
        if warn else f"신규 스크립트 {len(checked)}건 중 zero_* 중복 없음"
    )
    return {
        "ok": not warn,
        "warn": warn,
        "zero_utils_count": len(zero_idx),
        "checked_files": checked,
        "duplicates": duplicates,
        "message": msg,
    }


def run_pre_done_checks(
    ticket_path=None,
    allowed_files=None,
    changed_files=None,
    candidate_files=None,
    repo_dir=None,
    scripts_dir=None,
) -> dict:
    """완료 전 검수(karpathy 범위외 수정 + ponytail zero_* 중복 스크립트)."""
    scope = check_karpathy_scope(
        allowed_files=allowed_files,
        changed_files=changed_files,
        ticket_path=ticket_path,
        repo_dir=repo_dir,
    )
    ponytail = check_ponytail_dup_scripts(
        candidate_files=candidate_files,
        scripts_dir=scripts_dir,
        repo_dir=repo_dir,
    )
    warnings = []
    if scope.get("warn"):
        warnings.append(f"[karpathy_scope] {scope['message']}")
    if ponytail.get("warn"):
        warnings.append(f"[ponytail_dup] {ponytail['message']}")
    return {
        "mode": "pre_done_check",
        "ok": bool(scope.get("ok", True) and ponytail.get("ok", True)),
        "warnings": warnings,
        "karpathy_scope": scope,
        "ponytail_dup": ponytail,
    }


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    args = [a for a in sys.argv[1:] if a != "--force"]
    if "--help" in args or "-h" in args:
        # 261218 qa-miss-20261217233315: --help 를 주소(/--help)로 오인해 404 를 내고
        # '화면 스크립트 오류·요청 4xx/5xx' 가짜 놓친버그 티켓을 찍던 것을 막는다.
        print("사용법: app_deep_qa.py <프리셋|주소> [--force]")
        print("  --list-presets      프리셋 목록(JSON)")
        print("  --miss '<설명>'      qa_miss_log 에 기록 + 체크추가 티켓 발행")
        print("  --journey <이름|all> [--pc] [--shots 폴더]   여정 검수(261217-GB09)")
        print("     여정: " + ", ".join(f"{k}({v['label']})" for k, v in JOURNEYS.items()))
        print("  --secret-scan [파일...]  코드·문서에 비밀값이 박혔는지 검사")
        print("  --pre-done-check [--ticket <md>] [--files <a,b>] [--changed <c,d>] [--new-scripts <x.py>] [--strict]  완료 전 범위·중복 검사")
        print("  --url <URL> [--out <JSON>]   31탄 UI6 런타임 검수(390/768/1024px)")
        print("  --html <파일> [--out <JSON>]  31탄 UI6 정적 보조 검수")
        print("  프리셋: " + ", ".join(sorted(PRESETS)))
        sys.exit(0)
    if "--pre-done-check" in args:
        def _arg_val(flag):
            if flag in args:
                idx = args.index(flag)
                if idx + 1 < len(args) and not args[idx + 1].startswith("--"):
                    return args[idx + 1]
            return None
        def _csv_val(flag):
            v = _arg_val(flag)
            return [x.strip() for x in v.split(",") if x.strip()] if v else None
        _res = run_pre_done_checks(
            ticket_path=_arg_val("--ticket"),
            allowed_files=_csv_val("--files"),
            changed_files=_csv_val("--changed"),
            candidate_files=_csv_val("--new-scripts"),
            repo_dir=_arg_val("--repo"),
            scripts_dir=_arg_val("--scripts-dir"),
        )
        print(json.dumps(_res, ensure_ascii=False, indent=2))
        sys.exit(0 if (_res["ok"] or "--strict" not in args) else 2)
    if "--url" in args or "--html" in args:
        _out = None
        if "--out" in args:
            _oi = args.index("--out")
            if _oi + 1 < len(args):
                _out = Path(args[_oi + 1])
        if "--url" in args:
            _ui = args.index("--url")
            _u = args[_ui + 1] if _ui + 1 < len(args) else ""
            _res = run_ui6_runtime_qa(_u) if _u else {"ok": False, "error": "need_url"}
        else:
            _hi = args.index("--html")
            _hp = Path(args[_hi + 1]) if _hi + 1 < len(args) else Path("")
            _res = static_fallback_check(_hp) if str(_hp) else {"ok": False, "error": "need_html"}
        if _out is not None:
            _ui6_atomic_write_json(_out, _res)
        print(json.dumps(_res, ensure_ascii=False, indent=2))
        sys.exit(0 if _res.get("ok") else 2)
    if "--journey" in args:
        # 261217-GB09: 여정 검수 — 폰 눈확인 전에 누르는 순서대로 실행한다.
        i = args.index("--journey")
        jname = args[i + 1] if i + 1 < len(args) and not args[i + 1].startswith("-") else "all"
        names = list(JOURNEYS) if jname in ("all", "*") else [jname]
        bad = [n for n in names if n not in JOURNEYS]
        if bad:
            print(json.dumps({"mode": "journey", "error": f"없는 여정: {bad}",
                              "journeys": list(JOURNEYS)}, ensure_ascii=False))
            sys.exit(2)
        vps = ["mobile"] + (["pc"] if ("--pc" in sys.argv or "--both" in sys.argv) else [])
        sdir = None
        if "--shots" in args:
            k = args.index("--shots")
            sdir = args[k + 1] if k + 1 < len(args) else None
        reps = [run_journey(n, v, sdir) for n in names for v in vps]
        overall = "PASS" if all(r["status"] == "PASS" for r in reps) else "FAIL"
        print(json.dumps({
            "mode": "journey", "overall": overall,
            "summary": {r["journey"] + "_" + r["viewport"]: r["status"] for r in reps},
            "reports": reps,
        }, ensure_ascii=False, indent=1))
        sys.exit(0 if overall == "PASS" else 2)
    if "--secret-scan" in args:
        # 261217-GB09: 비밀값 미노출 grep 검사 — 걸린 값은 출력하지 않고 위치만 알린다.
        i = args.index("--secret-scan")
        extra = [a for a in args[i + 1:] if not a.startswith("-")]
        paths = [str(Path(__file__).resolve())] + extra
        res = secret_scan(paths)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        sys.exit(0 if res["status"] == "CLEAN" else 3)
    if "--sync-pain-patterns" in args:
        import done_exit_hard_gate as _dehg
        res = _dehg.sync_pain_patterns()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0)
    if "--list-presets" in args:
        print(json.dumps(PRESETS, ensure_ascii=False, indent=2))
    elif "--miss" in args:
        i = args.index("--miss")
        desc = args[i + 1] if i + 1 < len(args) else ""
        preset = args[0] if args and not args[0].startswith("-") else "music"
        print(json.dumps(log_qa_miss(preset, desc), ensure_ascii=False, indent=2))
    elif args and args[0] in ("all", "*"):
        # 261221-QA-PATTERN1: 'all' 은 가족앱 전체(PRESETS 전부)를 차례로 검사한다.
        import io as _io, contextlib as _cl
        _res = {}
        for _pn in PRESETS:
            _buf = _io.StringIO()
            try:
                with _cl.redirect_stdout(_buf):
                    run_deep_qa(PRESETS[_pn]["route"], force=True, preset=_pn)
                _rep = json.loads(_buf.getvalue() or "{}")
                _tq = _rep.get("shift_tabs") or _rep.get("study_tabs") or _rep.get("collab_tabs") \
                    or _rep.get("invest_tabs") or _rep.get("music_tabs") or _rep.get("workapp_tabs") or {}
                _res[_pn] = {"status": _rep.get("status"), "ui_errs": _rep.get("ui_errs"),
                             "ui_warns": _rep.get("ui_warns"),
                             "tab_problems": _tq.get("problems") or [],
                             "overflow_px": _rep.get("overflow_px"),
                             "buttons_tested": _rep.get("buttons_tested")}
            except Exception as _e:
                _res[_pn] = {"status": "ERROR", "error": str(_e).splitlines()[0][:120]}
        # 261221-QA-PATTERN1: 공통 UI 하드 결함(이미지 404)만 실패로 본다.
        _bad = [k for k, v in _res.items() if (v.get("ui_errs") or 0) > 0 or v.get("status") == "ERROR"]
        _tabs = {k: v["tab_problems"] for k, v in _res.items() if v.get("tab_problems")}
        print(json.dumps({"mode": "all", "overall": "PASS" if not _bad else "ISSUES_FOUND",
                          "failed": _bad, "tab_problems": _tabs, "apps": _res},
                         ensure_ascii=False, indent=1))
        sys.exit(0 if not _bad else 4)
    else:
        target = args[0] if args else "music"
        name, cfg = resolve_preset(target)
        run_deep_qa(cfg["route"], force=("--force" in sys.argv), preset=name or target)
        # qa-miss-20261218121011: name 이 없어도(경로 입력) run_deep_qa 가 resolve_preset 으로
        # 같은 경로의 프리셋을 다시 찾으므로 업무앱 탭 검사가 그대로 걸린다.

# 2026-12-22 지우님 스크린샷 실측 5대 UI 결함 검수 패턴 (music_dup_and_overlap_check)
UI_SCREENSHOT_PATTERNS_V2 = [
    "dup_track_title_in_list",      # 동일 곡 제목 중복 노출
    "raw_filename_underscore",      # MC스나이퍼_제목 등 언더바 파일명 노출
    "missing_cover_fallback_note",  # 있는 커버 대신 회색 음표 아이콘 노출
    "collapse_btn_text_overlap",    # 접기 버튼과 설명 텍스트 겹침
    "mini_player_bottom_clip",      # 하단 미니플레이어가 마지막 행 가림
]
