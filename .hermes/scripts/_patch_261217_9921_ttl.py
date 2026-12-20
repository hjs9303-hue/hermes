#!/usr/bin/env python3
"""261217-9921 — 갱신 주기 보강.

1) routes/bottleneck_board.py : 요청이 오면 before_after_data.json 이 10분보다 오래됐는지 보고,
   오래됐으면 뒤에서(스레드) 생성기를 한 번 돌린다. 화면은 지금 값을 그대로 즉시 받는다.
   → 새 타이머를 만들지 않는 '요청 시 캐시 TTL 갱신'(지시서가 우선하라고 한 방식).
2) bottleneck.html : 화면을 열 때 /api/bottleneck-board 를 한 번 불러 그 갱신 신호를 준다.
3) hq_check_all.py : 5분 점검 묶음(CHECKS)에 '전후통계' 한 줄 추가 — core_lock 순서로만 손댄다.

여러 번 돌려도 안전. 먼저 .bak 을 남긴다.
"""
import os
import py_compile
import shutil
import subprocess
import sys
from datetime import datetime

TS = datetime.now().strftime("%Y%m%d_%H%M%S")
H = os.path.expanduser("~/.hermes")
BB = os.path.join(H, "services/runtime/dashboard/routes/bottleneck_board.py")
BH = os.path.join(H, "services/runtime/dashboard/bottleneck.html")
HQ = os.path.join(H, "scripts/hq_check_all.py")
BA = os.path.join(H, "services/runtime/dashboard/before_after_data.json")

BLOCK = '''
# ---------------------------------------------------------------- 261217-9921
# before_after_data.json 이 오래되면 '요청이 온 김에' 뒤에서 한 번 다시 잰다.
# 새 타이머를 만들지 않는다. 화면 응답은 지금 값을 그대로 즉시 돌려주고,
# 다시 재는 일은 데몬 스레드가 맡으므로 요청이 느려지지 않는다.
_BA_PATH = HOME / ".hermes" / "services/runtime/dashboard/before_after_data.json"
_BA_SCRIPT = HOME / ".hermes" / "scripts" / "before_after_stats.py"
_BA_TTL = 600.0
_BA_STATE = {"running": False}


def _ba_age():
    try:
        return time.time() - _BA_PATH.stat().st_mtime
    except Exception:
        return None


def _ba_refresh():
    if _BA_STATE["running"]:
        return
    _BA_STATE["running"] = True
    try:
        import subprocess as _sp
        import sys as _sys
        _sp.run([_sys.executable, str(_BA_SCRIPT), "--if-stale", "540", "--quiet"],
                capture_output=True, timeout=120)
    except Exception:
        pass
    finally:
        _BA_STATE["running"] = False


def maybe_refresh_before_after():
    age = _ba_age()
    if age is not None and age < _BA_TTL:
        return False
    if _BA_STATE["running"]:
        return False
    try:
        threading.Thread(target=_ba_refresh, daemon=True).start()
        return True
    except Exception:
        return False


'''

HQ_LINE = ("    # 261217-9921 (pickle_2): '전후 실측 체감 통계'(before_after_data.json)를 5분 묶음에서 갱신.\n"
           "    # 새 타이머 없음. 생성기는 LLM 호출 0회이고, 10분(--if-stale 600)보다 오래됐을 때만 다시 잰다.\n"
           "    ('전후통계', ['before_after_stats.py', '--if-stale', '600', '--quiet']),\n")


def patch_route():
    src = open(BB, encoding="utf-8").read()
    if "maybe_refresh_before_after" in src:
        print("ROUTE_ALREADY")
        return 0
    anchor = "def serve(handler):"
    if anchor not in src:
        print("ROUTE_ANCHOR_MISSING")
        return 2
    shutil.copy2(BB, BB + ".bak_261217_9921_" + TS)
    out = src.replace(anchor, BLOCK + anchor, 1)
    out = out.replace(anchor, anchor + "\n    try:\n        maybe_refresh_before_after()\n    except Exception:\n        pass", 1)
    tmp = BB + ".new"
    open(tmp, "w", encoding="utf-8").write(out)
    py_compile.compile(tmp, doraise=True)
    shutil.copy2(tmp, BB)
    os.unlink(tmp)
    print("ROUTE_PATCHED")
    return 0


def patch_html():
    src = open(BH, encoding="utf-8").read()
    if "BA_TTL_NUDGE" in src:
        print("HTML_ALREADY")
        return 0
    anchor = "loadBA();\nsetInterval(loadBA, 60000);"
    if anchor not in src:
        print("HTML_ANCHOR_MISSING")
        return 2
    shutil.copy2(BH, BH + ".bak_261217_9921_" + TS)
    nudge = ("/* BA_TTL_NUDGE: 열 때 한 번 숫자판 API를 불러 전후 통계 갱신 신호를 준다(값은 쓰지 않는다) */\n"
             "fetch(\"/api/bottleneck-board?t=\"+Date.now(),{cache:\"no-store\"}).catch(function(){});\n")
    out = src.replace(anchor, anchor + "\n" + nudge, 1)
    open(BH, "w", encoding="utf-8").write(out)
    print("HTML_PATCHED")
    return 0


def patch_hq():
    src = open(HQ, encoding="utf-8").read()
    if "before_after_stats.py" in src:
        print("HQ_ALREADY")
        return 0
    if _sub("unlock", HQ, "--why", "261217-9921 전후 통계 생성기를 5분 점검 묶음에 연결(새 타이머 없음)") != 0:
        print("HQ_UNLOCK_FAIL")
        return 3
    try:
        src = open(HQ, encoding="utf-8").read()
        anchor = "    ('병목', ['/home/fred9303/.hermes/services/runtime/dashboard/bottleneck_data.py']),\n"
        if anchor not in src:
            print("HQ_ANCHOR_MISSING")
            return 2
        shutil.copy2(HQ, HQ + ".bak_261217_9921_" + TS)
        out = src.replace(anchor, anchor + HQ_LINE, 1)
        tmp = HQ + ".new"
        open(tmp, "w", encoding="utf-8").write(out)
        py_compile.compile(tmp, doraise=True)
        shutil.copy2(tmp, HQ)
        os.unlink(tmp)
    finally:
        rc = _sub("relock", HQ, "--who", "pickle_2", "--why", "261217-9921 CHECKS 한 줄 추가 후 재잠금")
        print("HQ_RELOCK rc=%s" % rc)
    print("HQ_PATCHED")
    return 0


def _sub(cmd, *args):
    p = subprocess.run([sys.executable, os.path.join(H, "scripts/core_lock.py"), cmd] + list(args),
                       capture_output=True, text=True)
    print("core_lock %s rc=%s %s" % (cmd, p.returncode, (p.stdout or p.stderr or "").strip()[:200]))
    return p.returncode


def main():
    rc = 0
    rc |= patch_route()
    rc |= patch_html()
    rc |= patch_hq()
    return rc


if __name__ == "__main__":
    sys.exit(main())
