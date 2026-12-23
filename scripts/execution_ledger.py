#!/usr/bin/env python3
"""Durable, idempotent job state ledger for background execution."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid
import fcntl
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[1])).expanduser().resolve()
DEFAULT_PATH = ROOT / "runtime" / "execution" / "jobs.jsonl"
STATES = {"RECEIVED", "RUNNING", "SUCCEEDED", "RETRYABLE", "FAILED_FINAL", "CANCELLED"}
ALLOWED = {
    "RECEIVED": {"RUNNING", "CANCELLED"},
    "RUNNING": {"SUCCEEDED", "RETRYABLE", "FAILED_FINAL", "CANCELLED"},
    "RETRYABLE": {"RUNNING", "SUCCEEDED", "FAILED_FINAL", "CANCELLED"},
    "SUCCEEDED": set(), "FAILED_FINAL": set(), "CANCELLED": set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
        except json.JSONDecodeError:
            continue
    return rows


def _append(row: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _append_unique(row: dict[str, Any], path: Path, key: str) -> dict[str, Any]:
    """Atomically enforce idempotency across concurrent workers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            stream.seek(0)
            for line in stream:
                try:
                    existing = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if existing.get("idempotency_key") == key:
                    _sync_registration(stream, path)
                    return existing
            stream.seek(0, os.SEEK_END)
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            _sync_registration(stream, path)
            return row
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _sync_registration(stream, path: Path) -> None:
    """Retries must not acknowledge a row whose earlier fsync failed."""
    stream.flush()
    os.fsync(stream.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def create_job(kind: str, idempotency_key: str, *, owner: str, source_hash: str | None = None,
               request_id: str | None = None, request_payload: dict | None = None,
               deadline: str | None = None, path: Path = DEFAULT_PATH) -> dict[str, Any]:
    if not kind or not idempotency_key or not owner:
        raise ValueError("kind, idempotency_key and owner are required")
    job = {
        "schema": "hermes.execution-job.v1", "job_id": str(uuid.uuid4()),
        "kind": kind, "idempotency_key": idempotency_key, "owner": owner,
        "source_hash": source_hash, "deadline": deadline, "attempt": 0,
        "state": "RECEIVED", "occurred_at": _now(),
    }
    if request_id is not None:
        job["request_id"] = request_id
    if request_payload is not None:
        job["request_payload"] = request_payload
    return _append_unique(job, path, idempotency_key)


def telegram_request_id(bot_id, chat_id, event_id) -> str:
    if not all(str(value or "").strip() for value in (bot_id, chat_id, event_id)):
        raise ValueError("stable bot, chat and event identifiers are required")
    return source_hash(json.dumps([str(bot_id), str(chat_id), str(event_id)], separators=(",", ":")))


def preserve_chart_update(update: dict, bot_id, *, path: Path = DEFAULT_PATH):
    """Persist explicit chart command/callback BEFORE the poller advances offset.

    Not a general inbox. Plain-text picker follow-ups remain outside this gate.
    """
    callback = update.get("callback_query") or {}
    message = callback.get("message") or update.get("message") or {}
    text = message.get("text", "")
    command = text.split(maxsplit=1)[0].split("@")[0] if text else ""
    if not (str(callback.get("data", "")).startswith("chart:") or
            (not callback and command in {"/chart", "/차트"})):
        return None
    event_id = "callback:" + str(callback["id"]) if callback else "message:" + str(message["message_id"])
    request_id = telegram_request_id(bot_id, message["chat"]["id"], event_id)
    payload = {"update_id": update.get("update_id"), "chat_id": message["chat"]["id"],
               "event_id": event_id, "text": callback.get("data") or text,
               "user_id": (callback.get("from") or message.get("from") or {}).get("id")}
    return create_job("telegram_chart_request", "request:" + request_id,
                      owner="telegram_ingress", request_id=request_id,
                      request_payload=payload, path=path)


def latest_job(idempotency_key: str, *, path: Path = DEFAULT_PATH) -> dict[str, Any] | None:
    """Return the latest state for a logical job, if it has been registered."""
    rows = [r for r in _read(path) if r.get("idempotency_key") == idempotency_key]
    return rows[-1] if rows else None


def latest_jobs(*, path: Path = DEFAULT_PATH, include_integrity: bool = False):
    """Load logical jobs once, optionally retaining malformed-row evidence.

    Existing callers keep the historical dictionary result so a damaged legacy
    row cannot stop active work. Health projections may request the bounded
    metadata and must surface it rather than silently treating the file as
    complete.
    """
    latest: dict[str, dict[str, Any]] = {}
    invalid_rows: list[dict[str, Any]] = []
    invalid_row_count = 0
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("not_an_object")
                except (json.JSONDecodeError, ValueError) as exc:
                    invalid_row_count += 1
                    if len(invalid_rows) < 20:
                        invalid_rows.append({"line": line_number, "error": type(exc).__name__})
                    continue
                key = row.get("idempotency_key")
                if key:
                    latest[key] = row
    if include_integrity:
        return latest, {"invalid_row_count": invalid_row_count, "invalid_rows": invalid_rows}
    return latest


def claim_job(job_id: str, *, path: Path = DEFAULT_PATH) -> tuple[dict[str, Any], bool]:
    """Atomically move a retryable job to RUNNING.

    The ledger is append-only, so a read followed by ``transition`` lets two
    request handlers both observe RECEIVED and run the same work.  Claiming
    under the existing file lock keeps one execution owner without another
    state store.  The returned row is always the latest state; ``claimed`` is
    true only for the caller that appended RUNNING.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    result: tuple[dict[str, Any], bool] | None = None
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            stream.seek(0)
            current = None
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("job_id") == job_id:
                    current = row
            if current is None:
                raise KeyError(job_id)
            if current.get("delivery_pending"):
                return current, False
            if current.get("state") == "RUNNING":
                # A worker can die after claiming a job and before writing a
                # terminal transition.  Without lease expiry the logical job
                # remains locked forever and queue consumers hot-loop on it.
                occurred_at = current.get("occurred_at")
                try:
                    started = datetime.fromisoformat(str(occurred_at))
                    if started.tzinfo is None:
                        started = started.replace(tzinfo=timezone.utc)
                    lease_seconds = int(os.getenv("HERMES_EXECUTION_LEASE_SECONDS", "1800"))
                    expired = datetime.now(timezone.utc) - started > timedelta(seconds=lease_seconds)
                except (TypeError, ValueError):
                    expired = True
                if expired:
                    attempt_count = int(current.get("attempt", 0))
                    max_lease_attempts = int(os.getenv("HERMES_MAX_LEASE_ATTEMPTS", "10"))
                    if attempt_count >= max_lease_attempts:
                        released = dict(current)
                        released.update({
                            "state": "FAILED_FINAL",
                            "occurred_at": _now(),
                            "failure_class": "stale_execution_lease_exhausted",
                            "detail": f"running lease expired {attempt_count} times; max attempts reached",
                        })
                        result = (released, False)
                    else:
                        released = dict(current)
                        released.update({
                            "state": "RETRYABLE",
                            "occurred_at": _now(),
                            "failure_class": "stale_execution_lease",
                            "detail": "running lease expired; reclaimed safely",
                        })
                    stream.seek(0, os.SEEK_END)
                    stream.write(json.dumps(released, ensure_ascii=False, sort_keys=True) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                    current = released
                else:
                    result = (current, False)
            if result is None and current.get("state") not in {"RECEIVED", "RETRYABLE"}:
                result = (current, False)
            if result is None:
                claimed = dict(current)
                claimed.update({
                    "state": "RUNNING",
                    "attempt": int(current.get("attempt", 0)) + 1,
                    "occurred_at": _now(),
                    "pid": os.getpid(),
                })
                stream.seek(0, os.SEEK_END)
                stream.write(json.dumps(claimed, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                result = (claimed, True)
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    assert result is not None
    return result


def retry_terminal_job(job_id: str, *, path: Path = DEFAULT_PATH) -> tuple[dict[str, Any], bool]:
    """Create one auditable replacement for a terminal job.

    Terminal rows remain immutable.  A new user request may nevertheless be
    legitimate after a provider outage, a deploy, or an artifact cleanup.  A
    replacement is therefore linked with ``retry_of`` instead of mutating the
    historical ``FAILED_FINAL``/``SUCCEEDED`` row.  The file lock also makes
    simultaneous Telegram requests converge on the same replacement job.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    result: tuple[dict[str, Any], bool] | None = None
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            stream.seek(0)
            rows: list[dict[str, Any]] = []
            current = None
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                rows.append(row)
                if row.get("job_id") == job_id:
                    current = row
            if current is None:
                raise KeyError(job_id)
            if current.get("delivery_pending"):
                return current, False
            if current.get("state") not in {"FAILED_FINAL", "SUCCEEDED", "CANCELLED"}:
                result = (current, False)

            # If a replacement is already active, callers must join it rather
            # than start a second generation for the same source.
            if result is None:
                replacements = [r for r in rows if r.get("retry_of") == job_id]
                if replacements:
                    latest = replacements[-1]
                    if latest.get("state") in {"RECEIVED", "RUNNING", "RETRYABLE"}:
                        result = (latest, False)
                    retry_number = max(int(r.get("retry_number", 0)) for r in replacements) + 1
                else:
                    retry_number = 1

            if result is None:
                replacement = dict(current)
                replacement.update({
                    "job_id": str(uuid.uuid4()),
                    "idempotency_key": f"{current['idempotency_key']}:retry:{retry_number}",
                    "state": "RECEIVED", "attempt": 0, "occurred_at": _now(),
                    "retry_of": job_id, "retry_number": retry_number,
                })
                for field in ("evidence_path", "failure_class", "detail", "delivery_receipt"):
                    replacement.pop(field, None)
                stream.seek(0, os.SEEK_END)
                stream.write(json.dumps(replacement, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                result = (replacement, True)
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    assert result is not None
    return result


def transition(job_id: str, state: str, *, evidence_path: str | None = None,
               failure_class: str | None = None, detail: str | None = None,
               delivery_receipt: dict[str, Any] | None = None,
               delivery_pending: bool = False,
               delivery_event: dict[str, Any] | None = None,
               path: Path = DEFAULT_PATH) -> dict[str, Any]:
    if state not in STATES:
        raise ValueError(f"unknown state: {state}")
    if state == "SUCCEEDED" and not evidence_path:
        raise ValueError("SUCCEEDED requires evidence_path")
    if delivery_receipt is not None and state != "SUCCEEDED":
        raise ValueError("delivery_receipt is only valid for SUCCEEDED")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            stream.seek(0)
            current = None
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("job_id") == job_id:
                    current = row
            if current is None:
                raise KeyError(job_id)
            old = current["state"]
            if current.get("delivery_pending") and state == "RUNNING" and delivery_event is None:
                raise ValueError("delivery outcome requires review before re-execution")
            if current.get("delivery_pending") and state == "SUCCEEDED" and not delivery_receipt:
                raise ValueError("delivery success requires provider receipt")
            if delivery_pending and (old != "RUNNING" or state != "RUNNING"):
                raise ValueError("delivery can only begin on a claimed running job")
            if state != old and state not in ALLOWED.get(old, set()):
                raise ValueError(f"invalid transition {old}->{state}")
            row = dict(current)
            if delivery_event is not None:
                if old != "RUNNING" or state != "RUNNING" or not current.get("delivery_pending"):
                    raise ValueError("file delivery requires a pending running job")
                event = dict(delivery_event)
                key = event["artifact_id"]
                files = dict(current.get("delivery_files", {}))
                previous = files.get(key)
                if event["status"] == "pending":
                    if previous is not None:
                        raise ValueError("file delivery already attempted; review required")
                elif event["status"] == "accepted":
                    if not previous or previous["status"] != "pending":
                        raise ValueError("receipt requires a pending file attempt")
                    if any(event[k] != previous[k] for k in ("artifact_id", "sha256", "target_hash")):
                        raise ValueError("file receipt does not match attempt")
                else:
                    raise ValueError("invalid file delivery status")
                files[key] = event
                row["delivery_files"] = files
            if state == "SUCCEEDED" and current.get("delivery_files"):
                files = list(current["delivery_files"].values())
                if (not delivery_receipt or any(f["status"] != "accepted" for f in files)
                    or len(files) != delivery_receipt["expected_count"]
                    or sorted(f["message_id"] for f in files) != sorted(delivery_receipt["external_ids"])
                    or any(f["target_hash"] != delivery_receipt["target_hash"] for f in files)):
                    raise ValueError("completion does not match durable file receipts")
            row.update({"state": state, "occurred_at": _now()})
            if delivery_pending:
                row["delivery_pending"] = True
            if state == "SUCCEEDED" and delivery_receipt:
                row["delivery_pending"] = False
            if state == "RUNNING" and not delivery_pending and delivery_event is None:
                row["attempt"] = int(row.get("attempt", 0)) + 1
            if evidence_path is not None:
                row["evidence_path"] = evidence_path
            if failure_class is not None:
                row["failure_class"] = failure_class
            if detail is not None:
                row["detail"] = detail[:500]
            if delivery_receipt is not None:
                row["delivery_receipt"] = delivery_receipt
            stream.seek(0, os.SEEK_END)
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            result = row
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    return result



def record_file_delivery(job_id: str, *, artifact_id: str, sha256: str,
                         delivery_target: str, message_id: str | None = None,
                         path: Path = DEFAULT_PATH) -> dict[str, Any]:
    """Persist before sending and immediately after acceptance; pending is unknown.

    A pending attempt cannot be sent again automatically, including after restart.
    """
    if not artifact_id or not sha256 or not delivery_target:
        raise ValueError("artifact identity, content hash and target are required")
    if message_id is not None and not str(message_id).strip():
        raise ValueError("provider message id is required")
    event = {"artifact_id": artifact_id, "sha256": sha256,
             "target_hash": source_hash(delivery_target),
             "status": "accepted" if message_id is not None else "pending",
             "recorded_at": _now()}
    if message_id is not None:
        event["message_id"] = str(message_id)
    return transition(job_id, "RUNNING", delivery_event=event, path=path)


def delivery_receipt_id(receipt: Any) -> str:
    """Return a provider receipt id, rejecting optimistic/no-op send results."""
    if receipt is None:
        raise ValueError("delivery callback returned no receipt")
    if isinstance(receipt, dict):
        if receipt.get("success") is False or receipt.get("ok") is False:
            raise ValueError(str(receipt.get("error") or "delivery callback reported failure"))
        receipt_id = receipt.get("message_id") or receipt.get("id")
    else:
        if getattr(receipt, "success", True) is False:
            raise ValueError(str(getattr(receipt, "error", None) or "delivery callback reported failure"))
        receipt_id = getattr(receipt, "message_id", None) or getattr(receipt, "id", None)
    if receipt_id is None or not str(receipt_id).strip():
        raise ValueError("delivery receipt has no provider message id")
    return str(receipt_id)


def complete_delivery(job_id: str, *, evidence_path: str, delivery_target: str,
                      receipt_ids: list[str], expected_count: int,
                      detail: str | None = None,
                      path: Path = DEFAULT_PATH) -> dict[str, Any]:
    """Promote a job only after every expected delivery has a provider receipt.

    The destination is hashed to keep chat/user identifiers out of the ledger
    while retaining a stable reconciliation key.
    """
    target = str(delivery_target or "").strip()
    ids = [str(value).strip() for value in receipt_ids if str(value).strip()]
    if not target:
        raise ValueError("delivery_target is required")
    if expected_count <= 0:
        raise ValueError("expected_count must be positive")
    if len(ids) != expected_count:
        raise ValueError(f"incomplete delivery receipts: {len(ids)}/{expected_count}")
    receipt = {
        "schema": "hermes.delivery-receipt.v1",
        "channel": target.split(":", 1)[0],
        "target_hash": source_hash(target),
        "expected_count": expected_count,
        "delivered_count": len(ids),
        "external_ids": ids,
        "verified_at": _now(),
    }
    return transition(
        job_id,
        "SUCCEEDED",
        evidence_path=evidence_path,
        detail=detail,
        delivery_receipt=receipt,
        path=path,
    )


class job_execution_context:
    """작업 실행 중 예외, 비정상 종료(SIGTERM/SIGINT), atexit 시 원장 전이를 보장하는 컨텍스트 매니저."""

    def __init__(self, job_id: str, *, failure_class: str = "aborted", path: Path = DEFAULT_PATH):
        self.job_id = job_id
        self.failure_class = failure_class
        self.path = path
        self._completed = False
        self._old_sigterm = None
        self._old_sigint = None

    def __enter__(self):
        import atexit
        import signal

        def _cleanup():
            if not self._completed:
                try:
                    transition(
                        self.job_id, "RETRYABLE",
                        failure_class=self.failure_class,
                        detail="process_exited_uncleanly",
                        path=self.path,
                    )
                except Exception:
                    pass

        self._atexit_cb = _cleanup
        atexit.register(_cleanup)

        def _sig_handler(signum, frame):
            _cleanup()
            sig_name = "SIGTERM" if signum == signal.SIGTERM else "SIGINT"
            signal.signal(signum, signal.SIG_DFL)
            os.kill(os.getpid(), signum)

        try:
            self._old_sigterm = signal.signal(signal.SIGTERM, _sig_handler)
        except (ValueError, AttributeError):
            pass
        try:
            self._old_sigint = signal.signal(signal.SIGINT, _sig_handler)
        except (ValueError, AttributeError):
            pass

        return self

    def success(self, evidence_path: str, detail: str | None = None) -> dict[str, Any]:
        """정상 완료 처리."""
        self._completed = True
        return transition(
            self.job_id, "SUCCEEDED",
            evidence_path=evidence_path,
            detail=detail,
            path=self.path,
        )

    def fail(self, stage: str, error: str, *, retryable: bool = False) -> dict[str, Any]:
        """실패 처리."""
        self._completed = True
        return transition(
            self.job_id, "RETRYABLE" if retryable else "FAILED_FINAL",
            failure_class=stage,
            detail=error,
            path=self.path,
        )

    def __exit__(self, exc_type, exc_val, exc_tb):
        import atexit
        import signal

        try:
            atexit.unregister(self._atexit_cb)
        except Exception:
            pass

        if self._old_sigterm is not None:
            try:
                signal.signal(signal.SIGTERM, self._old_sigterm)
            except Exception:
                pass
        if self._old_sigint is not None:
            try:
                signal.signal(signal.SIGINT, self._old_sigint)
            except Exception:
                pass

        if not self._completed and exc_type is not None:
            try:
                transition(
                    self.job_id, "RETRYABLE",
                    failure_class="unhandled_exception",
                    detail=str(exc_val)[:500],
                    path=self.path,
                )
            except Exception:
                pass
        return False


def batch_transition(transitions: list[dict[str, Any]], *, path: Path = DEFAULT_PATH) -> int:
    """Atomically append multiple state transitions under a single lock and read pass."""
    if not transitions:
        return 0
    for t in transitions:
        st = t.get("state")
        if st not in STATES:
            raise ValueError(f"unknown state: {st}")
        if st == "SUCCEEDED" and not t.get("evidence_path"):
            raise ValueError("SUCCEEDED requires evidence_path")

    t_map = {t["job_id"]: t for t in transitions}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            stream.seek(0)
            latest_by_id: dict[str, dict[str, Any]] = {}
            for line in stream:
                try:
                    row = json.loads(line)
                    jid = row.get("job_id")
                    if jid and jid in t_map:
                        latest_by_id[jid] = row
                except json.JSONDecodeError:
                    continue

            now_str = _now()
            count = 0
            for jid, t in t_map.items():
                current = latest_by_id.get(jid)
                if current is None:
                    continue
                if current.get("delivery_pending"):
                    continue
                old = current["state"]
                target_state = t["state"]
                if target_state != old and target_state not in ALLOWED.get(old, set()):
                    continue
                row = dict(current)
                row.update({"state": target_state, "occurred_at": now_str})
                if target_state == "RUNNING":
                    row["attempt"] = int(row.get("attempt", 0)) + 1
                if t.get("evidence_path") is not None:
                    row["evidence_path"] = t["evidence_path"]
                if t.get("failure_class") is not None:
                    row["failure_class"] = t["failure_class"]
                if t.get("detail") is not None:
                    row["detail"] = t["detail"][:500]
                stream.seek(0, os.SEEK_END)
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                count += 1
            stream.flush()
            os.fsync(stream.fileno())
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    return count


def source_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compact_ledger(*, path: Path = DEFAULT_PATH, keep_days: int = 14) -> dict[str, Any]:
    """오래된 터미널 상태 레코드를 아카이브하고 최신 논리 레코드만 보존(Compaction)."""
    import gzip
    import shutil
    from datetime import datetime, timezone, timedelta

    path = path.resolve()
    if not path.exists():
        return {"ok": False, "error": "file_not_found"}

    path.parent.mkdir(parents=True, exist_ok=True)
    cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
    archive_dir = path.parent / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    with path.open("r+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            if path.with_name(path.name + ".replay-protected").exists():
                return {"ok": False, "error": "replay_source_protected"}
            stream.seek(0)
            all_rows = []
            for line in stream:
                try:
                    r = json.loads(line)
                    if isinstance(r, dict):
                        all_rows.append(r)
                except json.JSONDecodeError:
                    continue

            # idempotency_key별 최신 레코드 도출
            latest_by_key: dict[str, dict[str, Any]] = {}
            for r in all_rows:
                k = r.get("idempotency_key")
                if k:
                    latest_by_key[k] = r

            active_or_recent_rows = []
            archived_rows = []

            for r in all_rows:
                k = r.get("idempotency_key")
                latest_r = latest_by_key.get(k)
                is_latest = (latest_r is r)
                latest_st = latest_r.get("state") if latest_r else None
                is_currently_active = latest_st not in {"SUCCEEDED", "FAILED_FINAL", "CANCELLED"}
                
                # 날짜 파싱
                try:
                    occ = datetime.fromisoformat(r.get("occurred_at", "").replace("Z", "+00:00"))
                except Exception:
                    occ = datetime.now(timezone.utc)

                is_recent = occ >= cutoff

                # 보존 조건 (2026-12-11 수리):
                # 1) 해당 키의 최신 레코드이고 (키가 아직 열려 있거나 최근 것이거나)
                # 2) 최근 keep_days 이내에 발생한 히스토리 레코드
                # 이전 규칙은 '미완료 키'의 과거 레코드를 전부 보존해서 16k RETRYABLE
                # 잡의 히스토리 214k행(90MB)이 영구히 남았고, 잡 전이마다 파일 전체를
                # 다시 읽어(260MB·6~13초) 워커들이 flock에서 줄을 섰다.
                keep_latest = is_latest and (is_currently_active or is_recent)
                if keep_latest or is_recent:
                    active_or_recent_rows.append(r)
                else:
                    archived_rows.append(r)

            # 아카이브 파일 저장 (gz 압축)
            archived_count = len(archived_rows)
            if archived_count > 0:
                ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                archive_file = archive_dir / f"jobs_archive_{ts}.jsonl.gz"
                with gzip.open(archive_file, "wt", encoding="utf-8") as gz_out:
                    for ar in archived_rows:
                        gz_out.write(json.dumps(ar, ensure_ascii=False, sort_keys=True) + "\n")

            # 메인 jobs.jsonl 덮어쓰기
            stream.seek(0)
            stream.truncate(0)
            for row in active_or_recent_rows:
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

            return {
                "ok": True,
                "total_before": len(all_rows),
                "retained_after": len(active_or_recent_rows),
                "archived": archived_count,
            }
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def reconcile_orphan_jobs(*, path: Path = DEFAULT_PATH, stale_seconds: int = 240) -> dict[str, Any]:
    """부팅 또는 주기적 검사 시 사망한 PID나 타임아웃된 RUNNING 작업을 RETRYABLE로 일괄 복구."""
    from datetime import datetime, timezone

    def _is_alive(pid: int | None) -> bool:
        if not pid or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except (OSError, ProcessLookupError):
            return False

    jobs = latest_jobs(path=path)
    now = datetime.now(timezone.utc)
    recovered = []

    for job in jobs.values():
        if job.get("state") != "RUNNING":
            continue

        job_pid = job.get("pid")
        pid_dead = bool(job_pid and not _is_alive(job_pid))
        try:
            occurred = datetime.fromisoformat(job.get("occurred_at", "").replace("Z", "+00:00"))
            elapsed = (now - occurred).total_seconds()
        except Exception:
            elapsed = 999999

        if pid_dead or elapsed > stale_seconds:
            reason = f"pid_{job_pid}_dead" if pid_dead else f"elapsed_{elapsed:.0f}s"
            try:
                transition(
                    job["job_id"], "RETRYABLE",
                    failure_class="orphan_recovered",
                    detail=f"boot_reconciled:{reason}",
                    path=path,
                )
                recovered.append({"job_id": job["job_id"], "key": job.get("idempotency_key"), "reason": reason})
            except Exception:
                pass

    return {
        "ok": True,
        "scanned_running": sum(1 for j in jobs.values() if j.get("state") == "RUNNING"),
        "recovered": len(recovered),
        "details": recovered,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="subcommand")

    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("kind")
    create_parser.add_argument("idempotency_key")
    create_parser.add_argument("--owner", required=True)

    compact_parser = subparsers.add_parser("compact")
    compact_parser.add_argument("--keep-days", type=int, default=14)

    reconcile_parser = subparsers.add_parser("reconcile")
    reconcile_parser.add_argument("--stale-seconds", type=int, default=240)

    # 하위 호환성 (subcommand 생략 시 create 동작)
    import sys
    if len(sys.argv) > 1 and sys.argv[1] not in {"create", "compact", "reconcile"}:
        sys.argv.insert(1, "create")

    args = parser.parse_args()
    if args.subcommand == "compact":
        res = compact_ledger(keep_days=args.keep_days)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.subcommand == "reconcile":
        res = reconcile_orphan_jobs(stale_seconds=args.stale_seconds)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.subcommand == "create":
        print(json.dumps(create_job(args.kind, args.idempotency_key, owner=args.owner), ensure_ascii=False))
