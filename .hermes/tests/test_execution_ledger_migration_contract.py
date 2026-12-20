import json
import os
import subprocess
import sys

import pytest

from scripts import execution_ledger
from scripts.execution_ledger import claim_job, complete_delivery, create_job
from scripts.execution_ledger_migration import (
    LedgerContractError, audit, build_plan, classify_issue, latest_by_job, read_rows_strict,
)


def _row(**overrides):
    row = {
        "schema": "hermes.execution-job.v1",
        "job_id": "00000000-0000-0000-0000-000000000001",
        "idempotency_key": "chart:NVDA:v1",
        "kind": "chart",
        "owner": "test",
        "state": "RECEIVED",
        "attempt": 0,
        "occurred_at": "2026-10-22T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def test_plan_preserves_one_current_row_per_job_and_all_events(tmp_path):
    path = tmp_path / "jobs.jsonl"
    received = _row()
    running = _row(state="RUNNING", attempt=1)
    succeeded = _row(state="SUCCEEDED", attempt=1, evidence_path="NVDA.pdf")
    path.write_text("\n".join(json.dumps(row) for row in (received, running, succeeded)) + "\n")

    plan = build_plan(path)

    assert plan["event_rows"] == 3
    assert plan["logical_jobs"] == 1
    assert plan["latest_states"] == {"SUCCEEDED": 1}
    assert plan["active_jobs"] == 0
    assert plan["contract_errors"] == 0


def test_malformed_legacy_row_fails_closed(tmp_path):
    path = tmp_path / "jobs.jsonl"
    path.write_text(json.dumps(_row()) + "\n{broken\n")

    with pytest.raises(LedgerContractError, match="malformed JSON at line 2"):
        read_rows_strict(path)


def test_success_without_evidence_cannot_be_migrated(tmp_path):
    path = tmp_path / "jobs.jsonl"
    path.write_text(json.dumps(_row(state="SUCCEEDED")) + "\n")

    with pytest.raises(LedgerContractError, match="without evidence_path"):
        read_rows_strict(path)


def test_idempotency_key_cannot_belong_to_two_jobs():
    with pytest.raises(LedgerContractError, match="belongs to multiple jobs"):
        latest_by_job([
            _row(),
            _row(job_id="00000000-0000-0000-0000-000000000002"),
        ])


def test_audit_reports_all_blocking_rows_without_rewriting_them(tmp_path, monkeypatch):
    path = tmp_path / "jobs.jsonl"
    path.write_text(
        json.dumps(_row(state="SUCCEEDED")) + "\n"
        + json.dumps(_row(
            job_id="00000000-0000-0000-0000-000000000002",
            idempotency_key="delivery:2",
            state="RETRYABLE",
            delivery_receipt={"message_id": "2"},
        )) + "\n"
    )
    monkeypatch.setattr(
        "scripts.execution_ledger_migration.inspect_operational_schema",
        lambda: {"status": "not_installed", "present_tables": [], "missing_tables": []},
    )

    result = audit(path)

    assert result["status"] == "pass_with_quarantine"
    assert result["contract_errors"] == 2
    assert result["classifications"] == {"unverifiable_legacy": 2}
    assert result["next_gate"] == "review_and_apply_additive_migration"
    assert len(path.read_text().splitlines()) == 2


def test_missing_delivery_evidence_stays_unknown_not_failed_or_successful():
    result = classify_issue({
        "error": "SUCCEEDED without evidence_path",
        "kind": "chart_multitimeframe",
    })

    assert result["classification"] == "unverifiable_legacy"
    assert "provider delivery" in result["reason"]


def test_retired_dual_write_flag_cannot_write_database(tmp_path, monkeypatch):
    from scripts import execution_ledger_postgres
    monkeypatch.setenv("HERMES_EXECUTION_DUAL_WRITE_KINDS", "chart_multitimeframe")
    def forbidden(*args, **kwargs):
        raise AssertionError("retired direct writer was called")
    monkeypatch.setattr(execution_ledger_postgres, "mirror_snapshot", forbidden)
    path = tmp_path / "jobs.jsonl"
    job = create_job("chart_multitimeframe", "test-retired", owner="test", path=path)
    claim_job(job["job_id"], path=path)
    complete_delivery(job["job_id"], evidence_path="synthetic://report",
                      delivery_target="telegram:test", receipt_ids=["test"],
                      expected_count=1, path=path)
    assert [json.loads(line)["state"] for line in path.read_text().splitlines()] == [
        "RECEIVED", "RUNNING", "SUCCEEDED"]


def test_writer_rejects_snapshot_without_ordered_transaction():
    from scripts.execution_ledger_postgres import mirror_snapshot
    with pytest.raises(ValueError, match="ordered replay"):
        mirror_snapshot(_row())


def test_protected_source_cannot_be_compacted_even_via_symlink(tmp_path):
    from scripts.execution_ledger_replay import protect_source
    from scripts.execution_ledger import compact_ledger
    path = tmp_path / "jobs"
    original = json.dumps(_row()) + "\n"
    path.write_text(original)
    protect_source(path)
    alias = tmp_path / "alias"
    alias.symlink_to(path)
    assert compact_ledger(path=alias)["error"] == "replay_source_protected"
    assert path.read_text() == original


def test_uncertain_delivery_survives_expired_lease_and_cannot_be_forced_success(tmp_path, monkeypatch):
    from scripts.execution_ledger import transition, batch_transition, retry_terminal_job
    path = tmp_path / "jobs"
    job = create_job("telegram_file_delivery", "uncertain", owner="test", path=path)
    claim_job(job["job_id"], path=path)
    transition(job["job_id"], "RUNNING", delivery_pending=True, path=path)
    monkeypatch.setenv("HERMES_EXECUTION_LEASE_SECONDS", "-1")
    assert not claim_job(job["job_id"], path=path)[1]
    transition(job["job_id"], "RETRYABLE", path=path)
    assert not claim_job(job["job_id"], path=path)[1]
    assert not retry_terminal_job(job["job_id"], path=path)[1]
    assert batch_transition([dict(job_id=job["job_id"], state="RUNNING")], path=path) == 0
    with pytest.raises(ValueError, match="provider receipt"):
        transition(job["job_id"], "SUCCEEDED", evidence_path="exists", path=path)
    complete_delivery(job["job_id"], evidence_path="exists", delivery_target="telegram:test",
                      receipt_ids=["provider-id"], expected_count=1, path=path)
    assert not execution_ledger.latest_job("uncertain", path=path)["delivery_pending"]


def test_sender_process_exit_after_transport_does_not_resend(tmp_path):
    from pathlib import Path
    env = {**os.environ, "HERMES_HOME": str(tmp_path), "HERMES_EXECUTION_LEASE_SECONDS": "-1"}
    script = '''
import os
from pathlib import Path
from scripts import telegram_sender as sender
root = Path(os.environ["HERMES_HOME"])
artifact = root / "synthetic.pdf"
artifact.write_bytes(b"synthetic transport fixture, not a validated PDF")
sender._delivery_contract = lambda *args: None
def transport(*args, **kwargs):
    with (root / "external_effects").open("a") as stream:
        stream.write("sent\\n")
        stream.flush()
        os.fsync(stream.fileno())
    os._exit(23)
sender.direct_send_file = transport
sender._send_media_with_ledger(str(artifact), "", "test", "fake", "test", "sendDocument", "document")
'''
    first = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, timeout=15)
    assert first.returncode == 23, first.stderr.decode()
    second = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, timeout=15)
    assert second.returncode == 1
    assert b"automatic resend blocked" in second.stderr
    assert (tmp_path / "external_effects").read_text().splitlines() == ["sent"]
    rows = [json.loads(x) for x in (tmp_path / "runtime/execution/jobs.jsonl").read_text().splitlines()]
    assert rows[-1]["delivery_pending"] and rows[-1]["state"] != "SUCCEEDED"


def test_file_transport_can_return_provider_receipt(tmp_path, monkeypatch):
    from scripts import send_telegram_alert as sender
    path = tmp_path / "test.pdf"
    path.write_bytes(b"synthetic")
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return b'{"ok": true, "result": {"message_id": 321}}'
    monkeypatch.setattr(sender.urllib.request, "urlopen", lambda *a, **k: Response())
    assert sender.direct_send_file("fake", "test", "sendDocument", "document", str(path),
                                   return_receipt=True) == {"message_id": 321}


def test_chart_event_ids_separate_requests_and_retain_retries(tmp_path, monkeypatch):
    from scripts import chart_delivery as chart
    from scripts.execution_ledger import telegram_request_id
    from concurrent.futures import ThreadPoolExecutor
    path = tmp_path / "jobs"
    monkeypatch.setattr(chart, "create_job", lambda *a, **k: create_job(*a, **k, path=path))
    monkeypatch.setattr(chart, "claim_job", lambda jid: claim_job(jid, path=path))
    first = telegram_request_id("bot1", "chat1", "message:123")
    second = telegram_request_id("bot1", "chat1", "message:124")
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda _: chart._claim_chart_job("NVDA", "single", first), range(4)))
    assert sum(claimed for job, claimed in rows) == 1
    another, claimed = chart._claim_chart_job("NVDA", "single", second)
    assert claimed and another["job_id"] != rows[0][0]["job_id"]
    assert telegram_request_id("bot1", "chat1", "callback:a") != telegram_request_id("bot1", "chat1", "callback:b")


def test_ingress_persists_payload_and_failure_prevents_poller_return(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace as NS
    from scripts.hermes.common_bot_features import preserve_chart_requests_before_ack
    original = execution_ledger.preserve_chart_update
    monkeypatch.setattr(execution_ledger, "preserve_chart_update",
                        lambda row, bot: original(row, bot, path=tmp_path / "jobs"))
    update = NS(update_id=2, callback_query=None,
                message=NS(message_id=3, text="/chart NVDA", chat=NS(id=4), from_user=NS(id=5)))
    class Bot:
        token = "123:fake"
        async def get_updates(self, **kwargs): return [update]
    bot = Bot()
    preserve_chart_requests_before_ack(bot)
    assert asyncio.run(bot.get_updates()) == [update]
    saved = json.loads((tmp_path / "jobs").read_text())
    assert saved["request_payload"]["text"] == "/chart NVDA"
    assert "fake" not in (tmp_path / "jobs").read_text()
    def disk_failure(*args, **kwargs): raise OSError("simulated disk failure")
    monkeypatch.setattr(execution_ledger, "preserve_chart_update", disk_failure)
    with pytest.raises(OSError, match="disk failure"):
        asyncio.run(bot.get_updates())


def test_unknown_and_unstarted_requests_are_visible_without_db(monkeypatch):
    from scripts import control_plane_projection as projection
    monkeypatch.setattr(projection, "latest_jobs", lambda: {
        "a": _row(delivery_pending=True, state="RETRYABLE"),
        "b": _row(job_id="other", kind="telegram_chart_request", request_id="unstarted"),
    })
    result = projection.execution_projection()
    assert result["blocking_count"] == 2
    assert {r["reason"] for r in result["review_required"]} == {"delivery_unconfirmed", "request_not_started"}
    assert all(not r["automatic_resend_allowed"] for r in result["review_required"])


def test_ingress_is_independent_of_database(tmp_path, monkeypatch):
    import psycopg2
    def unavailable(*args, **kwargs): raise psycopg2.OperationalError("DB unavailable")
    monkeypatch.setattr(psycopg2, "connect", unavailable)
    row = execution_ledger.preserve_chart_update({"update_id": 1, "message": {
        "message_id": 1, "chat": {"id": 2}, "text": "/chart NVDA"}}, "3", path=tmp_path / "jobs")
    assert row["state"] == "RECEIVED"
    assert json.loads((tmp_path / "jobs").read_text())["request_payload"]["text"] == "/chart NVDA"


def test_ingress_retry_cannot_ack_an_unflushed_previous_write(tmp_path, monkeypatch):
    path = tmp_path / "jobs"
    update = {"update_id": 1, "message": {
        "message_id": 1, "chat": {"id": 2}, "text": "/chart NVDA"}}
    actual_fsync = os.fsync
    def storage_failure(fd):
        raise OSError("simulated fsync failure")
    monkeypatch.setattr(os, "fsync", storage_failure)
    for _ in range(2):
        with pytest.raises(OSError, match="fsync failure"):
            execution_ledger.preserve_chart_update(update, "3", path=path)
    monkeypatch.setattr(os, "fsync", actual_fsync)
    result = execution_ledger.preserve_chart_update(update, "3", path=path)
    assert result["state"] == "RECEIVED"
    assert len(path.read_text().splitlines()) == 1


def test_chart_artifacts_are_serialized_for_distinct_requests(tmp_path, monkeypatch):
    import asyncio
    from scripts import chart_delivery as chart
    monkeypatch.setattr(chart, "CHARTS_DIR", tmp_path)
    active = []
    async def generate(*args, **kwargs):
        assert not active
        active.append(kwargs["request_id"])
        await asyncio.sleep(0.01)
        active.pop()
    monkeypatch.setattr(chart, "_deliver_chart_request", generate)
    async def run():
        await asyncio.gather(*(chart.deliver_chart_multi_timeframe(None, None, None, "NVDA",
                                request_id=str(i)) for i in range(2)))
    asyncio.run(run())


def test_replay_reader_preserves_partial_tail_and_detects_changed_prefix(tmp_path):
    from scripts.execution_ledger_replay import read_batch
    path = tmp_path / "ledger"
    row = _row(kind="chart_multitimeframe")
    line = json.dumps(row).encode() + b"\n"
    path.write_bytes(line + b'{"incomplete":')
    rows, checkpoint, consumed = read_batch(path, None, "chart_multitimeframe", 10)
    assert consumed == 1 and rows[0][1] == 1
    assert checkpoint[2] == len(line)
    path.write_bytes(line.replace(b'"test"', b'"xxxx"') + b'{"incomplete":')
    with pytest.raises(ValueError, match="prefix_changed"):
        read_batch(path, checkpoint, "chart_multitimeframe", 10)


@pytest.fixture
def replay_db():
    import os
    from pathlib import Path
    if os.environ.get("HERMES_TEST_REPLAY_DB") != "1":
        pytest.skip("explicit isolated PostgreSQL test opt-in")
    import psycopg2
    from libs.core.db_config import get_operational_db_config
    conn = psycopg2.connect(**get_operational_db_config(), connect_timeout=3)
    root = Path(__file__).resolve().parents[1]
    try:
        with conn.cursor() as cur:
            sql = (root / "migrations/005_create_execution_ledger_v2.sql").read_text()
            cur.execute(sql.replace("CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE IF NOT EXISTS"))
            sql = (root / "migrations/006_execution_replay_cursor.sql").read_text()
            cur.execute(sql.replace("CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE IF NOT EXISTS"))
        conn.commit()
        yield conn
    finally:
        conn.close()


def _replay_fixture_file(tmp_path):
    path = tmp_path / "ledger"
    rows = [
        _row(kind="chart_multitimeframe"),
        _row(kind="chart_multitimeframe", state="RUNNING", attempt=1),
        _row(kind="chart_multitimeframe", state="SUCCEEDED", attempt=1,
             evidence_path="synthetic://report", delivery_receipt={"external_ids": ["synthetic"]}),
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


def test_db_replay_failure_rolls_back_events_and_cursor_then_resumes(tmp_path, monkeypatch, replay_db):
    from scripts import execution_ledger_replay as replay
    path = _replay_fixture_file(tmp_path)
    original = replay.mirror_snapshot
    def interrupt(row, **kwargs):
        if row["state"] == "RUNNING":
            raise RuntimeError("simulated worker interruption")
        return original(row, **kwargs)
    monkeypatch.setattr(replay, "mirror_snapshot", interrupt)
    with pytest.raises(RuntimeError, match="interruption"):
        replay.replay_batch(path, connection=replay_db)
    with replay_db.cursor() as cur:
        cur.execute("SELECT (SELECT count(*) FROM execution_jobs), (SELECT count(*) FROM execution_replay_cursors)")
        assert cur.fetchone() == (0, 0)
    replay_db.commit()
    monkeypatch.setattr(replay, "mirror_snapshot", original)
    assert replay.replay_batch(path, limit=1, connection=replay_db)["selected_events"] == 1
    assert replay.replay_batch(path, connection=replay_db)["selected_events"] == 2
    assert replay.replay_batch(path, connection=replay_db)["selected_events"] == 0
    with replay_db.cursor() as cur:
        cur.execute("SELECT to_state FROM execution_job_events ORDER BY sequence")
        assert [r[0] for r in cur.fetchall()] == ["RECEIVED", "RUNNING", "SUCCEEDED"]
        cur.execute("SELECT state,attempt FROM execution_jobs")
        assert cur.fetchone() == ("SUCCEEDED", 1)


def test_db_replay_restart_from_zero_is_idempotent_and_payload_conflict_fails(tmp_path, replay_db):
    from scripts.execution_ledger_replay import replay_batch
    from scripts.execution_ledger_postgres import mirror_snapshot
    path = _replay_fixture_file(tmp_path)
    replay_batch(path, connection=replay_db)
    with replay_db.cursor() as cur:
        cur.execute("DELETE FROM execution_replay_cursors")  # session-local temp table
    replay_db.commit()
    replay_batch(path, connection=replay_db)
    with replay_db.cursor() as cur:
        cur.execute("SELECT count(*) FROM execution_job_events")
        assert cur.fetchone()[0] == 3
    row = json.loads(path.read_text().splitlines()[-1])
    row["evidence_path"] = "synthetic://different"
    with pytest.raises(ValueError, match="content_conflict"):
        with replay_db:
            mirror_snapshot(row, source_sequence=3, connection=replay_db)
