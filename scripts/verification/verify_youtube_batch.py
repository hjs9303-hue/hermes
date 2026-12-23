#!/usr/bin/env python3
import os, sys, json, argparse
from pathlib import Path
from urllib.parse import urlparse

try:
    import psycopg2
except Exception:
    psycopg2 = None  # type: ignore

_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
if 'HERMES_HOME' not in os.environ:
    _candidate = Path(__file__).resolve()
    for parent in [_candidate.parent, _candidate.parent.parent, _candidate.parent.parent.parent]:
        if (parent / "hermes-agent").exists():
            _HERMES_HOME = parent
            break
_JOBS_DIR = _HERMES_HOME / "runtime" / "jobs"
_YOUTUBE_DIR = _HERMES_HOME / "governance" / "knowledge" / "YOUTUBE"


def load_job(job_id: str) -> dict:
    p = _JOBS_DIR / f"JOB-{job_id}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _postgres_connection_kwargs() -> dict:
    url = os.environ.get("YOUTUBE_POSTGRES_URL") or os.environ.get("DATABASE_URL")
    if url:
        parsed = urlparse(url)
        return {
            "host": parsed.hostname or "localhost",
            "port": parsed.port or 5435,
            "user": parsed.username or "",
            "password": parsed.password or "",
            "dbname": (parsed.path or "").lstrip("/") or "",
        }
    return {
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT", "5435")),
        "user": os.environ.get("DB_USER", ""),
        "password": os.environ.get("DB_PASSWORD", ""),
        "dbname": os.environ.get("DB_NAME", ""),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-id", required=True)
    ap.add_argument("--batch-items", required=True)
    args = ap.parse_args()

    job = load_job(args.job_id)
    batch_items_path = Path(args.batch_items)
    batch_items = json.loads(batch_items_path.read_text(encoding="utf-8")) if batch_items_path.exists() else {}
    source = job if job else batch_items

    def _item_id(item):
        raw = item.get("video_id") or item.get("value") or ""
        val = str(raw).strip()
        for pat in ["youtu.be/", "watch?v="]:
            if pat in val:
                return val.split(pat)[-1].split("&")[0].strip()
        return val

    def _item_status(item):
        return str(item.get("status", "")).strip()

    input_ids = {_item_id(it) for it in source.get("items", []) if it.get("value") or it.get("video_id")}
    completed_ids = {_item_id(it) for it in source.get("items", []) if _item_status(it) == "완료"}
    failed_ids = {_item_id(it) for it in source.get("items", []) if _item_status(it) == "실패" or _item_status(it).startswith("fetch_failed")}
    processing_ids = {_item_id(it) for it in source.get("items", []) if _item_status(it) == "처리중"}

    asset_ids = {p.stem for p in _YOUTUBE_DIR.glob("*.md") if p.is_file()}

    kwargs = _postgres_connection_kwargs()
    conn = None
    db_ids = set()
    if psycopg2 and kwargs.get("user") and kwargs.get("dbname"):
        try:
            conn = psycopg2.connect(connect_timeout=5, **kwargs)
            cur = conn.cursor()
            cur.execute("SELECT video_id FROM youtube_assets WHERE video_id = ANY(%s::text[])", (list(input_ids),))
            db_ids = {r[0] for r in cur.fetchall()}
            cur.close()
        except Exception:
            db_ids = set()
        finally:
            if conn:
                conn.close()

    issues = []
    completed_no_asset = sorted(completed_ids - asset_ids)
    completed_no_db = sorted(completed_ids - db_ids)
    asset_no_db = sorted(asset_ids - db_ids)
    db_no_completed = sorted(db_ids - completed_ids)
    processing_left = sorted(processing_ids)

    if completed_no_asset:
        issues.append(f"completed_no_asset={completed_no_asset}")
    if completed_no_db:
        issues.append(f"completed_no_db={completed_no_db}")
    if asset_no_db:
        issues.append(f"asset_no_db={asset_no_db}")
    if db_no_completed:
        issues.append(f"db_no_completed={db_no_completed}")
    if processing_left:
        issues.append(f"processing_left={processing_left}")

    result = {
        "job_id": args.job_id,
        "input_count": len(input_ids),
        "completed_count": len(completed_ids),
        "failed_count": len(failed_ids),
        "processing_count": len(processing_ids),
        "asset_count": len(asset_ids & input_ids),
        "db_count": len(db_ids),
        "issues": issues,
        "pass": len(issues) == 0,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["pass"] else 2)


if __name__ == "__main__":
    main()
