#!/usr/bin/env python3
"""
investment_knowledge_core.py — 채널 학습, Decision Trace 결과, Daily Learning Report

1. 채널별 신뢰도/학습 저장
2. Decision Trace → 실제 결과 연결
3. 매일 학습 리포트 생성
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

NEWS_DB = Path("/home/fred9303/.hermes/services/bot/data/news.json")
TRACE_DIR = Path(__file__).resolve().parent / "investment_decisions"
LESSONS_DIR = TRACE_DIR / "lessons"
CHANNEL_DIR = TRACE_DIR / "channel_learning"
OUTCOME_DIR = TRACE_DIR / "outcomes"
for d in (LESSONS_DIR, CHANNEL_DIR, OUTCOME_DIR):
    d.mkdir(parents=True, exist_ok=True)


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _channel_learning_path(channel_name: str) -> Path:
    safe = channel_name.replace("/", "_").replace(" ", "_")
    return CHANNEL_DIR / f"{safe}.json"


def record_channel_learning(channel_name: str, payload: dict) -> dict:
    path = _channel_learning_path(channel_name)
    data = _load_json(path, [])
    record = {
        "recorded_at": datetime.now().isoformat(),
        "date": datetime.now().strftime("%Y-%m-%d"),
        **payload,
    }
    data.append(record)
    _save_json(path, data)
    return record


def load_channel_learning(channel_name: str) -> list[dict]:
    return _load_json(_channel_learning_path(channel_name), [])


def channel_accuracy(channel_name: str) -> dict:
    records = load_channel_learning(channel_name)
    total = 0
    correct = 0
    categories = []
    returns = []
    for rec in records:
        outcome = rec.get("outcome")
        if outcome in {"correct", "incorrect"}:
            total += 1
            if outcome == "correct":
                correct += 1
            ret = rec.get("return_pct") or rec.get("return_pct_3d") or rec.get("return_pct_7d") or rec.get("return_pct_30d")
            if ret is not None:
                returns.append(float(ret))
        cat = rec.get("category")
        if cat:
            categories.append(cat)
    accuracy = round(correct / total * 100, 1) if total else 0
    return {
        "channel_name": channel_name,
        "total_evaluated": total,
        "accuracy": accuracy,
        "avg_return": round(sum(returns) / len(returns), 2) if returns else 0.0,
        "strengths": sorted({c for c in categories if c}),
        "weaknesses": [],
    }


def channel_summary() -> list[dict]:
    summaries = []
    for path in CHANNEL_DIR.glob("*.json"):
        records = _load_json(path, [])
        evaluated = [r for r in records if r.get("outcome") in {"correct", "incorrect"}]
        if not evaluated:
            continue
        correct = sum(1 for r in evaluated if r.get("outcome") == "correct")
        total = len(evaluated)
        returns = [float(r.get("return_pct") or 0) for r in evaluated]
        summaries.append({
            "channel_name": path.stem,
            "total_evaluated": total,
            "accuracy": round(correct / total * 100, 1) if total else 0,
            "avg_return": round(sum(returns) / total, 2) if returns else 0.0,
        })
    return summaries


def attach_outcome(trace_id: str, outcome: dict) -> bool:
    found = False
    for path in TRACE_DIR.glob("*.json"):
        if path.name == "news_events.json" or path.name.startswith("outcome"):
            continue
        records = _load_json(path, [])
        updated = False
        for rec in records:
            if rec.get("trace_id") == trace_id:
                rec["outcome"] = outcome
                updated = True
                found = True
                break
        if updated:
            _save_json(path, records)
            break
    return found


def check_outcomes(days: int = 3) -> dict:
    today = datetime.now().date()
    summary = {
        "date": today.isoformat(),
        "checked_days": days,
        "total": 0,
        "checked": 0,
        "updated": 0,
        "errors": [],
    }
    for path in TRACE_DIR.glob("*.json"):
        if path.name == "news_events.json" or path.name.startswith("outcome"):
            continue
        records = _load_json(path, [])
        if not records:
            continue
        updated = False
        for rec in records:
            trace_id = rec.get("trace_id") or rec.get("id")
            if not trace_id:
                continue
            summary["total"] += 1
            decision_date_str = rec.get("date") or rec.get("datetime", "").split(" ")[0]
            try:
                decision_date = datetime.fromisoformat(decision_date_str).date()
            except Exception:
                continue
            target_date = decision_date + timedelta(days=days)
            if today < target_date:
                continue
            if (rec.get("outcome") or {}).get(f"checked_{days}d"):
                continue
            entry_price = rec.get("market", {}).get("close") or rec.get("portfolio", {}).get("avg_price")
            if not entry_price:
                continue
            symbol = rec.get("symbol", "TQQQ")
            try:
                from analysis.technical.telegram_chart_handler import _fetch_ohlcv
                df = _fetch_ohlcv(symbol, timeframe="1d", days=days + 2)
                if df is None or df.empty:
                    summary["errors"].append(f"{trace_id}: price fetch failed")
                    continue
                current_price = float(df["close"].iloc[-1])
            except Exception as e:
                summary["errors"].append(f"{trace_id}: {e}")
                continue
            return_pct = (current_price - float(entry_price)) / float(entry_price) * 100
            outcome_section = rec.setdefault("outcome", {})
            outcome_section[f"checked_{days}d"] = True
            outcome_section[f"checked_at_{days}d"] = datetime.now().isoformat()
            outcome_section[f"price_at_{days}d"] = current_price
            outcome_section[f"return_pct_{days}d"] = round(return_pct, 2)
            outcome_section.setdefault("max_drawdown", 0.0)
            outcome_section.setdefault("outcome", "pending")
            updated = True
            summary["checked"] += 1
        if updated:
            _save_json(path, records)
            summary["updated"] += 1
    return summary


def accuracy_report() -> dict:
    total = 0
    correct = 0
    by_action = {}
    for path in TRACE_DIR.glob("*.json"):
        if path.name == "news_events.json" or path.name.startswith("outcome"):
            continue
        records = _load_json(path, [])
        for rec in records:
            outcome = rec.get("outcome", {})
            if not outcome.get("outcome") or outcome["outcome"] == "pending":
                continue
            total += 1
            action = rec.get("judgment") or rec.get("decision", {}).get("action", "UNKNOWN")
            is_correct = outcome.get("correct")
            if is_correct:
                correct += 1
            by_action.setdefault(action, {"total": 0, "correct": 0, "returns": []})
            by_action[action]["total"] += 1
            if is_correct:
                by_action[action]["correct"] += 1
            ret = outcome.get("return_pct_3d") or outcome.get("return_pct_7d") or outcome.get("return_pct_30d")
            if ret is not None:
                by_action[action]["returns"].append(float(ret))
    summary = {
        "total_evaluated": total,
        "correct": correct,
        "accuracy": round(correct / total * 100, 2) if total else 0,
        "by_action": {},
        "note": "초기에는 결과 수집만 하고 사람이 정확도를 평가합니다.",
    }
    for action, data in by_action.items():
        returns = data["returns"]
        avg_return = round(sum(returns) / len(returns), 2) if returns else 0.0
        summary["by_action"][action] = {
            "total": data["total"],
            "correct": data["correct"],
            "accuracy": round(data["correct"] / data["total"] * 100, 2) if data["total"] else 0,
            "avg_return": avg_return,
            "win_rate": round(data["correct"] / data["total"] * 100, 2) if data["total"] else 0,
        }
    return summary


def record_outcome(trace_id: str, symbol: str, judgment: str, return_pct: float, error_cause: str | None = None, improvement: str | None = None, category: str | None = None) -> dict:
    """판단 결과와 오차 원인, 개선 방안을 기록한다."""
    payload = {
        "trace_id": trace_id,
        "symbol": symbol,
        "judgment": judgment,
        "return_pct": round(return_pct, 2),
        "date": datetime.now().strftime("%Y-%m-%d"),
        "error_cause": error_cause or "",
        "improvement": improvement or "",
        "category": category or "general",
        "outcome": "pending",
    }
    if return_pct > 0:
        payload["outcome"] = "correct" if judgment in ("BUY", "HOLD", "관찰 유지", "매수 대응 가능") else "incorrect"
    elif return_pct < 0:
        payload["outcome"] = "incorrect" if judgment in ("BUY", "HOLD", "관찰 유지", "매수 대응 가능") else "correct"
    else:
        payload["outcome"] = "neutral"
    path = CHANNEL_DIR / f"{symbol.lower()}_outcomes.json"
    data = _load_json(path, [])
    updated = False
    for rec in data:
        if rec.get("trace_id") == trace_id:
            rec.update(payload)
            updated = True
            break
    if not updated:
        data.append(payload)
    _save_json(path, data)
    return payload


def error_analysis(symbol: str | None = None, days: int = 30) -> dict:
    """최근 판단 오차를 분석한다."""
    errors = []
    for path in TRACE_DIR.glob("*.json"):
        if path.name == "news_events.json" or path.name.startswith("outcome"):
            continue
        records = _load_json(path, [])
        for rec in records:
            if symbol and rec.get("symbol") != symbol:
                continue
            outcome = rec.get("outcome", {})
            if not outcome.get("outcome") or outcome["outcome"] == "pending":
                continue
            decision_date_str = rec.get("date") or rec.get("datetime", "").split(" ")[0]
            try:
                decision_date = datetime.fromisoformat(decision_date_str).date()
            except Exception:
                continue
            if (datetime.now().date() - decision_date).days > days:
                continue
            if outcome.get("outcome") == "incorrect":
                errors.append({
                    "trace_id": rec.get("trace_id"),
                    "symbol": rec.get("symbol"),
                    "judgment": rec.get("judgment") or rec.get("decision", {}).get("action", "UNKNOWN"),
                    "return_pct": outcome.get("return_pct_3d") or outcome.get("return_pct_7d") or outcome.get("return_pct_30d"),
                    "error_cause": rec.get("error_cause", ""),
                    "improvement": rec.get("improvement", ""),
                })
    return {
        "symbol": symbol or "ALL",
        "period_days": days,
        "error_count": len(errors),
        "errors": errors[:20],
        "top_causes": _top_causes(errors),
        "improvements": [e["improvement"] for e in errors if e.get("improvement")][:10],
    }


def _top_causes(errors: list[dict], n: int = 5) -> list[dict]:
    causes = {}
    for e in errors:
        cause = e.get("error_cause") or "원인 미확인"
        causes[cause] = causes.get(cause, 0) + 1
    return sorted(causes.items(), key=lambda x: x[1], reverse=True)[:n]


def daily_learning_report(date_str: str | None = None) -> dict:
    target = date_str or datetime.now().strftime("%Y-%m-%d")
    report = {
        "date": target,
        "decisions": [],
        "lessons": [],
        "channel_highlights": [],
        "improvements": [],
    }
    for path in TRACE_DIR.glob("*.json"):
        if path.name == "news_events.json" or path.name.startswith("outcome"):
            continue
        records = _load_json(path, [])
        for rec in records:
            if rec.get("date") == target:
                report["decisions"].append({
                    "trace_id": rec.get("trace_id"),
                    "symbol": rec.get("symbol"),
                    "judgment": rec.get("judgment"),
                    "reason": rec.get("reason"),
                    "outcome": rec.get("outcome", {}),
                })
    lessons_path = LESSONS_DIR / f"INV-LESSON-{target.replace('-', '')}-001.json"
    if lessons_path.exists():
        report["lessons"] = _load_json(lessons_path, {}).get("lessons", [])
    for channel_path in CHANNEL_DIR.glob("*.json"):
        records = _load_json(channel_path, [])
        today_records = [r for r in records if r.get("date") == target]
        if today_records:
            report["channel_highlights"].append({
                "channel": channel_path.stem,
                "records": len(today_records),
                "categories": list({r.get("category") for r in today_records}),
            })
    if not report["decisions"] and not report["lessons"]:
        report["improvements"].append("내일은 더 많은 데이터를 모으는 게 우선입니다.")
    return report


if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "check":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        print(json.dumps(check_outcomes(days), ensure_ascii=False, indent=2))
    elif cmd == "report":
        print(json.dumps(accuracy_report(), ensure_ascii=False, indent=2))
    elif cmd == "channel":
        name = sys.argv[2] if len(sys.argv) > 2 else ""
        if not name:
            print("usage: investment_knowledge_core.py channel <name>")
            raise SystemExit(1)
        print(json.dumps(channel_accuracy(name), ensure_ascii=False, indent=2))
    elif cmd == "learning_report":
        date_str = sys.argv[2] if len(sys.argv) > 2 else None
        print(json.dumps(daily_learning_report(date_str), ensure_ascii=False, indent=2))
    elif cmd == "error":
        symbol = sys.argv[2] if len(sys.argv) > 2 else None
        days = int(sys.argv[3]) if len(sys.argv) > 3 else 30
        print(json.dumps(error_analysis(symbol, days), ensure_ascii=False, indent=2))
    elif cmd == "outcome":
        trace_id = sys.argv[2]
        symbol = sys.argv[3]
        judgment = sys.argv[4]
        return_pct = float(sys.argv[5])
        error_cause = sys.argv[6] if len(sys.argv) > 6 else None
        improvement = sys.argv[7] if len(sys.argv) > 7 else None
        print(json.dumps(record_outcome(trace_id, symbol, judgment, return_pct, error_cause, improvement), ensure_ascii=False, indent=2))
    else:
        print("usage: investment_knowledge_core.py check [days] | report | channel <name> | learning_report [date] | error [symbol] [days] | outcome <trace_id> <symbol> <judgment> <return_pct> [error_cause] [improvement]")
