#!/usr/bin/env python3
"""앱 로컬 8082 + 공개 주소 HTTP 200 + 정적 JS 문법 감시 (0원).
이상 시에만 #앱QA wake (쿨다운 3600초), 정상 시 절대 wake 없음."""
import concurrent.futures
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

LOCAL_TARGETS = [
    ("dash", "http://127.0.0.1:8082/"),
    ("shift_local", "http://127.0.0.1:8082/shift-app"),
    ("music_local", "http://127.0.0.1:8082/music-app"),
    ("study_local", "http://127.0.0.1:8082/study-app"),
    # 261228 BUNDLE-C: 7앱 건강표 공백 — 협업관제·투자·건강·디자인스튜디오 추가
    ("collab_local", "http://127.0.0.1:8082/collab"),
    ("invest_local", "http://127.0.0.1:8082/invest.html"),
    ("health_local", "http://127.0.0.1:8082/health.html"),
    ("design_local", "http://127.0.0.1:8082/design-studio/"),
]
PUBLIC_TARGETS = [
    ("music_pub", "https://musewave-music.pages.dev/"),
    ("shift_pub", "https://musewave-music.pages.dev/shift/"),
    ("study_pub", "https://musewave-music.pages.dev/study"),
    ("collab_pub", "https://musewave-music.pages.dev/collab"),
]
DASH_DIR = "/home/fred9303/.hermes/services/runtime/dashboard"
COOLDOWN_FILE = "/tmp/app_health_zero_wake.ts"

# 261220-1137: 이 검사는 zero_routines.py 가 45초 컷으로 부른다(_run_zero_script).
# 예전엔 주소 8개를 한 줄로 세워 재시도(8+12+12초)까지 하다 보니 45초를 넘겨
# TimeoutExpired -> NG -> zero-routines.service 자체가 exit 1 로 죽었다.
# 이제 전 주소를 동시에 던지고, 전체 예산을 25초로 잘라 45초 안에 반드시 끝난다.
URL_BUDGET = 25.0      # 주소 검사 전체 예산(초)
FIRST_TIMEOUT = 6      # 첫 시도
RETRY_TIMEOUT = 8      # 재시도 1회
URL_TRIES = 2
MAX_WORKERS = 8

# 261228 APP_HEALTH_SHARE_V1: r03_app_health 와 8082 로컬 4주소 HTTP 결과를 1회 공유(롤백 APP_HEALTH_SHARE_V1=0)
SHARE_URL_PREFIX = "http://127.0.0.1:8082/"
APP_HTTP_SHARE_TTL = 180

# 261228 APP_CACHE_IMMUNITY_V1 (#196): 4대 앱 HTML 의 정적 자산 ?v= 해시가 실물과 어긋나면 WARN 검출
#   (배포 뒤 HTML 만 옛 ?v= 로 남으면 브라우저가 옛 JS/CSS 를 캐시에서 계속 써 화면이 어긋난다)
#   ?v= 값이 8자리 16진수(해시 형식)일 때만 실물 본문의 sha256/md5/sha1 앞8자와 대조한다.
#   날짜·버전 토큰(예: 261227g)은 해시가 아니라 건너뛴다. 롤백: APP_CACHE_IMMUNITY_V1=0.
APP_CACHE_PAGES = [
    ("music", "http://127.0.0.1:8082/music.html"),
    ("shift", "http://127.0.0.1:8082/shift.html"),
    ("study", "http://127.0.0.1:8082/study-v2/"),
    ("invest", "http://127.0.0.1:8082/invest.html"),
]
APP_CACHE_BUDGET = 8.0
_VX_HASH_RE = re.compile(r"^[0-9a-f]{8}$")
_VX_REF_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""")


def _cache_immunity_on():
    return os.environ.get("APP_CACHE_IMMUNITY_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _share_on():
    return os.environ.get("APP_HEALTH_SHARE_V1", "1") != "0"


def _share_ttl():
    try:
        return float(os.environ.get("APP_HEALTH_SHARE_TTL", "180") or 180)
    except Exception:
        return float(APP_HTTP_SHARE_TTL)


def _share_file():
    return os.path.join(os.path.expanduser("~"), ".hermes", "state", "app_http_health_last.json")


def _share_read(now=None):
    try:
        with open(_share_file(), encoding="utf-8") as f:
            d = json.load(f)
        urls = d.get("urls") if isinstance(d, dict) else None
        if not isinstance(urls, dict):
            return {}
        ttl = _share_ttl()
        now = time.time() if now is None else now
        return {u: e for u, e in urls.items()
                if isinstance(e, dict) and now - float(e.get("ts") or 0) <= ttl}
    except Exception:
        return {}


def _share_write(fresh, now=None):
    try:
        now = time.time() if now is None else now
        urls = _share_read(now)
        urls.update(fresh or {})
        p = _share_file()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": now, "urls": urls}, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        _ = None  # 261229-620: 공유 캐시 파일 저장 실패 — 다음 회차에 다시 기록


def _entry_bad(name, e):
    err = str(e.get("err") or "")
    if err:
        return "%s=%s" % (name, err)
    code = int(e.get("code") or 0)
    nbytes = int(e.get("bytes") or 0)
    if code != 200 or nbytes < 200:
        return "%s=%s(%dB)" % (name, code, nbytes)
    return None


def _fetch_once(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "zero-check"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(2048)
        return r.status, len(body)


def _probe_target_raw(name, url, deadline):
    """한 주소를 재시도까지 해 본다. (정상이면 None 아니면 짧은 사유, 기록용 dict)."""
    last = None
    entry = {"code": 0, "bytes": 0, "err": ""}
    for i in range(URL_TRIES):
        left = deadline - time.time()
        if left <= 0.5:
            why = last.split("=", 1)[1] if (last and "=" in last) else "시간초과(예산)"
            entry = {"code": 0, "bytes": 0, "err": why}
            return (last or "%s=시간초과(예산)" % name), entry
        tmo = FIRST_TIMEOUT if i == 0 else RETRY_TIMEOUT
        try:
            status, nbytes = _fetch_once(url, min(tmo, max(left, 0.5)))
            entry = {"code": status, "bytes": nbytes, "err": ""}
            if status != 200 or nbytes < 200:
                last = "%s=%s(%dB)" % (name, status, nbytes)
            else:
                return None, entry
        except Exception as e:
            entry = {"code": 0, "bytes": 0, "err": type(e).__name__}
            last = "%s=%s" % (name, type(e).__name__)
        if i + 1 < URL_TRIES and deadline - time.time() > 1.5:
            time.sleep(1)
    return last, entry


def _probe_target(name, url, deadline):
    """한 주소를 재시도까지 해 본다. 정상이면 None, 아니면 짧은 사유."""
    return _probe_target_raw(name, url, deadline)[0]


def check_urls(targets, budget=URL_BUDGET):
    if not targets:
        return []
    share = _share_on()
    cache = _share_read() if share else {}
    todo, bad = [], []
    for n, u in targets:
        e = cache.get(u) if share else None
        if e is not None:
            r = _entry_bad(n, e)
            if r:
                bad.append(r)
        else:
            todo.append((n, u))
    fresh = {}
    if todo:
        deadline = time.time() + budget
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(todo)))
        try:
            futs = {ex.submit(_probe_target_raw, n, u, deadline): (n, u) for n, u in todo}
            for f in concurrent.futures.as_completed(futs, timeout=budget + 5):
                nu = futs[f]
                try:
                    r, entry = f.result()
                except Exception as e:
                    r = "%s=%s" % (nu[0], type(e).__name__)
                    entry = {"code": 0, "bytes": 0, "err": type(e).__name__}
                if r:
                    bad.append(r)
                if share and nu[1].startswith(SHARE_URL_PREFIX):
                    entry = dict(entry or {})
                    entry["ts"] = time.time()
                    fresh[nu[1]] = entry
        except concurrent.futures.TimeoutError:
            bad.append("urls=시간초과(%ds)" % int(budget))
        finally:
            ex.shutdown(wait=False)
    if share and fresh:
        _share_write(fresh)
    return bad


def check_js_syntax():
    node = shutil.which("node")
    if not node:
        return ["js:node없음"]  # 261219-DHC1: 검사가 안 됐는데 OK로 보고하지 않기
    if not os.path.isdir(DASH_DIR):
        return ["js:대시보드폴더없음"]
    bad = []
    js_files = sorted(glob.glob(os.path.join(DASH_DIR, "static", "*.js")))[:20]
    for jf in js_files:
        try:
            p = subprocess.run([node, "--check", jf], capture_output=True, text=True, timeout=5)
            if p.returncode != 0:
                bad.append("js:%s" % os.path.basename(jf))
        except Exception as e:
            bad.append("js:%s(%s)" % (os.path.basename(jf), type(e).__name__))
    return bad


def _vx_get(url, timeout=4.0, limit=8 * 1024 * 1024):
    req = urllib.request.Request(url, headers={"User-Agent": "zero-check", "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def check_cache_immunity(pages=None, budget=None, timeout=4.0):
    """4대 앱 HTML 의 ?v= 8자리 해시가 실제 자산 본문과 다르면 경고 문자열 목록(없으면 [])을 돌려준다."""
    pages = list(APP_CACHE_PAGES if pages is None else pages)
    deadline = time.time() + float(APP_CACHE_BUDGET if budget is None else budget)
    warns = []
    for name, page_url in pages:
        try:
            html = _vx_get(page_url, timeout=timeout).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            warns.append("%s=HTML못읽음(%s)" % (name, type(e).__name__))
            continue
        seen = set()
        for ref in _VX_REF_RE.findall(html):
            if "?v=" not in ref or ref in seen:
                continue
            seen.add(ref)
            path, _, qs = ref.partition("?")
            v = ""
            for part in qs.split("&"):
                if part.startswith("v="):
                    v = part[2:]
                    break
            if not (_VX_HASH_RE.match(v or "") and not v.isdigit()):
                continue        # 날짜·버전 토큰은 해시가 아니라 대조하지 않는다
            if path.startswith(("http://", "https://", "//")):
                continue        # 바깥 주소 자산은 이 서버 실물이 아니다
            if time.time() > deadline:
                warns.append("%s=시간초과(예산)" % name)
                break
            u = urllib.parse.urljoin(page_url, ref)
            try:
                body = _vx_get(u, timeout=timeout)
            except Exception as e:  # noqa: BLE001
                warns.append("%s:%s=%s" % (name, os.path.basename(path), type(e).__name__))
                continue
            real = {hashlib.sha256(body).hexdigest()[:8], hashlib.md5(body).hexdigest()[:8],
                    hashlib.sha1(body).hexdigest()[:8]}
            if v not in real:
                warns.append("%s:%s?v=%s→실물%s" % (name, os.path.basename(path), v,
                                                    hashlib.sha256(body).hexdigest()[:8]))
    return warns


def _cache_warn_line(warns):
    return "WARN app_health_zero_check 캐시?v= 어긋남 %d건: %s" % (len(warns), ", ".join(warns[:6]))


def wake_app_qa(reason):
    now = time.time()
    try:
        if os.path.exists(COOLDOWN_FILE):
            last = float(open(COOLDOWN_FILE).read().strip() or 0)
            if now - last < 3600:
                return
    except Exception:
        _ = None  # 261229-620: 쿨다운 파일 읽기·파싱 실패 — 쿨다운 없음으로 계속
    bus = os.path.join(os.path.dirname(__file__), "team_bus.py")
    if os.path.exists(bus):
        try:
            subprocess.run(
                ["python3", bus, "send", "--from", "zero_routines", "--to", "#앱QA", "--msg", "[0원감시] 앱 이상 감지: " + reason],
                capture_output=True, timeout=10,
            )
            open(COOLDOWN_FILE, "w").write(str(int(now)))
        except Exception:
            _ = None  # 261229-620: 팀버스 알림 발송·쿨다운 기록 실패 — 알림만 누락


USAGE = "사용법: app_health_zero_check.py [--apply]\n  인자 없이 실행하면 앱 건강 검사만 합니다.\n  --apply: 이상할 때만 앱QA에 알립니다.\n  -h/--help: 이 도움말만 보여주고 검사 없이 끝납니다."


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if args not in ([], ["--apply"]):
        print(USAGE, file=sys.stderr)
        return 2
    apply = args == ["--apply"]
    bad = check_urls(LOCAL_TARGETS + PUBLIC_TARGETS) + check_js_syntax()
    cache_warn = check_cache_immunity() if _cache_immunity_on() else []
    if bad:
        msg = ",".join(bad[:6])
        if apply:
            wake_app_qa(msg)
        # 261221-1345: 공개 주소(musewave-music.pages.dev) 시간초과는 바깥 회선 사정이지
        # 이 서버 앱의 고장이 아니다. 그것만으로 rc=1 을 내면 zero-routines.service 가
        # 통째로 failed 가 되고 자가치유 티켓이 다시 발행된다(오늘 하루 11회).
        # 로컬 8082·정적 JS 문법 실패만 서비스 실패로 센다. 공개 주소 이상은 알림만 남긴다.
        _soft_prefix = {n for n, _ in PUBLIC_TARGETS} | {"urls"}
        hard = [b for b in bad if b.split("=", 1)[0] not in _soft_prefix]
        if hard:
            print("NG app_health_zero_check bad=%s" % ",".join(hard[:6]))
            if cache_warn:
                print(_cache_warn_line(cache_warn))
            return 1
        print("WARN app_health_zero_check 공개주소 지연=%s (로컬·JS 정상)" % msg)
        if cache_warn:
            print(_cache_warn_line(cache_warn))
        return 0
    total = len(LOCAL_TARGETS) + len(PUBLIC_TARGETS)
    print("OK app_health_zero_check %d/%d HTTP200+JS" % (total, total))
    if cache_warn:
        print(_cache_warn_line(cache_warn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
