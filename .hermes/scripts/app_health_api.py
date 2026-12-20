#!/usr/bin/env python3
# 261221 muse_4 무토큰: 앱 건강 점검 (HTTP 상태+응답시간, 실패 시에만 알림)
import json, pathlib, subprocess, sys, time, urllib.request
TARGETS = [("대시보드", "http://127.0.0.1:8082/"), ("음악", "http://127.0.0.1:8082/music-app"),
           ("공부", "http://127.0.0.1:8082/study-app"), ("교번", "http://127.0.0.1:8082/shift-app"),
           ("음악공개", "https://musewave-music.pages.dev/")]
def main():
    results, fails = {}, []
    for name, url in TARGETS:
        t0 = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "zero-health"}), timeout=8) as r:
                code = r.status; r.read(2048)
        except Exception as e:
            code = getattr(e, "code", 0)
        ms = int((time.time() - t0) * 1000)
        results[name] = {"code": code, "ms": ms}
        if code != 200: fails.append(f"{name} {code}")
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "results": results, "fails": fails}
    with (pathlib.Path.home()/".hermes/state/app_health.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("결과:", json.dumps(results, ensure_ascii=False))
    if fails:
        subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                        "send", "#앱QA", "[앱 건강] 실패: " + ", ".join(fails), "--from", "muse_4"],
                       capture_output=True, timeout=60)
if __name__ == "__main__": main()
