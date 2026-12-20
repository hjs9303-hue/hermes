#!/usr/bin/env python3
"""청소 묶음 한곳 실행기 (티켓 261214-39 첫 조각).

묶은 것: 매일 청소, 일요일 휴지통 30일 정리, 일요일 백업사본 정리.
기본은 점검 방식이라 아무것도 지우거나 옮기지 않는다.
실제 정리는 --apply 를 붙일 때만 한다.
묶지 않은 것: 대기열 청소, 떠도는 작업 청소, 보관함 기한 정리는
지금 켜진 일정이 없어 묶으면 죽은 삭제 일이 되살아나므로 뺐다.
"""
import argparse, datetime, json, os, pathlib, subprocess, time

HOME = pathlib.Path.home()
H = HOME / ".hermes"

def run(name, cmd, env=None):
    e = dict(os.environ); e.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, env=e)
    tail = (r.stdout + r.stderr).strip().splitlines()[-5:]
    return {"name": name, "rc": r.returncode, "tail": tail}

def trash_candidates():
    d = HOME / ".hermes-trash"
    if not d.exists():
        return 0
    cutoff = time.time() - 30 * 86400
    return sum(1 for p in d.rglob("*") if p.is_file() and p.stat().st_mtime < cutoff)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force-weekly", action="store_true")
    a = ap.parse_args()
    now = datetime.datetime.now()
    weekly = a.force_weekly or now.weekday() == 6
    results = []
    results.append(run("daily-cleanup",
        ["/bin/bash", str(H / "scripts/daily_cleanup.sh")],
        {"DRY_RUN": "0" if a.apply else "1"}))
    if weekly:
        cmd = ["/usr/bin/python3", str(H / "scripts/weekly_bak_log_clean.py"), "--json"]
        if a.apply:
            cmd.append("--apply")
        results.append(run("weekly-bak-clean", cmd))
        if a.apply:
            results.append(run("trash-cleanup",
                ["/bin/bash", str(H / "profiles/supervisor_bot/scripts/hermes-trash-cleanup.sh")]))
        else:
            results.append({"name": "trash-cleanup", "rc": 0,
                            "tail": ["점검만: 30일 지난 휴지통 파일 %d개, 지우지 않음" % trash_candidates()]})
    out = {"ts": now.isoformat(timespec="seconds"),
           "mode": "apply" if a.apply else "dry-run",
           "weekly_included": weekly,
           "excluded_no_live_timer": ["queue-cleanup", "orphan-cleanup", "archive-ttl-enforcer"],
           "results": results}
    log = H / "logs/hermes_maintenance.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False) + chr(10))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if all(r["rc"] == 0 for r in results) else 1

if __name__ == "__main__":
    raise SystemExit(main())
