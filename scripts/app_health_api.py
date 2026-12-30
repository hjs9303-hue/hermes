#!/usr/bin/env python3
# 261221 muse_4 무토큰: 앱 건강 점검 (HTTP 상태+응답시간, 실패 시에만 알림)
import json, pathlib, socket, subprocess, sys, time, urllib.request
TARGETS = [("대시보드", "http://127.0.0.1:8082/"), ("음악", "http://127.0.0.1:8082/music-app"),
           ("공부", "http://127.0.0.1:8082/study-app"), ("교번", "http://127.0.0.1:8082/shift-app"),
           ("음악공개", "https://musewave-music.pages.dev/")]
LOCAL = {"대시보드", "음악", "공부", "교번"}  # 261230: 공개 라우트는 timeout 15s + 1회 재시도, 실패 사유(err) 기록
def _is_timeout(e):
    if isinstance(e, (socket.timeout, TimeoutError)): return True
    if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)): return True  # URLError(<timeout>)로 감싸진 경우
    return "timed out" in str(e).lower()
def _probe(url, timeout):
    t0 = time.time(); err = ""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "zero-health"}), timeout=timeout) as r:
            code = r.status; r.read(2048)
    except Exception as e:
        code = getattr(e, "code", 0)
        err = "timeout" if _is_timeout(e) else type(e).__name__
    return code, int((time.time() - t0) * 1000), err
def main():
    results, fails = {}, []
    for name, url in TARGETS:
        timeout = 8 if name in LOCAL else 15
        code, ms, err = _probe(url, timeout)
        if code != 200 and name not in LOCAL and err == "timeout":
            code, ms2, err = _probe(url, timeout)  # 바깥 회선 순간 지연 → 한 번 더
            ms += ms2
        results[name] = {"code": code, "ms": ms}
        if err: results[name]["err"] = err
        if code != 200: fails.append(f"{name} {code}" + (f"({err})" if err else ""))
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "results": results, "fails": fails}
    with (pathlib.Path.home()/".hermes/state/app_health.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("결과:", json.dumps(results, ensure_ascii=False))
    if fails:
        subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                        "send", "#앱QA", "[앱 건강] 실패: " + ", ".join(fails), "--from", "muse_4"],
                       capture_output=True, timeout=60)
if __name__ == "__main__": main()
