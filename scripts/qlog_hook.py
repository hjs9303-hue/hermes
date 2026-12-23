#!/usr/bin/env python3
"""티켓 하나를 조사기록(qlog)에 넣는다. hq_do.py 완료 뒤에 자동으로 불린다.

사용: qlog_hook.py <티켓ID> [티켓파일경로]
경로를 안 주면 완료/대기/진행중 어디서든 그 ID 파일을 찾는다.
실패해도 조용히 0 으로 끝난다(완료 처리를 방해하지 않는다).
"""
import glob
import json
import os
import re
import subprocess
import sys

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
QLOG = os.path.join(os.path.expanduser("~"), ".hermes", "scripts", "qlog.py")


def find_ticket(tid, hint=None):
    if hint and os.path.exists(hint):
        return hint
    for folder in ("완료", "진행중", "대기", "보류", "검증"):
        pats = [
            os.path.join(QUEUE, folder, "*%s*.md" % tid),
            os.path.join(QUEUE, folder, "*", "*%s*.md" % tid),
        ]
        for p in pats:
            hits = [f for f in glob.glob(p) if not f.endswith((".bak", ".bak_do"))]
            if hits:
                return hits[0]
    return None


def grab(block, label):
    m = re.search(r"^[-*]\s*%s\s*[:：]\s*(.+)$" % re.escape(label), block, re.M)
    return m.group(1).strip() if m else ""


def main():
    if len(sys.argv) < 2:
        return 0
    tid = sys.argv[1]
    hint = sys.argv[2] if len(sys.argv) > 2 else None
    path = find_ticket(tid, hint)
    if not path:
        return 0
    try:
        txt = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return 0

    i = txt.rfind("## 진행 기록")
    block = txt[i:] if i >= 0 else ""
    if not block:
        return 0

    cause, process = grab(block, "원인"), grab(block, "과정")
    result, check = grab(block, "결과"), grab(block, "확인 방법")
    reuse, evidence = grab(block, "다시 쓸 것"), grab(block, "증거 자리")
    if not (result or cause or process):
        return 0

    # 제목: frontmatter 의 title 이 있으면 그것, 없으면 파일명
    m = re.search(r'^title\s*[:：]\s*"?([^"\n]+)"?', txt, re.M)
    if m:
        title = m.group(1).strip()
    else:
        base = os.path.basename(path)[:-3]
        title = re.sub(r"^(auto_)?\d{6}-\d+_?", "", base).replace("_", " ")

    parts = []
    if cause:
        parts.append("원인: " + cause)
    if process:
        parts.append("과정: " + process)
    if result:
        parts.append("결과: " + result)
    if check:
        parts.append("확인: " + check)
    if reuse:
        parts.append("다시 쓸 것: " + reuse)
    answer = "\n".join(parts)
    if len(answer) < 30:
        return 0

    tags = "티켓,완료기록"
    kind = re.search(r'^종류\s*[:：]\s*"?([^"\n]+)"?', txt, re.M)
    if kind:
        tags += "," + kind.group(1).strip()

    cmd = [
        "python3", QLOG, "add",
        "--q", "티켓 %s: %s" % (tid, title[:70]),
        "--a", answer[:1800],
        "--ev", path,
        "--tags", tags,
        "--source", "ticket",
        "--ttl", "365",
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception:
        pass
    # 261216-189: hq_do 완료 경로도 공유/조사지도 핵심 사실 3줄 자동 적재 + INDEX 동기화
    try:
        scripts_dir = os.path.dirname(os.path.abspath(__file__))
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import research_db as _rdb
        _con = _rdb.connect()
        _summary = result or title
        _ev_files = [evidence] if evidence else []
        _rdb.record_completion_fact(
            _con, tid, summary=_summary, files=_ev_files,
            evidence_path=path, agent="hq_do"
        )
        _con.close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
