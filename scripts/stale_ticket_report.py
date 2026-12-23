#!/usr/bin/env python3
# 261221 muse_4 무토큰: 오래된 대기 티켓 재검토 자동 보고 고도화
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import datetime, pathlib, re, subprocess, sys
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
def meta(p):
    txt = p.read_text(encoding="utf-8", errors="ignore"); m = {}
    fm = re.match(r"---\n(.*?)\n---", txt, re.S)
    if fm:
        for line in fm.group(1).splitlines():
            mm = re.match(r'([\w_]+):\s*"?([^"]*)"?\s*$', line)
            if mm: m[mm.group(1)] = mm.group(2)
    return m
def main():
    today = datetime.date.today(); rows = []
    for p in qdb_query.list_paths(ROOT, "대기"):
        m = meta(p)
        try: age = (today - datetime.date.fromisoformat((m.get("created") or "")[:10])).days
        except ValueError: age = 0
        try: rc = int(m.get("return_count") or 0)
        except ValueError: rc = 0
        if age >= 2 or rc >= 3 or m.get("ready") == "false":
            rows.append((age, rc, m.get("id", p.name), m.get("ready", ""), m.get("title", "")[:50]))
    rows.sort(reverse=True)
    report = pathlib.Path.home() / f".hermes/logs/stale_report_{today:%Y%m%d}.md"
    lines = [f"# 오래된 대기 재검토 {today} 후보 {len(rows)}건"] + \
            [f"- {tid} 대기 {age}일 반납 {rc}회 ready={ready} {title}" for age, rc, tid, ready, title in rows]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    top = ", ".join(r[2] for r in rows[:5])
    msg = f"[무토큰 재검토] 오래된/막힌 대기 후보 {len(rows)}건. 우선: {top}. 보고서 {report.name}"
    if "--no-send" not in sys.argv:  # 단순화B: 아침 요약에 통합
        subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"], capture_output=True, timeout=60)
    print(msg)
if __name__ == "__main__": main()
