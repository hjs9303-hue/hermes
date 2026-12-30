#!/usr/bin/env python3
"""
system_resource_monitor.py — 서버 리소스(RAM, Swap, Load, 프로세스 폭증) 자동 감시 및 알람봇 연동
v2 — 자동 스로틀링 기능 추가: 임계치 초과 시 비중요 크론 일시중지, 정상화 후 복구
"""

import os
import sys
import time
import json
import subprocess
import logging
from pathlib import Path
from datetime import datetime

STATE_FILE = Path("/tmp/hermes_resource_monitor_state.json")
ALERT_SCRIPT = Path("/home/fred9303/.hermes/scripts/send_telegram_alert.py")
LOG_FILE = Path("/home/fred9303/.hermes/logs/resource_monitor.log")

# 임계치 설정 (4코어, 14GB RAM 기준)
THRESHOLD_RAM_MIN_AVAILABLE_GB = 1.5
THRESHOLD_RAM_MAX_PERCENT = 88.0
THRESHOLD_SWAP_MAX_GB = 8.0
# 일시중지(스로틀) 판단용 별도 기준: 만성 스왑(8~9GB)으로 파이프라인이 영구 정지하지 않도록 더 높게 둔다
THRESHOLD_SWAP_THROTTLE_GB = 12.0  # kr3 261220-27: 이 서버는 만성 스왑 10GB(총 23GB)라 10.0 이면 영구 스로틀
THRESHOLD_LOAD_1M = 15.0
THRESHOLD_PROCESS_DUPLICATE = 10
ALERT_COOLDOWN_SECONDS = 900

# 긴급 자가 치유(Circuit Breaker) 임계치
CIRCUIT_BREAKER_RAM_MIN_GB = 0.8
CIRCUIT_BREAKER_LOAD_1M = 25.0
CIRCUIT_BREAKER_SPIKE_COUNT = 15

# ─── 스로틀 설정 ───
# 임계치 초과 시 일시중지할 크론 서비스 목록 (systemd --user unit 이름)
THROTTLE_SERVICES = [
    "bridge-raw-messages.timer",
    "bridge-raw-news.timer",
    "hermes-compound-learning.timer",
    "hermes-news-repair.timer",
]

# 2026-12-25 pickle_4: core038/hub37 허브가 이미 같은 작업을 직접 돌리는 타이머와
# intentional_stops.json 에 등록된 의도적 정지 타이머는 스로틀 stop/restore 토글에서 뺀다.
# (허브 항목과 겹치는 타이머를 껐다 켜면 같은 일이 두 번 돌거나 복구가 되살린다)
# 롤백: RESOURCE_MONITOR_DEDUP_FILTER=0
INTENTIONAL_STOPS_FILE = Path("/home/fred9303/.hermes/intentional_stops.json")
HUB_SCRIPT_PATHS = (
    Path("/home/fred9303/.hermes/scripts/timer_hub_core038.py"),
    Path("/home/fred9303/.hermes/scripts/timer_hub_37.py"),
)
HUB_COVERED_DEFAULT = ("hermes-news-repair", "hermes-compound-learning")

# 스로틀 상태 파일
THROTTLE_STATE_FILE = Path("/tmp/hermes_resource_throttle_state.json")

# 스로틀 재중지 쿨다운(초). 자원이 정상화돼 스로틀을 풀었는데 곧바로 다시
# 넘으면 4개 타이머가 꺼짐/켜짐을 반복한다(2026-12-20 00:42·00:54 두 번).
# 마지막 복구 뒤 이 시간 안에는 다시 스로틀하지 않는다.
THROTTLE_RECOOL_SEC = 1800

# 로깅 설정
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("resource_monitor")


def get_zombie_processes():
    """좀비 프로세스 (defunct) 목록 조회"""
    try:
        res = subprocess.run(
            ["ps", "-eo", "stat,pid,cmd"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        zombies = []
        for line in res.stdout.strip().split("\n")[1:]:
            parts = line.strip().split(None, 2)
            if len(parts) >= 3 and "Z" in parts[0]:
                zombies.append({"stat": parts[0], "pid": parts[1], "cmd": parts[2]})
        return zombies
    except Exception:
        return []


def trigger_circuit_breaker(target_scripts: list, reason: str):
    """긴급 자가 치유: 임계치 초과 시 프로세스 정지 시도"""
    for script_name in target_scripts:
        try:
            res = subprocess.run(
                ["pkill", "-f", script_name],
                capture_output=True, text=True, timeout=10,
            )
            logger.info(f"circuit_breaker: pkill {script_name} -> rc={res.returncode}")
        except Exception as e:
            logger.error(f"circuit_breaker: pkill {script_name} 실패: {e}")


def _proc_memory(text):
    fields = {k.rstrip(":"): int(v)*1024 for k,v,*unit in
              (row.split() for row in text.splitlines()) if unit == ["kB"]}
    total, avail, swap, free = (fields[k] for k in
                               ("MemTotal","MemAvailable","SwapTotal","SwapFree"))
    if not 0 < avail <= total or not 0 <= free <= swap:
        raise ValueError("meminfo")
    gb = 1024**3
    return dict(ram_total_gb=round(total/gb,2), ram_used_gb=round((total-avail)/gb,2),
                ram_avail_gb=round(avail/gb,2), ram_pct=round(100*(total-avail)/total,1),
                swap_total_gb=round(swap/gb,2), swap_used_gb=round((swap-free)/gb,2))


def get_memory_info():
    """메모리 정보 조회 (실측 기준)"""
    try:
        if os.getenv("L5_PROC_MEMORY") == "1":
            try:
                return _proc_memory(Path("/proc/meminfo").read_text())
            except (OSError, KeyError, ValueError):
                pass  # preserve free -b fallback
        res = subprocess.run(["free", "-b"], capture_output=True, text=True, timeout=5)
        lines = res.stdout.strip().split("\n")
        mem_line = [l for l in lines if l.startswith("Mem:")][0]
        swap_line = [l for l in lines if l.startswith("Swap:")][0]
        mem_parts = mem_line.split()
        swap_parts = swap_line.split()
        mem_total = int(mem_parts[1]) / (1024**3)
        mem_used = int(mem_parts[2]) / (1024**3)
        mem_avail = int(mem_parts[6]) / (1024**3) if len(mem_parts) > 6 else int(mem_parts[3]) / (1024**3)
        swap_total = int(swap_parts[1]) / (1024**3)
        swap_used = int(swap_parts[2]) / (1024**3)
        return {
            "ram_total_gb": round(mem_total, 2),
            "ram_used_gb": round(mem_used, 2),
            "ram_avail_gb": round(mem_avail, 2),
            "ram_pct": round(mem_used / mem_total * 100, 1),
            "swap_total_gb": round(swap_total, 2),
            "swap_used_gb": round(swap_used, 2),
        }
    except Exception as e:
        logger.error(f"get_memory_info 실패: {e}")
        return {"ram_total_gb": 0, "ram_used_gb": 0, "ram_avail_gb": 0, "ram_pct": 0, "swap_total_gb": 0, "swap_used_gb": 0}


def get_load_info():
    """Load Average 조회 (261227 load_gate 정본 지표 load5 + 측정 원시값)"""
    try:
        import load_gate as _lg_srm
        load1, _l5raw, load15 = _lg_srm.raw_loads()
        g = _lg_srm.check(persist=False)
        load5 = float(g.get("load1") or _l5raw)
        return {"load1": round(load1, 2), "load5": round(load5, 2), "load15": round(load15, 2),
                "band": g.get("band"), "blocked": g.get("blocked"), "max_lanes": g.get("max_lanes")}
    except Exception:
        return {"load1": 0, "load5": 0, "load15": 0}


def get_top_processes(limit=5):
    """TOP 프로세스 조회"""
    try:
        res = subprocess.run(
            ["ps", "-u", "fred9303", "-eo", "pid,pcpu,pmem,cmd", "--sort=-pmem"],
            capture_output=True, text=True, timeout=5,
        )
        lines = res.stdout.strip().split("\n")[1:limit+1]
        procs = []
        for line in lines:
            parts = line.strip().split(None, 3)
            if len(parts) >= 4:
                procs.append(f"  • {parts[3]} (PID {parts[0]}): RAM {parts[2]}%, CPU {parts[1]}%")
        return procs if procs else ["  • (프로세스 정보 없음)"]
    except Exception:
        return ["  • (조회 실패)"]


def detect_process_spikes():
    """동일 스크립트/명령어 중복 폭증 감지 (시스템 데몬 제외)"""
    EXCLUDED_PREFIXES = (
        "postgres:", "docker", "containerd", "/usr/bin/", "/usr/lib/",
        "[", "sshd", "systemd", "dbus", "gvfs", "pipewire", "wireplumber",
        "sleep", "cat", "ps", "grep", "awk", "sed"
    )
    try:
        res = subprocess.run(
            ["ps", "-u", "fred9303", "-eo", "cmd"],
            capture_output=True, text=True, timeout=5,
        )
        counts = {}
        for line in res.stdout.strip().split("\n")[1:]:
            cmd = line.strip()
            if not cmd:
                continue
            if ".py" in cmd:
                parts = cmd.split()
                script_parts = [p for p in parts if p.endswith(".py")]
                key = Path(script_parts[0]).name if script_parts else cmd[:40]
            else:
                first = cmd.split()[0]
                if any(first.startswith(p) for p in EXCLUDED_PREFIXES):
                    continue
                key = Path(first).name
            if any(key.startswith(p) for p in EXCLUDED_PREFIXES):
                continue
            counts[key] = counts.get(key, 0) + 1
        spikes = []
        for name, count in sorted(counts.items(), key=lambda x: x[1], reverse=True):
            if count >= THRESHOLD_PROCESS_DUPLICATE:
                spikes.append((name, count))
        return spikes
    except Exception:
        return []


def send_alert(message: str):
    """send_telegram_alert.py를 통해 알람 전송"""
    if not ALERT_SCRIPT.exists():
        logger.error(f"Alert script not found: {ALERT_SCRIPT}")
        return False
    ok = False
    try:
        # 2026-12-17 (키링1 공장점검 #40): 텔레그램 4096자 한도로 경고가 통째로 버려지고 있었다.
        # ("Bad Request: message is too long" — 06:00·06:06 실제 실패) 3500자씩 잘라 여러 통으로 보낸다.
        chunks, rest = [], message
        while rest:
            if len(rest) <= 3500:
                chunks.append(rest)
                break
            cut = rest.rfind(chr(10), 0, 3500)
            if cut < 1000:
                cut = 3500
            chunks.append(rest[:cut])
            rest = rest[cut:].lstrip(chr(10))
        ok = True
        for _i, _part in enumerate(chunks, 1):
            _text = _part if len(chunks) == 1 else ("(%d/%d)" % (_i, len(chunks))) + chr(10) + _part
            proc = subprocess.run(
                [sys.executable, str(ALERT_SCRIPT), _text],
                capture_output=True, text=True, timeout=15,
            )
            if proc.returncode == 0:
                logger.info("Alert sent successfully")
            else:
                logger.error(f"Failed to send alert: {proc.stderr}")
                ok = False
    except Exception as e:
        logger.error(f"Exception sending alert: {e}")
        ok = False
    return ok


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {"last_alert_time": 0, "in_alert": False, "last_reasons": []}


def save_state(state):
    try:
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2))
    except Exception:
        pass


def load_throttle_state():
    """스로틀 상태 로드"""
    if THROTTLE_STATE_FILE.exists():
        try:
            return json.loads(THROTTLE_STATE_FILE.read_text())
        except Exception:
            pass
    return {"throttled_services": [], "throttled_at": None, "throttle_count": 0}


def save_throttle_state(state):
    """스로틀 상태 저장"""
    try:
        THROTTLE_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2))
    except Exception:
        pass


def _hub_item_names():
    """core038 ITEMS 키 · hub37 GROUPS 작업 이름을 AST로 읽어 모은다(부작용 없음)."""
    import ast
    names = set(HUB_COVERED_DEFAULT)
    for fp in HUB_SCRIPT_PATHS:
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        for node in tree.body:
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
                continue
            tgts = [getattr(t, "id", "") for t in node.targets]
            if "ITEMS" in tgts:
                for k in node.value.keys:
                    if isinstance(k, ast.Constant) and isinstance(k.value, str):
                        names.add(k.value)
            elif "GROUPS" in tgts:
                for v in node.value.values:
                    if isinstance(v, (ast.List, ast.Tuple)):
                        for el in v.elts:
                            if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                names.add(el.value)
    return names


def excluded_throttle_services():
    """스로틀(중지·복구)에서 빼야 할 타이머 → 사유. RESOURCE_MONITOR_DEDUP_FILTER=0 이면 빈 집합."""
    if os.environ.get("RESOURCE_MONITOR_DEDUP_FILTER", "1").strip().lower() in ("0", "false", "off", "no"):
        return {}
    out = {}
    try:
        data = json.loads(INTENTIONAL_STOPS_FILE.read_text(encoding="utf-8"))
        for t in (data.get("timers") or {}):
            unit = t if str(t).endswith(".timer") else f"{t}.timer"
            out[unit] = "intentional_stops"
    except Exception:
        pass
    try:
        for n in _hub_item_names():
            out[n if n.endswith(".timer") else n + ".timer"] = "hub_covered"
    except Exception:
        pass
    return out


def throttle_services(reasons):
    """
    임계치 초과 시 비중요 크론 서비스를 일시중지.
    이미 스로틀 상태이면 중복 실행 방지.
    """
    throttle_state = load_throttle_state()
    currently_throttled = throttle_state.get("throttled_services", [])

    # Swap 또는 Load 임계치 초과 시에만 스로틀
    swap_exceeded = any("Swap" in r for r in reasons)
    load_exceeded = any("Load" in r for r in reasons)
    # 만성 스왑(경고 기준 8GB)만으로는 일시중지하지 않는다. 스로틀 기준(10GB) 이상일 때만.
    try:
        _mem = get_memory_info()
        if _mem.get("swap_used_gb", 0) < THRESHOLD_SWAP_THROTTLE_GB:
            swap_exceeded = False
    except Exception:
        pass

    if not (swap_exceeded or load_exceeded):
        return False

    if currently_throttled:
        logger.info(f"이미 스로틀 상태: {currently_throttled}")
        return False

    # 재중지 쿨다운: 방금 복구한 직후면 다시 끄지 않는다(꺼짐/켜짐 반복 방지)
    last_un = throttle_state.get("last_unthrottle_at")
    if last_un:
        try:
            _last = datetime.fromisoformat(last_un)
            _age = (datetime.now() - _last).total_seconds()
            if 0 <= _age < THROTTLE_RECOOL_SEC:
                logger.info(
                    "스로틀 쿨다운 중(마지막 복구 %d초 전, 기준 %d초) — 재중지 생략"
                    % (int(_age), THROTTLE_RECOOL_SEC)
                )
                return False
        except Exception:
            pass

    skipped = excluded_throttle_services()
    stopped = []
    for service in THROTTLE_SERVICES:
        if service in skipped:
            logger.info(f"스로틀 제외({skipped[service]}): {service}")
            continue
        try:
            # 서비스 존재 여부 확인
            check = subprocess.run(
                ["systemctl", "--user", "status", service],
                capture_output=True, text=True, timeout=5,
            )
            if check.returncode == 0 or "active" in check.stdout.lower():
                subprocess.run(
                    ["systemctl", "--user", "stop", service],
                    capture_output=True, text=True, timeout=10,
                )
                stopped.append(service)
                logger.info(f"스로틀 중지: {service}")
        except Exception as e:
            logger.error(f"스로틀 실패 {service}: {e}")

    if stopped:
        _new_state = {
            "throttled_services": stopped,
            "throttled_at": datetime.now().isoformat(),
            "throttle_count": throttle_state.get("throttle_count", 0) + 1,
        }
        # KR3: keep last_unthrottle_at; dropping it killed the cooldown and re-throttled 10 min later
        if throttle_state.get("last_unthrottle_at"):
            _new_state["last_unthrottle_at"] = throttle_state["last_unthrottle_at"]
        save_throttle_state(_new_state)
        return True
    return False


def unthrottle_services():
    """
    정상화 되면 스로틀 중단했던 서비스를 복구.
    """
    throttle_state = load_throttle_state()
    stopped = throttle_state.get("throttled_services", [])

    if not stopped:
        return False

    restarted = []
    skipped_any = []
    excluded = excluded_throttle_services()
    for service in stopped:
        if service in excluded:
            skipped_any.append(service)
            logger.info(f"스로틀 복구 제외({excluded[service]}): {service}")
            continue
        try:
            subprocess.run(
                ["systemctl", "--user", "start", service],
                capture_output=True, text=True, timeout=10,
            )
            restarted.append(service)
            logger.info(f"스로틀 복구: {service}")
        except Exception as e:
            logger.error(f"스로틀 복구 실패 {service}: {e}")

    if restarted or skipped_any:
        save_throttle_state({
            "throttled_services": [],
            "throttled_at": None,
            "throttle_count": throttle_state.get("throttle_count", 0),
            "last_unthrottle_at": datetime.now().isoformat(),
        })
        return True
    return False


def main():
    check_only = "--check-only" in sys.argv
    force = "--force-alert" in sys.argv

    mem = get_memory_info()
    load = get_load_info()
    spikes = detect_process_spikes()

    reasons = []
    # 1. RAM 점검
    if mem["ram_avail_gb"] < THRESHOLD_RAM_MIN_AVAILABLE_GB:
        reasons.append(f"가용 RAM 부족 (가용: {mem['ram_avail_gb']}GB / 전체: {mem['ram_total_gb']}GB, 기준: < {THRESHOLD_RAM_MIN_AVAILABLE_GB}GB)")
    elif mem["ram_pct"] >= THRESHOLD_RAM_MAX_PERCENT:
        reasons.append(f"RAM 사용률 위험 ({mem['ram_pct']}%, 기준: >= {THRESHOLD_RAM_MAX_PERCENT}%)")

    # 2. Swap 점검
    if mem["swap_used_gb"] >= THRESHOLD_SWAP_MAX_GB:
        reasons.append(f"Swap 메모리 과다 사용 ({mem['swap_used_gb']}GB / 전체: {mem['swap_total_gb']}GB, 기준: >= {THRESHOLD_SWAP_MAX_GB}GB)")

    # 3. Load Average 점검
    if load["load1"] >= THRESHOLD_LOAD_1M:
        reasons.append(f"CPU Load Average 과부하 (1분 부하: {load['load1']}, 기준: >= {THRESHOLD_LOAD_1M})")

    # 4. 프로세스 폭증 점검 (실제 동일 스크립트 중복만)
    for name, count in spikes:
        if count >= 2 * THRESHOLD_PROCESS_DUPLICATE:
            reasons.append(f"중복 프로세스 폭증 ({name}: {count}개 실행 중)")
        elif count >= THRESHOLD_PROCESS_DUPLICATE:
            reasons.append(f"프로세스 주의 ({name}: {count}개 실행 중 — 동일 서비스 복수 실행일 수 있음)")

    # 5. 좀비 프로세스 점검
    zombies = get_zombie_processes()
    if len(zombies) >= 10:
        reasons.append(f"좀비 프로세스 누적 ({len(zombies)}개 대기 중)")

    # 6. 긴급 서킷브레이커 (Self-Healing) 실행 판단
    critical_scripts = [name for name, count in spikes if count >= CIRCUIT_BREAKER_SPIKE_COUNT]
    is_critical_resource = (mem["ram_avail_gb"] < CIRCUIT_BREAKER_RAM_MIN_GB or load["load1"] >= CIRCUIT_BREAKER_LOAD_1M)

    if (critical_scripts or (is_critical_resource and spikes)) and not check_only:
        target_list = critical_scripts if critical_scripts else [name for name, _ in spikes]
        reason_str = f"가용 RAM {mem['ram_avail_gb']}GB, Load {load['load1']}, 프로세스 {', '.join(target_list)}"
        trigger_circuit_breaker(target_list, reason_str)

    # 7. 스로틀 판단 (비중요 크론 일시중지)
    if not check_only and reasons:
        throttle_services(reasons)

    now = time.time()
    state = load_state()

    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
          f"RAM: {mem['ram_used_gb']}/{mem['ram_total_gb']}GB ({mem['ram_pct']}%, avail: {mem['ram_avail_gb']}GB) | "
          f"Swap: {mem['swap_used_gb']}/{mem['swap_total_gb']}GB | "
          f"Load: {load['load1']}, {load['load5']}, {load['load15']} | "
          f"Issues: {len(reasons)}")

    if check_only:
        if reasons:
            print("Detected Issues:\n- " + "\n- ".join(reasons))
        return

    # 경고는 남아 있으나 일시중지 기준 미만이면 스로틀만 해제 (알림 흐름은 그대로)
    if reasons and not force:
        _critical_now = (load["load1"] >= THRESHOLD_LOAD_1M) or (mem["swap_used_gb"] >= THRESHOLD_SWAP_THROTTLE_GB)
        if not _critical_now and load_throttle_state().get("throttled_services"):
            unthrottle_services()
            print("[INFO] 경고는 남아 있으나 일시중지 기준 미만 — 스로틀 복구")

    # 정상 상태인 경우
    if not reasons and not force:
        # 스로틀 복구
        if load_throttle_state().get("throttled_services"):
            unthrottle_services()
            print("[INFO] 리소스 정상화 — 스로틀 복구 완료")

        if state.get("in_alert"):
            recovery_msg = (
                f"✅ [헤르메스 서버 리소스 정상 복구]\n\n"
                f"• RAM 여유량: {mem['ram_avail_gb']} GB (사용률 {mem['ram_pct']}%)\n"
                f"• Swap 사용량: {mem['swap_used_gb']} GB\n"
                f"• Load Average: {load['load1']} (정상 안정화)\n"
                f"• 복구 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
            send_alert(recovery_msg)
            state["in_alert"] = False
            state["last_reasons"] = []
            save_state(state)

        # 이미 알람 발송된 상태에서는 스로틀 중복 방지 (쿨다운 정책)
        # 자원 경고가 지속되면 알림만 갱신하고 스로틀 재시도 않음
        return

    # 이상 상태인 경우
    should_alert = False
    if force:
        should_alert = True
    elif not state.get("in_alert"):
        should_alert = True  # 신규 발생
    elif now - state.get("last_alert_time", 0) >= ALERT_COOLDOWN_SECONDS:
        should_alert = True  # 쿨다운 경과 후 지속 경고

    if should_alert:
        top_procs = get_top_processes(limit=5)
        reasons_text = "\n".join([f"• {r}" for r in reasons])
        top_text = "\n".join(top_procs)

        alert_msg = (
            f"🚨 [헤르메스 서버 리소스 경고]\n\n"
            f"■ 감지된 이상\n"
            f"{reasons_text}\n\n"
            f"■ 시스템 현황\n"
            f"• RAM: {mem['ram_used_gb']}GB / {mem['ram_total_gb']}GB (여유: {mem['ram_avail_gb']}GB, 사용률: {mem['ram_pct']}%)\n"
            f"• Swap: {mem['swap_used_gb']}GB / {mem['swap_total_gb']}GB\n"
            f"• Load: {load['load1']}, {load['load5']}, {load['load15']} (4 Core 기준)\n\n"
            f"■ 주요 점유 프로세스 TOP 5\n"
            f"{top_text}\n\n"
            f"■ 권장 조치\n"
            f"• 중복 프로세스 종료 또는 단일 실행 락(Lock) 확인"
        )

        success = send_alert(alert_msg)
        if success:
            state["last_alert_time"] = now
            state["in_alert"] = True
            state["last_reasons"] = reasons
            save_state(state)


if __name__ == "__main__":
    main()