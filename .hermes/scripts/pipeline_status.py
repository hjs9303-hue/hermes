#!/usr/bin/env python3
"""
pipeline_status.py — 투자 차트 파이프라인 상태 원클릭 확인

사용법:
    python3 pipeline_status.py              # 전체 파이프라인 상태 조회
    python3 pipeline_status.py --json       # JSON 출력
    python3 pipeline_status.py --ticker AAPL  # 특정 종목만
"""

import sys
import json
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

HERMES = Path("/home/fred9303/.hermes")
SCRIPTS = HERMES / "scripts"
LOGS = HERMES / "logs"
CHARTS = HERMES / "charts"

PIPELINES = [
    {
        "name": "Kobong 차트",
        "script": "kobong_chart_overlay.py",
        "log": "kobong_chart_overlay.log",
        "output_glob": "*.png",
    },
    {
        "name": "Uncle 차트",
        "script": "uncle_chart_trading_method.py",
        "log": "uncle_chart_trading_method.log",
        "output_glob": "*.png",
    },
    {
        "name": "Nam 차트",
        "script": "chabun_nam_trading_method.py",
        "log": "chabun_nam_trading_method.log",
        "output_glob": "*.png",
    },
    {
        "name": "멀티타임프레임",
        "script": "investment_multi_timeframe_charting.py",
        "log": "investment_multi_timeframe_charting.log",
        "output_glob": "*.png",
    },
    {
        "name": "차트 배치 파이프라인",
        "script": "nas_investment_chart_pipeline.py",
        "log": "chart_batch_log.txt",
        "output_glob": "*.json",
    },
    {
        "name": "모닝 브리핑",
        "script": "investment_morning_briefing.py",
        "log": "morning_briefing.log",
        "output_glob": "*.md",
    },
    {
        "name": "차트 비전 스캐너",
        "script": "chart_vision_scanner.py",
        "log": "chart_vision_scanner.log",
        "output_glob": "*.png",
    },
]


def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip(), r.returncode
    except Exception as e:
        return str(e), -1


def get_last_run(pipeline):
    """마지막 실행 시각 및 결과"""
    script = SCRIPTS / pipeline["script"]
    log = LOGS / pipeline["log"]

    # crontab에서 실행 주기 확인
    crontab_out, _ = _run(["crontab", "-l"], timeout=5)
    schedule = "직접 호출"
    for line in crontab_out.splitlines():
        if pipeline["script"] in line:
            schedule = line.strip()
            break

    # 로그 마지막 줄
    last_log = ""
    if log.exists():
        try:
            lines = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            last_log = lines[-1] if lines else ""
        except Exception:
            last_log = "(읽기 실패)"

    # 최근 출력 파일
    recent_files = []
    if CHARTS.exists():
        for f in sorted(CHARTS.glob(pipeline["output_glob"]), key=lambda p: p.stat().st_mtime, reverse=True)[:3]:
            recent_files.append({"name": f.name, "size_kb": f.stat().st_size // 1024, "mtime": datetime.fromtimestamp(f.stat().st_mtime).strftime("%m/%d %H:%M")})

    return {
        "script": str(script),
        "schedule": schedule,
        "last_log_excerpt": last_log[:200] if last_log else "(로그 없음)",
        "recent_outputs": recent_files,
    }


def check_all():
    결과 = []
    for p in PIPELINES:
        info = get_last_run(p)
        info["name"] = p["name"]
        info["status"] = "활성" if info["recent_outputs"] else "최근 출력 없음"
        결과.append(info)
    return 결과


def main():
    json_out = "--json" in sys.argv
    ticker = None
    for a in sys.argv:
        if a.startswith("--ticker="):
            ticker = a.split("=", 1)[1]

    results = check_all()

    if json_out:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return

    print(f"{'파이프라인':<20} {'상태':<12} {'최종 실행':<22} {'최근 출력'}")
    print("─" * 90)
    for r in results:
        recent = ", ".join(f"{f['name']}({f['size_kb']}KB, {f['mtime']})" for f in r["recent_outputs"][:2]) or "없음"
        print(f"{r['name']:<20} {r['status']:<12} {r['schedule'][:20]:<22} {recent}")


if __name__ == "__main__":
    main()