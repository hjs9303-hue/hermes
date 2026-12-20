#!/usr/bin/env python3
# 261221 갈래C: 자동화 실패 가시성 — 24시간 실패를 집계해 아침에 한 번 보고
# (systemd failed 1건만 보이던 문제: journal 실제 실패 + 죽은 cron + hermes cron 실패)
import collections, pathlib, re, sqlite3, subprocess, sys
HOME = pathlib.Path.home()
LOG = HOME / ".hermes/logs/automation_failure_digest.log"
def journal_failures():
    out = subprocess.run(["journalctl","--user","--since","24 hours ago","--no-pager"],
                         capture_output=True, text=True, timeout=120).stdout
    c = collections.Counter()
    for line in out.splitlines():
        m = re.search(r" ([A-Za-z0-9@._-]+)\.service: Failed with result", line)
        if m: c[m.group(1)] += 1
    return c
def dead_cron_scripts():
    out = subprocess.run(["crontab","-l"], capture_output=True, text=True).stdout
    dead = []
    for line in out.splitlines():
        if line.strip().startswith("#"): continue
        for m in re.finditer(r"((?:~|/[\w.-]+)[\w./-]*\.(?:py|sh))", line):
            if not pathlib.Path(m.group(1)).expanduser().exists():
                dead.append(m.group(1))
    return sorted(set(dead))
def hermes_cron_failures():
    try:
        c = sqlite3.connect(f"file:{HOME}/.hermes/cron/executions.db?mode=ro", uri=True, timeout=10)
        rows = c.execute("""select status,count(*) from executions
            where started_at > datetime('now','-1 day') group by status""").fetchall()
        return dict(rows)
    except Exception as e:
        return {"조회실패": str(e)[:60]}
def main():
    fails = journal_failures()
    total = sum(fails.values())
    top = ", ".join(f"{u} {n}회" for u, n in fails.most_common(6)) or "없음"
    dead = dead_cron_scripts()
    hc = hermes_cron_failures()
    msg = (f"[자동화 실패 집계 24h] systemd 실패 {total}건 ({top}) · "
           f"죽은 cron {len(dead)}개{': '+', '.join(dead[:3]) if dead else ''} · "
           f"hermes cron {hc}")
    print(msg)
    with open(LOG, "a") as f:
        import time; f.write(f"{time.strftime('%F %T')} {msg}\n")
    if "--send" in sys.argv and (total > 0 or dead):
        r = subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"),
                            "send","#총괄",msg,"--from","muse_4"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            print(f"team_bus FAIL rc={r.returncode}"); return 1
    return 0
if __name__ == "__main__":
    sys.exit(main())
