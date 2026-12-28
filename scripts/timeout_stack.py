#!/usr/bin/env python3
"""timeout_stack.py — 타임아웃 순간 자식 프로세스 스택 10줄 캡처 헬퍼 (faulthandler).
261227-TOOLS-81-100-TOP6-WIRE #87 (신규 설치 0 · 파이썬 내장 faulthandler 재사용)

원리:
  · 자식 env 에 PYTHONFAULTHANDLER=1 을 넣는다(파이썬 자식이 SIGABRT 에 스택을 stderr 로 뿌림).
  · 타임아웃이 나면 매달린 자식을 바로 SIGKILL 하지 않고 **SIGABRT** 로 깨워 faulthandler 출력을
    받은 뒤(0.8초) 프로세스 그룹 전체를 SIGKILL 한다(손자까지 정리).
  · stderr 에서 'Fatal Python error'/'Current thread'/'Thread 0x'/'Timeout (' 부터 최대 10줄만 남긴다.

사용(파이썬 API):
  import timeout_stack
  res = timeout_stack.run_capture(cmd, timeout=15, env=env, max_lines=10)
  # res = {"rc": 124, "ms": ..., "timed_out": True, "output": "...", "stack10": [...10줄...]}

배치 연결:
  zero_status_chain.py run_chain() 이 배치 명령을 timeout_stack.run_capture 로 돌린다.
  롤백: CHAIN_TIMEOUT_STACK_V1=0 → 예전 subprocess.run(timeout=15) 그대로.

CLI:
  timeout_stack.py --timeout 2 -- python3 -c "import time; time.sleep(30)"   # JSON 출력
  timeout_stack.py --selftest                                               # rc=0 자가검사
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

MARKERS = ("Fatal Python error", "Current thread", "Thread 0x", "Timeout (", "Traceback (most recent call last)")


def faulthandler_env(env=None):
    """PYTHONFAULTHANDLER=1 을 기본으로 넣은 새 env 사본."""
    e = dict(os.environ if env is None else env)
    e.setdefault("PYTHONFAULTHANDLER", "1")
    return e


def extract_stack10(err_text, max_lines=10, max_col=200):
    """stderr 글에서 스택에서 시작하는 줄부터 최대 max_lines 줄(빈 줄 제외)."""
    lines = [ln.rstrip() for ln in (err_text or "").splitlines()]
    start = None
    for i, ln in enumerate(lines):
        if any(m in ln for m in MARKERS):
            start = i
            break
    if start is None:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if s.startswith('File "') or "Traceback" in s:
                start = i
                break
    if start is None:
        return []
    out = []
    for ln in lines[start:]:
        s = ln.strip()
        if not s:
            continue
        out.append(s[:max_col])
        if len(out) >= max_lines:
            break
    return out


def capture_stack_on_timeout(proc, max_lines=10, wait_s=0.8):
    """타임아웃난 자식(SIGABRT → faulthandler 스택) 받아 10줄만 남기고 SIGKILL. 스택 줄 리스트 반환."""
    err = ""
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGABRT)
        except Exception:
            try:
                proc.send_signal(signal.SIGABRT)
            except Exception:
                pass
    try:
        _out, err2 = proc.communicate(timeout=wait_s)
        err = err2 or ""
    except Exception:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            pass
        try:
            _out, err2 = proc.communicate(timeout=2)
            err = err2 or ""
        except Exception:
            pass
    return extract_stack10(err, max_lines=max_lines)


def run_capture(cmd, timeout, env=None, max_lines=10, cwd=None):
    """유한 타임아웃 실행 + 타임아웃 시 스택 10줄.

    반환 dict: rc(int; 타임아웃 124) · ms · timed_out(bool) · output(str) · stack10(list[str])
    """
    e = faulthandler_env(env)
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env=e, start_new_session=True, cwd=cwd)
    try:
        out, err = p.communicate(timeout=timeout)
        return {"rc": int(p.returncode), "ms": int((time.monotonic() - t0) * 1000),
                "timed_out": False, "output": (out or "") + (err or ""), "stack10": []}
    except subprocess.TimeoutExpired:
        stack10 = capture_stack_on_timeout(p, max_lines=max_lines)
        return {"rc": 124, "ms": int((time.monotonic() - t0) * 1000),
                "timed_out": True, "output": "", "stack10": stack10}


def _selftest() -> int:
    # 1) 타임아웃: 잠자는 파이썬 자식 → 스택 10줄
    res = run_capture([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1.0, max_lines=10)
    st = res.get("stack10") or []
    ok_to = (res.get("timed_out") is True and res.get("rc") == 124 and len(st) == 10
             and any(("Fatal Python error" in x) or ("Current thread" in x) or ('File "' in x) for x in st))
    # 2) 정상 종료는 타임아웃 아님 + stack10 빈 목록
    res2 = run_capture([sys.executable, "-c", "print('ok')"], timeout=5.0)
    ok_ok = (res2.get("timed_out") is False and res2.get("rc") == 0 and res2.get("stack10") == []
             and "ok" in (res2.get("output") or ""))
    # 3) extract_stack10 단위: 20줄 입력에서 10줄만
    sample = "Fatal Python error: Aborted\n\nCurrent thread 0x1:\n" + "\n".join(f'  File "x{i}.py", line {i}' for i in range(20))
    ok_ex = len(extract_stack10(sample, 10)) == 10
    ok = bool(ok_to and ok_ok and ok_ex)
    print(json.dumps({"ok": ok, "timeout_rc": res.get("rc"), "stack_lines": len(st), "stack_head": st[:3],
                      "normal_rc": res2.get("rc"), "extract_ok": ok_ex}, ensure_ascii=False))
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    timeout = 5.0
    max_lines = 10
    verify_child = False
    cmd = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--timeout" and i + 1 < len(argv):
            timeout = float(argv[i + 1]); i += 2; continue
        if a == "--max-lines" and i + 1 < len(argv):
            max_lines = int(argv[i + 1]); i += 2; continue
        if a == "--verify-child":
            verify_child = True; i += 1; continue
        if a == "--":
            cmd = argv[i + 1:]; break
        cmd.append(a); i += 1
    if not cmd:
        print(__doc__.strip())
        return 2
    res = run_capture(cmd, timeout=timeout, max_lines=max_lines)
    child_ok = type(res.get("rc")) is int and res["rc"] == 0 and res.get("timed_out") is False
    payload = {k: v for k, v in res.items() if k != "output"}
    payload.update({"mode": "VERIFY_CHILD" if verify_child else "DIAGNOSTIC_CAPTURE", "verification_ok": child_ok})
    print(json.dumps(payload, ensure_ascii=False))
    if res.get("output"):
        sys.stdout.write(res["output"][-2000:])
    if verify_child:
        return 0 if child_ok else (124 if res.get("timed_out") is True else 1)
    return 0 if (res["rc"] == 0 or res["timed_out"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
