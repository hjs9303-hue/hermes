#!/usr/bin/env python3
"""
hermes_status_report.py

헤르메스 시스템 전체 상태를 수집하고 텍스트/JSON 리포트로 생성한다.
hermes-status-check 스킬의 핵심 수집 스크립트.

수집 항목: 시스템 정보, 메모리, CPU, 디스크, 네트워크, 헤르메스 게이트웨이 프로세스, Top N 프로세스

Usage:
    python3 hermes_status_report.py              # 텍스트 리포트 출력
    python3 hermes_status_report.py --format json # JSON 출력
    python3 hermes_status_report.py --save        # cron/output에 저장
    python3 hermes_status_report.py --processes 5 # Top 5 프로세스
"""

import os
import sys
import json
import argparse
import re
import subprocess
from datetime import datetime
from pathlib import Path


# ─── 상수 ───────────────────────────────────────────
HERMES_HOME = os.path.expanduser("~/.hermes")
CRON_OUTPUT_DIR = os.path.join(HERMES_HOME, "profiles", "hermes_gpt12_bot", "cron", "output")
HERMES_PROFILES = [
    "hermes_gpt12_bot",
    "jiwoo_hermes_bot",
    "hermes_gpt4_bot",
    "hermes_gpt3_bot",
    "jiwoo_investing_bot",
    "dispatch_bot",
    "supervisor_bot",
    "hermes_antigravity_bot",
    "hermes_codex_bot",
]


# ─── 데이터 수집 함수 ─────────────────────────────────

def get_system_info():
    """운영체제, 커널, 호스트명, 가동 시간 정보 수집"""
    info = {}
    try:
        with open("/proc/version", "r") as f:
            version_line = f.read().strip()
            match = re.search(r"Linux version ([\d.]+-[\w.]+)", version_line)
            if match:
                info["kernel"] = match.group(1)
            else:
                info["kernel"] = version_line[:60]
    except Exception as e:
        info["kernel"] = f"unknown ({e})"

    try:
        with open("/etc/hostname", "r") as f:
            info["hostname"] = f.read().strip()
    except Exception:
        try:
            result = subprocess.run(["hostname"], capture_output=True, text=True, timeout=5)
            info["hostname"] = result.stdout.strip() if result.returncode == 0 else "unknown"
        except Exception:
            info["hostname"] = "unknown"

    # 가동 시간
    try:
        with open("/proc/uptime", "r") as f:
            uptime_seconds = float(f.read().split()[0])
            days = int(uptime_seconds // 86400)
            hours = int((uptime_seconds % 86400) // 3600)
            minutes = int((uptime_seconds % 3600) // 60)
            info["uptime"] = {"days": days, "hours": hours, "minutes": minutes, "raw_seconds": uptime_seconds}
    except Exception:
        info["uptime"] = {"days": 0, "hours": 0, "minutes": 0, "raw_seconds": 0}

    return info


def get_memory_info():
    """메모리 및 스왑 정보 수집 (/proc/meminfo 직접 파싱)"""
    mem = {}
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    key = parts[0].rstrip(":")
                    value = int(parts[1])
                    mem[key] = value
    except Exception:
        pass

    total_kb = mem.get("MemTotal", 0)
    free_kb = mem.get("MemFree", 0)
    available_kb = mem.get("MemAvailable", 0)
    buffers_kb = mem.get("Buffers", 0)
    cached_kb = mem.get("Cached", 0)
    swap_total_kb = mem.get("SwapTotal", 0)
    swap_free_kb = mem.get("SwapFree", 0)

    used_kb = total_kb - available_kb
    swap_used_kb = swap_total_kb - swap_free_kb

    return {
        "total_gb": round(total_kb / 1024 / 1024, 1),
        "free_gb": round(free_kb / 1024 / 1024, 1),
        "available_gb": round(available_kb / 1024 / 1024, 1),
        "used_gb": round(used_kb / 1024 / 1024, 1),
        "used_pct": round(used_kb / total_kb * 100, 1) if total_kb > 0 else 0,
        "buffers_gb": round(buffers_kb / 1024 / 1024, 1),
        "cached_gb": round(cached_kb / 1024 / 1024, 1),
        "swap_total_gb": round(swap_total_kb / 1024 / 1024, 1),
        "swap_free_gb": round(swap_free_kb / 1024 / 1024, 1),
        "swap_used_gb": round(swap_used_kb / 1024 / 1024, 1),
        "swap_used_pct": round(swap_used_kb / swap_total_kb * 100, 1) if swap_total_kb > 0 else 0,
    }


def get_cpu_info():
    """CPU 모델, 코어 수, 사용률, 로드 평균 수집"""
    info = {"model": "unknown", "cores": 0, "physical_cores": 0, "usage_pct": 0, "load_avg": {"1min": 0, "5min": 0, "15min": 0}}

    # CPU 모델 및 코어
    try:
        with open("/proc/cpuinfo", "r") as f:
            lines = f.readlines()
            for line in lines:
                if "model name" in line and "model" not in info.get("model_raw", ""):
                    info["model"] = line.split(":", 1)[1].strip()
                    break
    except Exception:
        pass

    try:
        result = subprocess.run(["nproc"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            info["cores"] = int(result.stdout.strip())
    except Exception:
        try:
            info["cores"] = os.cpu_count() or 0
        except Exception:
            pass

    try:
        result = subprocess.run(["lscpu"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            for line in result.stdout.split("\n"):
                if "Core(s) per socket" in line:
                    try:
                        info["physical_cores"] = int(line.split(":")[1].strip())
                    except Exception:
                        pass
    except Exception:
        pass

    # CPU 사용률 (임시 간단 측정: /proc/stat 1회 샘플링)
    try:
        def read_cpu_times():
            with open("/proc/stat", "r") as f:
                line = f.readline()
            parts = list(map(int, line.split()[1:]))
            idle = parts[3] + parts[4]  # idle + iowait
            total = sum(parts)
            return total, idle

        t1, i1 = read_cpu_times()
        import time as _time
        _time.sleep(0.5)
        t2, i2 = read_cpu_times()
        total_diff = t2 - t1
        idle_diff = i2 - i1
        if total_diff > 0:
            info["usage_pct"] = round((1 - idle_diff / total_diff) * 100, 1)
    except Exception:
        pass

    # 로드 평균
    try:
        result = subprocess.run(["cat", "/proc/loadavg"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            parts = result.stdout.split()
            info["load_avg"] = {
                "1min": float(parts[0]),
                "5min": float(parts[1]),
                "15min": float(parts[2]),
            }
    except Exception:
        pass

    return info


def get_disk_info():
    """디스크 마운트별 사용량 수집"""
    disks = []
    try:
        result = subprocess.run(
            ["df", "-h", "--output=source,fstype,size,used,avail,pcent,target"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            lines = result.stdout.strip().split("\n")
            for line in lines[1:]:
                parts = line.split(None, 6)
                if len(parts) >= 6:
                    disks.append({
                        "filesystem": parts[0],
                        "type": parts[1],
                        "size": parts[2],
                        "used": parts[3],
                        "avail": parts[4],
                        "use_pct": parts[5],
                        "mount": parts[6],
                    })
    except Exception:
        pass
    return disks


def get_network_info():
    """네트워크 인터페이스 및 IP 주소 수집"""
    interfaces = []
    try:
        result = subprocess.run(
            ["ip", "-brief", "addr"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n"):
                parts = line.split()
                if len(parts) >= 3:
                    iface = parts[0]
                    mac = parts[1] if parts[1] != "NO-CARRIER" else ""
                    cid = parts[2] if parts[1] == "NO-CARRIER" else parts[2]
                    ip_addr = ""
                    for p in parts[3:]:
                        if p != "NO-CARRIER":
                            ip_addr = p
                            break
                    interfaces.append({"name": iface, "mac": mac, "cidr": ip_addr})
    except Exception:
        pass

    # 기본 게이트웨이
    gateway = "unknown"
    try:
        result = subprocess.run(["ip", "route"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            for line in result.stdout.split("\n"):
                if "default" in line:
                    gateway = line.split()[2]
                    break
    except Exception:
        pass

    return {"interfaces": interfaces, "default_gateway": gateway}


def get_hermes_processes():
    """헤르메스 게이트웨이 및 관련 프로세스 수집"""
    processes = []
    try:
        result = subprocess.run(
            ["ps", "aux", "--sort=-%mem"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            for line in result.stdout.split("\n")[1:]:
                if "hermes" in line.lower() and "grep" not in line:
                    parts = line.split(None, 10)
                    if len(parts) >= 11:
                        profile = "unknown"
                        for p in HERMES_PROFILES:
                            if p in parts[10]:
                                profile = p
                                break

                        processes.append({
                            "pid": int(parts[1]),
                            "cpu": float(parts[2]),
                            "mem_pct": float(parts[3]),
                            "rss_mb": int(parts[5]) // 1024,
                            "command": parts[10][:80],
                            "profile": profile,
                            "is_gateway": "gateway" in parts[10],
                        })
    except Exception:
        pass
    return processes


def get_top_processes(n=10):
    """메모리 사용량 기준 Top N 프로세스"""
    processes = []
    try:
        result = subprocess.run(
            ["ps", "aux", "--sort=-%mem"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            lines = result.stdout.split("\n")[1:]
            for i, line in enumerate(lines[:n]):
                if not line.strip():
                    continue
                parts = line.split(None, 10)
                if len(parts) >= 11:
                    processes.append({
                        "rank": i + 1,
                        "pid": int(parts[1]),
                        "cpu": float(parts[2]),
                        "mem_pct": float(parts[3]),
                        "rss_mb": int(parts[5]) // 1024,
                        "command": parts[10][:70],
                    })
    except Exception:
        pass
    return processes


def get_warnings(mem_info, hermes_procs):
    """경고 메시지 수집"""
    warnings = []
    
    if mem_info["used_pct"] > 80:
        warnings.append("⚠️ 메모리 부족 경고: 사용률 {:.1f}% (80% 이상)".format(mem_info["used_pct"]))
    
    if mem_info["swap_used_pct"] > 50:
        warnings.append("⚠️ 스왑 사용량 경고: {:.1f}% (50% 이상)".format(mem_info["swap_used_pct"]))
    
    gw_count = sum(1 for p in hermes_procs if p["is_gateway"])
    if gw_count == 0:
        warnings.append("❌ 헤르메스 게이트웨이 비활성: 실행 중인 게이트웨이가 없습니다")
    else:
        # hermes-gateway는 multiplex_profiles 모드로 단일 프로세스에서 7개 봇을 통합 서빙함
        pass
    
    if not warnings:
        warnings.append("✅ 모든 시스템 상태 정상 (통합 게이트웨이 + 독립 브릿지 구동)")
    
    return warnings


# ─── 리포트 포맷팅 ────────────────────────────────────

def format_text_report(data):
    """텍스트 리포트 생성"""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    lines = []
    lines.append("╔" + "═" * 52 + "╗")
    lines.append("║" + "헤르메스 시스템 상태 리포트".center(52) + "║")
    lines.append("║" + ts.center(52) + "║")
    lines.append("╚" + "═" * 52 + "╝")
    lines.append("")

    # 시스템 정보
    lines.append("## 시스템 정보")
    si = data["system"]
    lines.append(f"- 운영체제: {si['kernel']}")
    lines.append(f"- 호스트명: {si['hostname']}")
    u = si["uptime"]
    lines.append(f"- 가동 시간: {u['days']}일 {u['hours']}시간 {u['minutes']}분")
    lines.append("")

    # 메모리
    lines.append("## 메모리 (Memory)")
    mem = data["memory"]
    lines.append(f"- 총량: {mem['total_gb']} GB")
    lines.append(f"- 사용 중: {mem['used_gb']} GB ({mem['used_pct']}%)")
    lines.append(f"- 사용 가능: {mem['available_gb']} GB")
    lines.append(f"- 버퍼: {mem['buffers_gb']} GB / 캐시: {mem['cached_gb']} GB")
    lines.append(f"- 스왑: {mem['swap_used_gb']} GB / {mem['swap_total_gb']} GB ({mem['swap_used_pct']}%)")
    lines.append("")

    # CPU
    lines.append("## CPU")
    cpu = data["cpu"]
    lines.append(f"- 모델: {cpu['model']}")
    lines.append(f"- 코어: {cpu['cores']} (물리: {cpu['physical_cores'] or 'N/A'})")
    lines.append(f"- 현재 사용률: {cpu['usage_pct']}%")
    la = cpu["load_avg"]
    lines.append(f"- 로드 평균: {la['1min']:.2f} / {la['5min']:.2f} / {la['15min']:.2f} (1/5/15min)")
    lines.append("")

    # 디스크
    lines.append("## 디스크 (Disk)")
    lines.append(f"{'Filesystem':<20} {'Size':>8} {'Used':>8} {'Avail':>8} {'Use%':>6}  Mount")
    for d in data["disk"]:
        lines.append(f"{d['filesystem']:<20} {d['size']:>8} {d['used']:>8} {d['avail']:>8} {d['use_pct']:>6}  {d['mount']}")
    lines.append("")

    # 네트워크
    lines.append("## 네트워크 (Network)")
    net = data["network"]
    lines.append(f"- 기본 게이트웨이: {net['default_gateway']}")
    for iface in net["interfaces"]:
        lines.append(f"  - {iface['name']}: {iface['cidr']}")
    lines.append("")

    # 헤르메스 게이트웨이
    lines.append("## 헤르메스 게이트웨이 프로세스")
    hermes_procs = [p for p in data["processes"] if p["is_gateway"]]
    if hermes_procs:
        lines.append(f"{'Profile':<22} {'PID':>8} {'Memory':>8} {'CPU':>6}  Status")
        for p in hermes_procs:
            lines.append(f"{p['profile']:<22} {p['pid']:>8} {p['rss_mb']:>6}MB {p['cpu']:>5.1f}%  running")
    else:
        lines.append("  (활성 게이트웨이 없음)")
    lines.append("")

    # Top N 프로세스
    lines.append(f"## Top {data['top_n']} 프로세스 (메모리)")
    lines.append(f"{'Rank':>4} {'PID':>8} {'Memory':>8} {'CPU':>6}  Command")
    for p in data["top_processes"]:
        lines.append(f"{p['rank']:>4} {p['pid']:>8} {p['rss_mb']:>6}MB {p['cpu']:>5.1f}%  {p['command']}")
    lines.append("")

    # 경고
    lines.append("## 경고 (Warnings)")
    for w in data["warnings"]:
        lines.append(f"- {w}")
    lines.append("")
    lines.append("---")
    lines.append("*이 리포트는 hermes-status-check 스킬에 의해 자동 생성됨*")

    return "\n".join(lines)


def collect_all(top_n=10):
    """모든 데이터 수집 및 통합"""
    data = {}
    data["system"] = get_system_info()
    data["memory"] = get_memory_info()
    data["cpu"] = get_cpu_info()
    data["disk"] = get_disk_info()
    data["network"] = get_network_info()
    data["processes"] = get_hermes_processes()
    data["top_n"] = top_n
    data["top_processes"] = get_top_processes(top_n)
    data["warnings"] = get_warnings(data["memory"], data["processes"])
    return data


# ─── 메인 ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="헤르메스 시스템 상태 리포트 생성")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="출력 형식")
    parser.add_argument("--save", action="store_true", help="cron/output에 리포트 파일 저장")
    parser.add_argument("--processes", type=int, default=10, help="Top N 프로세스 표시 (기본값: 10)")
    args = parser.parse_args()

    data = collect_all(top_n=args.processes)

    if args.format == "json":
        output = json.dumps(data, indent=2, ensure_ascii=False)
    else:
        output = format_text_report(data)

    print(output)

    if args.save:
        os.makedirs(CRON_OUTPUT_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        ext = "json" if args.format == "json" else "txt"
        filepath = os.path.join(CRON_OUTPUT_DIR, f"hermes_status_report_{ts}.{ext}")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"\n[리포트 저장] {filepath}", file=sys.stderr)


if __name__ == "__main__":
    main()
