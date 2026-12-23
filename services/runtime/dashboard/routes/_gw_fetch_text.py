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




