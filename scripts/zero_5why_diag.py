#!/usr/bin/env python3
"""실패·반납 티켓 0원 자동 원인 진단기.
LLM 호출 전에 문법(py_compile)·읽기전용 권한·경로 누락·반납 흔적을 검사해
원인 3줄을 출력한다. 사용: zero_5why_diag.py <티켓파일|티켓번호> [--attach]
"""
import os, re, sys, glob, py_compile

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"


def find_ticket(arg):
    if os.path.isfile(arg):
        return arg
    for d in ("진행중", "대기", "보류", "완료"):
        hits = glob.glob(os.path.join(QUEUE, d, "**", f"*{arg}*.md"), recursive=True)
        if hits:
            return hits[0]
    return None


def diagnose(path):
    text = open(path, encoding="utf-8", errors="ignore").read()
    findings = []
    paths = sorted(set(re.findall(r"(/[\w./\-가-힣]+\.(?:py|html|js|css|json|md|sh))", text)))
    missing = [p for p in paths if not os.path.exists(p)]
    if missing:
        findings.append(f"경로 누락 {len(missing)}곳: {', '.join(missing[:3])}")
    bad = []
    for p in paths:
        if p.endswith(".py") and os.path.exists(p):
            try:
                py_compile.compile(p, doraise=True)
            except Exception as e:
                bad.append(f"{os.path.basename(p)}: {str(e)[:80]}")
    if bad:
        findings.append(f"문법 오류 {len(bad)}곳: {'; '.join(bad[:2])}")
    ro = [p for p in paths if os.path.exists(p) and not os.access(p, os.W_OK)]
    if ro:
        findings.append(f"쓰기 불가(읽기전용) {len(ro)}곳: {', '.join(os.path.basename(p) for p in ro[:3])}")
    rc = re.search(r"return_count:\s*(\d+)", text)
    if rc and int(rc.group(1)) > 0:
        findings.append(f"반납 {rc.group(1)}회 기록 있음")
    if re.search(r'gate_reason:\s*".+"', text):
        findings.append("게이트(승인/부하) 표시가 남아 있음")
    if "진행 기록" not in text:
        findings.append("진행 기록이 없음(기록 없이 들고 있었을 가능성)")
    return findings


def main():
    if len(sys.argv) < 2:
        print("사용법: zero_5why_diag.py <티켓파일|티켓번호> [--attach]")
        return 2
    path = find_ticket(sys.argv[1])
    if not path:
        print(f"원인1: 티켓을 찾지 못함({sys.argv[1]})")
        return 1
    f = diagnose(path)
    lines = (f + ["특이 원인 없음 — 문법·권한·경로 모두 정상"])[:3]
    out = "\n".join(f"원인{i+1}: {l}" for i, l in enumerate(lines))
    print(out)
    if "--attach" in sys.argv:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n## 자동 원인 진단 (0원)\n" + out + "\n")
    return 0


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_5why_diag', 1, True)
    sys.exit(main())
