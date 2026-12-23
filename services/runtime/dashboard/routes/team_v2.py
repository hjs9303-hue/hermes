"""협업관제 통합대시보드 V2 (REPLY #53) 정본 집계 및 정적 조각 서빙."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

DASHBOARD_DIR = Path(__file__).resolve().parents[1]
PARTS_DIR = DASHBOARD_DIR / "parts"
HERMES_DIR = Path.home() / ".hermes"
STATE_DIR = HERMES_DIR / "state"
QUEUE_DB = STATE_DIR / "queue.db"
HEALTH_JSON = STATE_DIR / "system_health.json"
META_ALERTS_JSON = STATE_DIR / "scan_meta_alerts.json"
HEARTBEAT_CANDIDATES = (
    STATE_DIR / "N100_HEARTBEAT_LIVE.json",
    HERMES_DIR / "N100_HEARTBEAT_LIVE.json",
    Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/N100_HEARTBEAT_LIVE.json"),
)
COMPLAINT_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/불만함")
ADVISOR_WAIT_FILE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함/00_제미나이_자문대기함.md")

ACTIVE_AXES = (
    ("총괄", ("pickle", "pickle_4", "muse", "muse_2", "muse_3")),
    ("실행", ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "pickle_2", "pickle_3")),
    ("지원", ("hermes", "hermes_2", "queing", "queing_2", "queuing_3")),
    ("제미나이", ("gemini_agent", "gemini_auto", "gemini_auto_2")),
)
ACTIVE_ALLOWLIST = frozenset(m for _, members in ACTIVE_AXES for m in members)

AGENT_LABELS = {
    "pickle": "피클1", "pickle_2": "피클2", "pickle_3": "피클3", "pickle_4": "피클4",
    "muse": "뮤즈1", "muse_2": "뮤즈2", "muse_3": "뮤즈3",
    "keyring": "키링1", "keyring_2": "키링2", "keyring_3": "키링3",
    "keyring_4": "키링4", "keyring_5": "키링5",
    "hermes": "헤르메스1", "hermes_2": "헤르메스2",
    "queing": "큐잉1", "queing_2": "큐잉2", "queuing_3": "큐잉3",
    "gemini_agent": "제미나이", "gemini_auto": "제미나이오토1", "gemini_auto_2": "제미나이오토2",
}

CORE_SPECS = (
    ("ast", "AST 정적", "ast_quality"),
    ("ui", "UI 스캔", "ui_scan"),
    ("data", "데이터", "data_scan"),
    ("ticket", "티켓위생", "ticket_hygiene"),
    ("api-route", "API 라우트", "api_route_scan"),
    ("sec", "보안", "sec_scan"),
    ("sync", "동기화", "sync_scan"),
    ("perf", "성능", "perf_scan"),
    ("skill", "스킬", "skill_scan"),
    ("complaint", "불만함", "complaint_scan"),
    ("db", "큐 DB", "queue"),
)


def _read_json(path: Path) -> dict:
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}
    return {}


def _read_mem_pct() -> float | None:
    try:
        info = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split(":", 1)
                if len(parts) == 2:
                    val = parts[1].strip().split()[0]
                    info[parts[0]] = int(val)
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", 0)
        if total > 0:
            return round((total - avail) * 100.0 / total, 1)
    except (OSError, ValueError):
        return None
    return None


def _read_nvme_pct(health: dict) -> float | None:
    vols = ((health.get("sections") or {}).get("disk") or {}).get("volumes") or {}
    root_vol = vols.get("/")
    if isinstance(root_vol, dict) and isinstance(root_vol.get("pct"), (int, float)):
        return round(float(root_vol["pct"]), 1)
    try:
        st = os.statvfs("/")
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        if total > 0:
            return round((total - free) * 100.0 / total, 1)
    except OSError:
        return None
    return None


def _read_queue_snapshot() -> dict:
    counts = {"대기": 0, "진행중": 0, "보류": 0, "제안함": 0, "완료": 0, "취소": 0}
    active_by_agent: dict[str, list[dict]] = {}
    wait_items: list[dict] = []
    held_items: list[dict] = []
    approval_items: list[dict] = []
    db_ok = False

    if not QUEUE_DB.is_file():
        return {
            "db_ok": False,
            "counts": counts,
            "active_by_agent": active_by_agent,
            "wait_items": wait_items,
            "held_items": held_items,
            "approval_items": approval_items,
        }

    conn = None
    try:
        conn = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=3.0)
        conn.row_factory = sqlite3.Row
        for row in conn.execute("SELECT status, COUNT(*) AS cnt FROM tickets GROUP BY status"):
            st = str(row["status"] or "")
            counts[st] = int(row["cnt"] or 0)

        for row in conn.execute(
            "SELECT id, title, claimed_by, stage, priority, updated_at "
            "FROM tickets WHERE status='진행중' ORDER BY updated_at DESC LIMIT 60"
        ):
            who = str(row["claimed_by"] or "").strip()
            active_by_agent.setdefault(who, []).append({
                "id": str(row["id"] or ""),
                "title": str(row["title"] or "")[:72],
                "stage": str(row["stage"] or ""),
                "priority": str(row["priority"] or "2"),
            })

        for row in conn.execute(
            "SELECT id, title, stage, priority FROM tickets "
            "WHERE status='대기' ORDER BY CAST(COALESCE(NULLIF(priority,''),'2') AS INTEGER) ASC, updated_at DESC LIMIT 30"
        ):
            wait_items.append({
                "id": str(row["id"] or ""),
                "title": str(row["title"] or "")[:72],
                "stage": str(row["stage"] or ""),
                "priority": str(row["priority"] or "2"),
            })

        for row in conn.execute(
            "SELECT id, title, stage, priority FROM tickets "
            "WHERE status='보류' ORDER BY updated_at DESC LIMIT 15"
        ):
            held_items.append({
                "id": str(row["id"] or ""),
                "title": str(row["title"] or "")[:72],
                "stage": str(row["stage"] or ""),
                "priority": str(row["priority"] or "2"),
            })

        for row in conn.execute(
            "SELECT id, filename, title FROM tickets "
            "WHERE status='제안함' AND ("
            "title LIKE '%삭제%' OR title LIKE '%재시작%' OR title LIKE '%외부%' OR title LIKE '%결재%'"
            ") ORDER BY updated_at DESC LIMIT 10"
        ):
            approval_items.append({
                "id": str(row["id"] or ""),
                "file": str(row["filename"] or ""),
                "title": str(row["title"] or "")[:72],
            })
        db_ok = True
    except sqlite3.Error:
        db_ok = False
    finally:
        if conn is not None:
            conn.close()

    return {
        "db_ok": db_ok,
        "counts": counts,
        "active_by_agent": active_by_agent,
        "wait_items": wait_items,
        "held_items": held_items,
        "approval_items": approval_items,
    }


def _read_heartbeat_allowlist() -> set[str]:
    for cand in HEARTBEAT_CANDIDATES:
        data = _read_json(cand)
        agents = data.get("active_agents")
        if isinstance(agents, list) and agents:
            return {str(a).strip() for a in agents if str(a).strip() in ACTIVE_ALLOWLIST}
    return set(ACTIVE_ALLOWLIST)


def _count_open_complaints() -> int:
    try:
        if not COMPLAINT_DIR.is_dir():
            return 0
        cnt = 0
        for entry in COMPLAINT_DIR.iterdir():
            if entry.is_file() and entry.suffix == ".md" and not entry.name.startswith(("DONE_", "RESOLVED_")):
                cnt += 1
        return cnt
    except OSError:
        return 0


def _read_advisor_pipeline() -> list[dict]:
    items = []
    try:
        if not ADVISOR_WAIT_FILE.is_file():
            return items
        for line in ADVISOR_WAIT_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            if "#4" in line or "#5" in line:
                clean = line.strip(" -*|")
                if clean:
                    items.append({"label": clean[:64]})
                if len(items) >= 8:
                    break
    except OSError:
        return []
    return items


def build_team_v2_snapshot() -> dict:
    """4대 정본(queue.db, system_health.json, scan_meta_alerts.json, heartbeat) 단일 집계."""
    health = _read_json(HEALTH_JSON)
    meta_alerts = _read_json(META_ALERTS_JSON)
    qsnap = _read_queue_snapshot()
    allow = _read_heartbeat_allowlist()

    raw_alerts = meta_alerts.get("alerts") if isinstance(meta_alerts.get("alerts"), list) else []
    promoted_alerts = []
    for item in raw_alerts:
        if not isinstance(item, dict):
            continue
        rule_id = str(item.get("rule_id") or "")
        if rule_id in ("STALE_DAEMON_V1", "COMPLEXITY_CAP_V1"):
            promoted_alerts.append({
                "rule_id": rule_id,
                "key": str(item.get("key") or item.get("target") or rule_id),
                "ts": str(item.get("ts") or meta_alerts.get("ts") or ""),
            })

    sections = health.get("sections") if isinstance(health.get("sections"), dict) else {}
    cores = []
    for key, label, sec_key in CORE_SPECS:
        if key == "db":
            ok = qsnap["db_ok"]
            cores.append({
                "key": key,
                "label": label,
                "status": "ok" if ok else "err",
                "count": qsnap["counts"].get("진행중", 0),
                "ts": time.strftime("%H:%M:%S"),
                "detail": "SQLite WAL 읽기전용 연결 정상" if ok else "queue.db 접근 실패",
            })
            continue

        sec = sections.get(sec_key) if isinstance(sections.get(sec_key), dict) else {}
        ok = sec.get("ok")
        counts_map = sec.get("counts") if isinstance(sec.get("counts"), dict) else {}
        bad_sum = sum(int(v) for v in counts_map.values() if isinstance(v, (int, float)) and v > 0)
        if key == "ui":
            bad_sum = len(sec.get("bad_apps") or [])
        status = "ok" if ok is True and bad_sum == 0 else ("warn" if ok is not False else "err")
        cores.append({
            "key": key,
            "label": label,
            "status": status,
            "count": bad_sum,
            "ts": str(sec.get("ts") or "")[:19],
            "detail": f"항목 {bad_sum}건" if bad_sum else "정상",
        })

    axes = []
    active_by_agent = qsnap["active_by_agent"]
    for axis_name, members in ACTIVE_AXES:
        visible = [m for m in members if m in allow]
        member_rows = []
        total_tasks = 0
        for m in visible:
            tasks = active_by_agent.get(m, [])
            total_tasks += len(tasks)
            member_rows.append({
                "id": m,
                "name": AGENT_LABELS.get(m, m),
                "count": len(tasks),
                "top_task": tasks[0]["title"] if tasks else "",
            })
        axes.append({
            "axis": axis_name,
            "active_count": sum(1 for r in member_rows if r["count"] > 0),
            "task_count": total_tasks,
            "members": member_rows,
        })

    try:
        load_1m = round(os.getloadavg()[0], 2)
    except OSError:
        load_1m = None

    alert_total = int(meta_alerts.get("count") or len(raw_alerts) or 0)
    err_cores = sum(1 for c in cores if c["status"] == "err")

    return {
        "ok": True,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "metrics": {
            "alerts": alert_total + err_cores,
            "meta_alerts": alert_total,
            "err_cores": err_cores,
            "load_1m": load_1m,
            "ram_pct": _read_mem_pct(),
            "nvme_pct": _read_nvme_pct(health),
        },
        "promoted_alerts": promoted_alerts,
        "approvals": qsnap["approval_items"],
        "queue_counts": qsnap["counts"],
        "wait_items": qsnap["wait_items"],
        "held_items": qsnap["held_items"],
        "axes": axes,
        "cores": cores,
        "complaint_open_count": _count_open_complaints(),
        "advisor_pipeline": _read_advisor_pipeline(),
        "eta_line": str((health.get("eta") or {}).get("eta_line") or ""),
    }


def serve_team_v2_asset(handler, filename: str, content_type: str) -> bool:
    target = PARTS_DIR / filename
    if not target.is_file():
        return False
    handler._send_compressed(target.read_bytes(), content_type, 200, cache_control="no-store")
    return True
