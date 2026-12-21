#!/usr/bin/env python3
"""앱 로컬 8082 + 공개 주소 HTTP 200 + 정적 JS 문법 감시 (0원).
이상 시에만 #앱QA wake (쿨다운 3600초), 정상 시 절대 wake 없음."""
import concurrent.futures
import glob
import os
import shutil
import subprocess
import sys
import time
import urllib.request

LOCAL_TARGETS = [
    ("dash", "http://127.0.0.1:8082/"),
    ("shift_local", "http://127.0.0.1:8082/shift-app"),
    ("music_local", "http://127.0.0.1:8082/music-app"),
    ("study_local", "http://127.0.0.1:8082/study-app"),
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


def _fetch_once(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "zero-check"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read(2048)
        return r.status, len(body)


def _probe_target(name, url, deadline):
    """한 주소를 재시도까지 해 본다. 정상이면 None, 아니면 짧은 사유."""
    last = None
    for i in range(URL_TRIES):
        left = deadline - time.time()
        if left <= 0.5:
            return last or "%s=시간초과(예산)" % name
        tmo = FIRST_TIMEOUT if i == 0 else RETRY_TIMEOUT
        try:
            status, nbytes = _fetch_once(url, min(tmo, max(left, 0.5)))
            if status != 200 or nbytes < 200:
                last = "%s=%s(%dB)" % (name, status, nbytes)
            else:
                return None
        except Exception as e:
            last = "%s=%s" % (name, type(e).__name__)
        if i + 1 < URL_TRIES and deadline - time.time() > 1.5:
            time.sleep(1)
    return last


def check_urls(targets, budget=URL_BUDGET):
    if not targets:
        return []
    deadline = time.time() + budget
    bad = []
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(targets)))
    try:
        futs = {ex.submit(_probe_target, n, u, deadline): n for n, u in targets}
        for f in concurrent.futures.as_completed(futs, timeout=budget + 5):
            try:
                r = f.result()
            except Exception as e:
                r = "%s=%s" % (futs[f], type(e).__name__)
            if r:
                bad.append(r)
    except concurrent.futures.TimeoutError:
        bad.append("urls=시간초과(%ds)" % int(budget))
    finally:
        ex.shutdown(wait=False)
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


def wake_app_qa(reason):
    now = time.time()
    try:
        if os.path.exists(COOLDOWN_FILE):
            last = float(open(COOLDOWN_FILE).read().strip() or 0)
            if now - last < 3600:
                return
    except Exception:
        pass
    bus = os.path.join(os.path.dirname(__file__), "team_bus.py")
    if os.path.exists(bus):
        try:
            subprocess.run(
                ["python3", bus, "send", "--from", "zero_routines", "--to", "#앱QA", "--msg", "[0원감시] 앱 이상 감지: " + reason],
                capture_output=True, timeout=10,
            )
            open(COOLDOWN_FILE, "w").write(str(int(now)))
        except Exception:
            pass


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
            return 1
        print("WARN app_health_zero_check 공개주소 지연=%s (로컬·JS 정상)" % msg)
        return 0
    total = len(LOCAL_TARGETS) + len(PUBLIC_TARGETS)
    print("OK app_health_zero_check %d/%d HTTP200+JS" % (total, total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
