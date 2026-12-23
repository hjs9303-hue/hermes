#!/usr/bin/env python3
"""daily_chart_scan.py — 매일 아침 관심종목 차트 비전 스캐너 + 엔진 보강 리포트"""
import os
import sys
import asyncio
import logging
from pathlib import Path
from datetime import datetime, timezone, timedelta

sys.path.insert(0, "/home/fred9303/.hermes")

HERMES_ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
CHARTS_DIR = HERMES_ROOT / "cache" / "daily_charts"

_KST = timezone(timedelta(hours=9))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("daily_chart_scan")

WATCHLIST = ["NVDA", "SPY", "QQQ"]


class DailyScanIncomplete(RuntimeError):
    def __init__(self, report: str):
        super().__init__("일부 종목의 차트 분석이 완료되지 않았습니다.")
        self.report = report


async def generate_chart_image(ticker: str) -> Path:
    """Use only the artifact returned by this invocation, never a cache glob."""
    from scripts.chart_runner import generate_stock_chart
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    data = await asyncio.to_thread(generate_stock_chart, ticker, outdir=str(CHARTS_DIR))
    path = Path(data.get("image_path", "")) if isinstance(data, dict) else Path()
    if not isinstance(data, dict) or data.get("status") != "success" or not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("차트 생성 실패")
    return path


async def scan_with_vision(image_path: Path, symbol: str) -> str:
    from scripts.investment.chart_vision_scanner import analyze_chart_with_vision_and_engine
    return await analyze_chart_with_vision_and_engine(
        str(image_path), user_question="", symbol=symbol, workload_type="background",
        require_chart_contract=True,
    )


async def build_daily_report() -> str:
    from scripts.investment.chart_vision_scanner import ChartVisionError
    now = datetime.now(_KST).strftime("%Y-%m-%d %H:%M KST")
    lines = [f"📊 오늘의 차트 스캔 ({now})", ""]
    incomplete = False
    for ticker in WATCHLIST:
        lines.append(f"--- {ticker} ---")
        try:
            chart_path = await generate_chart_image(ticker)
            result = await scan_with_vision(chart_path, ticker)
            if not result or result.startswith("❌"):
                raise RuntimeError("비전 분석 결과 없음")
            lines.extend([f"📈 차트: {chart_path.name}", result])
        except Exception as exc:
            incomplete = True
            log.warning("차트 스캔 미완료 [%s]: %s", ticker, type(exc).__name__)
            lines.append("❌ 차트 스캔 미완료")
            if isinstance(exc, ChartVisionError) and exc.partial_text:
                lines.extend(["이미지 분석만 완료 (수치 엔진 보강 실패):", exc.partial_text])
            else:
                # Preserve the existing engine-only fallback, visibly partial.
                try:
                    from scripts.investment.chart_vision_scanner import _run_engine, _format_engine_result
                    data = await asyncio.to_thread(_run_engine, ticker)
                    if not isinstance(data, dict) or data.get("error"):
                        raise ValueError("invalid engine result")
                    summary = _format_engine_result(data)
                    if not summary:
                        raise ValueError("empty engine observations")
                    lines.extend(["수치 엔진만 제공 (이미지 분석 미완료):", summary])
                except Exception:
                    lines.append("수치 엔진 분석도 완료되지 않았습니다.")
        lines.append("")
    lines.append("이 보고서는 이미지 관찰과 별도 시세 분석을 구분합니다.")
    report = "\n".join(lines)
    if incomplete:
        raise DailyScanIncomplete(report)
    return report


def send_telegram(text: str) -> bool:
    try:
        from scripts.telegram_sender import send_message
        send_message(text)
        return True
    except Exception as e:
        log.error("Telegram 전송 실패: %s", e)
        return False


async def main():
    status = 0
    try:
        report = await build_daily_report()
    except DailyScanIncomplete as exc:
        report = exc.report
        status = 1
    print(report)
    if not await asyncio.to_thread(send_telegram, report):
        status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
