#!/usr/bin/env python3
# 261221 갈래C: 자동화 실패 가시성 — 24시간 실패를 집계해 아침에 한 번 보고
# 261221 muse_4 (443건 분류 후속): 총건수만으로는 회복된 과거 실패와 현재 고장이 섞여
#   보인다. 유닛별 마지막 실패 뒤 Finished(성공)가 있었는지로 회복/미회복을 나눠 보고한다.
#   총건수는 그대로 적는다(줄여 보이지 않기). 일회성 transient 유닛(run-*, t_*)은 따로 센다.
import collections, json, os, pathlib, re, sqlite3, subprocess, sys, time
HOME = pathlib.Path.home()
LOG = HOME / ".hermes/logs/automation_failure_digest.log"
STATE = HOME / ".hermes/state/automation_failure_digest_state.json"

def _journal_scan():
    # 261222 muse_4: journalctl --user는 재부팅 전 기록에서 멈춰 오늘 실패를 못 봤다(실측). _UID 필터는 휘발+영속 모두 본다.
    r = subprocess.run(["journalctl",f"_UID={os.getuid()}","--since","24 hours ago","--no-pager","-o","short-iso"],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"journalctl failed rc={r.returncode}: {r.stderr.strip()[:120]}")
    fails, last_fail, last_ok, last_start = collections.Counter(), {}, {}, {}
    for line in r.stdout.splitlines():
        ts = line[:25]
        m = re.search(r" ([A-Za-z0-9@._-]+)\.service: Failed with result", line)
        if m:
            fails[m.group(1)] += 1; last_fail[m.group(1)] = ts
        m = re.search(r" Finished ([A-Za-z0-9@._-]+)\.service", line)
        if m:
            last_ok[m.group(1)] = ts
        m = re.search(r" ([A-Za-z0-9@._-]+)\.service: (?:Deactivated successfully|Succeeded)", line)
        if m:
            last_ok[m.group(1)] = ts
        m = re.search(r" Started ([A-Za-z0-9@._-]+)\.service", line)
        if m:
            last_start[m.group(1)] = ts
    return fails, last_fail, last_ok, last_start

def journal():
    fails, last_fail, last_ok, _ = _journal_scan()
    return fails, last_fail, last_ok

def active(unit, last_fail="", last_start=""):
    # Type=simple 유닛은 성공 시 Finished 로그가 없다. systemd 상태로 보완한다.
    r = subprocess.run(["systemctl","--user","show",unit+".service","-p","ActiveState",
                        "-p","Result","-p","ExecMainStatus","-p","ExecMainExitTimestamp"],
                       capture_output=True, text=True, timeout=20).stdout
    if "ActiveState=active" in r:
        return True
    if "Result=success" not in r or "ExecMainStatus=0" not in r:
        return False
    m = re.search(r"ExecMainExitTimestamp=\w+ (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})", r)
    exit_ts = f"{m.group(1)}T{m.group(2)}" if m else ""
    if exit_ts > last_fail[:19]:
        return True
    # daemon-reload 등으로 ExecMainExitTimestamp가 비어 있어도 마지막 실패 이후 새 시작 후 실패 없이 정상 종료된 경우
    return bool(last_start and last_start > last_fail)

def _hub37_recovered(unit, last_fail_ts):
    # hermes-hub37-<group>-HHMM 단발성 유닛은 같은 group의 최신 receipt가 실패 이후 성공(rc=0)이면 회복 판정
    m = re.match(r"^hermes-hub37-(.+)-\d{4}$", unit)
    if not m:
        return False
    grp = m.group(1).replace("-", "_")
    rcpt_p = HOME / f".hermes/state/receipts/hub37_{grp}.json"
    if not rcpt_p.exists():
        return False
    try:
        rcpt = json.loads(rcpt_p.read_text(encoding="utf-8"))
        return rcpt.get("rc") == 0 and str(rcpt.get("ts", ""))[:19] > last_fail_ts[:19]
    except Exception:
        return False

def dead_cron_scripts():
    r = subprocess.run(["crontab","-l"], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        if "no crontab for" in (r.stderr or "").lower():
            return []
        raise RuntimeError(f"crontab -l failed rc={r.returncode}: {r.stderr.strip()[:120]}")
    dead = []
    for line in r.stdout.splitlines():
        if line.strip().startswith("#"): continue
        clean = line.replace('"', "").replace("'", "")
        for m in re.finditer(r"((?:~|/[\w.-]+)[\w./-]*\.(?:py|sh))", clean):
            if not pathlib.Path(m.group(1)).expanduser().exists():
                dead.append(m.group(1))
    return sorted(set(dead))

def hermes_cron_failures():
    try:
        c = sqlite3.connect(f"file:{HOME}/.hermes/cron/executions.db?mode=ro", uri=True, timeout=10)
        rows = c.execute("""select status,count(*) from executions
            where started_at > datetime('now','localtime','-1 day') group by status""").fetchall()
        return dict(rows)
    except Exception as e:
        return {"조회실패": str(e)[:60]}

def main():
    try:
        fails, last_fail, last_ok, last_start = _journal_scan()
        dead = dead_cron_scripts()
    except Exception as e:
        print(f"[자동화 실패 집계 오류] 기존 상태 유지: {e}", file=sys.stderr)
        return 1
    total = sum(fails.values())
    transient = {u: n for u, n in fails.items() if u.startswith(("run-", "t_"))}
    recovered, unresolved = {}, {}
    for u, n in fails.items():
        if u in transient: continue
        if (last_ok.get(u, "") > last_fail.get(u, "")
                or active(u, last_fail.get(u, ""), last_start.get(u, ""))
                or _hub37_recovered(u, last_fail.get(u, ""))):
            recovered[u] = n
        else:
            unresolved[u] = n
    top = ", ".join(f"{u} {n}회" for u, n in fails.most_common(6)) or "없음"
    unres = ", ".join(f"{u} {n}회(마지막 {last_fail[u][11:16]})"
                      for u, n in sorted(unresolved.items(), key=lambda x: -x[1])) or "없음"
    hc = hermes_cron_failures()
    msg = (f"[자동화 실패 집계 24h] systemd 실패 {total}건/{len(fails)}유닛 ({top}) · "
           f"회복확인 {sum(recovered.values())}건/{len(recovered)}유닛 · "
           f"미회복 {sum(unresolved.values())}건: {unres} · "
           f"일회성 {sum(transient.values())}건 · "
           f"죽은 cron {len(dead)}개{': '+', '.join(dead[:3]) if dead else ''} · "
           f"hermes cron {hc}")
    print(msg)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%F %T')} {msg}\n")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp_state = STATE.with_suffix(".json.tmp")
    tmp_state.write_text(json.dumps(
        {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "total": total,
         "fails": dict(fails), "recovered": recovered, "unresolved": unresolved,
         "transient": transient, "last_fail": last_fail, "last_ok": last_ok,
         "dead_cron": dead, "hermes_cron": hc}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp_state, STATE)
    if "--send" in sys.argv and (total > 0 or dead):
        r = subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"),
                            "send","#총괄",msg,"--from","muse_4"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            print(f"team_bus FAIL rc={r.returncode}"); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
