#!/usr/bin/env python3
# 261221 muse_4 무토큰: 완료 검수 표본 자동화 고도화 (최근 완료 증거 점검)
import datetime, pathlib, re, subprocess, sys
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
KEYS = ["검증", "증거", "결과", "확인"]
def main():
    done = sorted((ROOT / "완료").rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
    weak = []
    for p in done:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        unchecked = txt.count("- [ ]")
        hits = sum(1 for k in KEYS if k in txt)
        if hits < 2 or unchecked >= 5:
            weak.append((p.name, hits, unchecked))
    today = datetime.date.today()
    report = pathlib.Path.home() / f".hermes/logs/evidence_sample_{today:%Y%m%d}.md"
    report.write_text(f"# 완료 검수 표본 {today} 표본 {len(done)} 약함 {len(weak)}\n" +
                      "\n".join(f"- {n} 증거키워드 {h} 미체크 {u}" for n, h, u in weak) + "\n", encoding="utf-8")
    rate = (len(weak) / len(done) * 100) if done else 0
    msg = f"[완료 검수 표본] 최근 {len(done)}건 중 증거 약함 {len(weak)}건({rate:.1f}%). 보고서 {report.name}"
    print(msg)
    if weak and "--no-send" not in sys.argv:  # 단순화B: 아침 요약에 통합
        subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"], capture_output=True, timeout=60)
if __name__ == "__main__": main()
