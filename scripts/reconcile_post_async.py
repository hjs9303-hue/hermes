#!/usr/bin/env python3
"""261219-Z05: hermes-reconcile 후처리 비동기 디스패처 (flock 중복 실행 방지)."""
import fcntl, subprocess, sys
from pathlib import Path

LOCK = Path("/tmp/reconcile_post_async.lock")
SCR = Path.home() / ".hermes/scripts"
CMDS = [
    ["python3", str(SCR / "project_state.py")],
    ["python3", str(SCR / "project_board_md.py")],
    ["python3", str(SCR / "proposal_feedback.py")],
    ["python3", str(SCR / "research_db.py"), "backfill"],
    ["python3", str(SCR / "read_scope_check.py")],
    ["python3", str(SCR / "project_status.py")],
    ["python3", str(SCR / "pool_rebalance.py")],
    ["python3", str(SCR / "directive_funnel.py")],
    ["python3", str(SCR / "ledger_feed.py")],
    ["python3", str(SCR / "hold_recheck.py")],
    ["python3", str(SCR / "build_file_graph.py")],
    ["python3", str(SCR / "auto_queue_self_heal.py")],
    ["python3", str(SCR / "hourly_closeout_bus.py")],
    ["python3", str(SCR / "bump_asset_versions.py"), "--quiet"],
    ["python3", str(SCR / "qlog.py"), "backfill"],
    ["python3", str(SCR / "timer_guard.py")],
    ["python3", str(SCR / "collector_freshness_check.py")],
]
# 261220-243: 병행 비교 기록은 서비스 종료 때 cgroup 정리로 비동기 워커가
# 죽기 전에 닿지 못해 12-18부터 끊겼다. 빠른 비교 3종만 동기 실행한다.
BUNDLE_CMDS = [
    ["python3", str(SCR / "hermes_verify_bundle.py"), "--compare"],
    ["python3", str(SCR / "hermes_news_bundle.py"), "--role", "ingest", "--compare"],
    ["python3", str(SCR / "hermes_news_bundle.py"), "--role", "ops", "--compare"],
]
_CMDS_TAIL = [
    ["python3", str(SCR / "unit_registry.py"), "scan"],
    ["python3", str(SCR / "lane_runner.py")],
    ["python3", str(SCR / "yt_index_build.py")],
]
CMDS = CMDS + _CMDS_TAIL


def run_all():
    with open(LOCK, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        for c in CMDS:
            try:
                subprocess.run(c, cwd=str(SCR), timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    _args = sys.argv[1:]
    _usage = "사용법: reconcile_post_async.py [--worker]  (무인자=비교 기록+후처리 디스패치)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    if _args not in ([], ["--worker"]):
        print(_usage, file=sys.stderr); sys.exit(2)
    if _args == ["--worker"]:
        sys.exit(run_all())
    for _c in BUNDLE_CMDS:
        try:
            subprocess.run(_c, cwd=str(SCR), timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    subprocess.Popen(
        [sys.executable, __file__, "--worker"],
        cwd=str(SCR),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    print("RECONCILE_POST_DISPATCHED")
