"""Comparison chart delivery shared by the Gateway and chart pattern flow."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable, Sequence

from scripts.chart_delivery import CHARTS_DIR
from scripts.chart_runner import generate_stock_chart

logger = logging.getLogger("chart_compare")


async def deliver_comparison_charts(
    send_photo_fn: Callable[..., Any],
    symbols: Sequence[str],
    send_message_fn: Callable[..., Any],
    reply_to: Any = None,
) -> dict[str, Any]:
    """Generate and deliver daily charts, returning an explicit summary."""
    clean_symbols = [str(symbol).strip().upper() for symbol in symbols if str(symbol).strip()]
    if not clean_symbols:
        await send_message_fn("비교할 종목이 지정되지 않았습니다.", reply_to=reply_to)
        return {"ok": False, "results": [], "stage": "input_error"}

    await send_message_fn(
        f"📊 [{', '.join(clean_symbols)}] 종목 비교 분석 중...", reply_to=reply_to
    )
    results: list[dict[str, str]] = []
    for symbol in clean_symbols:
        try:
            data = await asyncio.to_thread(generate_stock_chart, symbol, str(CHARTS_DIR))
            path_value = data.get("image_path") if isinstance(data, dict) else None
            image_path = Path(path_value) if path_value else Path()
            if (
                not isinstance(data, dict)
                or data.get("status") != "success"
                or not image_path.is_file()
                or image_path.stat().st_size == 0
            ):
                raise RuntimeError("일봉 차트 산출물이 없습니다.")
            await send_photo_fn(
                file_path=str(image_path),
                caption=f"📊 [비교] {symbol} - 일봉 차트",
                reply_to=reply_to,
            )
            results.append({"symbol": symbol, "status": "sent", "path": str(image_path)})
        except Exception as exc:
            logger.exception("Comparison failed for %s", symbol)
            results.append({"symbol": symbol, "status": "failed", "error": str(exc)})

    ok = bool(results) and all(item["status"] == "sent" for item in results)
    summary = "\n".join(
        f"{'✅' if item['status'] == 'sent' else '❌'} {item['symbol']}"
        + (f" ({item['error']})" if item["status"] == "failed" else "")
        for item in results
    )
    await send_message_fn(
        f"📈 *비교 차트 {'전송 완료' if ok else '부분 실패'}*\n\n{summary}",
        reply_to=reply_to,
    )
    return {"ok": ok, "results": results, "stage": "completed" if ok else "partial"}
