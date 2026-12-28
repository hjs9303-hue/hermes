#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""chrome_serial_guard.py — Playwright/크롬 직렬 가드 공용 헬퍼 (순수 stdlib)

261228 마지막1 Q4. 무엇을 하나
  1) 직렬화: ui_dynamic_gate 와 같은 크롬 락 파일(~/.hermes/state/.ui_gate_chromium.lock)에
     배타 flock(LOCK_EX)을 잡아 크롬/Playwright 기동을 한 번에 하나로 묶는다. 대기 상한 기본 120초.
     (기존 zr_modules/ui_gate_share.gate_lock() 과 같은 락 파일이라 두 부품이 서로도 직렬화된다.)
  2) 메모리 하한: 기동 전 /proc/meminfo 의 MemAvailable 이 기본 2048MB 이상이 될 때까지 기다린다.
     끝까지 부족하면 기동은 하되 경고를 남긴다(기본 WARN — 차단 아님).
  3) 프로세스 그룹 안전 정리: CLI 래퍼(`-- cmd…`)로 띄운 자식은 start_new_session=True 로 새 세션(그룹)에
     두고, 종료·신호 수신 시 딱 그 그룹에게만 SIGTERM → 유예 → SIGKILL. 자기 그룹/1번 그룹은 절대 안 건드린다.
  4) 롤백: UI_CHROME_SERIAL_GUARD=0 → 잠금·메모리 대기·그룹 정리 없이 종전 그대로(즉시 통과).
  * 같은 프로세스가 이미 같은 락(ui_gate_share.gate_lock · ui_dynamic_gate 의 fcntl.flock)을 잡고 있으면
    /proc/locks 로 확인해 자기잠금 없이 통과한다(그 락은 풀지 않는다).

쓰는 법(라이브러리)
    from chrome_serial_guard import chrome_slot
    with chrome_slot("nightly_6app_qa"), <Playwright 세션> as p:
        ...
  (Playwright 세션 여는 줄 앞에 chrome_slot 을 나란히 두면 된다 — sync·async 공통, playwright 텍스트는 늘리지 않는다)
  * 같은 스레드에서 중첩 호출되면 이미 잡은 슬롯을 그대로 쓴다(자기잠금 방지).

쓰는 법(CLI)
    python3 chrome_serial_guard.py --selftest
    python3 chrome_serial_guard.py -- python3 ui_bug_scan.py /music
    python3 chrome_serial_guard.py --status

환경변수
    UI_CHROME_SERIAL_GUARD=0        롤백(가드 전체 OFF)
    UI_CHROME_LOCK_WAIT_SEC=120     잠금 대기 상한(초)
    UI_CHROME_LOCK_STRICT=1         대기 초과 시 통과 대신 TimeoutError
    UI_CHROME_MIN_RAM_MB=2048       메모리 하한(MB)
    UI_CHROME_MEM_WAIT_SEC=60       메모리 부족 대기 상한(초)
    UI_CHROME_MEM_STRICT=1          메모리 부족 시 통과 대신 RuntimeError
    UI_CHROME_KILL_GRACE_SEC=3      SIGTERM 뒤 SIGKILL 까지 유예(초)
    UI_CHROME_GUARD_LOCK=<path>     락 파일 경로(기본 ~/.hermes/state/.ui_gate_chromium.lock)
    UI_CHROME_MEMINFO_PATH=<path>   meminfo 경로(기본 /proc/meminfo, 시험용)
    UI_CHROME_GUARD_EVENTS=<path>   이벤트 jsonl(기본 ~/.hermes/state/chrome_serial_guard.jsonl; 빈값이면 기록 안 함)
"""
from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    import fcntl
except Exception:  # pragma: no cover - 리눅스 외 플랫폼
    fcntl = None

HOME = Path.home()
DEFAULT_LOCK = HOME / ".hermes" / "state" / ".ui_gate_chromium.lock"
DEFAULT_EVENTS = HOME / ".hermes" / "state" / "chrome_serial_guard.jsonl"
FALSEY = ("0", "false", "off", "no")
_TLS = threading.local()


def guard_enabled() -> bool:
    """UI_CHROME_SERIAL_GUARD=0 이면 가드 전체 OFF(롤백)."""
    return os.environ.get("UI_CHROME_SERIAL_GUARD", "1").strip().lower() not in FALSEY


def _env_float(name: str, default: float) -> float:
    try:
        v = os.environ.get(name)
        if v is None or str(v).strip() == "":
            return float(default)
        return float(v)
    except Exception:
        return float(default)


def _lock_path() -> Path:
    p = (os.environ.get("UI_CHROME_GUARD_LOCK") or "").strip()
    return Path(p) if p else DEFAULT_LOCK


def _events_path():
    if "UI_CHROME_GUARD_EVENTS" not in os.environ:
        return DEFAULT_EVENTS
    p = os.environ.get("UI_CHROME_GUARD_EVENTS", "").strip()
    return Path(p) if p else None


def _emit(event: str, **fields) -> None:
    ap = _events_path()
    if ap is None:
        return
    rec = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "epoch": round(time.time(), 3),
        "pid": os.getpid(),
        "script": os.path.basename(sys.argv[0] or ""),
        "event": event,
    }
    rec.update(fields)
    try:
        ap.parent.mkdir(parents=True, exist_ok=True)
        with ap.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def mem_available_mb(meminfo=None):
    """MemAvailable(MB). 읽을 수 없으면 None."""
    path = meminfo or os.environ.get("UI_CHROME_MEMINFO_PATH") or "/proc/meminfo"
    vals = {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                parts = v.split()
                if parts:
                    try:
                        vals[k.strip()] = int(parts[0])  # kB
                    except ValueError:
                        pass
    except OSError:
        return None
    if "MemAvailable" in vals:
        return vals["MemAvailable"] / 1024.0
    if "MemFree" in vals:
        return (vals["MemFree"] + vals.get("Buffers", 0) + vals.get("Cached", 0)) / 1024.0
    return None


def _proc_lock_held_by_me(path) -> bool:
    """이 프로세스가 이미 같은 파일에 flock 을 잡고 있는지 /proc/locks 로 확인한다.

    같은 프로세스가 다른 fd(ui_gate_share.gate_lock · ui_dynamic_gate 의 fcntl.flock)로 이미 잡은 락은
    새 fd 로 다시 잡으려 하면 자기잠금이 된다 — 그때는 재진입으로 보고 그대로 통과한다.
    """
    try:
        st = os.stat(path)
    except OSError:
        return False
    maj = os.major(st.st_dev)
    minr = os.minor(st.st_dev)
    want = st.st_ino
    pid = os.getpid()
    try:
        with open("/proc/locks", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if "FLOCK" not in line or "->" in line:
                    continue
                parts = line.split()
                try:
                    i = parts.index("FLOCK")
                except ValueError:
                    continue
                rest = parts[i + 1:]
                if len(rest) < 4 or rest[1] not in ("WRITE", "RW"):
                    continue
                try:
                    lpid = int(rest[2])
                except ValueError:
                    continue
                if lpid != pid:
                    continue
                mi = rest[3].split(":")
                if len(mi) != 3:
                    continue
                try:
                    # /proc/locks 형식: maj(16진):min(16진):inode(10진)
                    if (int(mi[0], 16), int(mi[1], 16), int(mi[2], 10)) == (maj, minr, want):
                        return True
                except ValueError:
                    continue
    except OSError:
        return False
    return False


@contextlib.contextmanager
def chrome_slot(name: str = "", *, lock_wait=None, min_ram_mb=None, mem_wait=None):
    """크롬/Playwright 기동 슬롯. `with chrome_slot("이름"), <세션> as p:` 처럼 쓴다.

    yield 되는 info dict: guarded, rollback, reentrant, lock_wait_ms, lock_timeout,
    avail_mb, min_ram_mb, mem_wait_ms, mem_low, hold_ms.
    """
    if not guard_enabled():
        _emit("bypass", name=name, reason="UI_CHROME_SERIAL_GUARD=0")
        yield {"guarded": False, "rollback": True, "name": name}
        return

    st = getattr(_TLS, "state", None)
    if st is None:
        st = _TLS.state = {"depth": 0}
    if st["depth"] > 0:
        st["depth"] += 1
        try:
            yield {"guarded": True, "reentrant": True, "name": name}
        finally:
            st["depth"] -= 1
        return

    lock_wait = _env_float("UI_CHROME_LOCK_WAIT_SEC", 120.0) if lock_wait is None else float(lock_wait)
    min_ram_mb = _env_float("UI_CHROME_MIN_RAM_MB", 2048.0) if min_ram_mb is None else float(min_ram_mb)
    mem_wait = _env_float("UI_CHROME_MEM_WAIT_SEC", 60.0) if mem_wait is None else float(mem_wait)

    lp = _lock_path()
    info = {
        "guarded": True, "rollback": False, "reentrant": False, "process_held": False, "name": name,
        "lock": str(lp), "lock_wait_ms": 0.0, "lock_timeout": False,
        "min_ram_mb": round(min_ram_mb, 1), "avail_mb": None, "mem_wait_ms": 0.0, "mem_low": False,
        "hold_ms": 0.0,
    }
    fp = None
    acquired = False
    t_enter = time.time()
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
        fp = open(lp, "a+", encoding="utf-8")
        t0 = time.time()
        if _proc_lock_held_by_me(lp):
            # 같은 프로세스가 이미 락 보유(ui_gate_share.gate_lock · ui_dynamic_gate) → 자기잠금 없이 통과
            info["reentrant"] = True
            info["process_held"] = True
            acquired = False
        elif fcntl is None:
            acquired = True
        else:
            deadline = t0 + max(0.0, lock_wait)
            while True:
                try:
                    fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.time() >= deadline:
                        info["lock_timeout"] = True
                        break
                    time.sleep(min(0.1, max(0.01, deadline - time.time())))
        info["lock_wait_ms"] = round((time.time() - t0) * 1000.0, 1)
        if info["lock_timeout"] and os.environ.get("UI_CHROME_LOCK_STRICT", "0").strip() == "1":
            raise TimeoutError(f"chrome serial lock busy > {lock_wait:.0f}s ({lp})")

        avail = mem_available_mb()
        info["avail_mb"] = None if avail is None else round(avail, 1)
        if avail is not None and avail < min_ram_mb:
            t1 = time.time()
            mdeadline = t1 + max(0.0, mem_wait)
            while avail is not None and avail < min_ram_mb and time.time() < mdeadline:
                time.sleep(min(0.25, max(0.01, mdeadline - time.time())))
                avail = mem_available_mb()
                info["avail_mb"] = None if avail is None else round(avail, 1)
            info["mem_wait_ms"] = round((time.time() - t1) * 1000.0, 1)
            if avail is not None and avail < min_ram_mb:
                info["mem_low"] = True
                if os.environ.get("UI_CHROME_MEM_STRICT", "0").strip() == "1":
                    raise RuntimeError(f"chrome guard mem low: {avail:.0f}MB < {min_ram_mb:.0f}MB")

        st["depth"] = 1
        try:
            yield info
        finally:
            st["depth"] = 0
            info["hold_ms"] = round((time.time() - t_enter) * 1000.0, 1)
    finally:
        if fp is not None:
            try:
                if acquired and fcntl is not None:
                    fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                fp.close()
            except Exception:
                pass
        _emit(
            "slot", name=name, guarded=True,
            reentrant=info["reentrant"], process_held=info["process_held"],
            lock_wait_ms=info["lock_wait_ms"], lock_timeout=info["lock_timeout"],
            avail_mb=info["avail_mb"], min_ram_mb=info["min_ram_mb"],
            mem_wait_ms=info["mem_wait_ms"], mem_low=info["mem_low"], hold_ms=info["hold_ms"],
        )


class _Terminated(Exception):
    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def _pg_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _safe_killpg(pgid, sig) -> bool:
    """자기 그룹(또는 1 이하)은 절대 안 건드린다."""
    if pgid is None or int(pgid) <= 1 or int(pgid) == os.getpgrp():
        return False
    try:
        os.killpg(int(pgid), sig)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _cleanup_group(proc, grace=None) -> dict:
    """start_new_session=True 로 띄운 자식의 그룹만 정리: SIGTERM → 유예 → SIGKILL."""
    if grace is None:
        grace = _env_float("UI_CHROME_KILL_GRACE_SEC", 3.0)
    pgid = proc.pid if proc is not None else None
    if pgid is None or pgid <= 1 or pgid == os.getpgrp():
        return {"killed_group": False, "reason": "unsafe_pgid"}
    if proc.poll() is None:
        _safe_killpg(pgid, signal.SIGTERM)
        end = time.time() + max(0.0, grace)
        while time.time() < end and proc.poll() is None:
            time.sleep(0.05)
    if _pg_alive(pgid):
        _safe_killpg(pgid, signal.SIGTERM)
        end = time.time() + min(1.0, max(0.1, grace))
        while time.time() < end and _pg_alive(pgid):
            time.sleep(0.05)
    if _pg_alive(pgid):
        _safe_killpg(pgid, signal.SIGKILL)
        time.sleep(0.05)
    try:
        proc.wait(timeout=1.0)
    except Exception:
        pass
    return {"killed_group": True, "pgid": pgid}


def run_guarded(argv) -> int:
    """`chrome_serial_guard.py -- cmd…` 본체. 슬롯 안에서 자식을 새 세션으로 띄우고 그룹째 정리한다."""
    argv = list(argv)
    if not argv:
        return 2
    if not guard_enabled():
        return subprocess.call(argv)
    with chrome_slot(os.path.basename(argv[0])) as info:
        proc = subprocess.Popen(argv, start_new_session=True)
        old = {}

        def _fwd(signum, frame):
            raise _Terminated(signum)

        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            try:
                old[s] = signal.signal(s, _fwd)
            except Exception:
                pass
        rc = None
        try:
            while True:
                try:
                    rc = proc.wait()
                    break
                except _Terminated as t:
                    _safe_killpg(proc.pid, t.signum)
                    end = time.time() + _env_float("UI_CHROME_KILL_GRACE_SEC", 3.0)
                    while time.time() < end and proc.poll() is None:
                        try:
                            time.sleep(0.05)
                        except _Terminated:
                            pass
                    if proc.poll() is None:
                        _safe_killpg(proc.pid, signal.SIGKILL)
                    try:
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
                    rc = 128 + t.signum
                    break
        finally:
            for s, h in old.items():
                try:
                    signal.signal(s, h)
                except Exception:
                    pass
            _cleanup_group(proc)
            info["child_rc"] = rc
        return rc if rc is not None else 1


def _status() -> int:
    lp = _lock_path()
    ap = _events_path()
    tail = []
    if ap is not None and ap.exists():
        try:
            lines = ap.read_text(encoding="utf-8", errors="ignore").splitlines()[-5:]
            tail = [json.loads(x) for x in lines if x.strip()]
        except Exception:
            tail = []
    out = {
        "guard_enabled": guard_enabled(),
        "lock_file": str(lp),
        "same_as_ui_dynamic_gate_lock": lp.name == ".ui_gate_chromium.lock",
        "events_file": str(ap) if ap else None,
        "mem_available_mb": None if mem_available_mb() is None else round(mem_available_mb(), 1),
        "min_ram_mb": _env_float("UI_CHROME_MIN_RAM_MB", 2048.0),
        "lock_wait_sec": _env_float("UI_CHROME_LOCK_WAIT_SEC", 120.0),
        "recent_events": tail,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


# ───────────────────────────── 자체시험 ─────────────────────────────
def _child_times(hold: float) -> int:
    with chrome_slot("selftest_child") as info:
        t_in = time.time()
        time.sleep(hold)
        t_out = time.time()
    print(json.dumps({"in": t_in, "out": t_out, "info": info}))
    return 0


def _pid_dead(pid: int) -> bool:
    p = f"/proc/{pid}/stat"
    if not os.path.exists(p):
        return True
    try:
        txt = Path(p).read_text(errors="ignore")
        state = txt.rsplit(")", 1)[1].strip().split()[0]
        return state == "Z"
    except Exception:
        return not os.path.exists(p)


def _selftest() -> int:
    results = []
    tmp = tempfile.mkdtemp(prefix="csg_selftest_")
    lockf = os.path.join(tmp, "guard.lock")
    eventsf = os.path.join(tmp, "events.jsonl")
    memf = os.path.join(tmp, "meminfo")
    base = dict(os.environ)
    for k in ("UI_CHROME_MIN_RAM_MB", "UI_CHROME_LOCK_WAIT_SEC", "UI_CHROME_MEM_WAIT_SEC",
              "UI_CHROME_LOCK_STRICT", "UI_CHROME_MEM_STRICT", "UI_CHROME_KILL_GRACE_SEC"):
        base.pop(k, None)
    base.update({
        "UI_CHROME_GUARD_LOCK": lockf,
        "UI_CHROME_GUARD_EVENTS": eventsf,
        "UI_CHROME_MEMINFO_PATH": memf,
        "UI_CHROME_LOCK_WAIT_SEC": "20",
        "UI_CHROME_MIN_RAM_MB": "2048",
        "UI_CHROME_MEM_WAIT_SEC": "0.3",
        "UI_CHROME_KILL_GRACE_SEC": "1.0",
    })
    Path(memf).write_text("MemTotal:       16000000 kB\nMemAvailable:    8192000 kB\n", encoding="utf-8")

    def check(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        print(("PASS " if cond else "FAIL ") + name + (" — " + detail if detail else ""))

    check("기본 락 파일 = ui_dynamic_gate 와 같은 파일", DEFAULT_LOCK.name == ".ui_gate_chromium.lock", str(DEFAULT_LOCK))

    # 1) 롤백 OFF
    env_off = dict(base, UI_CHROME_SERIAL_GUARD="0")
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--", sys.executable, "-c", "print('ROLLBACK_OK')"],
                       env=env_off, capture_output=True, text=True, timeout=30)
    check("롤백 OFF: 래퍼 명령 그대로 실행", p.returncode == 0 and "ROLLBACK_OK" in p.stdout, f"rc={p.returncode}")
    check("롤백 OFF: 락 파일 안 만듦", not os.path.exists(lockf), lockf)
    check("롤백 OFF: 이벤트 기록 없음", (not os.path.exists(eventsf)) or not Path(eventsf).read_text(encoding="utf-8").strip(), eventsf)
    # 롤백 OFF 는 락 파일을 만들지 않는다(위 실행 전 없었음)
    # 2) 동시 2개 직렬화
    env2 = dict(base)
    env2["_CSG_HOLD"] = "0.7"
    t_start = time.time()
    c1 = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--_child-times"], env=env2,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    c2 = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--_child-times"], env=env2,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    o1, e1 = c1.communicate(timeout=30)
    o2, e2 = c2.communicate(timeout=30)
    elapsed = time.time() - t_start
    try:
        d1 = json.loads(o1.strip().splitlines()[-1])
        d2 = json.loads(o2.strip().splitlines()[-1])
        overlap = not (d2["in"] >= d1["out"] - 0.03 or d1["in"] >= d2["out"] - 0.03)
        waits = sorted([d1["info"].get("lock_wait_ms", 0), d2["info"].get("lock_wait_ms", 0)])
        check("동시 2개 직렬화: 시간 겹침 없음", (not overlap) and elapsed >= 1.3,
              f"elapsed={elapsed:.2f}s waits={waits}")
        check("동시 2개 직렬화: 뒤에 온 쪽 대기 기록", waits[1] >= 300, f"waits={waits}")
    except Exception as ex:
        check("동시 2개 직렬화", False, f"parse err {ex} out1={o1[:120]} err1={e1[:120]} out2={o2[:120]} err2={e2[:120]}")

    # 3) 메모리 부족 대기/경고
    Path(memf).write_text("MemTotal:       16000000 kB\nMemAvailable:     512000 kB\n", encoding="utf-8")
    env3 = dict(base, _CSG_HOLD="0.05")
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--_child-times"], env=env3,
                       capture_output=True, text=True, timeout=30)
    try:
        d3 = json.loads(p.stdout.strip().splitlines()[-1])
        check("메모리 부족: 기다렸다 경고 후 통과", d3["info"].get("mem_low") is True and d3["info"].get("mem_wait_ms", 0) >= 200,
              f"avail={d3['info'].get('avail_mb')} wait_ms={d3['info'].get('mem_wait_ms')}")
    except Exception as ex:
        check("메모리 부족 대기/경고", False, f"{ex} {p.stdout[:120]} {p.stderr[:120]}")
    Path(memf).write_text("MemTotal:       16000000 kB\nMemAvailable:    8192000 kB\n", encoding="utf-8")
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--_child-times"], env=env3,
                       capture_output=True, text=True, timeout=30)
    try:
        d4 = json.loads(p.stdout.strip().splitlines()[-1])
        check("메모리 충분: 대기 0·경고 없음", d4["info"].get("mem_low") is False and d4["info"].get("mem_wait_ms", 0) == 0,
              f"avail={d4['info'].get('avail_mb')}")
    except Exception as ex:
        check("메모리 충분", False, str(ex))

    # 4) 프로세스 그룹 정리: 래퍼에 SIGTERM → 자식 + 손자(sleep) 모두 종료
    grand_code = ("import subprocess,time; p=subprocess.Popen(['sleep','60']); print(p.pid, flush=True); time.sleep(60)")
    wp = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--", sys.executable, "-c", grand_code],
                          env=base, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    gpid = None
    try:
        line = wp.stdout.readline().strip()
        gpid = int(line)
    except Exception:
        gpid = None
    time.sleep(0.2)
    wp.send_signal(signal.SIGTERM)
    try:
        wp.wait(timeout=10)
    except Exception:
        wp.kill()
    dead_ok = False
    if gpid:
        for _ in range(40):
            if _pid_dead(gpid):
                dead_ok = True
                break
            time.sleep(0.05)
    check("프로세스 그룹 정리: SIGTERM → 자식·손자 종료", bool(gpid) and dead_ok and wp.returncode == 143,
          f"gpid={gpid} rc={wp.returncode} dead={dead_ok}")

    # 5) 이벤트 기록 확인
    ev_ok = False
    try:
        lines = [json.loads(x) for x in Path(eventsf).read_text(encoding="utf-8").splitlines() if x.strip()]
        ev_ok = len(lines) >= 3 and any(x.get("event") == "slot" for x in lines)
    except Exception:
        pass
    check("이벤트 jsonl 기록", ev_ok, eventsf)

    # 6) 중첩(재진입) 잠금 없음
    os.environ["UI_CHROME_GUARD_LOCK"] = lockf
    os.environ["UI_CHROME_GUARD_EVENTS"] = ""
    os.environ["UI_CHROME_MEMINFO_PATH"] = memf
    try:
        with chrome_slot("outer") as a:
            with chrome_slot("inner") as b:
                nested_ok = b.get("reentrant") is True and a.get("guarded") is True
    finally:
        for k in ("UI_CHROME_GUARD_LOCK", "UI_CHROME_GUARD_EVENTS", "UI_CHROME_MEMINFO_PATH"):
            os.environ.pop(k, None)
    check("같은 스레드 중첩 호출 재진입 OK", nested_ok)

    # 6b) 같은 프로세스 다른 fd 가 이미 락 보유(ui_gate_share.gate_lock·ui_dynamic_gate) → 자기잠금 없이 통과
    held_fp = open(lockf, "a+", encoding="utf-8")
    if fcntl is not None:
        fcntl.flock(held_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.environ["UI_CHROME_GUARD_LOCK"] = lockf
    os.environ["UI_CHROME_GUARD_EVENTS"] = ""
    os.environ["UI_CHROME_MEMINFO_PATH"] = memf
    try:
        _t0 = time.time()
        with chrome_slot("proc_held") as ph:
            _dt = time.time() - _t0
            proc_held_ok = ph.get("process_held") is True and ph.get("reentrant") is True and _dt < 0.5
        # 부모가 잡은 락은 그대로 살아 있어야 한다(우리가 풀지 않음)
        still_held = True
        if fcntl is not None:
            probe = open(lockf, "a+", encoding="utf-8")
            try:
                fcntl.flock(probe.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                still_held = False
            except OSError:
                still_held = True
            finally:
                probe.close()
    finally:
        for k in ("UI_CHROME_GUARD_LOCK", "UI_CHROME_GUARD_EVENTS", "UI_CHROME_MEMINFO_PATH"):
            os.environ.pop(k, None)
        if fcntl is not None:
            try:
                fcntl.flock(held_fp.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
        held_fp.close()
    check("같은 프로세스 기보유 락 → 자기잠금 없이 통과·안 풀음", proc_held_ok and still_held,
          f"dt={round(_dt, 3)} still_held={still_held}")

    # 7) 롤백 OFF in-process
    os.environ["UI_CHROME_SERIAL_GUARD"] = "0"
    os.environ["UI_CHROME_GUARD_EVENTS"] = ""
    try:
        with chrome_slot("off") as off_info:
            rollback_ok = off_info.get("guarded") is False and off_info.get("rollback") is True
    finally:
        os.environ.pop("UI_CHROME_SERIAL_GUARD", None)
        os.environ.pop("UI_CHROME_GUARD_EVENTS", None)
    check("롤백 OFF in-process", rollback_ok)

    # 청소: 시험용 임시 파일만(작업공간 밖 tmp)
    try:
        for n in os.listdir(tmp):
            os.unlink(os.path.join(tmp, n))
        os.rmdir(tmp)
    except Exception:
        pass

    passed = sum(1 for _, ok, _ in results if ok)
    ok_all = passed == len(results)
    print(f"CHROME_SERIAL_GUARD_SELFTEST_{'PASS' if ok_all else 'FAIL'} {passed}/{len(results)}")
    return 0 if ok_all else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    if "--status" in argv:
        return _status()
    if "--_child-times" in argv:
        return _child_times(float(os.environ.get("_CSG_HOLD", "0.7")))
    if "--" in argv:
        i = argv.index("--")
        return run_guarded(argv[i + 1:])
    if argv and argv[0].startswith("--"):
        print(__doc__, file=sys.stderr)
        return 2
    if argv:
        return run_guarded(argv)
    print("usage: chrome_serial_guard.py --selftest | --status | -- cmd…", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
