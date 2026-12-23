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

# 분할 과정에서 빠진 상수 import (261213-74): format.py 가 정의한다.
from scripts._delivery_parts.format import CHART_ARTIFACT_SUFFIXES, MINIMUM_REPORT_PAGES  # noqa: F401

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


def _pdf_page_count(path: Path) -> int | None:
    """Return the PDF page count, including PDFs with compressed object streams.

    WeasyPrint 67 compresses the page tree, so counting literal ``/Type /Page``
    tokens returns zero even for a valid multi-page PDF. Prefer a real PDF
    parser, then the standard ``pdfinfo`` utility, and retain the old token
    scan only as a last-resort fallback.
    """
    try:
        try:
            from pypdf import PdfReader
            return len(PdfReader(str(path), strict=False).pages)
        except Exception:
            try:
                from PyPDF2 import PdfReader
                return len(PdfReader(str(path), strict=False).pages)
            except Exception:
                pass

        import subprocess
        result = subprocess.run(
            ["pdfinfo", str(path)], capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            match = re.search(r"^Pages:\s*(\d+)\s*$", result.stdout, re.MULTILINE)
            if match:
                return int(match.group(1))

        payload = path.read_bytes()
    except OSError:
        return None
    return len(re.findall(rb"/Type\s*/Page\b", payload))


def _artifact_failure_class(errors: list[str]) -> str:
    if any(error.startswith("invalid:") or error.startswith("pdf_pages:") for error in errors):
        return "artifact_invalid"
    if any(error.startswith("stale:") for error in errors):
        return "artifact_stale"
    return "artifact_missing"


def chart_artifact_paths(ticker: str, charts_dir: Path | None = None) -> dict[str, Path]:
    """Return the four canonical delivery artifacts for one ticker."""
    root = charts_dir or CHARTS_DIR
    return {
        suffix: root / f"{ticker}_{suffix}"
        for suffix in CHART_ARTIFACT_SUFFIXES
    }


def validate_chart_artifacts(
    ticker: str,
    started_at: float | None = None,
    charts_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate the SSOT artifact set without trusting stale files.

    The renderer may emit optional monthly/detail charts, but a successful
    delivery requires exactly the four canonical paths returned here. PDF page
    count is deliberately reported as metadata rather than guessed from a
    renderer-specific implementation; the active renderer documents the
    contract as 10 base pages plus one news-detail page.
    """
    paths = chart_artifact_paths(ticker, charts_dir)
    errors: list[str] = []
    for label, path in paths.items():
        if not path.is_file():
            errors.append(f"missing:{label}")
            continue
        if path.stat().st_size <= 0:
            errors.append(f"empty:{label}")
        elif label.endswith(".png") and path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            errors.append(f"invalid:{label}")
        elif label.endswith(".pdf") and path.read_bytes()[:5] != b"%PDF-":
            errors.append(f"invalid:{label}")
        elif label.endswith(".pdf"):
            page_count = _pdf_page_count(path)
            if page_count is None or page_count < MINIMUM_REPORT_PAGES:
                errors.append(f"pdf_pages:{page_count or 0}<{MINIMUM_REPORT_PAGES}")
        if started_at is not None and path.stat().st_mtime < started_at - 30.0:
            errors.append(f"stale:{label}")
    return {
        "ok": not errors,
        "errors": errors,
        "paths": paths,
        "contract": {"png": 3, "pdf": 1, "pdf_pages": MINIMUM_REPORT_PAGES},
        "artifact_validation": "signature_and_freshness",
    }


def _artifacts_are_fresh(ticker: str, started_at: float) -> bool:
    """Compatibility predicate backed by the canonical artifact validator."""
    return bool(validate_chart_artifacts(ticker, started_at)["ok"])


def archive_chart_artifacts(ticker: str, charts_dir: Path | None = None, max_history: int = 5) -> int:
    """차트 재생성 이전에 기존 생성 차트들과 분석 리포트 PDF를 .history/ 폴더에 타임스탬프와 함께 보존한다."""
    root = charts_dir or CHARTS_DIR
    hist_dir = root / ".history"
    try:
        hist_dir.mkdir(exist_ok=True)
    except Exception:
        return 0
    from datetime import datetime as _dt
    stamp = _dt.now().strftime("%Y%m%d_%H%M%S")
    labels = ["monthly", "weekly", "weekly_detail", "daily", "daily_detail", "4h", "1h"]
    copied = 0
    for label in labels:
        src = root / f"{ticker}_{label}_chart.png"
        if src.exists() and src.is_file():
            dst = hist_dir / f"{ticker}_{label}_{stamp}.png"
            try:
                shutil.copy2(str(src), str(dst))
                copied += 1
            except Exception:
                pass
            try:
                old = sorted(hist_dir.glob(f"{ticker}_{label}_*.png"))
                for o in old[:-max_history]:
                    o.unlink()
            except Exception:
                pass

    # 10페이지 종합 분석 리포트 PDF도 아카이브 보존
    report_src = root / f"{ticker}_technical_analysis_report.pdf"
    if report_src.exists() and report_src.is_file():
        report_dst = hist_dir / f"{ticker}_report_{stamp}.pdf"
        try:
            shutil.copy2(str(report_src), str(report_dst))
            copied += 1
        except Exception:
            pass
        try:
            old_reports = sorted(hist_dir.glob(f"{ticker}_report_*.pdf"))
            for o in old_reports[:-max_history]:
                o.unlink()
        except Exception:
            pass

    # 투자 판단 정본 JSON도 아카이브 보존
    decision_src = root / f"{ticker}_investment_decision.json"
    if decision_src.exists() and decision_src.is_file():
        decision_dst = hist_dir / f"{ticker}_decision_{stamp}.json"
        try:
            shutil.copy2(str(decision_src), str(decision_dst))
            copied += 1
        except Exception:
            pass
        try:
            old_decisions = sorted(hist_dir.glob(f"{ticker}_decision_*.json"))
            for o in old_decisions[:-max_history]:
                o.unlink()
        except Exception:
            pass

    return copied


def get_chart_history_summary(ticker: str, charts_dir: Path | None = None) -> dict[str, Any]:
    """특정 종목의 보존된 과거 차트 스냅샷 목록 및 직전 분석 대비 변동 내역을 요약한다."""
    root = charts_dir or CHARTS_DIR
    hist_dir = root / ".history"
    if not hist_dir.exists() or not hist_dir.is_dir():
        return {"ok": True, "ticker": ticker, "count": 0, "snapshots": []}

    target_tickers = [ticker.upper()]
    if not ticker.endswith("-USD") and not ticker.endswith((".KS", ".KQ")):
        target_tickers.append(f"{ticker.upper()}-USD")

    groups: dict[str, dict[str, Any]] = {}
    for tk in target_tickers:
        for f in hist_dir.glob(f"{tk}_*.*"):
            m = re.match(rf"^{re.escape(tk)}_(.*?)_(\d{{8}}_\d{{6}})\.(png|pdf|json)$", f.name)
            if m:
                frame, stamp, ext = m.groups()
                item = {
                    "filename": f.name,
                    "path": str(f.resolve()),
                    "size": f.stat().st_size,
                    "ext": ext,
                }
                if ext == "json" and frame == "decision":
                    try:
                        item["data"] = json.loads(f.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                groups.setdefault(stamp, {})[frame] = item

    sorted_stamps = sorted(groups.keys(), reverse=True)
    snapshots = []
    for stamp in sorted_stamps:
        try:
            dt = datetime.strptime(stamp, "%Y%m%d_%H%M%S")
            label = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            label = stamp
        snapshots.append({
            "timestamp": stamp,
            "label": label,
            "artifacts": groups[stamp],
        })

    return {
        "ok": True,
        "ticker": ticker,
        "count": len(snapshots),
        "snapshots": snapshots,
    }


def format_chart_history_briefing(ticker: str, charts_dir: Path | None = None) -> str:
    """보존된 과거 차트 및 판단 이력을 바탕으로 이전 시점과의 변동 요약 브리핑을 생성한다."""
    summary = get_chart_history_summary(ticker, charts_dir=charts_dir)
    snapshots = summary.get("snapshots", [])
    if not snapshots:
        return f"📊 [{ticker}] 보존된 과거 차트 스냅샷이 없습니다. 차트를 새로 생성하면 이력이 보존됩니다."

    # 현재 시세 기준가 확인 (스냅샷 대비 등락률 계산용)
    current_price = None
    curr_dec_path = (charts_dir or CHARTS_DIR) / f"{ticker}_investment_decision.json"
    if curr_dec_path.exists() and curr_dec_path.is_file():
        try:
            curr_data = json.loads(curr_dec_path.read_text(encoding="utf-8"))
            current_price = curr_data.get("key_prices", {}).get("current")
        except Exception:
            pass

    lines = [f"📊 [{ticker}] 과거 차트 보관 이력 (총 {len(snapshots)}건)"]
    for i, s in enumerate(snapshots[:3], 1):
        label = s.get("label", s.get("timestamp"))
        artifacts = s.get("artifacts", {})
        dec_data = artifacts.get("decision", {}).get("data", {})
        state = dec_data.get("state")
        price = dec_data.get("key_prices", {}).get("current")
        price_str = f" | 당시 기준가: {price:,.2f}" if price is not None else ""
        return_str = ""
        if price and current_price and price > 0:
            rate = ((current_price - price) / price) * 100
            sign = "+" if rate >= 0 else ""
            return_str = f" (현재 대비 {sign}{rate:.2f}%)"
        state_str = f" | 판단: {state}" if state else ""
        has_pdf = " | 📄 10P 리포트 있음" if "report" in artifacts else ""
        lines.append(f"{i}. 🕒 {label}{state_str}{price_str}{return_str}{has_pdf}")

    lines.append("\n💡 대시보드 차트 탭에서 해당 시점을 선택하면 현재 차트와 나란히 대조해 볼 수 있습니다.")
    return "\n".join(lines)


def prune_stale_chart_artifacts(
    max_age_days: int = 7,
    charts_dir: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Prune chart artifact files older than max_age_days to protect disk space."""
    target_dir = charts_dir or CHARTS_DIR
    if not target_dir.exists() or not target_dir.is_dir():
        return {"scanned": 0, "pruned": 0, "freed_bytes": 0, "dry_run": dry_run}

    import time
    now = time.time()
    cutoff = now - (max_age_days * 86400)
    scanned = 0
    pruned = 0
    freed_bytes = 0

    for path in target_dir.glob("*"):
        if not path.is_file():
            continue
        # Only clean chart image and report types
        suffix = path.suffix.lower()
        if suffix not in {".png", ".pdf", ".html", ".json"}:
            continue
        scanned += 1
        try:
            stat = path.stat()
            if stat.st_mtime < cutoff:
                freed_bytes += stat.st_size
                pruned += 1
                if not dry_run:
                    path.unlink(missing_ok=True)
        except OSError:
            continue

    return {
        "scanned": scanned,
        "pruned": pruned,
        "freed_bytes": freed_bytes,
        "dry_run": dry_run,
        "cutoff_epoch": cutoff,
    }
