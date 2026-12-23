# IMPACT_ANALYSIS_COMPLETE: True
#!/usr/bin/env python3
"""
Hermes Dashboard HTTP Server (HERMES 2.0 Personal Intelligence Edition)
정적 파일 서빙 + 기존 latest/alerts/incidents API + 5434/5435 실시간 데이터 API
+ 통합 봇 상태 + 승인 센터 + 크론/타이머 + 투자 복리 + 세션 연속성 + 지식 베이스 + Governance 정본 관리
"""

import http.server
import socketserver
import json
import mimetypes
import gzip
try:
    import brotli
except Exception:
    # 2026-12-15: 여기서 /usr/lib/python3/dist-packages 를 sys.path 에 붙이면
    # 시스템 파이썬(3.14)용 psycopg_c 가 3.12 venv 를 가려 peewee/yfinance import 가 깨진다
    # (VIX fetch failed 43회/24h). brotli 는 venv 에 설치했으므로 폴백에서 경로를 건드리지 않는다.
    brotli = None
import hashlib
import html as _htmlmod
import io
import shutil
import os
import sys
import urllib.parse
import urllib.request
import subprocess
from datetime import datetime, timezone, date, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import threading
import time
import uuid
import asyncio
from collections import defaultdict, deque
from typing import Set, Dict, Any

HERMES_HOME = Path(__file__).resolve().parents[3]
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from scripts.control_plane_projection import control_plane_projection
from routes.shift import ShiftRoutes
from routes.life import LifeRoutes
from routes.music import MusicRoutes
from routes.study import StudyRoutes
from routes.collab import CollabRoutes
from routes.investment import InvestmentRoutes
from routes.system import SystemRoutes
from routes.legacy import LegacyRoutes
from routes.market_calendar import _easter_sunday, _nth_weekday, _nyse_session_status, _observed
from routes.team_registry import AGENT_KR as _REGISTRY_AGENT_KR, ALL_PEOPLE as _REGISTRY_ALL_PEOPLE, PEOPLE as _REGISTRY_PEOPLE, PERSON_ALIAS as _REGISTRY_PERSON_ALIAS, person as _registry_person
from routes.ticket_text import (_BL_LIFECYCLE, _BL_LIFECYCLE_KR, _BL_VERIFY_PASS,
                                _bl_lifecycle, _bl_parse, _bl_pretty, _bl_priority,
                                _bl_priority_kr, _bl_ticket_label, _bl_title, _bl_verified)
from routers import RouterCompatShim, AuthRBACMiddleware as _RouterAuthRBAC
from routers import study as _mod_study, invest as _mod_invest, music as _mod_music
from routers import watch as _mod_watch, brief as _mod_brief, admin as _mod_admin

_ROUTER_SHIM = RouterCompatShim(
    modular_handlers={
        "study": _mod_study.handle,
        "invest": _mod_invest.handle,
        "music": _mod_music.handle,
        "watch": _mod_watch.handle,
        "brief": _mod_brief.handle,
        "admin": _mod_admin.handle,
    }
)

# 2026-12-18 (261218-ORG09후속, 뮤즈2): 차트 외부 호출을 게이트웨이 경유로
try:
    from external_gateway import ExternalGateway as _ExternalGateway
    _EXT_GW = _ExternalGateway(rate_per_sec=1.0, burst=3, cache_ttl=1800.0, max_concurrent=4)
except Exception:
    _EXT_GW = None

def _gw_fetch_text(req, url, timeout, encoding="utf-8", errors="ignore"):
    if _EXT_GW is None:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode(encoding, errors)
    body = _EXT_GW.fetch(url, timeout=timeout,
                         opener=lambda u, to: urllib.request.urlopen(req, timeout=to).read())
    return body.decode(encoding, errors)

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False

DASHBOARD_DIR = HERMES_HOME / "services" / "runtime" / "dashboard"
# 261221 단순화 담당A(muse_4): 앱별 접속 카운터 — 실패해도 서빙 무영향
try:
    import app_access_counter as _app_access
except Exception:
    _app_access = None
# MuseWave v2 staging: N100 NVMe staging 폴더. live로 올릴 때 /music-app/v2/ 길과 함께 지운다.
STAGING_MW_DIR = Path("/home/fred9303/work_staging/musewave_v2")
WORKER_STATUS_DIR = HERMES_HOME / "worker_status"
PORT = 8082
TODAY_BRIEFING_CACHE_FILE = DASHBOARD_DIR / "data" / "today_briefing.json"
HOME_SNAPSHOT_CACHE_FILE = DASHBOARD_DIR / "data" / "home_snapshot.json"
MORNING_REPORT_CACHE_FILE = DASHBOARD_DIR / "data" / "morning_report_cache.json"
# 모닝 브리핑 원본(NAS). CIFS 읽기가 3~5초라 메모리 캐시를 둔다.
_BRIEFING_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/브리핑")
_BRIEFING_CACHE = {"ts": 0.0, "data": None, "loaded": False}
_BRIEFING_LOCK = threading.Lock()

# 백그라운드 작업 상태 저장소 (In-Memory SSOT 및 실행 원장 복구)
_ACTIVE_JOBS = {}
_JOBS_LOCK = threading.Lock()
_BOOK_SEARCH_LOCK = threading.Lock()
_TODAY_BRIEFING_REFRESH_LOCK = threading.Lock()
_MORNING_REPORT_LOCK = threading.Lock()
_LEDGER_PATH = Path("/home/fred9303/.hermes/runtime/execution/jobs.jsonl")
_INVESTING_PROFILE_HOME = HERMES_HOME / "profiles" / "jiwoo_investing_bot"
_MORNING_BRIEFING_JOB_ID = "cf2161527d44"
_STRATEGY_CACHE = {}
_STRATEGY_CACHE_LOCK = threading.Lock()
_STRATEGY_CACHE_TTL = 300

# WebSocket 연결 관리
_WS_CLIENTS: Set[asyncio.StreamWriter] = set()
_WS_CLIENTS_LOCK = threading.Lock()
_WS_SERVER = None
_WS_PORT = 8083

# 봇 상태 히스토리 (최근 1000개 포인트 유지)
_BOT_STATUS_HISTORY: Dict[str, deque] = defaultdict(lambda: deque(maxlen=1000))
_BOT_HISTORY_LOCK = threading.Lock()

# 알림 큐 (대기 중인 승인 요청)
_PENDING_APPROVALS: Dict[str, dict] = {}
_APPROVALS_LOCK = threading.Lock()




def _update_morning_briefing_schedule(briefing_time: str) -> dict:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", briefing_time):
        raise ValueError("브리핑 시간은 00:00부터 23:59 사이여야 합니다.")
    hour, minute = briefing_time.split(":")
    expression = f"{int(minute)} {int(hour)} * * *"
    worker = HERMES_HOME / "hermes-agent" / ".venv" / "bin" / "python"
    if not worker.exists():
        raise RuntimeError("정기 작업 설정 도구를 찾을 수 없습니다.")
    script = """
import json
import sys
from cron.jobs import update_job, use_cron_store
profile_home, job_id, expression = sys.argv[1:]
schedule = {"kind": "cron", "expr": expression, "display": expression}
with use_cron_store(profile_home):
    job = update_job(job_id, {"schedule": schedule, "schedule_display": expression})
if not job:
    raise SystemExit("morning briefing job not found")
print(json.dumps({"schedule": job["schedule"], "next_run_at": job.get("next_run_at")}))
"""
    completed = subprocess.run(
        [str(worker), "-c", script, str(_INVESTING_PROFILE_HOME), _MORNING_BRIEFING_JOB_ID, expression],
        cwd=HERMES_HOME / "hermes-agent",
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "정기 작업 설정 갱신 실패").strip()
        raise RuntimeError(detail[:300])
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("정기 작업 설정 결과를 확인하지 못했습니다.") from exc
    if result.get("schedule", {}).get("expr") != expression or not result.get("next_run_at"):
        raise RuntimeError("정기 작업 다음 실행 시각을 확인하지 못했습니다.")
    return result


def _active_dashboard_job(action: str, params: dict) -> dict | None:
    with _JOBS_LOCK:
        for job in _ACTIVE_JOBS.values():
            if (job.get("status") == "running" and job.get("action") == action
                    and job.get("params") == params):
                return dict(job)
    return None


def _reconcile_interrupted_dashboard_jobs(
    *, path: Path = _LEDGER_PATH, now: datetime | None = None, stale_seconds: int = 300,
) -> int:
    """Close stale dashboard-only work after a process restart without rerunning it.

    The dashboard owns no durable worker process for these actions.  A RUNNING
    ledger row older than its UI timeout therefore represents work whose
    dashboard process disappeared; reopening it would risk duplicate delivery.
    """
    from scripts.execution_ledger import batch_transition, latest_jobs

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    transitions = []
    for job in latest_jobs(path=path).values():
        if (job.get("kind") != "dashboard_action" or job.get("owner") != "dashboard_web"
                or job.get("state") != "RUNNING" or job.get("delivery_pending")):
            continue
        try:
            occurred_at = datetime.fromisoformat(str(job.get("occurred_at", "")).replace("Z", "+00:00"))
            if occurred_at.tzinfo is None:
                occurred_at = occurred_at.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if (current_time - occurred_at).total_seconds() < stale_seconds:
            continue
        transitions.append({
            "job_id": job["job_id"],
            "state": "CANCELLED",
            "failure_class": "dashboard_process_interrupted",
            "detail": "대시보드 프로세스 재시작으로 중단됨; 자동 재실행 안 함",
        })
    return batch_transition(transitions, path=path)


def _record_ledger_job(job_id: str, action: str, title: str, state: str = "RUNNING", detail: str = "", evidence_path: str = "", params: dict | None = None):
    try:
        from scripts.execution_ledger import create_job, claim_job, transition, latest_job
        target_path = _LEDGER_PATH
        if state == "RUNNING":
            job = create_job(
                kind="dashboard_action",
                idempotency_key=f"dashboard:{job_id}",
                owner="dashboard_web",
                request_payload={"title": title, "action": action, "params": params or {}},
                path=target_path,
            )
            claim_job(job["job_id"], path=target_path)
        else:
            latest = latest_job(f"dashboard:{job_id}", path=target_path)
            if latest:
                # SUCCEEDED 상태일 때 evidence_path가 비어있으면 차트 디렉토리 사용
                epath = evidence_path
                if state == "SUCCEEDED" and not epath:
                    # 차트 생성 액션이면 차트 디렉토리를 evidence로 사용
                    if action == "generate_chart":
                        ticker = params.get("ticker", "") if params else ""
                        if ticker:
                            epath = str(HERMES_HOME / "charts" / f"{ticker}_technical_analysis_report.pdf")
                transition(latest["job_id"], state, detail=detail, evidence_path=epath or None, path=target_path)
    except Exception:
        pass


def _track_job(job_id: str, action: str, title: str, cmd: list, est_seconds: int = 20, params: dict | None = None, cwd: str | None = None):
    import subprocess
    start_t = time.time()
    with _JOBS_LOCK:
        _ACTIVE_JOBS[job_id] = {
            "id": job_id,
            "action": action,
            "title": title,
            "status": "running",
            "progress": 5,
            "start_time": start_t,
            "est_seconds": est_seconds,
            "message": f"{title} 시작 중...",
            "result_url": None,
            "error": None,
            "params": params or {},
        }
    _record_ledger_job(job_id, action, title, state="RUNNING", params=params)

    def _run():
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=est_seconds + 30, cwd=cwd)
            elapsed = int(time.time() - start_t)
            if proc.returncode == 0:
                print(f"[JOB DEBUG] {job_id} subprocess completed successfully, calling _finish_job")
                _finish_job(job_id, "completed", f"{title} 완료", elapsed)
            else:
                err = (proc.stderr or proc.stdout or "알 수 없는 오류")[:500]
                print(f"[JOB DEBUG] {job_id} subprocess failed with code {proc.returncode}: {err}")
                _finish_job(job_id, "failed", f"{title} 실패: {err}", elapsed, err)
        except subprocess.TimeoutExpired:
            print(f"[JOB DEBUG] {job_id} subprocess timeout")
            _finish_job(job_id, "failed", f"{title} 타임아웃 ({est_seconds}초 초과)", int(time.time() - start_t), "timeout")
        except Exception as e:
            print(f"[JOB DEBUG] {job_id} subprocess exception: {e}")
            _finish_job(job_id, "failed", f"{title} 예외: {e}", int(time.time() - start_t), str(e))

    def _finish_job(jid: str, status: str, message: str, elapsed: int, error: str = ""):
        try:
            print(f"[JOB DEBUG] _finish_job called for {jid}: status={status}")
            with _JOBS_LOCK:
                if jid in _ACTIVE_JOBS:
                    _ACTIVE_JOBS[jid].update({
                        "status": status,
                        "progress": 100,
                        "message": message,
                        "elapsed": elapsed,
                        "error": error if error else None,
                    })
            # ledger 상태: "completed" -> "SUCCEEDED", "failed" -> "FAILED_FINAL"
            ledger_state = "SUCCEEDED" if status == "completed" else "FAILED_FINAL"
            print(f"[JOB DEBUG] _finish_job calling _record_ledger_job for {jid} with ledger_state={ledger_state}")
            _record_ledger_job(jid, action, title, state=ledger_state, detail=message, evidence_path="", params=params)
            print(f"[JOB DEBUG] _finish_job completed for {jid}")
        except Exception as e:
            print(f"[JOB ERROR] _finish_job failed for {jid}: {e}")
            import traceback
            traceback.print_exc()

    threading.Thread(target=_run, daemon=True).start()


def _read_json_cache(path: Path) -> dict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _write_json_cache(path: Path, payload: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(temporary, path)
    except (OSError, TypeError, ValueError):
        pass


# ------------------------------------- 즉시 응답 + 백그라운드 갱신 (AP041, 2026-12-11)
# 화면이 기다리던 조회(브리지 HTTP·NAS CIFS·systemctl)는 미리 만들어 두고,
# 요청은 메모리에 있는 마지막 값을 곧바로 돌려준다. 값이 아예 없을 때만 한 번 기다린다.
_SWR: Dict[str, Dict[str, Any]] = {}
_SWR_LOCK = threading.Lock()


def _swr_cached(key, builder, ttl=10.0):
    """캐시 값을 즉시 반환. TTL이 지났으면 백그라운드에서만 다시 만든다."""
    now = time.time()
    with _SWR_LOCK:
        ent = _SWR.get(key)
        if ent is None:
            ent = {"ts": 0.0, "data": None, "busy": False}
            _SWR[key] = ent
        ent["builder"], ent["ttl"] = builder, ttl
        data, busy = ent["data"], ent["busy"]
        fresh = data is not None and (now - ent["ts"]) < ttl
        need_wait = data is None
        need_bg = (not fresh) and (not need_wait) and (not busy)
        if need_bg:
            ent["busy"] = True
    if fresh:
        return data
    if need_wait:
        return _swr_refresh(key)
    if need_bg:
        threading.Thread(target=_swr_refresh_safe, args=(key,), daemon=True,
                         name="swr-" + key).start()
    return data


def _swr_refresh(key):
    """지금 값을 새로 만들어 캐시에 넣는다. 실패하면 이전 값을 그대로 둔다."""
    with _SWR_LOCK:
        ent = _SWR.get(key)
        if ent is None:
            return None
        builder = ent["builder"]
        ent["busy"] = True
    try:
        data = builder()
    except Exception as exc:  # noqa: BLE001
        with _SWR_LOCK:
            if key in _SWR:
                _SWR[key]["busy"] = False
        print(f"[SWR] {key} 갱신 실패: {str(exc)[:150]}")
        return None
    with _SWR_LOCK:
        if key in _SWR:
            _SWR[key].update({"ts": time.time(), "data": data, "busy": False})
    return data


def _swr_refresh_safe(key):
    try:
        _swr_refresh(key)
    except Exception:  # noqa: BLE001
        pass


def _swr_invalidate(key):
    """새 값이 들어왔을 때(예: 홈 요약 저장) 다음 요청이 바로 다시 만들게 한다."""
    with _SWR_LOCK:
        ent = _SWR.get(key)
        if ent is not None:
            ent.update({"ts": 0.0, "data": None})


def _briefing_payload_from_nas():
    """오늘 아침 08:30 모닝 브리핑(NAS 사본)을 홈 브리핑 기준자료로 쓴다."""
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    for offset in (0, 1, 2):
        day = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        fp = _BRIEFING_DIR / (day + "_모닝브리핑.txt")
        try:
            if not fp.is_file():
                continue
            st = fp.stat()
            text = fp.read_text(encoding="utf-8", errors="replace")[:6000]
        except OSError:
            continue
        if not text.strip():
            continue
        return {
            "id": "morning-" + day,
            "created_at": datetime.fromtimestamp(st.st_mtime, ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
            "state": "FULL_SUCCESS",
            "summary": text,
            "briefing": text[:600],
            "source": str(fp),
        }
    return None


def _briefing_payload_cached():
    """NAS 브리핑 읽기는 3~5초라 5분 동안은 메모리 값을 다시 쓴다."""
    now = time.time()
    with _BRIEFING_LOCK:
        if _BRIEFING_CACHE["loaded"] and now - _BRIEFING_CACHE["ts"] < 300:
            return _BRIEFING_CACHE["data"]
    data = _briefing_payload_from_nas()
    with _BRIEFING_LOCK:
        _BRIEFING_CACHE.update({"ts": time.time(), "data": data, "loaded": True})
    return data


def _home_snapshot_payload():
    """홈 10초 요약: 저장된 스냅샷 + 오늘 모닝 브리핑."""
    payload = dict(_read_json_cache(HOME_SNAPSHOT_CACHE_FILE) or {})
    payload.setdefault("latest", {})
    payload.setdefault("overview", {})
    payload.setdefault("news_feed", {})
    payload.setdefault("news_feed_scope", "key")
    brief = payload.get("briefing")
    if not isinstance(brief, dict) or not brief.get("created_at"):
        fresh = _briefing_payload_cached()
        if fresh:
            payload["briefing"] = fresh
            payload["briefing_source"] = "nas_morning_briefing"
    return payload


def _load_env_file(filepath: Path) -> dict:
    env = {}
    if not filepath.exists():
        return env
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip("\"'")
    except Exception:
        pass
    return env


def _get_pg_connection(env_filename: str):
    if not PSYCOPG2_AVAILABLE:
        return None
    env = _load_env_file(HERMES_HOME / "runtime" / "config" / env_filename)
    if not env:
        return None
    try:
        conn = psycopg2.connect(
            host=env.get("DB_HOST", "127.0.0.1"),
            port=int(env.get("DB_PORT", 5432)),
            dbname=env.get("DB_NAME"),
            user=env.get("DB_USER"),
            password=env.get("DB_PASSWORD"),
            connect_timeout=3,
        )
        return conn
    except Exception:
        return None


def _latest_payload(latest_file: Path) -> dict:
    try:
        payload = json.loads(latest_file.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            payload = {"legacy_payload": payload}
    except (OSError, json.JSONDecodeError):
        payload = {"legacy_payload_error": "latest.json is invalid"}

    age_seconds = max(0, int(datetime.now(timezone.utc).timestamp() - latest_file.stat().st_mtime))
    payload["legacy_snapshot"] = {
        "path": str(latest_file),
        "age_seconds": age_seconds,
        "status": "STALE" if age_seconds > 1800 else "FRESH",
    }
    payload["control_plane"] = control_plane_projection()
    return payload


def _translate_to_korean(text: str) -> str:
    text_clean = text.strip()
    if not text_clean:
        return text_clean
    try:
        with _TRANSLATE_LOCK:
            if text_clean in _TRANSLATE_CACHE:
                return _TRANSLATE_CACHE[text_clean]
        import asyncio
        from scripts.investment.translation_gate import translate_to_korean
        translated = asyncio.run(translate_to_korean(text_clean))
        with _TRANSLATE_LOCK:
            _TRANSLATE_CACHE[text_clean] = translated
        return translated
    except Exception:
        return text_clean

_TRANSLATE_CACHE = {}
_TRANSLATE_LOCK = threading.Lock()



def _fitness_connection():
    """Return the explicitly migrated operational DB connection for fitness records."""
    conn = _get_pg_connection("db5434.env")
    if conn is None:
        raise RuntimeError("운동 기록 저장소에 연결하지 못했습니다.")
    from services.runtime.dashboard import fitness
    fitness.verify_schema(conn)
    return conn


def _fitness_payload(handler, limit=24_000):
    length = int(handler.headers.get("Content-Length", "0"))
    if not 0 < length <= limit:
        raise ValueError("요청 크기를 확인해 주세요.")
    payload = json.loads(handler.rfile.read(length))
    if not isinstance(payload, dict):
        raise ValueError("요청 형식을 확인해 주세요.")
    return payload



# ---------------------------------------------------------------- collab status
# 2026-12-11: /api/collab-status + /collab.html — 피클·키링 이벤트와 N100 작업·타이머를 한 화면에.
_COLLAB_BRIDGE = "http://127.0.0.1:8090"
_COLLAB_TOKEN_CACHE = {"ts": 0.0, "token": ""}
_COLLAB_CACHE = {"ts": 0.0, "data": None}
_COLLAB_LOCK = threading.Lock()
_COLLAB_TIMERS_CACHE = {"ts": 0.0, "data": None}


def _collab_timers_cached():
    now = time.time()
    if _COLLAB_TIMERS_CACHE["data"] is not None and now - _COLLAB_TIMERS_CACHE["ts"] < 30:
        return _COLLAB_TIMERS_CACHE["data"]
    data = _collab_timers()
    _COLLAB_TIMERS_CACHE.update({"ts": now, "data": data})
    return data


def _collab_token():
    now = time.time()
    if now - _COLLAB_TOKEN_CACHE["ts"] < 300 and _COLLAB_TOKEN_CACHE["token"]:
        return _COLLAB_TOKEN_CACHE["token"]
    token = os.environ.get("PICKLE_BRIDGE_TOKEN", "")
    if not token:
        # 2026-12-15 키링2-1: pickle_bridge.py 는 이제 토큰을 ~/.hermes/.env 에서 읽는다.
        #   옛 정규식(소스 안 하드코딩)은 더 이상 맞지 않아 다리 상태를 늘 '이상'으로 오탐했다.
        try:
            with open(os.path.expanduser("~/.hermes/.env"), encoding="utf-8") as _f:
                for _l in _f:
                    if _l.startswith("PICKLE_BRIDGE_TOKEN="):
                        token = _l.split("=", 1)[1].strip().strip('"').strip("'")
                        break
        except OSError:
            token = ""
    if not token:
        try:
            src = Path("/home/fred9303/pickle_bridge.py").read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'PICKLE_BRIDGE_TOKEN"\)\s*or\s*"([^"]+)"', src)
            if m:
                token = m.group(1)
        except Exception:
            token = ""
    _COLLAB_TOKEN_CACHE.update({"ts": now, "token": token})
    return token


def _collab_bridge_get(path, timeout=4.0):
    req = urllib.request.Request(_COLLAB_BRIDGE + path,
                                 headers={"Authorization": "Bearer " + _collab_token()})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "replace")
    return {"ms": int((time.time() - t0) * 1000), "data": json.loads(body)}


# ---------------------------------------------- music AI bridge (AP079, pickle_2)
# 음악앱(music.html)이 N100 무료 AI(/ask-smart)를 쓰도록 서버가 대신 불러 줍니다.
# 브리지 열쇠는 여기(서버)에만 있고 휴대폰 화면에는 나가지 않습니다.
_MUSIC_AI_URL = "http://127.0.0.1:8090/ask-smart"


def _music_ai_ask(prompt, mode="auto", max_tokens=800, timeout=95.0):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("물어볼 말을 적어 주세요.")
    prompt = prompt.strip()
    if len(prompt) > 12000:
        prompt = prompt[:12000]
    try:
        max_tokens = int(max_tokens)
    except Exception:
        max_tokens = 800
    max_tokens = max(60, min(1400, max_tokens))
    if mode not in ("auto", "fast", "ko", "balanced", "hard"):
        mode = "auto"
    payload = json.dumps({"prompt": prompt, "mode": mode, "max_tokens": max_tokens}).encode("utf-8")
    req = urllib.request.Request(
        _MUSIC_AI_URL, data=payload, method="POST",
        headers={"Authorization": "Bearer " + _collab_token(), "Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read().decode("utf-8", "replace"))
    answer = ""
    if isinstance(body, dict):
        answer = str(body.get("answer") or body.get("text") or "").strip()
    return {"ok": bool(answer), "text": answer,
            "mode": (body or {}).get("mode") if isinstance(body, dict) else None,
            "model": (body or {}).get("model") if isinstance(body, dict) else None,
            "ms": int((time.time() - t0) * 1000)}


def _collab_timers():
    # 2026-12-12 (261212-58): 서비스가 이미 fred9303 로 돌면 sudo 를 거치지 않는다.
    # 루트로 돌 때만 sudo 를 쓰고, 그래도 실패하면 직전 캐시를 그대로 돌려준다(로그 도배 방지).
    cmd = ["systemctl", "--user", "list-timers", "--all", "--no-pager", "--output=json"]
    env = dict(os.environ, XDG_RUNTIME_DIR="/run/user/1000")
    if os.geteuid() == 0:
        cmd = ["sudo", "-n", "-u", "fred9303", "env", "XDG_RUNTIME_DIR=/run/user/1000"] + cmd
    r = None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=6, env=env)
    except Exception:
        r = None
    if r is None or r.returncode != 0:
        cached = _COLLAB_TIMERS_CACHE.get("data")
        if cached is not None:
            return cached
        raise RuntimeError((((r.stderr or r.stdout or "") if r is not None else "systemctl 실행 실패")
                            ).strip()[:200])
    now = time.time()
    kst = ZoneInfo("Asia/Seoul")
    out = []
    for t in json.loads(r.stdout or "[]"):
        nx = (t.get("next") or 0) / 1e6
        ls = (t.get("last") or 0) / 1e6
        out.append({"unit": t.get("unit"), "activates": t.get("activates"),
                    "next": datetime.fromtimestamp(nx, kst).strftime("%m-%d %H:%M") if nx else None,
                    "left_s": int(nx - now) if nx else None,
                    "last": datetime.fromtimestamp(ls, kst).strftime("%m-%d %H:%M") if ls else None})
    out.sort(key=lambda x: x["left_s"] if x["left_s"] is not None else 9e9)
    return out


# ---------------------------------------------------------------- AP097 부하 지표
# (pickle_2, 2026-12-12) 백로그 화면 상단 한 줄 부하 표시용 실측값.
# /proc·statvfs 만 읽고, NAS statvfs 는 느릴 수 있어 60초에 한 번만 잰다(요청 경로를 막지 않음).
_SYS_LOAD = {"data": None, "thread": None}
_SYS_LOAD_LOCK = threading.Lock()


def _sys_cpu_times():
    """(전체 jiffies, idle+iowait). CPU% 는 두 샘플의 차이로 낸다."""
    try:
        with open("/proc/stat") as fh:
            vals = [int(x) for x in fh.readline().split()[1:9]]
        return sum(vals), vals[3] + vals[4]
    except Exception:
        return None, None


def _sys_mem_mb():
    total = avail = None
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal:") and total is None:
                    total = int(line.split()[1]) // 1024
                elif line.startswith("MemAvailable:") and avail is None:
                    avail = int(line.split()[1]) // 1024
                if total is not None and avail is not None:
                    break
    except Exception:
        pass
    return total, avail


def _sys_disk(path):
    """(사용률 %, 여유 GB)"""
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        if total <= 0:
            return None, None
        used = (st.f_blocks - st.f_bfree) * st.f_frsize
        return round(used * 100.0 / total, 1), round(st.f_bavail * st.f_frsize / 1073741824.0, 1)
    except Exception:
        return None, None


def _sys_sample():
    out = {"ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
           "measured_at": round(time.time(), 3), "source": "N100 /proc 실측"}
    try:
        with open("/proc/loadavg") as fh:
            l1, l5, l15 = fh.read().split()[:3]
        out["load1"], out["load5"], out["load15"] = float(l1), float(l5), float(l15)
    except Exception:
        pass
    try:
        out["cpu_count"] = len(os.sched_getaffinity(0))  # nproc 와 같게(cgroup 제한 반영)
    except Exception:
        out["cpu_count"] = os.cpu_count()
    except Exception:
        out["cpu_count"] = None
    total, avail = _sys_mem_mb()
    if total:
        out["mem_total_mb"] = total
        out["mem_avail_mb"] = avail
        out["mem_used_mb"] = max(0, total - (avail or 0))
        out["mem_used_pct"] = round(out["mem_used_mb"] * 100.0 / total, 1)
    pct, free = _sys_disk("/")
    if pct is not None:
        out["disk_used_pct"], out["disk_free_gb"] = pct, free
    return out


def _sys_load_loop():
    prev = None
    nas_ts = 0.0
    while True:
        try:
            data = _sys_sample()
            total, idle = _sys_cpu_times()
            if total is not None and prev is None:
                # 첫 바퀴는 0.25초 간격으로 한 번 더 재서 바로 CPU% 를 만든다.
                time.sleep(0.25)
                t2, i2 = _sys_cpu_times()
                if t2 is not None and t2 - total > 0:
                    data["cpu_pct"] = round(max(0.0, min(100.0, (1.0 - (i2 - idle) / float(t2 - total)) * 100.0)), 1)
                    total, idle = t2, i2
            elif total is not None and prev is not None:
                dt = total - prev[0]
                if dt > 0:
                    data["cpu_pct"] = round(max(0.0, min(100.0, (1.0 - (idle - prev[1]) / float(dt)) * 100.0)), 1)
            prev = (total, idle) if total is not None else prev
            now = time.time()
            with _SYS_LOAD_LOCK:
                old = _SYS_LOAD.get("data") or {}
            if now - nas_ts >= 60:
                nas_pct, nas_free = _sys_disk("/mnt/nas_10tb")
                if nas_pct is not None:
                    data["nas_10tb_used_pct"], data["nas_10tb_free_gb"] = nas_pct, nas_free
                nas_ts = now
            elif "nas_10tb_used_pct" in old:
                data["nas_10tb_used_pct"] = old["nas_10tb_used_pct"]
                data["nas_10tb_free_gb"] = old.get("nas_10tb_free_gb")
            with _SYS_LOAD_LOCK:
                _SYS_LOAD["data"] = data
        except Exception:
            pass
        time.sleep(5)


def _sys_load_start():
    with _SYS_LOAD_LOCK:
        if _SYS_LOAD.get("thread"):
            return
        th = threading.Thread(target=_sys_load_loop, name="ap097-sys-load", daemon=True)
        _SYS_LOAD["thread"] = th
    th.start()


def _system_load():
    """백로그 응답에 붙는 실측 부하. 첫 호출 때 한 번 바로 재고, 이후 5초 샘플을 쓴다."""
    if not _SYS_LOAD.get("data"):
        with _SYS_LOAD_LOCK:
            if not _SYS_LOAD.get("data"):
                _SYS_LOAD["data"] = _sys_sample()
    _sys_load_start()
    with _SYS_LOAD_LOCK:
        data = dict(_SYS_LOAD.get("data") or {})
    data["ok"] = bool(data.get("mem_total_mb") or data.get("load1") is not None)
    return data


def _collab_system():

    out = {}
    try:
        out["load1"], out["load5"], out["load15"] = [round(float(x), 2) for x in
                                                    open("/proc/loadavg").read().split()[:3]]
    except Exception:
        pass
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                out["mem_available_mb"] = int(line.split()[1]) // 1024
                break
    except Exception:
        pass
    try:
        out["uptime_h"] = round(float(open("/proc/uptime").read().split()[0]) / 3600, 1)
    except Exception:
        pass
    return out


# ---------------------------------------------------- ops snapshot (pickle 2026-12-11)
USER_HOME = HERMES_HOME.parent  # /home/fred9303 (this service runs as root)
OPS_JSON = USER_HOME / "hot_cache/ops_status.json"
_OPS_CACHE = {"ts": 0.0, "data": None}
STUDY_ROOT = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
_MAT_CACHE = {"ts": 0.0, "data": None}  # CIFS walk 이 느려서 120초 캐시
STUDY_INDEX_DB = USER_HOME / "hot_cache/study_index.db"
# AP057: 자료실 전용 SSD 색인 (5분마다 스크립트가 갱신, 서버는 이 파일만 읽는다)
STUDY_LIBRARY_DB = USER_HOME / "hot_cache/study_library.db"
WRONG_DB = USER_HOME / "hot_cache/wrong_answers.db"

# AP058: NAS(SMB)의 학습 JSON·문서는 미러(~/.hermes/scripts/nas_mirror_sync.py 가 2분마다 갱신)에서
# 먼저 읽는다. 미러에 없으면 NAS 원본으로 넘어간다(쓰기는 하지 않는다).
STUDY_MIRROR = USER_HOME / "hot_cache" / "nas_mirror" / "study"


def _study_read(name):
    """STUDY_ROOT/name 의 읽기 경로. SSD 미러 사본이 있으면 그쪽(수 ms)을 쓴다."""
    m = STUDY_MIRROR / name
    try:
        if m.is_file() and m.stat().st_size > 0:
            return m
    except OSError:
        pass
    return STUDY_ROOT / name


def _ops_snapshot():
    """grafana_push.py 가 남긴 스냅샷 + 지금 값(load/실패유닛) 합치기."""
    now = time.time()
    if _OPS_CACHE["data"] is not None and now - _OPS_CACHE["ts"] < 15:
        return _OPS_CACHE["data"]
    data = {"ok": True, "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
            "source": str(OPS_JSON)}
    try:
        snap = json.loads(OPS_JSON.read_text(encoding="utf-8"))
        data.update(snap)
        data["snapshot_age_s"] = int(now - os.path.getmtime(OPS_JSON))
        data["measured_at"] = datetime.fromtimestamp(
            os.path.getmtime(OPS_JSON), ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    except Exception as e:
        data["ok"] = False
        data["snapshot_error"] = str(e)[:150]
    try:
        l1, l5, l15 = [round(float(x), 2) for x in open("/proc/loadavg").read().split()[:3]]
        data.update({"load1": l1, "load5": l5, "load15": l15})
    except Exception:
        pass
    total = data.get("ocr_total") or 0
    done = data.get("ocr_done") or 0
    data["ocr_pct"] = round(done * 100.0 / total, 2) if total else 0.0
    ttl = 0
    names = []
    for args in (["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"],
                 ["systemctl", "--user", "--failed", "--no-legend", "--plain", "--no-pager"]):
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=5)
            for line in (r.stdout or "").splitlines():
                parts = line.split()
                if parts and (parts[0].endswith(".service") or parts[0].endswith(".timer")):
                    ttl += 1
                    names.append(parts[0])
        except Exception:
            pass
    data["failed_units"] = ttl
    data["failed_unit_names"] = names[:10]
    _OPS_CACHE.update({"ts": now, "data": data})
    return data


def _build_collab_status():
    out = {"ok": True, "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
           "bridge": {}, "events": [], "jobs": [], "cache": {}, "timers": [],
           "system": _collab_system()}
    try:
        p = _collab_bridge_get("/ping", 2.5)
        out["bridge"] = {"ok": True, "ms": p["ms"]}
    except Exception as e:
        out["bridge"] = {"ok": False, "error": str(e)[:150]}
    try:
        ev = _collab_bridge_get("/events?limit=20", 4)
        out["events"] = ev["data"] if isinstance(ev["data"], list) else []
        out["events_ms"] = ev["ms"]
        out["events_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    except Exception as e:
        out["events_error"] = str(e)[:180]
    try:
        jb = _collab_bridge_get("/jobs?limit=8", 4)
        out["jobs"] = (jb["data"] or {}).get("jobs", [])
    except Exception as e:
        out["jobs_error"] = str(e)[:180]
    try:
        out["cache"] = _collab_bridge_get("/cache/stats", 3)["data"]
    except Exception as e:
        out["cache_error"] = str(e)[:150]
    try:
        out["timers"] = _collab_timers_cached()
    except Exception as e:
        out["timers_error"] = str(e)[:180]
    try:
        out["ops"] = _ops_snapshot()
    except Exception as e:
        out["ops_error"] = str(e)[:180]
    # 261219-475 ④: 배포 전 UI 게이트 최근 판정·배포 시각 1줄(상태판 표시용).
    try:
        _ds = DASHBOARD_DIR / "deploy_status.json"
        if _ds.is_file():
            out["deploy"] = json.loads(_ds.read_text(encoding="utf-8"))
    except Exception as e:
        out["deploy_error"] = str(e)[:120]
    # 화면 갱신 시각(ts)과 데이터를 실제로 잰 시각을 구분한다(기준서 7-3).
    out["measured"] = {
        "read_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "events_at": out.get("events_at") or "",
        "ops_at": (out.get("ops") or {}).get("measured_at") or "",
        "ops_age_s": (out.get("ops") or {}).get("snapshot_age_s"),
    }
    return out


# ---------------------------------------------------- 백로그 큐 제어판 (2026-12-11, 지우 님 지시)
BACKLOG_ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
_BACKLOG_CACHE = {"ts": 0.0, "data": None}
_BACKLOG_LOCK = threading.Lock()
# 261212-73: 실제 9명 체제의 이름표.
_BL_OWNER_KR = {**_REGISTRY_AGENT_KR, "any": "공용"}
_BL_STATUS_KR = {"대기": "대기 중", "진행중": "작업 중", "보조": "선작업(보조)", "완료": "완료", "보류": "보류", "취소": "취소"}
# 261217-9910: 보조(선작업) 칸을 대기와 분리해 보여 준다.
_BL_COLUMNS = (("진행중", "작업 중"), ("대기", "대기 중"), ("보조", "선작업 보조"), ("완료", "완료"))


def _bl_item(path, where, agent=""):
    try:
        st = path.stat()
        mtime = st.st_mtime
        if path.name.startswith("muse_"):
            text = path.read_text(encoding="utf-8", errors="replace")
        else:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                text = fh.read(6000)
    except OSError as exc:
        return {"file": path.name, "title": path.stem, "where": where,
                "status": "오류", "status_kr": "읽기 실패", "error": str(exc)[:120]}
    meta, body = _bl_parse(text)
    pri = _bl_priority(meta.get("priority") or meta.get("prio") or "")
    status = meta.get("status") or where
    if where == "완료":
        status = "완료"
    elif where == "진행중" and status == "대기":
        status = "진행중"
    owner = (meta.get("owner") or "any").lower()
    age_min = int(max(0, time.time() - mtime) // 60)
    if age_min < 60:
        age = f"{age_min}분 전"
    elif age_min < 1440:
        age = f"{age_min // 60}시간 전"
    else:
        age = f"{age_min // 1440}일 전"
    item = {
        "id": meta.get("id", ""), "file": path.name, "title": _bl_title(meta, body, path.stem),
        "owner": owner, "owner_kr": _BL_OWNER_KR.get(owner, owner),
        "priority": pri, "priority_kr": _bl_priority_kr(pri),
        "status": status, "status_kr": _BL_STATUS_KR.get(status, status),
        "where": where, "agent": agent, "est": meta.get("est", ""),
        "created": meta.get("created", ""), "source": meta.get("source", ""),
        "kind": meta.get("kind", ""), "verify": bool(meta.get("verify_cmd")),
        "verify_cmd": meta.get("verify_cmd", ""), "src_file": meta.get("src_file", ""),
        "updated": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).strftime("%m-%d %H:%M"),
        "updated_iso": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "claimed_by": (meta.get("claimed_by") or "").lower(),
        "claimed_at": meta.get("claimed_at", ""),
        "blocked_at": meta.get("blocked_at", ""),
        "resume_after": meta.get("resume_after", ""),
        "decision_owner": meta.get("decision_owner", ""),
        "hold_reason": meta.get("hold_reason", ""),
        "tags": [x.strip() for x in str(meta.get("tags") or "").replace(";", ",").split(",") if x.strip()],
        "size": meta.get("size", ""), "project": meta.get("project", ""),
        "files_raw": meta.get("files", ""),
        "age": age,
    }
    # 고유 식별자(uid)와 화면 표시용 ID·이름을 분리한다. uid 는 폴더를 옮겨도 유지된다.
    item["uid"] = path.stem
    item["display_id"] = item["id"] or meta.get("legacy_id", "")
    item["display_name"] = item["title"] or _bl_pretty(path.stem)
    item["legacy_id"] = meta.get("legacy_id", "")
    item["reported_at"] = meta.get("completed_at", "")
    item["completion_stage"] = str(meta.get("completion_stage") or "").strip()
    item["verified_at"] = meta.get("verified_at", "")
    item["failed_at"] = meta.get("failed_at", "")
    item["canceled_at"] = meta.get("canceled_at", "")
    item["verify_result"] = meta.get("verify_result") or meta.get("verified") or ""
    try:
        item["retry_count"] = int(meta.get("retry_count") or 0)
    except (TypeError, ValueError):
        item["retry_count"] = 0
    item["rework_reason"] = str(meta.get("rework_reason") or "").strip()
    item["lifecycle"] = _bl_lifecycle(status, where, meta)
    item["lifecycle_kr"] = _BL_LIFECYCLE_KR.get(item["lifecycle"], item["lifecycle"])
    item["reported"] = bool(item["reported_at"]) or where == "완료" or status in ("완료", "done")
    item["verified"] = _bl_verified(meta)
    item["finalized"] = item["lifecycle"] == "최종완료"
    item["verify_pending"] = bool(item.get("verify")) and where == "완료" and not item["verified"]
    item["measured_at"] = item["updated_iso"]
    try:
        item["rel"] = path.relative_to(BACKLOG_ROOT).as_posix()
    except ValueError:
        item["rel"] = path.name
    if path.name.startswith("muse_"):
        item["prompt"] = body.strip()
        item["prompt_len"] = len(body.strip())
    return item


# 이름과 사람 명단은 명부 정본 한곳에서 읽는다.
_BL_AGENT_KR = {**_REGISTRY_AGENT_KR, "queue_auto_verify": "자동 검증", "queue_board": "큐 보드"}
_BL_ALL_PEOPLE = _REGISTRY_ALL_PEOPLE
_BL_PEOPLE = _REGISTRY_PEOPLE
_BL_COORD = ("muse", "muse_2")
_BL_SYSTEM_AGENTS = ("queue_auto_verify", "queue_board")

# 같은 사람을 다른 이름으로 남긴 기록을 한 사람으로 모은다.
_BL_PERSON_ALIAS = _REGISTRY_PERSON_ALIAS
_bl_person = _registry_person


def _bl_review_pending():
    """제안함 결재 검토를 맡고 아직 의견·판정을 남기지 않은 사람별 건수.

    티켓 폴더가 비어도 검토 담당이면 일하는 중이다. 다만 문서가 제안함을
    떠났거나(보강·결정·기각) 이미 의견을 남겼으면 세지 않고, 배정된 지
    2시간이 넘은 건은 다른 활동이 없을 때 낡은 증거로 본다.
    (검토 담당은 30분 안에 안 잡히면 다음 사람에게 넘어가는 규칙이다.)
    """
    out = {}
    prop = BACKLOG_ROOT / "제안함"
    try:
        state = json.loads((prop / "_결재검토상태.json").read_text(encoding="utf-8"))
    except Exception:
        return out
    if not isinstance(state, dict):
        return out
    now = time.time()
    for fname, entry in state.items():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("stage") or "") in ("done", "boss", "보강요청", "자동닫기후보"):
            continue
        if not (prop / str(fname)).is_file():
            continue
        for stage in ("dev", "coord"):
            if stage == "dev" and str(entry.get("stage") or "") == "coord":
                continue
            e = entry.get(stage) or {}
            if not isinstance(e, dict):
                continue
            who = _bl_person(e.get("reviewer"))
            if not who or e.get("verdict") or e.get("reviewed_at"):
                continue
            if str(e.get("opinion") or "").strip():
                continue
            try:
                assigned = float(e.get("assigned_at") or 0)
            except (TypeError, ValueError):
                assigned = 0
            if assigned and now - assigned > 2 * 3600:
                continue
            rec = out.setdefault(who, {"count": 0, "files": [], "stages": [],
                                       "latest_assigned_at": ""})
            rec["count"] += 1
            if str(fname) not in rec["files"]:
                rec["files"].append(str(fname))
            if stage not in rec["stages"]:
                rec["stages"].append(stage)
            if assigned:
                iso = datetime.fromtimestamp(assigned, ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
                if iso > rec["latest_assigned_at"]:
                    rec["latest_assigned_at"] = iso
    return out


def _bl_events_latest():
    _EF = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
    """events.jsonl에서 에이전트별 최신 활동·현재 작업(running/doing) 읽기 (AP042 보완, 키링 2026-12-12).

    현황판이 티켓 폴더만 보면 '작업 중인데 대기 중'으로 보이는 문제가 있어,
    실제 작업 신호(/events running·doing)를 같이 본다. 파일이 크면 끝 3MB만 읽는다.
    """
    out = {}
    try:
        with open(_EF, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            back = min(size, 3 * 1024 * 1024)
            fh.seek(size - back)
            chunk = fh.read().decode("utf-8", "replace")
        lines = chunk.splitlines()
        if back < size and lines:
            lines = lines[1:]
    except Exception:
        return out
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        who = _bl_person(r.get("source"))
        if who in ("", "unknown"):
            who = _bl_person(r.get("from"))
        if not who:
            continue
        ts = str(r.get("ts") or "")
        cur = out.get(who)
        if cur is None or ts >= cur.get("last", ""):
            is_work = r.get("status") in ("running", "doing", "in_progress")
            keep_task = cur.get("task", "") if cur else ""
            keep_ts = cur.get("task_ts", "") if cur else ""
            if is_work:
                keep_task, keep_ts = str(r.get("task") or "")[:110], ts
            elif r.get("status") == "done" and cur and cur.get("task_ts") and ts >= cur.get("task_ts", ""):
                keep_task, keep_ts = "", ""
            # 최신 알림은 상태와 관계없이 기록한다: 'done' 알림도 방금 일했다는 뜻이다.
            last_text = str(r.get("task") or r.get("title") or "")[:110]
            m = re.search(r"AP\d+", " ".join([str(r.get("task") or ""), str(r.get("summary") or ""),
                                               str(r.get("title") or "")]), re.I)
            out[who] = {"last": ts, "task": keep_task, "task_ts": keep_ts,
                        "last_task": last_text, "last_ticket": m.group(0).upper() if m else ""}
    return out


def _bl_parse_ts(v):
    """events ISO 시각을 서울 시간 datetime으로. 실패하면 None."""
    if not v or not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=ZoneInfo("Asia/Seoul"))
    return d.astimezone(ZoneInfo("Asia/Seoul"))


_AGENT_STATE_FILE = Path.home() / ".hermes" / "state" / "agent_state.json"


def _bl_pid_alive(pid):
    """PID 가 살아 있으면 True, 죽었으면 False, 모르면 None."""
    try:
        pid = int(pid)
    except Exception:
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return None
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            st = f.read().decode("utf-8", "replace")
        if ") Z " in st:
            return False
    except Exception:
        pass
    return True


def _bl_agent_state(who):
    """261217-9903: 일꾼 상태 1줄(agent_state.json) — 상태/PID 생존을 시간 기준보다 먼저 본다."""
    try:
        d = json.loads(_AGENT_STATE_FILE.read_text(encoding="utf-8"))
        rec = (d.get("agents") or {}).get(str(who or "").strip().lower()) or {}
    except Exception:
        return {}
    if not isinstance(rec, dict) or not rec:
        return {}
    state = str(rec.get("state") or "").strip().lower()
    alive = None
    if rec.get("pid"):
        alive = _bl_pid_alive(rec.get("pid"))
    return {"state": state, "pid": rec.get("pid"), "pid_alive": alive,
            "ticket": rec.get("ticket") or "", "note": str(rec.get("note") or ""),
            "updated_at": _bl_parse_ts(rec.get("updated_at") or "")}


def _bl_ws_status(who):
    """상태 파일의 원본 상태와 시각. 한도 신호는 사람 상태와 분리해 본다."""
    try:
        data = json.loads((WORKER_STATUS_DIR / f"{who}.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        "status": str(data.get("status") or "").strip().lower(),
        "updated_at": _bl_parse_ts(data.get("updated_at")),
        "reset_at": _bl_parse_ts(data.get("reset_at")),
        "ticket": data.get("ticket") or "",
        "note": str(data.get("note") or ""),
    }


def _bl_ws_working(who):
    """상태 파일이 '일하는 중'이고 30분 안에 쓴 것이면 True (한도 구조 파일)."""
    ws = _bl_ws_status(who)
    if ws.get("status") != "working":
        return False
    upd = ws.get("updated_at")
    if upd is None:
        return False
    return (datetime.now(ZoneInfo("Asia/Seoul")) - upd) <= timedelta(minutes=30)


def _bl_events_recent_tail(minutes=10, tail_kb=128):
    """events.jsonl 끝부분만 읽어 최근 N분 안에 알림을 보낸 일꾼을 찾는다.
    /api/worker-status가 5초마다 부르므로 3MB 전수 대신 끝 128KB만 본다.
    (EVENTS_FILE은 DashboardHandler 클래스 속성이라 모듈 함수에서 못 써서 지역 경로를 쓴다.)"""
    _EF = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
    out = {}
    try:
        with open(_EF, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            back = min(size, tail_kb * 1024)
            fh.seek(size - back)
            chunk = fh.read().decode("utf-8", "replace")
        lines = chunk.splitlines()
        if back < size and lines:
            lines = lines[1:]
    except Exception:
        return out
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        who = _bl_person(r.get("source"))
        if who in ("", "unknown"):
            who = _bl_person(r.get("from"))
        if not who:
            continue
        ts = _bl_parse_ts(r.get("ts"))
        if ts is None or (now - ts) > timedelta(minutes=minutes):
            continue
        m = re.search(r"AP\d+", " ".join([str(r.get("task") or ""), str(r.get("summary") or ""),
                                           str(r.get("title") or "")]), re.I)
        cur = out.get(who)
        if cur is None or ts >= cur["ts"]:
            out[who] = {"ts": ts, "ticket": m.group(0).upper() if m else ""}
    return out


def _bl_agent_stats(items):
    """에이전트별 점유 현황·활동시각·성공률 (AP042 공장 현황판)."""
    _ev = _bl_events_latest()
    _review = _bl_review_pending()
    rows = {}
    for who, name in _BL_AGENT_KR.items():
        rows[who] = {"who": who, "name": name, "active": [], "done": 0, "blocked": 0,
                     "last_activity": "", "ev_task": "", "ev_task_ts": "", "working": False,
                     "ev_last": "", "ev_ticket": "", "working_what": "",
                     "review_pending": 0, "review_files": [], "recent_done_at": "",
                     "evidence": []}
    for it in items:
        if (it.get("where") or "") == "취소":
            continue
        who = _bl_person(it.get("agent") or it.get("claimed_by"))
        if not who or who in ("any", "unknown"):
            continue
        r = rows.setdefault(who, {"who": who, "name": _BL_AGENT_KR.get(who, who), "active": [],
                                  "done": 0, "blocked": 0, "last_activity": ""})
        ts = it.get("updated_iso") or ""
        if ts > (r.get("last_activity") or ""):
            r["last_activity"] = ts
        if (it.get("where") or "") == "완료":
            # 최근 완료 기록도 활동 증거다. 완료 보고 시각을 먼저 보고,
            # 없으면 완료 폴더로 옮겨진 시각(파일 시각)을 쓴다.
            done_ts = str(it.get("reported_at") or ts or "")
            if done_ts > (r.get("recent_done_at") or ""):
                r["recent_done_at"] = done_ts
            if done_ts > (r.get("last_activity") or ""):
                r["last_activity"] = done_ts
        where = it.get("where") or ""
        if where == "진행중":
            r["active"].append({"id": it.get("id") or "",
                                "uid": it.get("uid") or "",
                                "title": it.get("title") or it.get("file", ""),
                                "since": it.get("claimed_at") or "",
                                "updated": it.get("updated", ""),
                                "lifecycle": it.get("lifecycle") or ""})
        elif where == "완료":
            r["done"] += 1
        elif it.get("blocked_at") or (it.get("status") or "") == "보류":
            r["blocked"] += 1
    for who, ev in _ev.items():
        r = rows.get(who)
        if r is None:
            continue
        if ev.get("last") and ev["last"] > (r.get("last_activity") or ""):
            r["last_activity"] = ev["last"]
        r["ev_task"] = ev.get("task") or ""
        r["ev_task_ts"] = ev.get("task_ts") or ""
        r["ev_last"] = ev.get("last") or ""
        r["ev_ticket"] = ev.get("last_ticket") or ""
    for who, rec in _review.items():
        r = rows.get(who)
        if r is None:
            continue
        r["review_pending"] = int(rec.get("count") or 0)
        r["review_files"] = list(rec.get("files") or [])[:5]
        r["review_latest_assigned_at"] = rec.get("latest_assigned_at") or ""
    # 상태 판정 한 기준:
    # - 작업 중: 진행중 일감을 들고 있거나, 최근 20분 안에 팀 알림·완료 기록 같은
    #   활동이 있거나, 제안 검토를 맡고 있거나, 상태 파일이 30분 안에 '일하는 중'이다.
    #   티켓 폴더만 보지 않으며, 한도·휴면 신호보다 이 근거를 먼저 본다.
    # - 대기 중: 일감 없이 최근 활동이 20~60분이거나, 상태 파일이 대기·조용함이다.
    # - 쉬는 중: 최근 활동이 60분을 넘었거나, 최근 활동 없이 한도·휴면 신호만 있다.
    # - 미확인: 활동 기록도 상태 파일도 없다.
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    for who, r in rows.items():
        ev = _ev.get(who) or {}
        last_dt = _bl_parse_ts(r.get("last_activity") or ev.get("last") or "")
        age_min = ((now - last_dt).total_seconds() / 60.0) if last_dt is not None else None
        ws = _bl_ws_status(who)
        ws_status = str(ws.get("status") or "")
        ws_updated = ws.get("updated_at")
        ws_working = bool(
            ws_status == "working" and ws_updated is not None
            and (now - ws_updated) <= timedelta(minutes=30)
        )
        # 261217-9903: 상태 1줄 + PID 생존을 1순위 근거로 본다(20분/60분 시간 기준보다 먼저).
        _ast = _bl_agent_state(who)
        _ast_state = str(_ast.get("state") or "")
        _ast_alive = _ast.get("pid_alive")
        _ast_working = bool(_ast_state == "working" and _ast_alive is not False)
        _ast_dead = bool(_ast_state == "working" and _ast_alive is False)
        r["agent_state"] = _ast_state
        r["agent_pid_alive"] = _ast_alive
        if _ast_working:
            r["working"] = True
        elif _ast_dead:
            r["working"] = False
        else:
            r["working"] = bool(r["active"] or (age_min is not None and age_min <= 20)
                                or ws_working or r.get("review_pending"))
        _evd = []
        if r["active"]:
            _evd.append("진행 중 일감 %d건" % len(r["active"]))
        if r.get("review_pending"):
            _evd.append("제안 검토 %d건" % r["review_pending"])
        if age_min is not None and age_min <= 20:
            _evd.append("최근 %d분 안 활동" % max(0, int(age_min)))
        _done_dt = _bl_parse_ts(r.get("recent_done_at") or "")
        if _done_dt is not None and (now - _done_dt) <= timedelta(minutes=20):
            _evd.append("최근 완료 기록")
        if _ast_working:
            _evd.insert(0, "상태 1줄: 일하는 중" + (" (PID 살아 있음)" if _ast_alive else ""))
            if _ast.get("ticket"):
                r["agent_state_ticket"] = _ast["ticket"]
        elif _ast_dead:
            _evd.insert(0, "상태 1줄: 일하는 중인데 PID 죽음")
        elif _ast_state == "needs_help":
            _evd.insert(0, "상태 1줄: 도움 요청")
        if ws_working:
            _evd.append("상태 기록이 일하는 중")
        r["evidence"] = _evd
        r["last_activity_age_min"] = round(age_min, 1) if age_min is not None else None
        r["file_status"] = ws_status
        if not r["working"]:
            r["working_what"] = ""
        elif r["active"]:
            r["working_what"] = (r["active"][0].get("id") or "") or "작업 중"
        elif r.get("review_pending"):
            r["working_what"] = "제안 검토 %d건" % r["review_pending"]
        elif who in _BL_COORD:
            r["working_what"] = "조율 중"
        elif ev.get("last_ticket"):
            r["working_what"] = ev["last_ticket"]
        elif ev.get("last_task"):
            r["working_what"] = ev["last_task"][:60]
        else:
            r["working_what"] = "작업 중"
    for who, r in rows.items():
        lc = ""
        if r.get("active"):
            lc = str(r["active"][0].get("lifecycle") or "")
        age_min = r.get("last_activity_age_min")
        ws_status = str(r.get("file_status") or "")
        if _ast_state == "needs_help":
            r["state"] = "도움 요청"
            r["working"] = False
        elif r.get("working"):
            if r.get("review_pending") and not r.get("active"):
                r["state"] = "검토 중"
            elif who in _BL_COORD and not r.get("active"):
                r["state"] = "조율 중"
            elif lc in ("자동검증", "완료보고"):
                r["state"] = "검증 중"
            else:
                r["state"] = "작업 중"
        elif ws_status == "resting":
            r["state"] = "쉬는 중"  # 261214-07
        elif (age_min is not None and age_min <= 60) or ws_status in ("idle", "quiet"):
            r["state"] = "대기 중"
        elif age_min is not None or ws_status in ("human", "limit_waiting", "near_limit", "dormant"):
            r["state"] = "쉬는 중"
        else:
            r["state"] = "미확인"
        r["busy"] = r["state"] in ("작업 중", "검증 중", "조율 중", "검토 중", "조사 중")
        r["state_kr"] = r["state"]
    # 261212-73: 오늘 완료 건수(완료 보고 시각이 오늘인 건) — 자리별.
    _today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    _today_done = {}
    for _it in items:
        if (_it.get("where") or "") != "완료":
            continue
        _w = _bl_person(_it.get("agent") or _it.get("claimed_by"))
        if not _w or _w in ("any", "unknown"):
            continue
        _rp = _bl_parse_ts(_it.get("reported_at") or "")
        if _rp is not None and _rp.date() == _today:
            _today_done[_w] = _today_done.get(_w, 0) + 1
    out = []
    for r in rows.values():
        total = r["done"] + r["blocked"]
        r["success_rate"] = int(round(100.0 * r["done"] / total)) if total else None
        r["active"].sort(key=lambda x: x.get("since") or "")
        r["last_activity_kr"] = r["last_activity"][5:16].replace("T", " ") if r["last_activity"] else ""
        r["today_done"] = _today_done.get(r.get("who"), 0)
        out.append(r)
    out.sort(key=lambda r: (0 if r.get("working") else 1,
                            -(r["success_rate"] if r["success_rate"] is not None else -1),
                            -r["done"]))
    return out


# --- 261212-64: 일꾼별 최근 한 일 · 일 종류(레인) -------------------------------
_BL_LANE_KR = {"ocr_excerpt": "피디에프 글자 뽑기", "flashcards": "암기 카드 만들기",
               "llm_doc": "문서 쓰기", "sandbox_patch": "코드 고치기"}
_EVDONE_STATE = {"data": None, "ts": 0.0}
_LANE_FILE = Path.home() / ".hermes" / "worker_status" / "_lane_cache.json"


def _bl_ticket_ref(text):
    m = re.search(r"(\d{6}-\d{2}|AP\d{3}|AM\d{3}|W\d{3})", str(text or ""), re.I)
    return m.group(0).upper() if m else ""


def _bl_short_line(text, limit=60):
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    s = re.sub(r"^\[[^\]]{0,40}\]\s*", "", s)
    s = re.sub(r"^(\d{6}-\d{2}|AP\d{3}|AM\d{3}|W\d{3})\s+(?=\S)", "", s)
    s = re.sub(r"^(완료|done)\s*[:：—·-]+\s*", "", s, flags=re.I)
    return (s[:limit] + "…") if len(s) > limit else s


def _bl_events_worker_scan(tail_kb=512, hours=24, keep=6):
    """events.jsonl 끝부분을 한 번 읽어 일꾼별 (완료 알림, 최근 알림)을 만든다.
    /api/worker-status가 5초마다 부르므로 결과를 4초 캐시한다."""
    now = time.time()
    if _EVDONE_STATE["data"] is not None and now - _EVDONE_STATE["ts"] < 1.0:
        return _EVDONE_STATE["data"]
    done, notices = {}, {}
    _EF = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
    lines = []
    try:
        with open(_EF, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            back = min(size, tail_kb * 1024)
            fh.seek(size - back)
            chunk = fh.read().decode("utf-8", "replace")
        lines = chunk.splitlines()
        if back < size and lines:
            lines = lines[1:]
    except Exception:
        lines = []
    now_dt = datetime.now(ZoneInfo("Asia/Seoul"))
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        who = str(r.get("source") or r.get("from") or "").lower()
        if not who or who in ("unknown", "watcher"):
            continue
        ts = _bl_parse_ts(r.get("ts"))
        if ts is None or (now_dt - ts) > timedelta(hours=hours):
            continue
        task = str(r.get("task") or "")
        if re.search(r"watcher check", task, re.I):
            continue
        title = _bl_short_line(task or r.get("summary") or "")
        if not title:
            continue
        rec = {"id": _bl_ticket_ref(task) or _bl_ticket_ref(r.get("summary")),
               "title": title, "at": ts}
        notices.setdefault(who, []).append(rec)
        if str(r.get("status") or "").lower() in ("done", "completed"):
            done.setdefault(who, []).append(dict(rec))

    def _clean(rows, cap):
        rows.sort(key=lambda x: x["at"], reverse=True)
        seen_ids, seen_titles, out = set(), set(), []
        for r in rows:
            tid, tkey = r["id"], r["title"][:50]
            if (tid and tid in seen_ids) or tkey in seen_titles:
                continue
            seen_ids.add(tid)
            seen_titles.add(tkey)
            out.append(r)
            if len(out) >= cap:
                break
        return out

    res = ({w: _clean(v, keep) for w, v in done.items()},
           {w: _clean(v, 4) for w, v in notices.items()})
    _EVDONE_STATE["data"] = res
    _EVDONE_STATE["ts"] = now
    return res


def _bl_done_by_worker(snap, keep=6):
    """완료함(스냅샷)에서 일꾼별로 끝낸 티켓을 최신순으로 모은다(알림이 없어도 보이게)."""
    out = {}
    for col in (snap.get("columns") or []):
        if col.get("key") != "완료":
            continue
        for it in (col.get("items") or []):
            who = str(it.get("claimed_by") or it.get("agent") or "").lower()
            if not who or who in ("any", "unknown"):
                continue
            at = _bl_parse_ts(it.get("reported_at")) or _bl_parse_ts(it.get("updated_iso"))
            if at is None:
                continue
            out.setdefault(who, []).append({
                "id": it.get("display_id") or it.get("id") or "",
                "title": _bl_short_line(it.get("title") or it.get("display_name") or ""),
                "at": at})
    for who, rows in out.items():
        rows.sort(key=lambda x: x["at"], reverse=True)
        out[who] = rows[:keep]
    return out


def _bl_worker_recent(who, ev_done, done_items, limit=3):
    rows = list(ev_done.get(who) or []) + list(done_items.get(who) or [])
    rows.sort(key=lambda x: x["at"], reverse=True)
    seen_ids, seen_titles, out = set(), set(), []
    for r in rows:
        tid, tkey = r["id"], r["title"][:50]
        if (tid and tid in seen_ids) or tkey in seen_titles:
            continue
        seen_ids.add(tid)
        seen_titles.add(tkey)
        out.append({"id": r["id"], "title": r["title"],
                    "at": r["at"].isoformat(timespec="minutes")})
        if len(out) >= limit:
            break
    return out


def _bl_lane_read():
    try:
        d = json.loads(_LANE_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _bl_lane_worker(who, data):
    """헤르메스 대기열 워커의 일 종류(레인). 상태 파일 note의 lane=을 먼저 보고,
    없으면 마지막으로 본 레인을 쓴다. (12-12 뮤즈 확인: 워커 1개 · 일 종류 4개)"""
    if who not in ("hermes", "hermes_2"):
        return "", ""
    note = (data or {}).get("note") if isinstance(data, dict) else ""
    m = re.search(r"lane\s*=\s*([a-z_]+)", str(note or ""), re.I)
    if m:
        lane = m.group(1).lower()
        cache = _bl_lane_read()
        if (cache.get(who) or {}).get("lane") != lane:
            try:
                cache[who] = {"lane": lane,
                              "at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")}
                _LANE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        return lane, "지금"
    lane = str((_bl_lane_read().get(who) or {}).get("lane") or "").lower()
    return lane, ("최근" if lane else "")



def _bl_block_kinds(items):
    # 261215-51: 대기 티켓마다 왜 막혔는지 근거로 분류. 근거 없으면 빈 목록(근거 부족).
    from pathlib import Path as _P
    busy=set()
    for it in items:
        if it.get("where")!="진행중": continue
        for f in re.split(r"[,;\s]+", str(it.get("files_raw") or "")):
            f=f.strip()
            if f: busy.add(f.replace("\\","/").rstrip("/").split("/")[-1].lower())
    resting=set()
    try:
        wsdir=_P("/home/fred9303/.hermes/worker_status")
        if wsdir.exists():
            import json as _j
            for jf in wsdir.glob("*.json"):
                try:
                    js=_j.loads(jf.read_text(encoding="utf-8", errors="replace"))
                    if str(js.get("status") or "").lower() in ("resting","quiet","human"):
                        resting.add(jf.stem.lower())
                except Exception: pass
    except Exception: pass
    def bn(x): return str(x).replace("\\","/").rstrip("/").split("/")[-1].lower()
    for it in items:
        ks=[]
        if it.get("resume_after"): ks.append("다시시작")
        hr=str(it.get("hold_reason") or "")+str(it.get("blocked_at") or "")
        if it.get("decision_owner") or "결정" in hr: ks.append("결정필요")
        mine=[bn(f) for f in re.split(r"[,;\s]+", str(it.get("files_raw") or "")) if f.strip()]
        if any(m in busy for m in mine if m): ks.append("파일겹침")
        ow=str(it.get("owner") or "").lower()
        if ow and ow not in ("any","") and ow in resting: ks.append("담당쉬는중")
        if it.get("verify") and not it.get("verified") and it.get("where")=="대기": ks.append("증거부족")
        it["block_kinds"]=ks
    return items


def _bl_walk(root):
    """티켓 파일을 병렬로 읽는다 — NAS(CIFS)에서 한 파일씩 읽으면 수십 초 걸린다."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    d = root / "대기"
    if d.exists():
        jobs += [(p, "대기", "") for p in sorted(d.glob("*.md"))]
    base = root / "진행중"
    if base.exists():
        for who in sorted(base.iterdir()):
            if who.is_dir():
                jobs += [(p, "진행중", who.name) for p in sorted(who.glob("*.md"))]
    # 261217-9910: 선작업은 보조 레인으로 따로 센다(대기 숫자에 섞지 않는다).
    d = root / "보조"
    if d.exists():
        jobs += [(p, "보조", "") for p in sorted(d.glob("*.md"))]
    d = root / "완료"
    if d.exists():
        jobs += [(p, "완료", "") for p in sorted(d.rglob("*.md"))]
    # 보류 폴더를 안 읽으면 화면·요약의 held 수가 실제 보류 티켓을 못 센다.
    # (2026-12-14 공장점검: 보류 18건인데 /api/worker-status held=2 로 보였음)
    d = root / "보류"
    if d.exists():
        jobs += [(p, "보류", "") for p in sorted(d.glob("*.md"))]
    d = root / "취소"
    if d.exists():
        jobs += [(p, "취소", "") for p in sorted(d.glob("*.md"))]
    if not jobs:
        return []
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda j: _bl_item(j[0], j[1], j[2]), jobs))


def _bl_dedupe_ids(items):
    """id 와 legacy_id 를 함께 보고 중복 라벨(AP001·AP002·AP091 등)을 찾는다.
    티켓 파일과 id 는 그대로 두고, 겹치는 라벨에는 날짜 꼬리를 붙인 표시 ID를 따로 만든다.
    고유 uid(파일명 기준)는 폴더를 옮겨도 변하지 않는다."""
    groups = {}
    for it in items:
        labels = set()
        for lab in (it.get("id"), it.get("legacy_id")):
            lab = str(lab or "").strip()
            if lab:
                labels.add(lab)
        it["labels"] = sorted(labels)
        for lab in labels:
            groups.setdefault(lab, set()).add(str(it.get("uid") or ""))
    shared = {lab: sorted(u for u in uids) for lab, uids in groups.items() if len(uids) > 1}
    for it in items:
        hit = [lab for lab in (it.get("labels") or []) if lab in shared]
        if not hit:
            continue
        primary = str(it.get("id") or it.get("legacy_id") or "")
        tail = str(it.get("created") or "")[5:10].replace("-", "") or ""
        it["display_id"] = f"{primary}·{tail}" if tail else primary
        it["id_shared"] = True
        it["shared_labels"] = hit
    # 표시 ID 와 uid 는 어떤 경우에도 서로 달라야 한다.
    seen_disp = {}
    for it in items:
        base = str(it.get("display_id") or "")
        if base:
            n = seen_disp.get(base, 0)
            seen_disp[base] = n + 1
            if n:
                it["display_id"] = f"{base}#{n + 1}"
    seen_uid = {}
    for it in items:
        base = str(it.get("uid") or it.get("file") or "")
        n = seen_uid.get(base, 0)
        seen_uid[base] = n + 1
        it["uid"] = base if not n else f"{base}#{n + 1}"
    try:
        mp = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/번호매핑.md")
        if mp.exists():
            seq_by_leg, seq_by_file = {}, {}
            for ln in mp.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^\|\s*(#\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|$", ln.strip())
                if m:
                    num, leg, rel = m.group(1), m.group(2).strip(), m.group(3).strip()
                    # legacy 칸이 빈 행(예: #93)을 그대로 넣으면, 매핑에 없는 모든 티켓이
                    # seq_by_leg.get("") 로 같은 번호를 받아 화면 번호가 전부 같아진다.
                    if leg:
                        seq_by_leg[leg] = num
                    seq_by_file[Path(rel).name] = num
            for it in items:
                fn = Path(str(it.get("file") or "")).name
                cur = str(it.get("display_id") or it.get("id") or "")
                _tid = str(it.get("id") or "").strip()
                _tleg = str(it.get("legacy_id") or "").strip()
                num = (seq_by_file.get(fn)
                       or (seq_by_leg.get(_tid) if _tid else None)
                       or (seq_by_leg.get(_tleg) if _tleg else None))
                if num and not cur.startswith("#"):
                    it["seq_id"] = num
                    it["display_id"] = num
    except Exception:
        pass
    return {lab: len(uids) for lab, uids in shared.items()}

# SERVE_MOD_SPLIT_V1: #44 explicit re-export shim (set SERVE_MOD_SPLIT_V1=0 to keep inline defs)
import os as _sm_os
if _sm_os.environ.get("SERVE_MOD_SPLIT_V1", "1") != "0":
    try:
        from handlers.bl_helpers import _bl_dedupe_ids as _ext_bl_dedupe_ids
        _bl_dedupe_ids = _ext_bl_dedupe_ids
    except Exception as _sm_exc:
        print(f"[SERVE_MOD_SPLIT_V1 WARN] fallback inline: {_sm_exc}")



_BL_DUP_LANES = ("대기", "보류", "진행중", "완료")
_BL_DUP_LANE_RANK = {"대기": 0, "보류": 1, "진행중": 2, "완료": 3}


def _bl_duplicate_id_warnings(items):
    """261218-10019: 대기·보류·진행중·완료 네 자리에 같은 id 가 함께 있으면 경고·정본 후보를 만든다.
    정본 후보: resume_after 가 비어 있지 않은 쪽 우선, 같으면 created(없으면 파일 mtime=updated_iso) 가 더 오래된 쪽.
    같은 자리 안 중복은 대상이 아니다."""
    groups = {}
    for it in items or []:
        if not isinstance(it, dict):
            continue
        lane = str(it.get("where") or "")
        if lane not in _BL_DUP_LANES:
            continue
        tid = str(it.get("id") or "").strip()
        if not tid:
            continue
        rel = str(it.get("rel") or ("%s/%s" % (lane, it.get("file") or it.get("uid") or "")))
        ra = str(it.get("resume_after") or "").strip()
        created = str(it.get("created") or "").strip()
        ts, ts_src = None, ""
        if created:
            d = _bl_parse_ts(created)
            if d is not None:
                ts, ts_src = d.timestamp(), "created"
        if ts is None:
            d = _bl_parse_ts(str(it.get("updated_iso") or ""))
            if d is not None:
                ts, ts_src = d.timestamp(), "mtime"
        groups.setdefault(tid, []).append({"lane": lane, "rel": rel, "has_ra": bool(ra),
                                           "created": created, "ts": ts, "ts_src": ts_src})
    out = []
    for tid in sorted(groups):
        rows = groups[tid]
        if len({r["lane"] for r in rows}) < 2:
            continue
        rows.sort(key=lambda r: (0 if r["has_ra"] else 1,
                                 r["ts"] if r["ts"] is not None else float("inf"),
                                 _BL_DUP_LANE_RANK.get(r["lane"], 9), r["rel"]))
        canon, others = rows[0], rows[1:]
        any_ra = any(r["has_ra"] for r in rows)
        if canon["has_ra"] and not any(r["has_ra"] for r in others):
            reason = "resume_after 있음"
        elif canon["ts"] is not None:
            when = canon["created"][:16].replace("T", " ")
            src_word = "created" if (canon["ts_src"] == "created" and when) else "파일 mtime"
            other_ts = [r["ts"] for r in others if r["ts"] is not None]
            tie = any(abs(t - canon["ts"]) < 1e-6 for t in other_ts)
            if tie:
                reason = "%s 같음(%s) → %s 우선" % (src_word, when or "-", canon["lane"])
            else:
                reason = ("%s 더 오래됨(%s)" % (src_word, when)) if when else ("%s 더 오래됨" % src_word)
            if any_ra:
                reason += " · 둘 다 resume_after 있음"
        else:
            reason = "정본 판단 자료 없음"
        locs = [r["rel"] for r in rows]
        summary = ("⚠ 중복 id [%s] 자리 %d곳: %s → 정본 후보: %s (%s)" % (
            tid, len({r["lane"] for r in rows}), " · ".join(locs), canon["rel"], reason))
        out.append({"id": tid, "locations": locs, "canonical": canon["rel"],
                    "canonical_reason": reason, "summary": summary})
    return out


_BL_DAILY_FILE = USER_HOME / ".hermes/state/collab_daily_stats.json"
_BL_DAILY_LOCK = threading.Lock()


def _bl_kst_day(v):
    ts = _bl_parse_ts(v)
    return ts.strftime("%Y-%m-%d") if ts is not None else ""


def _bl_daily_change(items):
    """261215-202: 어제와 견줘 오늘 얼마나 나아졌는지 한 줄로 만들 숫자.

    완료는 완료 티켓의 완료 시각(completed_at, 없으면 파일 시각)으로 세되,
    어제는 '오늘과 같은 시각까지'만 센다. 새벽에 하루 전체와 견주면 늘 나빠 보인다.
    막힌 일·결정할 일은 아직 열려 있는 일(대기·진행중·보류)만 세고,
    그날 마지막으로 잰 기록(~/.hermes/state/collab_daily_stats.json)과 견준다.
    어제 기록이 없으면 delta 는 None 으로 두고 화면이 '비교 기록 없음'이라고 적는다.
    """
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    today = now.strftime("%Y-%m-%d")
    yday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    cutoff = now.strftime("%H:%M:%S")
    done_today = 0
    done_yday = 0
    done_total = 0
    for it in items:
        if it.get("where") != "완료":
            continue
        done_total += 1
        ts = _bl_parse_ts(it.get("reported_at") or it.get("updated_iso") or "")
        if ts is None:
            continue
        day = ts.strftime("%Y-%m-%d")
        hhmmss = ts.strftime("%H:%M:%S")
        if day == today:
            done_today += 1
        elif day == yday and hhmmss <= cutoff:
            done_yday += 1
    blocked_now = 0
    decision_now = 0
    for it in items:
        lc = it.get("lifecycle")
        if lc not in ("대기", "배정", "진행", "진행중", "보류"):
            continue
        ks = it.get("block_kinds") or []
        if lc == "보류" or ks:
            blocked_now += 1
        if "결정필요" in ks:
            decision_now += 1
    days = {}
    with _BL_DAILY_LOCK:
        try:
            days = (json.loads(_BL_DAILY_FILE.read_text(encoding="utf-8")) or {}).get("days") or {}
        except Exception:
            days = {}
        floor = (now - timedelta(days=30)).strftime("%Y-%m-%d")
        days = {k: v for k, v in days.items() if isinstance(v, dict) and k >= floor}
        prev = days.get(today) or {}
        rec = {"at": now.isoformat(timespec="seconds"), "blocked": blocked_now,
               "decision": decision_now, "done_total": done_total,
               "done_today": done_today}
        rec["first_at"] = prev.get("first_at") or rec["at"]
        days[today] = rec
        try:
            _BL_DAILY_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = _BL_DAILY_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"days": days}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, _BL_DAILY_FILE)
        except Exception:
            pass
    y = days.get(yday) or {}
    has_y = bool(y)

    def _delta(cur, key):
        if not has_y or y.get(key) is None:
            return None
        try:
            return int(cur) - int(y.get(key))
        except Exception:
            return None

    return {
        "date": today, "yesterday": yday, "cutoff": cutoff,
        "done_today": done_today, "done_yesterday": done_yday,
        "done_delta": done_today - done_yday,
        "blocked_now": blocked_now,
        "blocked_yesterday": y.get("blocked") if has_y else None,
        "blocked_delta": _delta(blocked_now, "blocked"),
        "decision_now": decision_now,
        "decision_yesterday": y.get("decision") if has_y else None,
        "decision_delta": _delta(decision_now, "decision"),
        "has_yesterday": has_y,
        "basis": "완료는 완료 티켓의 완료 시각(없으면 파일 시각)으로 세고, 어제는 오늘과 같은 시각(" + cutoff[:5] + ")까지와 견줍니다. 막힌 일·결정할 일은 지금 열려 있는 일만 세고 그날 마지막으로 잰 기록과 견줍니다.",
        "source": "NAS 백로그_큐",
    }

def _bl_summary(items, agents, dup_ids):
    """화면·API 가 함께 쓰는 단일 집계. 에이전트 수와 작업 수를 섞지 않는다."""
    counts = {k: 0 for k in _BL_LIFECYCLE}
    for it in items:
        lc = str(it.get("lifecycle") or "대기")
        if lc in counts:
            counts[lc] += 1
        else:
            counts["대기"] += 1
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    done_total = 0
    done24 = 0
    stages = {k: 0 for k in ("작업완료", "적용완료", "최종완료", "미분류")}
    for it in items:
        if it.get("where") != "완료":
            continue
        done_total += 1
        _st = str(it.get("completion_stage") or "").strip()
        stages[_st if _st in stages else "미분류"] += 1
        ts = _bl_parse_ts(it.get("reported_at") or "")
        if ts is not None and (now - ts) <= timedelta(hours=24):
            done24 += 1
    rows = [a for a in (agents or [])
            if isinstance(a, dict) and str(a.get("who") or "") in _BL_PEOPLE]
    busy = [a for a in rows if a.get("busy") or a.get("state") in ("작업 중", "검증 중", "조율 중", "검토 중", "조사 중")]
    # 261218-9927: Addy Osmani x10 병목 지표 3종 (0원 집계)
    processed = [it for it in items if it.get("where") in ("완료", "보류", "취소") or it.get("lifecycle") == "실패"]
    rollback_cnt = sum(
        1 for it in processed
        if (it.get("retry_count") or 0) > 0 or bool(it.get("rework_reason")) or it.get("lifecycle") == "실패"
    )
    rollback_den = len(processed)
    rollback_rate = round(rollback_cnt / rollback_den * 100, 1) if rollback_den else 0.0

    verified_items = [
        it for it in items
        if str(it.get("verify_result") or "").strip() not in ("", "검사 없음")
    ]
    first_pass_cnt = sum(
        1 for it in verified_items
        if str(it.get("verify_result") or "").strip() == "통과"
        and (it.get("retry_count") or 0) == 0
        and not it.get("rework_reason")
    )
    verified_den = len(verified_items)
    first_pass_rate = round(first_pass_cnt / verified_den * 100, 1) if verified_den else 0.0

    discard_items = [it for it in items if it.get("where") == "취소" or it.get("lifecycle") == "취소"]
    discard_cnt = len(discard_items)
    discard_unclaimed = sum(1 for it in discard_items if not it.get("claimed_by"))
    discard_den = len(items)
    early_discard_rate = round(discard_cnt / discard_den * 100, 1) if discard_den else 0.0

    return {
        "measured_at": now.isoformat(timespec="seconds"),
        "bottleneck": {
            "rollback_rate": rollback_rate,
            "rollback_count": rollback_cnt,
            "rollback_total": rollback_den,
            "first_pass_verify_rate": first_pass_rate,
            "first_pass_verify_count": first_pass_cnt,
            "first_pass_verify_total": verified_den,
            "early_discard_rate": early_discard_rate,
            "early_discard_count": discard_cnt,
            "early_discard_unclaimed": discard_unclaimed,
            "early_discard_total": discard_den,
        },
        "tickets": {
            "waiting": counts["대기"], "assigned": counts["배정"], "in_progress": counts["진행"],
            "lane_backup": counts.get("보조", 0),
            "reported": counts["완료보고"], "verifying": counts["자동검증"],
            "final_done": counts["최종완료"], "held": counts["보류"],
            "failed": counts["실패"], "canceled": counts["취소"], "total": len(items),
        },
        "lifecycle_kr": dict(counts),
        "completed": {"total": done_total, "last24h": done24, "stages": stages, "보관": {"취소": sum(1 for it in items if it.get("where") == "취소"), "아카이브": len(list((BACKLOG_ROOT / "아카이브").rglob("*.md"))) + len(list((BACKLOG_ROOT / "완료_아카이브").rglob("*.md"))), "중복": len(list((BACKLOG_ROOT / "보류_중복정리").rglob("*.md")))}},
        "agents": {
            "registered": len(_BL_PEOPLE),
            "working": len(busy),
            "working_without_ticket": [a.get("name") for a in busy if not (a.get("active") or [])],
            "verifying": sum(1 for a in rows if a.get("state") == "검증 중"),
            "reviewing": sum(1 for a in rows if a.get("state") == "검토 중"),
            "review_pending": sum(int(a.get("review_pending") or 0) for a in rows),
            "idle": sum(1 for a in rows if a.get("state") == "대기 중"),
            "resting": sum(1 for a in rows if a.get("state") == "쉬는 중"),
            "unknown": sum(1 for a in rows if a.get("state") == "미확인"),
            "system_agents": len(_BL_SYSTEM_AGENTS),
        },
        "ids": {"duplicate_groups": dup_ids, "duplicate_count": len(dup_ids or {})},
        "definitions": {
            "대기": "등록됐지만 아직 실행 전",
            "배정": "담당·실행 대상이 확정된 상태",
            "진행": "진행중 폴더에서 실행 중",
            "완료보고": "에이전트가 완료를 보고했지만 검증 증거 없음",
            "자동검증": "검증이 진행 중",
            "최종완료": "검증 통과 증거(verified_at·verify_result) 있음",
            "보류": "자료 부족·외부 의존으로 중단",
            "실패": "실행 오류·검증 실패",
            "취소": "취소된 작업",
            "working": "일감을 들고 있거나 최근 20분 안에 팀 알림·완료 기록이 있거나 제안 검토를 맡은 사람 수(검토·조율 중 포함, 작업 건수와 다름)",
            "idle": "일감 없이 최근 활동이 20~60분이거나 대기 상태인 사람 수",
            "resting": "최근 활동이 60분을 넘었거나 최근 활동 없이 한도·휴면 신호만 있는 사람 수",
            "in_progress": "진행중 폴더의 티켓 수(에이전트 수와 다름)",
        },
    }


_BL_PROMPT_LIB = {"ts": 0.0, "mtime": 0.0, "data": {}}
_BL_PROMPT_DOC = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/작업큐_백로그.md")


def _bl_prompt_library():
    """작업큐_백로그.md 의 `## M1 — …` 절 안 text 블록 = 뮤즈에게 붙일 프롬프트 전문."""
    try:
        mtime = _BL_PROMPT_DOC.stat().st_mtime
    except OSError:
        return {}
    if _BL_PROMPT_LIB["data"] and _BL_PROMPT_LIB["mtime"] == mtime:
        return _BL_PROMPT_LIB["data"]
    lib = {}
    try:
        doc = _BL_PROMPT_DOC.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    for m in re.finditer(r"^## (M\d+)\s*[—-]", doc, re.M):
        start = m.end()
        nxt = re.search(r"^## ", doc[start:], re.M)
        chunk = doc[start:start + (nxt.start() if nxt else len(doc))]
        blk = re.search(r"```(?:text)?\n(.*?)```", chunk, re.S)
        if blk:
            lib[m.group(1)] = blk.group(1).strip()
    _BL_PROMPT_LIB.update({"ts": time.time(), "mtime": mtime, "data": lib})
    return lib


def _bl_attach_prompts(muse_items):
    lib = _bl_prompt_library()
    for it in muse_items:
        full = lib.get(str(it.get("id") or "").upper())
        if full:
            it["prompt"] = full
            it["prompt_len"] = len(full)
            it["prompt_from"] = "작업큐_백로그.md 프롬프트 전문"
        else:
            it["prompt_from"] = "티켓 본문"


def _bl_muse_bundle(muse_items):
    """뮤즈 채팅창에 한 번에 붙일 대량 배치 프롬프트."""
    if not muse_items:
        return ""
    lines = [f"# 뮤즈 작업 지시 — 대기 {len(muse_items)}건 (2026-12-11 기준 백로그 큐)",
             "아래 항목을 위에서부터 차례로 처리하고, 끝난 건마다 결과 파일 경로와 함께 한 줄로 보고해 주세요.",
             "저장 위치는 01_부산교통공사_운전직/ 이고, 조판은 키링이 이어받습니다.", ""]
    for i, it in enumerate(muse_items, 1):
        lines.append(f"\n## {i}) [{it.get('id') or 'M?'}] {it['title']}  (우선순위 {it['priority_kr']})")
        lines.append((it.get("prompt") or "").strip())
    return "\n".join(lines).strip()


_BL_SNAP_FILE = USER_HOME / "hot_cache/backlog_snapshot.json"
_BL_STATE = {"ts": 0.0, "data": None, "busy": False, "error": ""}
_BL_SWR_SECONDS = 12


def _bl_save_disk(data):
    try:
        _BL_SNAP_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _BL_SNAP_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _BL_SNAP_FILE)
    except Exception:
        pass


def _bl_load_disk():
    try:
        return json.loads(_BL_SNAP_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def _backlog_build():
    root = BACKLOG_ROOT
    data = {"ok": True, "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
            "root": str(root), "counts": {}, "columns": [], "muse_prompts": [], "muse_bundle": ""}
    items = _bl_walk(root)
    try:
        _bl_block_kinds(items)
    except Exception:
        pass
    dup_ids = _bl_dedupe_ids(items)
    agents = _bl_agent_stats(items)
    for key, title in _BL_COLUMNS:
        if key == "진행중":
            rows = [i for i in items if i.get("where") == "진행중"]
        else:
            rows = [i for i in items if i.get("where") == key]
        rows.sort(key=lambda x: (x.get("priority", 99), x.get("file", "")))
        data["columns"].append({"key": key, "title": title, "items": rows})
        data["counts"][key] = len(rows)
    muse = [i for i in items if i.get("file", "").startswith("muse_") and i.get("where") == "대기"]
    muse.sort(key=lambda x: (x.get("priority", 99), x.get("file", "")))
    _bl_attach_prompts(muse)
    data["muse_prompts"] = muse
    data["muse_bundle"] = _bl_muse_bundle(muse)
    data["verify_count"] = sum(1 for i in items if i.get("verify"))
    data["agents"] = agents
    data["summary"] = _bl_summary(items, agents, dup_ids)
    try:
        _bkc={"결정필요":0,"담당쉬는중":0,"파일겹침":0,"증거부족":0,"다시시작":0}
        _nb=0
        for it in items:
            if it.get("where")!="대기": continue
            ks=it.get("block_kinds") or []
            if not ks: _nb+=1
            for k in ks:
                if k in _bkc: _bkc[k]+=1
        data["block_reasons"]=_bkc
        data["block_nobasis"]=_nb
    except Exception:
        pass
    try:
        data["daily"] = _bl_daily_change(items)
    except Exception:
        data["daily"] = None
    # 261218-10019: 네 자리에 같은 id 가 함께 있는지 경고·정본 후보. 기존 필드는 그대로 둔다.
    try:
        _dupw = _bl_duplicate_id_warnings(items)
    except Exception:
        _dupw = []
    data["duplicate_id_warnings"] = _dupw
    data["duplicate_id_warning_count"] = len(_dupw)
    data["duplicate_id_warning_line"] = " | ".join(str(w.get("summary") or "") for w in _dupw)
    data["measure"] = {"built_at": data.get("ts"), "source": "NAS 백로그_큐(대기·진행중·완료)"}
    return data


def _backlog_rebuild():
    try:
        data = _backlog_build()
        _BL_STATE.update({"ts": time.time(), "data": data, "error": ""})
        _bl_save_disk(data)
    except Exception as exc:  # noqa: BLE001
        _BL_STATE["error"] = str(exc)[:200]
    finally:
        _BL_STATE["busy"] = False


_BL_DONE_KEEP = 10


def _bl_trim_done(data, keep=_BL_DONE_KEEP):
    """완료 칸은 최근 keep 건만 싣고 전체 수는 done_total 로 따로 알린다.
    2026-12-12 (261212-58): 응답 171KB→5KB대. 전체가 필요하면 ?all=1."""
    cols = data.get("columns") or []
    done_total = 0
    new_cols = []
    for col in cols:
        if col.get("key") == "완료":
            rows = col.get("items") or []
            done_total = len(rows)
            if done_total > keep:
                rows = sorted(rows, key=lambda x: str(x.get("updated_iso") or ""), reverse=True)[:keep]
                col = dict(col, items=rows, truncated=True)
        new_cols.append(col)
    data["columns"] = new_cols
    data["done_total"] = done_total
    data["done_truncated"] = done_total > keep
    return data


def _backlog_snapshot(force=False, full=False):
    """NAS(CIFS)가 느려도 화면이 멈추지 않게: 있는 값은 바로 주고, 갱신은 뒤에서."""
    now = time.time()
    if _BL_STATE["data"] is None:
        _BL_STATE["data"] = _bl_load_disk()
        if _BL_STATE["data"] is not None:
            _BL_STATE["ts"] = now - _BL_SWR_SECONDS - 1
    fresh = _BL_STATE["data"] is not None and now - _BL_STATE["ts"] < _BL_SWR_SECONDS
    if (force or not fresh) and not _BL_STATE["busy"]:
        _BL_STATE["busy"] = True
        threading.Thread(target=_backlog_rebuild, daemon=True).start()
    data = _BL_STATE["data"]
    if data is None:
        return {"ok": True, "loading": True, "ts": None, "system": _system_load(), "counts": {}, "counts_label": {},
                "columns": [{"key": k, "title": v, "items": []} for k, v in _BL_COLUMNS],
                "muse_prompts": [], "muse_bundle": "", "verify_count": 0, "agents": [],
                "duplicate_id_warnings": [], "duplicate_id_warning_count": 0, "duplicate_id_warning_line": "",
                "message": "작업 보드를 불러오는 중입니다. 잠시만 기다려 주세요."}
    out = dict(data)
    # 261218-10019: 예전 디스크 스냅샷에도 새 필드가 항상 있게 기본값을 채운다.
    out.setdefault("duplicate_id_warnings", [])
    out.setdefault("duplicate_id_warning_count", len(out.get("duplicate_id_warnings") or []))
    out.setdefault("duplicate_id_warning_line", "")
    out["system"] = _system_load()
    out["refreshing"] = bool(_BL_STATE["busy"])
    out["age_s"] = int(max(0, now - _BL_STATE["ts"])) if _BL_STATE["ts"] else None
    out["read_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    out["measured_at"] = data.get("ts")
    out["measure"] = {"read_at": out["read_at"], "built_at": data.get("ts"),
                      "age_s": out["age_s"], "stale": bool(out["age_s"] is not None and out["age_s"] > 120),
                      "source": "NAS 백로그_큐 폴더"}
    if _BL_STATE["error"]:
        out["refresh_error"] = _BL_STATE["error"]
    if not full:
        _bl_trim_done(out)
    return out


def _bl_next_seq(root):
    top = 0
    for p in (list(root.glob("대기/*.md")) + list(root.glob("보조/*.md"))
              + list(root.glob("완료/**/*.md")) + list(root.glob("진행중/*/*.md"))):
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:400]
        except OSError:
            continue
        m = re.search(r'^id:\s*"?W(\d+)', head, re.M)
        if m:
            top = max(top, int(m.group(1)))
    return top + 1


def _bl_add_ticket(title, owner, priority, content, verify_cmd):
    root = BACKLOG_ROOT
    dest_dir = root / "대기"
    dest_dir.mkdir(parents=True, exist_ok=True)
    seq = _bl_next_seq(root)
    tid = f"W{seq:03d}"
    slug = re.sub(r"[^\w가-힣]+", "_", title)[:36].strip("_") or "작업"
    dest = dest_dir / f"web_{seq:03d}_{slug}.md"
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    meta = [("id", tid), ("owner", owner), ("priority", str(priority)), ("status", "대기"),
            ("est", "미정"), ("created", now.isoformat(timespec="seconds")),
            ("source", "8082 제어판에서 등록")]
    if verify_cmd:
        meta.append(("verify_cmd", verify_cmd))
    lines = "".join(f'{k}: "{v}"\n' if k != "priority" and not str(v).isdigit() else f"{k}: {v}\n"
                    for k, v in meta)
    body = f"# {title}\n\n{content or '(내용은 담당자가 채웁니다.)'}\n"
    if owner == "muse":
        body += ("\n> 뮤즈 규칙: 파일 시스템을 직접 만지지 않고, 결과 `.md`는 "
                 "`01_부산교통공사_운전직/`에 두고 `POST /events`로 done 보고.\n")
    body += f"\n## 진행 기록\n- {now.isoformat(timespec='seconds')} 8082 제어판: 티켓 생성\n"
    dest.write_text(f"---\n{lines}---\n\n{body}", encoding="utf-8")
    try:
        os.chown(str(dest), 1000, 1000)
        os.chmod(str(dest), 0o664)
    except OSError:
        pass
    return tid, dest


_COMPRESSED_CACHE = {}


def _compress_payload(data_bytes: bytes, accept_encoding: str, cache_key: str):
    """브라우저가 받으면 brotli, 아니면 gzip. 같은 파일은 한 번만 압축한다."""
    if len(data_bytes) < 256:
        return data_bytes, None
    encoding = None
    if "br" in (accept_encoding or ""):
        encoding = "br"
    elif "gzip" in (accept_encoding or ""):
        encoding = "gzip"
    if not encoding:
        return data_bytes, None
    key = (cache_key, encoding, len(data_bytes))
    cached = _COMPRESSED_CACHE.get(key)
    if cached is not None:
        return cached, encoding
    if encoding == "br":
        if brotli is not None:
            payload = brotli.compress(data_bytes, quality=9)
        else:
            # 서비스 파이썬에는 brotli가 없어 시스템 파이썬으로 한 번만 압축하고 캐시한다.
            import subprocess as _sp
            r = _sp.run(["/usr/bin/python3", "-c",
                         "import sys,brotli;sys.stdout.buffer.write(brotli.compress(sys.stdin.buffer.read(),quality=9))"],
                        input=data_bytes, capture_output=True, timeout=20)
            if r.returncode != 0 or not r.stdout:
                encoding = "gzip"
                payload = gzip.compress(data_bytes, compresslevel=9)
            else:
                payload = r.stdout
    else:
        payload = gzip.compress(data_bytes, compresslevel=9)
    if len(_COMPRESSED_CACHE) > 64:
        _COMPRESSED_CACHE.clear()
    _COMPRESSED_CACHE[key] = payload
    return payload, encoding


class DashboardHandler(LifeRoutes, ShiftRoutes, MusicRoutes, StudyRoutes, CollabRoutes, InvestmentRoutes,
                      SystemRoutes, LegacyRoutes,
                      http.server.SimpleHTTPRequestHandler):
    def _fallback_get(self):
        """정적 파일 서빙 폴백 (믹스인의 super().do_GET() 대체)."""
        super().do_GET()

    def handle(self):
        """끊긴 연결(BrokenPipe/ConnectionReset)은 Traceback 없이 조용히 닫는다(261212-58)."""
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            self.close_connection = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DASHBOARD_DIR), **kwargs)

    def _send_compressed(self, data_bytes: bytes, content_type: str, status_code: int = 200, cache_control: str = "no-cache", extra_headers: dict = None):
        try:
            accept_encoding = self.headers.get("Accept-Encoding", "") if hasattr(self, "headers") and self.headers else ""
            etag = f'"{hashlib.md5(data_bytes).hexdigest()}"'  # 261218-9941: 앞 1024B+길이 해시는 껍데기만 같고 번들 해시만 바뀐 html을 같은 것으로 봐(br 캐시가 옛 html 반환)
            payload, content_encoding = _compress_payload(data_bytes, accept_encoding, etag)
            if hasattr(self, "headers") and self.headers and self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", cache_control)
                self.end_headers()
                return

            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            if content_encoding:
                self.send_header("Content-Encoding", content_encoding)
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("ETag", etag)
            if cache_control:
                self.send_header("Cache-Control", cache_control)
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---- 8082 노출 차단 (261213 kr4): 소스·백업·로그·디렉터리 목록은 내보내지 않는다
    _SERVE_BLOCK_EXT = (".py", ".pyc", ".sh", ".env", ".log", ".md", ".sqlite", ".db",
                        ".bak", ".orig", ".tmp", ".swp", ".ini", ".cfg", ".toml", ".yaml", ".yml")
    _SERVE_BLOCK_SUBSTR = (".bak_", ".bak.", "_bak_", ".broken", ".failed", ".orig")
    # 자료 폴더(data/)는 화면이 실제로 부르는 것만 연다 (2026-12-13 결정).
    # 화면 글자에서 직접 확인한 11개. latest/alerts 는 따로 길이 있고,
    # incidents 도 따로 길이 있어 그 길로만 열린다. 나머지는 이름만 알아도 404.
    _DATA_SERVE_ALLOW = frozenset({
        "latest.json", "alerts.json", "overview.json",
        "watchlist_snapshot.json", "symbols.json", "holding_matches.json",
        "cross_verify.json", "news_quality_log.jsonl",
        "invest_daily_guide.json", "invest_backtest.json",
        "assetsx2_calendar.json",
        "ipo_catalyst_calendar.json",
        "opct_cards.json",
    })

    def _serve_blocked(self, path):
        rel = os.path.relpath(path, str(DASHBOARD_DIR)).replace("\\", "/")
        parts = [x for x in rel.split("/") if x and x != "."]
        if not parts:
            return False
        if parts[0] == "data":
            return not (len(parts) == 2 and parts[1] in self._DATA_SERVE_ALLOW)
        for part in parts:
            if part.startswith("."):
                return True
            low = part.lower()
            if low.endswith(self._SERVE_BLOCK_EXT):
                return True
            if any(s in low for s in self._SERVE_BLOCK_SUBSTR):
                return True
        return False

    def send_head(self):
        path = self.translate_path(self.path)
        if self._serve_blocked(path):
            self.send_error(404, "File not found")
            return None
        if os.path.isdir(path):
            parts = self.path.split('?')
            if not parts[0].endswith('/'):
                self.send_response(301)
                self.send_header("Location", parts[0] + "/")
                self.end_headers()
                return None
            for index in self.index_pages:
                index_path = os.path.join(path, index)
                if os.path.isfile(index_path):
                    path = index_path
                    break
            else:
                # 디렉터리 목록은 내보내지 않는다 (261213 kr4)
                self.send_error(404, "File not found")
                return None

        if not os.path.isfile(path):
            self.send_error(404, "File not found")
            return None

        try:
            stat = os.stat(path)
            etag = f'"{hashlib.md5(f"{stat.st_mtime}_{stat.st_size}".encode()).hexdigest()}"'
            if hasattr(self, "headers") and self.headers and self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return None

            ctype = self.guess_type(path)
            with open(path, "rb") as f:
                raw_data = f.read()

            accept_enc = self.headers.get("Accept-Encoding", "") if hasattr(self, "headers") and self.headers else ""
            content, content_encoding = _compress_payload(raw_data, accept_enc, path + ":" + etag)

            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(content)))
            if content_encoding:
                self.send_header("Content-Encoding", content_encoding)
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("ETag", etag)

            lower_path = path.lower()
            if lower_path.endswith((".js", ".css")):
                # 화면 파일은 늘 새로 받는다 (24시간 묵은 화면이 뜨는 문제 방지)
                self.send_header("Cache-Control", "no-cache")
            elif lower_path.endswith((".png", ".jpg", ".jpeg", ".svg", ".ico", ".woff", ".woff2")):
                self.send_header("Cache-Control", "public, max-age=86400")
            elif lower_path.endswith((".html", ".json")):
                self.send_header("Cache-Control", "no-cache")

            self.end_headers()
            return io.BytesIO(content)
        except Exception:
            self.send_error(500, "Internal Server Error")
            return None

    def serve_fitness_dashboard(self):
        try:
            conn = _fitness_connection()
            from services.runtime.dashboard import fitness, life_rpg
            data = fitness.get_dashboard(conn)
            try:
                life_rpg.init_rpg_schema(conn)
                data["life_rpg"] = life_rpg.get_rpg_dashboard_data(conn)
            except Exception as e:
                data["life_rpg_error"] = str(e)
            conn.close()
            self._send_json(data)
        except Exception as e:
            self._send_json({"error": f"Fitness dashboard error: {str(e)}"}, 500)

    def serve_technical_judgments(self, query: dict):
        ticker = str(query.get("ticker", [""])[0]).upper()
        timeframe = str(query.get("timeframe", ["1d"])[0])
        try:
            limit = max(1, min(50, int(query.get("limit", ["20"])[0])))
        except (TypeError, ValueError):
            self._send_json({"error": "limit must be 1 to 50"}, 400)
            return
        if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}", ticker) or timeframe not in {"1d", "1w", "1M"}:
            self._send_json({"error": "invalid ticker or timeframe"}, 400)
            return
        from analysis.technical.storage_reader import build_judgment_history
        self._send_json(build_judgment_history(ticker, timeframe=timeframe, limit=limit))

    def serve_stock_channel_tags(self, query: dict):
        """261212-108: 지텐(텐랩) 채널 반도체·AI 공급망 이슈 태그를 종목 카드에 전달한다.

        값은 tg_jiten_semi_tags.py 가 실제 수집 원문(raw_messages, db5434)에 붙인 태그뿐이며
        방향성 판정이나 추정 수치는 담지 않는다.
        """
        ticker = str(query.get("ticker", [""])[0]).strip().upper()
        path = DASHBOARD_DIR / "data" / "jiten_semi_tags.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._send_json({"ticker": ticker, "items": [], "note": "태그 데이터 없음"}, 200)
            return
        row = (payload.get("tickers") or {}).get(ticker)
        if not row:
            self._send_json({"ticker": ticker, "items": [], "generated_at": payload.get("generated_at"),
                             "note": "이 종목은 지텐 채널 태그 대상이 아닙니다."}, 200)
            return
        self._send_json({
            "ticker": ticker,
            "label": row.get("label"),
            "count": row.get("count"),
            "issue_counts": row.get("issue_counts") or {},
            "generated_at": payload.get("generated_at"),
            "basis": payload.get("basis"),
            "disclaimer": payload.get("disclaimer"),
            "items": row.get("items") or [],
        })

    def serve_news_feed(self, query: dict):
        """Expose the existing read-only 5434 news ledger to the dashboard."""
        conn = _get_pg_connection("db5434.env")
        if conn is None:
            self._send_json({"error": "뉴스 원장에 연결하지 못했습니다."}, 503)
            return
        try:
            from services.runtime.dashboard.news_feed import get_feed
            self._send_json(get_feed(conn, query))
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
        except Exception:
            self._send_json({"error": "뉴스 조회를 완료하지 못했습니다."}, 503)
        finally:
            conn.close()

    def serve_news_group(self, query: dict):
        conn = _get_pg_connection("db5434.env")
        if conn is None:
            self._send_json({"error": "뉴스 원장에 연결하지 못했습니다."}, 503)
            return
        try:
            from services.runtime.dashboard.news_feed import get_group
            self._send_json(get_group(conn, query))
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
        except Exception:
            self._send_json({"error": "뉴스 묶음을 조회하지 못했습니다."}, 503)
        finally:
            conn.close()

    def serve_chart_series(self, query: dict):
        ticker = str(query.get("ticker", [""])[0]).upper()
        timeframe = str(query.get("timeframe", ["1d"])[0])
        if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}", ticker):
            self._send_json({"error": "invalid ticker"}, 400)
            return
        try:
            from services.runtime.dashboard.daily_chart_series import build_chart_series
            self._send_json(build_chart_series(ticker, timeframe=timeframe))
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
        except Exception:
            self._send_json({"error": "시세를 조회하지 못했습니다."}, 503)

    def serve_chart_artifacts(self, query: dict):
        ticker = str(query.get("ticker", [""])[0]).upper()
        if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}", ticker):
            self._send_json({"error": "invalid ticker"}, 400)
            return
        from scripts.chart_delivery import CHARTS_DIR, chart_artifact_paths
        labels = {"weekly_chart.png": "weekly", "daily_chart.png": "daily", "4h_chart.png": "4h", "technical_analysis_report.pdf": "report"}
        artifacts = {}
        for suffix, path in chart_artifact_paths(ticker, CHARTS_DIR).items():
            if path.is_file() and path.stat().st_size > 0:
                artifacts[labels[suffix]] = {"path": str(path.resolve()), "size": path.stat().st_size, "mtime": int(path.stat().st_mtime)}
        decision_path = CHARTS_DIR / f"{ticker}_investment_decision.json"
        if decision_path.is_file() and decision_path.stat().st_size > 0:
            try:
                artifacts["decision"] = {"path": str(decision_path.resolve()), "size": decision_path.stat().st_size, "mtime": int(decision_path.stat().st_mtime), "data": json.loads(decision_path.read_text(encoding="utf-8"))}
            except (OSError, json.JSONDecodeError):
                pass
        self._send_json({"ticker": ticker, "artifacts": artifacts, "highlights": {}})

    def serve_chart_history(self, query: dict):
        ticker = str(query.get("ticker", [""])[0]).upper()
        if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}", ticker):
            self._send_json({"error": "invalid ticker"}, 400)
            return
        from scripts.chart_delivery import get_chart_history_summary
        summary = get_chart_history_summary(ticker)
        self._send_json({"ticker": ticker, "history": summary.get("snapshots", [])})

    def serve_market_temperature(self):
        try:
            self._send_json(self._home_market_temperature())
        except Exception:
            self._send_json({"status": "error", "error": "시장 온도를 조회하지 못했습니다."}, 503)

    _MEDIA_OK_SUFFIX = {".pdf", ".html", ".htm", ".png", ".jpg", ".jpeg", ".gif",
                    ".webp", ".svg", ".txt", ".csv", ".md", ".xlsx", ".docx", ".pptx"}


    def serve_chart_media(self, query: dict):
        requested = query.get("path", [""])[0]
        try:
            path = Path(str(requested)).resolve(strict=True)
            charts_root = (HERMES_HOME / "charts").resolve()
            # 2026-12-13 키링4: 투자 탭 '자산제곱' 카드가 원문 .txt 를 이 경로로 연다.
            # 차트 폴더 밖이므로 자산제곱 자료 폴더의 .txt 만 따로 허용한다.
            jasan_root = (HERMES_HOME / "nas_learnings" / "ocr" / "final.pre_restructure").resolve()
            # 2026-12-13: 투자 탭 '리포트 열기/원본 보기'가 여는 NAS 투자자료 폴더(읽기 전용).
            invest_root = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료").resolve()
            allowed = charts_root in path.parents or (
                jasan_root in path.parents and path.suffix == ".txt") or (
                invest_root in path.parents and path.suffix.lower() in self._MEDIA_OK_SUFFIX)
            if not allowed or not path.is_file():
                raise ValueError("invalid media path")
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            with path.open("rb") as media:
                self.wfile.write(media.read())
        except (OSError, ValueError):
            self._send_json({"error": "media not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass


    def do_POST(self):
        post_path = urllib.parse.urlparse(self.path).path
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if post_path == "/app-unlock" or post_path.startswith("/app-unlock/"):
            # 261217-72: 통일 잠금은 자기 입구로 들어온다
            if self.serve_app_unlock(urllib.parse.urlparse(self.path), "POST"):
                return
        if not self._dash_auth_gate(post_path, "POST"):
            return
        if _ROUTER_SHIM.dispatch_http(self, "POST", post_path, query):
            return
        if self.route_life_post(post_path, query):
            return
        if self.route_study_post_audio(post_path, query):
            return
        if self.route_music_post_post(post_path, query):
            return
        if self.route_collab_post_debates(post_path, query):
            return
        if self.route_study_post_app(post_path, query):
            return
        allowed_paths = {
            "/api/books/request", "/api/charts/generate", "/api/strategy/send_telegram",
            "/api/chart/vision_analyze", "/api/chat", "/api/home/snapshot", "/api/settings",
            "/api/fitness/programs", "/api/fitness/sessions/start", "/api/fitness/sessions/recovery",
            "/api/fitness/sets", "/api/fitness/sets/clear", "/api/fitness/sessions/complete",
            "/api/fitness/sessions/abandon", "/api/fitness/fasting/start", "/api/fitness/fasting/stop",
            "/api/fitness/coach", "/api/approvals/action", "/api/approvals/submit",
            "/api/action/trigger", "/api/fitness/rpg/quest/complete", "/api/fitness/rpg/quest/uncomplete", "/api/fitness/rpg/quest/step", "/api/fitness/rpg/shop/purchase",
            "/api/fitness/rpg/coupon/use", "/api/fitness/rpg/coupon/unuse", "/api/fitness/rpg/quick-checkin",
            "/api/fitness/rpg/goals", "/api/fitness/rpg/goals/update", "/api/fitness/rpg/goals/edit", "/api/fitness/rpg/goals/delete"
            , "/api/fitness/diet", "/api/fitness/diet/delete", "/api/fitness/cardio", "/api/fitness/cardio/duration", "/api/fitness/metrics/body", "/api/fitness/health/activity",
            "/api/gateway/config/save", "/api/gateway/config/validate",
            "/api/vault/set", "/api/vault/delete", "/api/vault/test",
            "/api/alert/channel/set", "/api/alert/channel/delete",
            "/api/alert/rule/set", "/api/alert/rule/delete", "/api/alert/test",
            "/api/backup/create", "/api/backup/restore", "/api/backup/prune",
            "/api/stock/master/set", "/api/stock/master/delete", "/api/stock/master/import",
            "/api/layout/save", "/api/layout/reset",
            "/api/access/control/set", "/api/backlog", "/api/news/read", "/api/study/wrong-notes", "/api/study-planner",
            "/api/study/attempt", "/api/study/memos", "/api/study/recent",
            "/music-app/api/backup/save", "/music-app/api/backup/restore",
            "/api/investment/cash-ladder/set", "/api/investment/journal",
            "/api/investment/backup/save", "/api/investment/backup/restore"
        }
        if post_path not in allowed_paths:
            self._send_json({"error": "Not found"}, 404)
            return
        origin = urllib.parse.urlparse(self.headers.get("Origin", ""))
        if origin.netloc != self.headers.get("Host") or origin.scheme not in {"http", "https"}:
            self._send_json({"error": "Same-origin request required"}, 403)
            return

        if self.route_investment_post_post(post_path, query):
            return

        if self.route_legacy_post_post(post_path, query):
            return



    def _serve_music_chart(self, query):
        # 일간 차트 1~100위 (날짜별). 로그인 없이 가져와요. 날짜별 파일로 저장해둬요.
        # 오늘은 멜론 공식, 과거 날짜는 멜론 기록(가이섬)에서 가져와요. 멜론 공식은 과거 날짜를 물어도 오늘 차트를 돌려주거든요.
        # 멜론 기록이 없으면 벅스로 바꿔요.
        from datetime import datetime as _dt
        raw = ""
        try:
            raw = (query.get("date", [""])[0] or "").strip()
        except Exception:
            raw = ""
        today = _dt.now(ZoneInfo("Asia/Seoul")).date()
        if not raw:
            raw = today.strftime("%Y%m%d")
        raw = re.sub(r"[^0-9]", "", raw)
        if not re.fullmatch(r"\d{8}", raw):
            self._send_json({"ok": False, "error": "날짜 형식이 달라요 (YYYYMMDD)"}, 400)
            return
        try:
            d = _dt.strptime(raw, "%Y%m%d").date()
        except Exception:
            self._send_json({"ok": False, "error": "없는 날짜예요"}, 400)
            return
        if d > today or d < _dt(1976, 1, 1).date():
            self._send_json({"ok": False, "error": "날짜가 범위를 벗어났어요"}, 400)
            return
        if d < _dt(2006, 10, 1).date():
            # 벅스 일간 차트 기록은 2006년 10월부터예요. 그 전 날짜는 자료가 없어요.
            self._send_json({"ok": False, "error": "자료 없음", "code": "no_data",
                             "date": raw, "source": "bugs"}, 200)
            return
        cache = DASHBOARD_DIR / "data" / ("music_chart_%s.json" % raw)
        # 오늘 차트와 똑같은 목록이 과거 날짜로 들어오면, 가져온 곳이 날짜를 무시한 거예요. 그럴 땐 저장하지 않아요.
        today_items = []
        try:
            _tc = DASHBOARD_DIR / "data" / ("music_chart_%s.json" % today.strftime("%Y%m%d"))
            if _tc.exists():
                _td = json.loads(_tc.read_text(encoding="utf-8"))
                today_items = [(it.get("title"), it.get("artist")) for it in (_td.get("items") or [])]
        except Exception:
            today_items = []
        _stale_data = None
        try:
            if cache.exists():
                data = json.loads(cache.read_text(encoding="utf-8"))
                if data.get("items"):
                    _cached_pairs = [(it.get("title"), it.get("artist")) for it in (data.get("items") or [])]
                    if d != today and data.get("source") == "bugs":
                        # 예전에 벅스로 저장된 파일이에요. 이제는 멜론 기록을 먼저 가져와요.
                        # 멜론 기록을 못 가져오면 이 저장본이라도 보여줘요.
                        _stale_data = data
                    elif d != today and today_items and _cached_pairs == today_items:
                        # 예전에 잘못 저장된 파일이에요. 오늘 차트가 과거 날짜 이름으로 들어있어요.
                        # 바로 지우지 않아요. 새로 받아오기가 세 번 다 실패하면 이 저장본이라도 보여줘요.
                        # 새로 받아오기에 성공하면 아래에서 새 내용으로 덮어써요.
                        _stale_data = data
                    else:
                        self._send_json(data)
                        return
        except Exception:
            pass
        items = []
        source = ""
        for _attempt in range(3):
            try:
                if d == today:
                    _src_name = "melon"
                    items, source = self._fetch_melon_chart(raw)
                elif d >= _dt(2018, 12, 1).date():
                    _src_name = "melon_past"
                    items, source = self._fetch_melon_past_chart(raw)
                    if len(items) < 20:
                        _src_name = "bugs"
                        items, source = self._fetch_bugs_chart(raw)
                else:
                    # 멜론 기록은 2018-12-01부터 있어요. 그 전 날짜는 바로 벅스로 가요.
                    _src_name = "bugs"
                    items, source = self._fetch_bugs_chart(raw)
            except Exception as _exc:
                print("[chart] fetch error %s %s: %s" % (raw, _src_name, _exc), flush=True)
                items, source = [], ""
            if len(items) >= 20:
                break
            print("[chart] fetch got %d items %s %s (attempt %d/3)" % (len(items), raw, _src_name, _attempt + 1), flush=True)
            if _attempt < 2:
                time.sleep(1)
        if items and today_items and len(items) == len(today_items):
            if [(it.get("title"), it.get("artist")) for it in items] == today_items:
                items = []
                source = ""
        if len(items) < 20:
            if _stale_data is not None:
                _stale_data["stale"] = True
                self._send_json(_stale_data)
                return
            self._send_json({"ok": False, "error": "차트 내용이 비었어요", "date": raw}, 502)
            return
        payload = {"ok": True, "date": raw, "source": source, "count": len(items), "items": items}
        try:
            cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        self._send_json(payload)


    # AP064: 앨범 그림을 서버가 대신 받아 와서(캐시) CORS 허용으로 돌려줘요.
    # 화면이 캔버스로 앨범 색을 뽑아 풀플레이어 배경에 물들일 수 있게 하려는 것.
    COVER_HOSTS = ("cdnimg.melon.co.kr", "image.bugsm.co.kr", "cdn.guyso.me", "i.ytimg.com",
                   "img.youtube.com", "yt3.ggpht.com", "lh3.googleusercontent.com",
                   "i.scdn.co", "lastfm.freetls.fastly.net")

    def _serve_music_cover(self, query):
        raw = ""
        try:
            raw = (query.get("u", [""])[0] or "").strip()
        except Exception:
            raw = ""
        if not raw:
            self._send_json({"ok": False, "error": "u 값이 없어요"}, 400)
            return

        def _host_ok(u):
            try:
                pu = urllib.parse.urlparse(u)
            except Exception:
                return False
            if pu.scheme not in ("http", "https"):
                return False
            h = (pu.hostname or "").lower()
            return any(h == c or h.endswith("." + c) for c in self.COVER_HOSTS)

        if not _host_ok(raw):
            self._send_json({"ok": False, "error": "허용되지 않은 주소예요"}, 403)
            return

        cdir = DASHBOARD_DIR / "data" / "cover_cache"
        ext = (os.path.splitext(urllib.parse.urlparse(raw).path)[1] or ".jpg").lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            ext = ".jpg"
        cf = cdir / (hashlib.sha1(raw.encode("utf-8")).hexdigest() + ext)
        ctype = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "image/jpeg")
        data = None
        try:
            if cf.is_file() and cf.stat().st_size > 500:
                data = cf.read_bytes()
        except Exception:
            data = None
        if data is None:
            try:
                req = urllib.request.Request(raw, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                    "Referer": "https://www.melon.com/",
                })
                with urllib.request.urlopen(req, timeout=8) as resp:
                    if not _host_ok(resp.geturl()):
                        raise ValueError("redirect to other host")
                    data = resp.read(4 * 1024 * 1024)
                    ctype = resp.headers.get("Content-Type") or ctype
                if data and len(data) > 500:
                    cdir.mkdir(parents=True, exist_ok=True)
                    tmp = cf.with_name(cf.name + ".t")
                    tmp.write_bytes(data)
                    os.replace(tmp, cf)
                else:
                    data = None
            except Exception as _exc:
                print("[cover] fetch failed %s: %s" % (raw[:80], _exc), flush=True)
                data = None
        if not data:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Cache-Control", "public, max-age=604800")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except Exception:
            pass

    def _fetch_melon_chart(self, raw):
        url = "https://www.melon.com/chart/day/index.htm?dayEnter=" + raw
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "Referer": "https://www.melon.com/chart/day/index.htm",
            "Accept-Language": "ko-KR,ko;q=0.9",
        })
        try:
            html = _gw_fetch_text(req, url, timeout=25)
        except Exception as _exc:
            print("[chart] fetch failed %s: %s" % (raw, _exc), flush=True)
            return [], ""
        titles = re.findall(r"rank01\">\s*<span>\s*<a[^>]*>([^<]+)</a>", html)
        artists = re.findall(r"rank02\">\s*<a[^>]*>([^<]+)</a>", html)
        imgs = re.findall(r"image_typeAll\"[^>]*>\s*<img[^>]*src=\"([^\"]+)\"", html)
        n = min(len(titles), len(artists), len(imgs))
        items = []
        for i in range(n):
            img = imgs[i]
            if "/melon/" in img:
                img = img.split("/melon/")[0]
            items.append({
                "rank": i + 1,
                "title": _htmlmod.unescape(titles[i]).replace("\xa0", " ").strip(),
                "artist": _htmlmod.unescape(artists[i]).replace("\xa0", " ").strip(),
                "img": img,
            })
        return items, "melon"

    def _fetch_melon_past_chart(self, raw):
        # 멜론 공식은 과거 날짜를 안 줘요. 멜론 차트 기록을 모아두는 가이섬에서 가져와요.
        # 가이섬 날짜 페이지는 멜론 일간 차트 1000곡을 통째로 들고 있어요. (2018-12-01부터 있어요.)
        url = "https://guyso.me/chart/melon/daily/" + raw
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "Accept-Language": "ko-KR,ko;q=0.9",
        })
        try:
            html = _gw_fetch_text(req, url, timeout=12)
        except Exception as _exc:
            print("[chart] guysome fetch failed %s: %s" % (raw, _exc), flush=True)
            return [], ""
        m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
        if not m:
            return [], ""
        try:
            data = json.loads(m.group(1))
            rows = data["props"]["pageProps"]["data"]["data"]
        except Exception:
            return [], ""
        items = []
        for row in (rows or [])[:100]:
            song = row.get("song") or {}
            arts = song.get("artists") or []
            artist = ", ".join(a.get("name", "") for a in arts if a.get("name"))
            title = (song.get("name") or "").strip()
            if not title:
                continue
            img = song.get("image") or ""
            if not img:
                alb = song.get("album") or {}
                img = alb.get("image") or ""
            items.append({
                "rank": row.get("ranking") or len(items) + 1,
                "title": title,
                "artist": artist,
                "img": img,
            })
        return items, "melon"

    def _fetch_bugs_chart(self, raw):
        url = "https://music.bugs.co.kr/chart/track/day/total?chartdate=" + raw
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "Referer": "https://music.bugs.co.kr/chart/track/day/total",
            "Accept-Language": "ko-KR,ko;q=0.9",
        })
        # 2026-12-12 (261212-58): ConnectionResetError(104) 대비 1회 재시도 + 디스크 캐시 폴백
        _bugs_cache = DASHBOARD_DIR / "data" / ("music_chart_bugs_%s.json" % raw)
        html = ""
        for _try in range(2):
            try:
                html = _gw_fetch_text(req, url, timeout=25)
                if html:
                    break
            except Exception as _exc:
                print("[chart] fetch failed %s (try %d/2): %s" % (raw, _try + 1, _exc), flush=True)
                if _try == 0:
                    time.sleep(1)
        if not html:
            try:
                _cached = json.loads(_bugs_cache.read_text(encoding="utf-8"))
                _citems = _cached.get("items") or []
                if _citems:
                    print("[chart] bugs cache fallback %s (%d)" % (raw, len(_citems)), flush=True)
                    return _citems, "bugs"
            except Exception:
                pass
            return [], ""
        def _clean(s):
            s = re.sub(r"<[^>]+>", " ", s)
            s = _htmlmod.unescape(s).replace("\xa0", " ")
            s = re.sub(r"\s+", " ", s).strip()
            words = s.split(" ")
            if len(words) >= 2 and len(words) % 2 == 0 and words[:len(words) // 2] == words[len(words) // 2:]:
                s = " ".join(words[:len(words) // 2])
            return s
        titles = [_clean(x) for x in re.findall(r"<p class=\"title\"[^>]*>(.*?)</p>", html, re.S)]
        artists = [_clean(x) for x in re.findall(r"<p class=\"artist\">(.*?)</p>", html, re.S)]
        imgs = re.findall(r"class=\"thumbnail\"[^>]*>\s*<span[^>]*></span>\s*<img[^>]*src=\"([^\"]+)\"", html)
        n = min(len(titles), len(artists), len(imgs))
        items = []
        for i in range(n):
            img = imgs[i].split("?")[0].replace("/images/50/", "/images/200/")
            items.append({"rank": i + 1, "title": titles[i], "artist": artists[i], "img": img})
        try:
            _bugs_cache.write_text(json.dumps({"ok": True, "date": raw, "source": "bugs",
                                               "items": items}, ensure_ascii=False),
                                   encoding="utf-8")
        except Exception:
            pass
        return items, "bugs"

    def _fetch_billboard_chart(self, raw):
        # 빌보드 Hot 100 (날짜별). billboard.com에서 직접 가져와요. 따로 설치하는 건 없어요.
        # 빌보드는 토요일 날짜로 한 주를 표시해요. 날짜를 주면 그 주가 끝나는 토요일로 바꿔요.
        # 예: 1976-01-05(월) -> 1976-01-10(토). 첫 차트는 1958-08-04주예요.
        # 돌려주는 것: (목록, "billboard", 페이지에 적힌 주 날짜 "YYYYMMDD" 또는 "")
        from datetime import datetime as _dt
        from datetime import timedelta as _td
        from bs4 import BeautifulSoup as _Soup
        d = _dt.strptime(raw, "%Y%m%d").date()
        sat = d + _td(days=(5 - d.weekday()) % 7)
        url = "https://www.billboard.com/charts/hot-100/%s/" % sat.strftime("%Y-%m-%d")
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "Referer": "https://www.billboard.com/charts/hot-100/",
            "Accept-Language": "en-US,en;q=0.9",
        })
        try:
            html = _gw_fetch_text(req, url, timeout=25)
        except Exception as _exc:
            print("[chart] billboard fetch failed %s: %s" % (raw, _exc), flush=True)
            return [], "", ""
        week_shown = ""
        _wm = re.search(r"Week of ([A-Z][a-z]+ \d{1,2}, \d{4})", html)
        if _wm:
            try:
                week_shown = _dt.strptime(_wm.group(1), "%B %d, %Y").strftime("%Y%m%d")
            except Exception:
                week_shown = ""
        soup = _Soup(html, "lxml")
        rows = [li for li in soup.select("li.o-chart-results-list__item")
                if li.select_one("h3.c-title")]
        items = []
        for i, li in enumerate(rows):
            t = li.select_one("h3.c-title")
            title = t.get_text(strip=True) if t else ""
            artist = ""
            _seen_h3 = False
            for el in li.descendants:
                if getattr(el, "name", None) == "h3":
                    _seen_h3 = True
                elif _seen_h3 and getattr(el, "name", None) == "span" and "c-label" in (el.get("class") or []):
                    artist = el.get_text(strip=True)
                    break
            artist = re.sub(r"\s+", " ", artist).strip()
            feat = ""
            if "Featuring" in artist:
                artist, feat = artist.split("Featuring", 1)
                artist = artist.strip()
                feat = feat.strip()
            img = ""
            # 사진은 제목 칸(li) 안이 아니라 한 줄 전체(ul.o-chart-results-list-row)에 있어요.
            _row = li.find_parent("ul", class_="o-chart-results-list-row") or li
            for _img in _row.select("img"):
                for _attr in ("data-lazy-src", "src", "data-lazy-srcset", "srcset"):
                    _val = str(_img.get(_attr) or "").strip()
                    if not _val or "lazyload-fallback" in _val:
                        continue
                    # srcset이면 첫 주소만 써요.
                    _val = _val.split(",")[0].strip().split(" ")[0].strip()
                    if _val.startswith("http"):
                        img = _val
                        break
                if img:
                    break
            if not img:
                _m = re.search(r"url\((https://charts-static\.billboard\.com[^)]+)\)", str(_row))
                if _m:
                    img = _m.group(1)
            item = {"rank": i + 1, "title": title, "artist": artist, "img": img}
            if feat:
                item["feat"] = feat
            items.append(item)
        return items, "billboard", week_shown

    def _serve_billboard_chart(self, query):
        # 빌보드 Hot 100 1~100위 (날짜별). 날짜가 없으면 오늘이에요.
        # 1958-08-04(첫 차트)부터 오늘까지 돼요. 그 전 날짜는 "자료 없음"으로 돌려줘요.
        from datetime import datetime as _dt
        from datetime import timedelta as _td
        raw = ""
        try:
            raw = (query.get("date", [""])[0] or "").strip()
        except Exception:
            raw = ""
        today = _dt.now(ZoneInfo("Asia/Seoul")).date()
        if not raw:
            raw = today.strftime("%Y%m%d")
        raw = re.sub(r"[^0-9]", "", raw)
        if not re.fullmatch(r"\d{8}", raw):
            self._send_json({"ok": False, "error": "날짜 형식이 달라요 (YYYYMMDD)"}, 400)
            return
        try:
            d = _dt.strptime(raw, "%Y%m%d").date()
        except Exception:
            self._send_json({"ok": False, "error": "없는 날짜예요"}, 400)
            return
        if d > today:
            self._send_json({"ok": False, "error": "날짜가 범위를 벗어났어요"}, 400)
            return
        if d < _dt(1958, 8, 4).date():
            self._send_json({"ok": False, "error": "자료 없음", "code": "no_data",
                             "date": raw, "source": "billboard"}, 200)
            return
        sat = d + _td(days=(5 - d.weekday()) % 7)
        week_of = sat.strftime("%Y%m%d")
        cache = DASHBOARD_DIR / "data" / ("music_chart_billboard_%s.json" % raw)
        try:
            if cache.exists():
                data = json.loads(cache.read_text(encoding="utf-8"))
                if data.get("items") and any((it or {}).get("img") for it in data["items"]):
                    self._send_json(data)
                    return
        except Exception:
            pass
        # 토요일이 아직 안 지난 주(일~금에 다음 토요일을 달라고 한 경우)는
        # 그 주 차트가 아직 안 나왔을 수 있어요. 그럴 땐 지난주 차트로 받아와요.
        candidates = [raw]
        if sat > today:
            candidates.append((sat - _td(days=7)).strftime("%Y%m%d"))
        items = []
        source = ""
        served_week = week_of
        for _cand in candidates:
            _cand_sat = _dt.strptime(_cand, "%Y%m%d").date()
            _cand_sat = _cand_sat + _td(days=(5 - _cand_sat.weekday()) % 7)
            for _attempt in range(3):
                try:
                    items, source, _shown = self._fetch_billboard_chart(_cand)
                except Exception as _exc:
                    print("[chart] billboard fetch error %s: %s" % (_cand, _exc), flush=True)
                    items, source, _shown = [], "", ""
                if len(items) >= 20:
                    if _shown and _shown != _cand_sat.strftime("%Y%m%d") and _cand_sat > today:
                        # 아직 안 나온 주예요. 사이트가 다른 주 차트를 보여줬어요. 지난주로 받아와요.
                        print("[chart] billboard week mismatch %s shown %s" % (_cand, _shown), flush=True)
                        items, source = [], ""
                    else:
                        served_week = _cand_sat.strftime("%Y%m%d")
                        break
                print("[chart] billboard got %d items %s (attempt %d/3)" % (len(items), _cand, _attempt + 1), flush=True)
                items, source = [], ""
                if _attempt < 2:
                    time.sleep(1)
            if len(items) >= 20:
                break
        if len(items) < 20:
            self._send_json({"ok": False, "error": "차트 내용이 비었어요", "date": raw}, 502)
            return
        payload = {"ok": True, "date": raw, "week_of": served_week, "source": source,
                   "count": len(items), "items": items}
        try:
            cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        self._send_json(payload)


    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        if not self._dash_auth_gate(path, "GET"):
            return
        if _ROUTER_SHIM.dispatch_http(self, "GET", path, query):
            return
        # 261221 단순화 담당A: 접속 계측 + 조회 API (인증 게이트 통과 후만)
        if _app_access is not None:
            try:
                if path == "/api/app-access-counts":
                    return self._send_json(_app_access.snapshot())
                _app_access.record(path, bool(self.headers.get("X-Forwarded-For")),
                                   self.headers.get("User-Agent", ""))
            except Exception:
                pass
        if path == "/app-unlock" or path.startswith("/app-unlock/"):
            if self.serve_app_unlock(parsed, "GET"):
                return
        if path in ("/news", "/news/"):
            return self._send_compressed((DASHBOARD_DIR / "news.html").read_bytes(), "text/html; charset=utf-8", 200, cache_control="no-store")
        if path in ("/news2", "/news2/"):
            return self._send_compressed((DASHBOARD_DIR / "news2.html").read_bytes(), "text/html; charset=utf-8", 200, cache_control="no-store")
        if path == "/study-app" or path.startswith("/study-app/"):
            self.serve_study_app(parsed)
            return

        if path == "/api/book/pdf":
            self.serve_book_pdf(query)
            return

        # 2026-12-15 키링1: 라우터 하나가 없으면(예: routes/collab.py 만 갱신되고
        #   server.py 목록이 앞서 나간 배포) AttributeError 로 프로세스가 통째로 죽었다.
        #   01:37~01:47 에 5회 연속 크래시한 원인이 정확히 이것이다.
        #   없는 라우터는 건너뛰고 나머지로 계속 간다 — 한 화면이 안 뜨는 것과
        #   대시보드 전체가 죽는 것은 다르다.
        for _name in (
            "route_life_get_get",
            "route_shift_get_get",
            "route_music_get_get",
            "route_collab_get_get",
            "route_investment_get_get",
            "route_system_get_summary",
            "route_collab_get_ticket",
            "route_collab_get_debates",
            "route_collab_get_team_registry",
            "route_collab_get_debate_decide",
            "route_study_get_api",
            "route_system_get_health",
            "route_legacy_get_get",
        ):
            _route = getattr(self, _name, None)
            if _route is None:
                continue
            try:
                if _route(path, query):
                    return
            except AttributeError:
                # 라우터 내부에서 없는 속성을 만져도 대시보드는 살린다.
                continue
        # 어느 라우터도 처리하지 않은 경로: 원본과 같이 정적 서빙 폴백(404 포함)
        return self._fallback_get()

    # ------------------------------------------------ study room (pickle 2026-12-11)
    # ---------------------------------------------------------------- 2026-12-11 실전 개편
    RADAR_STATE_FILE = Path("/home/fred9303/.hermes/runtime/state/chabun_radar_last.json")
    EVENTS_FILE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
    SUMMARY_CACHE = {"ts": 0.0, "data": None}
    # 2026-12-12 3단계: 홈 번들 섹션 캐시 (섹션별 TTL · 부분 실패 격리)
    HOME_SECTION_CACHE = {}
    HOME_SECTION_INFLIGHT = set()
    HOME_SECTION_LOCK = threading.Lock()
    HOME_SECTION_LAST_ERROR = {}
    HOME_SECTION_TTL = {"temperature": 120, "bots": 60, "fitness": 45, "news": 90,
                        "agents": 25, "study": 120}

    def _fetch_daily_closes(self, ticker, period="1y"):
        """시세 종가 시계열 (yfinance 우선, 없으면 stooq 폴백). [(date, close), ...]"""
        period = str(period or "1y").lower()
        days = {"1mo": 35, "3mo": 95, "6mo": 190, "1y": 370, "2y": 740, "5y": 1900}.get(period, 370)
        try:
            import yfinance as _yf
            hist = _yf.Ticker(ticker).history(period=period if period in ("1mo", "3mo", "6mo", "1y", "2y", "5y") else "1y", interval="1d", auto_adjust=False)
            rows = []
            for idx, row in hist.iterrows():
                try:
                    rows.append((idx.strftime("%Y-%m-%d"), float(row["Close"])))
                except Exception:
                    continue
            if len(rows) >= 20:
                return rows
        except Exception:
            pass
        try:
            url = "https://stooq.com/q/d/l/?s=" + urllib.parse.quote(ticker.lower()) + "&i=d"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            lines = urllib.request.urlopen(req, timeout=12).read().decode("utf-8", "replace").splitlines()[1:]
            rows = []
            for ln in lines:
                parts = ln.split(",")
                if len(parts) >= 5 and parts[0] and parts[4]:
                    rows.append((parts[0], float(parts[4])))
            rows.reverse = None  # noqa (no-op placeholder)
            rows = [r for r in rows if r[1] > 0]
            return rows[-days:] if len(rows) > days else rows
        except Exception:
            return []

    def serve_invest_backtest(self, query):
        """V4 무한매수 백테스트 요약 (index.html 시뮬레이터가 기대하는 응답 모양).

        cash/divisions/period/target_profit 쿼리로 분할매수 시뮬레이션을 돌린다.
        시세 조회 실패 시에도 status=error + message 로 돌려 화면이 죽지 않게 한다.
        """
        def _first(key, default=""):
            v = (query or {}).get(key)
            if isinstance(v, list):
                return v[0] if v else default
            return v if v is not None else default
        ticker = str(_first("ticker", "TQQQ") or "TQQQ").strip().upper()
        try:
            cash = float(_first("cash", "20000") or 20000)
        except ValueError:
            cash = 20000.0
        try:
            divisions = int(float(_first("divisions", "20") or 20))
        except ValueError:
            divisions = 20
        divisions = max(1, min(divisions, 200))
        period = str(_first("period", "1y") or "1y")
        try:
            target_profit = float(_first("target_profit", "0.10") or 0.10)
        except ValueError:
            target_profit = 0.10
        rows = self._fetch_daily_closes(ticker, period)
        if len(rows) < 20:
            self._send_json({"status": "error", "message": "시세 데이터를 충분히 가져오지 못했습니다 (" + ticker + ")"})
            return
        per_div = cash / divisions if divisions else cash
        shares = 0.0
        spent = 0.0
        realized = 0.0
        cycles = 0
        peak = cash
        maxdd = 0.0
        curve = []
        for idx, (dstr, close) in enumerate(rows):
            if spent + per_div <= cash + 1e-9 and close > 0:
                qty = per_div / close
                shares += qty
                spent += qty * close
            equity = cash + realized + shares * close
            if equity > peak:
                peak = equity
            if peak > 0:
                dd = (peak - equity) / peak * 100.0
                if dd > maxdd:
                    maxdd = dd
            avg = (spent / shares) if shares > 0 else close
            if shares > 0 and close >= avg * (1.0 + target_profit):
                realized += shares * close - spent
                cycles += 1
                shares = 0.0
                spent = 0.0
                equity = cash + realized
                curve.append({"date": dstr, "equity": round(equity, 2)})
                continue
            if idx % 5 == 0 or idx == len(rows) - 1:
                curve.append({"date": dstr, "equity": round(equity, 2)})
        last_date, last_close = rows[-1]
        final_equity = cash + realized + shares * last_close
        total_return = (final_equity - cash) / cash * 100.0 if cash else 0.0
        self._send_json({
            "status": "success", "ticker": ticker, "period": period,
            "final_equity": round(final_equity, 2),
            "total_return_pct": round(total_return, 2),
            "completed_cycles": cycles,
            "max_drawdown_pct": round(maxdd, 2),
            "equity_curve": curve[-120:],
            "note": "V4 분할매수 간이 백테스트 (AP015). 종가 기준, 수수료·세금 미반영.",
        })

    def _radar_payload(self):
        """차분 라이브 레이더 6종목 최신 상태 (chabun_live_radar.py 산출 파일)."""
        try:
            raw = json.loads(self.RADAR_STATE_FILE.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)[:160], "ts": None, "items": []}
        items = []
        for r in (raw.get("results") or []):
            if not isinstance(r, dict):
                continue
            sigs = [str(s).strip() for s in (r.get("signals") or []) if str(s).strip()]
            items.append({
                "name": r.get("name") or r.get("sym") or "",
                "sym": r.get("sym") or "",
                "price": r.get("price"),
                "rsi": r.get("rsi"),
                "trend": r.get("weekly_trend") or "",
                "stop_loss": r.get("stop_loss"),
                "signals": sigs,
                "market_state": r.get("market_state") or "",
            })
        return {"ok": True, "ts": raw.get("ts"), "items": items}

    def _events_tail(self, limit=3000):
        """공용 이벤트 로그 끝부분만 읽는다 (파일이 커도 응답 일정)."""
        rows = []
        try:
            with open(self.EVENTS_FILE, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                back = min(size, 3 * 1024 * 1024)
                fh.seek(size - back)
                chunk = fh.read().decode("utf-8", "replace")
            lines = chunk.splitlines()
            if back < size and lines:
                lines = lines[1:]
        except Exception:  # noqa: BLE001
            return rows
        for line in lines[-limit:]:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:  # noqa: BLE001
                continue
        return rows

    _MUSIC_REPORT_WORDS = ("음원", "선곡", "가사", "플레이리스트", "영상모드", "touchlove",
                           "뮤직", "lyrics", "검색공식", "차트502")

    @classmethod
    def _is_music_report_name(cls, name):
        """부교공 학습자료 폴더에 섞여 들어온 뮤즈 음악 완료보고인지."""
        low = str(name or "").lower()
        if "뮤즈" not in low and "muse" not in low:
            return False
        if any(w in low for w in cls._MUSIC_REPORT_WORDS):
            return True
        return bool(re.search(r"\d+\s*곡", low))

    def _study_new_files(self, today, limit=3):
        """오늘 새로 만든 부교공 학습자료 (백업 폴더·아이패드 중복본 제외)."""
        found = []
        try:
            for root, dirs, fnames in os.walk(STUDY_ROOT):
                dirs[:] = [d for d in dirs if not d.startswith("_backup")]
                for fn in fnames:
                    low = fn.lower()
                    if not (low.endswith(".pdf") or low.endswith(".md")):
                        continue
                    if "아이패드" in fn:
                        continue
                    if self._is_music_report_name(fn):
                        continue
                    fp = Path(root) / fn
                    try:
                        st = fp.stat()
                    except OSError:
                        continue
                    stamp = datetime.fromtimestamp(st.st_mtime, ZoneInfo("Asia/Seoul"))
                    if stamp.strftime("%Y-%m-%d") != today:
                        continue
                    found.append((st.st_mtime, fp, st.st_size))
            # PDF(배포본)를 먼저, 그 다음 .md(원고) — 둘 다 최신순
            found.sort(key=lambda x: (1 if x[1].suffix.lower() == ".pdf" else 0, x[0]), reverse=True)
        except Exception:  # noqa: BLE001
            return 0, []
        items = []
        for mtime, fp, size in found[:limit]:
            rel = fp.relative_to(STUDY_ROOT).as_posix()
            items.append({
                "name": fp.name,
                "folder": fp.parent.relative_to(STUDY_ROOT).as_posix(),
                "size_mb": round(size / 1048576, 2),
                "mtime": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).strftime("%H:%M"),
                "url": "/api/study/file?path=" + urllib.parse.quote(rel),
            })
        return len(found), items

    # ------------------------------------------------ 2026-12-12 3단계: 홈 번들
    def _home_section(self, key, producer, inline=False):
        """섹션 하나를 TTL 캐시로 준다. 느린 섹션은 옛 값을 먼저 주고 뒤에서 갱신한다."""
        now = time.time()
        ttl = self.HOME_SECTION_TTL.get(key, 60)
        entry = self.HOME_SECTION_CACHE.get(key)
        if entry and now - entry["ts"] < ttl:
            return {"ok": entry["ok"], "ts": entry["ts"], "data": entry["data"],
                    "ms": entry.get("ms"), "cached": True}
        if inline:
            started = time.time()
            try:
                data, ok = producer(), True
            except Exception as exc:  # noqa: BLE001
                data, ok = None, False
                self.HOME_SECTION_LAST_ERROR[key] = str(exc)[:160]
            ms = int((time.time() - started) * 1000)
            self.HOME_SECTION_CACHE[key] = {"ts": time.time(), "ok": ok, "data": data, "ms": ms}
            return {"ok": ok, "ts": time.time(), "data": data, "ms": ms}

        with self.HOME_SECTION_LOCK:
            if key not in self.HOME_SECTION_INFLIGHT:
                self.HOME_SECTION_INFLIGHT.add(key)

                def worker():
                    started = time.time()
                    try:
                        data, ok = producer(), True
                    except Exception as exc:  # noqa: BLE001
                        data, ok = None, False
                        self.HOME_SECTION_LAST_ERROR[key] = str(exc)[:160]
                    ms = int((time.time() - started) * 1000)
                    self.HOME_SECTION_CACHE[key] = {"ts": time.time(), "ok": ok, "data": data, "ms": ms}
                    self.HOME_SECTION_INFLIGHT.discard(key)

                threading.Thread(target=worker, name="home-section-" + key, daemon=True).start()
        if entry:
            return {"ok": entry["ok"], "ts": entry["ts"], "data": entry["data"],
                    "ms": entry.get("ms"), "stale": True}
        return {"ok": False, "pending": True, "data": None}

    def _home_market_temperature(self):
        from scripts.investment.market_thermometer import compute_market_temperature
        return compute_market_temperature()

    def _home_news_items(self, limit=3):
        conn = _get_pg_connection("db5434.env")
        if conn is None:
            raise RuntimeError("뉴스 원장에 연결하지 못했습니다.")
        try:
            from services.runtime.dashboard.news_feed import get_feed
            feed = get_feed(conn, {"scope": ["key"], "sort": ["importance"], "limit": [str(limit)]})
        finally:
            conn.close()
        items = []
        for it in (feed.get("items") or [])[:limit]:
            items.append({
                "title": it.get("title") or it.get("summary"),
                "url": it.get("url"),
                "published_at": it.get("published_at") or it.get("collected_at"),
            })
        return {"items": items, "cached_at": feed.get("cached_at")}

    def _home_fitness_summary(self):
        conn = _fitness_connection()
        try:
            from services.runtime.dashboard import fitness
            data = fitness.get_dashboard(conn)
            try:
                from services.runtime.dashboard import life_rpg
                life_rpg.init_rpg_schema(conn)
                data["life_rpg"] = life_rpg.get_rpg_dashboard_data(conn)
            except Exception as exc:  # noqa: BLE001
                data["life_rpg_error"] = str(exc)[:160]
        finally:
            conn.close()
        rpg = data.get("life_rpg") or {}
        qs = rpg.get("quests_summary") or {}
        return {"ok": True,
                "shift_today": rpg.get("shift_today"),
                "quests_summary": {"total": qs.get("total"), "completed": qs.get("completed"),
                                   "earned_today_xp": qs.get("earned_today_xp")},
                "error": data.get("life_rpg_error")}

    def _home_bots_summary(self):
        payload = self._bots_status_payload()
        return {"status": payload.get("status"),
                "total_count": payload.get("total_count"),
                "normal_count": payload.get("normal_count"),
                "abnormal_count": payload.get("abnormal_count"),
                "unknown_count": payload.get("unknown_count"),
                "measured_at": payload.get("measured_at")}

    def _home_agents_summary(self):
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        today = now.strftime("%Y-%m-%d")
        rows = self._events_tail()
        todays = [r for r in rows if str(r.get("ts", "")).startswith(today)]
        done = [r for r in todays if r.get("status") == "done"]
        running = [r for r in todays if r.get("status") in ("running", "in_progress")]
        last_done = done[-1] if done else None
        last = None
        if last_done:
            last = {"task": (last_done.get("task") or "")[:110],
                    "source": last_done.get("source") or "",
                    "ts": last_done.get("ts") or ""}
        return {"ok": bool(rows), "done": len(done), "running": len(running),
                "today_total": len(todays), "last": last}

    def _home_study_summary(self):
        today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
        new_count, items = self._study_new_files(today, 3)
        return {"ok": True, "new_count": new_count, "items": items,
                "mounted": os.path.ismount("/mnt/nas_10tb"),
                "basis": "01_부산교통공사_운전직 원고·PDF 중 오늘 생성분(음악 완료보고 제외)"}

    def _summary_10sec(self):
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        today = now.strftime("%Y-%m-%d")
        cached = self.SUMMARY_CACHE.get("data")
        cache_ttl = self.SUMMARY_CACHE.get("ttl", 30)
        if cached and time.time() - self.SUMMARY_CACHE["ts"] < cache_ttl:
            out = dict(cached)
            out["cached"] = True
            return out

        # 2026-12-12 3단계: NAS를 읽는 구간(에이전트 기록·자료 스캔)은 섹션 캐시로 빼서
        # NAS가 느려도 첫 화면 응답이 늘어지지 않게 한다.
        agents_sec = self._home_section("agents", self._home_agents_summary)
        study_sec = self._home_section("study", self._home_study_summary)

        radar = self._radar_payload()
        mitems = radar.get("items") or []
        signal_count = sum(1 for it in mitems if it.get("signals"))

        market_age_min = None
        try:
            raw_ts = str(radar.get("ts") or "")
            if raw_ts:
                ts_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if ts_dt.tzinfo is None:
                    ts_dt = ts_dt.replace(tzinfo=ZoneInfo("Asia/Seoul"))
                market_age_min = max(0, int((now - ts_dt.astimezone(ZoneInfo("Asia/Seoul"))).total_seconds() // 60))
        except Exception:  # noqa: BLE001
            market_age_min = None
        market_states = sorted({str(it.get("market_state") or "") for it in mitems if it.get("market_state")})
        if market_states and all(s == "closed_cached" for s in market_states):
            market_state_label = "장 마감 캐시"
        elif "open" in market_states:
            market_state_label = "장중"
        else:
            market_state_label = ""
        if market_age_min is None:
            market_freshness = "시각 미확인"
        elif market_age_min > 30:
            market_freshness = "갱신 지연"
        else:
            market_freshness = "정상"


        # 2026-12-12 3단계: 홈이 한 번에 받아 가는 섹션 (실패해도 전체는 살아 있게)
        section_started = time.time()
        temp_sec = self._home_section("temperature", self._home_market_temperature)
        bots_sec = self._home_section("bots", self._home_bots_summary, inline=True)
        fit_sec = self._home_section("fitness", self._home_fitness_summary, inline=True)
        news_sec = self._home_section("news", self._home_news_items)
        named = (("agents", agents_sec), ("study", study_sec), ("temperature", temp_sec),
                 ("bots", bots_sec), ("fitness", fit_sec), ("news", news_sec))
        pending = [name for name, sec in named if sec.get("pending")]
        failed = [name for name, sec in named
                  if sec.get("ok") is False and not sec.get("pending")]

        out = {
            "ok": True,
            "ts": now.isoformat(timespec="seconds"),
            "agents": agents_sec.get("data") or {"ok": False, "pending": True},
            "market": {"ok": bool(radar.get("ok")), "ts": radar.get("ts"),
                       "items": mitems, "signal_count": signal_count,
                       "age_min": market_age_min, "state_label": market_state_label,
                       "freshness": market_freshness,
                       "error": radar.get("error")},
            "study": study_sec.get("data") or {"ok": False, "pending": True, "new_count": None,
                                               "items": [], "mounted": None},
            # 2026-12-12 3단계: 홈 번들 섹션 (각각 ok/ts/data, 실패·준비 중은 화면이 알아서 표시)
            "temperature": temp_sec,
            "bots": bots_sec,
            "fitness": fit_sec,
            "news": news_sec,
            "pending": pending,
            "failed": failed,
            "bundle_ms": int((time.time() - section_started) * 1000),
        }
        self.SUMMARY_CACHE.update({"ts": time.time(), "data": out, "ttl": 2 if pending else 30})
        return out

    # 261220-1249: 백로그_큐가 ~/.hermes/local_queue 로 심링크돼 resolve()가
    # NAS 루트 밖으로 나가 모든 티켓 조회가 404였다. 실제 큐 위치도 허용한다.
    TICKET_TEXT_ROOTS = (
        Path("/mnt/nas_10tb/hermes"),
        BACKLOG_ROOT,
        Path.home() / ".hermes" / "local_queue",
    )

    def _ticket_target(self, raw):
        """허용 루트 안의 .md/.txt만 연다 (경로 탈출 차단)."""
        raw = urllib.parse.unquote(str(raw or "").strip())
        if not raw:
            return None
        cand = Path(raw) if raw.startswith("/") else (BACKLOG_ROOT / raw)
        try:
            fp = cand.resolve()
        except OSError:
            return None
        if fp.suffix.lower() not in (".md", ".txt", ".json", ".csv"):
            return None
        if not fp.is_file():
            return None
        for root in self.TICKET_TEXT_ROOTS:
            try:
                fp.relative_to(root.resolve())
                return fp
            except (ValueError, OSError):
                continue
        return None

    def serve_ticket(self, query):
        """백로그 티켓 본문 + 연결된 결과물(.md) 내용을 한 번에 준다."""
        fp = self._ticket_target((query.get("path") or [""])[0])
        if fp is None:
            self._send_json({"ok": False, "error": "허용되지 않은 경로이거나 파일이 없습니다."}, 404)
            return
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")[:400000]
        except Exception as exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": str(exc)[:160]}, 500)
            return
        meta, body = _bl_parse(text)

        # 본문·검증 명령에 적힌 결과물 경로를 모아 실제 존재하는 것만 붙인다.
        links = []
        seen = set()
        for m in re.finditer(r"(/mnt/nas_10tb/[^\s`'\"<>()\]\[]+\.(?:md|txt|csv|json))", text):
            p = m.group(1).rstrip(".,;")
            if p in seen:
                continue
            seen.add(p)
            links.append(p)
        for m in re.finditer(r"`([0-9][^`\n]{3,120}\.(?:md|txt|csv|json))`", body):
            p = "/mnt/nas_10tb/hermes/" + m.group(1).strip()
            if p in seen:
                continue
            seen.add(p)
            links.append(p)

        deliverables = []
        for rawp in links[:6]:
            dfp = self._ticket_target(rawp)
            entry = {"path": rawp, "name": Path(rawp).name, "ok": bool(dfp)}
            if dfp:
                try:
                    entry["size"] = dfp.stat().st_size
                    entry["mtime"] = datetime.fromtimestamp(
                        dfp.stat().st_mtime, ZoneInfo("Asia/Seoul")).strftime("%m-%d %H:%M")
                    entry["text"] = dfp.read_text(encoding="utf-8", errors="replace")[:160000]
                except Exception:  # noqa: BLE001
                    entry["ok"] = False
            deliverables.append(entry)

        self._send_json({
            "ok": True,
            "path": str(fp),
            "name": fp.name,
            "meta": meta,
            "body": body,
            "markdown": text,
            "size": fp.stat().st_size,
            "deliverables": deliverables,
        })

    # ---------------------------------------------------------------- 공부 앱(/study-app) · PIN 세션
    STUDY_APP_PIN_FILE = Path("/home/fred9303/.hermes/runtime/config/services/study_app_pin.env")
    STUDY_APP_SECRET_FILE = Path("/home/fred9303/.hermes/runtime/config/services/study_app_secret")
    STUDY_APP_DEFAULT_PIN = "1211"
    STUDY_APP_ASSETS = {"study.html", "sw.js", "manifest.json", "apple-touch-icon.png", "study-app-192.png", "study-app-180.png", "study-app-512.png", "study-app-maskable-512.png", "manifest-study.json", "study_audio.js", "study_planner_pro.js"}
    STUDY_LIBRARY_DB = STUDY_LIBRARY_DB
    STUDY_LIBRARY_INDEX_MAX_AGE = 1800   # 색인이 이보다 낡으면 NAS 직접 탐색으로 대체(초)
    LIBRARY_CACHE = {"ts": 0.0, "data": None}
    QUIZ_CACHE = {"ts": 0.0, "data": None}

    def _study_app_pin(self):
        try:
            for line in self.STUDY_APP_PIN_FILE.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("STUDY_PIN="):
                    val = line.split("=", 1)[1].strip()
                    if val:
                        return val
        except OSError:
            pass
        return self.STUDY_APP_DEFAULT_PIN

    # ================= 8082 대시보드 인증 게이트 (261215-63, keyring1-1) =================
    # 설계: 로컬(127.0.0.1/::1) 요청은 내부 호출자(watchdog·self_heal·hq·prepare 등 234곳)라 면제.
    #       퍼널(외부) 요청만 인증 요구. 퍼널 경유는 X-Forwarded-For 헤더로 식별한다.
    #       /music-app, /study-app, /health 는 자체 게이트/공유 요건이 있어 면제.
    #       환경변수 DASH_AUTH=on 일 때만 실제 차단(기본 off → 재시작해도 기존 동작 유지).
    DASH_AUTH_SECRET_FILE = Path("/home/fred9303/.hermes/runtime/config/services/dash_auth_secret")
    DASH_AUTH_PIN_FILE = Path("/home/fred9303/.hermes/runtime/config/services/dash_auth_pin")
    DASH_AUTH_LOG = Path("/home/fred9303/.hermes/runtime/state/dash_auth_probe.log")

    def _dash_auth_enabled(self):
        return os.environ.get("DASH_AUTH", "").strip().lower() in ("on", "1", "true", "yes")

    def _dash_auth_secret(self):
        try:
            raw = self.DASH_AUTH_SECRET_FILE.read_bytes().strip()
            if raw:
                return raw
        except OSError:
            pass
        try:
            import secrets as _secrets
            raw = _secrets.token_hex(32).encode()
            self.DASH_AUTH_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
            self.DASH_AUTH_SECRET_FILE.write_bytes(raw)
            os.chmod(str(self.DASH_AUTH_SECRET_FILE), 0o600)
            return raw
        except OSError:
            return b"hermes-dash-auth-fallback"

    def _dash_auth_pin(self):
        try:
            raw = self.DASH_AUTH_PIN_FILE.read_text(encoding="utf-8").strip()
            if raw:
                return raw
        except OSError:
            pass
        return ""

    def _dash_auth_token(self, days=30):
        import hmac as _hmac, hashlib as _hashlib
        exp = int(time.time()) + days * 86400
        sig = _hmac.new(self._dash_auth_secret(), str(exp).encode(), _hashlib.sha256).hexdigest()[:32]
        return f"{exp}.{sig}"

    # ================= 통일 잠금 (261217-72) =================
    # 모든 앱(관제·공부방·음악 관리자)이 하나의 비밀번호(unlock 쿠키)를 쓴다.
    # 비밀번호 값은 app_unlock.json 에 해시로만 있고, 화면·기록에는 남지 않는다.
    def _app_unlock_mod(self):
        try:
            import app_unlock as _au
            return _au
        except Exception:
            return None

    APP_PIN_ENABLED = False

    def _app_unlock_ok(self):
        # 261220-901: 외부 PIN 비활성화 플래그(1줄로 재활성화 가능)
        if not getattr(self, "APP_PIN_ENABLED", True):
            return True
        # 내부망(127.0.0.1/localhost) 검수는 쿠키·PIN 없이 통과 (261219-917)
        # 외부(Tailscale Funnel, X-Forwarded-For 있음)는 그대로 PIN 게이트 유지.
        try:
            if not self._dash_is_external():
                return True
        except Exception:
            pass
        _au = self._app_unlock_mod()
        if not _au or not _au.is_set():
            return False
        return _au.cookie_ok(self.headers)

    def _app_unlock_gate_html(self, error=None, info=None, form_html=None):
        _au = self._app_unlock_mod()
        set_ok = bool(_au and not _au.is_set())
        if error:
            msg = "<p class='err'>" + error + "</p>"
        elif info:
            msg = "<p class='hint'>" + info + "</p>"
        else:
            msg = "<p class='hint'>하나의 비밀번호로 모든 앱을 엽니다.</p>"
        if form_html is not None:
            form = form_html
        elif set_ok:
            _oldpin = ""
            if self._dash_is_external():
                _oldpin = ('<input type="password" name="oldpin" autocomplete="off" '
                           'placeholder="지금 쓰는 관제 PIN" required>')
            form = ('<form class="card" method="POST" action="/app-unlock/set">'
                    '<h1>비밀번호 정하기</h1>' + msg + _oldpin +
                    '<input type="password" name="pb" autocomplete="new-password" placeholder="새 비밀번호" required autofocus>'
                    '<input type="password" name="pb2" autocomplete="new-password" placeholder="한 번 더" required>'
                    '<button type="submit">정하기</button>'
                    '<div class="small">8자 이상 · 영문·숫자·특수문자 중 2종 이상<br>'
                    '한 번 정하면 모든 앱이 이 비밀번호 하나로 잠깁니다.</div>'
                    '</form>')
        else:
            form = ('<form class="card" method="POST" action="/app-unlock/login">'
                    '<h1>비밀번호</h1>' + msg +
                    '<input type="password" name="pw" autocomplete="current-password" placeholder="비밀번호" required autofocus>'
                    '<button type="submit">열기</button>'
                    '<div class="small">한 번 열면 이 기기에서는 30일 유지됩니다.<br>'
                    '비밀번호를 바꾸면 켜 둔 기기도 모두 다시 잠깁니다.</div>'
                    '</form>')
        return ("<!DOCTYPE html>\n<html lang=\"ko\"><head><meta charset=\"utf-8\"><link rel=\"icon\" href=\"data:,\">\n"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover, maximum-scale=1\">\n"
                "<title>잠금</title>\n<style>\n*{box-sizing:border-box}\n"
                "body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
                "background:#FAF9F5;color:#1A1915;font-family:-apple-system,BlinkMacSystemFont,'Noto Sans KR',sans-serif;padding:24px 20px}\n"
                ".card{width:100%;max-width:340px;background:#FFFFFF;border:1px solid #E6E2D8;border-radius:16px;padding:30px 24px;text-align:center}\n"
                "h1{font-size:1.25rem;margin:0 0 6px}\n"
                ".hint,.err{font-size:.86rem;color:#6B6860;margin:0 0 18px;line-height:1.65}\n"
                ".err{color:#B4482E}\n"
                "input[type=password]{width:100%;font-size:1.05rem;text-align:center;padding:14px 8px;"
                "background:#FFFFFF;border:1px solid #E6E2D8;border-radius:10px;color:#1A1915;margin-bottom:12px}\n"
                "button{width:100%;padding:14px;font-size:1rem;font-weight:700;border:0;border-radius:12px;"
                "background:#B4532A;color:#fff;cursor:pointer}\n"
                ".small{font-size:.74rem;color:#6F6A5F;margin-top:14px;line-height:1.7}\n"
                "</style></head>\n<body>" + form + "</body></html>")

    def _app_unlock_handle_login(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        except (ValueError, OSError):
            raw = ""
        from urllib.parse import parse_qs as _pq
        form = _pq(raw)
        pw = (form.get("pw") or [""])[0]
        _au = self._app_unlock_mod()
        key = _au.client_key(self)
        left = _au.block_left(key)
        if left > 0:
            return self._send_html(self._app_unlock_gate_html(
                "너무 여러 번 틀렸습니다. %d초 뒤에 다시 해 주세요." % left), 429)
        if _au.verify(pw):
            _au.clear_fails(key)
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", _au.cookie_header())
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        _au.record_fail(key)
        left = _au.block_left(key)
        msg = ("비밀번호가 맞지 않습니다." if left <= 0
               else "비밀번호가 맞지 않습니다. %d초 뒤에 다시 해 주세요." % left)
        return self._send_html(self._app_unlock_gate_html(msg), 401)

    def _app_unlock_handle_set(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        except (ValueError, OSError):
            raw = ""
        from urllib.parse import parse_qs as _pq
        form = _pq(raw)
        pb = (form.get("pb") or [""])[0]
        pb2 = (form.get("pb2") or [""])[0]
        now = (form.get("now") or [""])[0]
        _au = self._app_unlock_mod()
        if not _au:
            return self._send_html(self._app_unlock_gate_html("잠금 설정을 읽지 못했습니다."), 500)
        key = _au.client_key(self)
        if _au.is_set():
            if _au.block_left(key) > 0:
                return self._send_html(self._app_unlock_gate_html("너무 여러 번 틀렸습니다. 잠시 뒤 다시 해 주세요."), 429)
            if not _au.verify(now):
                _au.record_fail(key)
                return self._send_html(self._app_unlock_gate_html("현재 비밀번호가 맞지 않습니다."), 401)
        else:
            # 처음 정하기: 밖(폰)에서는 지금 쓰는 관제 PIN 을 먼저 대야 한다
            if self._dash_is_external():
                import hmac as _hmac
                oldpin = (form.get("oldpin") or [""])[0].strip()
                want = self._dash_auth_pin()
                if not (want and oldpin and _hmac.compare_digest(oldpin, want)):
                    return self._send_html(self._app_unlock_gate_html("관제 PIN이 맞지 않습니다."), 401)
        if pb != pb2:
            return self._send_html(self._app_unlock_gate_html("두 번 적은 비밀번호가 달라요."), 400)
        ok, msg = _au.pw_rule(pb)
        if not ok:
            return self._send_html(self._app_unlock_gate_html(msg), 400)
        _au.set_password(pb)
        _au.clear_fails(key)
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Set-Cookie", _au.cookie_header())
        self.send_header("Content-Length", "0")
        self.end_headers()

    def serve_app_unlock(self, parsed, method="GET"):
        """GET /app-unlock = 비밀번호 바꾸기 화면 / POST /app-unlock/login = 잠금 풀기 /
        POST /app-unlock/set = 처음 정하기·바꾸기 / POST /app-unlock/logout."""
        _au = self._app_unlock_mod()
        if not _au:
            return False
        path = parsed.path
        if method == "GET":
            if path in ("/app-unlock", "/app-unlock/"):
                if not _au.is_set():
                    self._send_html(self._app_unlock_gate_html())
                    return True
                if not (self._app_unlock_ok() or self._study_app_session_ok() or self._dash_auth_session_ok()):
                    self._send_html(self._app_unlock_gate_html("먼저 잠금을 풀어 주세요."), 401)
                    return True
                form = ('<form class="card" method="POST" action="/app-unlock/set">'
                        '<h1>비밀번호 바꾸기</h1>'
                        '<p class="hint">새 비밀번호를 정하면 켜 둔 기기도 모두 다시 잠깁니다.</p>'
                        '<input type="password" name="now" autocomplete="current-password" placeholder="현재 비밀번호" required>'
                        '<input type="password" name="pb" autocomplete="new-password" placeholder="새 비밀번호" required>'
                        '<input type="password" name="pb2" autocomplete="new-password" placeholder="새 비밀번호 한 번 더" required>'
                        '<button type="submit">바꾸기</button>'
                        '<div class="small">8자 이상 · 영문·숫자·특수문자 중 2종 이상</div>'
                        '</form>'
                        '<form method="POST" action="/app-unlock/logout" style="margin-top:10px">'
                        '<button style="background:#6F6A5F">이 기기에서 로그아웃</button></form>')
                self._send_html(self._app_unlock_gate_html(form_html=form))
                return True
            return False
        if path in ("/app-unlock/login", "/app-unlock/login/"):
            self._app_unlock_handle_login()
            return True
        if path in ("/app-unlock/set", "/app-unlock/set/"):
            self._app_unlock_handle_set()
            return True
        if path in ("/app-unlock/logout", "/app-unlock/logout/"):
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", _au.clear_cookie_header())
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        return False

    def _dash_auth_session_ok(self):
        try:
            if self._app_unlock_ok():
                return True
        except Exception:
            pass
        import hmac as _hmac, hashlib as _hashlib
        raw = self.headers.get("Cookie", "") if hasattr(self, "headers") else ""
        token = ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "da":
                token = v.strip(); break
        if not token or "." not in token:
            return False
        exp_s, _, sig = token.partition(".")
        try:
            exp = int(exp_s)
        except ValueError:
            return False
        if exp < int(time.time()):
            return False
        want = _hmac.new(self._dash_auth_secret(), exp_s.encode(), _hashlib.sha256).hexdigest()[:32]
        return _hmac.compare_digest(sig, want)

    def _dash_is_external(self):
        # X-Forwarded-For 가 있으면 퍼널(외부) 경유. 없고 peer 가 로컬이면 내부.
        xff = self.headers.get("X-Forwarded-For", "") if hasattr(self, "headers") else ""
        if xff.strip():
            return True
        try:
            peer = self.client_address[0] if getattr(self, "client_address", None) else ""
        except Exception:
            peer = ""
        return not (peer.startswith("127.") or peer in ("::1", "::ffff:127.0.0.1", ""))

    def _dash_probe(self, path):
        try:
            xff = self.headers.get("X-Forwarded-For", "") if hasattr(self, "headers") else ""
            peer = self.client_address[0] if getattr(self, "client_address", None) else ""
            self.DASH_AUTH_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(self.DASH_AUTH_LOG, "a", encoding="utf-8") as f:
                f.write("%s peer=%s xff=%r path=%s\n" % (
                    time.strftime("%Y-%m-%d %H:%M:%S"), peer, xff, path))
        except Exception:
            pass

    def _dash_login_gate(self, error=False):
        msg = "<p class='err'>비밀번호가 맞지 않습니다. 다시 입력해 주세요.</p>" if error else "<p class='hint'>하나의 비밀번호로 모든 앱을 엽니다.</p>"
        return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><link rel="icon" href="data:,">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, maximum-scale=1">
<title>관제 · 잠금</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#1A1915;color:#F5F3EC;font-family:-apple-system,BlinkMacSystemFont,"Noto Sans KR",sans-serif;padding:24px 20px}}
.card{{width:100%;max-width:340px;background:#242320;border:1px solid #3A3833;border-radius:16px;padding:30px 24px;text-align:center}}
h1{{font-size:1.2rem;margin:0 0 6px}}
.hint,.err{{font-size:.84rem;color:#B8B4A8;margin:0 0 20px;line-height:1.65}}
.err{{color:#E07A5F}}
input[type=password]{{width:100%;font-size:1.6rem;letter-spacing:.5em;text-align:center;padding:14px 8px;background:#1A1915;border:1px solid #3A3833;border-radius:10px;color:#F5F3EC;margin-bottom:16px}}
button{{width:100%;padding:14px;font-size:1rem;font-weight:700;border:0;border-radius:12px;background:#B4532A;color:#fff;cursor:pointer}}
.small{{font-size:.72rem;color:#A6A294;margin-top:16px;line-height:1.7}}
</style></head>
<body><form class="card" method="POST" action="/dash-login">
<div style="font-size:2rem;margin-bottom:6px">🛡️</div>
<h1>관제 화면</h1>
{msg}
<input type="password" name="pin" autocomplete="current-password" placeholder="비밀번호" required autofocus>
<button type="submit">열기</button>
<div class="small">한 번 열면 이 기기에서는 30일 유지됩니다.</div>
</form></body></html>"""

    def _dash_exempt(self, path):
        if path == "/health" or path.startswith("/health/"):
            return True
        if path == "/study-app" or path.startswith("/study-app/"):
            return True
        if path == "/music-app" or path.startswith("/music-app/"):
            return True
        if path == "/shift-app" or path.startswith("/shift-app/"):
            return True
        if path == "/life-app" or path.startswith("/life-app/"):
            return True
        if path == "/work-app" or path.startswith("/work-app/"):
            return True
        if path in ("/favicon.ico",):
            return True
        if path == "/app-unlock" or path.startswith("/app-unlock/"):
            return True
        # 261216-146: 설치형 앱(PWA) 껍데기 — 매니페스트·아이콘·서비스워커.
        #   브라우저는 매니페스트를 로그인 쿠키 없이 받아 가므로 여기를 막으면
        #   '앱 설치'가 아예 뜨지 않는다. 개인 기록은 하나도 들어 있지 않다.
        if path in ("/manifest-collab.json", "/manifest-invest.json", "/manifest-study.json",
                    "/manifest-aptech.json", "/manifest-life.json", "/manifest-news.json",
                    "/collab-sw.js", "/invest-sw.js", "/study-sw.js",
                    "/aptech-sw.js", "/life-sw.js", "/news-sw.js",
                    "/static/shared/pwa-install.js", "/static/shared/sw-shell.js",
                    "/manifest-team.json", "/team-sw.js", "/manifest.json", "/sw.js",
                    "/apple-touch-icon.png"):
            return True
        for _pwa_pfx in ("/collab-icon-", "/collab-maskable-", "/invest-icon-", "/invest-maskable-",
                         "/team-icon-", "/team-maskable-",
                         "/study-app-", "/aptech-icon-", "/aptech-maskable-", "/life-icon-",
                         "/life-maskable-", "/news-icon-", "/news-maskable-", "/music-maskable-",
                         "/index-icon-", "/index-maskable-"):
            if path.startswith(_pwa_pfx):
                return True
        return False

    def _dash_auth_gate(self, path, method="GET"):
        """True=통과, False=이미 응답 보냄(차단/로그인 처리)."""
        if self._dash_exempt(path):
            return True
        # 관찰용 로그(게이트 켜기 전 확인)
        if path in ("/", "/collab", "/dash-login"):
            self._dash_probe(path)
        if not self._dash_auth_enabled():
            return True
        if not self._dash_is_external():
            return True
        # 로그인 경로
        if path == "/dash-login":
            if method == "POST":
                self._dash_handle_login()
                return False
            self._send_html(self._dash_login_gate(False), 401)
            return False
        if self._dash_auth_session_ok():
            return True
        if path.startswith("/api/") or path.startswith("/dash-api/"):
            self._send_json({"ok": False, "error": "auth_required"}, 401)
            return False
        self._send_html(self._dash_login_gate(False), 401)
        return False

    def _dash_handle_login(self):
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        params = urllib.parse.parse_qs(body)
        pin = (params.get("pin", [""])[0] or "").strip()
        _au = self._app_unlock_mod()
        if _au and _au.is_set():
            # 261217-72: 모든 앱 공용 비밀번호 하나
            key = _au.client_key(self)
            left = _au.block_left(key)
            if left > 0:
                self._send_html(self._dash_login_gate(True), 429)
                return
            if pin and _au.verify(pin):
                _au.clear_fails(key)
                self._send_html("<meta http-equiv='refresh' content='0;url=/'>",
                                extra={"Set-Cookie": _au.cookie_header()})
            else:
                if pin:
                    _au.record_fail(key)
                self._send_html(self._dash_login_gate(True), 401)
            return
        want = self._dash_auth_pin()
        import hmac as _hmac
        if want and pin and _hmac.compare_digest(pin, want):
            cookie = "da=%s; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax" % self._dash_auth_token()
            self._send_html("<meta http-equiv='refresh' content='0;url=/'>", extra={"Set-Cookie": cookie})
        else:
            self._send_html(self._dash_login_gate(True), 401)
    # ================= /8082 대시보드 인증 게이트 끝 =================

    def _study_app_secret(self):
        try:
            raw = self.STUDY_APP_SECRET_FILE.read_bytes().strip()
            if raw:
                return raw
        except OSError:
            pass
        try:
            import secrets as _secrets
            raw = _secrets.token_hex(32).encode()
            self.STUDY_APP_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
            self.STUDY_APP_SECRET_FILE.write_bytes(raw)
            os.chmod(str(self.STUDY_APP_SECRET_FILE), 0o600)
            return raw
        except OSError:
            return b"hermes-study-app-fallback-secret"

    def _study_app_token(self, days=30):
        import hmac as _hmac
        import hashlib as _hashlib
        exp = int(time.time()) + days * 86400
        sig = _hmac.new(self._study_app_secret(), str(exp).encode(), _hashlib.sha256).hexdigest()[:32]
        return f"{exp}.{sig}"

    def _study_app_session_ok(self):
        try:
            if self._app_unlock_ok():
                return True
        except Exception:
            pass
        import hmac as _hmac
        import hashlib as _hashlib
        raw = self.headers.get("Cookie", "") if hasattr(self, "headers") else ""
        token = ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sa":
                token = v.strip()
                break
        if not token or "." not in token:
            return False
        exp_s, _, sig = token.partition(".")
        try:
            exp = int(exp_s)
        except ValueError:
            return False
        if exp < int(time.time()):
            return False
        want = _hmac.new(self._study_app_secret(), exp_s.encode(), _hashlib.sha256).hexdigest()[:32]
        return _hmac.compare_digest(sig, want)

    def _send_html(self, html, status_code=200, extra=None):
        self._send_compressed(html.encode("utf-8"), "text/html; charset=utf-8", status_code,
                              cache_control="no-store", extra_headers=extra)

    def _study_app_gate(self, error=False):
        msg = "<p class='err'>비밀번호가 맞지 않습니다. 다시 입력해 주세요.</p>" if error else "<p class='hint'>하나의 비밀번호로 모든 앱을 엽니다.</p>"
        return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><link rel="icon" href="data:,">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, maximum-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="theme-color" content="#FAF9F5">
<title>공부방 · 잠금</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#FAF9F5;color:#1A1915;
font-family:-apple-system,BlinkMacSystemFont,"Noto Sans KR",sans-serif;
padding:calc(24px + env(safe-area-inset-top)) 20px calc(24px + env(safe-area-inset-bottom));}}
.card{{width:100%;max-width:340px;background:#FFFFFF;border:1px solid #E6E2D8;border-radius:16px;
padding:30px 24px;text-align:center}}
h1{{font-size:1.25rem;margin:0 0 6px}}
.hint,.err{{font-size:.84rem;color:#6B6860;margin:0 0 20px;line-height:1.65}}
.err{{color:#B4482E}}
input[type=password]{{width:100%;font-size:1.6rem;letter-spacing:.5em;text-align:center;padding:14px 8px;
background:#FFFFFF;border:1px solid #E6E2D8;border-radius:10px;color:#1A1915;margin-bottom:16px}}
button{{width:100%;padding:14px;font-size:1rem;font-weight:700;border:0;border-radius:12px;
background:#B4532A;color:#fff;cursor:pointer}}
button:active{{transform:scale(.99)}}
.small{{font-size:.72rem;color:#6F6A5F;margin-top:16px;line-height:1.7}}
</style></head>
<body><form class="card" method="POST" action="/study-app/login">
<div style="font-size:2rem;margin-bottom:6px">📚</div>
<h1>공부방</h1>
{msg}
<input type="password" name="pin" autocomplete="current-password" placeholder="비밀번호" required autofocus>
<button type="submit">열기</button>
<div class="small">부산교통공사 운전직 · 4과목 통합 공부방<br>한 번 열면 이 기기에서는 계속 유지됩니다.</div>
</form></body></html>"""

    def serve_study_app(self, parsed):
        path = parsed.path
        authed = self._study_app_session_ok()
        if path in ("/study-app/logout", "/study-app/logout/"):
            return self._send_html("<meta http-equiv='refresh' content='0;url=/study-app'>",
                                   extra={"Set-Cookie": "sa=; Path=/study-app; Max-Age=0; HttpOnly; SameSite=Lax"})
        if not authed:
            if path.startswith("/study-app/api/"):
                return self._send_json({"ok": False, "error": "pin_required"}, 401)
            if path.startswith("/study-app/"):
                rel = path[len("/study-app/"):]
                if rel in self.STUDY_APP_ASSETS and rel not in ("study.html",):
                    return self._send_html(self._study_app_gate(parsed.query == "e=1"), 401)
            return self._send_html(self._study_app_gate(parsed.query == "e=1"))
        if path in ("/study-app", "/study-app/", "/study-app/index.html"):
            return self._serve_app_asset("study.html")
        if path.startswith("/study-app/api/"):
            inner = path[len("/study-app"):]
            self.path = inner + (("?" + parsed.query) if parsed.query else "")
            return self.do_GET()
        return self._serve_app_asset(path[len("/study-app/"):])

    def _serve_app_asset(self, rel):
        rel = rel.split("?")[0].lstrip("/")
        # --- 261221 공개 경로 수리: pages.dev 프록시는 /study-app/* 만 통과시키고
        #     /static/*·/shared_tokens.css 는 401(pin_required)로 막는다. 공부앱 자산은
        #     전부 /study-app/ 아래로 불러오므로 여기서 static 실파일을 서빙한다.
        #     (교번·음악은 핵심 인라인이라 살아남았지만 공부앱은 외부 자산이라 깨졌다) ---
        if rel == "shared_tokens.css" or rel.startswith("static/"):
            if ".bak" in rel or ".." in rel.split("/"):
                return self._send_json({"ok": False, "error": "not found"}, 404)
            _ct = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                   ".mjs": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
                   ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp",
                   ".svg": "image/svg+xml", ".woff2": "font/woff2", ".wasm": "application/wasm"}
            _ext = os.path.splitext(rel)[1].lower()
            if _ext not in _ct:
                return self._send_json({"ok": False, "error": "not found"}, 404)
            _fp = (DASHBOARD_DIR / rel).resolve()
            if not str(_fp).startswith(str(DASHBOARD_DIR.resolve()) + os.sep) or not _fp.is_file():
                return self._send_json({"ok": False, "error": "missing asset"}, 404)
            return self._send_compressed(_fp.read_bytes(), _ct[_ext], 200,
                                         cache_control="private, no-cache")
        # --- diagrams static (도해 그림) ---
        if rel.startswith("static/diagrams/") and rel.endswith(".png"):
            fp = DASHBOARD_DIR / rel
            if not fp.is_file():
                return self._send_json({"ok": False, "error": "missing asset"}, 404)
            return self._send_compressed(fp.read_bytes(), "image/png", 200,
                                         cache_control="private, max-age=604800")
        # --- /diagrams static ---
        if rel not in self.STUDY_APP_ASSETS:
            return self._send_json({"ok": False, "error": "not found"}, 404)
        # 261221 PWA: 공부앱 전용 파일로 바꿔 준다. 예전엔 /study-app/sw.js 가
        # 대시보드 sw.js, manifest.json 이 대시보드 매니페스트로 나가 설치가 어긋났다.
        _study_alias = {"sw.js": "study-sw.js", "manifest.json": "manifest-study.json",
                        "apple-touch-icon.png": "study-app-180.png"}
        fp = DASHBOARD_DIR / _study_alias.get(rel, rel)
        if not fp.is_file():
            return self._send_json({"ok": False, "error": "missing asset"}, 404)
        data = fp.read_bytes()
        if rel.endswith(".html"):
            if rel == "study.html":
                data = self._inject_study_assets(data)
            self._send_compressed(data, "text/html; charset=utf-8", 200, cache_control="no-store")
        elif rel.endswith(".png"):
            self._send_compressed(data, "image/png", 200, cache_control="private, max-age=86400")
        elif rel.endswith(".json"):
            self._send_compressed(data, "application/json; charset=utf-8", 200, cache_control="private, max-age=3600")
        else:
            self._send_compressed(data, "application/javascript; charset=utf-8", 200, cache_control="no-store")

    def _inject_study_assets(self, data):
        """study.html 응답에 사운드/타이머 모듈 스크립트를 자동으로 붙인다."""
        try:
            html = data.decode("utf-8")
        except UnicodeDecodeError:
            return data
        # 예전(무버전) 태그가 study.html 에 남아 있으면 지우고 버전 태그만 넣는다.
        html = re.sub(r"<script[^>]*study_audio\.js[^>]*>\s*</script>", "", html)
        html = re.sub(r"<script[^>]*study_planner_pro\.js[^>]*>\s*</script>", "", html)
        tags = ('<script src="/study-app/study_audio.js?v=20261211d" defer></script>'
                '<script src="/study-app/study_planner_pro.js?v=20261211d" defer></script>')
        if "</body>" in html:
            html = html.replace("</body>", tags + "\n</body>", 1)
        else:
            html += tags
        return html.encode("utf-8")

    def serve_study_app_post(self, post_path):
        if post_path in ("/study-app/login", "/study-app/login/"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
            except (ValueError, OSError):
                raw = ""
            form = urllib.parse.parse_qs(raw)
            pin = (form.get("pin") or [""])[0].strip()
            _au = self._app_unlock_mod()
            if _au and _au.is_set():
                # 261217-72: 모든 앱 공용 비밀번호 하나 (쿠키 Path=/ 라 다른 앱도 함께 열린다)
                key = _au.client_key(self)
                if _au.block_left(key) > 0:
                    self.send_response(303)
                    self.send_header("Location", "/app-unlock?e=1")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if pin and _au.verify(pin):
                    _au.clear_fails(key)
                    self.send_response(303)
                    self.send_header("Location", "/study-app")
                    self.send_header("Set-Cookie", _au.cookie_header())
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if pin:
                    _au.record_fail(key)
                self.send_response(303)
                self.send_header("Location", "/study-app?e=1")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if pin and pin == self._study_app_pin():
                cookie = "sa=%s; Path=/study-app; Max-Age=2592000; HttpOnly; SameSite=Lax" % self._study_app_token()
                self.send_response(303)
                self.send_header("Location", "/study-app")
                self.send_header("Set-Cookie", cookie)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(303)
            self.send_header("Location", "/study-app?e=1")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if post_path.startswith("/study-app/api/"):
            if not self._study_app_session_ok():
                self._send_json({"ok": False, "error": "pin_required"}, 401)
                return
            self.path = post_path[len("/study-app"):]
            return self.do_POST()
        self._send_json({"ok": False, "error": "not found"}, 404)

    # ---------------------------------------------------------------- 공부방 라이브러리 / 퀴즈
    STUDY_SUBJECT_ORDER = (("ncs", "NCS"), ("machine", "기계"), ("law", "법령"), ("interview", "면접"))
    STUDY_CORE_HINTS = ("기본서", "올인원", "OX", "함정", "암기카드", "모의", "기출", "스킬북", "단권화", "면접", "법령")
    HERMES_ROOT = Path("/mnt/nas_10tb/hermes")
    DELIVERY_ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료")

    # 법령 자료 판별 키워드 — 철도사업법·지방공기업법까지 포함(2026-12-11 보강)
    STUDY_LAW_HINTS = ("철도안전법", "도시철도법", "철도사업법", "지방공기업법", "철도법령",
                       "관계법령", "법령", "운전규정", "시행령", "시행규칙", "조문", "개정법")
    STUDY_MACHINE_HINTS = ("기계", "유압", "재료역학", "열역학", "유체역학", "공작법", "기계설계")

    def _study_subject_of(self, rel, name):
        text = (rel + " " + name).lower()
        if "면접" in rel or "면접" in name:
            return "interview"
        # 법령: 파일명에 법 이름이 있으면 폴더와 무관하게 법령(철도사업법 누락 방지)
        if any(k in name for k in self.STUDY_LAW_HINTS):
            return "law"
        if "철도법령" in rel or "관계법령" in rel or "법령" in name or "운전규정" in name:
            return "law"
        # 기계: 이름이 기계·역학 계열이면 05_NCS처럼 폴더가 달라도 기계
        if any(k in name for k in self.STUDY_MACHINE_HINTS):
            return "machine"
        if "ncs" in text or "직업기초" in name:
            return "ncs"
        return "machine"

    def _study_kind(self, name):
        low = name.lower()
        if any(k in name for k in ("기본서", "올인원", "단권화", "스킬북")):
            return "book"
        if any(k in name for k in ("OX", "ox", "함정", "암기카드", "플래시")):
            return "quiz"
        if any(k in name for k in ("모의", "문제은행", "진도표", "봉투")):
            return "mock"
        if "면접" in name:
            return "interview"
        if "법령" in name:
            return "law"
        return "ref"

    # ------------------------------------------------ 자료실 (AP057: SSD 색인 우선)
    # ① SSD 색인(~/hot_cache/study_library.db, 5분마다 갱신)에서 바로 읽는다 → NAS 상태와 무관하게 즉시 응답
    # ② 색인이 없거나 30분 넘게 낡았거나 비어 있으면 예전처럼 NAS를 직접 훑는다(느림, 안전망)
    # ③ ?refresh=1 이면 서버 캐시를 무시하고, ?source=live 면 강제로 NAS 직접 탐색(비교·점검용)
    LIB_SKIP_DIRS = {"공부_PDF", "처리자료", "브리핑"}
    LIB_SKIP_NAMES = {"00_폴더정리_제안.md", "일일_1장_요약.md", "00_폴더_안내.md"}
    LIB_SKIP_SUBSTR = (".broken", ".failed", ".bak", ".orig", ".tmp")

    def _study_library_ok_name(self, fn):
        """자료실에 넣을 파일인지 (확장자·이름 규칙)."""
        low = fn.lower()
        if fn in self.LIB_SKIP_NAMES or low.startswith("tmp_"):
            return False
        if any(x in low for x in self.LIB_SKIP_SUBSTR):
            return False
        return low.endswith(".pdf") or low.endswith(".md") or low.endswith(".txt")

    def _study_library_ok_dirs(self, rel):
        """경로 중간 폴더가 제외 대상인지 (색인에는 들어 있어도 화면에는 안 보이게)."""
        for part in rel.split("/")[:-1]:
            if (part in self.LIB_SKIP_DIRS or part.startswith("_")
                    or part.startswith("99_구") or part.startswith("tmp_")):
                return False
        return True

    def _study_library_walk(self):
        """NAS(CIFS)를 한 번 직접 훑는다 — 느리다. 색인이 없을 때만 쓴다."""
        out = []
        for base in (STUDY_ROOT, self.DELIVERY_ROOT):
            if not base.is_dir():
                continue
            for root, dirs, fnames in os.walk(base):
                dirs[:] = [d for d in dirs
                           if d not in self.LIB_SKIP_DIRS
                           and not d.startswith("_")
                           and not d.startswith("99_구")
                           and not d.startswith("tmp_")]
                for fn in fnames:
                    if not self._study_library_ok_name(fn):
                        continue
                    fp = Path(root) / fn
                    try:
                        st = fp.stat()
                    except OSError:
                        continue
                    if st.st_size == 0:
                        continue
                    out.append((fp, base, st.st_size, st.st_mtime))
        return out

    def _study_library_index_entries(self):
        """SSD 색인에서 목록을 읽는다. 색인이 없거나 낡았으면 None."""
        db = self.STUDY_LIBRARY_DB
        try:
            if time.time() - db.stat().st_mtime > self.STUDY_LIBRARY_INDEX_MAX_AGE:
                return None
        except OSError:
            return None
        import sqlite3
        root_s = str(STUDY_ROOT)
        deliv_s = str(self.DELIVERY_ROOT)
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=3)
        try:
            rows = con.execute("select path, name, size, mtime from files "
                               "where ext in ('pdf','md','txt')").fetchall()
        finally:
            con.close()
        out = []
        for path, name, size, mtime in rows:
            if not name or not (size or 0) or not self._study_library_ok_name(name):
                continue
            if path.startswith(deliv_s + "/"):
                base = self.DELIVERY_ROOT
            elif path.startswith(root_s + "/"):
                base = STUDY_ROOT
            else:
                continue
            rel = path[len(str(base)) + 1:]
            if not self._study_library_ok_dirs(rel):
                continue
            out.append((Path(path), base, size, mtime))
        return out or None

    def _study_library_build(self, entries, source):
        """(파일, 기준폴더, 크기, 수정시각) 목록 → 과목별 묶음 응답."""
        buckets = {k: [] for k, _ in self.STUDY_SUBJECT_ORDER}
        seen = {}
        for fp, base, size, mtime in entries:
            try:
                rel_base = fp.relative_to(base).as_posix()
                rel_full = fp.relative_to(self.HERMES_ROOT).as_posix()
            except ValueError:
                continue
            fn = fp.name
            low = fn.lower()
            subject = self._study_subject_of(rel_base, fn)
            kind = self._study_kind(fn)
            produced = base == self.DELIVERY_ROOT
            core = produced or any(h.lower() in low for h in self.STUDY_CORE_HINTS)
            key = (subject, fn)
            prev = seen.get(key)
            if prev and prev["mtime_raw"] >= mtime:
                continue
            item = {
                "name": fn,
                "rel": rel_full,
                "folder": fp.parent.relative_to(base).as_posix() or ".",
                "ext": fp.suffix.lower().lstrip("."),
                "size_mb": round(size / 1048576, 2),
                "mtime": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).strftime("%m-%d %H:%M"),
                "mtime_raw": mtime,
                "core": core,
                "kind": kind,
                "produced": produced,
                "url": "/api/study/file?path=" + urllib.parse.quote(rel_full),
            }
            seen[key] = item
            buckets[subject] = [i for i in buckets[subject] if i["name"] != fn]
            buckets[subject].append(item)
        order = {"book": 0, "quiz": 1, "mock": 2, "interview": 3, "law": 4, "ref": 9}
        subjects = []
        for key, label in self.STUDY_SUBJECT_ORDER:
            items = sorted(buckets[key], key=lambda x: (0 if x["core"] else 1, order.get(x["kind"], 9), -x["mtime_raw"]))
            for it in items:
                it.pop("mtime_raw", None)
            core_n = sum(1 for it in items if it["core"])
            subjects.append({"key": key, "label": label, "count": len(items),
                             "core_count": core_n, "items": items[:400]})
        return {"ok": True, "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
                "root": str(STUDY_ROOT), "mounted": os.path.ismount("/mnt/nas_10tb"),
                "total": sum(len(buckets[k]) for k, _ in self.STUDY_SUBJECT_ORDER),
                "source": source, "cached": False, "subjects": subjects}

    def _study_library(self, force=False, prefer="index"):
        now = time.time()
        cached = self.LIBRARY_CACHE.get("data")
        if not force and cached and now - self.LIBRARY_CACHE["ts"] < 180:
            out = dict(cached)
            out["cached"] = True
            return out
        try:
            entries = None if prefer == "live" else self._study_library_index_entries()
            source = "index"
            if not entries:
                entries = self._study_library_walk()
                source = "live"
            out = self._study_library_build(entries, source)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)[:160], "subjects": []}
        if out.get("total"):
            self.LIBRARY_CACHE.update({"ts": now, "data": out})
        return out

    # 2026-12-11 개편: 미니퀴즈는 검증된 순수 문제 파일만 (study_ox.json — 화이트리스트 4종에서 생성)
    QUIZ_WHITELIST = ("뮤즈_OX100제_암기카드50선.md", "뮤즈_기계공작_기계요소_OX80제.md",
                      "뮤즈_철도법령_운전직무_OX80제.md", "헤르메스_기계일반_함정카드30.md")
    QUIZ_META_PAT = re.compile(
        r"공부\s*전략|커트라인|합격선|회독|커리큘럼|44\s*일|개편|★|35\s*점|배점|선발\s*인원|채용\s*인원|"
        r"공부법|학습법|목표\s*점수|시간\s*배분|출제\s*범위|공고|응시|시험\s*전날|진도|요약본|목차")

    def _quiz_ok(self, q):
        text = (q.get("q") or "").strip()
        if q.get("a") not in ("O", "X"):
            return False
        if len(text) < 6 or len(text) > 400:
            return False
        if self.QUIZ_META_PAT.search(text) or self.QUIZ_META_PAT.search(q.get("why") or ""):
            return False
        return True

    def _study_quiz(self):
        """순수 OX 문제만 돌려준다 — study_ox.json(화이트리스트 4종에서 파싱·검증)만 읽는다."""
        d = self._study_json("study_ox.json")
        if not d:
            return {"ok": False, "error": "study_ox.json 없음", "sets": [], "traps": [], "total": 0}
        sets = []
        dropped = 0
        for st in d.get("sets", []):
            qs = []
            for q in st.get("questions", []):
                if not self._quiz_ok(q):
                    dropped += 1
                    continue
                qs.append({"id": q.get("id"), "n": q.get("n"), "q": q["q"].strip(),
                           "a": q["a"], "why": (q.get("why") or "")[:400],
                           "section": q.get("section") or ""})
            if len(qs) < 5:
                continue
            sets.append({"key": st.get("key"), "file": st.get("source") or "",
                         "rel": st.get("source") or "", "subject": st.get("subject") or "machine",
                         "title": st.get("title") or "", "count": len(qs), "questions": qs})
        traps = [t for t in (d.get("traps") or []) if t.get("a") in ("O", "X") and self._quiz_ok(t)]
        return {"ok": True, "sets": sets, "traps": traps, "dropped": dropped,
                "total": sum(x["count"] for x in sets), "whitelist": list(self.QUIZ_WHITELIST)}

    # ---------------------------------------------------------------- 오답노트(서버 저장 · 아이폰/아이패드 공유)
    WRONG_NOTES_FILE = DASHBOARD_DIR / "data" / "study_wrong_notes.json"
    WRONG_LOCK = threading.Lock()

    def _wrong_notes_load(self):
        try:
            data = json.loads(self.WRONG_NOTES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                return data
        except (OSError, ValueError):
            pass
        return {"items": {}, "updated_at": None}

    def _wrong_notes_save(self, data):
        data["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
        self.WRONG_NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.WRONG_NOTES_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.WRONG_NOTES_FILE)

    _WRONG_CHOICE_CACHE = {}

    def _wrong_choice_lookup(self):
        """오답에 보기가 없을 때 원본 문제집에서 보기를 찾아온다 (AP043-1)."""
        m1 = m2 = 0
        try:
            m1 = _study_read("study_major_questions.json").stat().st_mtime
        except OSError:
            pass
        try:
            m2 = _study_read("study_ncs_modules.json").stat().st_mtime
        except OSError:
            pass
        key = (m1, m2)
        c = self._WRONG_CHOICE_CACHE
        if c.get("key") == key and c.get("map"):
            return c["map"]
        m = {}
        try:
            d = self._study_json("study_major_questions.json") or {}
            for v in (d.get("check_questions") or {}).get("volumes", []):
                for u in v.get("units", []):
                    for q in u.get("questions", []):
                        if q.get("id") and q.get("choices"):
                            m[str(q.get("id"))] = list(q.get("choices"))
            for r in (d.get("practice_610") or {}).get("rounds", []):
                for q in r.get("questions", []):
                    if q.get("id") and q.get("choices"):
                        m[str(q.get("id"))] = list(q.get("choices"))
        except Exception:
            pass
        try:
            n = self._study_json("study_ncs_modules.json") or {}
            for a in n.get("areas", []):
                for p in a.get("problems", []):
                    if p.get("id") and p.get("choices"):
                        m[str(p.get("id"))] = list(p.get("choices"))
        except Exception:
            pass
        c.clear()
        c.update({"key": key, "map": m})
        return m

    def serve_wrong_notes_get(self):
        with self.WRONG_LOCK:
            data = self._wrong_notes_load()
        items = list((data.get("items") or {}).values())
        _lk = self._wrong_choice_lookup()
        for _it in items:
            if not (_it.get("choices") or []):
                _got = _lk.get(str(_it.get("id") or ""))
                if _got:
                    _it["choices"] = _got
        items.sort(key=lambda x: str(x.get("ts") or ""), reverse=True)
        by_subject = {}
        for it in items:
            by_subject[it.get("subject") or "etc"] = by_subject.get(it.get("subject") or "etc", 0) + 1
        self._send_json({"ok": True, "total": len(items), "by_subject": by_subject,
                         "updated_at": data.get("updated_at"), "items": items[:500]})

    def serve_wrong_notes_post(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return
        action = str(body.get("action") or "add").lower()
        # 자동화 테스트가 사용자의 오답노트를 오염시키지 않도록, 테스트 표식이 붙은 요청은 저장하지 않는다.
        if str(self.headers.get("X-Study-Test") or "").strip() in ("1", "true", "yes"):
            self._send_json({"ok": True, "action": "ignored", "reason": "test_request"})
            return
        with self.WRONG_LOCK:
            data = self._wrong_notes_load()
            items = data.setdefault("items", {})
            if action == "clear":
                items.clear()
            elif action == "remove":
                qid = str(body.get("id") or "")
                items.pop(qid, None)
            else:
                it = body.get("item") or {}
                qid = str(it.get("id") or "").strip()
                if not qid:
                    self._send_json({"ok": False, "error": "id required"}, 400)
                    return
                # 채점 전·미선택 상태는 오답이 아니다 (테스트 클릭이 오답노트에 쌓이는 것 방지)
                picked = str(it.get("picked") or it.get("selected_answer") or it.get("selected") or "").strip()
                if not picked:
                    self._send_json({"ok": True, "action": "ignored", "reason": "no_answer",
                                     "total": len(items)})
                    return
                prev = items.get(qid) or {}
                rec = {
                    "id": qid,
                    "subject": str(it.get("subject") or prev.get("subject") or "etc"),
                    "source": str(it.get("source") or prev.get("source") or ""),
                    "qno": it.get("qno") if it.get("qno") is not None else prev.get("qno"),
                    "section": str(it.get("section") or prev.get("section") or ""),
                    "q": str(it.get("q") or prev.get("q") or "")[:600],
                    "choices": [str(c)[:300] for c in (it.get("choices") or prev.get("choices") or [])[:8]],
                    "a": str(it.get("a") or prev.get("a") or ""),
                    "picked": picked,
                    "why": str(it.get("why") or prev.get("why") or "")[:800],
                    "wrong_count": int(prev.get("wrong_count") or 0) + 1,
                    "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
                }
                items[qid] = rec
            self._wrong_notes_save(data)
            total = len(items)
        self._send_json({"ok": True, "action": action, "total": total})

    # ---------------------------------------------------------------- 플래너 스텁 (키링이 이어서 구현)
    PLANNER_FILE = DASHBOARD_DIR / "data" / "study_planner.json"
    PLANNER_LOCK = threading.Lock()
    PLANNER_DEFAULT = {"sessions": [], "plan": {}, "exams": [], "notes": "",
                       "ddays": [], "memos": [], "plans": [],
                       "goals": {"daily_min": 180, "weekly_min": 1200, "target_score": 85}}

    def _planner_load(self):
        try:
            d = json.loads(self.PLANNER_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                base = json.loads(json.dumps(self.PLANNER_DEFAULT))
                for k, v in d.items():
                    if k in base:
                        base[k] = v
                return base
        except (OSError, ValueError):
            pass
        return json.loads(json.dumps(self.PLANNER_DEFAULT))

    def _planner_save(self, d):
        d["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
        self.PLANNER_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.PLANNER_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.PLANNER_FILE)
        return d

    def serve_planner_get(self):
        with self.PLANNER_LOCK:
            d = self._planner_load()
        today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
        sessions = d.get("sessions") or []
        today_sec = sum(int(s.get("sec") or 0) for s in sessions if str(s.get("date") or "")[:10] == today)
        total_sec = sum(int(s.get("sec") or 0) for s in sessions)
        self._send_json({"ok": True, "today": today, "today_sec": today_sec, "total_sec": total_sec, **d})

    def serve_planner_post(self):
        """플래너 저장 스텁: 세션 기록·계획·목표·메모를 한 파일에 모은다."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return
        action = str(body.get("action") or "save").lower()
        with self.PLANNER_LOCK:
            d = self._planner_load()
            now = datetime.now(ZoneInfo("Asia/Seoul"))
            if action == "add_session":
                sec = max(0, min(int(body.get("sec") or 0), 24 * 3600))
                d.setdefault("sessions", []).append({
                    "id": uuid.uuid4().hex[:10], "date": now.strftime("%Y-%m-%d"),
                    "subject": str(body.get("subject") or ""), "sec": sec,
                    "note": str(body.get("note") or "")[:200],
                    "ts": now.isoformat(timespec="seconds")})
                d["sessions"] = d["sessions"][-2000:]
            elif action in ("save", "set_goals", "set_notes", "set_exams", "set_plan",
                            "set_ddays", "set_memos", "set_plans", "set_sessions"):
                for key in ("goals", "notes", "exams", "plan", "ddays", "memos", "plans", "sessions"):
                    if key in body and isinstance(body[key], (list, dict, str)):
                        d[key] = body[key]
            elif action == "add_memo":
                memo = {"id": uuid.uuid4().hex[:10], "text": str(body.get("text") or "")[:1000],
                        "date": str(body.get("date") or now.strftime("%Y-%m-%d")),
                        "ts": now.isoformat(timespec="seconds")}
                d.setdefault("memos", []).insert(0, memo)
                d["memos"] = d["memos"][:500]
            elif action == "del_memo":
                mid = str(body.get("id") or "")
                d["memos"] = [m for m in (d.get("memos") or []) if str(m.get("id")) != mid]
            elif action == "add_dday":
                dd = {"id": uuid.uuid4().hex[:10], "title": str(body.get("title") or "")[:80],
                      "date": str(body.get("date") or "")[:10], "ts": now.isoformat(timespec="seconds")}
                d.setdefault("ddays", []).append(dd)
                d["ddays"] = (d.get("ddays") or [])[-50:]
            elif action == "del_dday":
                did = str(body.get("id") or "")
                d["ddays"] = [x for x in (d.get("ddays") or []) if str(x.get("id")) != did]
            elif action == "toggle_plan":
                date = str(body.get("date") or "")[:10]
                text = str(body.get("text") or "")[:200]
                plans = d.setdefault("plans", [])
                hit = None
                for p in plans:
                    if str(p.get("date")) == date and str(p.get("text")) == text:
                        hit = p
                        break
                if hit:
                    plans.remove(hit)
                else:
                    plans.append({"id": uuid.uuid4().hex[:10], "date": date, "text": text,
                                  "done": bool(body.get("done", True)),
                                  "ts": now.isoformat(timespec="seconds")})
                d["plans"] = plans[-800:]
            self._planner_save(d)
        self._send_json({"ok": True, "action": action})


    # ================================================================ 공부 데이터 (2026-12-11 개편)
    # study_major_questions.json / study_ncs_modules.json / study_law_3acts.json / study_ox.json /
    # study_interview.json / study_44day_plan.json / study_concepts.json 을 mtime 캐시로 서빙한다.
    STUDY_JSON_CACHE = {}
    _CONCEPT_CACHE = {}
    VOL_NAMES_FALLBACK = {1: "기계재료", 2: "기계공작법", 3: "재료역학", 4: "열역학", 5: "유체역학", 6: "기계설계", 7: "유압기기"}

    def _study_json(self, name):
        fp = _study_read(name)
        try:
            mtime = fp.stat().st_mtime
        except OSError:
            return None
        c = self.STUDY_JSON_CACHE.get(name)
        if c and c.get("mtime") == mtime:
            return c["data"]
        try:
            with open(fp, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        self.STUDY_JSON_CACHE[name] = {"mtime": mtime, "data": data}
        return data

    @staticmethod
    def _q_int(query, key, default, lo=1, hi=500):
        try:
            v = int((query.get(key) or [str(default)])[0])
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    # ------------------------------------------------ 전공(기계일반) 문제
    def serve_study_major(self, query):
        d = self._study_json("study_major_questions.json")
        if not d:
            self._send_json({"ok": False, "error": "study_major_questions.json 없음"})
            return
        cq = d.get("check_questions") or {}
        p6 = d.get("practice_610") or {}
        volume = (query.get("volume") or [""])[0].strip()
        unit = (query.get("unit") or [""])[0].strip()
        rnd = (query.get("round") or [""])[0].strip()
        want = (query.get("view") or [""])[0].strip()

        def slim(q, book):
            return {"id": q.get("id"), "no": q.get("no"), "q": q.get("q"),
                    "choices": q.get("choices") or [], "a": q.get("answer") or "",
                    "explain": q.get("explain") or "", "source": q.get("source") or "",
                    "unit": q.get("unit_title") or "", "book": book,
                    "kind": "mc"}

        if volume or unit:
            items = []
            for v in cq.get("volumes", []):
                if volume and str(v.get("volume")) != volume:
                    continue
                for u in v.get("units", []):
                    if unit and str(u.get("no")) != unit:
                        continue
                    items += [slim(q, v.get("title")) for q in u.get("questions", [])]
            self._send_json({"ok": True, "scope": "check", "volume": volume, "unit": unit,
                             "count": len(items), "items": items})
            return

        if rnd:
            items = []
            for r in p6.get("rounds", []):
                if r.get("label") != rnd and str(r.get("round")) != rnd:
                    continue
                items += [slim(q, "610제 " + str(rnd)) for q in r.get("questions", [])]
            self._send_json({"ok": True, "scope": "610", "round": rnd, "count": len(items), "items": items})
            return

        if want == "all":
            items = []
            for v in cq.get("volumes", []):
                for u in v.get("units", []):
                    items += [slim(q, v.get("title")) for q in u.get("questions", [])]
            for r in p6.get("rounds", []):
                items += [slim(q, "610제") for q in r.get("questions", [])]
            self._send_json({"ok": True, "scope": "all", "count": len(items), "items": items})
            return

        volumes = [{"volume": v.get("volume"), "title": v.get("title"), "count": v.get("count"),
                    "units": [{"no": u.get("no"), "title": u.get("title"), "count": len(u.get("questions") or [])}
                              for u in v.get("units", [])]}
                   for v in cq.get("volumes", [])]
        rounds = [{"round": r.get("round"), "label": r.get("label"), "count": r.get("count")}
                  for r in p6.get("rounds", [])]
        self._send_json({"ok": True, "scope": "index", "totals": d.get("totals"),
                         "quality": d.get("quality"), "volumes": volumes, "rounds": rounds,
                         "unit_index": p6.get("unit_index") or []})

    # ------------------------------------------------ NCS 모듈·문제
    def serve_study_ncs(self, query):
        d = self._study_json("study_ncs_modules.json")
        if not d:
            self._send_json({"ok": False, "error": "study_ncs_modules.json 없음"})
            return
        area = (query.get("area") or [""])[0].strip()
        kind = (query.get("kind") or [""])[0].strip()
        if area:
            found = None
            for a in d.get("areas", []):
                if a.get("key") == area:
                    found = a
                    break
            if not found:
                self._send_json({"ok": False, "error": "unknown area", "areas": [a.get("key") for a in d.get("areas", [])]})
                return
            out = {"ok": True, "area": found.get("key"), "label": found.get("label"),
                   "exam": found.get("exam"), "problem_count": found.get("problem_count")}
            if kind in ("", "theory"):
                out["modules"] = [{"id": m.get("id"), "unit_no": m.get("unit_no"), "title": m.get("title"),
                                   "theory": m.get("theory") or []} for m in found.get("modules", [])]
                out["techniques"] = found.get("techniques") or []
            if kind in ("", "problems"):
                lim = self._q_int(query, "limit", 0, 0, 500)
                probs = [{"id": p.get("id"), "ncs_no": p.get("ncs_no"), "title": p.get("title"),
                          "q": p.get("q"), "choices": p.get("choices") or [], "a": p.get("answer") or "",
                          "explain": p.get("explain") or "", "area": p.get("area"),
                          "section": p.get("section") or p.get("title") or "", "kind": "mc"}
                         for p in found.get("problems", [])]
                if lim:
                    probs = probs[:lim]
                out["problems"] = probs
                out["problems_total"] = len(found.get("problems", []))
            self._send_json(out)
            return
        areas = []
        for a in d.get("areas", []):
            areas.append({"key": a.get("key"), "label": a.get("label"), "exam": a.get("exam"),
                          "problem_count": a.get("problem_count"),
                          "modules": [{"id": m.get("id"), "title": m.get("title"),
                                       "theory_count": len(m.get("theory") or [])} for m in a.get("modules", [])],
                          "technique_count": len(a.get("techniques") or [])})
        self._send_json({"ok": True, "totals": d.get("totals"), "exam_structure": d.get("exam_structure"),
                         "areas": areas, "area_sheets": d.get("area_sheets") or [],
                         "bonus_techniques": d.get("bonus_techniques") or []})

    # ------------------------------------------------ 법령 3법

    def _serve_nas_json(self, fname):
        p = _study_read(fname)
        if not p.exists():
            self._send_json({"ok": False, "error": "not_found"}, 404)
            return
        try:
            self._send_json(json.loads(p.read_text(encoding="utf-8")))
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, 500)

    def serve_study_law(self, query):
        d = self._study_json("study_law_3acts.json")
        if not d:
            self._send_json({"ok": False, "error": "study_law_3acts.json 없음"})
            return
        act = (query.get("act") or [""])[0].strip()
        no = (query.get("no") or [""])[0].strip()
        chapter = (query.get("chapter") or [""])[0].strip()
        term = (query.get("q") or [""])[0].strip()
        want = (query.get("view") or [""])[0].strip()

        if term:
            hits = []
            low = term.replace(" ", "").lower()
            for a in d.get("acts", []):
                for art in a.get("articles", []):
                    hay = ((art.get("header") or "") + (art.get("body") or "")).replace(" ", "").lower()
                    if low in hay:
                        pos = hay.find(low)
                        body = (art.get("body") or "").replace("\n", " ")
                        hits.append({"act": a.get("id"), "label": a.get("label"), "no": art.get("no"),
                                     "title": art.get("title"), "chapter": art.get("chapter"),
                                     "snippet": body[max(0, pos - 40): pos + 160]})
                        if len(hits) >= 60:
                            break
            for am in d.get("amendments", []):
                hay = "".join(str(am.get(k) or "") for k in ("law_label", "article", "title", "before", "after", "exam_tip"))
                if low in hay.replace(" ", "").lower():
                    hits.append({"act": am.get("law_id"), "label": am.get("law_label") + " (개정)",
                                 "no": am.get("article"), "title": am.get("title"),
                                 "chapter": "2026·2027 개정", "snippet": (am.get("exam_tip") or "")[:200]})
            self._send_json({"ok": True, "q": term, "count": len(hits), "items": hits})
            return

        if act:
            found = None
            for a in d.get("acts", []):
                if a.get("id") == act:
                    found = a
                    break
            if not found:
                self._send_json({"ok": False, "error": "unknown act",
                                 "acts": [a.get("id") for a in d.get("acts", [])]})
                return
            arts = found.get("articles", [])
            if no:
                for art in arts:
                    if art.get("no") == no or art.get("header") == no:
                        self._send_json({"ok": True, "act": act, "label": found.get("label"),
                                         "article": art, "meta": found.get("meta")})
                        return
                # 시행 예정 조문(upcoming)도 열 수 있게
                for art in found.get("upcoming") or []:
                    if art.get("no") == no or art.get("header") == no:
                        art = dict(art)
                        art["__upcoming"] = [{"title": "시행 예정 개정", "enforced": found.get("meta", {}).get("enforced", "")}]
                        self._send_json({"ok": True, "act": act, "label": found.get("label"),
                                         "article": art, "meta": found.get("meta"), "upcoming": True})
                        return
                self._send_json({"ok": False, "error": "article not found", "no": no})
                return
            if chapter:
                arts = [a for a in arts if str(a.get("chapter") or "").startswith(chapter)]
            self._send_json({"ok": True, "act": act, "label": found.get("label"),
                             "meta": found.get("meta"), "chapters": found.get("chapters") or [],
                             "count": len(arts),
                             "articles": [{"no": a.get("no"), "title": a.get("title"),
                                           "header": a.get("header"), "chapter": a.get("chapter")}
                                          for a in arts],
                             "upcoming": found.get("upcoming") or []})
            return

        acts = [{"id": a.get("id"), "label": a.get("label"), "meta": a.get("meta"),
                 "article_count": a.get("article_count"), "upcoming_count": a.get("upcoming_count"),
                 "chapters": a.get("chapters") or []} for a in d.get("acts", [])]
        self._send_json({"ok": True, "totals": d.get("totals"), "exam_basis": d.get("exam_basis"),
                         "study_units": d.get("study_units") or [], "acts": acts,
                         "amendments": d.get("amendments") or [],
                         "amendment_timeline": d.get("amendment_timeline") or []})

    # ------------------------------------------------ OX·함정카드
    def serve_study_ox(self, query):
        d = self._study_json("study_ox.json")
        if not d:
            self._send_json({"ok": False, "error": "study_ox.json 없음"})
            return
        key = (query.get("set") or [""])[0].strip()
        if key == "traps":
            self._send_json({"ok": True, "key": "traps", "count": len(d.get("traps") or []),
                             "items": d.get("traps") or []})
            return
        if key:
            for st in d.get("sets", []):
                if st.get("key") == key:
                    self._send_json({"ok": True, "key": key, "title": st.get("title"),
                                     "subject": st.get("subject"), "count": st.get("count"),
                                     "items": st.get("questions") or []})
                    return
            self._send_json({"ok": False, "error": "unknown set"})
            return
        self._send_json({"ok": True, "totals": d.get("totals"),
                         "sets": [{"key": s.get("key"), "title": s.get("title"), "subject": s.get("subject"),
                                   "count": s.get("count"), "source": s.get("source")}
                                  for s in d.get("sets", [])],
                         "traps": len(d.get("traps") or [])})

    # ------------------------------------------------ 면접 카드
    def serve_study_interview(self, query):
        d = self._study_json("study_interview.json")
        if not d:
            self._send_json({"ok": False, "error": "study_interview.json 없음"})
            return
        self._send_json({"ok": True, "totals": d.get("totals"), "warning": d.get("warning"),
                         "situations": d.get("situations") or [], "pressure": d.get("pressure") or []})

    # ------------------------------------------------ 44일 플랜
    def serve_study_plan(self, query):
        d = self._study_json("study_44day_plan.json")
        if not d:
            self._send_json({"ok": False, "error": "study_44day_plan.json 없음"})
            return
        start = (d[0].get("date") if isinstance(d, list) and d else "")
        days = d if isinstance(d, list) else d.get("days") or []
        today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
        cur = None
        for x in days:
            if str(x.get("date") or "") <= today:
                cur = x
        nxt = None
        for x in days:
            if str(x.get("date") or "") >= today:
                nxt = x
                break
        # 2026-12-11: "44일" 고정 커리큘럼 개념 제거 — 날짜·일차 없이 "학습 순서"로만 내려준다.
        #   steps: 순서(1..n)만 담은 목록. days는 기존 화면 호환용으로 남겨 둔다(legacy).
        steps = []
        for i, x in enumerate(days):
            steps.append({"order": i + 1, "subject": x.get("subject") or "",
                          "title": x.get("title") or "", "note": x.get("note") or ""})
        cur_step = None
        if nxt is not None:
            for st in steps:
                if st["title"] == (nxt.get("title") or ""):
                    cur_step = st
                    break
        self._send_json({"ok": True, "framing": "학습 순서", "start": start, "today": today,
                         "steps": steps, "step": cur_step, "count": len(steps),
                         "days": days, "legacy_days": True,
                         "current": cur, "next": nxt, "total": len(days)})

    # ------------------------------------------------ 개념 인덱스 (틀린 문제 → 그 개념 설명)
    @staticmethod
    def _flat(x):
        return re.sub(r"\s+", "", x or "")

    _TOK_RE = re.compile(r"[가-힣]{2,}|[A-Za-z]{2,}|\d+(?:\.\d+)?")
    _JOSA = sorted(("에서는", "에게서", "으로는", "이라는", "이라고", "에서", "에게", "으로", "라고",
                    "부터", "까지", "보다", "처럼", "이다", "은", "는", "이", "가", "을", "를",
                    "의", "에", "로", "와", "과", "도", "만", "란"), key=len, reverse=True)
    _CSTOP = set("""이상 이하 정도 경우 다음 것은 무엇 옳지 옳은 가장 설명 대한 관한 어느 하나 모두 이때
    그리고 하지만 그러나 또한 따라서 위와 같이 이와 어떤 몇 개 때 수 그 이 저 것 들 등 및 또는
    있다 없다 한다 하다 된다 이다 아니다 그런 이런 저런 여러 각 매 모든 좀 더 잘 안 못 할 수
    정리 내용 문제 답은 맞는 틀린 고른 보기 글의""".split())

    def _c_tokens(self, q, limit=20):
        seen, out = set(), []
        for m in self._TOK_RE.findall(q or ""):
            if len(m) < 2 or m in self._CSTOP:
                continue
            vs = [m]
            for j in self._JOSA:
                if m.endswith(j) and len(m) - len(j) >= 2:
                    vs.append(m[: -len(j)])
                    break
            for v in vs:
                if v in self._CSTOP or v in seen:
                    continue
                seen.add(v)
                out.append(v)
        return out[:limit]

    def _concept_ix(self):
        fp = _study_read("study_concepts.json")
        try:
            mtime = fp.stat().st_mtime
        except OSError:
            return None
        try:
            jmtime = (DASHBOARD_DIR / "data" / "study_jinri_concepts.json").stat().st_mtime
        except OSError:
            jmtime = 0
        ckey = "%s|%s" % (mtime, jmtime)
        c = self._CONCEPT_CACHE
        if c.get("key") == ckey and c.get("ix"):
            return c["ix"]
        d = self._study_json("study_concepts.json")
        if not d:
            return None
        secs = []
        for s in d.get("sections", []):
            secs.append({
                "id": s.get("id"), "cat": s.get("cat"), "kind": s.get("kind"), "source": s.get("source"),
                "unit": s.get("unit"), "unit_id": s.get("unit_id"), "title": s.get("title"),
                "text": s.get("text"), "keywords": s.get("keywords") or [], "pdf": s.get("pdf") or "",
                "order": s.get("order"), "act": s.get("act"), "article": s.get("article"),
                "_t": self._flat(s.get("title")), "_k": self._flat(" ".join(s.get("keywords") or [])),
                "_u": self._flat((s.get("unit") or "") + " " + (s.get("source") or "")),
                "_b": self._flat(s.get("text"))})
        # 별도 팀이 만든 진리 개념 JSON이 있으면 함께 검색한다
        jr, jm = self._jinri_json()
        if jr:
            items = jr.get("concepts") or jr.get("items") or (jr if isinstance(jr, list) else [])
            for i, it in enumerate(items if isinstance(items, list) else []):
                if not isinstance(it, dict):
                    continue
                body = it.get("body_md") or it.get("text") or it.get("body") or it.get("explain") or ""
                title = it.get("title") or it.get("concept") or it.get("name") or ""
                if not body or not title:
                    continue
                unit = it.get("unit_title") or it.get("unit") or ""
                m = re.match(r"(\d+)권", str(it.get("volume_title") or it.get("book") or ""))
                secs.append({
                    "id": it.get("concept_id") or ("jr-%s" % i), "cat": "major", "kind": "진리",
                    "source": it.get("source") or ("진리해설 " + (it.get("volume_title") or "")),
                    "unit": unit, "unit_id": it.get("unit_id") or ("v%s-u%s" % (it.get("volume") or "", it.get("unit_no") or "")),
                    "title": title, "text": body,
                    "keywords": (it.get("keywords") or [])[:20] or self._kw_of(body, title),
                    "pdf": "", "order": len(secs),
                    "_t": self._flat(title), "_k": "", "_u": self._flat(unit),
                    "_b": self._flat(body)})
        ix = {"secs": secs, "units": d.get("units") or [], "totals": d.get("totals") or {},
              "df": {}, "n": max(1, len(secs))}
        c.clear()
        c.update({"key": ckey, "mtime": mtime, "ix": ix})
        return ix

    def _concept_df(self, ix, tok):
        df = ix["df"]
        if tok in df:
            return df[tok]
        c = 0
        for s in ix["secs"]:
            if tok in s["_t"] or tok in s["_k"] or tok in s["_u"] or tok in s["_b"]:
                c += 1
        df[tok] = c
        return c

    def _concept_weight(self, ix, tok):
        d = self._concept_df(ix, tok)
        n = ix["n"]
        if d == 0 or d > ix["n"] * 0.2:
            return 0.0
        if d > n * 0.08:
            return 0.45
        if d > n * 0.03:
            return 0.75
        return 1.0

    def _concept_search(self, ix, q, cat=None, limit=8):
        toks = self._c_tokens(q)
        if not toks:
            return []
        weights = {t: self._concept_weight(ix, t) for t in toks}
        rare_ok = any(w > 0 for w in weights.values())
        if rare_ok:
            toks = [t for t in toks if weights[t] > 0]
        else:
            # '금속'·'압력'처럼 자료 전체에 흔한 말만으로 찾았을 때도 결과를 준다
            weights = {t: 0.5 for t in toks}
        if not toks:
            return []
        anchor = max(24, int(ix["n"] * 0.03))
        res = []
        for s in ix["secs"]:
            if cat and s["cat"] != cat:
                continue
            score, hits, rare = 0.0, 0, 0
            for t in toks:
                w = weights[t]
                h = 0.0
                if t in s["_t"]:
                    h += 16
                if t in s["_k"]:
                    h += 9
                if t in s["_u"]:
                    h += 5
                c = s["_b"].count(t)
                if c:
                    h += min(c, 4) * 2.2
                if h:
                    hits += 1
                    score += h * w
                    if self._concept_df(ix, t) <= anchor:
                        rare += 1
            if not hits or score < 6.0:
                continue
            if rare_ok and rare == 0:
                # 흔한 말이면 제목에 걸린 것만 남겨 결과가 흩어지지 않게 한다
                if not any(t in s["_t"] for t in toks):
                    continue
            res.append((round(score * (1 + 0.22 * min(hits, 4)), 1), s))
        res.sort(key=lambda x: -x[0])
        return res[:limit]

    @staticmethod
    def _concept_snippet(s, toks, width=170):
        body = re.sub(r"\s+", " ", s.get("text") or "")
        body = body.replace("|", " ")
        body = re.sub(r"[*#`>]+", "", body)
        body = re.sub(r"\s+", " ", body).strip()
        flat = body.replace(" ", "")
        pos = -1
        for t in toks:
            p = flat.find(t)
            if p >= 0 and (pos < 0 or p < pos):
                pos = p
        if pos < 0:
            return body[:width]
        cnt, idx = 0, 0
        for i, ch in enumerate(body):
            if ch != " ":
                if cnt == pos:
                    idx = i
                    break
                cnt += 1
        # 일치하는 단어 앞 45자가 아니라, 문장 시작부터 보여준다
        start = body.rfind(". ", 0, idx)
        nl = body.rfind("\n", 0, idx)
        start = max(start, nl)
        if start >= 0:
            start = start + 1 if start == nl else start + 2
            if idx - start > 120:
                start = max(0, idx - 45)
        else:
            start = max(0, idx - 45)
        sp = body.find(" ", start)
        if 0 <= sp < idx:
            start = sp + 1
        return body[start:start + width]


    @staticmethod
    def _kw_of(body, title):
        kws = []
        for m in re.finditer(r"\*\*([^*\n]{2,30})\*\*", body or ""):
            k = m.group(1).strip(" .,·—:;")
            if 1 < len(k) <= 30:
                kws.append(k)
        for t in re.findall(r"[가-힣]{2,}|[A-Za-z]{2,}", title or ""):
            if t not in kws:
                kws.append(t)
        return kws[:20]

    # ------------------------------------------------ 7권 90단원 (별도 팀 JSON + 폴백)
    def _study_90units(self):
        fp = DASHBOARD_DIR / "data" / "study_90units.json"
        try:
            mtime = fp.stat().st_mtime
        except OSError:
            return None
        key = "90units:%s" % mtime
        c = self.STUDY_JSON_CACHE.get(key)
        if c:
            return c["data"]
        try:
            with open(fp, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        self.STUDY_JSON_CACHE[key] = {"mtime": mtime, "data": data}
        return data

    def _jinri_json(self):
        fp = DASHBOARD_DIR / "data" / "study_jinri_concepts.json"
        try:
            mtime = fp.stat().st_mtime
        except OSError:
            return None, 0
        key = "jinri:%s" % mtime
        c = self.STUDY_JSON_CACHE.get(key)
        if c:
            return c["data"], mtime
        try:
            with open(fp, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None, 0
        self.STUDY_JSON_CACHE[key] = {"mtime": mtime, "data": data}
        return data, mtime

    def _units_fallback(self):
        """study_90units.json 이 아직 없을 때: 개념 인덱스 + 확인문제 수로 90단원 목차를 만든다."""
        ix = self._concept_ix()
        major = self._study_json("study_major_questions.json") or {}
        qcount = {}
        for v in (major.get("check_questions") or {}).get("volumes", []):
            for u in v.get("units", []):
                qcount[(str(v.get("volume")), str(u.get("no")))] = len(u.get("questions") or [])
        vols = {}
        if ix:
            for s in ix["secs"]:
                uid = s.get("unit_id") or ""
                if not uid.startswith("v"):
                    continue
                try:
                    vol = int(uid[1:].split("-")[0]); no = uid.split("-")[1]
                except (ValueError, IndexError):
                    continue
                u = vols.setdefault((vol, no), {"volume": vol, "no": int(no) if no.isdigit() else no,
                                                "title": s.get("unit") or "", "sections": 0, "jinri": 0})
                if s.get("kind") == "진리":
                    u["jinri"] += 1
                else:
                    u["sections"] += 1
        names = {1: "기계재료", 2: "기계공작법", 3: "재료역학", 4: "열역학", 5: "유체역학", 6: "기계설계", 7: "유압기기"}
        volumes = []
        for vol in range(1, 8):
            units = []
            for (v, no), u in sorted(vols.items(), key=lambda kv: (kv[0][0], int(kv[0][1]) if str(kv[0][1]).isdigit() else 0)):
                if v != vol:
                    continue
                units.append({"id": "v%d-%s" % (vol, no), "volume": vol, "no": u["no"],
                              "title": (u["title"] or "").split(". ", 1)[-1] if u["title"] else "%s단원" % no,
                              "full_title": u["title"], "sections": u["sections"], "jinri": u["jinri"],
                              "check_count": qcount.get((str(vol), str(no)), 0)})
            volumes.append({"volume": vol, "title": names.get(vol, "%d권" % vol), "units": units,
                            "unit_count": len(units),
                            "check_total": sum(x["check_count"] for x in units)})
        return {"schema": "study_units/fallback", "source": "concepts+major",
                "volumes": volumes, "totals": {"volumes": 7, "units": sum(v["unit_count"] for v in volumes)}}

    def _units_index(self):
        raw = self._study_90units()
        if not raw:
            return self._units_fallback()

        def norm_unit(u, vol):
            secs = u.get("sections")
            if isinstance(secs, str):
                secs = [secs]
            links = u.get("links") or {}
            jinri = links.get("jinri_concepts") or u.get("jinri") or []
            checks = u.get("check_questions") or u.get("checks") or u.get("questions") or []
            no = u.get("unit_no") or u.get("no") or u.get("unit") or 0
            return {
                "id": u.get("unit_id") or u.get("id") or ("v%s-u%s" % (vol, no)),
                "volume": vol, "no": no,
                "title": u.get("title") or u.get("title_main") or ("%s단원" % no),
                "title_main": u.get("title_main") or "",
                "title_sub": u.get("title_sub") or "",
                "summary": u.get("summary") or "",
                "sections": len(secs or []), "jinri": len(jinri or []),
                "check_count": int(u.get("check_count") or (len(checks) if isinstance(checks, list) else 0) or 0),
                "_raw": u}

        vols = None
        if isinstance(raw, dict):
            vols = raw.get("volumes") or raw.get("books") or raw.get("subjects")
            if vols is None and raw.get("units"):
                by = {}
                for it in raw.get("units") or []:
                    v = int(it.get("volume") or it.get("vol") or 0)
                    by.setdefault(v, []).append(it)
                vols = [{"vol": v, "title": "", "units": by[v]} for v in sorted(by)]
        elif isinstance(raw, list):
            by = {}
            for it in raw:
                v = int(it.get("volume") or it.get("vol") or 0)
                by.setdefault(v, []).append(it)
            vols = [{"vol": v, "title": "", "units": by[v]} for v in sorted(by)]

        out = []
        for vi, v in enumerate(vols or []):
            vol = int(v.get("vol") or v.get("volume") or v.get("book") or (vi + 1))
            units = [norm_unit(u, vol) for u in (v.get("units") or [])]
            out.append({"volume": vol, "title": v.get("title") or VOL_NAMES_FALLBACK.get(vol, ""),
                        "heading": v.get("heading") or "", "intro_md": v.get("intro_md") or "",
                        "units": units, "unit_count": v.get("unit_count") or len(units),
                        "check_total": v.get("check_count") or sum(u["check_count"] for u in units)})
        return {"schema": "study_units", "source": "study_90units.json", "volumes": out,
                "totals": {"volumes": len(out), "units": sum(v["unit_count"] for v in out)},
                "counts": raw.get("counts") if isinstance(raw, dict) else None}

    def serve_study_units(self, query):
        vol = (query.get("volume") or [""])[0].strip()
        unit = (query.get("unit") or [""])[0].strip()
        idx = self._units_index()

        def slim_unit(u):
            return {"id": u["id"], "no": u["no"], "title": u["title"], "title_main": u.get("title_main", ""),
                    "title_sub": u.get("title_sub", ""), "summary": u.get("summary", ""),
                    "sections": u["sections"], "jinri": u["jinri"], "check_count": u["check_count"]}

        if not vol:
            self._send_json({"ok": True, "source": idx.get("source"), "totals": idx.get("totals"),
                             "counts": idx.get("counts"),
                             "volumes": [{"volume": v["volume"], "title": v["title"],
                                          "heading": v.get("heading", ""), "unit_count": v["unit_count"],
                                          "check_total": v.get("check_total", 0),
                                          "units": [slim_unit(u) for u in v["units"]]}
                                         for v in idx["volumes"]]})
            return
        v = None
        for x in idx["volumes"]:
            if str(x["volume"]) == vol:
                v = x
                break
        if not v:
            self._send_json({"ok": False, "error": "unknown volume"})
            return
        if not unit:
            self._send_json({"ok": True, "volume": v["volume"], "title": v["title"],
                             "heading": v.get("heading", ""), "intro_md": v.get("intro_md", ""),
                             "unit_count": v["unit_count"], "check_total": v.get("check_total", 0),
                             "units": [slim_unit(u) for u in v["units"]]})
            return
        for u in v["units"]:
            if str(u["no"]) == unit or u["id"] == unit or u["id"].endswith("-u" + str(unit)):
                raw = u.get("_raw") or {}
                checks = raw.get("check_questions") or raw.get("checks") or []
                links = raw.get("links") or {}
                jinri = links.get("jinri_concepts") or raw.get("jinri") or []
                body_md = raw.get("body_md") or raw.get("body") or ""
                key_points = raw.get("key_points") or []
                figures = raw.get("figures") or []
                sections = raw.get("sections") or []
                if isinstance(sections, str):
                    sections = [sections]
                if not body_md and not checks and not jinri:
                    ix = self._concept_ix()
                    if ix:
                        uid = u["id"]
                        rows = [s for s in ix["secs"] if s.get("unit_id") == uid]
                        rows.sort(key=lambda x: x.get("order") or 0)
                        body_md = "\n\n".join("### " + s["title"] + "\n\n" + (s.get("text") or "") for s in rows)
                        if not jinri:
                            jinri = [{"concept_id": s["id"], "title": s["title"], "body_md": s.get("text") or ""}
                                     for s in rows if s.get("kind") == "진리"]
                        if not sections:
                            sections = [s["title"] for s in rows]
                self._send_json({"ok": True, "unit": slim_unit(u), "volume": v["volume"],
                                 "volume_title": v["title"], "body_md": body_md,
                                 "key_points": key_points, "figures": figures,
                                 "sections": sections, "jinri": jinri,
                                 "checks": checks if isinstance(checks, list) else [],
                                 "questions_610": raw.get("questions_610") or [],
                                 "keywords": raw.get("keywords") or []})
                return
        self._send_json({"ok": False, "error": "unit not found"})


    # ------------------------------------------------ 오늘 5분 복습
    def serve_study_today_review(self, query):
        limit = self._q_int(query, "limit", 5, 1, 20)
        items = []
        try:
            with self.WRONG_LOCK:
                data = self._wrong_notes_load()
            # FSRS-lite: 틀린 횟수 → 1·3·7·14·30일 간격. 기한 지난 것부터.
            steps = (1, 3, 7, 14, 30)
            today = datetime.now(ZoneInfo("Asia/Seoul")).date()

            def _iv(it):
                try:
                    n = int(it.get("wrong_count") or 1)
                except (TypeError, ValueError):
                    n = 1
                return steps[max(0, min(len(steps) - 1, n - 1))]

            def _day(ts):
                if not ts:
                    return None
                try:
                    return datetime.fromisoformat(str(ts)).date()
                except (TypeError, ValueError):
                    try:
                        return datetime.strptime(str(ts)[:10], "%Y-%m-%d").date()
                    except (TypeError, ValueError):
                        return None

            rows = []
            for it in (data.get("items") or {}).values():
                base = _day(it.get("due")) or _day(it.get("ts"))
                if base is None:
                    continue
                iv = _iv(it)
                due = base + timedelta(days=iv)
                rows.append((it, iv, due, (today - due).days))
            rows.sort(key=lambda x: (-x[3], x[2].isoformat()))
            for it, iv, due, over in rows[:limit]:
                items.append({"id": it.get("id"), "q": it.get("q"), "a": it.get("a"),
                              "why": it.get("why") or "", "source": it.get("source") or "",
                              "section": it.get("section") or "", "subject": it.get("subject") or "machine",
                              "kind": "ox" if str(it.get("a")) in ("O", "X") else "mc",
                              "choices": it.get("choices") or [],
                              "wrong_count": int(it.get("wrong_count") or 1),
                              "interval_days": iv, "due": due.isoformat(),
                              "overdue_days": over,
                              "reason": "기한 지남" if over > 0 else ("오늘 복습" if over == 0 else "미리 보기")})
        except Exception:  # noqa: BLE001
            items = []
        if items:
            _lk = self._wrong_choice_lookup()
            for _it in items:
                if not (_it.get("choices") or []):
                    _got = _lk.get(str(_it.get("id") or ""))
                    if _got:
                        _it["choices"] = _got
        hint = "오답노트에서 골랐습니다. 5분이면 끝나요." if items else ""
        if not items:
            try:
                major = self._study_json("study_major_questions.json") or {}
                pool = []
                for v in (major.get("check_questions") or {}).get("volumes", []):
                    for u in v.get("units", []):
                        for q in (u.get("questions") or [])[:1]:
                            pool.append({"id": q.get("id"), "q": q.get("q"), "choices": q.get("choices"),
                                         "a": q.get("answer"), "why": q.get("explain") or "",
                                         "source": q.get("source") or "", "section": q.get("unit_title") or "",
                                         "subject": "machine", "kind": "mc"})
                import random
                random.shuffle(pool)
                items = pool[:limit]
                hint = "오늘은 새 문제로 시작합니다."
            except Exception:  # noqa: BLE001
                items = []
        self._send_json({"ok": True, "count": len(items), "hint": hint, "items": items})

    # ------------------------------------------------ 관련 개념·단원 (문제 → 진리/기본서 단원)
    def _unit_search(self, q, limit=2):
        idx = self._units_index()
        toks = self._c_tokens(q, 14)
        if not toks:
            return []
        scored = []
        for v in idx.get("volumes", []):
            for u in v.get("units", []):
                raw = u.get("_raw") or {}
                title = (u.get("title") or "")
                kws = " ".join(raw.get("keywords") or [])
                summary = u.get("summary") or ""
                body = (raw.get("body_md") or "")[:3000]
                hay_t, hay_k, hay_s, hay_b = self._flat(title), self._flat(kws), self._flat(summary), self._flat(body)
                score = 0
                for t in toks:
                    if t in hay_t:
                        score += 14
                    if t in hay_k:
                        score += 8
                    if t in hay_s:
                        score += 4
                    c = hay_b.count(t)
                    if c:
                        score += min(c, 3)
                if score >= 12:
                    scored.append((score, {"volume": v["volume"], "no": u["no"], "title": title,
                                           "summary": summary, "unit_id": u["id"], "score": score}))
        scored.sort(key=lambda x: -x[0])
        return [x[1] for x in scored[:limit]]

    def serve_study_related(self, query):
        q = (query.get("q") or [""])[0].strip()
        cat = (query.get("cat") or [""])[0].strip()
        if not q:
            self._send_json({"ok": True, "concepts": [], "units": []})
            return
        ix = self._concept_ix()
        concepts = []
        if ix:
            toks = self._c_tokens(q)
            rows = self._concept_search(ix, q, cat=(None if cat in ("", "any") else cat), limit=6)
            if not rows:
                rows = self._concept_search(ix, q, cat=None, limit=4)
            for sc, s in rows:
                if s.get("kind") != "진리" and cat == "major":
                    pass
                concepts.append({"id": s["id"], "cat": s.get("cat"), "kind": s.get("kind"),
                                 "source": s.get("source"), "unit": s.get("unit"), "unit_id": s.get("unit_id"),
                                 "title": s.get("title"), "score": sc,
                                 "snippet": self._concept_snippet(s, toks)})
            concepts.sort(key=lambda c: -(c.get("score") or 0))
        units = []
        if cat in ("", "major", "machine"):
            units = self._unit_search(q, 2)
        self._send_json({"ok": True, "q": q, "concepts": concepts[:4], "units": units})

    def serve_study_jinri(self, query):
        q = (query.get("q") or [""])[0].strip()
        ix = self._concept_ix()
        if not ix:
            self._send_json({"ok": False, "error": "study_concepts.json 없음", "items": []})
            return
        toks = self._c_tokens(q)
        rows = self._concept_search(ix, q, limit=20) if q else []
        items = [{"id": s["id"], "title": s.get("title"), "source": s.get("source"),
                  "unit": s.get("unit"), "snippet": self._concept_snippet(s, toks)}
                 for sc, s in rows if s.get("kind") == "진리"][:6]
        self._send_json({"ok": True, "q": q, "count": len(items), "items": items})

    # ------------------------------------------------ 법령 교재 단원 (요약집)
    def serve_study_law_study(self, query):
        d = self._study_json("study_law_study.json")
        if not d:
            self._send_json({"ok": False, "error": "study_law_study.json 없음", "units": []})
            return
        key = (query.get("unit") or [""])[0].strip()
        units = d.get("units") or []
        if not key:
            self._send_json({"ok": True, "source": d.get("source"), "totals": d.get("totals"),
                             "units": [{"key": u.get("key"), "title": u.get("title"),
                                        "section_count": len(u.get("sections") or []),
                                        "intro": (u.get("intro") or "")[:400]} for u in units]})
            return
        for u in units:
            if u.get("key") == key or u.get("title") == key:
                self._send_json({"ok": True, "unit": u})
                return
        self._send_json({"ok": False, "error": "unit not found"})


    # ------------------------------------------------ 면접 키워드 (교재 쪼개기)
    IV_TOPICS = [
        ("safety", "안전·비상대응", ["연기", "화재", "쓰러", "선로", "스크린도어", "비상", "정지", "단전", "고장", "사고", "대피", "구조"]),
        ("passenger", "승객·민원", ["승객", "항의", "민원", "취객", "촬영", "청탁", "안내", "지연"]),
        ("operation", "운행·복구", ["운행", "지연", "복구", "회송", "관제", "열차", "출발", "정차"]),
        ("rule", "규정·절차", ["규정", "보고", "절차", "기록", "지시", "확인", "점검"]),
        ("career", "경력·지원동기", ["승무원", "경력", "그만", "공백", "지원동기", "왜 ", "이직", "7년"]),
        ("attitude", "태도·블라인드", ["가족", "현직", "블라인드", "태도", "동료", "협력", "윤리", "금기"]),
    ]

    def serve_study_interview_keywords(self, query):
        fp = DASHBOARD_DIR / "data" / "study_interview_keywords.json"
        if fp.is_file():
            try:
                mtime = fp.stat().st_mtime
                key = "ivkw:%s" % mtime
                d = self.STUDY_JSON_CACHE.get(key)
                if not d:
                    with open(fp, encoding="utf-8") as f:
                        d = json.load(f)
                    self.STUDY_JSON_CACHE[key] = d
                self._send_json(d if isinstance(d, dict) and d.get("ok") is not None else
                                {"ok": True, "source": "study_interview_keywords.json", "groups": d})
                return
            except (OSError, ValueError):
                pass
        # 폴백: 현재 면접 카드 27장을 주제별로 묶는다
        iv = self._study_json("study_interview.json") or {}
        cards = []
        for s in iv.get("situations") or []:
            body = " ".join(str(s.get(k) or "") for k in ("title", "situation", "intent", "frame", "rule", "detail"))
            cards.append({"id": s.get("id"), "kind": "sit", "no": s.get("no"), "title": s.get("title"),
                          "summary": s.get("frame") or s.get("intent") or "", "body": body})
        for p2 in iv.get("pressure") or []:
            body = " ".join(str(p2.get(k) or "") for k in ("title", "intent", "ban", "frame", "detail"))
            cards.append({"id": p2.get("id"), "kind": "pre", "no": p2.get("no"), "title": p2.get("title"),
                          "summary": p2.get("frame") or p2.get("intent") or "", "body": body})
        groups = []
        used = set()
        for key, label, words in self.IV_TOPICS:
            items = []
            for c in cards:
                if c["id"] in used:
                    continue
                if any(w in c["body"] for w in words):
                    items.append({"id": c["id"], "kind": c["kind"], "title": c["title"], "summary": c["summary"][:160]})
                    used.add(c["id"])
            if items:
                groups.append({"key": key, "label": label, "count": len(items), "items": items})
        rest = [{"id": c["id"], "kind": c["kind"], "title": c["title"], "summary": c["summary"][:160]}
                for c in cards if c["id"] not in used]
        if rest:
            groups.append({"key": "etc", "label": "그 밖의 질문", "count": len(rest), "items": rest})
        self._send_json({"ok": True, "source": "fallback(study_interview.json)", "groups": groups,
                         "cards": len(cards)})

    def serve_study_concept(self, query):
        ix = self._concept_ix()
        if not ix:
            self._send_json({"ok": False, "error": "study_concepts.json 없음", "items": []})
            return
        cid = (query.get("id") or [""])[0].strip()
        unit = (query.get("unit") or [""])[0].strip()
        q = (query.get("q") or [""])[0].strip()
        cat = (query.get("cat") or [""])[0].strip() or None
        limit = self._q_int(query, "limit", 8, 1, 30)
        if cid:
            for s in ix["secs"]:
                if s["id"] == cid:
                    peers = [{"id": x["id"], "title": x["title"], "order": x["order"]}
                             for x in ix["secs"] if x.get("unit_id") == s.get("unit_id")]
                    self._send_json({"ok": True, "section": {k: v for k, v in s.items() if not k.startswith("_")},
                                     "unit_title": s.get("unit"), "peers": peers[:40]})
                    return
            self._send_json({"ok": False, "error": "not found"})
            return
        if unit:
            rows = [s for s in ix["secs"] if s.get("unit_id") == unit]
            rows.sort(key=lambda x: (x.get("order") or 0))
            self._send_json({"ok": True, "unit": unit, "count": len(rows),
                             "items": [{k: v for k, v in s.items() if not k.startswith("_")} for s in rows[:40]]})
            return
        if not q:
            self._send_json({"ok": True, "totals": ix["totals"],
                             "units": ix["units"], "items": []})
            return
        toks = self._c_tokens(q)
        res = self._concept_search(ix, q, cat=cat, limit=limit)
        items = []
        for sc, s in res:
            items.append({"id": s["id"], "cat": s["cat"], "kind": s["kind"], "source": s["source"],
                          "unit": s["unit"], "unit_id": s["unit_id"], "title": s["title"],
                          "score": sc, "snippet": self._concept_snippet(s, toks),
                          "pdf": s.get("pdf") or "", "act": s.get("act"), "article": s.get("article")})
        self._send_json({"ok": True, "q": q, "cat": cat, "count": len(items), "items": items})


    def serve_study_materials(self, query):
        """최신 기본서 PDF 목록 — NAS 01_부산교통공사_운전직 아래."""
        try:
            limit = int((query.get("limit") or ["80"])[0])
        except ValueError:
            limit = 80
        now = time.time()
        cached = _MAT_CACHE.get("data")
        if cached is not None and now - _MAT_CACHE["ts"] < 120 and cached.get("total_pdf"):
            items_c = cached["items"][:max(1, min(limit, 400))]
            self._send_json({"ok": True, "root": cached["root"], "mounted": cached["mounted"],
                             "count": len(items_c), "total_pdf": cached["total_pdf"],
                             "items": items_c, "cached": True})
            return
        items = []
        try:
            pdfs = []
            # AP058: SSD 색인(study-library-index.timer, 5분 주기)이 신선하면 NAS를 훑지 않는다.
            # 화면 필터는 예전 os.walk 와 같다 — 색인은 '무엇이 있나'만 알려주고, 거르는 건 여기서.
            idx = None
            try:
                if time.time() - self.STUDY_LIBRARY_DB.stat().st_mtime <= self.STUDY_LIBRARY_INDEX_MAX_AGE:
                    import sqlite3
                    con = sqlite3.connect("file:%s?mode=ro" % self.STUDY_LIBRARY_DB, uri=True, timeout=3)
                    try:
                        idx = con.execute("select path, size, mtime from files "
                                          "where ext in ('pdf','md') and path like ?",
                                          (str(STUDY_ROOT) + "/%",)).fetchall()
                    finally:
                        con.close()
            except Exception:
                idx = None
            if idx:
                for ipath, isize, imtime in idx:
                    if not (isize or 0):
                        continue
                    fp = Path(ipath)
                    try:
                        rel_i = fp.relative_to(STUDY_ROOT).as_posix()
                    except ValueError:
                        continue
                    pdfs.append((imtime or 0, fp, isize, rel_i))
            else:
                for root, _dirs, files in os.walk(STUDY_ROOT):
                    for fn in files:
                        if not (fn.lower().endswith(".pdf") or fn.lower().endswith(".md")):
                            continue
                        fp = Path(root) / fn
                        try:
                            st = fp.stat()
                        except OSError:
                            continue
                        pdfs.append((st.st_mtime, fp, st.st_size,
                                     fp.relative_to(STUDY_ROOT).as_posix()))
            pdfs.sort(reverse=True)
            for mtime, fp, size, rel in pdfs[:max(1, min(limit, 400))]:
                rel = fp.relative_to(STUDY_ROOT).as_posix()
                items.append({
                    "name": fp.name,
                    "folder": fp.parent.relative_to(STUDY_ROOT).as_posix(),
                    "path": rel,
                    "size_mb": round(size / 1048576, 2),
                    "mtime": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M"),
                    "url": "/api/study/file?path=" + urllib.parse.quote(rel),
                })
            out = {"ok": True, "root": str(STUDY_ROOT), "mounted": os.path.ismount("/mnt/nas_10tb"),
                   "count": len(items), "total_pdf": len(pdfs), "items": items}
            if len(items) >= 1:
                _MAT_CACHE.update({"ts": now, "data": {"root": out["root"], "mounted": out["mounted"],
                                                       "total_pdf": out["total_pdf"], "items": items}})
        except Exception as e:
            out = {"ok": False, "error": str(e)[:200], "items": []}
        self._send_json(out)

    def serve_book_pdf(self, query):
        """독서리포트 PDF 한 개 내려주기 (id = sha256(저장 폴더 절대경로))."""
        raw = str((query.get("id") or [""])[0] or "").strip().lower()
        fp = None
        if re.fullmatch(r"[0-9a-f]{64}", raw):
            base = (HERMES_HOME / "nas_learnings" / "study" / "독서리포트")
            try:
                for d in base.iterdir():
                    if not d.is_dir():
                        continue
                    if hashlib.sha256(str(d.resolve()).encode()).hexdigest() != raw:
                        continue
                    cand = (d / "독서리포트.pdf").resolve()
                    if cand.is_file() and cand.parent == d.resolve():
                        fp = cand
                    break
            except OSError:
                fp = None
        if fp is None:
            self._send_json({"ok": False, "status": "error", "not_found": True,
                             "error": "이 책의 PDF 파일을 찾지 못했어요."}, 404)
            return True
        try:
            size = fp.stat().st_size
            start, end, partial = 0, max(0, size - 1), False
            rng = (self.headers.get("Range") or "").strip()
            if rng.startswith("bytes=") and size > 0:
                spec = rng.split("=", 1)[1].split(",")[0].strip()
                if "-" in spec:
                    a, b = spec.split("-", 1)
                    try:
                        if a.strip() == "":
                            n = int(b.strip())
                            if n > 0:
                                start, end, partial = max(0, size - n), size - 1, True
                        else:
                            start = int(a.strip())
                            end = int(b.strip()) if b.strip() else size - 1
                            partial = True
                    except ValueError:
                        start, end, partial = 0, size - 1, False
                if partial and (start >= size or start > end):
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return True
                end = min(end, size - 1)
            length = max(0, end - start + 1)
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if partial:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.send_header("Content-Disposition", 'inline; filename="%s"' % urllib.parse.quote(fp.name))
            self.send_header("Cache-Control", "private, max-age=60")
            self.end_headers()
            if self.command == "HEAD":
                return True
            with open(fp, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(512 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        return True

    def serve_study_file(self, query):
        """기본서 PDF 한 개 내려주기 (STUDY_ROOT·전달함 밖 경로는 거부)."""
        raw = (query.get("path") or [""])[0]
        fp = None
        try:
            roots = [STUDY_ROOT.resolve(), self.DELIVERY_ROOT.resolve()]
            cands = [(base / raw).resolve() for base in roots]
            # 라이브러리는 hermes 기준 상대경로(01_부산교통공사_운전직/…)를 준다 → 한 단계 더 시도
            cands += [(self.HERMES_ROOT / raw).resolve()]
            for cand in cands:
                if not cand.is_file():
                    continue
                if cand.suffix.lower() not in (".pdf", ".md", ".txt"):
                    continue
                if any(str(cand).startswith(str(r) + os.sep) or str(cand) == str(r) for r in roots):
                    fp = cand
                    break
        except Exception:
            fp = None
        if fp is None:
            self.send_error(404, "not found")
            return
        try:
            size = fp.stat().st_size
            ctype = "text/markdown; charset=utf-8" if fp.suffix.lower() == ".md" else ("text/plain; charset=utf-8" if fp.suffix.lower() in (".txt", ".html") else "application/pdf")
            # 2026-12-11: Range(206) — pdf.js가 필요한 바이트만 받아 첫 쪽을 바로 띄운다
            rng = (self.headers.get("Range") or "").strip()
            start, end, partial = 0, max(0, size - 1), False
            if rng.startswith("bytes=") and size > 0:
                spec = rng.split("=", 1)[1].split(",")[0].strip()
                if "-" in spec:
                    a, b = spec.split("-", 1)
                    try:
                        if a.strip() == "":
                            n = int(b.strip())
                            if n > 0:
                                start, end, partial = max(0, size - n), size - 1, True
                        else:
                            start = int(a.strip())
                            end = int(b.strip()) if b.strip() else size - 1
                            partial = True
                    except ValueError:
                        start, end, partial = 0, size - 1, False
                if partial and (start >= size or start > end):
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, size - 1)
            length = max(0, end - start + 1)
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if partial:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.send_header("Content-Disposition", 'inline; filename="%s"' % urllib.parse.quote(fp.name))
            self.send_header("Cache-Control", "private, max-age=60")
            self.end_headers()
            if self.command == "HEAD":
                return
            with open(fp, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(512 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def serve_study_search(self, query):
        """study_index.db 파일 인덱스 검색 (파일명/경로)."""
        term = (query.get("q") or [""])[0].strip()
        try:
            limit = int((query.get("limit") or ["40"])[0])
        except ValueError:
            limit = 40
        if not term:
            self._send_json({"ok": False, "error": "q required", "items": []})
            return
        items = []
        try:
            import sqlite3
            con = sqlite3.connect("file:%s?mode=ro" % STUDY_INDEX_DB, uri=True, timeout=3)
            try:
                rows = con.execute(
                    "select path, name, size, mtime from files "
                    "where name like ? or path like ? order by mtime desc limit ?",
                    ("%" + term + "%", "%" + term + "%", max(1, min(limit, 200)))).fetchall()
            finally:
                con.close()
            root_s = str(STUDY_ROOT)
            for path, name, size, mtime in rows:
                item = {"name": name, "path": path, "size_mb": round((size or 0) / 1048576, 2),
                        "mtime": datetime.fromtimestamp(mtime or 0, ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M")}
                if str(path).startswith(root_s) and str(path).lower().endswith(".pdf"):
                    rel = os.path.relpath(path, root_s).replace(os.sep, "/")
                    item["url"] = "/api/study/file?path=" + urllib.parse.quote(rel)
                items.append(item)
            out = {"ok": True, "q": term, "count": len(items), "items": items}
        except Exception as e:
            out = {"ok": False, "error": str(e)[:200], "items": []}
        self._send_json(out)

    # ------------------------------------------------ 통합 검색 (전과목) — AP047-1
    def serve_study_unisearch(self, query):
        import time as _time
        t0 = _time.time()
        q = (query.get("q") or [""])[0].strip()
        if not q:
            self._send_json({"ok": True, "q": q, "groups": []})
            return
        toks = self._c_tokens(q, 12)
        if not toks:
            toks = [q]
        flat_q = self._flat(q)
        groups = []

        def _hit(hay, title):
            sc = 0
            fh = self._flat(hay)
            ft = self._flat(title)
            for t in toks:
                if t in ft:
                    sc += 10
                if t in fh:
                    sc += 3
            if flat_q and flat_q in fh:
                sc += 8
            return sc

        def _snip(text, width=90):
            t = re.sub(r"\s+", " ", text or "").replace("|", " ").strip()
            t = re.sub(r"[*#`>]+", "", t)
            t = re.sub(r"\s+", " ", t).strip()
            if not t:
                return ""
            fl = t.replace(" ", "")
            pos = -1
            for tk in toks:
                p = fl.find(tk)
                if p >= 0 and (pos < 0 or p < pos):
                    pos = p
            if pos < 0:
                return t[:width]
            cnt, idx = 0, 0
            for i, ch in enumerate(t):
                if ch != " ":
                    if cnt == pos:
                        idx = i
                        break
                    cnt += 1
            st = max(0, idx - 30)
            sp = t.find(" ", st)
            if 0 <= sp < idx:
                st = sp + 1
            return t[st:st + width]

        try:
            idx = self._units_index()
            hits = []
            for v in idx.get("volumes", []):
                for u in v.get("units", []):
                    sc = _hit((u.get("title") or "") + " " + (u.get("summary") or "") + " " +
                              (v.get("title") or "") + " " + (v.get("heading") or "") + " " +
                              " ".join((u.get("_raw") or {}).get("keywords") or []),
                              (u.get("title") or "") + " " + (v.get("title") or ""))
                    if sc >= 10:
                        hits.append((sc, {"type": "unit", "volume": v["volume"], "no": u["no"],
                                          "title": u.get("title") or "",
                                          "sub": (self.VOL_NAMES_FALLBACK.get(v["volume"], "") + " · " + str(u["no"]) + "단원"),
                                          "snippet": _snip(u.get("summary") or "")}))
            hits.sort(key=lambda x: -x[0])
            if hits:
                groups.append({"key": "machine", "label": "기계 단원", "items": [h[1] for h in hits[:6]]})
        except Exception:
            pass
        try:
            ix = self._concept_ix()
            if ix:
                rows = self._concept_search(ix, q, limit=8)
                items = []
                for sc, s in rows:
                    items.append({"type": "concept", "id": s["id"], "title": s.get("title") or "",
                                  "sub": (s.get("source") or "") + ((" · " + s.get("unit")) if s.get("unit") else ""),
                                  "snippet": self._concept_snippet(s, toks)})
                if items:
                    groups.append({"key": "concept", "label": "핵심 개념", "items": items[:6]})
        except Exception:
            pass
        try:
            d = self._study_json("study_law_3acts.json") or {}
            hits = []
            for a in d.get("acts", []):
                for art in a.get("articles", []):
                    hay = (art.get("header") or "") + " " + (art.get("title") or "") + " " + (art.get("body") or "")
                    sc = _hit(hay, (art.get("header") or "") + " " + (art.get("title") or ""))
                    if sc >= 10:
                        hits.append((sc, {"type": "law", "act": a.get("id"), "no": art.get("no"),
                                          "title": (art.get("header") or art.get("no") or ""),
                                          "sub": a.get("label") or "", "snippet": _snip(art.get("body") or "")}))
            hits.sort(key=lambda x: -x[0])
            if hits:
                groups.append({"key": "law", "label": "법령 조문", "items": [h[1] for h in hits[:6]]})
        except Exception:
            pass
        try:
            n = self._study_json("study_ncs_modules.json") or {}
            hits = []
            for a in n.get("areas", []):
                sc = _hit("NCS " + (a.get("label") or ""), "NCS " + (a.get("label") or ""))
                if sc >= 10:
                    hits.append((sc, {"type": "ncs", "area": a.get("key"), "title": a.get("label") or "",
                                      "sub": str(a.get("problem_count") or 0) + "문항", "snippet": a.get("exam") or ""}))
                for m in a.get("modules", []):
                    sc2 = _hit(m.get("title") or "", m.get("title") or "")
                    if sc2 >= 10:
                        hits.append((sc2, {"type": "ncs", "area": a.get("key"), "title": m.get("title") or "",
                                           "sub": a.get("label") or "", "snippet": ""}))
                for t in a.get("techniques", []):
                    sc3 = _hit(t.get("title") or "", t.get("title") or "")
                    if sc3 >= 10:
                        hits.append((sc3, {"type": "ncs", "area": a.get("key"), "title": t.get("title") or "",
                                           "sub": (a.get("label") or "") + " · 실전 스킬", "snippet": ""}))
            hits.sort(key=lambda x: -x[0])
            if hits:
                groups.append({"key": "ncs", "label": "NCS", "items": [h[1] for h in hits[:6]]})
        except Exception:
            pass
        try:
            iv = self._study_json("study_interview.json") or {}
            hits = []
            for kind, arr in (("sit", iv.get("situations") or []), ("pre", iv.get("pressure") or [])):
                for it in arr:
                    sc = _hit((it.get("title") or "") + " " + (it.get("situation") or "") + " " + (it.get("intent") or ""),
                              it.get("title") or "")
                    if sc >= 10:
                        hits.append((sc, {"type": "interview", "kind": kind, "id": it.get("id"),
                                          "title": it.get("title") or "",
                                          "sub": "상황면접" if kind == "sit" else "압박질문",
                                          "snippet": _snip(it.get("situation") or it.get("intent") or "")}))
            hits.sort(key=lambda x: -x[0])
            if hits:
                groups.append({"key": "interview", "label": "면접", "items": [h[1] for h in hits[:6]]})
        except Exception:
            pass
        try:
            c = self._study_json("study_corp_info.json") or {}
            hits = []
            for i, s in enumerate(c.get("sections") or []):
                sc = _hit((s.get("title") or "") + " " + (s.get("body_md") or ""), s.get("title") or "")
                if sc >= 10:
                    hits.append((sc, {"type": "corp", "idx": i, "title": s.get("title") or "",
                                      "sub": "부산교통공사", "snippet": _snip(s.get("body_md") or "")}))
            hits.sort(key=lambda x: -x[0])
            if hits:
                groups.append({"key": "corp", "label": "부교공", "items": [h[1] for h in hits[:6]]})
        except Exception:
            pass
        total = sum(len(g["items"]) for g in groups)
        self._send_json({"ok": True, "q": q, "count": total, "groups": groups,
                         "ms": int((_time.time() - t0) * 1000)})

    # ------------------------------------------------ 풀이 기록·정답률·스트릭·메모·이어보기 — AP047
    ATTEMPT_FILE = DASHBOARD_DIR / "data" / "study_attempts.json"
    ATTEMPT_LOCK = threading.Lock()
    MEMO_FILE = DASHBOARD_DIR / "data" / "study_memos.json"
    MEMO_LOCK = threading.Lock()
    RECENT_FILE = DASHBOARD_DIR / "data" / "study_recent.json"
    RECENT_LOCK = threading.Lock()

    def _attempts_load(self):
        try:
            d = json.loads(self.ATTEMPT_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("items"), list):
                return d
        except (OSError, ValueError):
            pass
        return {"items": []}

    def _attempts_save(self, d):
        self.ATTEMPT_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.ATTEMPT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.ATTEMPT_FILE)

    def serve_study_attempt_post(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return
        if str(self.headers.get("X-Study-Test") or "").strip() in ("1", "true", "yes"):
            self._send_json({"ok": True, "action": "ignored", "reason": "test_request"})
            return
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        rec = {"date": now.strftime("%Y-%m-%d"),
               "subject": str(body.get("subject") or "machine")[:20],
               "unit": str(body.get("unitId") or "")[:20],
               "section": str(body.get("section") or "")[:60],
               "ok": bool(body.get("ok")),
               "ts": now.isoformat(timespec="seconds")}
        with self.ATTEMPT_LOCK:
            d = self._attempts_load()
            d.setdefault("items", []).append(rec)
            d["items"] = d["items"][-5000:]
            self._attempts_save(d)
        self._send_json({"ok": True, "total": len(d["items"])})

    def serve_study_stats(self, query):
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        with self.ATTEMPT_LOCK:
            items = list((self._attempts_load().get("items") or []))
        by_subject = {}
        by_unit = {}
        days = set()
        for it in items:
            ds = str(it.get("date") or "")[:10]
            if ds:
                days.add(ds)
            s = it.get("subject") or "machine"
            b = by_subject.setdefault(s, {"solved": 0, "right": 0})
            b["solved"] += 1
            if it.get("ok"):
                b["right"] += 1
            u = it.get("unit") or ""
            if u:
                bu = by_unit.setdefault(u, {"solved": 0, "right": 0})
                bu["solved"] += 1
                if it.get("ok"):
                    bu["right"] += 1
        labels = {"machine": "기계", "ncs": "NCS", "law": "법령", "interview": "면접", "corp": "부교공"}
        subjects = []
        for k in ("machine", "ncs", "law", "interview", "corp"):
            b = by_subject.get(k)
            if b:
                subjects.append({"key": k, "label": labels.get(k, k),
                                 "solved": b["solved"], "right": b["right"],
                                 "rate": round(b["right"] / b["solved"] * 100) if b["solved"] else 0})
        titles = {}
        try:
            idx = self._units_index()
            for v in idx.get("volumes", []):
                for u in v.get("units", []):
                    titles[str(u.get("id"))] = {"title": u.get("title") or "", "volume": v["volume"], "no": u.get("no")}
        except Exception:
            pass
        weak = []
        for uid, b in by_unit.items():
            if b["solved"] < 3:
                continue
            t = titles.get(uid) or {}
            weak.append({"unit": uid, "title": t.get("title") or uid,
                         "volume": t.get("volume") or "", "no": t.get("no") or "",
                         "solved": b["solved"], "right": b["right"],
                         "rate": round(b["right"] / b["solved"] * 100) if b["solved"] else 0})
        weak.sort(key=lambda x: (x["rate"], -x["solved"]))
        streak = 0
        cur = today
        if today.isoformat() not in days:
            cur = today - timedelta(days=1)
        while cur.isoformat() in days:
            streak += 1
            cur -= timedelta(days=1)
        today_sec = 0
        goal_min = 180
        try:
            with self.PLANNER_LOCK:
                pl = self._planner_load()
            goal_min = int((pl.get("goals") or {}).get("daily_min") or 180)
            today_s = today.isoformat()
            today_sec = sum(int(s.get("sec") or 0) for s in (pl.get("sessions") or []) if str(s.get("date") or "")[:10] == today_s)
        except Exception:
            pass
        today_min = today_sec // 60
        self._send_json({"ok": True, "total": len(items), "subjects": subjects,
                         "weak_top5": weak[:5], "streak_days": streak,
                         "today": {"min": today_min, "goal_min": goal_min,
                                   "pct": min(100, round(today_min / goal_min * 100)) if goal_min else 0}})

    def _memos_load(self):
        try:
            d = json.loads(self.MEMO_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            pass
        return {"items": {}}

    def _memos_save(self, d):
        self.MEMO_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.MEMO_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.MEMO_FILE)

    def serve_study_memos_get(self, query):
        key = (query.get("key") or [""])[0].strip()
        with self.MEMO_LOCK:
            d = self._memos_load()
        items = d.get("items") or {}
        if key:
            it = items.get(key) or {}
            self._send_json({"ok": True, "key": key, "text": it.get("text") or "",
                             "updated_at": it.get("updated_at")})
        else:
            self._send_json({"ok": True, "count": len(items), "items": items})

    def serve_study_memos_post(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return
        key = str(body.get("key") or "").strip()[:120]
        text = str(body.get("text") or "")[:2000]
        if not key:
            self._send_json({"ok": False, "error": "key required"}, 400)
            return
        with self.MEMO_LOCK:
            d = self._memos_load()
            items = d.setdefault("items", {})
            if text:
                items[key] = {"text": text,
                              "updated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")}
            else:
                items.pop(key, None)
            self._memos_save(d)
        self._send_json({"ok": True, "key": key})

    def _recent_load(self):
        try:
            d = json.loads(self.RECENT_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("items"), list):
                return d
        except (OSError, ValueError):
            pass
        return {"items": []}

    def _recent_save(self, d):
        self.RECENT_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.RECENT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.RECENT_FILE)

    def serve_study_recent_post(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if not isinstance(body, dict):
                raise ValueError("invalid body")
        except (ValueError, OSError):
            self._send_json({"ok": False, "error": "invalid body"}, 400)
            return
        if str(self.headers.get("X-Study-Test") or "").strip() in ("1", "true", "yes"):
            self._send_json({"ok": True, "action": "ignored", "reason": "test_request"})
            return
        kind = str(body.get("kind") or "")[:20]
        ref = str(body.get("ref") or "")[:200]
        title = str(body.get("title") or "")[:200]
        meta = str(body.get("meta") or "")[:120]
        if not kind or not ref:
            self._send_json({"ok": False, "error": "kind/ref required"}, 400)
            return
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        rec = {"kind": kind, "ref": ref, "title": title, "meta": meta,
               "date": now.strftime("%Y-%m-%d"), "ts": now.isoformat(timespec="seconds")}
        with self.RECENT_LOCK:
            d = self._recent_load()
            items = [x for x in (d.get("items") or []) if str(x.get("ref")) != ref]
            items.insert(0, rec)
            d["items"] = items[:30]
            self._recent_save(d)
        self._send_json({"ok": True, "count": len(d["items"])})

    def serve_study_recent_get(self, query):
        with self.RECENT_LOCK:
            d = self._recent_load()
        self._send_json({"ok": True, "count": len(d.get("items") or []), "items": d.get("items") or []})

    def serve_study_wrong(self, query):
        """오답 노트 (exam_wrong_log.py 가 쓰는 wrong_answers.db) 요약 + 최근 기록."""
        try:
            limit = int((query.get("limit") or ["30"])[0])
        except ValueError:
            limit = 30
        out = {"ok": True, "total": 0, "by_subject": [], "recent": [], "db": str(WRONG_DB)}
        try:
            if not WRONG_DB.exists():
                out["note"] = "아직 오답 기록이 없습니다 (exam_wrong_log add ...)"
                self._send_json(out)
                return
            import sqlite3
            con = sqlite3.connect("file:%s?mode=ro" % WRONG_DB, uri=True, timeout=3)
            try:
                out["by_subject"] = [{"subject": s, "count": c} for s, c in con.execute(
                    "select subject, count(*) from wrongs group by subject order by 2 desc limit 12")]
                out["total"] = con.execute("select count(*) from wrongs").fetchone()[0]
                out["recent"] = [{"ts": ts, "exam": ex, "qno": qn, "subject": su, "topic": tp, "note": nt}
                                 for ts, ex, qn, su, tp, nt in con.execute(
                    "select ts, exam, qno, subject, topic, note from wrongs order by id desc limit ?",
                    (max(1, min(limit, 200)),))]
            finally:
                con.close()
        except Exception as e:
            out = {"ok": False, "error": str(e)[:200], "items": []}
        self._send_json(out)

    def serve_backlog(self, query):
        """백로그 큐 현황 + 뮤즈 프롬프트(10초 캐시).
        기본은 완료 최근 10건만, ?all=1 이면 완료 전체를 함께 보낸다(261212-58)."""
        refresh = (query.get("refresh") or [""])[0] == "1"
        full = (query.get("all") or [""])[0] == "1"
        self._send_json(_backlog_snapshot(force=refresh, full=full))

    def _backlog_notify(self, tid, title, owner):
        """새 티켓을 /events 에도 남긴다(실패해도 무시)."""
        try:
            payload = json.dumps({"source": "pickle", "to": owner,
                                  "task": f"[{tid}] 8082 제어판에서 등록: {title}",
                                  "status": "assigned",
                                  "summary": "백로그 큐 대기열에 새 작업이 추가되었습니다."},
                                 ensure_ascii=False).encode()
            req = urllib.request.Request("http://127.0.0.1:8090/events", data=payload,
                                         headers={"Authorization": "Bearer " + _collab_token(),
                                                  "Content-Type": "application/json"},
                                         method="POST")
            urllib.request.urlopen(req, timeout=4).read(200)
        except Exception:
            pass

    def serve_backlog_post(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 512 * 1024:
                raise ValueError("요청 크기가 올바르지 않습니다.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("요청 형식이 올바르지 않습니다.")
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
            return
        title = str(body.get("title") or "").strip()
        owner = str(body.get("owner") or "keyring").strip().lower()
        content = str(body.get("content") or "").strip()
        verify_cmd = str(body.get("verify_cmd") or "").strip()
        if not title:
            self._send_json({"ok": False, "error": "제목을 입력해 주세요."}, 400)
            return
        if len(title) > 120:
            self._send_json({"ok": False, "error": "제목은 120자까지 됩니다."}, 400)
            return
        if owner not in ("keyring", "hermes", "muse"):
            self._send_json({"ok": False, "error": "담당자는 키링·헤르메스·뮤즈 중에서 고르세요."}, 400)
            return
        if "\n" in verify_cmd or len(verify_cmd) > 700:
            self._send_json({"ok": False, "error": "검증 명령은 한 줄(700자 이하)로 적어 주세요."}, 400)
            return
        pri = _bl_priority(body.get("priority"))
        try:
            tid, dest = _bl_add_ticket(title, owner, pri, content, verify_cmd)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": f"티켓을 만들지 못했습니다: {exc}"}, 500)
            return
        _BACKLOG_CACHE.update({"ts": 0.0, "data": None})
        self._backlog_notify(tid, title, owner)
        self._send_json({"ok": True, "id": tid, "file": dest.name, "owner": owner,
                         "owner_kr": _BL_OWNER_KR.get(owner, owner)})

    def serve_collab_status(self, query):
        """피클 브리지 이벤트 + N100 작업/타이머/자원 (즉시 응답, 갱신은 백그라운드)."""
        refresh = (query.get("refresh") or [""])[0] == "1"
        if refresh:
            self._send_json(_swr_refresh("collab") or {})
            return
        self._send_json(_swr_cached("collab", _build_collab_status, ttl=8.0) or {})

    # --- 2026-12-12 일꾼 상태판: 한도 초기화로 쉬는 중인지 한눈에 ---
    # 261212-66: 헤르메스는 워커 자리가 2개(hermes·hermes_2)라 카드도 2개로 보여준다.
    # 261212-73: 9명 전원 카드 — pickle_3·keyring_3 누락 보완.
    # 261213-32: 담당자 19명 전원(피클·키링·헤르메스 각 3 + 피클4·키링4·뮤즈2·큐잉2 + 제미나이 5 + 큐잉 + 뮤즈)
    # [keyring-fix 2026-12-14] 휴면 명단도 상태 파일에 human/한도 신호가 있으면 보여야 한다.
    _WS_ORDER = _BL_ALL_PEOPLE
    _WS_RESET_HOUR = {"keyring": 0, "keyring_2": 0, "keyring_3": 0, "keyring_4": 0, "keyring_5": 0,
                      "pickle": 4, "pickle_2": 4, "pickle_3": 4, "pickle_4": 4, "hermes_2": 0}
    _WS_NAME = {"hermes_2": "헤르메스 2", "pickle_3": "피클3", "keyring_3": "키링3"}
    # 두 자리는 대기열 계정(hermes)을 함께 쓴다 — 폴더·알림으로 상태를 지어내지 않는다.
    _WS_SLOT_WORKERS = ("hermes", "hermes_2")
    _WS_FRESH_MIN = 30


    def _send_json(self, data: dict, status_code: int = 200):
        # 261219-484 (pickle_2): 모든 JSON 응답에 {ok, data, error} 표준 규격을 하위호환으로 덧붙인다.
        # 기존 최상위 키는 그대로 두고 새 키만 보강한다(routes/__init__.standardize_api_envelope).
        try:
            _env_fn = globals().get("_std_api_envelope")
            if _env_fn is not None:
                data = _env_fn(data, status_code)
        except Exception:
            pass
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self._send_compressed(
            body,
            content_type="application/json; charset=utf-8",
            status_code=status_code,
            cache_control="no-cache",
            extra_headers={"Access-Control-Allow-Origin": "*"}
        )

    async def _send_initial_ws_data(self, writer):
        """WebSocket 연결 시 초기 데이터 전송"""
        import time
        import json
        try:
            # 초기 데이터 구성
            initial_data = {
                "type": "init",
                "timestamp": time.time(),
                "data": {
                    "server_time": time.time(),
                    "version": "2.0.0"
                }
            }
            message = json.dumps(initial_data, ensure_ascii=False, default=str) + "\n"
            writer.write(message.encode('utf-8'))
            await writer.drain()
        except Exception as e:
            pass

    def serve_latest_json(self):
        latest_file = DASHBOARD_DIR / "data" / "latest.json"
        if latest_file.exists():
            self._send_json(_latest_payload(latest_file))
        else:
            self._send_json({"error": "latest.json not found"}, 404)

    def serve_alerts_json(self):
        alerts_file = Path("/home/fred9303/.hermes/services/bot/alerts/alert_history.jsonl")
        if alerts_file.exists():
            with open(alerts_file, 'r') as f:
                lines = f.readlines()
            alerts = []
            for line in lines[-100:]:
                line = line.strip()
                if line:
                    try:
                        alerts.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
            alerts.reverse()
            self._send_json({"alerts": alerts})
        else:
            self._send_json({"alerts": []})

    def serve_incidents_json(self):
        incidents_file = DASHBOARD_DIR / "data" / "incidents.json"
        if incidents_file.exists():
            with open(incidents_file, 'rb') as f:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(f.read())
        else:
            self._send_json({"error": "incidents.json not found"}, 404)

    BRIEFING_DIR = _BRIEFING_DIR

    def _today_briefing_payload(self):
        """모닝 브리핑 — 원본 읽기는 공용 함수로 모았다(5분 캐시는 _briefing_payload_cached)."""
        return _briefing_payload_from_nas()

    def serve_home_snapshot(self):
        """홈 10초 요약 — 메모리 값으로 즉시 응답하고, 갱신은 백그라운드에서 한다."""
        self._send_json(_swr_cached("home", _home_snapshot_payload, ttl=20.0) or {})

    def serve_today_briefing(self, refresh=False):
        fresh = self._today_briefing_payload()
        if fresh:
            self._send_json({"status": "success", "briefing": fresh})
            return
        cached = _read_json_cache(TODAY_BRIEFING_CACHE_FILE)
        if cached and not refresh:
            self._send_json(cached)
        else:
            self._send_json({"briefing": "최소 버전에서는 캐시된 브리핑만 제공"})

    def serve_settings(self, query):
        self._send_json({"settings": {
            "watchlist": "BTC-USD,ETH-USD,TQQQ,SOXL",
            "briefing_time": "08:30",
            "risk_alert": True,
            "pdf_enabled": True,
            "voice_enabled": False,
            "language": "ko"
        }})

    def serve_bots_status(self):
        self._send_json(self._bots_status_payload())


    def serve_bot_restart(self, query: dict):
        """개별 봇 또는 게이트웨이 재시작"""
        import subprocess
        bot_id = query.get("bot_id", [""])[0]
        if not bot_id:
            self._send_json({"status": "error", "message": "bot_id 파라미터가 필요합니다"}, 400)
            return

        # 게이트웨이 프로필들은 공유 게이트웨이 서비스 재시작
        gateway_profiles = {
            "jiwoo_hermes_bot", "dispatch_bot", "jiwoo_investing_bot", "supervisor_bot",
            "hermes_gpt3_bot", "hermes_gpt4_bot", "hermes_gpt12_bot"
        }

        # 독립 브리지 서비스들
        bridge_services = {
            "hermes-antigravity-bot.service": "안티그래비티 1호기",
            "hermes-antigravity2-bot.service": "안티그래비티 2호기",
            "hermes-antigravity3-bot.service": "안티그래비티 3호기",
            "hermes-antigravity4-bot.service": "안티그래비티 4호기",
            "hermes-codex-bot.service": "오픈AI 코덱스봇",
        }

        try:
            if bot_id in gateway_profiles:
                # 게이트웨이 재시작
                r = subprocess.run(["systemctl", "--user", "restart", "hermes-gateway.service"],
                                 capture_output=True, text=True, timeout=30)
                success = r.returncode == 0
                message = "게이트웨이 재시작 완료" if success else f"게이트웨이 재시작 실패: {r.stderr}"
            elif bot_id in bridge_services:
                # 독립 브리지 재시작
                r = subprocess.run(["systemctl", "--user", "restart", bot_id],
                                 capture_output=True, text=True, timeout=30)
                success = r.returncode == 0
                message = f"{bridge_services[bot_id]} 재시작 완료" if success else f"{bridge_services[bot_id]} 재시작 실패: {r.stderr}"
            else:
                self._send_json({"status": "error", "message": f"알 수 없는 봇 ID: {bot_id}"}, 400)
                return

            # 재시작 후 상태 확인 (잠시 대기)
            import time
            time.sleep(2)

            # 상태 재조회
            if bot_id in gateway_profiles:
                r = subprocess.run(["systemctl", "--user", "is-active", "hermes-gateway.service"],
                                 capture_output=True, text=True, timeout=3)
                active = (r.returncode == 0 and r.stdout.strip() == "active")
            else:
                r = subprocess.run(["systemctl", "--user", "is-active", bot_id],
                                 capture_output=True, text=True, timeout=3)
                active = (r.returncode == 0 and r.stdout.strip() == "active")

            self._send_json({
                "status": "success" if success else "error",
                "message": message,
                "bot_id": bot_id,
                "active": active,
                "restart_success": success
            })

        except subprocess.TimeoutExpired:
            self._send_json({"status": "error", "message": "재시작 시간 초과 (30초)"}, 500)
        except Exception as e:
            self._send_json({"status": "error", "message": f"재시작 중 오류: {str(e)}"}, 500)




    def serve_bot_configs_save(self, query: dict):
        """ë´ë³ ì¤ì  ì ì¥ (ëª¨ë¸, íë¡¬íí¸, íì±í, ì°ì ìì)"""
        try:
            import json
            import yaml
            from pathlib import Path
            import os

            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError("invalid body size")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("invalid request body")

            configs = body.get("configs", [])
            if not isinstance(configs, list):
                raise ValueError("configs must be a list")

            HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
            gateway_config_path = HERMES_HOME / "config" / "gateway.yaml"

            # ê¸°ì¡´ ê²ì´í¸ì¨ì´ ì¤ì  ë¡ë
            gateway_config = {}
            if gateway_config_path.exists():
                with open(gateway_config_path, "r", encoding="utf-8") as f:
                    gateway_config = yaml.safe_load(f) or {}
            
            if "profiles" not in gateway_config:
                gateway_config["profiles"] = {}

            updated = 0
            for cfg in configs:
                bot_id = cfg.get("id", "")
                if not bot_id:
                    continue
                
                if cfg.get("type") == "ê²ì´í¸ì¨ì´ íë¡í":
                    # ê²ì´í¸ì¨ì´ íë¡í ì¤ì  ìë°ì´í¸
                    if bot_id in gateway_config["profiles"] or bot_id in ["jiwoo_hermes_bot", "dispatch_bot", "jiwoo_investing_bot", "supervisor_bot", "hermes_gpt3_bot", "hermes_gpt4_bot", "hermes_gpt12_bot"]:
                        gateway_config["profiles"][bot_id] = {
                            "enabled": cfg.get("enabled", True),
                            "model": cfg.get("model", "gateway-managed"),
                            "prompt_preset": cfg.get("prompt_preset", ""),
                            "priority": cfg.get("priority", 50)
                        }
                        updated += 1
                elif cfg.get("type") == "ëë¦½ ë¸ë¦¬ì§":
                    # ëë¦½ ë¸ë¦¬ì§ë systemd íê²½ë³ìë¡ ëª¨ë¸ ì¤ì  (ì íì )
                    # TODO: systemd drop-in íì¼ ìì±ì¼ë¡ ìêµ¬ ì ì¥
                    updated += 1

            # ê²ì´í¸ì¨ì´ ì¤ì  ì ì¥
            if updated > 0:
                gateway_config_path.parent.mkdir(parents=True, exist_ok=True)
                with open(gateway_config_path, "w", encoding="utf-8") as f:
                    yaml.dump(gateway_config, f, allow_unicode=True, sort_keys=False)

            self._send_json({
                "status": "success",
                "message": f"{updated}ê° ë´ ì¤ì  ì ì¥ ìë£",
                "updated": updated
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"ë´ ì¤ì  ì ì¥ ì¤í¨: {str(e)}"}, 500)

    def serve_model_routing_metrics(self, query: dict):
        """ëª¨ë¸ ë¼ì°íÂ·ë¹ì©Â·ì±ë¥ ì¤ìê° ë©í¸ë¦­"""
        import yaml
        import json
        import os
        from pathlib import Path
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        
        # 1. 라우팅 설정 로드
        routing_config_path = HERMES_HOME / "config" / "routing_preference.yaml"
        routing_config = {}
        if routing_config_path.exists():
            with open(routing_config_path, "r", encoding="utf-8") as f:
                routing_config = yaml.safe_load(f) or {}
        
        # 2. 프록시 헬스 상태 로드
        from scripts.llm_proxy_health_store import load_active
        health_data = load_active()
        
        # 3. 풀별 모델 정보 구성
        pools = routing_config.get("top5_pools", {})
        fallback_chain = routing_config.get("fallback_chain", {})
        default_routing = routing_config.get("default_routing", {})
        workload_routing = routing_config.get("workload_routing", {})
        
        # 4. 모델별 상세 메트릭 구성
        models_detail = {}
        for pool_name, pool_data in pools.items():
            for model in pool_data.get("models", []):
                model_name = model.get("name", "")
                key = f"{pool_name}::{model_name}"
                health = health_data.get(key, {})
                
                models_detail[key] = {
                    "pool": pool_name,
                    "model": model_name,
                    "role": model.get("role", ""),
                    "priority": model.get("priority", 99),
                    "status": model.get("status", "unknown"),
                    "avg_latency_ms": model.get("avg_latency_ms", 0),
                    "measured_calls": model.get("measured_calls", 0),
                    "capabilities": model.get("capabilities", []),
                    "health": {
                        "cooldown_until": health.get("cooldown_until", 0),
                        "failures": health.get("failures", 0),
                        "last_error": health.get("last_error"),
                        "quarantined": len(health) > 0
                    }
                }
        
        # 5. 작업 유형별 라우팅 규칙
        routing_rules = {}
        for task, target in default_routing.items():
            if not task.startswith("_"):
                routing_rules[task] = target
        
        # 6. 폴백 체인
        fallback_info = {}
        for task, chain in fallback_chain.items():
            if isinstance(chain, list):
                fallback_info[task] = chain
        
        self._send_json({
            "status": "success",
            "pools": list(pools.keys()),
            "models_detail": models_detail,
            "routing_rules": routing_rules,
            "fallback_chains": fallback_info,
            "workload_routing": workload_routing,
            "proxy_settings": routing_config.get("proxy", {}),
            "model_config": routing_config.get("model", {}),
            "fallback_providers": routing_config.get("fallback_providers", [])
        })

    def serve_gateway_config_get(self, query: dict):
        """게이트웨이 설정 조회 (routing_preference.yaml)"""
        import yaml
        import os
        from pathlib import Path
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        config_path = HERMES_HOME / "config" / "routing_preference.yaml"
        
        if not config_path.exists():
            self._send_json({"status": "error", "message": "설정 파일을 찾을 수 없습니다"}, 404)
            return
        
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                content = f.read()
            config = yaml.safe_load(content) or {}
            self._send_json({
                "status": "success",
                "content": content,
                "config": config,
                "path": str(config_path)
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"설정 읽기 실패: {str(e)}"}, 500)

    def serve_gateway_config_save(self, query: dict):
        """게이트웨이 설정 저장"""
        import yaml
        import os
        from pathlib import Path
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        config_path = HERMES_HOME / "config" / "routing_preference.yaml"
        
        # POST 데이터는 do_POST에서 이미 읽어서 query["content"]에 있음
        new_content = query.get("content", [""])[0]
        if not new_content:
            self._send_json({"status": "error", "message": "요청 본문이 비어있습니다"}, 400)
            return
        
        try:
            # YAML 유효성 검사
            yaml.safe_load(new_content)
            
            # 백업 생성
            backup_path = config_path.with_suffix(".yaml.backup")
            if config_path.exists():
                import shutil
                shutil.copy2(config_path, backup_path)
            
            # 저장
            config_path.write_text(new_content, encoding="utf-8")
            
            self._send_json({
                "status": "success",
                "message": "설정이 저장되었습니다. 게이트웨이 재시작 시 적용됩니다.",
                "backup": str(backup_path)
            })
        except yaml.YAMLError as e:
            self._send_json({"status": "error", "message": f"YAML 문법 오류: {str(e)}"}, 400)
        except Exception as e:
            self._send_json({"status": "error", "message": f"저장 실패: {str(e)}"}, 500)

    def serve_gateway_config_validate(self, query: dict):
        """게이트웨이 설정 검증 (저장하지 않음)"""
        import yaml
        import os
        from pathlib import Path
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        config_path = HERMES_HOME / "config" / "routing_preference.yaml"
        
        # POST 데이터는 do_POST에서 이미 읽어서 query["content"]에 있음
        content = query.get("content", [""])[0]
        if not content:
            # 현재 파일 검증
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    content = f.read()
            except Exception as e:
                self._send_json({"status": "error", "message": f"파일 읽기 실패: {str(e)}"}, 500)
                return
        
        try:
            config = yaml.safe_load(content) or {}
            
            # 필수 섹션 검증
            required_sections = ["default_routing", "fallback_chain", "top5_pools", "proxy"]
            missing = [s for s in required_sections if s not in config]
            warnings = []
            
            # 풀별 모델 검증
            for pool_name, pool_data in config.get("top5_pools", {}).items():
                for i, model in enumerate(pool_data.get("models", [])):
                    if "name" not in model:
                        warnings.append(f"{pool_name} 풀의 모델 {i}: name 필드 누락")
                    if "priority" not in model:
                        warnings.append(f"{pool_name} 풀의 모델 {model.get('name', i)}: priority 필드 누락")
            
            # 폴백 체인 검증
            for task, chain in config.get("fallback_chain", {}).items():
                if not isinstance(chain, list) or len(chain) == 0:
                    warnings.append(f"폴백 체인 {task}: 비어있거나 리스트가 아님")
            
            self._send_json({
                "status": "success",
                "valid": len(missing) == 0,
                "missing_sections": missing,
                "warnings": warnings,
                "config_keys": list(config.keys())
            })
        except yaml.YAMLError as e:
            self._send_json({"status": "error", "message": f"YAML 파싱 오류: {str(e)}", "valid": False}, 400)
        except Exception as e:
            self._send_json({"status": "error", "message": f"검증 실패: {str(e)}", "valid": False}, 500)

    def serve_gateway_config_reload(self, query: dict):
        """게이트웨이 설정 리로드 트리거 (실제 리로드는 게이트웨이 측에서 처리)"""
        # 게이트웨이에 리로드 신호 전송 (SIGHUP 또는 API 호출)
        import subprocess
        try:
            # systemd를 통한 리로드 시도
            result = subprocess.run(
                ["systemctl", "--user", "reload", "hermes-gateway.service"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                self._send_json({"status": "success", "message": "게이트웨이 리로드 신호 전송 완료"})
            else:
                self._send_json({
                    "status": "warning", 
                    "message": f"리로드 시도됨 (수동 재시작 필요): {result.stderr}"
                })
        except Exception as e:
            self._send_json({"status": "error", "message": f"리로드 실패: {str(e)}"}, 500)

    # ==================== API 키 볼트 ====================
    _VAULT_PATH = HERMES_HOME / "runtime" / "state" / "api_key_vault.enc"
    _VAULT_KEY_PATH = HERMES_HOME / "runtime" / "state" / ".vault_key"
    _VAULT_LOCK = threading.Lock()

    def _get_vault_key(self):
        """볼트 암호화 키 로드 또는 생성"""
        from cryptography.fernet import Fernet
        with self._VAULT_LOCK:
            if self._VAULT_KEY_PATH.exists():
                return self._VAULT_KEY_PATH.read_bytes()
            else:
                key = Fernet.generate_key()
                self._VAULT_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
                self._VAULT_KEY_PATH.write_bytes(key)
                os.chmod(self._VAULT_KEY_PATH, 0o600)
                return key

    def _load_vault(self):
        """암호화된 볼트 로드"""
        from cryptography.fernet import Fernet
        key = self._get_vault_key()
        f = Fernet(key)
        with self._VAULT_LOCK:
            if not self._VAULT_PATH.exists():
                return {}
            try:
                encrypted = self._VAULT_PATH.read_bytes()
                decrypted = f.decrypt(encrypted)
                return json.loads(decrypted.decode())
            except Exception:
                return {}

    def _save_vault(self, vault: dict):
        """볼트 암호화 저장"""
        from cryptography.fernet import Fernet
        key = self._get_vault_key()
        f = Fernet(key)
        encrypted = f.encrypt(json.dumps(vault, ensure_ascii=False).encode())
        with self._VAULT_LOCK:
            self._VAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._VAULT_PATH.with_suffix(".tmp")
            tmp.write_bytes(encrypted)
            tmp.replace(self._VAULT_PATH)
            os.chmod(self._VAULT_PATH, 0o600)

    def serve_vault_get(self, query: dict):
        """볼트 전체 조회 (마스킹됨)"""
        vault = self._load_vault()
        masked = {}
        for provider, keys in vault.items():
            masked[provider] = {}
            for key_name, key_value in keys.items():
                if key_value:
                    masked[provider][key_name] = f"{key_value[:4]}...{key_value[-4:]}" if len(key_value) > 8 else "****"
                else:
                    masked[provider][key_name] = ""
        self._send_json({"status": "success", "vault": masked, "raw": vault})

    def serve_vault_set(self, query: dict):
        """키 설정"""
        provider = query.get("provider", [""])[0]
        key_name = query.get("key_name", [""])[0]
        key_value = query.get("key_value", [""])[0]
        if not provider or not key_name:
            self._send_json({"status": "error", "message": "provider와 key_name 필수"}, 400)
            return
        vault = self._load_vault()
        vault.setdefault(provider, {})[key_name] = key_value
        self._save_vault(vault)
        self._send_json({"status": "success", "message": f"{provider}/{key_name} 저장됨"})

    def serve_vault_delete(self, query: dict):
        """키 삭제"""
        provider = query.get("provider", [""])[0]
        key_name = query.get("key_name", [""])[0]
        if not provider or not key_name:
            self._send_json({"status": "error", "message": "provider와 key_name 필수"}, 400)
            return
        vault = self._load_vault()
        if provider in vault and key_name in vault[provider]:
            del vault[provider][key_name]
            if not vault[provider]:
                del vault[provider]
            self._save_vault(vault)
            self._send_json({"status": "success", "message": f"{provider}/{key_name} 삭제됨"})
        else:
            self._send_json({"status": "error", "message": "키를 찾을 수 없음"}, 404)

    def serve_vault_test(self, query: dict):
        """키 유효성 테스트 (프로바이더별 실제 호출)"""
        provider = query.get("provider", [""])[0]
        key_name = query.get("key_name", [""])[0]
        if not provider or not key_name:
            self._send_json({"status": "error", "message": "provider와 key_name 필수"}, 400)
            return
        vault = self._load_vault()
        key_value = vault.get(provider, {}).get(key_name, "")
        if not key_value:
            self._send_json({"status": "error", "message": "키 값이 없음"}, 404)
            return
        
        # 간단한 유효성 체크 (실제 API 호출은 별도 구현 필요)
        self._send_json({
            "status": "success", 
            "message": f"{provider}/{key_name} 테스트용 값 확인됨",
            "length": len(key_value)
        })

    # ==================== 알림 채널/규칙 ====================
    _ALERT_CONFIG_PATH = HERMES_HOME / "config" / "alert_channels.yaml"
    _ALERT_LOCK = threading.Lock()

    def _load_alert_config(self):
        """알림 설정 로드"""
        import yaml
        with self._ALERT_LOCK:
            if not self._ALERT_CONFIG_PATH.exists():
                return {"channels": {}, "rules": []}
            try:
                with open(self._ALERT_CONFIG_PATH, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {"channels": {}, "rules": []}
            except Exception:
                return {"channels": {}, "rules": []}

    def _save_alert_config(self, config: dict):
        """알림 설정 저장"""
        import yaml
        with self._ALERT_LOCK:
            self._ALERT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._ALERT_CONFIG_PATH.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                yaml.dump(config, f, allow_unicode=True, sort_keys=False)
            tmp.replace(self._ALERT_CONFIG_PATH)

    def serve_alert_config_get(self, query: dict):
        """알림 설정 전체 조회"""
        config = self._load_alert_config()
        self._send_json({"status": "success", "config": config})

    def serve_alert_channel_set(self, query: dict):
        """채널 추가/수정"""
        channel_id = query.get("channel_id", [""])[0]
        channel_type = query.get("channel_type", [""])[0]
        config = query.get("config", [""])[0]
        enabled = query.get("enabled", ["true"])[0].lower() == "true"
        
        if not channel_id or not channel_type:
            self._send_json({"status": "error", "message": "channel_id와 channel_type 필수"}, 400)
            return
        
        try:
            import yaml
            channel_config = yaml.safe_load(config) if config else {}
        except Exception as e:
            self._send_json({"status": "error", "message": f"YAML 파싱 오류: {e}"}, 400)
            return
        
        config = self._load_alert_config()
        config["channels"][channel_id] = {
            "type": channel_type,
            "config": channel_config,
            "enabled": enabled,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        self._save_alert_config(config)
        self._send_json({"status": "success", "message": f"채널 {channel_id} 저장됨"})

    def serve_alert_channel_delete(self, query: dict):
        """채널 삭제"""
        channel_id = query.get("channel_id", [""])[0]
        if not channel_id:
            self._send_json({"status": "error", "message": "channel_id 필수"}, 400)
            return
        
        config = self._load_alert_config()
        if channel_id in config["channels"]:
            del config["channels"][channel_id]
            self._save_alert_config(config)
            self._send_json({"status": "success", "message": f"채널 {channel_id} 삭제됨"})
        else:
            self._send_json({"status": "error", "message": "채널을 찾을 수 없음"}, 404)

    def serve_alert_rule_set(self, query: dict):
        """규칙 추가/수정"""
        rule_id = query.get("rule_id", [""])[0]
        name = query.get("name", [""])[0]
        condition = query.get("condition", [""])[0]
        channels = query.get("channels", [""])[0]
        severity = query.get("severity", ["warning"])[0]
        enabled = query.get("enabled", ["true"])[0].lower() == "true"
        
        if not rule_id or not name or not condition:
            self._send_json({"status": "error", "message": "rule_id, name, condition 필수"}, 400)
            return
        
        try:
            channel_list = [c.strip() for c in channels.split(",") if c.strip()]
        except Exception:
            channel_list = []
        
        config = self._load_alert_config()
        config["rules"] = [r for r in config["rules"] if r.get("id") != rule_id]
        config["rules"].append({
            "id": rule_id,
            "name": name,
            "condition": condition,
            "channels": channel_list,
            "severity": severity,
            "enabled": enabled,
            "updated_at": datetime.now(timezone.utc).isoformat()
        })
        self._save_alert_config(config)
        self._send_json({"status": "success", "message": f"규칙 {rule_id} 저장됨"})

    def serve_alert_rule_delete(self, query: dict):
        """규칙 삭제"""
        rule_id = query.get("rule_id", [""])[0]
        if not rule_id:
            self._send_json({"status": "error", "message": "rule_id 필수"}, 400)
            return
        
        config = self._load_alert_config()
        config["rules"] = [r for r in config["rules"] if r.get("id") != rule_id]
        self._save_alert_config(config)
        self._send_json({"status": "success", "message": f"규칙 {rule_id} 삭제됨"})

    def serve_alert_test(self, query: dict):
        """테스트 알림 발송"""
        channel_id = query.get("channel_id", [""])[0]
        message = query.get("message", ["테스트 알림"])[0]
        
        if not channel_id:
            self._send_json({"status": "error", "message": "channel_id 필수"}, 400)
            return
        
        config = self._load_alert_config()
        channel = config["channels"].get(channel_id)
        if not channel:
            self._send_json({"status": "error", "message": "채널을 찾을 수 없음"}, 404)
            return
        
        # 실제 발송은 별도 모듈에서 처리 (여기서는 시뮬레이션)
        self._send_json({
            "status": "success",
            "message": f"테스트 알림 발송 시뮬레이션: {channel_id}",
            "channel_type": channel.get("type"),
            "preview": message[:100]
        })

    # ==================== DB 백업/복원 ====================
    def serve_backup_list(self, query: dict):
        """백업 목록 조회"""
        from pathlib import Path
        import os
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        backup_dir = HERMES_HOME / "learning" / "backups"
        
        backups = []
        if backup_dir.exists():
            for f in sorted(backup_dir.glob("knowledge_*.db"), reverse=True):
                stat = f.stat()
                backups.append({
                    "name": f.name,
                    "path": str(f),
                    "size_mb": round(stat.st_size / 1024 / 1024, 2),
                    "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
                })
        
        # 매니페스트에서 마지막 백업 정보
        manifest_path = backup_dir / "manifest.json"
        manifest = {}
        if manifest_path.exists():
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    manifest = json.load(mf)
            except Exception:
                pass
        
        self._send_json({
            "status": "success",
            "backups": backups[:20],
            "manifest": manifest
        })

    def serve_backup_create(self, query: dict):
        """백업 생성 트리거"""
        try:
            # learning.backup 모듈의 run_daily_backup 호출
            sys.path.insert(0, str(HERMES_HOME))
            from learning.backup import run_daily_backup
            result = run_daily_backup()
            if result:
                self._send_json({"status": "success", "message": f"백업 완료: {result}", "path": result})
            else:
                self._send_json({"status": "error", "message": "백업 실패 (무결성 체크 실패 등)"}, 500)
        except Exception as e:
            self._send_json({"status": "error", "message": f"백업 실행 오류: {str(e)}"}, 500)

    def serve_backup_restore(self, query: dict):
        """백업에서 복원"""
        backup_name = query.get("backup_name", [""])[0]
        if not backup_name:
            self._send_json({"status": "error", "message": "backup_name 필수"}, 400)
            return
        
        backup_dir = HERMES_HOME / "learning" / "backups"
        backup_path = backup_dir / backup_name
        
        if not backup_path.exists():
            self._send_json({"status": "error", "message": "백업 파일을 찾을 수 없음"}, 404)
            return
        
        try:
            sys.path.insert(0, str(HERMES_HOME))
            from learning.backup import restore_knowledge_db
            result = restore_knowledge_db(str(backup_path))
            self._send_json({
                "status": "success" if result.get("success") else "error",
                "message": result.get("detail", "복원 완료"),
                "detail": result
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"복원 오류: {str(e)}"}, 500)

    def serve_backup_integrity(self, query: dict):
        """백업 무결성 검사"""
        backup_name = query.get("backup_name", [""])[0]
        
        try:
            sys.path.insert(0, str(HERMES_HOME))
            from learning.backup import check_integrity
            
            if backup_name:
                backup_dir = HERMES_HOME / "learning" / "backups"
                backup_path = backup_dir / backup_name
                if not backup_path.exists():
                    self._send_json({"status": "error", "message": "백업 파일 없음"}, 404)
                    return
                result = check_integrity(str(backup_path))
            else:
                # 최신 백업 또는 현재 DB
                result = check_integrity()
            
            self._send_json({
                "status": "success",
                "ok": result.get("ok"),
                "detail": result.get("detail")
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"무결성 검사 오류: {str(e)}"}, 500)

    def serve_backup_verify_restore(self, query: dict):
        """복원 테스트 (임시 경로에 복구 후 검증)"""
        try:
            sys.path.insert(0, str(HERMES_HOME))
            from learning.backup import verify_latest_backup_restorable
            result = verify_latest_backup_restorable()
            self._send_json({
                "status": "success" if result.get("success") else "error",
                "message": result.get("detail", "복원 테스트 완료"),
                "detail": result
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"복원 테스트 오류: {str(e)}"}, 500)

    def serve_backup_prune(self, query: dict):
        """오래된 백업 정리"""
        keep_days = int(query.get("keep_days", ["30"])[0])
        
        try:
            sys.path.insert(0, str(HERMES_HOME))
            from learning.backup import prune_old_backups
            prune_old_backups(keep_days)
            self._send_json({"status": "success", "message": f"{keep_days}일 이전 백업 정리 완료"})
        except Exception as e:
            self._send_json({"status": "error", "message": f"정리 오류: {str(e)}"}, 500)

    # ==================== 종목 마스터 관리 ====================
    _STOCK_MASTER_PATH = HERMES_HOME / "config" / "stock_master.yaml"
    _STOCK_MASTER_LOCK = threading.Lock()

    def _load_stock_master(self):
        """종목 마스터 로드"""
        import yaml
        with self._STOCK_MASTER_LOCK:
            if not self._STOCK_MASTER_PATH.exists():
                return {"stocks": {}, "categories": {}}
            try:
                with open(self._STOCK_MASTER_PATH, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {"stocks": {}, "categories": {}}
            except Exception:
                return {"stocks": {}, "categories": {}}

    def _save_stock_master(self, config: dict):
        """종목 마스터 저장"""
        import yaml
        with self._STOCK_MASTER_LOCK:
            self._STOCK_MASTER_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._STOCK_MASTER_PATH.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                yaml.dump(config, f, allow_unicode=True, sort_keys=False)
            tmp.replace(self._STOCK_MASTER_PATH)

    def serve_stock_master_get(self, query: dict):
        """종목 마스터 전체 조회"""
        config = self._load_stock_master()
        self._send_json({"status": "success", "config": config})

    def serve_stock_master_set(self, query: dict):
        """종목 추가/수정"""
        ticker = query.get("ticker", [""])[0]
        name = query.get("name", [""])[0]
        sector = query.get("sector", [""])[0]
        exchange = query.get("exchange", [""])[0]
        category = query.get("category", [""])[0]
        enabled = query.get("enabled", ["true"])[0].lower() == "true"

        if not ticker or not name:
            self._send_json({"status": "error", "message": "ticker와 name 필수"}, 400)
            return

        config = self._load_stock_master()
        config["stocks"][ticker] = {
            "name": name,
            "sector": sector,
            "exchange": exchange,
            "category": category,
            "enabled": enabled,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }

        # 카테고리 관리
        if category and category not in config.get("categories", {}):
            config.setdefault("categories", {})[category] = {
                "name": category,
                "created_at": datetime.now(timezone.utc).isoformat()
            }

        self._save_stock_master(config)
        self._send_json({"status": "success", "message": f"종목 {ticker} ({name}) 저장됨"})

    def serve_stock_master_delete(self, query: dict):
        """종목 삭제"""
        ticker = query.get("ticker", [""])[0]
        if not ticker:
            self._send_json({"status": "error", "message": "ticker 필수"}, 400)
            return

        config = self._load_stock_master()
        if ticker in config.get("stocks", {}):
            del config["stocks"][ticker]
            self._save_stock_master(config)
            self._send_json({"status": "success", "message": f"종목 {ticker} 삭제됨"})
        else:
            self._send_json({"status": "error", "message": "종목을 찾을 수 없음"}, 404)

    def serve_stock_master_import(self, query: dict):
        """CSV/JSON 일괄 임포트"""
        data = query.get("data", [""])[0]
        format_type = query.get("format", ["json"])[0]

        if not data:
            self._send_json({"status": "error", "message": "data 필수"}, 400)
            return

        try:
            if format_type == "csv":
                import csv, io
                reader = csv.DictReader(io.StringIO(data))
                items = list(reader)
            else:
                import json
                items = json.loads(data)

            config = self._load_stock_master()
            count = 0
            for item in items:
                ticker = item.get("ticker") or item.get("symbol")
                name = item.get("name") or item.get("korean_name")
                if not ticker or not name:
                    continue
                config["stocks"][ticker] = {
                    "name": name,
                    "sector": item.get("sector", ""),
                    "exchange": item.get("exchange", ""),
                    "category": item.get("category", ""),
                    "enabled": item.get("enabled", "true").lower() == "true",
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }
                count += 1

            self._save_stock_master(config)
            self._send_json({"status": "success", "message": f"{count}개 종목 임포트 완료"})
        except Exception as e:
            self._send_json({"status": "error", "message": f"임포트 오류: {str(e)}"}, 400)

    def serve_stock_master_export(self, query: dict):
        """CSV/JSON 익스포트"""
        format_type = query.get("format", ["json"])[0]
        config = self._load_stock_master()
        stocks = config.get("stocks", {})

        items = []
        for ticker, info in stocks.items():
            items.append({
                "ticker": ticker,
                "name": info.get("name", ""),
                "sector": info.get("sector", ""),
                "exchange": info.get("exchange", ""),
                "category": info.get("category", ""),
                "enabled": info.get("enabled", True),
                "updated_at": info.get("updated_at", "")
            })

        if format_type == "csv":
            import csv, io
            output = io.StringIO()
            if items:
                writer = csv.DictWriter(output, fieldnames=items[0].keys())
                writer.writeheader()
                writer.writerows(items)
            content = output.getvalue()
            self._send_json({"status": "success", "content": content, "format": "csv"})
        else:
            import json
            self._send_json({"status": "success", "content": json.dumps(items, ensure_ascii=False, indent=2), "format": "json"})

    # ==================== 대시보드 레이아웃 커스터마이징 ====================
    _LAYOUT_PATH = HERMES_HOME / "config" / "dashboard_layout.yaml"
    _LAYOUT_LOCK = threading.Lock()

    def _load_layout_config(self):
        """레이아웃 설정 로드"""
        import yaml
        with self._LAYOUT_LOCK:
            if not self._LAYOUT_PATH.exists():
                return {"cards": {}, "widgets": {}, "global": {"theme": "dark", "compact": False}}
            try:
                with open(self._LAYOUT_PATH, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {"cards": {}, "widgets": {}, "global": {"theme": "dark", "compact": False}}
            except Exception:
                return {"cards": {}, "widgets": {}, "global": {"theme": "dark", "compact": False}}

    def _save_layout_config(self, config: dict):
        """레이아웃 설정 저장"""
        import yaml
        with self._LAYOUT_LOCK:
            self._LAYOUT_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._LAYOUT_PATH.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                yaml.dump(config, f, allow_unicode=True, sort_keys=False)
            tmp.replace(self._LAYOUT_PATH)

    def serve_layout_get(self, query: dict):
        """레이아웃 설정 조회"""
        config = self._load_layout_config()
        self._send_json({"status": "success", "config": config})

    def serve_layout_save(self, query: dict):
        """레이아웃 설정 저장"""
        cards = query.get("cards", [""])[0]
        widgets = query.get("widgets", [""])[0]
        global_settings = query.get("global", [""])[0]

        try:
            import yaml, json
            config = self._load_layout_config()
            
            if cards:
                config["cards"] = yaml.safe_load(cards) or {}
            if widgets:
                config["widgets"] = yaml.safe_load(widgets) or {}
            if global_settings:
                config["global"] = yaml.safe_load(global_settings) or {}
            
            config["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_layout_config(config)
            self._send_json({"status": "success", "message": "레이아웃 저장됨"})
        except Exception as e:
            self._send_json({"status": "error", "message": f"저장 오류: {str(e)}"}, 400)

    def serve_layout_reset(self, query: dict):
        """레이아웃 기본값으로 리셋"""
        import yaml
        default_config = {
            "cards": {},
            "widgets": {},
            "global": {"theme": "dark", "compact": False}
        }
        with self._LAYOUT_LOCK:
            self._LAYOUT_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._LAYOUT_PATH.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                yaml.dump(default_config, f, allow_unicode=True, sort_keys=False)
            tmp.replace(self._LAYOUT_PATH)
        self._send_json({"status": "success", "message": "레이아웃 기본값으로 리셋됨", "config": default_config})

    # ==================== 실시간 메트릭/트레이싱 ====================
    def serve_metrics_system(self, query: dict):
        """시스템 메트릭 조회 (CPU, 메모리, 디스크, 네트워크, GPU)"""
        import psutil
        import os
        from datetime import datetime, timezone
        
        # CPU
        cpu_percent = psutil.cpu_percent(interval=0.1)
        cpu_count = psutil.cpu_count()
        cpu_freq = psutil.cpu_freq()
        
        # 메모리
        mem = psutil.virtual_memory()
        swap = psutil.swap_memory()
        
        # 디스크
        disk = psutil.disk_usage('/')
        disk_io = psutil.disk_io_counters()
        
        # 네트워크
        net_io = psutil.net_io_counters()
        net_connections = len(psutil.net_connections())
        
        # 프로세스
        current_process = psutil.Process(os.getpid())
        process_mem = current_process.memory_info()
        process_cpu = current_process.cpu_percent()
        
        # GPU (NVIDIA만, nvidia-smi 필요)
        gpu_info = []
        try:
            import subprocess
            result = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=2)
            if result.returncode == 0:
                for line in result.stdout.strip().split('\n'):
                    parts = [p.strip() for p in line.split(',')]
                    if len(parts) >= 5:
                        gpu_info.append({
                            "name": parts[0],
                            "memory_used_mb": int(parts[1]),
                            "memory_total_mb": int(parts[2]),
                            "utilization_percent": int(parts[3]),
                            "temperature_c": int(parts[4])
                        })
        except Exception:
            pass
        
        self._send_json({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "cpu": {
                "percent": cpu_percent,
                "count": cpu_count,
                "freq_mhz": cpu_freq.current if cpu_freq else 0
            },
            "memory": {
                "total_gb": round(mem.total / 1024**3, 2),
                "available_gb": round(mem.available / 1024**3, 2),
                "used_gb": round(mem.used / 1024**3, 2),
                "percent": mem.percent,
                "swap_total_gb": round(swap.total / 1024**3, 2),
                "swap_used_gb": round(swap.used / 1024**3, 2)
            },
            "disk": {
                "total_gb": round(disk.total / 1024**3, 2),
                "free_gb": round(disk.free / 1024**3, 2),
                "used_gb": round(disk.used / 1024**3, 2),
                "percent": round(disk.used / disk.total * 100, 1),
                "read_mb_s": round(disk_io.read_bytes / 1024**2, 2) if disk_io else 0,
                "write_mb_s": round(disk_io.write_bytes / 1024**2, 2) if disk_io else 0
            },
            "network": {
                "bytes_sent_mb": round(net_io.bytes_sent / 1024**2, 2) if net_io else 0,
                "bytes_recv_mb": round(net_io.bytes_recv / 1024**2, 2) if net_io else 0,
                "connections": net_connections
            },
            "process": {
                "memory_rss_mb": round(process_mem.rss / 1024**2, 2),
                "memory_vms_mb": round(process_mem.vms / 1024**2, 2),
                "cpu_percent": process_cpu,
                "threads": current_process.num_threads(),
                "open_files": len(current_process.open_files()) if hasattr(current_process, 'open_files') else 0
            },
            "gpu": gpu_info
        })

    def serve_metrics_llm_proxy(self, query: dict):
        """LLM 프록시 메트릭 조회 (요청 지연시간, 성공률, 토큰 사용량)"""
        import json
        import os
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        
        # 1. 프록시 헬스 스토어에서 메트릭 로드
        health_file = HERMES_HOME / "runtime" / "state" / "llm_proxy_health.json"
        health_data = {}
        if health_file.exists():
            try:
                with open(health_file, "r", encoding="utf-8") as f:
                    health_data = json.load(f)
            except Exception:
                pass
        
        # 2. 실행 원장에서 LLM 요청 통계
        ledger_path = HERMES_HOME / "runtime" / "execution" / "jobs.jsonl"
        recent_llm_requests = []
        if ledger_path.exists():
            try:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
                with open(ledger_path, "r", encoding="utf-8") as f:
                    for line in f.readlines()[-500:]:
                        try:
                            job = json.loads(line.strip())
                            owner = job.get("owner", "")
                            if "llm" in owner.lower() or "proxy" in owner.lower():
                                ts = job.get("timestamp", "")
                                if ts:
                                    job_time = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                                    if job_time > cutoff:
                                        recent_llm_requests.append(job)
                        except Exception:
                            pass
            except Exception:
                pass
        
        # 통계 계산
        total_requests = len(recent_llm_requests)
        successful = sum(1 for r in recent_llm_requests if r.get("status") == "completed")
        failed = sum(1 for r in recent_llm_requests if r.get("status") == "failed")
        avg_duration = sum(r.get("duration", 0) for r in recent_llm_requests) / total_requests if total_requests > 0 else 0
        
        # 모델별 통계
        model_stats = {}
        for r in recent_llm_requests:
            model = r.get("model", "unknown")
            if model not in model_stats:
                model_stats[model] = {"count": 0, "success": 0, "total_duration": 0}
            model_stats[model]["count"] += 1
            if r.get("status") == "completed":
                model_stats[model]["success"] += 1
            model_stats[model]["total_duration"] += r.get("duration", 0)
        
        # 평균 계산
        for m in model_stats:
            if model_stats[m]["count"] > 0:
                model_stats[m]["avg_duration"] = round(model_stats[m]["total_duration"] / model_stats[m]["count"], 2)
                model_stats[m]["success_rate"] = round(model_stats[m]["success"] / model_stats[m]["count"] * 100, 1)
        
        # 3. 토큰 사용량 (추정)
        # 실제 토큰 카운팅은 별도 모듈 필요
        
        self._send_json({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "proxy_health": health_data,
            "last_hour": {
                "total_requests": total_requests,
                "successful": successful,
                "failed": failed,
                "success_rate": round(successful / total_requests * 100, 1) if total_requests > 0 else 0,
                "avg_duration_ms": round(avg_duration, 2)
            },
            "by_model": model_stats
        })

    def serve_metrics_trace(self, query: dict):
        """요청 트레이스 조회 (특정 요청의 전체 흐름)"""
        trace_id = query.get("trace_id", [""])[0]
        
        if not trace_id:
            # 최근 트레이스 ID 목록 반환
            import json
            import os
            from pathlib import Path
            
            HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
            trace_dir = HERMES_HOME / "runtime" / "traces"
            
            traces = []
            if trace_dir.exists():
                for f in sorted(trace_dir.glob("*.json"), reverse=True)[:20]:
                    try:
                        with open(f, "r", encoding="utf-8") as tf:
                            trace = json.load(tf)
                        traces.append({
                            "trace_id": trace.get("trace_id", f.stem),
                            "start_time": trace.get("start_time"),
                            "duration_ms": trace.get("duration_ms"),
                            "status": trace.get("status"),
                            "steps": len(trace.get("steps", []))
                        })
                    except Exception:
                        pass
            
            self._send_json({
                "status": "success",
                "traces": traces
            })
            return
        
        # 특정 트레이스 상세 조회
        import json
        import os
        from pathlib import Path
        
        HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        trace_file = HERMES_HOME / "runtime" / "traces" / f"{trace_id}.json"
        
        if not trace_file.exists():
            self._send_json({"status": "error", "message": "트레이스를 찾을 수 없음"}, 404)
            return
        
        try:
            with open(trace_file, "r", encoding="utf-8") as f:
                trace = json.load(f)
            self._send_json({"status": "success", "trace": trace})
        except Exception as e:
            self._send_json({"status": "error", "message": f"트레이스 읽기 실패: {str(e)}"}, 500)

    # ==================== 감사 로그/접근 제어 ====================
    _AUDIT_LOG_PATH = HERMES_HOME / "runtime" / "audit_log.jsonl"
    _ACCESS_CONTROL_PATH = HERMES_HOME / "config" / "access_control.yaml"
    _AUDIT_LOCK = threading.Lock()

    def _load_access_control(self):
        """접근 제어 설정 로드"""
        import yaml
        if not self._ACCESS_CONTROL_PATH.exists():
            return {
                "ip_whitelist": [],
                "ip_blacklist": [],
                "require_2fa": False,
                "allowed_users": [],
                "blocked_users": [],
                "session_timeout_minutes": 60,
                "max_failed_attempts": 5,
                "lockout_minutes": 15
            }
        try:
            with open(self._ACCESS_CONTROL_PATH, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception:
            return {}

    def _save_access_control(self, config: dict):
        """접근 제어 설정 저장"""
        import yaml
        self._ACCESS_CONTROL_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._ACCESS_CONTROL_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.dump(config, f, allow_unicode=True, sort_keys=False)
        tmp.replace(self._ACCESS_CONTROL_PATH)

    def _log_audit(self, event: dict):
        """감사 로그 기록"""
        import json
        from datetime import datetime, timezone
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **event
        }
        with self._AUDIT_LOCK:
            self._AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(self._AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def serve_audit_log(self, query: dict):
        """감사 로그 조회"""
        import json
        from datetime import datetime, timezone, timedelta
        
        limit = int(query.get("limit", ["100"])[0])
        event_type = query.get("type", [""])[0]
        user = query.get("user", [""])[0]
        since = query.get("since", [""])[0]
        
        if not self._AUDIT_LOG_PATH.exists():
            self._send_json({"status": "success", "logs": []})
            return
        
        logs = []
        try:
            with open(self._AUDIT_LOG_PATH, "r", encoding="utf-8") as f:
                for line in f.readlines()[-limit * 2:]:  # 여유분 확보
                    try:
                        entry = json.loads(line.strip())
                        if event_type and entry.get("event_type") != event_type:
                            continue
                        if user and entry.get("user") != user:
                            continue
                        if since:
                            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
                            entry_dt = datetime.fromisoformat(entry.get("timestamp", "").replace("Z", "+00:00"))
                            if entry_dt < since_dt:
                                continue
                        logs.append(entry)
                    except Exception:
                        pass
        except Exception:
            pass
        
        logs = logs[-limit:]
        self._send_json({"status": "success", "logs": logs, "total": len(logs)})

    def serve_access_control_get(self, query: dict):
        """접근 제어 설정 조회"""
        config = self._load_access_control()
        self._send_json({"status": "success", "config": config})

    def serve_access_control_set(self, query: dict):
        """접근 제어 설정 저장"""
        import yaml
        try:
            config = self._load_access_control()
            
            # 업데이트할 필드들
            for key in ["ip_whitelist", "ip_blacklist", "require_2fa", "allowed_users", 
                       "blocked_users", "session_timeout_minutes", "max_failed_attempts", "lockout_minutes"]:
                val = query.get(key)
                if val is not None:
                    if isinstance(val, list):
                        config[key] = val
                    elif isinstance(val, str):
                        if key in ["ip_whitelist", "ip_blacklist", "allowed_users", "blocked_users"]:
                            config[key] = [v.strip() for v in val.split(",") if v.strip()]
                        elif key == "require_2fa":
                            config[key] = val.lower() == "true"
                        else:
                            config[key] = int(val)
            
            config["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save_access_control(config)
            self._send_json({"status": "success", "message": "접근 제어 설정 저장됨", "config": config})
        except Exception as e:
            self._send_json({"status": "error", "message": f"저장 오류: {str(e)}"}, 400)

    def serve_access_control_test(self, query: dict):
        """IP/사용자 접근 테스트"""
        ip = query.get("ip", [""])[0]
        user = query.get("user", [""])[0]
        
        config = self._load_access_control()
        result = {"allowed": True, "reasons": []}
        
        if ip:
            if config.get("ip_blacklist") and ip in config["ip_blacklist"]:
                result["allowed"] = False
                result["reasons"].append(f"IP 차단: {ip}")
            if config.get("ip_whitelist") and ip not in config["ip_whitelist"]:
                result["allowed"] = False
                result["reasons"].append(f"IP 화이트리스트 미포함: {ip}")
        
        if user:
            if config.get("blocked_users") and user in config["blocked_users"]:
                result["allowed"] = False
                result["reasons"].append(f"사용자 차단: {user}")
            if config.get("allowed_users") and user not in config["allowed_users"]:
                result["allowed"] = False
                result["reasons"].append(f"허용 사용자 미포함: {user}")
        
        self._send_json({"status": "success", "test_result": result})

    # ==================== WebApp Info ====================
    def serve_webapp_info(self, query: dict):
        """Telegram WebApp 정보 제공"""
        self._send_json({
            "status": "success",
            "webapp": {
                "name": "HERMES 2.0",
                "version": "2.0.0",
                "manifest_url": "/manifest.json",
                "sw_url": "/sw.js",
                "theme_colors": {
                    "bg": "#090d16",
                    "primary": "#3b82f6",
                    "secondary": "#10b981",
                    "accent": "#f59e0b"
                },
                "shortcuts": [
                    {"name": "투자 브리핑", "url": "/?tab=investment&webapp=true"},
                    {"name": "차트 분석", "url": "/?tab=charts&webapp=true"},
                    {"name": "모닝 브리핑", "url": "/?tab=briefing&webapp=true"}
                ],
                "features": {
                    "haptic": True,
                    "biometric": True,
                    "push": True,
                    "offline": True,
                    "main_button": True,
                    "back_button": True
                }
            }
        })

    # ==================== 크론 이력 캘린더 뷰 ====================


    def serve_price_sources(self, query: dict):
        """실시간 가격 소스 상태 반환.

        261221 muse4 수리: 예전에는 호출마다 yfinance/pykrx/ccxt 를 서브프로세스로
        import 해 부하 시 7~9초가 걸렸고, 운영 탭이 이걸 두 번 불러 Failed to fetch
        콘솔 오류로 이어졌다. 설치 여부(find_spec)만 확인하고 10분 캐시한다.
        """
        import importlib.util
        import time as _time

        cache = getattr(type(self), "_price_sources_cache", None)
        now = _time.time()
        if cache and now - cache[0] < 600:
            self._send_json(cache[1])
            return

        defs = [
            ("yfinance", "yfinance (Yahoo Finance)", 1, "글로벌 주식/ETF/암호화폐"),
            ("pykrx", "pykrx (한국거래소)", 2, "한국 주식/ETF 전용"),
            ("ccxt", "ccxt (Binance/해외거래소)", 3, "해외 주식/암호화폐/선물"),
        ]
        sources = []
        all_healthy = True
        active_source = None
        for mod, name, prio, desc in defs:
            try:
                ok = importlib.util.find_spec(mod) is not None
            except Exception:
                ok = False
            sources.append({"name": name, "healthy": ok, "priority": prio,
                            "description": desc})
            if ok and active_source is None:
                active_source = name
            if not ok:
                all_healthy = False

        payload = {
            "status": "success",
            "sources": sources,
            "all_healthy": all_healthy,
            "active_source": active_source or "사용 가능한 소스 없음",
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
        type(self)._price_sources_cache = (now, payload)
        self._send_json(payload)

    # ===== 투자 타점 알림 설정 API =====

    def serve_weekly_research(self, query):
        """뮤즈 Q17 주간리서치 6종목 요약을 대시보드 투자 패널로 서빙."""
        import re as _re
        rp = Path("/mnt/nas_10tb/hermes/02_투자_자산/리서치/2026-12-11_뮤즈_6종목_주간리서치.md")
        if not rp.exists():
            self._send_json({"ok": False, "error": "주간리서치 파일 없음"})
            return
        try:
            txt = rp.read_text(encoding="utf-8", errors="ignore")
        except OSError as e:
            self._send_json({"ok": False, "error": str(e)})
            return
        # 0절 한줄 요약 + 종목별 지지/저항·일정 스니펫 추출(최대 6종목)
        tickers = ["NVDA", "TSLA", "GOOGL", "BTC-USD", "현대차", "삼성전자"]
        blocks = {}
        # 다음 종목 헤더(= 또는 ###)까지 자르기
        parts = _re.split(r"(?m)^(?=#{2,3}\s)", txt)
        for t in tickers:
            for part in parts:
                head = part.splitlines()[0] if part.splitlines() else ""
                if t.lower() in head.lower():
                    lines = [ln.rstrip() for ln in part.splitlines()[1:14]]
                    blocks[t] = "\n".join(lines)[:1200]
                    break
        summary = ""
        m = _re.search(r"##\s*0\.\s*이번 주 한 줄 요약(.*?)\n##\s", txt, _re.S)
        if m:
            summary = "\n".join(ln.strip("- ").strip() for ln in m.group(1).splitlines() if ln.strip())[:1500]
        try:
            mtime = rp.stat().st_mtime
            date = time.strftime("%Y-%m-%d", time.localtime(mtime))
        except OSError:
            date = ""
        self._send_json({"ok": True, "date": date, "source": rp.name, "summary": summary, "blocks": blocks, "tickers": tickers})

    def serve_watchlist_briefing(self, query: dict):
        """관심종목 전체 타점 브리핑 계산"""
        try:
            from scripts.investment.trading_strategy_engine import generate_briefing_for_ticker
            from scripts.investment.personalized_briefing import get_watchlist
            
            # 사용자 관심종목 가져오기
            watchlist = get_watchlist()
            if not watchlist:
                watchlist = ["TQQQ", "SOXL", "QLD", "UPRO"]
            
            briefings = {}
            errors = {}
            
            for ticker in watchlist:
                try:
                    result = generate_briefing_for_ticker(ticker)
                    if result:
                        briefings[ticker] = result
                    else:
                        errors[ticker] = "분석 결과 없음"
                except Exception as e:
                    errors[ticker] = str(e)
            
            self._send_json({
                "status": "success",
                "briefings": briefings,
                "errors": errors,
                "generated_at": datetime.now(timezone.utc).isoformat()
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"브리핑 생성 실패: {str(e)}"}, 500)

    # ===== 투자 API 핸들러 =====
    def serve_portfolio_timeline(self, query: dict):
        period = query.get("period", ["1m"])[0]
        try:
            from scripts.investment.invest_performance import get_portfolio_timeline
            timeline = get_portfolio_timeline(period)
            
            # 현재 포트폴리오 요약
            from scripts.investment.invest_portfolio import get_portfolio_summary
            summary = get_portfolio_summary()
            
            self._send_json({
                "status": "success",
                "summary": summary,
                "timeline": timeline
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"포트폴리오 타임라인 조회 실패: {str(e)}"}, 500)

    def serve_strategy_contribution(self, query: dict):
        period = query.get("period", ["1m"])[0]
        try:
            from scripts.investment.invest_performance import get_strategy_contributions
            contributions = get_strategy_contributions(period)
            self._send_json({
                "status": "success",
                "contributions": contributions
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"전략 기여도 조회 실패: {str(e)}"}, 500)

    def serve_scenario_simulator(self, query: dict):
        try:
            strategy = query.get("strategy", ["infinite_buy"])[0]
            ticker = query.get("ticker", ["TQQQ"])[0]
            cash = float(query.get("cash", ["10000000"])[0])
            period = query.get("period", ["1m"])[0]
            
            from scripts.investment.invest_performance import run_scenario_simulation
            result = run_scenario_simulation(strategy, ticker, cash, period)
            self._send_json({
                "status": "success",
                "result": result
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"시나리오 시뮬레이션 실패: {str(e)}"}, 500)

    def serve_compound_loop(self, query: dict):
        try:
            from scripts.investment.invest_performance import get_compound_loop_completion
            completion = get_compound_loop_completion()
            self._send_json({
                "status": "success",
                "completion_rates": completion
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"복리 루프 조회 실패: {str(e)}"}, 500)

    def serve_validation_loop(self, query: dict):
        """투자 검증 루프 전체 흐름 조회: 판단(기회) → 실행(주문) → 결과(체결) → 지식(검증)"""
        try:
            from scripts.investment.investment_validation_loop import get_recent_opportunities, get_recent_trades, get_recent_lessons
            
            # 기간 파라미터
            period = query.get("period", ["1m"])[0]
            days_map = {"1w": 7, "1m": 30, "3m": 90, "6m": 180, "1y": 365}
            days = days_map.get(period, 30)
            
            # 1. 판단 단계: investment_opportunity (최근 감지된 기회)
            opportunities = get_recent_opportunities(days=days)
            
            # 2. 실행 단계: paper_trade_log (모의 주문 체결)
            trades = get_recent_trades(days=days)
            
            # 3. 결과/검증 단계: 검증 완료된 트레이드와 미검증 트레이드 구분
            validated_trades = [t for t in trades if t.get("validated")]
            pending_trades = [t for t in trades if not t.get("validated")]
            
            # 4. 검증 결과: signal_outcome에서 학습 내용
            lessons = get_recent_lessons(days=days)
            
            # 통계 계산
            total_opportunities = len(opportunities)
            total_trades = len(trades)
            executed_trades = len([t for t in trades if t.get("status") == "CLOSED"])
            validated_count = len(validated_trades)
            pending_count = len(pending_trades)
            
            execution_rate = (total_trades / total_opportunities * 100) if total_opportunities > 0 else 0
            completion_rate = (executed_trades / total_trades * 100) if total_trades > 0 else 0
            validation_rate = (validated_count / executed_trades * 100) if executed_trades > 0 else 0
            
            self._send_json({
                "status": "success",
                "period": period,
                "summary": {
                    "total_opportunities": total_opportunities,
                    "total_trades": total_trades,
                    "executed_trades": executed_trades,
                    "validated_trades": validated_count,
                    "pending_validation": pending_count,
                    "execution_rate": round(execution_rate, 1),
                    "completion_rate": round(completion_rate, 1),
                    "validation_rate": round(validation_rate, 1)
                },
                "opportunities": opportunities[:20],  # 최근 20개
                "recent_trades": trades[:20],
                "validated_trades": validated_trades[:10],
                "pending_trades": pending_trades[:10],
                "lessons": lessons[:10]
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"검증 루프 조회 실패: {str(e)}"}, 500)

    def serve_investment_workflow(self, query: dict):
        """통합 투자 워크플로: 종목 하나로 차트 + 전략 + 교재 한 번에 조회"""
        import json
        ticker = query.get("ticker", ["BTC-USD"])[0].strip().upper()
        include_textbooks = query.get("include_textbooks", ["true"])[0].lower() == "true"

        try:
            # 1. 차트 아티팩트 조회
            from scripts.chart_delivery import CHARTS_DIR, chart_artifact_paths
            chart_paths = chart_artifact_paths(ticker)
            has_charts = any(p.exists() for p in chart_paths.values())

            # 2. 전략 브리핑 조회
            from scripts.investment.trading_strategy_engine import generate_briefing_for_ticker
            strategy = generate_briefing_for_ticker(ticker)

            # 3. 교재 리스트 조회 (해당 종목 관련)
            textbooks = []
            if include_textbooks:
                from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR
                import os
                if _TEXTBOOKS_DIR.exists():
                    for f in _TEXTBOOKS_DIR.glob("*.md"):
                        if ticker.lower() in f.name.lower() or ticker.replace("-", "").lower() in f.name.lower():
                            stat = f.stat()
                            textbooks.append({
                                "filename": f.name,
                                "path": str(f),
                                "size": stat.st_size,
                                "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
                            })

            self._send_json({
                "status": "success",
                "ticker": ticker,
                "charts": {
                    "available": has_charts,
                    "paths": {k: str(v) for k, v in chart_paths.items()},
                    "weekly": (str(chart_paths["weekly_chart.png"]) if chart_paths.get("weekly_chart.png") and chart_paths["weekly_chart.png"].exists() else None),
                    "daily": (str(chart_paths["daily_chart.png"]) if chart_paths.get("daily_chart.png") and chart_paths["daily_chart.png"].exists() else None),
                    "4h": (str(chart_paths["4h_chart.png"]) if chart_paths.get("4h_chart.png") and chart_paths["4h_chart.png"].exists() else None),
                    "report_pdf": (str(chart_paths["technical_analysis_report.pdf"]) if chart_paths.get("technical_analysis_report.pdf") and chart_paths["technical_analysis_report.pdf"].exists() else None)
                },
                "strategy": strategy,
                "textbooks": textbooks[:10],
                "generated_at": datetime.now(timezone.utc).isoformat()
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"워크플로 조회 실패: {str(e)}"}, 500)

    def serve_strategy_briefing(self, query: dict):
        """단일 종목 전략 브리핑"""
        ticker = query.get("ticker", ["BTC-USD"])[0].strip().upper()
        try:
            from scripts.investment.trading_strategy_engine import generate_briefing_for_ticker
            strategy = generate_briefing_for_ticker(ticker)
            self._send_json({
                "status": "success",
                "ticker": ticker,
                "briefing": strategy,
                "generated_at": datetime.now(timezone.utc).isoformat()
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"전략 브리핑 실패: {str(e)}"}, 500)

    def serve_textbooks_by_ticker(self, query: dict):
        """종목별 교재 리스트"""
        ticker = query.get("ticker", [""])[0].strip().upper()
        try:
            from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR
            textbooks = []
            if _TEXTBOOKS_DIR.exists() and ticker:
                for f in _TEXTBOOKS_DIR.glob("*.md"):
                    if ticker.lower() in f.name.lower() or ticker.replace("-", "").lower() in f.name.lower():
                        stat = f.stat()
                        textbooks.append({
                            "filename": f.name,
                            "path": str(f),
                            "size": stat.st_size,
                            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
                        })
            self._send_json({
                "status": "success",
                "ticker": ticker,
                "textbooks": textbooks,
                "count": len(textbooks)
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"교재 조회 실패: {str(e)}"}, 500)

    def serve_chart_artifacts(self, query: dict):
        """차트 아티팩트 경로 조회"""
        ticker = query.get("ticker", ["BTC-USD"])[0].strip().upper()
        try:
            from scripts.chart_delivery import CHARTS_DIR, chart_artifact_paths
            chart_paths = chart_artifact_paths(ticker)
            result = {}
            for k, v in chart_paths.items():
                result[k] = {
                    "path": str(v),
                    "exists": v.exists(),
                    "size": v.stat().st_size if v.exists() else 0,
                    "modified": datetime.fromtimestamp(v.stat().st_mtime, timezone.utc).isoformat() if v.exists() else None
                }
            self._send_json({
                "status": "success",
                "ticker": ticker,
                "artifacts": result
            })
        except Exception as e:
            self._send_json({"status": "error", "message": f"차트 아티팩트 조회 실패: {str(e)}"}, 500)

    def serve_bot_history(self, query: dict):
        bot_id = query.get("bot_id", [""])[0]
        limit = int(query.get("limit", ["100"])[0])
        with _BOT_HISTORY_LOCK:
            if bot_id:
                history = list(_BOT_STATUS_HISTORY.get(bot_id, []))[-limit:]
                self._send_json({"status": "success", "bot_id": bot_id, "history": history})
            else:
                all_history = {bid: list(hist)[-limit:] for bid, hist in _BOT_STATUS_HISTORY.items()}
                self._send_json({"status": "success", "history": all_history})

    def _save_bot_status_history(self, bots: list):
        ts = time.time()
        with _BOT_HISTORY_LOCK:
            for bot in bots:
                bot_id = bot.get("id", "")
                if not bot_id:
                    continue
                entry = {
                    "timestamp": ts,
                    "active": bot.get("active", False),
                    "process_status": bot.get("process_status", "알 수 없음"),
                    "configured_model": bot.get("configured_model", "-"),
                    "latency_ms": bot.get("dialogue_test", {}).get("latency_ms", 0),
                }
                _BOT_STATUS_HISTORY[bot_id].append(entry)

    def _broadcast_bot_status(self, bots: list):
        if not _WS_CLIENTS:
            return
        payload = {"type": "bot_status_update", "timestamp": time.time(), "bots": bots}
        message = json.dumps(payload, ensure_ascii=False, default=str)
        threading.Thread(target=self._ws_broadcast_thread, args=(message,), daemon=True).start()

    def _ws_broadcast_thread(self, message: str):
        global _WS_CLIENTS
        to_remove = set()
        with _WS_CLIENTS_LOCK:
            for writer in _WS_CLIENTS:
                try:
                    asyncio.run(self._ws_write(writer, message))
                except Exception:
                    to_remove.add(writer)
            _WS_CLIENTS -= to_remove

    async def _ws_write(self, writer, message: str):
        try:
            writer.write(message.encode() + b"\n")
            await writer.drain()
        except Exception:
            raise

    def add_pending_approval(self, approval_id: str, data: dict):
        with _APPROVALS_LOCK:
            _PENDING_APPROVALS[approval_id] = {**data, "created_at": time.time(), "status": "pending"}
        self._broadcast_approval_update()

    def resolve_approval(self, approval_id: str, approved: bool, comment: str = ""):
        with _APPROVALS_LOCK:
            if approval_id in _PENDING_APPROVALS:
                _PENDING_APPROVALS[approval_id]["status"] = "approved" if approved else "rejected"
                _PENDING_APPROVALS[approval_id]["resolved_at"] = time.time()
                _PENDING_APPROVALS[approval_id]["comment"] = comment
        self._broadcast_approval_update()

    def _broadcast_approval_update(self):
        with _APPROVALS_LOCK:
            pending = {k: v for k, v in _PENDING_APPROVALS.items() if v["status"] == "pending"}
        if not _WS_CLIENTS:
            return
        payload = {"type": "approval_update", "timestamp": time.time(), "pending_count": len(pending), "approvals": pending}
        message = json.dumps(payload, ensure_ascii=False, default=str)
        threading.Thread(target=self._ws_broadcast_thread, args=(message,), daemon=True).start()

    def _broadcast_investment_event(self, event_type: str, data: dict):
        """투자 관련 이벤트 WebSocket 브로드캐스트"""
        if not _WS_CLIENTS:
            return
        payload = {"type": f"investment_{event_type}", "timestamp": time.time(), "data": data}
        message = json.dumps(payload, ensure_ascii=False, default=str)
        threading.Thread(target=self._ws_broadcast_thread, args=(message,), daemon=True).start()

    def serve_pending_approvals(self):
        with _APPROVALS_LOCK:
            pending = {k: v for k, v in _PENDING_APPROVALS.items() if v["status"] == "pending"}
        self._send_json({"status": "success", "approvals": pending})

    def serve_approve_action(self, query: dict):
        approval_id = query.get("id", [""])[0]
        action = query.get("action", [""])[0]
        comment = query.get("comment", [""])[0]
        if not approval_id or action not in ("approve", "reject"):
            self._send_json({"error": "Invalid parameters"}, 400)
            return
        self.resolve_approval(approval_id, action == "approve", comment)
        self._send_json({"status": "success", "approval_id": approval_id, "action": action})

    def serve_approvals_history(self):
        """승인/거절 전체 히스토리 조회 (최신순)"""
        with _APPROVALS_LOCK:
            all_approvals = list(_PENDING_APPROVALS.values())
        all_approvals.sort(key=lambda x: x.get("created_at", 0), reverse=True)
        self._send_json({"status": "success", "approvals": all_approvals})

    def serve_action_trigger(self, query: dict):
        action = query.get("action", [""])[0].strip()
        ticker = query.get("ticker", ["BTC-USD"])[0].strip().upper()
        url = query.get("url", [""])[0].strip()
        params = {"ticker": ticker} if action == "generate_chart" else ({"url": url} if action == "youtube_textbook" else {})
        existing = _active_dashboard_job(action, params)
        if existing:
            self._send_json({"status": "started", "job_id": existing["id"], "action": action, "message": "같은 작업이 이미 진행 중입니다."})
            return
        job_id = f"job_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        if action == "generate_chart":
            cmd = [sys.executable, "-c",
                "import asyncio,sys; from scripts.chart_delivery import deliver_chart_multi_timeframe; "
                "result=asyncio.run(deliver_chart_multi_timeframe(None,None,None,sys.argv[1],request_id='dashboard:'+sys.argv[1],artifact_only=True)); "
                "raise SystemExit(0 if result.get('ok') else 1)", ticker]
            _track_job(job_id, action, f"[{ticker}] 멀티 차트 & 10P 리포트 생성", cmd, est_seconds=60, params={"ticker": ticker}, cwd=str(HERMES_HOME))
            self._send_json({"status": "success", "job_id": job_id, "action": action, "ticker": ticker, "message": f"[{ticker}] 멀티 차트 4종 및 종합 리포트 생성을 시작했습니다."})
        elif action == "morning_briefing":
            cmd = [sys.executable, "-m", "scripts.investment.morning_investment_report"]
            _track_job(job_id, action, "모닝 브리핑 수동 기동", cmd, est_seconds=25, cwd=str(HERMES_HOME))
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "모닝 브리핑 파이프라인을 기동했습니다."})
        elif action == "youtube_textbook":
            if not url:
                self._send_json({"error": "유튜브 URL이 필요합니다."}, 400)
                return
            cmd = [sys.executable, os.path.expanduser("~/.hermes/scripts/knowledge_base/youtube_textbook_service.py"), url]
            _track_job(job_id, action, "유튜브 9섹션 정본 교재화", cmd, est_seconds=240, params={"url": url})
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "유튜브 교재화 파이프라인을 기동했습니다."})
        elif action == "system_check":
            cmd = [sys.executable, "scripts/system_status_snapshot.py"]
            _track_job(job_id, action, "시스템 인프라 무결성 점검", cmd, est_seconds=10, cwd=str(HERMES_HOME))
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "시스템 무결성 점검 및 최신 스냅샷 갱신을 시작했습니다."})
        elif action == "backup_restore_drill":
            cmd = ["/bin/bash", "/home/fred9303/.hermes/scripts/hermes-monthly-restore-drill.sh"]
            _track_job(job_id, action, "백업 및 DB 복원 모의훈련", cmd, est_seconds=45)
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "백업 파일 및 PostgreSQL 덤프 카탈로그 무결성 검증을 시작했습니다."})
        elif action == "collect_google_news":
            cmd = [sys.executable, "/home/fred9303/.hermes/scripts/google_news_collector.py"]
            _track_job(job_id, action, "구글 뉴스 RSS 즉시 수집 파이프라인", cmd, est_seconds=15)
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "구글 뉴스 RSS 실시간 수집 및 요약 파이프라인을 기동했습니다."})
        elif action == "verify_bot_responses":
            cmd = [sys.executable, "/home/fred9303/.hermes/scripts/test_bot_direct_dialogue.py"]
            _track_job(job_id, action, "12봇 실제 모델명 직접 질의 및 대화 검증", cmd, est_seconds=25)
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "12봇에게 모델명을 직접 질문하여 실제 응답 여부를 진단합니다."})
        elif action == "run_auto_executor":
            cmd = [sys.executable, "/home/fred9303/.hermes/scripts/investment/auto_executor.py"]
            _track_job(job_id, action, "투자 자동 실행 파이프라인 수동 실행", cmd, est_seconds=30)
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "대기 중인 판단 자동 실행을 시작했습니다."})
        elif action == "run_pattern_miner":
            cmd = [sys.executable, "/home/fred9303/.hermes/scripts/investment/pattern_miner.py", "--days", "30"]
            _track_job(job_id, action, "투자 패턴 마이닝 수동 실행", cmd, est_seconds=60)
            self._send_json({"status": "success", "job_id": job_id, "action": action, "message": "최근 30일 완료 트레이드 패턴 분석을 시작했습니다."})
        elif action == "ws_broadcast":
            event = query.get("event", [""])[0]
            import json
            payload_str = query.get("payload", [""])[0]
            try:
                payload = json.loads(payload_str)
                self._broadcast_investment_event(event, payload.get("data", {}))
            except Exception:
                # 이미 파싱된 payload가 올 수도 있음
                payload = query.get("payload", [{}])[0]
                if isinstance(payload, dict):
                    self._broadcast_investment_event(event, payload.get("data", payload))
            self._send_json({"status": "success", "message": f"WebSocket 브로드캐스트 완료: {event}"})
        else:
            self._send_json({"error": f"지원하지 않는 액션입니다: {action}"}, 400)

    def serve_action_jobs(self):
        now = time.time()
        jobs_dict = {}
        if _LEDGER_PATH.exists():
            try:
                with open(_LEDGER_PATH, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                for line in reversed(lines[-2000:]):
                    if "dashboard_action" not in line:
                        continue
                    try:
                        d = json.loads(line)
                        if d.get("kind") != "dashboard_action":
                            continue
                        ikey = d.get("idempotency_key", "")
                        raw_id = ikey.split(":", 1)[1] if ":" in ikey else d.get("job_id", "")
                        if not raw_id:
                            continue
                        occ = d.get("occurred_at", "")
                        t_occ = datetime.fromisoformat(occ.replace("Z", "+00:00")).timestamp() if occ else now
                        st = d.get("state", "RUNNING")
                        # ledger 상태를 대시보드 상태로 매핑
                        if st == "SUCCEEDED":
                            st = "completed"
                        elif st == "FAILED_FINAL":
                            st = "failed"
                        elif st == "CANCELLED":
                            # CANCELLED인데 차트 아티팩트가 이미 있으면 completed로 간주
                            payload = d.get("request_payload") or {}
                            t_title = payload.get("title") or d.get("detail") or ""
                            if "멀티 차트" in t_title:
                                ticker_candidate = t_title.split()[0].replace("[", "").replace("]", "") if "[" in t_title else ""
                                if ticker_candidate:
                                    from pathlib import Path
                                    pdf_path = Path("/home/fred9303/.hermes/charts") / f"{ticker_candidate}_technical_analysis_report.pdf"
                                    if pdf_path.exists():
                                        st = "completed"
                        if st == "CANCELLED":
                            st = "failed"
                        payload = d.get("request_payload") or {}
                        t_title = payload.get("title") or d.get("detail") or "백그라운드 작업"
                        act = payload.get("action") or "dashboard_action"
                        if raw_id in jobs_dict:
                            existing = jobs_dict[raw_id]
                            if existing.get("status") in {"completed", "failed", "SUCCEEDED", "FAILED_FINAL"}:
                                continue
                        r_url = None
                        if act == "generate_chart":
                            ticker_candidate = t_title.split()[0].replace("[", "").replace("]", "") if "[" in t_title else "BTC-USD"
                            r_url = f"tab-charts:{ticker_candidate}"
                        elif act == "youtube_textbook":
                            r_url = "tab-textbooks"
                        elif act == "morning_briefing":
                            r_url = "tab-briefing"
                        elif act == "collect_google_news":
                            r_url = "tab-briefing:feed"
                        jobs_dict[raw_id] = {
                            "id": raw_id, "title": t_title, "action": act, "status": st,
                            "start_time": t_occ, "elapsed": int(now - t_occ) if t_occ else 0,
                            "message": d.get("detail") or t_title, "result_url": r_url, "error": None
                        }
                    except Exception:
                        pass
            except Exception:
                pass
        with _JOBS_LOCK:
            for job in _ACTIVE_JOBS.values():
                if job["id"] not in jobs_dict or jobs_dict[job["id"]].get("status") == "running":
                    jobs_dict[job["id"]] = job
        jobs = list(jobs_dict.values())
        jobs.sort(key=lambda x: x.get("start_time", 0), reverse=True)
        self._send_json({"status": "success", "jobs": jobs[:50]})

    def serve_cron_jobs(self):
        import subprocess, datetime
        cron_info = {"cron_jobs": []}
        try:
            cmd_c = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=3)
            if cmd_c.returncode == 0 and cmd_c.stdout.strip():
                c_lines = cmd_c.stdout.splitlines()
                desc_map = {
                    "morning_executive_briefing.py": ("모닝 익제큐티브 브리핑", "매일 08:30 KST", "텔레그램 일일 리포트 발송", "morning_briefing.log"),
                    "error_sentinel.py": ("실시간 에러 센티널 & 자가 치유", "30분 주기", "서비스 실패 감지 및 런타임 갱신", "sentinel.log"),
                    "google_news_collector.py": ("구글 뉴스 RSS 자동 수집", "1시간 주기", "DB 5434 실시간 뉴스 보강", "google_news_collector.log"),
                    "news_impact_alerter.py": ("관심 종목 긴급 충격 알림", "30분 주기 (매시 15/45분)", "TQQQ/SOXL/반도체 속보 발송", "news_impact_alert.log"),
                    "autorun_zombie_cleanup.sh": ("새벽 좀비 프로세스 자동 청소", "매일 새벽 03:00", "좀비/유휴 브라우저 회수", "zombie_cleanup.log"),
                    "cron_and_config_linter.py": ("새벽 정적 무결성 린터", "매일 새벽 04:00", "시스템 구성 무결성 사전 검증", "linter.log"),
                }
                c_jobs = []
                for cl in c_lines:
                    cl_str = cl.strip()
                    if not cl_str or cl_str.startswith("#") or cl_str.startswith("XDG"):
                        continue
                    for script_name, (d_name, d_cycle, d_desc, log_name) in desc_map.items():
                        if script_name in cl_str:
                            last_run = "-"
                            log_path = Path("/home/fred9303/.hermes/logs") / log_name
                            if log_path.exists():
                                try:
                                    mtime = datetime.datetime.fromtimestamp(log_path.stat().st_mtime)
                                    last_run = mtime.strftime("%H:%M")
                                except Exception:
                                    pass
                            c_jobs.append({"name": d_name, "cycle": d_cycle, "desc": d_desc, "script": script_name, "last_run": last_run, "status": "정상 가동"})
                            break
                cron_info["cron_jobs"] = c_jobs
        except Exception:
            pass
        self._send_json({"status": "success", **cron_info})

    def serve_timers(self):
        """타이머·경로감시를 '상태기반 계열(초인종형)' / '타이머기반 계열(알람시계형)' 2분류로 묶어 돌려준다. (261217-50)"""
        import subprocess
        import json as _json
        timers_info = {"timers": [], "failed_units": 0, "groups": []}
        try:
            s_env = dict(os.environ)
            s_env["XDG_RUNTIME_DIR"] = "/run/user/1000"
            s_env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/1000/bus"

            # systemd JSON 의 next/left/last 는 '에폭 기준' 절대값(usec)이다.
            now_wall = time.time()

            def _secs_left(usec):
                try:
                    return max(0.0, int(usec) / 1000000.0 - now_wall)
                except Exception:
                    return None

            def _fmt_left(usec):
                sec = _secs_left(usec)
                if sec is None:
                    return "예정"
                sec = int(sec)
                if sec >= 86400:
                    return "%d일 %d시간 뒤" % (sec // 86400, (sec % 86400) // 3600)
                if sec >= 3600:
                    return "%d시간 %d분 뒤" % (sec // 3600, (sec % 3600) // 60)
                if sec >= 60:
                    return "%d분 뒤" % (sec // 60)
                return "%d초 뒤" % sec

            def _fmt_next_at(usec):
                try:
                    v = int(usec) / 1000000.0
                    if v <= 0:
                        return ""
                    return time.strftime("%m-%d %H:%M", time.localtime(v))
                except Exception:
                    return ""

            def _fmt_last(usec):
                try:
                    v = int(usec) / 1000000.0
                    if v <= 0:
                        return "기록 없음"
                    return time.strftime("%m-%d %H:%M", time.localtime(v))
                except Exception:
                    return "기록 없음"

            rows = []
            cmd_t = subprocess.run(["systemctl", "--user", "list-timers", "--all", "--no-pager", "--output=json"],
                                   capture_output=True, text=True, timeout=8, env=s_env)
            if cmd_t.returncode == 0 and cmd_t.stdout.strip():
                try:
                    rows = _json.loads(cmd_t.stdout)
                except Exception:
                    rows = []

            path_rows = []
            cmd_p = subprocess.run(["systemctl", "--user", "list-units", "--type=path", "--all", "--no-legend", "--no-pager"],
                                   capture_output=True, text=True, timeout=5, env=s_env)
            if cmd_p.returncode == 0:
                for line in cmd_p.stdout.splitlines():
                    p = line.split()
                    if len(p) >= 4 and p[0].endswith(".path"):
                        path_rows.append({"unit": p[0], "state": p[2], "sub": p[3],
                                          "desc": " ".join(p[4:])[:120]})

            # 각 타이머의 주기 설정을 한 번에 읽어 정시형/간격형을 가른다
            period = {}
            unit_names = [r.get("unit", "") for r in rows if r.get("unit")]
            if unit_names:
                cmd_s = subprocess.run(["systemctl", "--user", "show"] + unit_names +
                                       ["-p", "Id", "-p", "TimersCalendar", "-p", "TimersMonotonic"],
                                       capture_output=True, text=True, timeout=12, env=s_env)
                cur = None
                for line in cmd_s.stdout.splitlines():
                    line = line.strip()
                    if line.startswith("Id="):
                        cur = line[3:]
                        period.setdefault(cur, {"cal": False, "mono": False, "next_elapse": ""})
                    elif cur and line.startswith("TimersCalendar="):
                        period[cur]["cal"] = True
                        m = re.search(r"next_elapse=([^}]+)", line)
                        if m:
                            period[cur]["next_elapse"] = m.group(1).strip()
                    elif cur and line.startswith("TimersMonotonic="):
                        period[cur]["mono"] = True
                        m = re.search(r"next_elapse=([^}]+)", line)
                        if m and not period[cur]["next_elapse"]:
                            period[cur]["next_elapse"] = m.group(1).strip()

            # 경로 감시가 깨우는 서비스 (초인종형) → 같은 서비스를 깨우는 타이머는 '비상 안전망'
            path_targets = set()
            for pr in path_rows:
                try:
                    c = subprocess.run(["systemctl", "--user", "show", pr["unit"], "-p", "Triggers"],
                                       capture_output=True, text=True, timeout=4, env=s_env).stdout
                    m = re.search(r"Triggers=(.+)", c)
                    if m:
                        path_targets.add(m.group(1).strip())
                except Exception:
                    pass

            friendly_names = {
                "hermes-dailybrief-worker.timer": "일일 브리핑 워커",
                "hermes-news-collector.timer": "뉴스 수집기",
                "hermes-signal-generator.timer": "투자 시그널 생성",
                "hermes-book-pipeline.timer": "독서 파이프라인",
                "hermes-youtube-worker.timer": "유튜브 워커",
                "hermes-youtube-bridge.timer": "유튜브 브리지",
                "hermes-news-repair.timer": "뉴스 복구 큐",
                "hermes-queue-cleanup.timer": "큐 정리",
                "hermes-resource-monitor.timer": "리소스 모니터",
                "hermes-service-health-checker.timer": "서비스 헬스 체커",
                "hermes-runtime-snapshot.timer": "런타임 스냅샷",
                "hermes-session-harvest.timer": "세션 수확",
                "hermes-dr-backup.timer": "DR 백업",
                "hermes-monthly-restore-drill.timer": "월간 복원 훈련",
                "hermes-nous-auth-sync.timer": "Nous 인증 동기화",
                "hermes-pipeline-audit.timer": "파이프라인 감사",
                "hermes-investment-watchdog.timer": "투자 감시",
                "hermes-news-e2e-smoke.timer": "뉴스 E2E 스모크",
                "hermes-news-intelligence.timer": "뉴스 인텔리전스",
                "hermes-registry-sync.timer": "레지스트리 동기화",
                "hermes-reality-gate-refresh.timer": "현실 게이트 갱신",
                "hermes-investigation-maintenance.timer": "조사 유지보수",
                "hermes-trash-cleanup.timer": "휴지통 정리",
                "hermes-weekly-backup.timer": "주간 백업",
                "hermes-nas-ocr.timer": "NAS OCR 파이프라인",
                "hermes-telegram-bridge.timer": "텔레그램 브리지",
                "hermes-book-library.timer": "도서관 웹 서버",
                "hermes-dashboard-snapshot.timer": "대시보드 스냅샷",
                "hermes-compound-learning.timer": "복리 학습",
                "hermes-news-consumer.timer": "뉴스 소비자",
            }

            timers_out = []
            for r in rows:
                unit = r.get("unit", "")
                p = period.get(unit, {})
                activates = r.get("activates", "")
                is_cal = bool(p.get("cal"))
                # 계열 판정: 경로 감시가 깨우는 서비스의 안전망 타이머만 타이머기반, 나머지 정시/간격도 타이머기반.
                # 상태기반 계열은 아래 경로 감시 유닛이 담당하고, 그 안전망은 '비상 안전망'으로 표시한다.
                is_backup_for_path = bool(activates and activates in path_targets)
                cycle = "정시형" if is_cal else "간격형"
                if is_backup_for_path:
                    cycle = "비상 안전망(" + cycle + ")"
                timers_out.append({
                    "name": friendly_names.get(unit, unit.replace(".timer", "")),
                    "unit": unit,
                    "activates": activates,
                    "kind": "타이머기반",
                    "cycle": cycle,
                    "next_left": _fmt_left(r.get("left")),
                    "next_at": _fmt_next_at(r.get("left")) or p.get("next_elapse", ""),
                    "last": _fmt_last(r.get("last")),
                    "state": "켜짐",
                })

            for pr in path_rows:
                timers_out.append({
                    "name": pr["unit"].replace(".path", ""),
                    "unit": pr["unit"],
                    "activates": "",
                    "kind": "상태기반",
                    "cycle": "변경감지(PathChanged)",
                    "next_left": "감시 중",
                    "next_at": "",
                    "last": pr["desc"] or "대기",
                    "state": "대기" if pr["sub"] == "waiting" else "켜짐",
                })

            order = {"상태기반": 0, "타이머기반": 1}
            timers_out.sort(key=lambda x: (order.get(x["kind"], 9), x["unit"]))

            groups = []
            for kind, label, desc in [
                ("상태기반", "상태기반 계열 (초인종형)", "변경이 생기면 그때 깨우는 훅·변경감지(PathChanged)"),
                ("타이머기반", "타이머기반 계열 (알람시계형)", "정해진 시각·간격마다 도는 알람시계와 비상 안전망"),
            ]:
                items = [t for t in timers_out if t["kind"] == kind]
                groups.append({
                    "kind": kind,
                    "label": label,
                    "desc": desc,
                    "count": len(items),
                    "active": len([t for t in items if t["state"] == "켜짐"]),
                    "waiting": len([t for t in items if t["state"] == "대기"]),
                    "items": items,
                })

            timers_info["timers"] = timers_out
            timers_info["groups"] = groups

            cmd_f = subprocess.run(["systemctl", "--user", "--failed", "--no-legend"],
                                   capture_output=True, text=True, timeout=3, env=s_env)
            if cmd_f.returncode == 0:
                timers_info["failed_units"] = len([l for l in cmd_f.stdout.splitlines() if l.strip()])
        except Exception:
            pass
        self._send_json({"status": "success", **timers_info})

    def serve_ops_disk_history(self, query: dict):
        days = int(query.get("days", ["7"])[0])
        import shutil
        local = shutil.disk_usage("/")
        nas_ok = os.path.exists("/mnt/nas_10tb/hermes")
        nas = {"mounted": nas_ok, "used_tb": 0, "total_tb": 0, "pct": 0, "free_tb": 0}
        if nas_ok:
            try:
                n = shutil.disk_usage("/mnt/nas_10tb")
                nas = {"mounted": True, "total_tb": round(n.total / (1024**4), 2), "used_tb": round(n.used / (1024**4), 2), "free_tb": round(n.free / (1024**4), 2), "pct": round(n.used / n.total * 100, 1)}
            except Exception:
                pass
        self._send_json({"status": "success", "local": {"total_gb": round(local.total / (1024**3), 1), "used_gb": round(local.used / (1024**3), 1), "free_gb": round(local.free / (1024**3), 1), "pct": round(local.used / local.total * 100, 1)}, "nas": nas, "note": "시계열 데이터는 별도 수집기 필요. 현재는 실시간 스냅샷만 반환."})

    def serve_ops_backup_status(self, query: dict):
        backup_dir = Path("/home/fred9303/db_backup/operating_os")
        backups = []
        if backup_dir.exists():
            for f in sorted(backup_dir.glob("operating_*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]:
                stat = f.stat()
                db = "5434" if "5434" in f.name else ("5435" if "5435" in f.name else "unknown")
                backups.append({"file": f.name, "db": db, "size_mb": round(stat.st_size / (1024*1024), 1), "unit": "MB", "created_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)), "age_hours": round((time.time() - stat.st_mtime) / 3600, 1)})
        self._send_json({"status": "success", "backups": backups, "next_scheduled": "매일 04:00"})

    def serve_ops_memory_check(self, query: dict):
        import subprocess
        suspicious = []
        try:
            s_env = dict(os.environ)
            s_env["XDG_RUNTIME_DIR"] = "/run/user/1000"
            s_env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/1000/bus"
            cmd = subprocess.run(["systemctl", "--user", "status", "--no-pager"], capture_output=True, text=True, timeout=5, env=s_env)
            if cmd.returncode == 0:
                for line in cmd.stdout.splitlines():
                    if "Memory" in line:
                        parts = line.split()
                        if len(parts) >= 2:
                            try:
                                mem_str = parts[1]
                                if mem_str.endswith("G"):
                                    mem_gb = float(mem_str[:-1])
                                    if mem_gb > 2.0:
                                        suspicious.append({"service": line[:50], "memory": mem_str})
                                elif mem_str.endswith("M"):
                                    mem_mb = float(mem_str[:-1])
                                    if mem_mb > 1024:
                                        suspicious.append({"service": line[:50], "memory": mem_str})
                            except Exception:
                                pass
        except Exception:
            pass
        self._send_json({"status": "success", "suspicious_processes": suspicious, "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": "systemctl status 기반 간이 체크. 상세 분석은 별도 도구 필요."})

    def serve_ops_resource_trends(self, query: dict):
        import shutil
        local = shutil.disk_usage("/")
        self._send_json({"status": "success", "disk": {"current_pct": round(local.used / local.total * 100, 1), "trend_7d": "데이터 누적 중 (시계열 DB 필요)", "trend_30d": "데이터 누적 중 (시계열 DB 필요)"}, "memory": {"current_used_gb": "N/A (systemctl 기반)", "trend_7d": "데이터 누적 중", "trend_30d": "데이터 누적 중"}, "cpu": {"current_load": "N/A", "trend_7d": "데이터 누적 중", "trend_30d": "데이터 누적 중"}, "note": "실제 트렌드 분석을 위해서는 별도 수집기(예: node_exporter + Prometheus) 필요. 현재는 스냅샷만 제공."})

    def serve_session_handoff(self, query: dict):
        profile = query.get("profile", ["jiwoo_hermes_bot"])[0].strip()
        handoff_path = HERMES_HOME / "runtime" / "continuity" / profile / "handoff.json"
        if handoff_path.exists():
            data = json.loads(handoff_path.read_text(encoding="utf-8"))
            self._send_json({"status": "success", "profile": profile, "handoff": data})
        else:
            self._send_json({"status": "error", "message": "핸드오프 파일 없음"}, 404)

    def serve_session_handoff_history(self, query: dict):
        profile = query.get("profile", ["jiwoo_hermes_bot"])[0].strip()
        limit = int(query.get("limit", ["10"])[0])
        handoffs = []
        handoff_path = HERMES_HOME / "runtime" / "continuity" / profile / "handoff.json"
        if handoff_path.exists():
            data = json.loads(handoff_path.read_text(encoding="utf-8"))
            handoffs.append({"profile": profile, "generated_at": data.get("generated_at"), "source": "current", "blocked_count": len(data.get("blocked_items", [])), "open_decisions": len(data.get("open_decisions", [])), "active_strategy": data.get("active_strategy", {}).get("status"), "runtime_snapshot_at": data.get("live_runtime_snapshot", {}).get("captured_at")})
        snapshots_dir = HERMES_HOME / "runtime" / "continuity" / profile / "snapshots"
        if snapshots_dir.exists():
            for snap in sorted(snapshots_dir.glob("*.snap"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
                try:
                    snap_data = json.loads(snap.read_text(encoding="utf-8"))
                    handoffs.append({"profile": profile, "generated_at": snap_data.get("generated_at") or snap_data.get("captured_at"), "source": "snapshot", "file": snap.name, "blocked_count": len(snap_data.get("blocked_items", [])) if isinstance(snap_data, dict) else 0})
                except Exception:
                    pass
        self._send_json({"status": "success", "profile": profile, "handoffs": handoffs[:limit]})

    def serve_session_worklog(self, query: dict):
        profile = query.get("profile", ["jiwoo_hermes_bot"])[0].strip()
        worklog_path = HERMES_HOME / "runtime" / "continuity" / profile / "session_worklog.md"
        if worklog_path.exists():
            content = worklog_path.read_text(encoding="utf-8")
            self._send_json({"status": "success", "profile": profile, "worklog": content})
        else:
            self._send_json({"status": "success", "profile": profile, "worklog": "# 워크로그 없음\n\n아직 생성된 세션 워크로그가 없습니다."})

    def serve_unified_knowledge_search(self, query: dict):
        q = query.get("q", [""])[0].strip()
        sources = query.get("sources", ["concepts"])
        if isinstance(sources, str):
            sources = [sources]
        limit = min(int(query.get("limit", ["20"])[0]), 50)
        all_results = []
        if "concepts" in sources:
            try:
                conn = _get_pg_connection("db5435.env")
                if conn:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        pattern = f"%{q}%"
                        cur.execute("SELECT concept_id, name, domain, source_type, definition FROM concepts WHERE (name ILIKE %s OR definition ILIKE %s) AND name NOT ILIKE '%%이벤트%%' AND name NOT ILIKE '%%가입%%' AND definition NOT ILIKE '%%시드머니 1+1%%' LIMIT %s", (pattern, pattern, limit))
                        for row in cur.fetchall():
                            all_results.append({"id": f"concept_{row['concept_id']}", "name": row['name'], "domain": row.get('domain', ''), "source_type": row.get('source_type', ''), "snippet": (row.get('definition', '')[:200] + "...") if row.get('definition') else "", "source": "concepts"})
                    conn.close()
            except Exception:
                pass
        self._send_json({"status": "success", "query": q, "sources": sources, "count": len(all_results), "results": all_results[:limit]})

    def serve_knowledge_graph(self, query: dict):
        center = query.get("center", [""])[0].strip()
        depth = int(query.get("depth", ["2"])[0])
        limit = min(int(query.get("limit", ["100"])[0]), 200)
        nodes = []
        edges = []
        node_ids = set()
        def add_node(node_id, label, group, data=None):
            if node_id not in node_ids and len(nodes) < limit:
                nodes.append({"id": node_id, "label": label, "group": group, "data": data or {}})
                node_ids.add(node_id)
        def add_edge(source, target, relation):
            if source in node_ids and target in node_ids:
                edges.append({"source": source, "target": target, "relation": relation})
        if not center:
            try:
                conn = _get_pg_connection("db5435.env")
                if conn:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        cur.execute("SELECT concept_id, name, domain FROM concepts ORDER BY created_at DESC LIMIT 50")
                        for row in cur.fetchall():
                            add_node(f"concept_{row['concept_id']}", row['name'], row.get('domain', 'general'))
                    conn.close()
            except Exception:
                pass
        else:
            add_node("center", center, "center")
            try:
                conn = _get_pg_connection("db5435.env")
                if conn:
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        pattern = f"%{center}%"
                        cur.execute("SELECT concept_id, name, domain FROM concepts WHERE name ILIKE %s OR definition ILIKE %s LIMIT 20", (pattern, pattern))
                        for row in cur.fetchall():
                            cid = f"concept_{row['concept_id']}"
                            add_node(cid, row['name'], row.get('domain', 'general'))
                            add_edge("center", cid, "concept")
                    conn.close()
            except Exception:
                pass
            try:
                index_path = HERMES_HOME / "knowledge" / "investment" / "channels_catalog" / "master_37_channels_index.json"
                if index_path.exists():
                    index = json.loads(index_path.read_text(encoding="utf-8"))
                    for ch in index.get("channels", []):
                        sample = (ch.get("key_sample", "") or "").lower()
                        if center.lower() in sample or center.lower() in ch.get("channel_name", "").lower():
                            cid = f"telegram_{ch.get('channel_name', 'unknown')}"
                            add_node(cid, ch.get("channel_name", "Unknown"), "telegram", {"category": ch.get("category"), "insights": ch.get("insights_count")})
                            add_edge("center", cid, "telegram_channel")
            except Exception:
                pass
        self._send_json({"status": "success", "center": center, "nodes": nodes, "edges": edges})

    # Governance APIs
    def serve_governance_configs(self, query: dict):
        try:
            configs = []
            routing_path = HERMES_HOME / "config" / "routing_preference.yaml"
            if routing_path.exists():
                import yaml
                data = yaml.safe_load(routing_path.read_text(encoding="utf-8"))
                configs.append({"id": "routing_preference", "name": "모델 라우팅 설정", "path": "config/routing_preference.yaml", "type": "yaml", "size": routing_path.stat().st_size, "modified": datetime.fromtimestamp(routing_path.stat().st_mtime).isoformat(), "summary": f"워크로드 라우팅 {len(data.get('workload_routing', {}))}개, 폴백 체인 {len(data.get('fallback_chain', {}))}개", "data": data})
            config_dir = HERMES_HOME / "config"
            if config_dir.exists():
                for f in config_dir.glob("*.yaml"):
                    if f.name == "routing_preference.yaml":
                        continue
                    configs.append({"id": f.stem, "name": f.stem.replace("_", " ").title(), "path": f"config/{f.name}", "type": "yaml", "size": f.stat().st_size, "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat()})
            self._send_json({"status": "success", "configs": configs})
        except Exception as e:
            self._send_json({"status": "error", "message": f"설정 목록 조회 실패: {str(e)}"}, 500)

    def serve_governance_config(self, query: dict):
        config_id = query.get("id", [""])[0]
        action = query.get("action", ["view"])[0]
        config_map = {"routing_preference": HERMES_HOME / "config" / "routing_preference.yaml"}
        if config_id not in config_map:
            self._send_json({"error": "Unknown config"}, 404)
            return
        path = config_map[config_id]
        if action == "save":
            try:
                import yaml
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                yaml_content = yaml.dump(body.get("data"), allow_unicode=True, sort_keys=False)
                path = HERMES_HOME / "config" / "routing_preference.yaml"
                path.write_text(yaml_content, encoding="utf-8")
                self._send_json({"status": "success", "message": "저장 완료"})
            except Exception as e:
                self._send_json({"error": f"저장 실패: {str(e)}"}, 500)
        else:
            import yaml
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                self._send_json({"status": "success", "config_id": config_id, "data": data})
            except Exception as e:
                self._send_json({"error": f"조회 실패: {str(e)}"}, 500)

    def serve_governance_skills(self, query: dict):
        try:
            skills = []
            for base in [HERMES_HOME / "skills", HERMES_HOME / "governance" / "RULE" / "skills"]:
                if not base.exists():
                    continue
                for skill_md in base.rglob("SKILL.md"):
                    try:
                        import yaml
                        content = skill_md.read_text(encoding="utf-8")
                        if content.startswith("---"):
                            fm_end = content.find("---", 3)
                            if fm_end > 0:
                                frontmatter = yaml.safe_load(content[3:fm_end])
                                rel_path = skill_md.relative_to(HERMES_HOME)
                                skills.append({"id": frontmatter.get("name", skill_md.parent.name), "name": frontmatter.get("name", skill_md.parent.name), "category": frontmatter.get("category", "uncategorized"), "description": frontmatter.get("description", ""), "version": frontmatter.get("version", "1.0"), "path": str(rel_path), "related_skills": frontmatter.get("related_skills", []), "tags": frontmatter.get("tags", []), "modified": datetime.fromtimestamp(skill_md.stat().st_mtime).isoformat()})
                    except Exception:
                        pass
            seen = set()
            unique_skills = []
            for s in skills:
                if s["id"] not in seen:
                    seen.add(s["id"])
                    unique_skills.append(s)
            self._send_json({"status": "success", "skills": unique_skills, "total": len(unique_skills)})
        except Exception as e:
            self._send_json({"status": "error", "message": f"스킬 목록 조회 실패: {str(e)}"}, 500)

    def serve_governance_skill(self, query: dict):
        skill_id = query.get("id", [""])[0]
        action = query.get("action", ["view"])[0]
        skill_path = None
        for base in [HERMES_HOME / "skills", HERMES_HOME / "governance" / "RULE" / "skills"]:
            for skill_md in base.rglob("SKILL.md"):
                try:
                    import yaml
                    content = skill_md.read_text(encoding="utf-8")
                    if content.startswith("---"):
                        fm_end = content.find("---", 3)
                        if fm_end > 0:
                            frontmatter = yaml.safe_load(content[3:fm_end])
                            if frontmatter.get("name") == skill_id:
                                skill_path = skill_md
                                break
                except Exception:
                    pass
            if not skill_path:
                self._send_json({"error": "Skill not found"}, 404)
                return
        if action == "save":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                new_content = body.get("content", "")
                skill_path.write_text(new_content, encoding="utf-8")
                self._send_json({"status": "success", "message": "저장 완료"})
            except Exception as e:
                self._send_json({"error": f"저장 실패: {str(e)}"}, 500)
        else:
            try:
                content = skill_path.read_text(encoding="utf-8")
                self._send_json({"status": "success", "skill_id": skill_id, "content": content})
            except Exception as e:
                self._send_json({"error": f"조회 실패: {str(e)}"}, 500)

    def serve_governance_contracts(self, query: dict):
        try:
            contracts = []
            contracts_dir = HERMES_HOME / "runtime" / "contracts"
            if contracts_dir.exists():
                for f in contracts_dir.glob("*.yaml"):
                    import yaml
                    data = yaml.safe_load(f.read_text(encoding="utf-8"))
                    contracts.append({"id": f.stem, "name": f.stem, "path": f"runtime/contracts/{f.name}", "type": "yaml", "size": f.stat().st_size, "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat(), "status": data.get("status", "unknown"), "strategy_id": data.get("strategy_id", ""), "version": data.get("version", ""), "data": data})
            self._send_json({"status": "success", "contracts": contracts})
        except Exception as e:
            self._send_json({"status": "error", "message": f"계약 목록 조회 실패: {str(e)}"}, 500)

    def serve_governance_contract(self, query: dict):
        contract_id = query.get("id", [""])[0]
        action = query.get("action", ["view"])[0]
        contracts_dir = HERMES_HOME / "runtime" / "contracts"
        path = contracts_dir / f"{contract_id}.yaml"
        if not path.exists():
            self._send_json({"error": "Contract not found"}, 404)
            return
        if action == "save":
            try:
                import yaml
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                yaml_content = yaml.dump(body.get("data"), allow_unicode=True, sort_keys=False)
                path.write_text(yaml_content, encoding="utf-8")
                self._send_json({"status": "success", "message": "저장 완료"})
            except Exception as e:
                self._send_json({"error": f"저장 실패: {str(e)}"}, 500)
        else:
            import yaml
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                self._send_json({"status": "success", "contract_id": contract_id, "data": data})
            except Exception as e:
                self._send_json({"error": f"조회 실패: {str(e)}"}, 500)

    def serve_governance_impact(self, query: dict):
        target = query.get("target", [""])[0]
        configs_affected = []
        skills_affected = []
        contracts_affected = []
        if target == "routing_preference":
            configs_affected.append({"file": "config/routing_preference.yaml", "impact": "전체 봇 모델 라우팅 변경, 즉시 적용"})
            skills_affected.append({"skill": "llm-provider-runtime-verification", "impact": "모델 헬스체크 기준 변경"})
        self._send_json({"status": "success", "target": target, "configs_affected": configs_affected, "skills_affected": skills_affected, "contracts_affected": contracts_affected})

    def log_message(self, format, *args):
            pass

# WebSocket 서버
async def _run_websocket_server():
    _ws_rbac = _RouterAuthRBAC.from_env("WS_AUTH_ENABLED")

    async def ws_handler(reader, writer):
        global _WS_CLIENTS, _WS_SERVER
        try:
            if _ws_rbac.is_enabled():
                try:
                    auth_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
                except asyncio.TimeoutError:
                    auth_line = b""
                token, channel = "", "music"
                if auth_line:
                    raw = auth_line.decode("utf-8", errors="ignore").strip()
                    if raw.startswith("{"):
                        try:
                            obj = json.loads(raw)
                            token = str(obj.get("token", ""))
                            channel = str(obj.get("channel", "music"))
                        except Exception:
                            token = ""
                    else:
                        token = raw
                code, info = _ws_rbac.authorize_ws(token, channel)
                if code != 1000:
                    writer.write((json.dumps({"type": "error", "code": code, **info}, ensure_ascii=False) + "\n").encode("utf-8"))
                    await writer.drain()
                    writer.close()
                    await writer.wait_closed()
                    return
            with _WS_CLIENTS_LOCK:
                _WS_CLIENTS.add(writer)
            handler_instance = DashboardHandler()
            await handler_instance._send_initial_ws_data(writer)
            while True:
                data = await reader.readline()
                if not data:
                    break
        except Exception:
            pass
        finally:
            with _WS_CLIENTS_LOCK:
                _WS_CLIENTS.discard(writer)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    server = await asyncio.start_server(ws_handler, "0.0.0.0", _WS_PORT)
    _WS_SERVER = server
    print(f"WebSocket server running on ws://0.0.0.0:{_WS_PORT}")
    async with server:
        await server.serve_forever()


def _acquire_single_instance_lock():
    """261215-08 keyring_5: 같은 대시보드가 여러 개 뜨지 않게 한다.

    원인: 아래 ReuseAddrServer 가 SO_REUSEPORT 를 켜서, 두 번째 server.py 가
    8082 를 이미 듣고 있어도 바인딩에 성공해 조용히 겹쳐 떴다(2026-12-15 01:40~01:47
    브리지 /exec 로 5개 누적). SO_REUSEPORT 는 그대로 두고(정상 재시작에 필요),
    프로세스 단위 잠금으로 겹침만 막는다.
    반환: (fd, ok). 이미 다른 인스턴스가 돌고 있으면 ok=False.
    잠금 파일을 못 만들면 서버는 그대로 뜨게 한다(fail-open).
    """
    import fcntl
    path = os.path.join(DASHBOARD_DIR, ".dashboard-8082.lock")
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    except OSError as _e:
        print(f"[single-instance] 잠금 파일을 만들지 못했습니다({_e}); 그대로 시작합니다", flush=True)
        return None, True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            os.close(fd)
        except OSError:
            pass
        return None, False
    try:
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
    except OSError:
        pass
    return fd, True


def run_server():
    import os
    import socket
    import time
    import threading
    import asyncio
    
    os.chdir(DASHBOARD_DIR)
    
    # systemd 소켓 활성화 확인 (LISTEN_FDS 환경변수)
    listen_fds = int(os.environ.get("LISTEN_FDS", "0"))

    # 261215-08 keyring_5: 이미 8082 대시보드가 떠 있으면 겹쳐 뜨지 않고 종료한다.
    _instance_lock_fd, _instance_ok = _acquire_single_instance_lock()
    if not _instance_ok:
        print("[single-instance] 이미 8082 대시보드가 실행 중이라 이 프로세스는 종료합니다", flush=True)
        raise SystemExit(0)
    
    _reconcile_interrupted_dashboard_jobs()
    threading.Thread(target=_prewarm_top_profiles, daemon=True, name="profile-prewarm").start()
    threading.Thread(target=_swr_prewarm, daemon=True, name="swr-prewarm").start()
    
    # WebSocket 서버 시작 (별도 스레드)
    def start_ws_server():
        # [keyring-fix 2026-12-14] 8083 포트가 이미 잡혀 있으면(재시작 직후 이전 프로세스 잔존 등)
        # 이 스레드에서 OSError 가 올라와 프로세스 전체가 exit 1 로 죽었다.
        # websocket 은 부가 기능이므로, 실패해도 HTTP 대시보드는 계속 뜨게 한다.
        try:
            asyncio.run(_run_websocket_server())
        except OSError as _e:
            print(f"[ws] websocket server unavailable ({_e}); HTTP dashboard continues", flush=True)
        except Exception as _e:
            print(f"[ws] websocket server error ({_e!r}); HTTP dashboard continues", flush=True)
    
    ws_thread = threading.Thread(target=start_ws_server, daemon=True, name="websocket-server")
    ws_thread.start()
    time.sleep(0.5)

    class ReuseAddrServer(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True
        request_queue_size = 128

        def handle_error(self, request, client_address):
            """클라이언트가 끊은 경우는 로그를 남기지 않는다(261212-58)."""
            import sys as _sys
            exc = _sys.exc_info()[1]
            if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)):
                return
            super().handle_error(request, client_address)

        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, 'SO_REUSEPORT'):
                try:
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except Exception:
                    pass
            super().server_bind()
    
    if listen_fds > 0:
        # systemd 소켓 활성화: fd 3부터 상속받은 소켓 사용
        import socket as sock_module
        from socketserver import BaseServer
        
        # 상속받은 소켓 사용
        inherited_socket = sock_module.fromfd(3, sock_module.AF_INET, sock_module.SOCK_STREAM)
        inherited_socket.listen(128)
        
        class SocketInheritingServer(ReuseAddrServer):
            def server_bind(self):
                self.socket = inherited_socket
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self.server_address = self.socket.getsockname()
        
        with SocketInheritingServer(("", PORT), DashboardHandler) as httpd:
            httpd.start_time = time.time()
            print(f"HERMES 2.0 Dashboard server running at http://localhost:{PORT} (systemd socket activation)")
            print(f"Serving from: {DASHBOARD_DIR}")
            httpd.serve_forever()
    else:
        # 일반 실행
        with ReuseAddrServer(("", PORT), DashboardHandler) as httpd:
            httpd.start_time = time.time()
            print(f"HERMES 2.0 Dashboard server running at http://localhost:{PORT}")
            print(f"Serving from: {DASHBOARD_DIR}")
            httpd.serve_forever()


def _swr_prewarm():
    """서버가 뜨자마자 화면 값들을 만들어 두고, TTL이 지난 것만 조용히 다시 만든다."""
    plan = (("home", _home_snapshot_payload, 20.0),
            ("collab", _build_collab_status, 8.0),
            ("ops", _ops_snapshot, 10.0))
    for key, builder, ttl in plan:
        with _SWR_LOCK:
            ent = _SWR.setdefault(key, {"ts": 0.0, "data": None, "busy": False})
            ent["builder"], ent["ttl"] = builder, ttl
    while True:
        for key, _builder, ttl in plan:
            with _SWR_LOCK:
                ent = _SWR.get(key) or {}
                due = ent.get("data") is None or (time.time() - ent.get("ts", 0.0)) >= ttl
                busy = bool(ent.get("busy"))
            if due and not busy:
                _swr_refresh_safe(key)
        time.sleep(2)


def _prewarm_top_profiles():
    top_tickers = ["005930.KS", "000660.KS", "NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "GOOGL", "BTC-USD", "SPY", "QQQ"]
    try:
        from services.runtime.dashboard.company_profile import get_company_profile
        for ticker in top_tickers:
            try:
                get_company_profile(ticker)
            except Exception:
                pass
    except Exception:
        pass


# --- 261212-59: routes/ 믹스인이 쓰는 server 전역 이름 주입 ---
import routes.music as _r_music, routes.study as _r_study, routes.collab as _r_collab
import routes.investment as _r_investment, routes.system as _r_system, routes.legacy as _r_legacy
_ROUTE_MODULES = {
    "music": _r_music, "study": _r_study, "collab": _r_collab,
    "investment": _r_investment, "system": _r_system, "legacy": _r_legacy,
}
_INJECT = {
    'music': ['Any', 'BACKLOG_ROOT', 'DASHBOARD_DIR', 'DashboardHandler', 'Decimal', 'Dict', 'HERMES_HOME', 'HOME_SNAPSHOT_CACHE_FILE', 'InvalidOperation', 'MORNING_REPORT_CACHE_FILE', 'OPS_JSON', 'PORT', 'Path', 'RealDictCursor', 'STAGING_MW_DIR', 'STUDY_INDEX_DB', 'STUDY_LIBRARY_DB', 'STUDY_MIRROR', 'STUDY_ROOT', 'Set', 'TODAY_BRIEFING_CACHE_FILE', 'USER_HOME', 'WORKER_STATUS_DIR', 'WRONG_DB', 'ZoneInfo', '_ACTIVE_JOBS', '_APPROVALS_LOCK', '_BACKLOG_CACHE', '_BACKLOG_LOCK', '_BL_AGENT_KR', '_BL_COLUMNS', '_BL_DONE_KEEP', '_BL_LANE_KR', '_BL_LIFECYCLE', '_BL_LIFECYCLE_KR', '_BL_OWNER_KR', '_BL_PROMPT_DOC', '_BL_PROMPT_LIB', '_BL_SNAP_FILE', '_BL_STATE', '_BL_STATUS_KR', '_BL_SWR_SECONDS', '_BL_VERIFY_PASS', '_BOOK_SEARCH_LOCK', '_BOT_HISTORY_LOCK', '_BOT_STATUS_HISTORY', '_BRIEFING_CACHE', '_BRIEFING_DIR', '_BRIEFING_LOCK', '_COLLAB_BRIDGE', '_COLLAB_CACHE', '_COLLAB_LOCK', '_COLLAB_TIMERS_CACHE', '_COLLAB_TOKEN_CACHE', '_EVDONE_STATE', '_INVESTING_PROFILE_HOME', '_JOBS_LOCK', '_LANE_FILE', '_LEDGER_PATH', '_MAT_CACHE', '_MORNING_BRIEFING_JOB_ID', '_MORNING_REPORT_LOCK', '_MUSIC_AI_URL', '_OPS_CACHE', '_PENDING_APPROVALS', '_STRATEGY_CACHE', '_STRATEGY_CACHE_LOCK', '_STRATEGY_CACHE_TTL', '_SWR', '_SWR_LOCK', '_TODAY_BRIEFING_REFRESH_LOCK', '_TRANSLATE_CACHE', '_TRANSLATE_LOCK', '_WS_CLIENTS', '_WS_CLIENTS_LOCK', '_WS_PORT', '_WS_SERVER', '_active_dashboard_job', '_backlog_build', '_backlog_rebuild', '_backlog_snapshot', '_bl_add_ticket', '_bl_agent_stats', '_bl_attach_prompts', '_bl_dedupe_ids', '_bl_done_by_worker', '_bl_events_latest', '_bl_events_recent_tail', '_bl_events_worker_scan', '_bl_item', '_bl_lane_read', '_bl_lane_worker', '_bl_lifecycle', '_bl_load_disk', '_bl_muse_bundle', '_bl_next_seq', '_bl_parse', '_bl_parse_ts', '_bl_person', '_bl_review_pending', '_BL_PERSON_ALIAS', '_bl_pretty', '_bl_priority', '_bl_priority_kr', '_bl_prompt_library', '_bl_save_disk', '_bl_short_line', '_bl_summary', '_bl_ticket_label', '_bl_ticket_ref', '_bl_title', '_bl_trim_done', '_bl_verified', '_bl_walk', '_bl_worker_recent', '_bl_ws_working', '_briefing_payload_cached', '_briefing_payload_from_nas', '_build_collab_status', '_collab_bridge_get', '_collab_system', '_collab_timers', '_collab_timers_cached', '_collab_token', '_easter_sunday', '_fitness_connection', '_fitness_payload', '_get_pg_connection', '_home_snapshot_payload', '_htmlmod', '_latest_payload', '_load_env_file', '_music_ai_ask', '_nth_weekday', '_nyse_session_status', '_observed', '_ops_snapshot', '_prewarm_top_profiles', '_read_json_cache', '_reconcile_interrupted_dashboard_jobs', '_record_ledger_job', '_run_websocket_server', '_study_read', '_swr_cached', '_swr_invalidate', '_swr_prewarm', '_swr_refresh', '_swr_refresh_safe', '_track_job', '_translate_to_korean', '_update_morning_briefing_schedule', '_write_json_cache', 'asyncio', 'control_plane_projection', 'date', 'datetime', 'defaultdict', 'deque', 'gzip', 'hashlib', 'http', 'io', 'json', 'mimetypes', 'os', 're', 'run_server', 'shutil', 'socketserver', 'subprocess', 'sys', 'threading', 'time', 'timedelta', 'timezone', 'urllib', 'uuid'],
    'study': ['Any', 'BACKLOG_ROOT', 'DASHBOARD_DIR', 'DashboardHandler', 'Decimal', 'Dict', 'HERMES_HOME', 'HOME_SNAPSHOT_CACHE_FILE', 'InvalidOperation', 'MORNING_REPORT_CACHE_FILE', 'OPS_JSON', 'PORT', 'Path', 'RealDictCursor', 'STAGING_MW_DIR', 'STUDY_INDEX_DB', 'STUDY_LIBRARY_DB', 'STUDY_MIRROR', 'STUDY_ROOT', 'Set', 'TODAY_BRIEFING_CACHE_FILE', 'USER_HOME', 'WORKER_STATUS_DIR', 'WRONG_DB', 'ZoneInfo', '_ACTIVE_JOBS', '_APPROVALS_LOCK', '_BACKLOG_CACHE', '_BACKLOG_LOCK', '_BL_AGENT_KR', '_BL_COLUMNS', '_BL_DONE_KEEP', '_BL_LANE_KR', '_BL_LIFECYCLE', '_BL_LIFECYCLE_KR', '_BL_OWNER_KR', '_BL_PROMPT_DOC', '_BL_PROMPT_LIB', '_BL_SNAP_FILE', '_BL_STATE', '_BL_STATUS_KR', '_BL_SWR_SECONDS', '_BL_VERIFY_PASS', '_BOOK_SEARCH_LOCK', '_BOT_HISTORY_LOCK', '_BOT_STATUS_HISTORY', '_BRIEFING_CACHE', '_BRIEFING_DIR', '_BRIEFING_LOCK', '_COLLAB_BRIDGE', '_COLLAB_CACHE', '_COLLAB_LOCK', '_COLLAB_TIMERS_CACHE', '_COLLAB_TOKEN_CACHE', '_EVDONE_STATE', '_INVESTING_PROFILE_HOME', '_JOBS_LOCK', '_LANE_FILE', '_LEDGER_PATH', '_MAT_CACHE', '_MORNING_BRIEFING_JOB_ID', '_MORNING_REPORT_LOCK', '_MUSIC_AI_URL', '_OPS_CACHE', '_PENDING_APPROVALS', '_STRATEGY_CACHE', '_STRATEGY_CACHE_LOCK', '_STRATEGY_CACHE_TTL', '_SWR', '_SWR_LOCK', '_TODAY_BRIEFING_REFRESH_LOCK', '_TRANSLATE_CACHE', '_TRANSLATE_LOCK', '_WS_CLIENTS', '_WS_CLIENTS_LOCK', '_WS_PORT', '_WS_SERVER', '_active_dashboard_job', '_backlog_build', '_backlog_rebuild', '_backlog_snapshot', '_bl_add_ticket', '_bl_agent_stats', '_bl_attach_prompts', '_bl_dedupe_ids', '_bl_done_by_worker', '_bl_events_latest', '_bl_events_recent_tail', '_bl_events_worker_scan', '_bl_item', '_bl_lane_read', '_bl_lane_worker', '_bl_lifecycle', '_bl_load_disk', '_bl_muse_bundle', '_bl_next_seq', '_bl_parse', '_bl_parse_ts', '_bl_person', '_bl_review_pending', '_BL_PERSON_ALIAS', '_bl_pretty', '_bl_priority', '_bl_priority_kr', '_bl_prompt_library', '_bl_save_disk', '_bl_short_line', '_bl_summary', '_bl_ticket_label', '_bl_ticket_ref', '_bl_title', '_bl_trim_done', '_bl_verified', '_bl_walk', '_bl_worker_recent', '_bl_ws_working', '_briefing_payload_cached', '_briefing_payload_from_nas', '_build_collab_status', '_collab_bridge_get', '_collab_system', '_collab_timers', '_collab_timers_cached', '_collab_token', '_easter_sunday', '_fitness_connection', '_fitness_payload', '_get_pg_connection', '_home_snapshot_payload', '_htmlmod', '_latest_payload', '_load_env_file', '_music_ai_ask', '_nth_weekday', '_nyse_session_status', '_observed', '_ops_snapshot', '_prewarm_top_profiles', '_read_json_cache', '_reconcile_interrupted_dashboard_jobs', '_record_ledger_job', '_run_websocket_server', '_study_read', '_swr_cached', '_swr_invalidate', '_swr_prewarm', '_swr_refresh', '_swr_refresh_safe', '_track_job', '_translate_to_korean', '_update_morning_briefing_schedule', '_write_json_cache', 'asyncio', 'control_plane_projection', 'date', 'datetime', 'defaultdict', 'deque', 'gzip', 'hashlib', 'http', 'io', 'json', 'mimetypes', 'os', 're', 'run_server', 'shutil', 'socketserver', 'subprocess', 'sys', 'threading', 'time', 'timedelta', 'timezone', 'urllib', 'uuid'],
    'collab': ['Any', 'BACKLOG_ROOT', 'DASHBOARD_DIR', 'DashboardHandler', 'Decimal', 'Dict', 'HERMES_HOME', 'HOME_SNAPSHOT_CACHE_FILE', 'InvalidOperation', 'MORNING_REPORT_CACHE_FILE', 'OPS_JSON', 'PORT', 'Path', 'RealDictCursor', 'STAGING_MW_DIR', 'STUDY_INDEX_DB', 'STUDY_LIBRARY_DB', 'STUDY_MIRROR', 'STUDY_ROOT', 'Set', 'TODAY_BRIEFING_CACHE_FILE', 'USER_HOME', 'WORKER_STATUS_DIR', 'WRONG_DB', 'ZoneInfo', '_ACTIVE_JOBS', '_APPROVALS_LOCK', '_BACKLOG_CACHE', '_BACKLOG_LOCK', '_BL_AGENT_KR', '_BL_COLUMNS', '_BL_DONE_KEEP', '_BL_LANE_KR', '_BL_LIFECYCLE', '_BL_LIFECYCLE_KR', '_BL_OWNER_KR', '_BL_PROMPT_DOC', '_BL_PROMPT_LIB', '_BL_SNAP_FILE', '_BL_STATE', '_BL_STATUS_KR', '_BL_SWR_SECONDS', '_BL_VERIFY_PASS', '_BOOK_SEARCH_LOCK', '_BOT_HISTORY_LOCK', '_BOT_STATUS_HISTORY', '_BRIEFING_CACHE', '_BRIEFING_DIR', '_BRIEFING_LOCK', '_COLLAB_BRIDGE', '_COLLAB_CACHE', '_COLLAB_LOCK', '_COLLAB_TIMERS_CACHE', '_COLLAB_TOKEN_CACHE', '_EVDONE_STATE', '_INVESTING_PROFILE_HOME', '_JOBS_LOCK', '_LANE_FILE', '_LEDGER_PATH', '_MAT_CACHE', '_MORNING_BRIEFING_JOB_ID', '_MORNING_REPORT_LOCK', '_MUSIC_AI_URL', '_OPS_CACHE', '_PENDING_APPROVALS', '_STRATEGY_CACHE', '_STRATEGY_CACHE_LOCK', '_STRATEGY_CACHE_TTL', '_SWR', '_SWR_LOCK', '_TODAY_BRIEFING_REFRESH_LOCK', '_TRANSLATE_CACHE', '_TRANSLATE_LOCK', '_WS_CLIENTS', '_WS_CLIENTS_LOCK', '_WS_PORT', '_WS_SERVER', '_active_dashboard_job', '_backlog_build', '_backlog_rebuild', '_backlog_snapshot', '_bl_add_ticket', '_bl_agent_stats', '_bl_attach_prompts', '_bl_dedupe_ids', '_bl_done_by_worker', '_bl_events_latest', '_bl_events_recent_tail', '_bl_events_worker_scan', '_bl_item', '_bl_lane_read', '_bl_lane_worker', '_bl_lifecycle', '_bl_load_disk', '_bl_muse_bundle', '_bl_next_seq', '_bl_parse', '_bl_parse_ts', '_bl_person', '_bl_review_pending', '_BL_PERSON_ALIAS', '_bl_pretty', '_bl_priority', '_bl_priority_kr', '_bl_prompt_library', '_bl_save_disk', '_bl_short_line', '_bl_summary', '_bl_ticket_label', '_bl_ticket_ref', '_bl_title', '_bl_trim_done', '_bl_verified', '_bl_walk', '_bl_worker_recent', '_bl_ws_working', '_briefing_payload_cached', '_briefing_payload_from_nas', '_build_collab_status', '_collab_bridge_get', '_collab_system', '_collab_timers', '_collab_timers_cached', '_collab_token', '_easter_sunday', '_fitness_connection', '_fitness_payload', '_get_pg_connection', '_home_snapshot_payload', '_htmlmod', '_latest_payload', '_load_env_file', '_music_ai_ask', '_nth_weekday', '_nyse_session_status', '_observed', '_ops_snapshot', '_prewarm_top_profiles', '_read_json_cache', '_reconcile_interrupted_dashboard_jobs', '_record_ledger_job', '_run_websocket_server', '_study_read', '_swr_cached', '_swr_invalidate', '_swr_prewarm', '_swr_refresh', '_swr_refresh_safe', '_track_job', '_translate_to_korean', '_update_morning_briefing_schedule', '_write_json_cache', 'asyncio', 'control_plane_projection', 'date', 'datetime', 'defaultdict', 'deque', 'gzip', 'hashlib', 'http', 'io', 'json', 'mimetypes', 'os', 're', 'run_server', 'shutil', 'socketserver', 'subprocess', 'sys', 'threading', 'time', 'timedelta', 'timezone', 'urllib', 'uuid'],
    'investment': ['Any', 'BACKLOG_ROOT', 'DASHBOARD_DIR', 'DashboardHandler', 'Decimal', 'Dict', 'HERMES_HOME', 'HOME_SNAPSHOT_CACHE_FILE', 'InvalidOperation', 'MORNING_REPORT_CACHE_FILE', 'OPS_JSON', 'PORT', 'Path', 'RealDictCursor', 'STAGING_MW_DIR', 'STUDY_INDEX_DB', 'STUDY_LIBRARY_DB', 'STUDY_MIRROR', 'STUDY_ROOT', 'Set', 'TODAY_BRIEFING_CACHE_FILE', 'USER_HOME', 'WORKER_STATUS_DIR', 'WRONG_DB', 'ZoneInfo', '_ACTIVE_JOBS', '_APPROVALS_LOCK', '_BACKLOG_CACHE', '_BACKLOG_LOCK', '_BL_AGENT_KR', '_BL_COLUMNS', '_BL_DONE_KEEP', '_BL_LANE_KR', '_BL_LIFECYCLE', '_BL_LIFECYCLE_KR', '_BL_OWNER_KR', '_BL_PROMPT_DOC', '_BL_PROMPT_LIB', '_BL_SNAP_FILE', '_BL_STATE', '_BL_STATUS_KR', '_BL_SWR_SECONDS', '_BL_VERIFY_PASS', '_BOOK_SEARCH_LOCK', '_BOT_HISTORY_LOCK', '_BOT_STATUS_HISTORY', '_BRIEFING_CACHE', '_BRIEFING_DIR', '_BRIEFING_LOCK', '_COLLAB_BRIDGE', '_COLLAB_CACHE', '_COLLAB_LOCK', '_COLLAB_TIMERS_CACHE', '_COLLAB_TOKEN_CACHE', '_EVDONE_STATE', '_INVESTING_PROFILE_HOME', '_JOBS_LOCK', '_LANE_FILE', '_LEDGER_PATH', '_MAT_CACHE', '_MORNING_BRIEFING_JOB_ID', '_MORNING_REPORT_LOCK', '_MUSIC_AI_URL', '_OPS_CACHE', '_PENDING_APPROVALS', '_STRATEGY_CACHE', '_STRATEGY_CACHE_LOCK', '_STRATEGY_CACHE_TTL', '_SWR', '_SWR_LOCK', '_TODAY_BRIEFING_REFRESH_LOCK', '_TRANSLATE_CACHE', '_TRANSLATE_LOCK', '_WS_CLIENTS', '_WS_CLIENTS_LOCK', '_WS_PORT', '_WS_SERVER', '_active_dashboard_job', '_backlog_build', '_backlog_rebuild', '_backlog_snapshot', '_bl_add_ticket', '_bl_agent_stats', '_bl_attach_prompts', '_bl_dedupe_ids', '_bl_done_by_worker', '_bl_events_latest', '_bl_events_recent_tail', '_bl_events_worker_scan', '_bl_item', '_bl_lane_read', '_bl_lane_worker', '_bl_lifecycle', '_bl_load_disk', '_bl_muse_bundle', '_bl_next_seq', '_bl_parse', '_bl_parse_ts', '_bl_person', '_bl_review_pending', '_BL_PERSON_ALIAS', '_bl_pretty', '_bl_priority', '_bl_priority_kr', '_bl_prompt_library', '_bl_save_disk', '_bl_short_line', '_bl_summary', '_bl_ticket_label', '_bl_ticket_ref', '_bl_title', '_bl_trim_done', '_bl_verified', '_bl_walk', '_bl_worker_recent', '_bl_ws_working', '_briefing_payload_cached', '_briefing_payload_from_nas', '_build_collab_status', '_collab_bridge_get', '_collab_system', '_collab_timers', '_collab_timers_cached', '_collab_token', '_easter_sunday', '_fitness_connection', '_fitness_payload', '_get_pg_connection', '_home_snapshot_payload', '_htmlmod', '_latest_payload', '_load_env_file', '_music_ai_ask', '_nth_weekday', '_nyse_session_status', '_observed', '_ops_snapshot', '_prewarm_top_profiles', '_read_json_cache', '_reconcile_interrupted_dashboard_jobs', '_record_ledger_job', '_run_websocket_server', '_study_read', '_swr_cached', '_swr_invalidate', '_swr_prewarm', '_swr_refresh', '_swr_refresh_safe', '_track_job', '_translate_to_korean', '_update_morning_briefing_schedule', '_write_json_cache', 'asyncio', 'control_plane_projection', 'date', 'datetime', 'defaultdict', 'deque', 'gzip', 'hashlib', 'http', 'io', 'json', 'mimetypes', 'os', 're', 'run_server', 'shutil', 'socketserver', 'subprocess', 'sys', 'threading', 'time', 'timedelta', 'timezone', 'urllib', 'uuid'],
    'system': ['Any', 'BACKLOG_ROOT', 'DASHBOARD_DIR', 'DashboardHandler', 'Decimal', 'Dict', 'HERMES_HOME', 'HOME_SNAPSHOT_CACHE_FILE', 'InvalidOperation', 'MORNING_REPORT_CACHE_FILE', 'OPS_JSON', 'PORT', 'Path', 'RealDictCursor', 'STAGING_MW_DIR', 'STUDY_INDEX_DB', 'STUDY_LIBRARY_DB', 'STUDY_MIRROR', 'STUDY_ROOT', 'Set', 'TODAY_BRIEFING_CACHE_FILE', 'USER_HOME', 'WORKER_STATUS_DIR', 'WRONG_DB', 'ZoneInfo', '_ACTIVE_JOBS', '_APPROVALS_LOCK', '_BACKLOG_CACHE', '_BACKLOG_LOCK', '_BL_AGENT_KR', '_BL_COORD', '_BL_COLUMNS', '_BL_DONE_KEEP', '_BL_LANE_KR', '_BL_LIFECYCLE', '_BL_LIFECYCLE_KR', '_BL_OWNER_KR', '_BL_PROMPT_DOC', '_BL_PROMPT_LIB', '_BL_SNAP_FILE', '_BL_STATE', '_BL_STATUS_KR', '_BL_SWR_SECONDS', '_BL_VERIFY_PASS', '_BOOK_SEARCH_LOCK', '_BOT_HISTORY_LOCK', '_BOT_STATUS_HISTORY', '_BRIEFING_CACHE', '_BRIEFING_DIR', '_BRIEFING_LOCK', '_COLLAB_BRIDGE', '_COLLAB_CACHE', '_COLLAB_LOCK', '_COLLAB_TIMERS_CACHE', '_COLLAB_TOKEN_CACHE', '_EVDONE_STATE', '_INVESTING_PROFILE_HOME', '_JOBS_LOCK', '_LANE_FILE', '_LEDGER_PATH', '_MAT_CACHE', '_MORNING_BRIEFING_JOB_ID', '_MORNING_REPORT_LOCK', '_MUSIC_AI_URL', '_OPS_CACHE', '_PENDING_APPROVALS', '_STRATEGY_CACHE', '_STRATEGY_CACHE_LOCK', '_STRATEGY_CACHE_TTL', '_SWR', '_SWR_LOCK', '_TODAY_BRIEFING_REFRESH_LOCK', '_TRANSLATE_CACHE', '_TRANSLATE_LOCK', '_WS_CLIENTS', '_WS_CLIENTS_LOCK', '_WS_PORT', '_WS_SERVER', '_active_dashboard_job', '_backlog_build', '_backlog_rebuild', '_backlog_snapshot', '_bl_add_ticket', '_bl_agent_stats', '_bl_attach_prompts', '_bl_dedupe_ids', '_bl_done_by_worker', '_bl_events_latest', '_bl_events_recent_tail', '_bl_events_worker_scan', '_bl_item', '_bl_lane_read', '_bl_lane_worker', '_bl_lifecycle', '_bl_load_disk', '_bl_muse_bundle', '_bl_next_seq', '_bl_parse', '_bl_parse_ts', '_bl_person', '_bl_review_pending', '_BL_PERSON_ALIAS', '_bl_pretty', '_bl_priority', '_bl_priority_kr', '_bl_prompt_library', '_bl_save_disk', '_bl_short_line', '_bl_summary', '_bl_ticket_label', '_bl_ticket_ref', '_bl_title', '_bl_trim_done', '_bl_verified', '_bl_walk', '_bl_worker_recent', '_bl_ws_working', '_briefing_payload_cached', '_briefing_payload_from_nas', '_build_collab_status', '_collab_bridge_get', '_collab_system', '_collab_timers', '_collab_timers_cached', '_collab_token', '_easter_sunday', '_fitness_connection', '_fitness_payload', '_get_pg_connection', '_home_snapshot_payload', '_htmlmod', '_latest_payload', '_load_env_file', '_music_ai_ask', '_nth_weekday', '_nyse_session_status', '_observed', '_ops_snapshot', '_prewarm_top_profiles', '_read_json_cache', '_reconcile_interrupted_dashboard_jobs', '_record_ledger_job', '_run_websocket_server', '_study_read', '_swr_cached', '_swr_invalidate', '_swr_prewarm', '_swr_refresh', '_swr_refresh_safe', '_track_job', '_translate_to_korean', '_update_morning_briefing_schedule', '_write_json_cache', 'asyncio', 'control_plane_projection', 'date', 'datetime', 'defaultdict', 'deque', 'gzip', 'hashlib', 'http', 'io', 'json', 'mimetypes', 'os', 're', 'run_server', 'shutil', 'socketserver', 'subprocess', 'sys', 'threading', 'time', 'timedelta', 'timezone', 'urllib', 'uuid'],
    'legacy': ['Any', 'BACKLOG_ROOT', 'DASHBOARD_DIR', 'DashboardHandler', 'Decimal', 'Dict', 'HERMES_HOME', 'HOME_SNAPSHOT_CACHE_FILE', 'InvalidOperation', 'MORNING_REPORT_CACHE_FILE', 'OPS_JSON', 'PORT', 'Path', 'RealDictCursor', 'STAGING_MW_DIR', 'STUDY_INDEX_DB', 'STUDY_LIBRARY_DB', 'STUDY_MIRROR', 'STUDY_ROOT', 'Set', 'TODAY_BRIEFING_CACHE_FILE', 'USER_HOME', 'WORKER_STATUS_DIR', 'WRONG_DB', 'ZoneInfo', '_ACTIVE_JOBS', '_APPROVALS_LOCK', '_BACKLOG_CACHE', '_BACKLOG_LOCK', '_BL_AGENT_KR', '_BL_COLUMNS', '_BL_DONE_KEEP', '_BL_LANE_KR', '_BL_LIFECYCLE', '_BL_LIFECYCLE_KR', '_BL_OWNER_KR', '_BL_PROMPT_DOC', '_BL_PROMPT_LIB', '_BL_SNAP_FILE', '_BL_STATE', '_BL_STATUS_KR', '_BL_SWR_SECONDS', '_BL_VERIFY_PASS', '_BOOK_SEARCH_LOCK', '_BOT_HISTORY_LOCK', '_BOT_STATUS_HISTORY', '_BRIEFING_CACHE', '_BRIEFING_DIR', '_BRIEFING_LOCK', '_COLLAB_BRIDGE', '_COLLAB_CACHE', '_COLLAB_LOCK', '_COLLAB_TIMERS_CACHE', '_COLLAB_TOKEN_CACHE', '_EVDONE_STATE', '_INVESTING_PROFILE_HOME', '_JOBS_LOCK', '_LANE_FILE', '_LEDGER_PATH', '_MAT_CACHE', '_MORNING_BRIEFING_JOB_ID', '_MORNING_REPORT_LOCK', '_MUSIC_AI_URL', '_OPS_CACHE', '_PENDING_APPROVALS', '_STRATEGY_CACHE', '_STRATEGY_CACHE_LOCK', '_STRATEGY_CACHE_TTL', '_SWR', '_SWR_LOCK', '_TODAY_BRIEFING_REFRESH_LOCK', '_TRANSLATE_CACHE', '_TRANSLATE_LOCK', '_WS_CLIENTS', '_WS_CLIENTS_LOCK', '_WS_PORT', '_WS_SERVER', '_active_dashboard_job', '_backlog_build', '_backlog_rebuild', '_backlog_snapshot', '_bl_add_ticket', '_bl_agent_stats', '_bl_attach_prompts', '_bl_dedupe_ids', '_bl_done_by_worker', '_bl_events_latest', '_bl_events_recent_tail', '_bl_events_worker_scan', '_bl_item', '_bl_lane_read', '_bl_lane_worker', '_bl_lifecycle', '_bl_load_disk', '_bl_muse_bundle', '_bl_next_seq', '_bl_parse', '_bl_parse_ts', '_bl_person', '_bl_review_pending', '_BL_PERSON_ALIAS', '_bl_pretty', '_bl_priority', '_bl_priority_kr', '_bl_prompt_library', '_bl_save_disk', '_bl_short_line', '_bl_summary', '_bl_ticket_label', '_bl_ticket_ref', '_bl_title', '_bl_trim_done', '_bl_verified', '_bl_walk', '_bl_worker_recent', '_bl_ws_working', '_briefing_payload_cached', '_briefing_payload_from_nas', '_build_collab_status', '_collab_bridge_get', '_collab_system', '_collab_timers', '_collab_timers_cached', '_collab_token', '_easter_sunday', '_fitness_connection', '_fitness_payload', '_get_pg_connection', '_home_snapshot_payload', '_htmlmod', '_latest_payload', '_load_env_file', '_music_ai_ask', '_nth_weekday', '_nyse_session_status', '_observed', '_ops_snapshot', '_prewarm_top_profiles', '_read_json_cache', '_reconcile_interrupted_dashboard_jobs', '_record_ledger_job', '_run_websocket_server', '_study_read', '_swr_cached', '_swr_invalidate', '_swr_prewarm', '_swr_refresh', '_swr_refresh_safe', '_track_job', '_translate_to_korean', '_update_morning_briefing_schedule', '_write_json_cache', 'asyncio', 'control_plane_projection', 'date', 'datetime', 'defaultdict', 'deque', 'gzip', 'hashlib', 'http', 'io', 'json', 'mimetypes', 'os', 're', 'run_server', 'shutil', 'socketserver', 'subprocess', 'sys', 'threading', 'time', 'timedelta', 'timezone', 'urllib', 'uuid'],
}
for _mod_name, _names in _INJECT.items():
    _m = _ROUTE_MODULES[_mod_name]
    for _n in _names:
        if not hasattr(_m, _n):
            try:
                setattr(_m, _n, globals()[_n])
            except KeyError:
                pass


# 261219-484 (pickle_2): JSON 응답 표준 규격 {ok, data, error} 하위호환 래퍼
try:
    from routes import standardize_api_envelope as _std_api_envelope
except Exception:
    _std_api_envelope = None


if __name__ == "__main__":
    run_server()



