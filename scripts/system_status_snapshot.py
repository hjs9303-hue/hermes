#!/usr/bin/env python3
"""
system_status_snapshot.py - Fast 1-second system & bot health inspector for Hermes.
Provides clean Telegram Markdown format or JSON.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    from scripts.gateway_topology import (
        CANONICAL_GATEWAY_UNIT,
        MULTIPLEX_PROFILES,
        DIRECT_BOT_UNITS,
        ALL_BOT_PROFILES,
    )
except ModuleNotFoundError:
    from gateway_topology import (
        CANONICAL_GATEWAY_UNIT,
        MULTIPLEX_PROFILES,
        DIRECT_BOT_UNITS,
        ALL_BOT_PROFILES,
    )

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
NAS_PATH = Path("/mnt/nas_10tb")


def get_system_metrics() -> dict:
    load1, load5, _ = os.getloadavg()
    cpu_count = os.cpu_count() or 1
    cpu_pct = min(100.0, (load1 / cpu_count) * 100)

    # Memory
    mem_total_gb, mem_used_gb, mem_pct = 0, 0, 0
    try:
        with open("/proc/meminfo") as f:
            lines = f.readlines()
        mem_info = {}
        for line in lines:
            parts = line.split(":")
            if len(parts) == 2:
                mem_info[parts[0].strip()] = int(parts[1].split()[0])
        total_kb = mem_info.get("MemTotal", 0)
        avail_kb = mem_info.get("MemAvailable", 0)
        used_kb = total_kb - avail_kb
        mem_total_gb = round(total_kb / (1024 * 1024), 1)
        mem_used_gb = round(used_kb / (1024 * 1024), 1)
        mem_pct = round((used_kb / total_kb) * 100, 1) if total_kb else 0
    except Exception:
        pass

    # Disk /
    disk = shutil.disk_usage("/")
    disk_total_gb = round(disk.total / (1024**3), 1)
    disk_used_gb = round(disk.used / (1024**3), 1)
    disk_free_gb = round(disk.free / (1024**3), 1)
    disk_pct = round((disk.used / disk.total) * 100, 1)

    # NAS 10TB
    nas_mounted = False
    nas_free_tb = 0
    nas_used_pct = 0
    try:
        if NAS_PATH.exists() and os.path.ismount(NAS_PATH):
            nas_mounted = True
            nd = shutil.disk_usage(NAS_PATH)
            nas_free_tb = round(nd.free / (1024**4), 2)
            nas_used_pct = round((nd.used / nd.total) * 100, 1)
    except Exception:
        pass

    return {
        "cpu_pct": round(cpu_pct, 1),
        "load_1m": round(load1, 2),
        "mem_total_gb": mem_total_gb,
        "mem_used_gb": mem_used_gb,
        "mem_pct": mem_pct,
        "disk_total_gb": disk_total_gb,
        "disk_free_gb": disk_free_gb,
        "disk_pct": disk_pct,
        "nas_mounted": nas_mounted,
        "nas_free_tb": nas_free_tb,
        "nas_used_pct": nas_used_pct,
    }


def get_service_status() -> dict:
    uid = os.getuid()
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")

    # 운영 12봇 정본 기준 상태 진단 (공유 게이트웨이 7개 프로필 + 독립 브리지 5개)
    active_bots = []
    inactive_bots = []

    # 1. 공유 게이트웨이 서비스 확인 -> 정상 가동 시 MULTIPLEX_PROFILES(7개) 활성 처리
    try:
        res = subprocess.run(["systemctl", "--user", "is-active", CANONICAL_GATEWAY_UNIT], capture_output=True, text=True, env=env, timeout=60)
        if res.stdout.strip() == "active":
            active_bots.extend(MULTIPLEX_PROFILES)
        else:
            inactive_bots.extend(MULTIPLEX_PROFILES)
    except Exception:
        inactive_bots.extend(MULTIPLEX_PROFILES)

    # 2. 독립 브리지 서비스(5개) 확인
    for prof, unit in DIRECT_BOT_UNITS.items():
        try:
            res = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True, env=env, timeout=60)
            if res.stdout.strip() == "active":
                active_bots.append(prof)
            else:
                inactive_bots.append(prof)
        except Exception:
            inactive_bots.append(prof)

    total_bots_count = len(ALL_BOT_PROFILES)

    # Failed units
    failed_units = []
    try:
        res = subprocess.run(["systemctl", "--user", "list-units", "--failed", "--no-legend"],
                             capture_output=True, text=True, env=env, timeout=60)
        for line in res.stdout.splitlines():
            line = line.strip()
            if line:
                parts = line.split()
                name = parts[1] if parts[0] == "●" else parts[0]
                failed_units.append(name)
    except Exception:
        pass

    # Proxy health
    proxy_ok = False
    nvidia_healthy = 0
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=2) as r:
            if r.status == 200:
                data = json.loads(r.read())
                proxy_ok = data.get("nvidia", {}).get("healthy", False)
                nvidia_healthy = data.get("nvidia", {}).get("keys", 0)
    except Exception:
        pass

    return {
        "active_bots_count": len(active_bots),
        "total_bots_count": total_bots_count,
        "active_bots": active_bots,
        "inactive_bots": inactive_bots,
        "failed_units": failed_units,
        "proxy_ok": proxy_ok,
        "nvidia_keys": nvidia_healthy,
    }


def format_markdown_report() -> str:
    sys_m = get_system_metrics()
    svc_s = get_service_status()

    now_str = time.strftime("%Y-%m-%d %H:%M")
    
    # Emojis & health state
    overall_ok = (len(svc_s["failed_units"]) == 0) and (sys_m["nas_mounted"]) and svc_s["proxy_ok"]
    header_icon = "🟢" if overall_ok else "⚠️"

    nas_status = f"✅ 마운트 정상 (여유 {sys_m['nas_free_tb']} TB)" if sys_m["nas_mounted"] else "❌ 마운트 끊김!"
    proxy_status = f"✅ 정상 ({svc_s['nvidia_keys']}개 키)" if svc_s["proxy_ok"] else "❌ 응답 없음"

    failed_txt = "0건 (클린)" if not svc_s["failed_units"] else f"🚨 {len(svc_s['failed_units'])}건 ({', '.join(svc_s['failed_units'])})"

    lines = [
        f"{header_icon} <b>[Hermes 통합 시스템 상태]</b> ({now_str})",
        "",
        "💻 <b>서버 자원:</b>",
        f"• CPU 부하: {sys_m['cpu_pct']}% (1m: {sys_m['load_1m']})",
        f"• 메모리: {sys_m['mem_used_gb']}G / {sys_m['mem_total_gb']}G ({sys_m['mem_pct']}%)",
        f"• 로컬 SSD (/): {sys_m['disk_pct']}% (여유 {sys_m['disk_free_gb']} GB)",
        f"• NAS 10TB: {nas_status}",
        "",
        "🤖 <b>봇 및 서비스:</b>",
        f"• 텔레그램 봇: {svc_s['active_bots_count']}/{svc_s['total_bots_count']}대 가동 중",
        f"• LLM 프록시: {proxy_status}",
        f"• 실패 서비스: {failed_txt}",
    ]

    return "\n".join(lines)


if __name__ == "__main__":
    if "--json" in sys.argv:
        out = {
            "system": get_system_metrics(),
            "services": get_service_status(),
            "timestamp": time.time()
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(format_markdown_report())
