import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------- 설정
WHO = "keyring_5"
QB_PATH = Path.home() / ".hermes" / "scripts" / "queue_board.py"
STATE_PATH = Path.home() / ".hermes" / "state" / "keyring5_backlog_worker.json"
LOG_PATH = Path.home() / ".hermes" / "logs" / "keyring5_backlog_worker.log"
LOCK_PATH = Path("/tmp/keyring5_backlog_worker.lock")
BRIDGE = "http://127.0.0.1:8090"
TOKEN = open("/home/fred9303/.hermes/registry/secrets/factory_supervisor.secret", encoding="utf-8").read().strip()

FAILOVER_MINUTES = 60          # keyring/any 티켓 시간 초과 폴백 기준
LOAD_LIMIT = 6.0               # 1분 부하 평균 상한
DEFAULT_BUDGET = 600           # 한 주기 처리 예산(초)
DEFAULT_MAX_TICKETS = 3
MIN_WORK_SEC = 60              # 선점 후 이 시간(초) 안에 '완료'하면 가짜 완료로 보고 거절 (261212-276)
LLM_TIMEOUT = 150
LLM_MAX_TOKENS = 3000
# glm은 추론에 토큰을 많이 써서, 작게 주면 답이 비어 나옴. 최소 4000 보장.
GLM_MIN_TOKENS = 4000
MAX_INPUT_CHARS = 4000         # 입력 파일 1개에서 읽는 최대 글자

# v2 문맥 주입 — llm_doc 이 제목만 던지고 환각하던 문제(2026-12-11 Q14/Q16 168~349B block) 보완
CTX_PER_FILE = 3500            # 참고 .md 1개에서 실제로 읽어 넣는 최대 글자(3~4KB)
CTX_TOTAL = 12000              # 참고 .md 본문 전체 주입 상한(12KB)
LISTING_PER_DIR = 4000         # 폴더 1개 목록(ls -lh 상당) 상한
LISTING_TOTAL = 9000           # 폴더 목록 전체 상한
# 폴더·파일 목록/정리를 요구하는 티켓만 결정론 리포트 대상. "중복"·"목록" 하나로는 잡지 않는다
# (Q16 같은 본문 검증 티켓이 오탐되면 엉뚱한 폴더 목록 리포트가 나온다)
SCAN_INTENT_RE = re.compile(
    r"파일[\s_]*목록|목록을|폴더[\s_]*(정리|목록|스캔|중복|현황|탐색|전수)|전수[\s_]*(탐색|조사|점검|스캔)|중복[\s_]*(초안|파일|문서|점검|의심)|"
    r"구버전|인벤토리|용량[\s_]*현황|디스크[\s_]*현황|파일[\s_]*현황")
SUSPECT_NAME_RE = re.compile(
    r"(\.bak|\.failed|\.part|\.tmp|_bak_|_old|old_|\.old|\(1\)|\(2\)|사본|복사본|copy|draft|"
    r"초안|구버전|이전\s*버전|최종\s*최종)", re.I)

# 경로 없이 이름만 언급된 폴더도 실제 목록을 붙인다(티켓에 `01_부산교통공사_운전직` 처럼 적히는 경우).
KNOWN_DIRS = {
    "01_부산교통공사_운전직": Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직"),
    "02_투자_자산/리서치": Path("/mnt/nas_10tb/hermes/02_투자_자산/리서치"),
    "02_투자_자산": Path("/mnt/nas_10tb/hermes/02_투자_자산"),
    "03_생활_행정": Path("/mnt/nas_10tb/hermes/03_생활_행정"),
    "04_에이전트_협업": Path("/mnt/nas_10tb/hermes/04_에이전트_협업"),
    "백로그_큐": Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"),
}
KST = timezone(timedelta(hours=9))

SAFE_RE = re.compile(r"발췌|요약|정리|분류|검수|점검|리포트|인덱스|브리프|대조|교차|통합")
HEAVY_RE = re.compile(
    r"조판|레이아웃|디자인|포스터|PDF[\s_]*생성|코드|구현|설치|삭제|배포|마이그레이션|"
    r"복원|연동|docker|systemd|재시작|덤프|dump|서버[\s_]*(구축|수정)|리팩터")
PROHIBIT_RE = re.compile(r"(삭제|수정|변경|이동|실행)\s*(?:은|는)?\s*(?:절대\s*)?(?:금지|하지\s*(?:말|않)|불가)")
OCR_RE = re.compile(r"OCR")
CARD_RE = re.compile(r"함정|플래시카드|암기카드|암기\s*카드|카드\s*\d+|OX")

TICKER_ALIASES = {
    "NVDA": ["NVDA", "NVIDIA", "엔비디아"],
    "TSLA": ["TSLA", "Tesla", "테슬라"],
    "GOOGL": ["GOOGL", "GOOG", "Google", "구글", "알파벳", "Alphabet"],
    "BTC": ["BTC", "Bitcoin", "비트코인"],
    "삼성전자": ["삼성전자", "005930"],
    "현대차": ["현대차", "현대자동차", "005380", "Hyundai"],
}


# ---------------------------------------------------------------- 유틸
def now() -> datetime:
    return datetime.now(KST)


def iso() -> str:
    return now().replace(microsecond=0).isoformat()


def log(msg: str, level: str = "info") -> None:
    line = f"{iso()} [{level}] {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_PATH)
    except Exception as exc:
        log(f"state 저장 실패: {exc}", "warn")

# ---------------------------------------------------------------- 일꾼 상태 파일 (보조 기록)
# 지우님 지적(2026-12-12): 한도에 걸린 일꾼은 스스로 못 쓰니까, 이 기록은 보조일 뿐
# 믿지 말 것. 정식은 껍데기(hermes_backlog_worker_wrap.py)와
# 감시자(worker_status_watcher.py)가 씀. 여기는 "할 수 있을 때만" 씀.
STATUS_DIR = Path.home() / ".hermes" / "worker_status"
# 261212-66: 자리(slot)마다 상태 파일을 따로 쓴다 (1번=hermes.json, 2번=hermes_2.json).
# 대기열 계정(WHO)은 두 자리가 함께 "hermes"를 쓴다 — 기록은 그대로 한 이름으로 남는다.
try:
    SLOT = int(os.environ.get("HERMES_WORKER_SLOT") or 1)
except ValueError:
    SLOT = 1
if SLOT < 1:
    SLOT = 1
STATUS_WORKER = WHO if SLOT == 1 else f"{WHO}_{SLOT}"
STATUS_PATH = STATUS_DIR / f"{STATUS_WORKER}.json"
STATUS_LIMIT_RES = [
    re.compile(r"429"),
    re.compile(r"rate[\s_-]?limit", re.I),
    re.compile(r"too many requests", re.I),
    re.compile(r"quota", re.I),
    re.compile(r"한도\s*(초과|도달|꽉|찼|초기화)"),
    re.compile(r"usage[\s_-]?limit", re.I),
    re.compile(r"limit[\s_-]?(exceeded|reached|reset)", re.I),
]
_STATUS_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")


def status_next_reset(text: str = "") -> str:
    """초기화 시간. 글에서 HH:MM을 찾으면 그걸 쓰고, 없으면 다음 자정."""
    m = _STATUS_TIME_RE.search(text or "")
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            cand = now().replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= now():
                cand += timedelta(days=1)
            return cand.strftime("%Y-%m-%d %H:%M")
    cand = now().replace(hour=0, minute=0, second=0, microsecond=0)
    if cand <= now():
        cand += timedelta(days=1)
    return cand.strftime("%Y-%m-%d %H:%M")


def status_is_limit_error(text: str) -> bool:
    return any(rx.search(text or "") for rx in STATUS_LIMIT_RES)


def _agent_state_sync(status: str, ticket: str | None, note: str) -> None:
    """261217-9903: agent_state.json 한 줄 동기화(PID 포함)."""
    try:
        import sys as _sys
        _hd = str(Path(__file__).resolve().parents[1])
        if _hd not in _sys.path:
            _sys.path.insert(0, _hd)
        import agent_state as _as
        _st = "working" if status == "working" else ("needs_help" if status == "needs_help" else "idle")
        _as.set_state(STATUS_WORKER, _st, ticket=ticket or "", note=note or "", pid=os.getpid())
    except Exception:
        pass


def write_status(status: str, ticket: str | None = None, reset_at: str | None = None,
                 note: str = "") -> None:
    """상태 파일 쓰기. 실패해도 워커는 멈추지 않음 (보조 기록)."""
    try:
        _agent_state_sync(status, ticket, note)
        STATUS_DIR.mkdir(parents=True, exist_ok=True)
        data = {"worker": STATUS_WORKER, "status": status, "ticket": ticket,
                "slot": SLOT, "reset_at": reset_at, "updated_at": iso(),
                "last_seen": iso(), "source": "worker", "note": note}
        tmp = STATUS_DIR / f".{STATUS_WORKER}.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, STATUS_PATH)
    except Exception as exc:
        log(f"상태 파일 쓰기 실패: {exc}", "warn")
    try:
        import account_health as _ah
        if status == "limit_waiting":
            _ah.record_account_event(STATUS_WORKER, status_code=429, state="cooldown", retry_after_sec=1800, reason=note[:120], source=STATUS_WORKER)
        elif re.search(r"\b(401|403)\b|unauthenticated|auth.*expired", note or "", re.I):
            _sc = 403 if re.search(r"\b403\b", note or "") else 401
            _ah.record_account_event(STATUS_WORKER, status_code=_sc, state="expired", reason=note[:120], source=STATUS_WORKER)
        elif status in ("idle", "working"):
            _ah.mark_active_if_tracked(STATUS_WORKER, source=STATUS_WORKER)
    except Exception:
        pass



def bridge_post(path: str, payload: dict, timeout: int = 30) -> dict:
    req = urllib.request.Request(
        BRIDGE + path,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def post_event(ev: dict) -> None:
    try:
        bridge_post("/events", ev, timeout=10)
    except Exception as exc:
        log(f"/events 게시 실패: {exc}", "warn")


PROXY_URL = "http://127.0.0.1:18081/v1/chat/completions"

# 261212-273 (keyring_2): 일 종류별 모델 라우팅.
# 이전에는 모든 일에 glm-5.3-flash 하나만 썼다. 153번 재기 실측(프록시 18081, 같은 한국어 질문 ·
# max_tokens 4000) 결과를 근거로 길(lane)마다 맞는 모델을 고정한다.
# 2차 실측(261212-273, 2026-12-12 23:5x, 코드 고치기 + 한국어 문서 3문장):
#   glm-5.3-flash  코드 1.7s 정답 · 문서 21.2s 301자  — 코드·문서 둘 다 됨
#   bolt-e4b       코드 0.6s 정답(짧게 잘림) · 문서 1.3s 146자  — 짧은 일에 최적
#   nano-omni-30b  코드 3.7s 정답 · 문서 5.7s 207자(내용 부정확)  — 1순위 폴백
#   kimi-k3.1-pro  코드 45s 타임아웃 → 120s 주면 56s 정답 · 문서 45s 타임아웃 — 정답은 맞지만 너무 느림
#   step-5-preview 코드 11.3s 정답 · 문서 15.2s 230자  — 마지막 폴백
#   ultra-550b     즉시 503 고정(0/6) — 쓸 수 없음. '연구' 길은 glm 이 대신 맡는다.
# 그래서 코드 길도 glm 을 1순위로 두고, kimi 는 폴백 사슬에만 남긴다(정답률은 좋고 속도만 느림).
LANE_MODELS = {
    "llm_doc":       "z-ai/glm-5.3-flash",       # 긴 한국어 문서·연구 정리
    "sandbox_patch": "z-ai/glm-5.3-flash",       # 코드 — 실측 1.7s 정답(kimi 는 56s)
    "ocr_excerpt":   "nvidia/nemotron-3.5-super-vl-120b-a12b",  # 짧은 발췌
    "flashcards":    "z-ai/glm-5.3-flash",  # 짧은 카드
}
DEFAULT_MODEL = "z-ai/glm-5.3-flash"
# 폴백 사슬 — 앞 모델이 실패(타임아웃·503·빈 응답)하면 다음으로 넘어간다. ultra-550b 는 503 고정이라 뺐다.
MODEL_FALLBACKS = ["z-ai/glm-5.3-flash",
                   "nvidia/nemotron-3.5-super-vl-120b-a12b",
                   "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
                   "stepfun-ai/step-5-preview"]
# 길별 호출 상한(초). kimi 폴백은 56s 까지 걸려서 코드 길 상한을 120s 로 둔다.
LANE_TIMEOUT = {"llm_doc": 150, "sandbox_patch": 120, "ocr_excerpt": 60, "flashcards": 60}
ACTIVE_LANE = ""  # main() 이 티켓을 집을 때 채운다.




def set_active_lane(lane: str) -> None:
    global ACTIVE_LANE
    ACTIVE_LANE = lane

def qb_module():
    """queue_board.py 를 모듈로 불러 폴더/frontmatter 규칙을 그대로 재사용."""
    spec = importlib.util.spec_from_file_location("queue_board", str(QB_PATH))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"queue_board.py 로드 실패: {QB_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def task_text(body: str) -> str:
    """티켓의 할 일 본문 — 진행 기록(- 2026-.. ) 줄은 지시가 아니므로 뺀다."""
    t = section(body, "할 일") or " ".join(body.split())[:1200]
    lines = [ln for ln in t.splitlines()
             if not re.match(r"^\s*-?\s*\d{4}-\d\d-\d\dT", ln)]
    return excerpt("\n".join(lines).strip(), 1500)


def strip_code_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n", "", t)
        t = re.sub(r"\n```\s*$", "", t)
    return t.strip()


def section(body: str, name: str) -> str:
    m = re.search(rf"^##\s*{re.escape(name)}[^\n]*\n(.*?)(?=^##\s|\Z)", body, re.S | re.M)
    return m.group(1).strip() if m else ""


def read_text(path: Path, cap: int = MAX_INPUT_CHARS) -> str:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"(읽기 실패: {exc})"
    if len(raw) > cap:
        return raw[:cap] + f"\n…(이하 생략, 전체 {len(raw)}자)"
    return raw


def excerpt(text: str, cap: int) -> str:
    return text if len(text) <= cap else text[:cap] + "…"


def human_size(n: float) -> str:
    for unit in ("B", "K", "M", "G", "T"):
        if n < 1024:
            return f"{int(n)}B" if unit == "B" else f"{n:.1f}{unit}"
        n = n / 1024
    return f"{n:.1f}P"

