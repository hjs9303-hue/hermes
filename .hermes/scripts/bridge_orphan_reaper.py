#!/usr/bin/env python3
"""pickle-bridge 고아 자식 회수 (2026-12-14 키링).

원인: bridge가 /exec 작업을 start_new_session=True 로 띄우고, 유닛이
KillMode=process 라 재시작 때 본체만 죽고 자식은 systemd에 붙어 남는다.
남은 자식이 빈 루프로 CPU 한 코어를 몇 시간 점유했다(PID 2225834, 96.7% x 2h).

규칙: pickle-bridge.service cgroup 안에서
  - main PID 가 아니고
  - PPID 가 systemd --user (즉 부모가 죽어 재부모화된 것) 이고
  - 나이가 MIN_AGE_SEC 이상인 프로세스
만 SIGTERM → 5초 뒤 SIGKILL.

사용: reap_orphans.py [--dry-run] [--min-age 600]
"""
import argparse
import os
import signal
import subprocess
import sys
import time

UNIT = "pickle-bridge.service"
CGROUP_PROCS = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/%s/cgroup.procs" % UNIT
LOG = "/home/fred9303/.hermes/bridge_orphan_reaper.log"


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n"
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def main_pid():
    try:
        out = subprocess.run(
            ["systemctl", "--user", "show", UNIT, "-p", "MainPID"],
            capture_output=True, text=True, timeout=10).stdout.strip()
        return int(out.split("=", 1)[1])
    except Exception:
        return 0


def systemd_pid():
    """사용자 systemd(systemd --user) PID. /proc 순회로 찾는다."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/comm" % pid, encoding="utf-8") as f:
                comm = f.read().strip()
            if comm != "systemd":
                continue
            with open("/proc/%s/stat" % pid, encoding="utf-8") as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
            if ppid == 1:
                return int(pid)
        except Exception:
            continue
    return 0


def read_procs():
    try:
        with open(CGROUP_PROCS, encoding="utf-8") as f:
            return [int(x) for x in f.read().split() if x.isdigit()]
    except Exception:
        return []


def proc_info(pid):
    """(ppid, elapsed_sec, pcpu, comm) 또는 None."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        ppid = int(fields[1])
        # starttime(22번째 필드, ) 이후 기준 20번째)
        start_ticks = int(fields[19])
        with open("/proc/uptime", encoding="utf-8") as f:
            uptime = float(f.read().split()[0])
        hz = os.sysconf("SC_CLK_TCK") or 100
        elapsed = uptime - (start_ticks / hz)
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        return ppid, elapsed, cmd
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--min-age", type=int, default=600)
    a = ap.parse_args()

    mpid = main_pid()
    # 정지 직후(ExecStopPost)에는 MainPID 가 0으로 온다. 그때는 main 을 건너뛸
    # 대상에서 빼고 cgroup 에 남은 것 전부를 후보로 본다. 여기서 그냥 return 하면
    # 재시작 때마다 정리가 통째로 건너뛰어진다(2026-12-14 실제 발생).
    spid = systemd_pid()
    procs = read_procs()
    # 자기 자신과 자기 조상은 절대 건드리지 않는다
    self_pids = set()
    p = os.getpid()
    for _ in range(12):
        if p <= 0:
            break
        self_pids.add(p)
        info = proc_info(p)
        if not info:
            break
        p = info[0]
    victims = []
    for pid in procs:
        if pid == mpid or pid in self_pids:
            continue
        info = proc_info(pid)
        if not info:
            continue
        ppid, elapsed, cmd = info
        # 부모가 죽어 재부모화된 것만 (PPID가 systemd --user)
        if spid and ppid != spid:
            continue
        if elapsed < a.min_age:
            continue
        victims.append((pid, elapsed, cmd[:120]))

    if not victims:
        print("CLEAN procs=%d main=%d" % (len(procs), mpid))
        return 0

    for pid, elapsed, cmd in victims:
        print("%s pid=%d age=%ds cmd=%s" % ("DRY" if a.dry_run else "KILL", pid, int(elapsed), cmd))
        if a.dry_run:
            continue
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue
        except PermissionError:
            log("PERM pid=%d" % pid)
            continue
    if not a.dry_run:
        time.sleep(5)
        for pid, _, _ in victims:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            except PermissionError:
                continue
            try:
                os.kill(pid, signal.SIGKILL)
                print("SIGKILL pid=%d" % pid)
            except Exception:
                pass
        log("reaped %d orphan(s): %s" % (len(victims), ",".join(str(v[0]) for v in victims)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
