"""
chart_delivery.py — 헤르메스 전체 봇 공통 차트 산출물 생성·전송 통합 엔진.

산출물 정본은 PNG 3종(주봉·일봉·4시간봉)과 PDF 1종이다. 월봉/상세 차트는
보조 산출물이며 성공 판정에 포함하지 않는다.
"""
_ORIG_MODULE_FILE = '/home/fred9303/.hermes/scripts/chart_delivery.py'  # keep __file__ semantics of the original module
import os
import re
import sys
import json
import asyncio
import logging
import shutil
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any
from telebot import types

logger = logging.getLogger("chart_delivery")

# ── 모든 봇에서 즉시 import 가능하도록 경로 자동 등록 ──
_HERMES_ROOT = Path(_ORIG_MODULE_FILE).resolve().parent.parent  # ~/.hermes
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))
if str(_HERMES_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT / "scripts"))

from scripts.execution_ledger import (
    claim_job, complete_delivery, create_job, delivery_receipt_id, source_hash, transition,
    record_file_delivery,
)

# The chart engine is shared by every profile.  A profile-local HERMES_HOME
# must never redirect its executable or artifacts away from this repository.
HERMES_ROOT = _HERMES_ROOT
CHARTS_DIR = HERMES_ROOT / "charts"
CHARTS_DIR.mkdir(exist_ok=True, parents=True)

INLINE_CALLBACK_PREFIX = "chart_cb:"
CHART_VIEW_CALLBACK_PREFIX = "chart_view:"
CHART_MENU_CALLBACK_PREFIX = "chart_menu:"
CHART_FAVORITE_CALLBACK_PREFIX = "chart_favorite:"

# ── 2차 버튼 ──────────────────────────────────────────────
SECONDARY_BUTTONS = [
    ("🔬 심층분석", f"{INLINE_CALLBACK_PREFIX}deep"),
    ("📚 교재생성", f"{INLINE_CALLBACK_PREFIX}teach"),
    ("🔍 확장분석", f"{INLINE_CALLBACK_PREFIX}expand"),
    ("💰 모의매수", "invest:opportunities:buy_confirm:{ticker}"),
    ("📈 다른 종목", f"{INLINE_CALLBACK_PREFIX}pick"),
]

from .artifact import _artifact_failure_class, archive_chart_artifacts, validate_chart_artifacts
from .buttons import build_chart_result_buttons
from .format import _build_comparison_summary, build_chart_conclusion, build_report_display_name
from .search import get_resolved_symbol_and_name


async def run_report_engine(ticker: str, timeout: int = 300) -> tuple[bool, str]:
    """정본 엔진으로 주봉, 일봉, 4H 차트와 뉴스 상세 확장 PDF를 생성한다.

    Returns:
        (success, error_message): 성공 여부 + 실패 원인 (성공 시 빈 문자열)
    """
    engine_path = HERMES_ROOT / "scripts" / "investment" / "stock_technical_report_engine.py"
    proc = await asyncio.create_subprocess_exec(
        "/home/fred9303/.hermes/hermes-agent/.venv/bin/python3",
        str(engine_path),
        "--ticker", ticker,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        logger.warning("stock_technical_report_engine timeout for %s (%ds)", ticker, timeout)
        return False, f"타임아웃 ({timeout}초)"
    if proc.returncode != 0:
        err = stderr.decode()[:500] if stderr else "exit code non-zero"
        logger.warning("stock_technical_report_engine failed for %s: %s", ticker, err)
        return False, err
    return True, ""


def get_indicator_summary(ticker: str) -> str:
    """chart_runner + chart_formatter 기반 상세 지표 분석 텍스트를 추출한다.
    기술적 엔진(run_asset_analysis)이 사용 가능하면 고급 분석을 보강으로 추가한다."""
    try:
        from scripts.chart_runner import generate_stock_chart
        from scripts.chart_formatter import format_chart_analysis
        data = generate_stock_chart(ticker, outdir=str(CHARTS_DIR))
        if data.get("status") == "success":
            base = format_chart_analysis(data)
        else:
            base = ""

        # 엔진 고급 분석 보강 시도
        try:
            from analysis.technical.pipeline import run_asset_analysis
            from scripts.investment.chart_vision_scanner import _format_engine_result
            engine_data = run_asset_analysis(ticker, timeframe="1d", days=60)
            if engine_data and not engine_data.get("error"):
                engine_bullet = _format_engine_result(engine_data)
                if base:
                    return base + "\n\n--- 기술적 엔진 보강 분석 ---\n" + engine_bullet
                return engine_bullet
        except Exception as e:
            logger.warning("Engine enrichment failed for %s: %s", ticker, e)

        return base
    except Exception as e:
        logger.warning("Failed to generate indicator summary: %s", e)
    return ""


def _claim_chart_job(resolved_sym: str, source_context: str, request_id: str) -> tuple[dict, bool]:
    """Use the existing execution ledger as the single chart-run owner."""
    job = create_job(
        "chart_multitimeframe",
        f"chart:{resolved_sym}:{request_id}",
        owner="chart_delivery",
        request_id=request_id,
        source_hash=source_hash(f"{resolved_sym}:{source_context}"),
    )
    return claim_job(job["job_id"])


async def _report_unclaimed_chart_job(send_message_fn, name: str, resolved_sym: str, job: dict, reply_to) -> None:
    state = str(job.get("state", "UNKNOWN"))
    if job.get("delivery_pending"):
        message = f"⚠️ [{name} ({resolved_sym})] 전송이 진행 중이거나 결과 확인이 필요합니다. 중복 방지를 위해 자동 재전송하지 않습니다."
    elif state == "RUNNING":
        message = f"⏳ [{name} ({resolved_sym})] 같은 차트 요청이 이미 생성 중입니다. 완료 전송을 기다려주세요."
    elif state == "SUCCEEDED":
        message = f"✅ [{name} ({resolved_sym})] 이 요청은 이미 완료되었습니다. 새 분석은 새 요청으로 진행해주세요."
    elif state == "FAILED_FINAL":
        message = f"❌ [{name} ({resolved_sym})] 같은 차트 요청이 이미 실패했습니다. 다음 분에 다시 요청해주세요."
    else:
        message = f"⚠️ [{name} ({resolved_sym})] 차트 요청 상태를 확인할 수 없습니다: {state}"
    await send_message_fn(message, reply_to=reply_to)


async def deliver_chart_multi_timeframe(
    send_message_fn, send_photo_fn, send_document_fn, sym: str,
    reply_to: Optional[Any] = None, delivery_target: Optional[str] = None,
    request_id: Optional[str] = None,
    artifact_only: bool = False,
    max_age_seconds: Optional[float] = 1800.0,
) -> dict | None:
    """Serialize generation for Telegram delivery or local dashboard artifacts."""
    import fcntl
    if not request_id:
        raise ValueError("chart request requires a stable source event ID")
    # Different requests must not overwrite the same ticker artifacts while
    # another request is validating/uploading them. The OS releases on exit.
    with (CHARTS_DIR / ".delivery.lock").open("a") as lock:
        started = asyncio.get_running_loop().time()
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if asyncio.get_running_loop().time() - started > 300:
                    raise TimeoutError("chart artifacts are busy; recorded request requires review")
                await asyncio.sleep(0.2)
        try:
            if artifact_only:
                # Local retrieval must never create a Telegram delivery receipt.
                ticker, _ = get_resolved_symbol_and_name(sym)
                if not ticker:
                    return {"ok": False, "error": "invalid ticker"}
                freshness_cutoff = (
                    datetime.now().timestamp() - max_age_seconds
                    if (max_age_seconds is not None and max_age_seconds > 0)
                    else (datetime.now().timestamp() + 86400.0 if max_age_seconds == 0.0 else None)
                )
                existing = validate_chart_artifacts(ticker, freshness_cutoff)
                if existing["ok"]:
                    return {"ok": True, "cached": True, "ticker": ticker}
                archive_chart_artifacts(ticker)
                generated_at = datetime.now().timestamp()
                ok, error = await run_report_engine(ticker)
                check = validate_chart_artifacts(ticker, generated_at)
                return {"ok": bool(ok and check["ok"]), "ticker": ticker,
                        "error": error if not ok else "; ".join(check.get("errors", []))}
            await _deliver_chart_request(
                send_message_fn, send_photo_fn, send_document_fn, sym,
                reply_to=reply_to, delivery_target=delivery_target, request_id=request_id,
            )
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


async def _send_chart_file(job_id, delivery_target, sender, file_path, **kwargs):
    """Keep each file's attempt and receipt durable across worker interruption."""
    artifact = Path(file_path)
    identity = {"artifact_id": artifact.name,
                "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                "delivery_target": delivery_target}
    record_file_delivery(job_id, **identity)
    receipt = await sender(file_path, **kwargs)
    record_file_delivery(job_id, **identity, message_id=delivery_receipt_id(receipt))
    return receipt


async def _deliver_multi(
    send_message_fn,
    send_photo_fn,
    send_document_fn,
    tickers: list[tuple[str, str]],
    reply_to: Optional[Any] = None,
    delivery_target: Optional[str] = None,
    request_id: Optional[str] = None,
) -> None:
    """여러 종목에 대해 순차 리포트 생성 후 비교 분석을 덧붙인다."""
    all_failures = []
    comparison_texts = []

    for resolved_sym, name in tickers:
        # 각 종목 개별 리포트 생성
        job, claimed = _claim_chart_job(resolved_sym, "multi", request_id)
        if not claimed:
            await _report_unclaimed_chart_job(send_message_fn, name, resolved_sym, job, reply_to)
            all_failures.append(f"{name} ({resolved_sym}): 기존 요청 상태={job.get('state', 'UNKNOWN')}")
            continue

        confirm_msg = f"📊 [{name} ({resolved_sym})] 리포트 생성 중...\n(약 10~15초 소요)"
        await send_message_fn(confirm_msg, reply_to=reply_to)

        engine_started_at = datetime.now().timestamp()
        success, engine_error = await run_report_engine(resolved_sym)
        artifact_check = validate_chart_artifacts(resolved_sym, engine_started_at)
        if not success or not artifact_check["ok"]:
            missing = [e for e in artifact_check.get("errors", []) if e.startswith("missing:")]
            stale = [e for e in artifact_check.get("errors", []) if e.startswith("stale:")]
            empty = [e for e in artifact_check.get("errors", []) if e.startswith("empty:")]
            detail_parts = []
            if missing:
                detail_parts.append(f"누락:{', '.join(missing)}")
            if stale:
                detail_parts.append(f"오래됨:{', '.join(stale)}")
            if empty:
                detail_parts.append(f"빈파일:{', '.join(empty)}")
            detail = "; ".join(detail_parts) if detail_parts else artifact_check.get("errors", ["unknown"])[0]
            transition(
                job["job_id"],
                "FAILED_FINAL",
                failure_class="engine_failed" if not success else _artifact_failure_class(artifact_check.get("errors", [])),
            )
            all_failures.append(
                f"{name} ({resolved_sym}): 리포트 생성 실패 — {detail}"
                + (f" | {engine_error[:80]}" if engine_error else "")
            )
            continue

        artifact_check = validate_chart_artifacts(resolved_sym)
        if not artifact_check["ok"]:
            transition(job["job_id"], "FAILED_FINAL", failure_class="artifact_missing")
            all_failures.append(
                f"{name} ({resolved_sym}): 정본 산출물 검증 실패 ({', '.join(artifact_check['errors'])})"
            )
            continue

        transition(job["job_id"], "RUNNING", delivery_pending=True,
                   evidence_path=str(CHARTS_DIR / f"{resolved_sym}_technical_analysis_report.pdf"))
        await send_message_fn(build_chart_conclusion(resolved_sym, name), reply_to=reply_to)

        # 차트 파일 전송
        monthly_img = CHARTS_DIR / f"{resolved_sym}_monthly_chart.png"
        weekly_img = CHARTS_DIR / f"{resolved_sym}_weekly_chart.png"
        weekly_detail_img = CHARTS_DIR / f"{resolved_sym}_weekly_detail_chart.png"
        daily_img = CHARTS_DIR / f"{resolved_sym}_daily_chart.png"
        daily_detail_img = CHARTS_DIR / f"{resolved_sym}_daily_detail_chart.png"
        h4_img = CHARTS_DIR / f"{resolved_sym}_4h_chart.png"
        h1_img = CHARTS_DIR / f"{resolved_sym}_1h_chart.png"
        pdf_path = CHARTS_DIR / f"{resolved_sym}_technical_analysis_report.pdf"

        delivery_failures: list[str] = []
        delivery_receipts: list[str] = []
        chart_files = [(monthly_img, "월봉"), (weekly_img, "주봉"), (weekly_detail_img, "주봉 상세"),
                       (daily_img, "일봉"), (daily_detail_img, "일봉 상세"),
                       (h4_img, "4시간봉"), (h1_img, "1시간봉")]
        for image_path, label in chart_files:
            if image_path.exists():
                try:
                    receipt = await _send_chart_file(job["job_id"], delivery_target, send_photo_fn,
                        str(image_path),
                        caption=f"📊 {label} [{name} ({resolved_sym})]",
                        reply_to=reply_to,
                    )
                    delivery_receipts.append(delivery_receipt_id(receipt))
                except Exception as e:
                    logger.warning("Failed to send %s for %s: %s", label, name, e)
                    delivery_failures.append(f"{label}: {e}")

        try:
            report_file_name = build_report_display_name(resolved_sym, name)
            receipt = await _send_chart_file(job["job_id"], delivery_target, send_document_fn,
                str(pdf_path), file_name=report_file_name,
                caption=f"{name} 종합 기술분석 리포트", reply_to=reply_to,
            )
            delivery_receipts.append(delivery_receipt_id(receipt))
        except Exception as e:
            delivery_failures.append(f"PDF: {e}")

        if delivery_failures:
            transition(
                job["job_id"], "RETRYABLE", failure_class="delivery_partial",
                detail="; ".join(delivery_failures),
            )
            all_failures.extend(f"{name} {failure}" for failure in delivery_failures)
            continue

        if not delivery_target:
            transition(
                job["job_id"], "RETRYABLE", failure_class="delivery_receipt_missing_target",
                detail="delivery target was not supplied by the caller",
            )
            all_failures.append(f"{name} ({resolved_sym}): 전달 대상 검증 불가")
            continue

        complete_delivery(
            job["job_id"], evidence_path=str(pdf_path), delivery_target=delivery_target,
            receipt_ids=delivery_receipts, expected_count=len(chart_files) + 1,
            detail="multi_ticker_artifact_delivered",
        )
        comparison_texts.append(f"{name} ({resolved_sym}) 리포트 전송 완료")

        await send_message_fn("필요한 자료만 아래에서 선택하세요.", reply_to=reply_to,
                              buttons=build_chart_result_buttons(resolved_sym))

    # 비교 분석 요약
    summary = _build_comparison_summary(tickers)
    await send_message_fn(summary, reply_to=reply_to)

    # 실패 보고
    if all_failures:
        await send_message_fn(
            "⚠️ 일부 리포트 생성/전송에 실패했습니다.\n"
            + "\n".join(f"- {f}" for f in all_failures),
            reply_to=reply_to,
        )
    else:
        await send_message_fn(
            "✅ 모든 종목의 리포트 전송이 완료됐습니다.\n"
            "위 비교 분석 요약을 참고해 주세요.",
            reply_to=reply_to,
        )
