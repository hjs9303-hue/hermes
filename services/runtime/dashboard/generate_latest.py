#!/usr/bin/env python3
"""
Dashboard용 latest.json 생성기
Observatory snapshot에서 최신 데이터 추출
"""

import json
import glob
import os
from pathlib import Path
from datetime import datetime, timezone

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.state_projection import build_projection

SNAPSHOT_DIR = Path("/home/fred9303/.hermes/services/bot/observatory_snapshots")
OUTPUT_FILE = Path("/home/fred9303/.hermes/services/runtime/dashboard/data/latest.json")

def get_latest_snapshot():
    """가장 최근 스냅샷 반환"""
    if not SNAPSHOT_DIR.exists():
        return None
    files = sorted(glob.glob(str(SNAPSHOT_DIR / "snapshot_*.json")))
    if not files:
        return None
    
    latest_file = files[-1]
    with open(latest_file, 'r') as f:
        lines = [line.strip() for line in f if line.strip()]
    
    if not lines:
        return None
    
    # 마지막 유효한 JSON 라인 찾기
    for line in reversed(lines):
        try:
            snap = json.loads(line)
            if isinstance(snap, dict) and 'timestamp' in snap:
                return snap
        except json.JSONDecodeError:
            continue
    
    return None

def calculate_health_score(snap):
    """Health Score v2 - 4-state (HEALTHY/WARNING/CRITICAL/UNKNOWN), 3 categories, Confidence"""
    # Categories and weights (sum = 100)
    # Runtime: 40, Pipeline: 40, External: 20
    
    runtime_score = 0
    runtime_total = 40
    pipeline_score = 0
    pipeline_total = 40
    external_score = 0
    external_total = 20
    external_known = 0  # Known metrics count
    
    # 1. RUNTIME (40점) - Hermes 자체 생존성
    worker = snap.get('worker', {})
    
    # Worker active (20)
    if worker.get('status') == 'active':
        runtime_score += 20
    elif worker.get('pid') and worker.get('status') == 'inactive':
        runtime_score += 5  # systemd 관리 중
    elif worker.get('pid'):
        runtime_score += 2
    
    # Heartbeat freshness (10)
    hb = worker.get('last_heartbeat')
    if hb:
        try:
            hb_dt = datetime.fromisoformat(hb.replace('Z', '+00:00'))
            age = (datetime.now(timezone.utc) - hb_dt).total_seconds()
            if age < 60:
                runtime_score += 10
            elif age < 300:
                runtime_score += 5
        except Exception:
            pass
    
    # Memory/CPU (10)
    system = snap.get('system', {})
    mem_pct = 0
    if system.get('mem_total_mb') and system.get('mem_used_mb'):
        mem_pct = (system['mem_used_mb'] / system['mem_total_mb']) * 100
    if mem_pct < 80:
        runtime_score += 5
    swap_pct = 0
    if system.get('swap_total_mb') and system.get('swap_used_mb'):
        swap_pct = (system['swap_used_mb'] / system['swap_total_mb']) * 100
    if swap_pct < 60:
        runtime_score += 5
    
    # 2. PIPELINE (40점) - 실제 돈 되는 흐름
    queue = snap.get('queue', {})
    pending = queue.get('pending', 0)
    failed = queue.get('failed', 0)
    completed_1h = queue.get('completed_1h', 0)
    
    # Queue 정상 (15)
    if pending == 0 and failed == 0:
        pipeline_score += 15
    elif pending < 10 and failed == 0:
        pipeline_score += 10
    elif pending < 50:
        pipeline_score += 5
    
    # 처리량 정상 (10)
    if completed_1h > 0:
        pipeline_score += 10
    elif completed_1h == 0 and pending == 0:
        pipeline_score += 5  # idle is ok
    
    # Error rate (10)
    errors = snap.get('errors', {})
    queue_failed_1h = errors.get('queue_failed_1h', 0)
    parse_failed_1h = errors.get('parse_failed_1h', 0)
    if queue_failed_1h == 0 and parse_failed_1h == 0:
        pipeline_score += 10
    elif queue_failed_1h < 5 and parse_failed_1h < 5:
        pipeline_score += 5
    
    # 최근 성공 (5) - DB 연결 활성 시 healthy
    if snap.get('database', {}).get('connections', 0) > 0:
        pipeline_score += 5
    
    # 3. EXTERNAL (20점) - 외부 의존성
    # DB (10) - connections 존재하면 DB 응답 정상
    db = snap.get('database', {})
    db_known = False
    if db.get('connections', 0) > 0:
        external_score += 10
        db_known = True
        db_known = True
    if db_known:
        external_known += 10
    
    # LLM/API (10)
    api_score = 10
    queue_failed_1h = errors.get('queue_failed_1h', 0)
    parse_failed_1h = errors.get('parse_failed_1h', 0)
    raw_unprocessed = errors.get('raw_unprocessed', 0)
    
    if queue_failed_1h > 10 or parse_failed_1h > 10:
        api_score = 0
    elif queue_failed_1h > 0 or parse_failed_1h > 0:
        api_score = 5
    elif raw_unprocessed > 100:
        api_score = 7
    
    external_score += api_score
    external_known += 10  # Always measurable via errors
    
    # Totals
    runtime_total = 40
    pipeline_total = 40
    external_total = 20
    
    # Confidence calculation (exclude UNKNOWN)
    max_possible = runtime_total + pipeline_total + external_known
    earned = runtime_score + pipeline_score + external_score
    
    if max_possible > 0:
        confidence = int((max_possible / (runtime_total + pipeline_total + external_total)) * 100)
        score = int((earned / max_possible) * 100)
    else:
        confidence = 0
        score = 0
    
    # Status (4-state)
    if score >= 90:
        status = "HEALTHY"
    elif score >= 75:
        status = "HEALTHY"
    elif score >= 60:
        status = "WARNING"
    elif score >= 40:
        status = "CRITICAL"
    else:
        status = "CRITICAL"
    
    # External breakdown for display
    external_breakdown = {}
    external_breakdown['llm'] = {'score': api_score, 'total': 10, 'status': 'HEALTHY' if api_score == 10 else 'WARNING' if api_score > 0 else 'CRITICAL'}

    # Provider actual state reflection (P0-3 blind spot fix)
    provider_stats_path = "/home/fred9303/.hermes/logs/llm-proxy-stats.jsonl"
    provider_unavailable = False
    try:
        _plines = Path(provider_stats_path).read_text(errors='ignore').splitlines()
        if _plines:
            _last = json.loads(_plines[-1])
            _stats = _last.get('stats', {})
            for _prov in ('nvidia',):
                _s = _stats.get(_prov, {})
                if _s.get('keys_available', 1) == 0 and _s.get('total_errors', 0) > 0:
                    provider_unavailable = True
                    break
    except Exception:
        pass
    if provider_unavailable and api_score > 0:
        api_score = 0
    external_score = max(0, min(20, external_score + (0 if provider_unavailable else 0)))
    external_breakdown['llm'] = {'score': api_score, 'total': 10, 'status': 'HEALTHY' if api_score == 10 else 'WARNING' if api_score > 0 else 'CRITICAL'}
    external_breakdown['provider'] = {'score': 0 if provider_unavailable else 10, 'total': 10, 'status': 'CRITICAL' if provider_unavailable else 'HEALTHY'}

    if db_known:
        external_breakdown['database'] = {'score': external_score - api_score, 'total': 10, 'status': 'HEALTHY' if (external_score - api_score) >= 8 else 'WARNING'}
    else:
        external_breakdown['database'] = {'score': 0, 'total': 10, 'status': 'UNKNOWN', 'reason': 'collector credential missing'}

    unknowns = [k for k, v in external_breakdown.items() if v.get('status') == 'UNKNOWN']
    return {
        "score": score,
        "status": status,
        "confidence": confidence,
        "breakdown": {
            "runtime": {"score": runtime_score, "total": runtime_total},
            "pipeline": {"score": pipeline_score, "total": pipeline_total},
            "external": {"score": external_score, "total": 20, "details": external_breakdown}
        },
        "unknowns": unknowns,
    }

def calculate_diff(prev_snap, curr_snap):
    """두 스냅샷 간 차이 계산"""
    if not prev_snap or not curr_snap:
        return {}
    
    diff = {}
    
    # Memory diff
    prev_mem = prev_snap.get('worker', {}).get('memory_mb', 0)
    curr_mem = curr_snap.get('worker', {}).get('memory_mb', 0)
    if prev_mem and curr_mem:
        diff['memory_delta_mb'] = curr_mem - prev_mem
    
    # Queue pending diff
    prev_pending = prev_snap.get('queue', {}).get('pending', 0)
    curr_pending = curr_snap.get('queue', {}).get('pending', 0)
    diff['queue_pending_delta'] = curr_pending - prev_pending
    
    # System memory diff
    prev_sys_mem = prev_snap.get('system', {}).get('mem_used_mb', 0)
    curr_sys_mem = curr_snap.get('system', {}).get('mem_used_mb', 0)
    if prev_sys_mem and curr_sys_mem:
        diff['system_mem_delta_mb'] = curr_sys_mem - prev_sys_mem
    
    # Swap diff
    prev_swap = prev_snap.get('system', {}).get('swap_used_mb', 0)
    curr_swap = curr_snap.get('system', {}).get('swap_used_mb', 0)
    if prev_swap and curr_swap:
        diff['swap_delta_mb'] = curr_swap - prev_swap
    
    # Load avg
    curr_load = curr_snap.get('system', {}).get('load_avg', [])
    if curr_load:
        diff['load_avg'] = curr_load
    
    return diff

def write_symbol_catalog():
    import ast
    root = Path(__file__).resolve().parents[3]
    master = json.loads((root / "data/master_ticker_map.json").read_text())
    aliases = dict(master.get("alias_to_ticker", {}))
    tree = ast.parse((root / "scripts/chart_runner.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "KOREAN_ALIASES" for t in node.targets):
            aliases.update(ast.literal_eval(node.value))
    names = master.get("ticker_to_korean", {})
    english = master.get("ticker_to_english", {})
    rows = {}
    for alias, ticker in aliases.items():
        row = rows.setdefault(ticker, {"ticker": ticker, "name": names.get(ticker) or english.get(ticker) or alias, "aliases": []})
        row["aliases"].append(alias)
    target = OUTPUT_FILE.parent / "symbols.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(list(rows.values()), ensure_ascii=False))
    temp.replace(target)


def book_workflow_records(path):
    """Read the existing ledger without migrations, writes, or title matching."""
    import sqlite3
    from contextlib import closing
    records = {}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            for status, raw, updated in conn.execute(
                "SELECT status,payload,updated_at FROM book_jobs ORDER BY updated_at DESC"
            ):
                try:
                    payload = json.loads(raw)
                    stages = payload.get("stages") or {}
                    pipeline = stages.get("report_pipeline_finished") or {}
                    saved = (pipeline.get("result") or {}).get("saved") or {}
                    folder = saved.get("local_path")
                    if not folder:
                        continue
                    key = str(Path(folder).resolve())
                    if key not in records:
                        records[key] = {"status": status, "stages": stages, "updated_at": updated}
                except (ValueError, TypeError, AttributeError):
                    continue
        return records, True
    except (OSError, sqlite3.Error):
        return {}, False


def book_status_row(row, base, records):
    import hashlib
    folder = Path(row["folder"]).resolve()
    item = {"id": hashlib.sha256(str(folder).encode()).hexdigest(),
            "title": row["title"], "author": row["author"], "saved_at": row["saved_at"],
            "has_pdf": bool(row.get("pdf_path")), "writing_status": "UNKNOWN",
            "chapter_status": "UNKNOWN", "evidence_status": "UNKNOWN",
            "delivery_status": "UNKNOWN", "job_status": "UNKNOWN"}
    try:
        meta = folder / "메타.json"
        if folder == base or base not in folder.parents or meta.resolve().parent != folder:
            return item
        sections = json.loads(meta.read_text(encoding="utf-8")).get("report_sections") or {}
        scope = sections.get("release_scope")
        item["writing_status"] = {"full_textbook": "FULL", "partial_textbook": "PARTIAL", "overview": "OVERVIEW"}.get(scope, "UNKNOWN")
        for source, target in (("chapter_validation", "chapter_status"), ("claim_evidence_validation", "evidence_status")):
            passed = (sections.get(source) or {}).get("passed")
            item[target] = "PASS" if passed is True else "FAIL" if passed is False else "UNKNOWN"
        record = records.get(str(folder))
        if record:
            item["job_status"] = record["status"] if record["status"] in {"queued", "running", "completed", "failed", "cancelled", "awaiting_material", "web_queued", "web_running", "web_saved", "web_overview", "web_failed", "web_needs_source"} else "UNKNOWN"
            if str(record["status"]).startswith("web_"):
                item["delivery_status"] = "WEB_ONLY"
            item["job_observed_at"] = datetime.fromtimestamp(record["updated_at"], timezone.utc).isoformat()
            for name in ("delivery_verified", "partial_delivery_verified"):
                stage = record["stages"].get(name) or {}
                result = stage.get("result") or {}
                paths = result.get("paths") or {}
                pdf = paths.get("report_pdf_path")
                md = paths.get("report_md_path")
                # Recorded confirmation must refer to both files of this edition.
                if (stage.get("completed") is True and pdf and md
                    and Path(pdf).resolve().parent == folder
                    and Path(md).resolve() == folder / "리포트.md"
                    and Path(pdf).resolve() == Path(row.get("pdf_path") or "").resolve()
                    and isinstance(result.get("expected"), int) and result["expected"] >= 2
                    and result.get("delivered") == result["expected"]):
                    item["delivery_status"] = "VERIFIED_RECORD"
                    break
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return item


def write_overview_snapshot():
    """Publish only allowlisted, read-only operational fields; never config secrets."""
    root = Path(__file__).resolve().parents[3]
    result = {"observed_at": datetime.now(timezone.utc).isoformat(), "settings": [], "book": {"status": "UNKNOWN"}}
    jobs_path = root / "profiles/jiwoo_investing_bot/cron/jobs.json"
    try:
        jobs = json.loads(jobs_path.read_text()).get("jobs", [])
        for job in jobs:
            if job.get("name") in ("youtube_auto_processor", "investment_morning_briefing"):
                item = {key: job.get(key) for key in ("name", "enabled", "last_run_at", "last_status", "next_run_at", "schedule_display")}
                result["settings"].append(item)
                if job["name"] == "youtube_auto_processor": result["youtube_job"] = item
        result["settings_observed_at"] = datetime.fromtimestamp(jobs_path.stat().st_mtime, timezone.utc).isoformat()
    except (OSError, ValueError, TypeError):
        result["settings_error"] = "설정 기록을 읽을 수 없습니다."
    audit = root / "runtime/continuity/hermes_codex_bot/youtube_linkage_audit_20261027.json"
    try:
        data = json.loads(audit.read_text())
        result["youtube_audit"] = {
            "observed_at": datetime.fromtimestamp(audit.stat().st_mtime, timezone.utc).isoformat(),
            "checked": data["checked_success_receipts"],
            "linked": data["linked_concepts_and_objects_present"],
            "review_required": sum(len(v) for v in data["issues"].values()),
        }
    except (OSError, ValueError, KeyError, TypeError):
        result["youtube_audit"] = None
    receipts_dir = root / "governance/knowledge/YOUTUBE/bridge_status"
    if receipts_dir.is_dir():
        conn = None
        try:
            from libs.core.db_config import get_knowledge_db_config
            import psycopg2
            ids = []
            for receipt in receipts_dir.glob("*.json"):
                try:
                    if json.loads(receipt.read_text()).get("status") in {"ok", "SUCCESS"}:
                        ids.append(receipt.stem)
                except (OSError, ValueError):
                    continue
            conn = psycopg2.connect(**get_knowledge_db_config(), connect_timeout=5)
            conn.set_session(readonly=True)
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '5s'")
                cur.execute("SELECT count(*) FROM unnest(%s::text[]) AS r(video_id) LEFT JOIN youtube_assets y USING(video_id) WHERE y.video_id IS NULL OR y.concept_ids IS NULL OR y.concept_ids = '[]'::jsonb", (ids,))
                missing = cur.fetchone()[0]
            result["youtube_audit"] = {"observed_at": datetime.now(timezone.utc).isoformat(),
                "checked": len(ids), "linked": len(ids)-missing, "review_required": missing,
                "basis": "영상 concept_ids 연결 목록 기준 · 지식 자체의 부재와 구분"}
        except Exception:
            if result.get("youtube_audit"):
                result["youtube_audit"]["basis"] = "과거 감사 자료 · 현재 DB 대조 실패"
        finally:
            if conn is not None:
                conn.close()
    if (root / "nas_learnings/study/독서리포트").is_dir():
        try:
            from scripts.knowledge_base.book_report_service import library
            rows = library()
            from scripts.knowledge_base.book import jobs as book_jobs
            from scripts.knowledge_base.book_report_validator import LOCAL_BASE
            records, ledger_ok = book_workflow_records(book_jobs._PATH)
            result["book"] = {"status": "OBSERVED", "total": len(rows),
                              "ledger_available": ledger_ok,
                              "items": [book_status_row(row, LOCAL_BASE.resolve(), records) for row in rows]}
        except Exception:
            result["book"] = {"status": "UNKNOWN", "error": "독서 저장 기록 조회 실패"}
    target = OUTPUT_FILE.parent / "overview.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    temp.replace(target)


def main():
    write_symbol_catalog()
    write_overview_snapshot()
    latest = get_latest_snapshot()
    
    # 이전 스냅샷도 찾아서 diff 계산
    files = sorted(glob.glob(str(SNAPSHOT_DIR / "snapshot_*.json")))
    prev_snap = None
    if len(files) >= 2:
        with open(files[-2], 'r') as f:
            lines = [line.strip() for line in f if line.strip()]
        for line in reversed(lines):
            try:
                prev_snap = json.loads(line)
                if isinstance(prev_snap, dict) and 'timestamp' in prev_snap:
                    break
            except Exception:
                continue
    
    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_timestamp": latest.get('timestamp') if latest else None,
        "worker": latest.get('worker', {}) if latest else {},
        "queue": latest.get('queue', {}) if latest else {},
        "system": latest.get('system', {}) if latest else {},
        "database": latest.get('database', {}) if latest else {},
        "errors": latest.get('errors', {}) if latest else {},
        "health": calculate_health_score(latest) if latest else {"score": 0, "status": "UNKNOWN"},
        "diff": calculate_diff(prev_snap, latest) if prev_snap and latest else {}
    }
    # 작업자 상태는 개별 스냅샷이 아니라 이벤트 원장 projection을 정본으로 사용한다.
    projection = build_projection()
    output["worker_evidence"] = projection.get("worker", {})
    output["llm_evidence"] = projection.get("llm", {})
    output["evidence_projection"] = {
        "schema": projection.get("schema"),
        "generated_at": projection.get("generated_at"),
        "event_count": projection.get("event_count", 0),
        "rejected_event_count": projection.get("rejected_event_count", 0),
    }
    
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, 'w') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"Generated: {OUTPUT_FILE}")
    print(f"Health: {output['health']['score']} ({output['health']['status']})")

if __name__ == "__main__":
    main()
