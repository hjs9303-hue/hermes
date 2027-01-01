#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""메타루프 자동 앱 검사 (무토큰, 눈검수 스킬 기준).

1시간마다 가벼운 검사(--light), 하루 1번 전수(--full, 야간 QA와 같은 시간대).
회차 설계: 1회차 앱 고장 찾기, 2회차 검사기 오탐·미탐 교차검증,
3회차부터 고친 것 재검사/새 발견 확인. 새 발견 없으면 멈추고,
발견이 이어질 때만 최대 10회. 회차별 기록은 rounds/ 아래 분리 저장.
고장 확정은 캡처·콘솔·네트워크·숫자 교차검증 뒤에만(2회 연속 확인).
예방 게이트: 처음은 경고(관찰), 7일 동안 오탐 없으면 차단(긴급 티켓) 승격.
정상: 기록만. 확정 고장: 해시 중복 방지 후 티켓 자동 발행 + 팀 알림.
비밀번호 공유 금지 — 내부 주소(127.0.0.1:8082)만 연다. 부하 10 초과 시 건너뜀.
제안함·보류 자동훑기(meta_loop_queue_sweep.py)도 매 실행 같이 돈다:
명시 승인만 승인·대표 합침, 내리기/결정은 목록+총괄 알림, 보류 재개 조건 충족 시 대기로.
"""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
import argparse, fcntl, hashlib, json, os, re, sys, time, urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8082"
DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
LOG_DIR = Path("/home/fred9303/.hermes/logs/meta_loop_qa")
LOCK_PATH = LOG_DIR / "meta_loop_app_qa.lock"
PROGRESS_PATH = LOG_DIR / "progress.json"
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
# (이름, 내부 경로, 파일, 프로젝트, 가벼운 검사 주기 시간)
# 자주 바뀌는 앱은 매시간, 조용한 앱은 길게. 전수(--full)는 전부 검사.
# 파일 없으면 아직 없는 앱으로 건너뜀(생활앱 등)
APPS = [
    ("음악앱", "/music-app", "music.html", "음악앱", 1),
    ("교번앱", "/shift.html", "shift.html", "교번앱", 1),
    ("공부방", "/study.html", "study.html", "공부방", 3),
    ("협업관제", "/collab", "collab.html", "협업관제_큐구조", 1),
    ("투자앱", "/invest.html", "invest.html", "투자", 6),
    ("업무앱", "/work-app/", "work-app/index.html", "업무앱", 6),
    ("앱테크", "/aptech.html", "aptech.html", "앱테크", 3),
    ("생활앱", "/life.html", "life.html", "생활앱", 3),
    # 261217-139: 뉴스앱이 news.html 껍데기(iframe → news2.html)로 바뀌어 검사 대상에 넣는다.
    ("뉴스앱", "/news.html", "news.html", "뉴스앱", 3),
]
# 검사 대상 제외 앱과 이유 (대시보드 카드에 이유 표시)
EXCLUDED_APPS = []   # 261217-139: 뉴스앱을 검사 대상으로 편입(제외 해제)
URGENT_KINDS = {"열기실패", "HTTP오류", "빈화면", "로딩멈춤"}  # 9. 긴급 고장
TASTE_PATH = LOG_DIR / "taste_rules.json"  # 2. 취향 기준 파일
BASELINE_DIR = LOG_DIR / "shots_baseline"  # 4. 캡처 비교 기준
STATUS_JSON = DASH / "meta_loop_status.json"  # 8. 대시보드 카드 자료
SKIP_CLICK = ["삭제", "승인", "반려", "보내기", "재시작", "초기화", "로그아웃",
              "다운로드", "받기", "재생", "구매", "결제", "출첵", "참여",
              # 261231-627 메타루프 주간요약: 현재 탭(홈)·새로고침은 눌러도 화면 글자가 그대로라
              # 버튼무반응 오탐(관찰 73건 중 홈 29·새로고침 8)을 만든다 → 클릭 검사에서 건너뛴다.
              "홈", "새로고침"]
try:
    from qa_keyword_patterns import find_patterns as _qa_find_patterns  # 261219-1194
except Exception:
    _qa_find_patterns = lambda app, txt: []
BAD_WORDS = ["undefined", "NaN", "[object Object]", "불러오기 실패", "로딩 실패"]
EN_ALLOW = {"CPU", "RAM", "NAS", "AI", "OK", "TOP", "SM", "JYP", "DIA", "PIN", "API", "URL"}


def load1():
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        return 0.0


def post_event(summary):
    ev = {"source": "meta_loop_qa", "status": "doing", "to": "any",
          "task": "메타루프 앱 자동검사", "summary": summary}
    # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import queue_board_notify
        result = queue_board_notify.post_event(ev, quiet=True)
    except Exception as e:
        return {"ok": False, "how": type(e).__name__}
    return {"ok": result is not None,
            "how": "queue_board_notify" if result is not None else "failed"}


def ticket_exists(sig):
    marker = f"meta-loop-qa:{sig}"
    for sub in ("대기", "진행중", "보류"):
        root = QUEUE / sub
        if not root.exists():
            continue
        for f in root.rglob("*.md"):
            if sig in f.name:
                return True
            try:
                if marker in f.read_text(encoding="utf-8", errors="ignore")[:2000]:
                    return True
            except OSError:
                pass
    return False


def ticket_location(sig):
    """티켓이 어느 폴더에 있는지. 완료 뒤 재검사(1번)에 쓴다."""
    marker = f"meta-loop-qa:{sig}"
    for sub in ("대기", "진행중", "보류", "완료"):
        root = QUEUE / sub
        if not root.exists():
            continue
        for f in root.rglob("*.md"):
            try:
                if marker in f.read_text(encoding="utf-8", errors="ignore")[:2000]:
                    return sub, f
            except OSError:
                pass
    return None, None


def _app_file(app):
    """261224-PROP885-QAGATE: 앱 이름 -> 실제 파일. files 선언이 비면 아무도 선점 못 한다."""
    for name, _route, fname, _proj, _hours in APPS:
        if name == app:
            return fname
    return "index.html"


def _intake_ticket(**kw):
    """270101 QB_UNIFY meta_loop: 대기/ 직접 쓰기 대신 qb_add 공통 접수 함수(cmd_add_impl)를 탄다."""
    if "/home/fred9303/.hermes/scripts" not in sys.path:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from qb_modules.qb_add import intake_ticket
    return intake_ticket(**kw)


def make_ticket(app, project, defects, sig, shot, prio=2):
    tid = f"QA-{time.strftime('%y%m%d')}-{sig[:6]}"
    lines = "\n".join(f"- {d['kind']}: {d['detail']}" for d in defects)
    app_file = _app_file(app)
    title = f"[자동검사] {app} 고장 발견"
    body = f"""# [자동검사] {app} 고장 발견

메타루프 자동 앱 검사가 찾은 고장이에요. 같은 고장은 해시로 한 번만 발행돼요.
meta-loop-qa:{sig}

## 대상 파일
- {app_file} (원본 조각 폴더가 있으면 그쪽에서 고쳐 빌드·배포)

## 이미 조사된 경로
- 자동검사 캡처: {shot or '없음'}

## 발견 내용
{lines}

## 패치 자리
- 위 발견 내용을 {app_file} 화면에서 재현한 뒤 해당 조각만 고친다.

## 확인 명령
- 고친 뒤 자동검사 재실행 결과 고장 0건과 캡처 경로를 증거로 남긴다.

## 금지 경계
- 다른 앱 파일과 공부앱은 건드리지 않는다. 기존 티켓 물리 삭제 금지(delete=0).
- 작은 건 총괄팀이 바로 고치고 재캡처로 확인, 비용 크면 이 티켓으로 처리.
- 모듈화 → 테스트페이지 → 검수 → 라이브. 눈검수 스킬 기준, 다크모드 대비 확인.
"""
    # 270101 QB_UNIFY meta_loop: 대기/ 직접 쓰기 → qb_add 공통 접수 함수(중복·없는 파일·상한·DB거울 공통).
    rc, _got, _path, _out = _intake_ticket(
        root=str(QUEUE), title=title, content=body, source="meta_loop_app_qa",
        priority=prio, file=app_file, id=tid, allow_machine_id=True, no_event=True)
    if rc == 0:
        return tid
    _tail = (_out or "").strip().splitlines()[-1][:160] if (_out or "").strip() else ""
    print(f"[make_ticket] 공통 접수 미생성 rc={rc} tid={tid} {_tail}", file=sys.stderr)
    return ""


def ticket_template_selftest():
    """합성 티켓에 files·금지 경계·여섯 칸이 기본으로 들어가는지 시험한다(실제 큐 안 건드림)."""
    import tempfile
    global QUEUE
    orig = QUEUE
    _old_db = os.environ.get("QUEUE_DB_PATH")
    try:
        with tempfile.TemporaryDirectory() as td:
            QUEUE = Path(td)
            os.environ["QUEUE_DB_PATH"] = str(Path(td) / "queue.db")  # 270101 QB_UNIFY: 시험 중 실제 queue.db 무접촉
            (QUEUE / "대기").mkdir()
            tid = make_ticket("교번앱", "교번앱", [{"kind": "합성", "detail": "시험"}], "selftest885", None)
            for _sub in ("진행중", "보류"):
                (QUEUE / _sub).mkdir(exist_ok=True)
            _g = {"tracks": {"방어": [
                {"root": ["queue", "선행", "hold"], "symptoms": ["hold:선행"], "samples": 37,
                 "category": "구조개선", "score": None, "components": [__file__],
                 "evidence_backed": False},
                {"root": ["selftest", "cause", "inv"], "symptoms": ["s1"], "samples": 3,
                 "category": "복구", "score": None, "components": [__file__],
                 "evidence_backed": True},
                {"root": ["selftest", "notarget", "inv"], "symptoms": ["s2"], "samples": 9,
                 "category": "복구", "score": "99", "components": ["/nonexistent/x.py"],
                 "evidence_backed": True}], "발전": []}}
            _acted1 = _growth_act(_g)
            _acted2 = _growth_act(_g)
            made = list((QUEUE / "대기").glob("*.md"))
            _qa = [f for f in made if "GROWTH" not in f.name]
            text = _qa[0].read_text(encoding="utf-8") if _qa else ""
            checks = {
                "files_shift": 'files: "shift.html"' in text,
                "forbidden_section": "## 금지 경계" in text,
                "six_sections": all(s in text for s in
                    ("## 대상 파일", "## 이미 조사된 경로", "## 패치 자리", "## 확인 명령", "## 금지 경계")),
                "unknown_app_fallback": _app_file("없는앱") == "index.html",
                "growth_act_created": len(_acted1) == 1 and _acted1[0].startswith("QA-GROWTH-"),
                "growth_act_dedup": len(_acted2) == 1 and "이미있음" in _acted2[0],
                "growth_act_ready": any(('ready: "true"' in f.read_text(encoding="utf-8")
                                         or "ready: true" in f.read_text(encoding="utf-8"))
                                        for f in made if "GROWTH" in f.name),
            }
            return {"ok": all(checks.values()), "tid": tid, **checks}
    finally:
        QUEUE = orig
        if _old_db is None:
            os.environ.pop("QUEUE_DB_PATH", None)
        else:
            os.environ["QUEUE_DB_PATH"] = _old_db


TASTE_DEFAULT = {
    "설명": "지우님 취향 검사 기준. 지적이 나올 때마다 규칙 한 줄 추가. "
            "order=앞 문구가 뒤 문구보다 먼저 보여야 함, contains=있어야 함",
    "rules": [
        {"app": "협업관제", "type": "order", "before": "작업보드", "after": "작업검색",
         "label": "작업보드 먼저, 작업검색 맨 밑"},
        {"app": "협업관제", "type": "contains", "text": "프로젝트별 현황",
         "label": "프로젝트 막대 시각화"},
        {"app": "협업관제", "type": "contains", "text": "사무실",
         "label": "사무실 흐름 팀별 책상"},
        {"app": "*", "type": "note", "label": "홈 핵심만, 전체 한글화, 펼치기 구조, "
         "버튼 눌러도 배열 불변, 설정에서 디자인 변경 (사람 눈검수 병행)"},
    ],
}


def load_taste():
    if not TASTE_PATH.exists():
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        TASTE_PATH.write_text(json.dumps(TASTE_DEFAULT, ensure_ascii=False, indent=1),
                              encoding="utf-8")
        return TASTE_DEFAULT
    try:
        return json.loads(TASTE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return TASTE_DEFAULT


def taste_checks(app, txt):
    out = []
    low = txt.lower()  # QA-261220-7b9c5f: Musewave/MuseWave 대소문자만 다르면 같은 문구
    for r in load_taste().get("rules", []):
        if r.get("app") not in (app, "*") or r.get("type") == "note":
            continue
        if r["type"] == "contains" and r["text"].lower() not in low:
            out.append({"kind": "취향기준", "detail": f"{r['label']} 없음", "hard": False})
        elif r["type"] == "order":
            a, b = low.find(r["before"].lower()), low.find(r["after"].lower())
            if a >= 0 and b >= 0 and a > b:
                out.append({"kind": "취향기준", "detail": f"{r['label']} 순서 어긋남", "hard": False})
    return out


CONTRAST_JS = """() => {
  const lum = c => { const m = c.match(/\\d+(\\.\\d+)?/g); if (!m) return null;
    const [r,g,b] = m.slice(0,3).map(v => { v = v/255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); });
    return 0.2126*r + 0.7152*g + 0.0722*b; };
  let worst = 99, checked = 0, bad = 0;
  for (const el of document.querySelectorAll('body *')) {
    const t = (el.innerText || '').trim();
    if (!t || t.length > 80 || el.children.length > 2) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8 || r.top < 0 || r.top > innerHeight) continue;
    const cs = getComputedStyle(el);
    let bg = cs.backgroundColor, p = el;
    while ((bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') && p.parentElement) {
      p = p.parentElement; bg = getComputedStyle(p).backgroundColor; }
    const l1 = lum(cs.color), l2 = lum(bg);
    if (l1 === null || l2 === null) continue;
    const ratio = (Math.max(l1,l2)+0.05) / (Math.min(l1,l2)+0.05);
    checked++; if (ratio < worst) worst = ratio; if (ratio < 3) bad++;
    if (checked >= 200) break;
  }
  return {checked, worst: Math.round(worst*100)/100, bad};
}"""


def write_progress(stage, **extra):
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        payload = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                   "pid": os.getpid(), "stage": stage}
        payload.update(extra)
        PROGRESS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
    except OSError:
        pass


def _add_unlock_cookie(ctx):
    """앱 공용 잠금(261217-72) 쿠키를 서버에서 바로 발급해 넣는다.

    잠금은 고장이 아니다. 쿠키 없이 열면 화면과 API가 401 을 돌려주므로,
    검사기가 잠긴 앱을 'HTTP오류·불러오기 실패'로 오인한다(생활앱 QA-261217-4239ed).
    비밀번호를 몰라도 되고, 서버가 서명한 쿠키를 그대로 쓰므로 잠금을 우회하지 않는다.
    """
    try:
        if str(DASH) not in sys.path:
            sys.path.insert(0, str(DASH))
        import app_unlock as _au
        if not _au.is_set():
            return False
        hdr = _au.cookie_header()
        if not hdr:
            return False
        name, val = hdr.split(";")[0].split("=", 1)
        ctx.add_cookies([{"name": name, "value": val,
                          "domain": "127.0.0.1", "path": "/"}])
        return True
    except Exception:
        return False


BRIDGE_BASE = "http://127.0.0.1:8090"


def _pub_get(path, cookie=None, timeout=15):
    """공개 주소 경유(브리지 8090)로 한 번 받아 본다. (status, content_type, body_head, length)"""
    req = urllib.request.Request(BRIDGE_BASE + path)
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(4000)
            return r.status, r.headers.get("Content-Type", ""), data.decode("utf-8", "ignore"), int(r.headers.get("Content-Length") or len(data))
    except Exception as e:
        code = getattr(e, "code", 0) or 0
        try:
            data = e.read(2000).decode("utf-8", "ignore")
        except Exception:
            data = ""
        return code, "", data, 0


def _unlock_cookie_header():
    try:
        if str(DASH) not in sys.path:
            sys.path.insert(0, str(DASH))
        import app_unlock as _au
        if not _au.is_set():
            return ""
        return _au.cookie_header() or ""
    except Exception:
        return ""


def check_public_route(app, route):
    """261217-139: 공개 주소 경유 점검.

    - 쿠키 없이 열면 잠금 화면(HTML 200)이어야 한다. JSON 401(비밀번호 확인 화면도 아님)은 고장.
    - 쿠키를 넣으면 8082 와 같은 화면이 나와야 한다(브리지가 몰라 401 로 막던 것).
    - iframe 껍데기면 안쪽 화면 주소도 브리지로 열려야 한다.
    """
    if not route.startswith("/"):
        return []
    defects = []
    st, ctype, body, _n = _pub_get(route)
    low = body[:200].lower()
    if st != 200 or "text/html" not in ctype.lower():
        defects.append({"kind": "공개주소오류", "detail": f"{route} 잠금화면 없음: {st} {ctype[:30]}", "hard": True})
    elif "unauthorized" in body[:400] or '"ok": false' in low:
        defects.append({"kind": "공개주소오류", "detail": f"{route} 잠금 대신 JSON 오류", "hard": True})
    ck = _unlock_cookie_header()
    if ck:
        st2, ct2, body2, n2 = _pub_get(route, ck)
        if st2 != 200 or "text/html" not in ct2.lower():
            defects.append({"kind": "공개주소오류", "detail": f"{route} 쿠키 넣어도 {st2} {ct2[:30]}", "hard": True})
        else:
            m = re.search(r'<iframe[^>]+src="([^"]+)"', body2)
            if m:
                inner = m.group(1).split("#")[0]
                if inner.startswith("/"):
                    st3, ct3, _b, _n3 = _pub_get(inner, ck)
                    if st3 != 200 or "text/html" not in ct3.lower():
                        defects.append({"kind": "공개주소오류",
                                        "detail": f"{route} 안쪽 {inner} 이 공개 주소에서 {st3} {ct3[:20]}", "hard": True})
    return defects



def check_app(pw_browser, app, route, full, shot_dir,
              app_budget=30.0, button_budget=15.0):
    t0 = time.monotonic()
    defects, metrics = [], {}
    ctx = pw_browser.new_context(viewport={"width": 390, "height": 844},
                                 color_scheme="dark" if full else "light")
    _add_unlock_cookie(ctx)
    pg = ctx.new_page()
    console_errs, page_errs, net_fails = [], [], []
    pg.on("console", lambda m: console_errs.append(m.text[:140]) if m.type == "error" else None)
    pg.on("pageerror", lambda e: page_errs.append(str(e)[:140]))
    pg.on("response", lambda r: net_fails.append(f"{r.status} {r.url.split('8082')[-1][:70]}")
          if r.status >= 400 and "favicon" not in r.url else None)
    pg.on("dialog", lambda d: d.dismiss())
    status = None
    try:
        goto_ms = max(5000, int(min(20.0, app_budget * 0.6) * 1000))
        resp = pg.goto(BASE + route, wait_until="domcontentloaded", timeout=goto_ms)
        status = resp.status if resp else None
        pg.wait_for_timeout(2000 if full else 1500)
    except Exception as e:
        defects.append({"kind": "열기실패", "detail": str(e).splitlines()[0][:120], "hard": True})
    metrics["http"] = status
    if status and status >= 400:
        defects.append({"kind": "HTTP오류", "detail": f"{route} {status}", "hard": True})
    txt = ""
    try:
        txt = pg.evaluate("document.body ? document.body.innerText : ''") or ""
    except Exception:
        pass
    # 껍데기(iframe) 화면이면 안쪽 문서 글자를 합쳐 센다. (261217 투자앱 빈화면 오탐)
    # 안쪽 문서가 늦게 차므로 잠깐 기다리며 다시 잰다.
    if len(txt.strip()) < 50:
        for _ in range(6):
            try:
                inner = pg.evaluate("Array.from(document.querySelectorAll('iframe')).map(function(f){try{return (f.contentDocument&&f.contentDocument.body)?f.contentDocument.body.innerText:''}catch(e){return ''}}).join(String.fromCharCode(10))") or ""
            except Exception:
                inner = ""
            if len(inner.strip()) > len(txt.strip()):
                txt = inner
            if len(txt.strip()) >= 50:
                break
            pg.wait_for_timeout(500)
    metrics["text_len"] = len(txt)
    if status == 200 and len(txt.strip()) < 50:
        defects.append({"kind": "빈화면", "detail": f"글자 {len(txt.strip())}자", "hard": True})
    # 티켓 제목(.ttl)·보류 사유(.reason)·최근 승인 칩(.rc)에 박힌 글자·과거 스냅샷 숫자는
    # 앱 고장(오류문구)이나 상태 카운터가 아니므로 제외한다. (261229 QA-4ebb65: 최근 칩 제목의 '진행중3건' 오탐)
    count_txt = txt
    try:
        ct = pg.evaluate("""() => {
            const b = document.body;
            if (!b) return '';
            const skip = [];
            b.querySelectorAll('.ttl, .reason, .rc').forEach(el => {
                const t = (el.innerText || '').trim();
                if (t) skip.push(t);
            });
            let out = b.innerText || '';
            for (const s of skip) out = out.split(s).join(' ');
            return out;
        }""") or ""
        if len(ct.strip()) >= 50:
            count_txt = ct
    except Exception:
        pass
    for w in BAD_WORDS:
        if w in count_txt:
            defects.append({"kind": "오류문구", "detail": w, "hard": True})
    if "불러오는 중" in txt and len(txt.strip()) < 200:
        defects.append({"kind": "로딩멈춤", "detail": "불러오는 중 화면에서 멈춤 의심", "hard": True})
    # 숫자 불일치 의심: 프로젝트별/전체처럼 범위가 다르면 정상일 수 있어
    # 확정 고장이 아니라 관찰로 둔다(교차검증에서 범위 확인 필요).
    for _hit in _qa_find_patterns(app, count_txt):  # 261219-1194, 티켓 제목 제외 글자만
        if _hit["match"] not in BAD_WORDS:
            defects.append({"kind": "검수패턴", "detail": _hit["label"], "hard": False})
    for label in ("대기", "진행중", "완료", "보류"):
        nums = set(re.findall(r"(?<![가-힣A-Za-z0-9_])" + label + r"\s*(\d+)\s*건", count_txt))
        if len(nums) > 1:
            defects.append({"kind": "숫자불일치의심", "detail": f"{label} {sorted(nums)}건 (범위 다를 수 있음)", "hard": False})
    # 261220 QA-acae28: 홈 더 보기 details 안에 접어 둔 내용(프로젝트 현황·사무실)을
    # innerText 가 읽지 않아 취향기준 없음으로 오판했다. 접힌 details 글자를 검사에만 보탠다.
    fold_txt = ""
    try:
        fold_txt = pg.evaluate("() => Array.from(document.querySelectorAll('details:not([open]), .ch-presets')).map(d => d.textContent || '').join(' ')") or ""
    except Exception:
        fold_txt = ""
    defects.extend(taste_checks(app, txt + "\n" + fold_txt))
    # 영어 문구 잔류 (허용 약어 제외, 문장형 영어만)
    en = [w for w in re.findall(r"[A-Za-z]{3,}", txt) if w.upper() not in EN_ALLOW]
    metrics["english_words"] = len(en)
    if full and len(en) > 40:
        defects.append({"kind": "영어문구", "detail": f"영어 단어 {len(en)}개, 예: {', '.join(en[:8])}", "hard": False})
    try:
        overflow = pg.evaluate("Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
    except Exception:
        overflow = 0
    metrics["overflow_px"] = overflow
    if overflow > 0:
        defects.append({"kind": "가로넘침", "detail": f"{overflow}px", "hard": True})
    # 261220-914: scrollWidth 는 overflow-x:clip 에 가려 0 이 될 수 있어
    # 보이는 자식 요소가 390px 밖으로 나가는지도 본다. 가로 스크롤 줄
    # (overflow-x auto/scroll 조상) 안 카드와 닫힌 details 안은 정상이라 뺀다.
    try:
        child_ov = pg.evaluate("""() => {
            const vw = window.innerWidth, out = [];
            for (const el of document.querySelectorAll('body *')) {
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                // QA-261222-cdd9bd: 장식용 고정 배경(fixed·aria-hidden·pointer-events none)은
                // inset -20% 등으로 화면 밖까지 깔리는 게 정상이라 가로넘침 오탐에서 뺀다.
                // 실제 버튼·글자는 aria-hidden/pointer-events 조건에 안 걸려 계속 잡힌다.
                if (cs.position === 'fixed' && cs.pointerEvents === 'none'
                    && el.getAttribute('aria-hidden') === 'true') continue;
                if (el.checkVisibility && !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) continue;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0 || r.right <= vw + 1 || r.left >= vw) continue;
                let p = el.parentElement, inScroll = false, ancOver = false;
                while (p && p !== document.body) {
                    const pcs = getComputedStyle(p);
                    if ((pcs.overflowX === 'auto' || pcs.overflowX === 'scroll')
                        && p.scrollWidth > p.clientWidth + 1) inScroll = true;
                    const pr = p.getBoundingClientRect();
                    if (pr.right > vw + 1 && pr.left < vw) ancOver = true;
                    p = p.parentElement;
                }
                if (inScroll || ancOver) continue;
                out.push(el.tagName + '.' + String(el.className).slice(0, 40)
                    + ' right=' + Math.round(r.right)
                    + ' ' + (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 40));
            }
            return {count: out.length, items: out.slice(0, 5)};
        }""")
    except Exception:
        child_ov = {"count": 0, "items": []}
    metrics["overflow_child"] = child_ov.get("count", 0)
    if child_ov.get("count", 0) > 0:
        defects.append({"kind": "가로넘침요소",
                        "detail": f"{child_ov['count']}곳 예: {child_ov['items'][0]}",
                        "hard": True})
    net_status = {e.split()[0] for e in net_fails if e.split()}
    console_errs = [e for e in console_errs
                    if not any(f"status of {c}" in e for c in net_status)]
    for kind, errs in (("콘솔오류", console_errs), ("화면오류", page_errs), ("요청실패", net_fails)):
        uniq = list(dict.fromkeys(errs))
        metrics[kind] = len(uniq)
        for e in uniq[:3]:
            defects.append({"kind": kind, "detail": e, "hard": True})
    if full:
        try:
            c = pg.evaluate(CONTRAST_JS)
            metrics["contrast"] = c
            if c["checked"] >= 10 and c["bad"] > 0:
                defects.append({"kind": "다크대비", "detail": f"대비 3:1 미만 {c['bad']}곳, 최악 {c['worst']}:1", "hard": False})
        except Exception:
            pass
        # 버튼 반응: 보이는·가려지지 않은 버튼만 클릭, 숨김/가려짐은 오류가 아닌 건너뜀으로 분류
        clicked = no_change = click_err = 0
        hidden_skipped = safe_skipped = budget_skipped = 0
        total_btns = 0
        visible_labels = []
        try:
            btn_info = pg.evaluate("""() => {
                const btns = [...document.querySelectorAll('button')];
                const visible = [];
                let hidden = 0;
                for (const el of btns) {
                    const cs = getComputedStyle(el);
                    const r = el.getBoundingClientRect();
                    const lab = (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 30);
                    const isVis = el.offsetParent !== null && cs.display !== 'none'
                        && cs.visibility !== 'hidden' && parseFloat(cs.opacity || '1') > 0.05
                        && r.width >= 4 && r.height >= 4 && !el.disabled;
                    if (!isVis || !lab) { hidden++; continue; }
                    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
                    if (cx >= 0 && cx <= innerWidth && cy >= 0 && cy <= innerHeight) {
                        const hit = document.elementFromPoint(cx, cy);
                        if (hit && hit !== el && !el.contains(hit) && !hit.contains(el)) {
                            hidden++; continue;
                        }
                    }
                    visible.push(lab);
                }
                return {total: btns.length, visible, hidden};
            }""")
            total_btns = btn_info.get("total", 0)
            visible_labels = btn_info.get("visible", [])
            hidden_skipped = btn_info.get("hidden", 0)
        except Exception:
            visible_labels = []
        seen = set()
        btn_t0 = time.monotonic()
        for lab in visible_labels:
            if lab in seen:
                continue
            seen.add(lab)
            if any(s in lab for s in SKIP_CLICK):
                safe_skipped += 1
                continue
            if (clicked >= 60 or (time.monotonic() - btn_t0) >= button_budget
                    or (time.monotonic() - t0) >= max(5.0, app_budget - 3.0)):
                budget_skipped += 1
                continue
            try:
                loc = pg.locator("button:visible").filter(has_text=lab).first
                if loc.count() == 0 or not loc.is_visible():
                    hidden_skipped += 1
                    continue
                before = hashlib.md5(pg.evaluate("document.body.innerText.slice(0,20000)").encode()).hexdigest()
                url0 = pg.url
                loc.click(timeout=1200)
                pg.wait_for_timeout(250)
                after = hashlib.md5(pg.evaluate("document.body.innerText.slice(0,20000)").encode()).hexdigest()
                clicked += 1
                if before == after and pg.url == url0:
                    no_change += 1
                    defects.append({"kind": "버튼무반응", "detail": lab, "hard": False})
                if pg.url != url0:
                    pg.go_back(); pg.wait_for_timeout(800)
            except Exception as e:
                emsg = str(e).lower()
                if any(k in emsg for k in ("intercept", "not visible", "outside of the viewport",
                                           "timeout", "detached", "obscured", "not enabled")):
                    hidden_skipped += 1
                else:
                    click_err += 1
        metrics["buttons"] = {
            "total": total_btns,
            "visible": len(visible_labels),
            "clicked": clicked,
            "hidden_skipped": hidden_skipped,
            "safe_skipped": safe_skipped,
            "budget_skipped": budget_skipped,
            "no_change": no_change,
            "errors": click_err,
        }
    metrics["elapsed_sec"] = round(time.monotonic() - t0, 2)
    shot = None
    shot_dir.mkdir(parents=True, exist_ok=True)
    shot = str(shot_dir / f"{app}.png")
    try:
        pg.screenshot(path=shot)
    except Exception:
        shot = None
    if shot:
        # 어제/전수 기준 캡처와 비교. 크게 달라졌으면 화면 깨짐 의심(관찰).
        # 261219-176: 기준 캡처는 '이번 회차 화면이 정상일 때'만 새로 잡는다.
        # 빈 화면·오류 화면을 기준으로 덮어쓰면 그날 내내 그 잘못된 화면이
        # '정상 기준'이 되어, 이후 진짜 정상 화면이 '화면변화큼'으로 몰린다.
        BASELINE_DIR.mkdir(parents=True, exist_ok=True)
        base = BASELINE_DIR / f"{app}_{'full' if full else 'light'}.png"
        cur = os.path.getsize(shot)
        hard_kinds = sorted({d["kind"] for d in defects if d.get("hard")})
        text_len = metrics.get("text_len", 0) or 0
        # 261219-176(2차): 글자는 있는데 캡처가 단색이면 눈에 보이는 화면은 비어 있다.
        # (다크/전수 모드에서 실제로 이렇게 찍히는 앱이 있었다) 그런 캡처를
        # '정상 기준'으로 저장하면 이후 정상 화면이 전부 '화면변화큼'으로 몰린다.
        flat_shot = False
        try:
            from PIL import Image
            _im = Image.open(shot).convert("RGB")
            _cols = _im.getcolors(maxcolors=4000000) or []
            if _cols:
                _total = sum(c for c, _ in _cols) or 1
                _top = max(c for c, _ in _cols)
                flat_shot = (len(_cols) <= 3) or (_top / _total > 0.995)
                metrics["shot_colors"] = len(_cols)
        except Exception:
            flat_shot = False
        if flat_shot:
            metrics["shot_flat"] = True
            defects.append({"kind": "빈캡처", "detail": "캡처가 단색 (보이는 화면 없음)",
                            "hard": False})
        baseline_ok = (status == 200 and text_len >= 50 and not hard_kinds and not flat_shot)
        if not baseline_ok:
            metrics["baseline_kept"] = True
            metrics["baseline_skip_reason"] = (
                "HTTP오류(%s)" % status if status != 200
                else ("빈화면(글자 %d자)" % text_len if text_len < 50
                      else ("단색캡처" if flat_shot else ",".join(hard_kinds)[:60])))
        if baseline_ok and base.exists() and base.stat().st_size >= 10000:
            diff = abs(cur - base.stat().st_size) / base.stat().st_size
            metrics["shot_diff_pct"] = round(diff * 100, 1)
            if diff > 0.5 and abs(cur - base.stat().st_size) > 20000:
                defects.append({"kind": "화면변화큼",
                                "detail": f"기준 캡처와 크기 {round(diff*100)}% 차이 (깨짐 의심)",
                                "hard": False})
        if baseline_ok:
            stale = (not base.exists()
                     or time.strftime("%Y%m%d", time.localtime(base.stat().st_mtime))
                     != time.strftime("%Y%m%d"))
            if stale:  # 기준은 하루 한 번만 새로 잡음 (매시간 흔들림 방지)
                import shutil
                shutil.copyfile(shot, base)
                metrics["baseline_updated"] = True
        else:
            metrics["baseline_updated"] = False
    ctx.close()
    return defects, metrics, shot




STATE_PATH = LOG_DIR / "state.json"
# 관찰 체크리스트: 파일 없음 보고 전 생성 책임·경로 확인
MISSING_OWNER = {"생활앱": "261217-121 생활앱 뼈대 티켓", "업무앱": "업무앱 기존 티켓 확인 필요",
                 "뉴스앱": "뉴스앱 기존 티켓 확인 필요"}


def defect_sig(app, d):
    detail = re.sub(r"\d+", "#", d["detail"])
    return hashlib.sha1(f"{app}|{d['kind']}|{detail}".encode()).hexdigest()[:10]


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"open": {}, "gate": {}}


def save_state(state):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(STATE_PATH, json.dumps(state, ensure_ascii=False, indent=1))


GATE_PROMOTE_SAMPLES = 3  # 상태 기반 승격: 오탐 0 인 채 확정 표본 3회 이상
GATE_STATE_FLAG = "STATE_GATE_V1"  # 0 이면 기존 7일 날짜 기준으로 롤백


def _gate_state_on():
    """상태 기반 승격 스위치 — 기본 ON. STATE_GATE_V1=0 이면 기존 날짜(7일) 기준."""
    if str(os.environ.get("ENV", "1")).strip() == "0":
        return False
    return str(os.environ.get(GATE_STATE_FLAG, "1")).strip().lower() in ("1", "true", "on", "yes")


def gate_mode(state, kind, now):
    """예방 게이트: 처음 경고 -> 오탐 0 인 채 확정 표본이 3회 이상 쌓이면 차단 승격.

    STATE_GATE_V1=0 이면 기존처럼 7일 경과(날짜 대기)로 승격한다(롤백 스위치).
    """
    g = state["gate"].setdefault(kind, {"first_seen": now, "false_positives": 0, "mode": "warn"})
    if g["mode"] == "warn" and g["false_positives"] == 0:
        if _gate_state_on():
            if g.get("last_sample_at") != now:  # 같은 회차 중복 호출은 표본 1개로 센다
                g["last_sample_at"] = now
                g["samples"] = int(g.get("samples", 0)) + 1
            if g["samples"] >= GATE_PROMOTE_SAMPLES:
                g["mode"] = "block"
        elif now - g["first_seen"] >= 7 * 86400:
            g["mode"] = "block"
    return g["mode"]



# 270101-357 증분조사 전환: 앱 파일+참조 자산+호출자(검사기 자신)+취향규칙 지문이
# 지난번 정상 검사와 같으면 가벼운 회차에서 건너뛴다(대상 0·AI 0). 파일 1개가 바뀌면
# 그 앱만, 호출자만 바뀌면 전 앱이 다시 검증 대상이 된다. 전수(--full, 매일 23시)는
# 그대로 전부 검사해 런타임 자료 변화까지 잡는 안전망으로 남는다.
# 롤백: INCREMENTAL_QA_V1=0 (기존 주기 기반 전수 가벼운 검사로 복귀)
INCREMENTAL_FLAG = "INCREMENTAL_QA_V1"


def _incremental_on():
    return str(os.environ.get(INCREMENTAL_FLAG, "1")).strip().lower() in ("1", "true", "on", "yes")


def _sha256_file(p):
    try:
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return "missing"


def _app_dependency_files(app_tuple, dash=None):
    """앱 진입 파일 + 그 파일이 참조하는 로컬 자산(src/href) 목록. dash 밖은 제외."""
    dash = Path(dash) if dash else DASH
    entry = dash / app_tuple[2]
    files = [entry]
    try:
        txt = entry.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return files
    seen = {str(entry)}
    for ref in re.findall(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", txt):
        ref = ref.split("?")[0].split("#")[0].strip()
        if not ref or ref.startswith(("http://", "https://", "data:", "mailto:", "javascript:")):
            continue
        cand = (dash / ref.lstrip("/")) if ref.startswith("/") else (entry.parent / ref)
        try:
            cand = cand.resolve()
            cand.relative_to(dash.resolve())
        except (OSError, ValueError):
            continue
        if cand.is_file() and str(cand) not in seen:
            seen.add(str(cand))
            files.append(cand)
        if len(files) >= 512:
            break
    return files


def app_fingerprint(app_tuple, dash=None, caller_files=None):
    """앱 의존 파일 + 호출자 파일 지문. 호출자 기본값=이 검사기+취향규칙."""
    if caller_files is None:
        caller_files = [Path(__file__), TASTE_PATH]
    h = hashlib.sha256()
    h.update(app_tuple[0].encode())
    for p in _app_dependency_files(app_tuple, dash):
        h.update(f"\ndep:{p.name}:{_sha256_file(p)}".encode())
    for p in caller_files:
        h.update(f"\ncaller:{Path(p).name}:{_sha256_file(p)}".encode())
    return h.hexdigest()


def incremental_plan(candidates, state, dash=None, caller_files=None):
    """(검사할 앱, 건너뛸 앱 이름, 지문 dict). 지난번 정상+지문 동일일 때만 건너뛴다."""
    prev = state.get("incremental_fp") or {}
    clean = state.get("incremental_clean") or {}
    check, skipped, fps = [], [], {}
    for a in candidates:
        fp = app_fingerprint(a, dash=dash, caller_files=caller_files)
        fps[a[0]] = fp
        if prev.get(a[0]) == fp and clean.get(a[0]) is True:
            skipped.append(a[0])
        else:
            check.append(a)
    return check, skipped, fps


def _record_incremental(state, fps, final_results):
    """실제로 검사한 앱만 지문·정상 여부를 기록한다(건너뛴 앱 기록은 그대로)."""
    fp_map = state.setdefault("incremental_fp", {})
    clean_map = state.setdefault("incremental_clean", {})
    for r in final_results:
        if "defects" in r and r["app"] in fps:
            fp_map[r["app"]] = fps[r["app"]]
            clean_map[r["app"]] = not r["defects"]


def incremental_selftest():
    """합성 시험: 변경0→대상0, 자산1개 변경→그 앱만, 호출자만 변경→전부, 절감 숫자."""
    import tempfile
    cases = {}
    with tempfile.TemporaryDirectory() as td:
        dash = Path(td)
        (dash / "a.js").write_text("v1", encoding="utf-8")
        (dash / "a.html").write_text('<script src="a.js"></script>', encoding="utf-8")
        (dash / "b.html").write_text("<p>b</p>", encoding="utf-8")
        caller = dash / "caller.py"
        caller.write_text("c1", encoding="utf-8")
        apps = [("앱A", "/a.html", "a.html", "A", 1), ("앱B", "/b.html", "b.html", "B", 1)]
        check, skipped, fps = incremental_plan(apps, {}, dash=dash, caller_files=[caller])
        cases["first_run_checks_all"] = [a[0] for a in check] == ["앱A", "앱B"] and not skipped
        state = {"incremental_fp": dict(fps),
                 "incremental_clean": {"앱A": True, "앱B": True}}
        check, skipped, _ = incremental_plan(apps, state, dash=dash, caller_files=[caller])
        cases["no_change_zero_targets"] = check == [] and skipped == ["앱A", "앱B"]
        (dash / "a.js").write_text("v2", encoding="utf-8")
        check, skipped, fps2 = incremental_plan(apps, state, dash=dash, caller_files=[caller])
        cases["one_asset_change_only_owner"] = [a[0] for a in check] == ["앱A"] and skipped == ["앱B"]
        state = {"incremental_fp": dict(fps2),
                 "incremental_clean": {"앱A": True, "앱B": True}}
        caller.write_text("c2", encoding="utf-8")
        check, skipped, _ = incremental_plan(apps, state, dash=dash, caller_files=[caller])
        cases["caller_only_change_all"] = [a[0] for a in check] == ["앱A", "앱B"] and not skipped
        dirty = {"incremental_fp": dict(fps2),
                 "incremental_clean": {"앱A": False, "앱B": True}}
        caller.write_text("c1", encoding="utf-8")
        check, skipped, _ = incremental_plan(apps, dirty, dash=dash, caller_files=[caller])
        cases["defect_app_never_skipped"] = [a[0] for a in check] == ["앱A"]
    full = len(apps)
    return {"ok": all(cases.values()), "cases": cases,
            "savings": {"full_targets": full, "no_change_targets": 0,
                        "no_change_ai_calls": 0,
                        "saved_pct_no_change": 100 if full else 0}}


def run_round(browser, apps, full, shot_dir, app_budget=30.0, button_budget=15.0,
              overall_deadline=None, rnd=1):
    results = []
    for idx, (app, route, fname, project, _period) in enumerate(apps):
        if overall_deadline is not None and time.monotonic() >= overall_deadline:
            results.append({"app": app, "skipped": "전체 시간 예산 초과"})
            continue
        if not (DASH / fname).exists():
            results.append({"app": app, "skipped": "아직 없음",
                            "checklist": {"file": fname, "route": route,
                                          "생성책임": MISSING_OWNER.get(app, "확인 필요"),
                                          "경로확인": f"{DASH}/{fname} 없음 확인"}})
            continue
        write_progress("checking_app", round=rnd, app=app, done=idx, total=len(apps))
        rem = (overall_deadline - time.monotonic()) if overall_deadline is not None else app_budget
        eff_app_budget = max(5.0, min(app_budget, rem))
        eff_btn_budget = min(button_budget, max(3.0, eff_app_budget - 5.0))
        defects, metrics, shot = check_app(
            browser, app, route, full, shot_dir,
            app_budget=eff_app_budget, button_budget=eff_btn_budget)
        for d in defects:
            d["sig"] = defect_sig(app, d)
        try:
            pdef = check_public_route(app, route)
        except Exception:
            pdef = []
        for d in pdef:
            d["sig"] = defect_sig(app, d)
        defects.extend(pdef)
        results.append({"app": app, "route": route, "project": project,
                        "metrics": metrics, "defects": defects, "shot": shot})
    return results


def weekly_summary(state, now, no_ticket):
    """10. 주간 요약: 7일 고장 종류를 세어 반복 패턴을 제안함에."""
    last = state.get("last_weekly", 0)
    if now - last < 7 * 86400:
        return None
    kinds, apps_n, runs = {}, {}, 0
    hist = LOG_DIR / "history.jsonl"
    if hist.exists():
        for line in hist.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
            try:
                r = json.loads(line)
            except Exception:
                continue
            runs += 1
            for j in r.get("judgments", []):
                kinds[j["kind"]] = kinds.get(j["kind"], 0) + 1
                apps_n[j["app"]] = apps_n.get(j["app"], 0) + 1
            for o in r.get("observations", []):
                kinds[o["kind"] + "(관찰)"] = kinds.get(o["kind"] + "(관찰)", 0) + 1
    state["last_weekly"] = now
    top = sorted(kinds.items(), key=lambda x: -x[1])[:10]
    summary = {"runs": runs, "top_kinds": top, "apps": apps_n}
    if top and not no_ticket:
        pf = QUEUE / "제안함" / f"{time.strftime('%Y-%m-%d')}_메타루프_주간요약.md"
        if not pf.exists():
            lines = "\n".join(f"- {k}: {n}건" for k, n in top)
            pf.write_text("# [메타루프 주간요약] 반복 패턴\n\n"
                          f"최근 기록 {runs}회 실행 기준 고장·관찰 종류예요.\n{lines}\n\n"
                          "반복되는 종류는 구조로 막는 제안을 붙여 승인받으세요.\n",
                          encoding="utf-8")
            summary["proposal"] = pf.name
    return summary


def _summarize_queue_sweep(qs):
    if not isinstance(qs, dict) or "proposal" not in qs:
        try:
            st = json.loads((LOG_DIR / "queue_sweep_state.json").read_text(encoding="utf-8"))
            if isinstance(st.get("summary"), dict):
                return st["summary"]
        except Exception:
            pass
        return {}
    p = qs.get("proposal", {})
    h = qs.get("hold", {})
    dec_list = p.get("decision", [])
    rev_list = p.get("review_wait", [])
    stale_n = p.get("stale_count")
    if stale_n is None:
        stale_n = sum(1 for x in (dec_list + rev_list) if "일째)" in str(x))
    return {
        "ts": qs.get("ts"),
        "proposal_total": p.get("total", 0),
        "proposal_decision": len(dec_list),
        "proposal_review": len(rev_list),
        "proposal_stale": stale_n,
        "proposal_supplement": p.get("supplement", 0),
        "proposal_drop": len(p.get("drop_list", [])),
        "hold_total": h.get("total", 0),
        "hold_decision": len(h.get("decision", [])),
        "hold_releasable": len(h.get("released", [])) + len(h.get("releasable_waiting_cap", [])),
        "hold_ready_false": h.get("ready_false", 0),
        "hold_reasons": h.get("reason_counts", {}),
        "wait_count": qs.get("wait_after", qs.get("wait_before", 0)),
        "claimable_now": qs.get("claimable_now"),
        "wait_blocked": qs.get("wait_blocked"),
        "wait_cap": qs.get("wait_cap", 20),
        "idle_workers": qs.get("idle_workers", 0),
    }


def write_status_json(rec, state, queue_only=False):
    """8. 대시보드 카드가 읽는 자료. 정적 파일로 서빙됨."""
    try:
        qsum = _summarize_queue_sweep(rec.get("queue_sweep", {}))
        if queue_only and STATUS_JSON.exists():
            try:
                cur = json.loads(STATUS_JSON.read_text(encoding="utf-8"))
            except Exception:
                cur = {}
            cur["apps_excluded"] = EXCLUDED_APPS
            if qsum:
                cur["queue"] = qsum
            _atomic_write_text(STATUS_JSON, json.dumps(cur, ensure_ascii=False, indent=1))
            return
        payload = {
            "ts": rec["ts"], "mode": rec["mode"], "rounds": len(rec["rounds"]),
            "confirmed": rec["confirmed_defects"],
            "observations": len(rec["observations"]),
            "open_defects": len(state.get("open", {})),
            "tickets": rec["tickets_created"],
            "resolved": rec["resolved_since_last"],
            "reopened": rec.get("reopened", []),
            "apps_checked": rec.get("apps_checked", []),
            "apps_skipped": rec["apps_skipped"],
            "apps_excluded": EXCLUDED_APPS,
            "elapsed_sec": rec.get("elapsed_sec"),
            "weekly": rec.get("weekly"),
        }
        if qsum:
            payload["queue"] = qsum
        _atomic_write_text(STATUS_JSON, json.dumps(payload, ensure_ascii=False, indent=1))
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _growth_plan(confirmed, sweep, resolved, state, now, preview=False):
    """One advisory pass per three hours, inside the existing QA lock."""
    from decimal import Decimal, ROUND_HALF_UP
    if os.getenv("ENV") == "0" or os.getenv("META_GROWTH_ENGINE_V1", "0") != "1":
        return None
    if not preview and now - state.get("growth_at", -10800) < 10800:
        return None
    groups, unknown = {}, []
    def collect(symptom, component, cause, invariant, evidence):
        if not component or not cause or evidence.get("is_symptom_only"):
            unknown.append(symptom)
            return
        key = json.dumps([component, cause, invariant], ensure_ascii=False)
        row = groups.setdefault(key, {"root": [component, cause, invariant], "symptoms": [],
                                      "evidence": [], "components": set()})
        if symptom not in row["symptoms"]:
            row["symptoms"].append(symptom)
            row["evidence"].append(evidence)
            row["components"].update(evidence.get("components") or [])
    for sig, (app, d) in confirmed.items():
        collect(sig, d.get("component_root"), d.get("failure_mechanism"),
                d.get("invariant_id", ""), d)
    for reason, n in (sweep.get("hold", {}).get("reason_counts") or {}).items():
        if n and reason and reason not in ("기타", "미확인"):
            collect("hold:"+reason, "queue", reason, "hold", {"sample_n":n})
    for e in sweep.get("improvements", []):
        if e.get("sample_n") and e.get("evidence_source") and e.get("symptom_id"):
            collect(e["symptom_id"], e.get("component_root"), e.get("failure_mechanism"),
                    e.get("invariant_id",""), e)
    tracks = {"방어": [], "발전": []}
    for key, row in sorted(groups.items()):
        evidence = row.pop("evidence")
        parts = sorted(row.pop("components"))
        n = sum(int(e.get("sample_n",1)) for e in evidence)
        if n < 1:
            continue
        category = ("복구" if any(e.get("broken") for e in evidence) else
                    "복리화" if any(e.get("reusable_recipe") for e in evidence) else
                    "창발" if len(parts)>1 and any(e.get("new_utility") for e in evidence) else
                    "수직" if any(e.get("vertical_gain") for e in evidence) else
                    "구조개선" if n>1 else "복구")
        score = None
        for e in evidence:
            if not e.get("evidence_source") or int(e.get("sample_n",0)) < 1:
                continue
            weights = ("w_reach","w_prevent","w_vertical","w_compound")
            if not all(k in e for k in (*weights,"evidence_confidence","cost_penalty","risk_penalty")):
                continue
            raw = sum(Decimal(str(e[k])) for k in weights)*Decimal(str(e["evidence_confidence"]))
            raw -= Decimal(str(e["cost_penalty"])) + Decimal(str(e["risk_penalty"]))
            if raw.is_finite():
                score = max(score or 0, min(100,raw),0)
        row.update(category=category, samples=n, components=parts,
                   evidence_backed=any(e.get("evidence_source") for e in evidence),
                   score=None if score is None else str(Decimal(score).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)))
        tracks["방어" if category in ("복구","구조개선") else "발전"].append(row)
    for lane in tracks.values():
        lane.sort(key=lambda r:(Decimal(r["score"] or "-1"), r["samples"]),reverse=True)
    all_rows = tracks["방어"]+tracks["발전"]
    best = max((r for r in all_rows if r["score"] is not None),
               key=lambda r:Decimal(r["score"]),default=None)
    if not preview:
        state["growth_at"] = now
    return {"tracks":tracks, "unresolved":unknown, "questions":{
        "최대 병목":max(all_rows,key=lambda r:r["samples"],default=None),
        "공통 원인":[r["root"] for r in all_rows if r["samples"]>1],
        "최고 파급 개선":best, "과잉 방어 여부":{"hold":sweep.get("hold",{}).get("reason_counts",{}),"판정":"[미확인]"},
        "실제 증가한 능력":{"재검사 해소":len(resolved),"순증":"[미확인]"}}}


def _growth_act(growth, preview=False):
    """성장 계획 자문에서 멈추지 않는다: 증거 있는 최상위 1건을 ready 티켓으로 승격.

    게이트: evidence_source 있는 행만(집계 hold 행 제외), 대상 파일 실재만,
    루트 해시 중복 방지, 회차당 1건. 롤백은 기존 META_GROWTH_ENGINE_V1=0.
    """
    if preview or not isinstance(growth, dict):
        return []
    rows = []
    for lane in (growth.get("tracks") or {}).values():
        rows.extend(lane or [])
    rows = [r for r in rows if r.get("evidence_backed")]
    rows.sort(key=lambda r: (float(r["score"]) if r.get("score") is not None else -1,
                             r.get("samples") or 0), reverse=True)
    for r in rows:
        target = None
        for c in r.get("components") or []:
            for cand in (Path(c), Path(__file__).parent / c):
                if cand.is_file():
                    target = str(cand)
                    break
            if target:
                break
        if not target:
            continue
        root = r.get("root") or []
        sig = hashlib.sha1(("growth|" + "|".join(map(str, root)) + "|" + target).encode()).hexdigest()[:10]
        if ticket_exists(sig):
            return [f"성장승격:이미있음:{sig}"]
        tid = f"QA-GROWTH-{sig[:6]}"
        title = f"[메타루프 성장] {root[0] if root else '구조'} 근본원인 해결"
        body = f"""# [메타루프 성장] 근본원인 해결

메타루프 성장 계획이 증거 있는 발견을 자문으로 끝내지 않고 승격한 티켓이에요.
meta-loop-qa:{sig}

## 대상 파일
- {target}

## 이미 조사된 경로
- 루트: {root}
- 증상: {r.get('symptoms')}
- 표본: {r.get('samples')}건, 분류: {r.get('category')}, 점수: {r.get('score')}

## 발견 내용
- 같은 근본원인이 증거와 함께 반복 확인됐어요. 표면 증상이 아니라 루트를 고치세요.

## 패치 자리
- {target} 에서 루트 원인을 고치고, 같은 증상이 재발하지 않게 기존 검사 경로에 연결하세요.

## 확인 명령
- 고친 뒤 메타루프 재실행에서 같은 루트가 다시 승격되지 않고, 관련 검사 통과 증거를 남기세요.

## 금지 경계
- 신규 코어·DB·데몬·스위치·문서 신설 금지. 기존 부품으로 해결하세요.
- 같은 파일 동시 수정 금지, 삭제 금지.
"""
        # 270101 QB_UNIFY meta_loop: 대기/ 직접 쓰기 → qb_add 공통 접수 함수(중복·없는 파일·상한·DB거울 공통).
        rc, _got, _path, _out = _intake_ticket(
            root=str(QUEUE), title=title, content=body, source="meta_loop_growth",
            priority=2, file=target, id=tid, allow_machine_id=True, no_event=True)
        if rc != 0:
            _tail = (_out or "").strip().splitlines()[-1][:160] if (_out or "").strip() else ""
            print(f"[_growth_act] 공통 접수 미생성 rc={rc} tid={tid} {_tail}", file=sys.stderr)
            return []
        post_event(f"총괄팀: 메타루프 성장 발견을 ready 티켓 {tid}로 승격했어요 (루트 {root}, 표본 {r.get('samples')}건).")
        return [tid]
    return []


def main():
    global _META_SKIP_REASON
    _META_SKIP_REASON = ""
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="전수 검사 (버튼·대비·영어)")
    ap.add_argument("--auto", action="store_true", help="23시 전수, 그 외 가벼운 검사")
    ap.add_argument("--no-ticket", action="store_true", help="티켓 발행 없이 기록만")
    ap.add_argument("--max-rounds", type=int, default=10)
    ap.add_argument("--force-all", action="store_true", help="주기 차등 무시하고 전부 검사")
    ap.add_argument("--weekly", action="store_true", help="주간 요약 강제 실행")
    ap.add_argument("--only", default="", help="특정 앱만 검사 (쉼표 구분)")
    ap.add_argument("--app", default="", help="단일/특정 앱 분리 검사 (--only와 동일, 쉼표 구분 가능)")
    ap.add_argument("--app-budget", type=float, default=30.0, help="앱 1개당 시간 예산(초, 기본 30)")
    ap.add_argument("--button-budget", type=float, default=15.0, help="앱당 버튼 클릭 시간 예산(초, 기본 15)")
    ap.add_argument("--overall-budget", type=float, default=210.0, help="전체 실행 시간 예산(초, 기본 210)")
    ap.add_argument("--ignore-load", action="store_true", help="수동 시험용 부하 게이트 무시")
    ap.add_argument("--queue-only", action="store_true", help="제안함·보류 자동훑기만 실행")
    ap.add_argument("--ticket-template-selftest", action="store_true", help="QA 티켓 양식 합성 시험")
    ap.add_argument("--incremental-selftest", action="store_true", help="증분조사 지문 합성 시험 (270101-357)")
    args = ap.parse_args()
    if args.ticket_template_selftest:
        res = ticket_template_selftest()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.incremental_selftest:
        res = incremental_selftest()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.auto and time.localtime().tm_hour == 23:
        args.full = True
    mode = "full" if args.full else "light"
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    now = time.time()
    run_t0 = time.monotonic()
    overall_deadline = run_t0 + max(10.0, args.overall_budget)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    # 중복 실행 잠금 (flock)
    lock_fh = open(LOCK_PATH, "w", encoding="utf-8")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        rec = {"ts": ts, "mode": mode, "skipped": "이미 실행 중 (flock 잠금)"}
        _META_SKIP_REASON = "already_running"
        print(json.dumps(rec, ensure_ascii=False))
        return 0
    lock_fh.write(f"{os.getpid()} {ts}\n")
    lock_fh.flush()
    write_progress("start", mode=mode, app=args.app or args.only or "all")
    # 제안함·보류 자동훑기: 앱 검사와 같은 실행에서 같이 돈다 (무토큰)
    queue_sweep = {}
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from meta_loop_queue_sweep import sweep as queue_sweep_run
        queue_sweep = queue_sweep_run(dry_run=args.no_ticket, event_fn=post_event)
    except Exception as e:
        queue_sweep = {"error": type(e).__name__}
    # 261215-53: server.py 444 잠금 해제 10분 초과 시 메타루프 확정 고장 발행
    server_lock = {}
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from server_lock_guard import check_server_lock
        server_lock = check_server_lock(dry_run=args.no_ticket)
    except Exception as e:
        server_lock = {"error": type(e).__name__}
    if args.queue_only:
        write_status_json({"ts": ts, "queue_sweep": queue_sweep, "server_lock": server_lock}, load_state(), queue_only=True)
        write_progress("done", mode="queue_only", elapsed_sec=round(time.monotonic() - run_t0, 2))
        _META_SKIP_REASON = "queue_only"
        print(json.dumps({"ts": ts, "queue_sweep": queue_sweep, "server_lock": server_lock}, ensure_ascii=False))
        return 0
    if load1() >= 10.0 and not args.ignore_load:
        _META_SKIP_REASON = "load"
        rec = {"ts": ts, "mode": mode, "skipped": f"부하 {load1():.1f} >= 10 (신규 시작 연기)",
               "queue_sweep": queue_sweep, "server_lock": server_lock}
        with open(LOG_DIR / "history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps(rec, ensure_ascii=False))
        return 0
    from playwright.sync_api import sync_playwright
    run_id = time.strftime("%Y%m%d-%H%M%S")
    round_dir = LOG_DIR / "rounds" / run_id
    round_dir.mkdir(parents=True, exist_ok=True)
    state = load_state()
    state.setdefault("last_checked", {})
    state.setdefault("obs_counts", {})   # 7. 오탐 학습: 관찰 반복 횟수
    state.setdefault("tickets", {})      # 1. 발행 티켓 추적
    if args.weekly:
        state["last_weekly"] = 0
    seen_sigs, confirmed, rounds_log = set(), {}, []
    seen_counts = {}  # 회차별 등장 횟수 (오탐 많은 종류는 한 회차 더 봄)
    app_latest = {}
    final_results = []
    period_skipped = []
    apps = []
    only_raw = ",".join(x for x in (args.only, args.app) if x)
    only = {x.strip() for x in only_raw.split(",") if x.strip()}
    for a in APPS:
        if only and a[0] not in only:
            continue
        last = state["last_checked"].get(a[0], 0)
        if args.full or args.force_all or only or now - last >= a[4] * 3600:
            apps.append(a)
        else:
            period_skipped.append(a[0])
    # 270101-357 증분 게이트: 전수/강제/지정 검사는 그대로, 가벼운 회차만 지문 동일 앱을 건너뛴다
    incremental_skipped = []
    _inc_check, incremental_skipped, incremental_fps = incremental_plan(apps, state)
    if not (args.full or args.force_all or only) and _incremental_on():
        apps = _inc_check
    else:
        incremental_skipped = []
    incremental_info = {"candidates": len(incremental_fps), "checked": len(apps),
                        "skipped": incremental_skipped,
                        "saved_pct": round(100 * len(incremental_skipped) / len(incremental_fps), 1) if incremental_fps else 0}
    if not apps:
        # 변경 0건 회차: 브라우저·AI 호출 없이 기록만 남기고 끝낸다
        weekly = weekly_summary(state, now, args.no_ticket)
        save_state(state)
        elapsed_sec = round(time.monotonic() - run_t0, 2)
        rec = {"ts": ts, "mode": mode, "run_id": run_id, "load": round(load1(), 2),
               "elapsed_sec": elapsed_sec, "rounds": [], "confirmed_defects": 0,
               "observations": [], "tickets_created": [], "resolved_since_last": 0,
               "judgments": [], "proposals": [], "reopened": [], "weekly": weekly,
               "apps_checked": [], "apps_period_skipped": period_skipped,
               "apps_incremental_skipped": incremental_skipped,
               "incremental": incremental_info,
               "apps_skipped": [], "apps_excluded": EXCLUDED_APPS,
               "queue_sweep": queue_sweep, "server_lock": server_lock}
        write_progress("done", mode=mode, elapsed_sec=elapsed_sec,
                       apps_checked=[], confirmed=0)
        with open(LOG_DIR / "history.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _atomic_write_text(LOG_DIR / "latest.json", json.dumps(rec, ensure_ascii=False, indent=1))
        write_status_json(rec, state)
        print(json.dumps(rec, ensure_ascii=False))
        return 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        for rnd in range(1, args.max_rounds + 1):
            if time.monotonic() >= overall_deadline:
                break
            shot_dir = round_dir / f"round{rnd}_shots"
            results = run_round(
                browser, apps, args.full, shot_dir,
                app_budget=args.app_budget, button_budget=args.button_budget,
                overall_deadline=overall_deadline, rnd=rnd)
            for r in results:
                app_latest[r["app"]] = r
                if "defects" in r:
                    state["last_checked"][r["app"]] = now
            final_results = list(app_latest.values())
            round_sigs = {}
            for r in results:
                for d in r.get("defects", []):
                    round_sigs[d["sig"]] = (r, d)
            new_sigs = set(round_sigs) - seen_sigs
            # 교차검증: 2회 연속 보인 고장만 확정. 사라진 건 오탐 후보로 기록.
            for sig, (r, d) in round_sigs.items():
                seen_counts[sig] = seen_counts.get(sig, 0) + 1
                # 오탐이 잦았던 종류는 3회, 평소는 2회 연속이면 확정
                fp = state["gate"].get(d["kind"], {}).get("false_positives", 0)
                need = 3 if fp >= 3 else 2
                if d["hard"] and seen_counts[sig] >= need:
                    confirmed[sig] = (r, d)
            vanished = seen_sigs - set(round_sigs)
            for sig in vanished:
                kind = state["open"].get(sig, {}).get("kind")
                if kind:
                    state["gate"].setdefault(kind, {"first_seen": now, "false_positives": 0, "mode": "warn"})
                    state["gate"][kind]["false_positives"] += 1
                    state["gate"][kind]["samples"] = 0  # 오탐이 나오면 연속 표본 초기화
            rec_r = {"round": rnd, "role": {1: "앱 고장 찾기", 2: "검사기 오탐·미탐 교차검증"}.get(rnd, "고친 것 재검사·새 발견 확인"),
                     "apps": [r["app"] for r in results], "defects": len(round_sigs),
                     "new": len(new_sigs), "confirmed_so_far": len(confirmed),
                     "vanished": len(vanished), "results": results}
            (round_dir / f"round{rnd}.json").write_text(
                json.dumps(rec_r, ensure_ascii=False, indent=1), encoding="utf-8")
            rounds_log.append({k: rec_r[k] for k in ("round", "role", "defects", "new", "confirmed_so_far", "vanished")})
            seen_sigs |= set(round_sigs)
            if not round_sigs:
                break  # 고장 없음, 멈춤
            hard_pending = any(d["hard"] and sig not in confirmed
                               for sig, (r, d) in round_sigs.items())
            if rnd >= 2 and not hard_pending:
                break  # 관찰만 남음 — 회차 반복해도 확정 안 됨, 멈춤
            if rnd >= 3 and not new_sigs:
                break
            # 다음 회차는 고장 있는 앱만 다시 본다
            bad_apps = {r["app"] for r in results if r.get("defects")}
            apps = [a for a in APPS if a[0] in bad_apps]
            if load1() > 10 and not args.ignore_load:
                break
        browser.close()
    _record_incremental(state, incremental_fps, final_results)  # 270101-357
    # 확정 고장만 앱별로 묶어 티켓. 관찰(soft/의심)은 기록만.
    tickets, observations = [], []
    by_app = {}
    for sig, (r, d) in confirmed.items():
        by_app.setdefault(r["app"], (r, []))[1].append(d)
    for r in final_results:
        for d in r.get("defects", []):
            if d["sig"] not in confirmed:
                observations.append({"app": r["app"], "kind": d["kind"], "detail": d["detail"]})
    for app, (r, defects) in by_app.items():
        sig_src = app + "|" + "|".join(sorted(d["sig"] for d in defects))
        sig = hashlib.sha1(sig_src.encode()).hexdigest()[:10]
        modes = {gate_mode(state, d["kind"], now) for d in defects}
        for d in defects:
            state["open"][d["sig"]] = {"app": app, "kind": d["kind"], "detail": d["detail"],
                                       "first_seen": state["open"].get(d["sig"], {}).get("first_seen", now),
                                       "last_seen": now, "gate": gate_mode(state, d["kind"], now)}
        urgent = any(d["kind"] in URGENT_KINDS for d in defects)
        if args.no_ticket:
            continue
        if ticket_exists(sig):
            tickets.append(f"{app}:이미있음")
        else:
            tid = make_ticket(app, r["project"], defects, sig, r.get("shot"),
                              prio=1 if urgent else 2)
            tickets.append(tid + ("(긴급)" if urgent else "")
                           + ("(차단승격)" if "block" in modes else ""))
            state["tickets"][sig] = {"app": app, "ticket": tid,
                                     "defect_sigs": [d["sig"] for d in defects],
                                     "reopened": state["tickets"].get(sig, {}).get("reopened", 0)}
    # 6+7. 관찰이 3회 이상 반복되면 오탐이 아니라 구조 문제로 승격
    escalated = []
    for o in observations:
        key = f"{o['app']}|{o['kind']}|{o['detail'].split()[0] if o['detail'] else ''}"
        state["obs_counts"][key] = state["obs_counts"].get(key, 0) + 1
        if state["obs_counts"][key] >= 3 and not args.no_ticket:
            sig = hashlib.sha1(("obs|" + key).encode()).hexdigest()[:10]
            if not ticket_exists(sig):
                proj = next((a[3] for a in APPS if a[0] == o["app"]), "협업관제_큐구조")
                tid = make_ticket(o["app"], proj,
                                  [{"kind": o["kind"] + "(반복관찰)",
                                    "detail": o["detail"] + " — 3회 이상 반복. 숫자면 단일 출처로 합치거나 범위 표시를 붙이세요"}],
                                  sig, None)
                escalated.append(tid)
                state["obs_counts"][key] = 0
    tickets.extend(escalated)
    checked_apps = {r["app"] for r in final_results if "defects" in r}
    seen_keys = {f"{o['app']}|{o['kind']}|{o['detail'].split()[0] if o['detail'] else ''}"
                 for o in observations}
    for key in list(state["obs_counts"]):
        if key.split("|")[0] in checked_apps and key not in seen_keys:
            state["obs_counts"][key] -= 1
            if state["obs_counts"][key] <= 0:
                del state["obs_counts"][key]

    # 1. 고친 뒤 자동 재검사: 완료된 티켓의 고장이 아직 있으면 다시 열기
    reopened = []
    current_all = {d["sig"] for r in final_results for d in r.get("defects", [])}
    for sig, info in list(state["tickets"].items()):
        loc, path = ticket_location(sig)
        if loc != "완료":
            continue
        still = [x for x in info["defect_sigs"] if x in current_all]
        checked = info["app"] in {r["app"] for r in final_results if "defects" in r}
        if still and checked and not args.no_ticket:
            dest = QUEUE / "대기" / path.name
            if not dest.exists():
                body = path.read_text(encoding="utf-8", errors="ignore")
                body = body.replace("status: 완료", "status: 대기")
                body += (f"\n\n## 자동 재검사 다시 열림 {ts}\n"
                         "완료 뒤 자동검사에서 같은 고장이 아직 보여요. 다시 고치고 재검사 증거를 붙이세요.\n")
                _atomic_write_text(dest, body)
                path.unlink()
                info["reopened"] = info.get("reopened", 0) + 1
                reopened.append(f"{info['ticket']}({info['reopened']}회)")
        elif checked and not still:
            del state["tickets"][sig]  # 고장 사라짐 확인, 추적 종료

    # 지난번 열려 있던 고장이 이번에 없으면 고친 것 재검사 통과로 닫음
    resolved = []
    current_sigs = {d["sig"] for r in final_results for d in r.get("defects", [])}
    checked_apps = {r["app"] for r in final_results if "defects" in r}
    for sig in list(state["open"]):
        if sig not in current_sigs and state["open"][sig]["app"] in checked_apps:
            resolved.append(state["open"].pop(sig))
    save_state(state)

    # ---- 메타 판정(질문 5개·L1~L5) + 개선 반영 경로 ----
    kind_counts = {}
    for sig, (r, d) in confirmed.items():
        kind_counts[d["kind"]] = kind_counts.get(d["kind"], 0) + 1
    judgments, proposals = [], []
    for app, (r, defects) in by_app.items():
        for d in defects:
            n_same = kind_counts[d["kind"]]
            pattern = n_same >= 2
            route_to = "제안함(패턴·구조)" if pattern else "바로 고침/티켓(단일 앱)"
            judgments.append({
                "app": app, "kind": d["kind"], "detail": d["detail"],
                "L1_현상": f"{app} {d['kind']}: {d['detail']}",
                "L2_패턴": f"같은 종류 {n_same}곳" + (" — 패턴" if pattern else " — 단일"),
                "L3_시스템원인": "규칙과 실행 어긋남 의심" if d["kind"] in ("버튼무반응", "요청실패", "콘솔오류") else "단일 출처/표시 문제 의심",
                "L4_근본원인": "담당자가 5Why로 확정 (자동 판정은 후보까지)",
                "L5_해결": route_to,
                "질문5": {
                    "1건인가N건인가": f"{n_same}건",
                    "규칙과실행일치": "어긋남 의심" if d["kind"] in ("버튼무반응", "요청실패") else "확인 필요",
                    "단일진실": "아님 의심" if "숫자" in d["kind"] else "해당 없음",
                    "자동차단작동": gate_mode(state, d["kind"], now),
                    "오래유지": "규칙·파일·단계·숫자 중 하나 줄이는 고침 우선"},
                "반영경로": route_to})
            if pattern and not args.no_ticket:
                pf = QUEUE / "제안함" / f"{time.strftime('%Y-%m-%d')}_메타루프_{d['kind']}_패턴.md"
                if not pf.exists():
                    pf.write_text(f"# [메타루프 제안] {d['kind']} 패턴\n\n"
                                  f"자동검사에서 같은 종류 고장이 {n_same}곳에서 확정됐어요.\n"
                                  f"예: {app} {d['detail']}\n\n구조로 막는 방법을 제안함에 올려요. "
                                  f"승인되면 대표 티켓으로 합쳐요.\n", encoding="utf-8")
                    proposals.append(pf.name)
    (round_dir / "judgment.json").write_text(
        json.dumps(judgments, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        growth = _growth_plan(confirmed, queue_sweep, resolved, state, now, args.no_ticket)
    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError) as exc:
        growth = {"unverified":type(exc).__name__}
    if isinstance(growth, dict) and "unverified" not in growth:
        try:
            growth["acted"] = _growth_act(growth, preview=args.no_ticket)
            tickets.extend(growth["acted"])
        except Exception as exc:
            growth["acted"] = [f"승격실패:{type(exc).__name__}"]
    weekly = weekly_summary(state, now, args.no_ticket)
    save_state(state)
    elapsed_sec = round(time.monotonic() - run_t0, 2)
    rec = {"ts": ts, "mode": mode, "run_id": run_id, "load": round(load1(), 2),
           "elapsed_sec": elapsed_sec,
           "budgets": {"app": args.app_budget, "button": args.button_budget, "overall": args.overall_budget},
           "rounds": rounds_log, "confirmed_defects": len(confirmed),
           "observations": observations, "tickets_created": tickets,
           "resolved_since_last": len(resolved), "judgments": judgments, "proposals": proposals,
           "reopened": reopened, "weekly": weekly,
           "apps_checked": [r["app"] for r in final_results if "defects" in r],
           "apps_period_skipped": period_skipped,
           "apps_incremental_skipped": incremental_skipped,
           "incremental": incremental_info,
           "apps_skipped": [r["app"] for r in final_results if "skipped" in r],
           "apps_excluded": EXCLUDED_APPS,
           "queue_sweep": queue_sweep}
    if growth is not None:
        rec["growth"] = growth
    write_progress("done", mode=mode, elapsed_sec=elapsed_sec,
                   apps_checked=rec["apps_checked"], confirmed=len(confirmed))
    with open(LOG_DIR / "history.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    _atomic_write_text(LOG_DIR / "latest.json", json.dumps(rec, ensure_ascii=False, indent=1))
    write_status_json(rec, state)
    urgent_apps = [a for a, (_, ds) in by_app.items()
                   if any(d["kind"] in URGENT_KINDS for d in ds)]
    if (confirmed or reopened) and not args.no_ticket:
        bad = ", ".join(f"{a} {len(ds)}건" for a, (_, ds) in by_app.items())
        head = "긴급 " if urgent_apps else ""
        post_event(f"총괄팀: {head}메타루프 자동검사({mode}, {len(rounds_log)}회차) 확정 고장 {len(confirmed)}건 — {bad}. "
                   f"티켓 {tickets}. 다시 열린 티켓 {reopened}. 작은 건 바로 고치고 재검사하세요.")
    print(json.dumps(rec, ensure_ascii=False))
    return _exit_rc(len(confirmed))


def _exit_rc(findings):
    """EXIT_CONTRACT_V1: 0=정상, 2=정상 실행+결함 발견, 1=진짜 크래시만."""
    try:
        sys.path.insert(0, os.path.expanduser("~/.hermes/shared/lib"))
        import exit_contract as _ec
        return _ec.finish_code(findings)
    except Exception:
        return 2 if findings else 0




# === 261228 HUBTOP3-SLOT1 META_DEEP_GATE_V1 (기본 ON · 롤백 =0) ===
#   meta-loop-qa 가 24h 에 10회 rc=2 로 잡히던 원인:
#   (1) 부하로 main() 이 '신규 시작 연기'(skip) 로 0을 반환한 뒤에도 __main__ 이 심층 프로브(HTTP·r62)를
#       그대로 실행해 고부하에서 타임아웃 → defect → rc=2,
#   (2) 회로차단기 열림(hub_cb_open)은 허브가 이미 제어 중인 일시 상태인데 결함으로 세어 rc=2.
#   고침: main 이 연기한 회차는 심층 프로브를 건너뛰고, 프로브 시점에도 부하가 높으면 연기한다.
#       hub_cb_open 은 defects 가 아니라 warnings 로 분리한다.
#   롤백(1초): META_DEEP_GATE_V1=0 → 예전처럼 항상 프로브·cb_open 결함 처리.
_META_SKIP_REASON = ""          # main() 이 "신규 시작 연기" 로 끝난 이유(빈값=정상 실행)
_META_DEEP_LOAD_GATE = 10.0


def deep_probes_should_run(skip_reason="", load_val=None, env=None):
    """심층 프로브 실행 여부 (bool, 이유). META_DEEP_GATE_V1=0 → 항상 실행(예전 동작)."""
    _env = env if env is not None else os.environ
    if str(_env.get("META_DEEP_GATE_V1", "1")).strip() == "0":
        return True, ""
    if skip_reason:
        return False, "main_skipped:" + str(skip_reason)
    try:
        _lv = load1() if load_val is None else float(load_val)
    except Exception:
        _lv = 0.0
    try:
        _gate = float(_env.get("META_DEEP_LOAD_GATE", _META_DEEP_LOAD_GATE) or _META_DEEP_LOAD_GATE)
    except ValueError:
        _gate = _META_DEEP_LOAD_GATE
    if _lv >= _gate:
        return False, "load_high:%.1f>=%.0f" % (_lv, _gate)
    return True, ""


def _deep_urlopen(url, timeout=None):
    """심층 프로브 HTTP GET — META_DEEP_HTTP_RETRY_V1(기본 1) 이면 일시 오류 1회 재시도(부하 타임아웃 오탐 완화)."""
    import urllib.request as _ur
    try:
        _to = float(timeout if timeout is not None else (os.environ.get("META_DEEP_HTTP_TIMEOUT_SEC") or 8))
    except ValueError:
        _to = 8.0
    _retry = str(os.environ.get("META_DEEP_HTTP_RETRY_V1", "1")).strip() != "0"
    try:
        return _ur.urlopen(url, timeout=_to)
    except Exception:
        if not _retry:
            raise
        time.sleep(0.4)
        return _ur.urlopen(url, timeout=_to)


def _cb_defect_split(cb_open, env=None):
    """hub_cb_open 분류: META_DEEP_GATE_V1 이면 cb_open 은 warnings 로 분리한다."""
    _env = env if env is not None else os.environ
    if cb_open and str(_env.get("META_DEEP_GATE_V1", "1")).strip() == "0":
        return [f"hub_cb_open:{cb_open[:3]}"], []
    if cb_open:
        return [], [f"hub_cb_open:{cb_open[:3]}"]
    return [], []


def run_deep_probes():
    """META_DEEP_PROBES_V1: 파일 존재가 아닌 실제 응답·데이터·허브·역참조 심층 점검."""
    if os.getenv("META_DEEP_PROBES_V1", "1") == "0":
        return {"ok": True, "skipped": True, "defects": []}
    import urllib.request, time as _t
    from pathlib import Path as _P
    hh = _P.home() / ".hermes"
    defects = []
    warnings = []
    checks = {}

    # 1. Core app HTML HTTP 200 + anti-truncation size guard (>= 100KB)
    # 261227-APPS_HEALTH_SIZE_V2: study/invest 는 모듈 분리로 HTML 자체가 가벼워졌다(정상 200, ~47/~42KB).
    # 옛 study=150KB·invest=50KB 기준은 오탐 → 현실 기준으로 낮춘다. 롤백: APPS_HEALTH_SIZE_V2=0
    _app_min_kb = [
        ("/music.html", 100),
        ("/study.html", 150),
        ("/shift.html", 50),
        ("/invest.html", 50),
    ]
    if os.getenv("APPS_HEALTH_SIZE_V2", "1") != "0":
        _app_min_kb = [
            ("/music.html", 100),
            ("/study.html", 30),
            ("/shift.html", 50),
            ("/invest.html", 20),
        ]
    # STUDY_V2_WATCH_V1 (261227): 공부방 정본 /study-v2/ 검사(리다이렉트 스텁 /study.html 제외). 롤백: STUDY_V2_WATCH_V1=0
    if os.getenv("STUDY_V2_WATCH_V1", "1") != "0":
        _app_min_kb = [(("/study-v2/", 10) if _p == "/study.html" else (_p, _k)) for _p, _k in _app_min_kb]
    for app_path, min_kb in _app_min_kb:
        try:
            with _deep_urlopen(f"{BASE}{app_path}") as resp:
                body = resp.read()
                kb = len(body) // 1024
                checks[app_path] = f"{resp.status}:{kb}KB"
                if resp.status != 200 or kb < min_kb:
                    defects.append(f"app_corrupt:{app_path}={resp.status}/{kb}KB<{min_kb}KB")
                # STUDY_V2_WATCH_V1 (261227): /study-v2/ 껍데기·모듈·CSS 무결성(실제로 깨지면 FAIL)
                if app_path == "/study-v2/" and os.getenv("STUDY_V2_WATCH_V1", "1") != "0":
                    _v2d = DASH / "study-v2"
                    _v2t = body.decode("utf-8", errors="ignore")
                    _v2miss = [m for m in ('id="subject-switcher"', 'modules/state.js', 'modules/quiz_engine.js', 'SV2.boot()') if m not in _v2t]
                    for _rel in re.findall(r'<script src="\./([^"?]+)', _v2t):
                        _mp = _v2d / _rel
                        if not _mp.exists() or _mp.stat().st_size < 100:
                            _v2miss.append("module:" + _rel)
                    _v2css = _v2d / "study-v2.css"
                    if not _v2css.exists() or _v2css.stat().st_size < 500:
                        _v2miss.append("css:study-v2.css")
                    if _v2miss:
                        defects.append("app_corrupt:/study-v2/=missing:" + ",".join(_v2miss[:4]))
                # APP_INVARIANT_V1: domain/UX/READ_ONLY HTML checks (0 extra HTTP calls)
                if os.getenv("APP_INVARIANT_V1", "1") != "0":
                    import re as _re_inv
                    _ht = body.decode("utf-8", errors="ignore")
                    _ht_vis = _re_inv.sub(r"/\*[\s\S]*?\*/|<!--[\s\S]*?-->", "", _ht)
                    if app_path == "/music.html" and _re_inv.search(r"(/mnt/nas|NAS\s*서버|\.hermes)", _ht_vis):
                        defects.append("music_internal_term_exposed")
                    elif app_path == "/study.html":
                        for _bad in ("임시문항", "테스트문항", "60일 전 법령", "VVVF"):
                            if _bad in (_re_inv.sub(r"(?is)<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", _ht) if os.getenv("STUDY_BANNED_HTML_ONLY_V1", "1") != "0" else _ht):
                                defects.append(f"study_banned:{_bad}")
                    elif app_path == "/invest.html" and _re_inv.search(r"/api/(order|buy|sell)\b", _ht):
                        defects.append("invest_readonly_violation")
        except Exception as e:
            checks[app_path] = f"ERR:{type(e).__name__}"
            defects.append(f"app_down:{app_path}={type(e).__name__}")

    # 2. Study API live payload check (기계의진리 active pool > 0)
    try:
        with _deep_urlopen(f"{BASE}/api/study/question-bank?limit=3") as resp:
            jd = json.loads(resp.read().decode("utf-8"))
            tot = jd.get("total_matched", 0)
            checks["study_qbank_api"] = f"total={tot}"
            if tot < 500:
                defects.append(f"study_api_low:{tot}<500")
    except Exception as e:
        checks["study_qbank_api"] = f"ERR:{type(e).__name__}"
        defects.append(f"study_api_err:{type(e).__name__}")

    # 3. Hub receipt staleness (>2h for p15m/hourly) & circuit-breaker open check
    cb_dir = hh / "state/hub_cb"
    cb_open = []
    if cb_dir.exists():
        for p in cb_dir.glob("*.json"):
            try:
                if json.loads(p.read_text(encoding="utf-8")).get("open_until", 0) > _t.time():
                    cb_open.append(p.stem)
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    _cb_def, _cb_warn = _cb_defect_split(cb_open)
    defects.extend(_cb_def)
    warnings.extend(_cb_warn)
    checks["hub_cb_open"] = len(cb_open)

    stale_hubs = []
    for hn in ("hub37_p15m_queue.json", "hub37_p15m_apps.json", "hub37_hourly.json"):
        rp = hh / "state/receipts" / hn
        if rp.exists():
            age_m = (_t.time() - rp.stat().st_mtime) / 60
            if age_m > 120:
                stale_hubs.append(f"{hn}:{int(age_m)}m")
        else:
            stale_hubs.append(f"{hn}:missing")
    if stale_hubs:
        defects.append(f"hub_stale:{stale_hubs}")
    checks["hub_stale"] = stale_hubs

    # 4. Queue/대기 junk (.bak / .tmp) pollution check
    wd = hh / "local_queue/백로그_큐/대기"
    junk = [p.name for p in wd.iterdir() if p.is_file() and (".bak" in p.name or p.name.endswith(".tmp"))] if wd.exists() else []
    checks["wait_junk"] = len(junk)
    if junk:
        defects.append(f"wait_junk:{len(junk)}")

    # 5. Reuse r62_compound_wiring_audit (reverse-ref, old path, timers, KG!)
    try:
        sys.path.insert(0, str(hh / "scripts"))
        import zero_routines as _zr
        r62_res = _zr.r62_compound_wiring_audit(apply=False)
        checks["r62_ok"] = r62_res.get("ok")
        if not r62_res.get("ok"):
            defects.append(f"r62_ng:{r62_res.get('detail')}")
    except Exception as e:
        checks["r62_ok"] = f"ERR:{type(e).__name__}"

    return {"ok": len(defects) == 0, "checks": checks, "defects": defects, "warnings": warnings}




# === QA_UI6_V1 (31탄 · UI 6대 절대 기준 Playwright 런타임 QA · 롤백: QA_UI6_V1=0) ===
def run_ui6_runtime_qa(base_url="http://127.0.0.1:8082", apps=("invest.html", "music.html", "study.html", "shift.html")):
    import os as _os, re as _re, json as _json, time as _time
    if _os.getenv("QA_UI6_V1", "1") == "0":
        return {"ok": True, "skipped": "QA_UI6_V1=0"}
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        return {"ok": False, "error": f"playwright_missing:{e}"}
    ISO_RE = _re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
    VIEWS = [("m390", 390, 844), ("i768", 768, 1024), ("d1024", 1024, 768)]
    report = {"ts": _time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "apps": {}, "ok": True}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        for app in apps:
            app_res = {"ok": True, "views": {}}
            for vname, vw, vh in VIEWS:
                ctx = b.new_context(viewport={"width": vw, "height": vh}, is_mobile=(vw <= 640), has_touch=(vw <= 768))
                pg = ctx.new_page()
                try:
                    pg.goto(f"{base_url}/{app}", wait_until="domcontentloaded", timeout=15000)
                    pg.wait_for_timeout(600)
                    m = pg.evaluate("""() => {
                      const vw = document.documentElement.clientWidth;
                      const sw = document.documentElement.scrollWidth;
                      const hdr = document.querySelector('header');
                      const hdrH = hdr ? Math.round(hdr.getBoundingClientRect().height) : 0;
                      const over = [...document.querySelectorAll('*')].filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && r.right > vw + 2;
                      }).length;
                      const canScroll = document.documentElement.scrollHeight > document.documentElement.clientHeight;
                      let y0 = window.scrollY;
                      if (canScroll) window.scrollTo(0, 120);
                      const scrollMoved = !canScroll || window.scrollY > y0;
                      const visTxt = (document.body.innerText || '');
                      const rawIso = (visTxt.match(/\b\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}/g) || []).length;
                      const bodyOvHidden = getComputedStyle(document.body).overflowY === 'hidden' || getComputedStyle(document.documentElement).overflowY === 'hidden';
                      return {
                        vw, sw, h_scroll: sw > vw + 1,
                        scroll_ok: scrollMoved && !bodyOvHidden,
                        header_h: hdrH,
                        right_clip: over,
                        raw_iso: rawIso,
                      };
                    }""")
                    m["ok"] = (not m["h_scroll"]) and m["scroll_ok"] and (m["right_clip"] <= 5) and (m["raw_iso"] == 0)
                    if not m["ok"]:
                        app_res["ok"] = False
                        report["ok"] = False
                    app_res["views"][vname] = m
                except Exception as ex:
                    app_res["views"][vname] = {"ok": False, "error": str(ex)[:100]}
                    app_res["ok"] = False
                    report["ok"] = False
                finally:
                    ctx.close()
            report["apps"][app] = app_res
        b.close()
    # Save latest snapshot atomically
    out_p = Path.home() / ".hermes/state/ui6_runtime_qa.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = out_p.with_suffix(".tmp")
    _atomic_write_text(tmp_p, _json.dumps(report, ensure_ascii=False, indent=2))
    tmp_p.replace(out_p)
    return report
# === /QA_UI6_V1 ===

if __name__ == "__main__":
    if "--ticket-template-selftest" in sys.argv or "--incremental-selftest" in sys.argv:
        sys.exit(main())
    sys.path.insert(0, os.path.expanduser("~/.hermes/shared/lib"))
    import receipt as _rcpt
    with _rcpt.receipt_guard("meta-loop-qa") as _st:
        try:
            _rc = main()
        except BaseException:
            _st["rc"] = 1
            raise
        _st["rc"] = _rc
        try:
            _dp_run, _dp_why = deep_probes_should_run(globals().get("_META_SKIP_REASON", ""))
            if _dp_run:
                _dp = run_deep_probes()
                _st["deep_probes"] = _dp
                if not _dp.get("ok") and _rc == 0:
                    _rc = 2
                _st["summary"] = "auto rc=%s deep=%s%s" % (
                    _rc, "OK" if _dp.get("ok") else len(_dp.get("defects", [])),
                    (" warn=%d" % len(_dp.get("warnings") or [])) if _dp.get("warnings") else "")
            else:
                _st["deep_probes"] = {"ok": True, "skipped": _dp_why, "defects": [], "warnings": []}
                _st["summary"] = "auto rc=%s deep=skip(%s)" % (_rc, _dp_why)
        except Exception:
            _st["summary"] = "auto rc=%s" % _rc
        _st["rc"] = _rc
    sys.exit(_rc)


