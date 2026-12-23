#!/usr/bin/env python3
"""hermes_coordinator.py — 헤르메스 쪽 조율(감시자 대체). LLM 호출 0.

5분마다 도는 타이머(systemd user: hermes-coordinator.timer)로 돌며,
파일·상태·부하만 읽고 "놀고 있는 일꾼에게 맞는 대기 티켓 1건"을 골라
/events 로 알린다. 티켓을 직접 집거나 옮기지 않는다(선점은 일꾼 몫).

하는 일
  1) 대기열 보기: 백로그_큐/대기 · 진행중/<담당자> · 완료
  2) 일꾼 상태 파일 보기: ~/.hermes/worker_status/<일꾼>.json
     - "쉬는 중 한도"(limit_waiting) · "곧 쉬어요 95%"(near_limit) → 일 안 줌
     - 상태 파일이 10분 넘게 안 바뀜 → "모름" → 일 안 줌
  3) 부하 보기: uptime 1분 부하
     - 10 이상 → 헤르메스에게 일 안 줌
     - 15 이상 → 가벼운(tier != heavy) 일만 나눔
  4) 놀고 있는 일꾼 1명에게 맞는 대기 티켓 1건을 골라 POST /events
     {"source":"hermes","status":"doing","to":"<담당자>","task":"[ID] 제목","summary":"..."}
  5) 중복 방지
     - 같은 티켓을 같은 일꾼에게 30분 안에 다시 주지 않음(상태 파일 기록)
     - 티켓에 resume_after 가 있으면 그 전에는 주지 않음
     - 이미 일감(진행중 티켓·working 상태·30분 내 doing 알림)이 있는 일꾼에겐 안 줌
     - 음악앱(music.html) 티켓은 한 번에 한 명에게만

일 배분 방침 (지우님)
  - 피클2·키링2: 일을 많이 (무거운 일 포함)
  - 피클1·뮤즈: 조율 위주 → 티켓 안 줌 (뮤즈는 지우님이 직접)
  - 키링1: 가벼운 일 + 중간 일
  - 헤르메스: 무료. 부하 낮으면 많이. 문서·정리·리서치만(코드 일은 안 줌)

사용)
  python3 ~/.hermes/scripts/hermes_coordinator.py --dry-run   # 판정만, /events 안 쏨
  python3 ~/.hermes/scripts/hermes_coordinator.py             # 1회
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
QUEUE_ROOT = Path(os.environ.get("HC_QUEUE_ROOT")
                  or "/home/fred9303/.hermes/local_queue/백로그_큐")
STATUS_DIR = Path(os.environ.get("HC_STATUS_DIR") or (HOME / ".hermes" / "worker_status"))
STATE_PATH = Path(os.environ.get("HC_STATE_PATH") or (HOME / ".hermes" / "state" / "hermes_coordinator.json"))
LOG_PATH = Path(os.environ.get("HC_LOG_PATH") or (HOME / ".hermes" / "logs" / "hermes_coordinator.log"))
EVENTS_URL = os.environ.get("HC_EVENTS_URL") or "http://127.0.0.1:8090/events"
EVENTS_JSONL = Path(os.environ.get("HC_EVENTS_JSONL")
                    or "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
QB_PATH = HOME / ".hermes" / "scripts" / "queue_board.py"
DRY = False   # --dry-run 이면 True → /events 안 쏘고 상태 파일도 안 씀

KST = timezone(timedelta(hours=9))

WORKERS = ["keyring_2", "pickle_2", "keyring", "hermes", "pickle"]
# 일 배분 가중치(작을수록 먼저 고름) — 피클2·키링2에게 먼저
WORKER_ORDER = ["pickle_2", "keyring_2", "keyring", "hermes"]
# 티켓을 절대 안 주는 일꾼
NO_TICKET = {"pickle", "muse"}

STATUS_STALE_MIN = 10      # 상태 파일이 이보다 오래되면 "모름" → 일 안 줌
SILENT_LIMIT_MIN = 60      # 60분 이상 무응답(한도 추정) 일꾼은 자동 우회 배정
BUSY_EVENT_MIN = 30        # 이 안에 doing/running 알림 받은 일꾼은 바쁨
SAME_TICKET_MIN = 30       # 같은 티켓을 같은 일꾼에게 다시 주지 않는 시간
DEDUPE_KEEP_H = 6          # 상태 파일에 남기는 배정 기록 보관 시간

LOAD_NO_HERMES = 10.0
LOAD_LIGHT_ONLY = 15.0

HEAVY_WORKERS = {"pickle_2", "keyring_2"}          # 무거운 일 가능
LIGHT_WORKERS = {"keyring"}                         # 가벼운·중간 일만
DOC_WORKERS = {"hermes"}                            # 문서·정리·리서치만

DOC_RE = re.compile(r"문서|정리|리서치|요약|발췌|인덱스|브리프|대조|교차|통합|검수|점검|목록|분류|리포트|보고서")
CODE_RE = re.compile(r"코드|구현|패치|server\.py|study\.html|music\.html|collab\.html|리팩터|마이그레이션|설치|배포|systemd|docker|재시작|삭제")
MUSIC_RE = re.compile(r"music\.html|음악앱|음악 앱")

FM = re.compile(r"^---\n(.*?)\n---\n", re.S)


def now() -> datetime:
    return datetime.now(KST)


def iso() -> str:
    return now().replace(microsecond=0).isoformat()


def log(msg: str) -> None:
    line = f"{iso()} {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def parse_ts(text) -> datetime | None:
    if not text:
        return None
    s = str(text).strip().strip('"')
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            dt = datetime.strptime(s[:19] if fmt.endswith("%z") else s, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=KST)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=KST)
    except ValueError:
        return None


def parse_fm(path: Path) -> tuple[dict, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return {}, ""
    m = FM.match(text)
    meta, body = {}, text
    if m:
        for line in m.group(1).splitlines():
            if ":" not in line or line.strip().startswith("#"):
                continue
            k, v = line.split(":", 1)
            v = v.split("#")[0].strip().strip('"')
            meta[k.strip()] = v
        body = text[m.end():]
    return meta, body


def prio(meta: dict) -> int:
    raw = str(meta.get("prio") or meta.get("priority") or "50").strip().lower()
    table = {"urgent": 0, "highest": 0, "critical": 0, "high": 1, "상": 1,
             "normal": 5, "medium": 5, "보통": 5, "low": 9, "하": 9}
    try:
        return int(float(raw))
    except ValueError:
        return table.get(raw, 50)


# ---------------------------------------------------------------- 토큰
def bridge_token() -> str:
    tok = os.environ.get("HERMES_BRIDGE_TOKEN", "").strip()
    if tok:
        return tok
    try:
        text = QB_PATH.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^TOKEN\s*=\s*["\']([^"\']+)["\']', text, re.M)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def post_event(ev: dict) -> bool:
    # 261213-48: same-notification dedup
    try:
        from notify_dedup import should_send
        _ok, _ = should_send("hermes_coordinator", str(ev.get("to") or ""),
                             str(ev.get("task") or ""), str(ev.get("summary") or ""))
        if not _ok:
            return True
    except Exception as _e:
        log("[dedup] %s" % _e)
    tok = bridge_token()
    if not tok:
        log("[warn] 브리지 토큰을 못 찾음 — /events 게시 생략")
        return False
    req = urllib.request.Request(
        EVENTS_URL, data=json.dumps(ev, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read(200)
        return True
    except Exception as exc:
        log(f"[warn] /events 게시 실패: {exc}")
        return False


# ---------------------------------------------------------------- 읽기
def load1() -> float:
    try:
        return float(os.getloadavg()[0])
    except Exception:
        return 0.0


def worker_status(name: str) -> dict:
    """상태 파일 + 판정: {"state": idle|busy|rest|unknown, "why": ...}"""
    p = STATUS_DIR / f"{name}.json"
    out = {"state": "unknown", "why": "상태 파일 없음", "raw": {}}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return out
    out["raw"] = d
    st = str(d.get("status") or "").lower()
    upd = parse_ts(d.get("updated_at"))
    age = (now() - upd).total_seconds() / 60 if upd else 999
    if age > STATUS_STALE_MIN:
        out.update(state="unknown", why=f"상태 파일 {int(age)}분째 그대로(모름)")
        return out
    if st in ("limit_waiting", "near_limit"):
        out.update(state="rest", why=f"{st} (한도)")
    elif st == "working":
        out.update(state="busy", why=f"working · {d.get('ticket') or ''}".strip())
    elif st == "resting":
        out.update(state="rest", why="resting (기록 없이 오래 조용)")  # 261214-07
    elif st in ("idle", "quiet"):
        out.update(state="idle", why=st)
    else:
        out.update(state="unknown", why=f"상태 '{st}' 모름")
    return out


def held_ticket(name: str) -> str | None:
    d = QUEUE_ROOT / "진행중" / name
    if not d.is_dir():
        return None
    for p in sorted(d.glob("*.md")):
        if p.is_file():
            return p.stem
    return None


def recent_doing(worker: str, minutes: int = BUSY_EVENT_MIN) -> str | None:
    """그 일꾼에게 최근에 간 doing/running 알림이 있으면 요약을 돌려줌.
    그 뒤에 그 일꾼이 done 을 스스로 알렸으면 이미 끝난 것이라 안 바쁨으로 봄."""
    if not EVENTS_JSONL.exists():
        return None
    cutoff = now() - timedelta(minutes=minutes)
    try:
        lines = EVENTS_JSONL.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
    except Exception:
        return None
    done_seen = False
    for line in reversed(lines):     # 최신 → 과거
        try:
            ev = json.loads(line)
        except Exception:
            continue
        st = str(ev.get("status") or "").lower()
        ts = parse_ts(ev.get("ts"))
        # 그 일꾼이 스스로 끝냈다고 알린 게 있으면 그보다 앞선 배정은 무효
        if str(ev.get("source") or "") == worker and st in ("done", "complete", "completed", "failed"):
            done_seen = True
            continue
        if str(ev.get("to") or "") != worker:
            continue
        if st not in ("doing", "running", "working"):
            continue
        if ts is not None and ts < cutoff:
            return None
        if done_seen:
            return None
        return str(ev.get("task") or ev.get("summary") or "")[:80]
    return None


def assigned_recently(worker: str, st: dict) -> str | None:
    """내가(헤르메스) 30분 안에 이 일꾼에게 티켓을 줬고, 아직 done 알림이 없으면 바쁨."""
    for tid, rec in (st.get("assignments") or {}).items():
        rec = rec or {}
        if rec.get("worker") != worker:
            continue
        ts = parse_ts(rec.get("ts"))
        if ts is None or (now() - ts) >= timedelta(minutes=BUSY_EVENT_MIN):
            continue
        if done_after(worker, ts):
            continue
        return f"30분 안에 배정함: {tid}"
    return None


def done_after(worker: str, since: datetime) -> bool:
    if not EVENTS_JSONL.exists():
        return False
    try:
        lines = EVENTS_JSONL.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
    except Exception:
        return False
    for line in reversed(lines):
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if str(ev.get("source") or "") != worker:
            continue
        if str(ev.get("status") or "").lower() not in ("done", "complete", "completed", "failed"):
            continue
        ts = parse_ts(ev.get("ts"))
        if ts is not None and ts >= since:
            return True
    return False


def silent_limit_reason(name: str, stt: dict) -> str | None:
    "60분 이상 실제 활동/응답이 없는 일꾼은 한도 소진으로 추정해 우회한다."
    raw = stt.get("raw") or {}
    la = parse_ts(raw.get("last_activity_at"))
    if la:
        age = (now() - la).total_seconds() / 60
        if age >= SILENT_LIMIT_MIN:
            return f"60분+ 무응답(한도 추정 · {int(age)}분)"
    if str(raw.get("source") or "").lower() == "watcher" or str(raw.get("status") or "").lower() == "quiet":
        if EVENTS_JSONL.exists():
            try:
                lines = EVENTS_JSONL.read_text(encoding="utf-8", errors="replace").splitlines()[-1000:]
            except Exception:
                lines = []
            for line in reversed(lines):
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if str(ev.get("source") or "").strip().lower() == name:
                    ts = parse_ts(ev.get("ts"))
                    if ts:
                        age = (now() - ts).total_seconds() / 60
                        if age >= SILENT_LIMIT_MIN:
                            return f"60분+ 무응답(한도 추정 · {int(age)}분)"
                    break
    return None


def busy_worker(name: str, st: dict | None = None) -> str | None:
    """바쁜 이유. 아니면 None."""
    stt = worker_status(name)
    if stt["state"] in ("busy", "rest", "unknown"):
        return stt["why"]
    slr = silent_limit_reason(name, stt)
    if slr:
        return slr
    tid = held_ticket(name)
    if tid:
        return f"진행중 티켓 {tid}"
    ev = recent_doing(name)
    if ev:
        return f"최근 알림 받음: {ev}"
    if st is not None:
        asg = assigned_recently(name, st)
        if asg:
            return asg
    return None


# ---------------------------------------------------------------- 티켓
def pending_tickets() -> list[tuple[Path, dict, str]]:
    d = QUEUE_ROOT / "대기"
    out = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.md")):
        if not p.is_file():
            continue
        meta, body = parse_fm(p)
        out.append((p, meta, body))
    return out


def active_tickets() -> list[tuple[Path, dict, str]]:
    out = []
    base = QUEUE_ROOT / "진행중"
    if base.is_dir():
        for who in sorted(base.iterdir()):
            if who.is_dir():
                for p in sorted(who.glob("*.md")):
                    meta, body = parse_fm(p)
                    out.append((p, meta, body))
    return out


def usable_ticket(p: Path, meta: dict) -> str | None:
    """쓸 수 없으면 이유, 쓸 수 있으면 None."""
    owner = str(meta.get("owner") or "").strip().lower()
    if p.name.startswith("muse_"):
        return "muse 티켓"
    if owner == "muse":
        return "muse 티켓"
    if str(meta.get("status") or "").strip() == "보류":
        return "보류"
    if owner not in ("any", "", "hermes", "keyring", "keyring_2", "pickle_2"):
        return f"owner {owner}"
    return None


def resume_blocked(meta: dict) -> str | None:
    raw = meta.get("resume_after")
    dt = parse_ts(raw)
    if dt is not None and dt > now():
        return f"resume_after {dt:%Y-%m-%d %H:%M}"
    return None


def title_of(p: Path, meta: dict) -> str:
    t = str(meta.get("title") or "").strip()
    if t:
        return t
    name = p.stem
    m = re.match(r"^[0-9A-Za-z\-]+_(.+)$", name)
    return (m.group(1) if m else name).replace("_", " ")


def ticket_text(p: Path, meta: dict, body: str) -> str:
    return f"{title_of(p, meta)} {meta.get('target','')} {body[:600]}"


def fit(worker: str, meta: dict, text: str, load: float) -> str | None:
    """이 일꾼에게 맞는 티켓인지. 안 맞으면 이유, 맞으면 None."""
    heavy = str(meta.get("tier") or "").strip().lower() == "heavy"
    if load >= LOAD_LIGHT_ONLY and heavy:
        return "부하 높음(15+) → 무거운 일 제외"
    if worker == "hermes":
        if load >= LOAD_NO_HERMES:
            return "부하 10+ → 헤르메스 제외"
        if heavy:
            return "헤르메스는 무거운 일 제외"
        if CODE_RE.search(text):
            return "헤르메스는 코드 일 제외"
        if not DOC_RE.search(text):
            return "헤르메스는 문서·정리·리서치만"
    elif worker == "keyring":
        if heavy:
            return "키링1은 무거운 일 제외(가벼운·중간만)"
    elif worker in HEAVY_WORKERS:
        pass
    else:
        return f"{worker}에게는 티켓 안 줌"
    return None


# ---------------------------------------------------------------- 상태 파일
def load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATE_PATH)
    except Exception as exc:
        log(f"[warn] 상태 파일 저장 실패: {exc}")


def prune_assignments(st: dict) -> dict:
    keep = {}
    cutoff = now() - timedelta(hours=DEDUPE_KEEP_H)
    for tid, rec in (st.get("assignments") or {}).items():
        ts = parse_ts((rec or {}).get("ts"))
        if ts is not None and ts >= cutoff:
            keep[tid] = rec
    st["assignments"] = keep
    return st


def recently_given(tid: str, st: dict) -> bool:
    """같은 티켓을 30분 안에 누구에게든 이미 줬으면 True (두 번 나눠주기 방지).
    티켓이 그 사이 진행중/완료로 옮겨졌으면 대기 목록에 없으므로 여기 안 옴."""
    rec = (st.get("assignments") or {}).get(tid) or {}
    ts = parse_ts(rec.get("ts"))
    if ts is None:
        return False
    return (now() - ts) < timedelta(minutes=SAME_TICKET_MIN)


def music_busy() -> str | None:
    """음악앱 티켓을 이미 들고 있는 사람."""
    for p, meta, body in active_tickets():
        if MUSIC_RE.search(f"{title_of(p, meta)} {p.name}"):
            return p.parent.name
    return None


# ---------------------------------------------------------------- 본체
def decide_assignment(load: float, st: dict):
    """(worker, cand) 또는 (None, reasons). 부작용 없음."""
    statuses = {w: worker_status(w) for w in WORKERS}
    busy = {}
    for w in WORKERS:
        if w in NO_TICKET:
            continue
        why = busy_worker(w, st)
        if why:
            busy[w] = why

    cands = []
    for p, meta, body in pending_tickets():
        if usable_ticket(p, meta):
            continue
        if resume_blocked(meta):
            continue
        cands.append({"path": p, "meta": meta,
                      "text": ticket_text(p, meta, body),
                      "id": str(meta.get("id") or p.stem.split("_")[0]),
                      "title": title_of(p, meta),
                      "prio": prio(meta),
                      "heavy": str(meta.get("tier") or "").lower() == "heavy"})
    cands.sort(key=lambda c: (c["prio"], c["id"]))

    music_holder = music_busy()
    reasons = []
    for w in WORKER_ORDER:
        if w in busy:
            reasons.append(f"{w}: {busy[w]}")
            continue
        for c in cands:
            if recently_given(c["id"], st):
                continue
            if music_holder and MUSIC_RE.search(c["text"]) and music_holder != w:
                continue
            if fit(w, c["meta"], c["text"], load):
                continue
            return w, c
        reasons.append(f"{w}: 맞는 티켓 없음")
    return None, reasons


def run_once(dry: bool) -> int:
    st = prune_assignments(load_state())
    load = load1()
    statuses = {w: worker_status(w) for w in WORKERS}
    log("주기 시작 · load=%.2f · " % load +
        " · ".join(f"{w}={statuses[w]['state']}" for w in WORKERS))

    w, c = decide_assignment(load, st)
    if w is None:
        log("배정 없음 — " + " | ".join(c))
        if not dry:
            st["last_run"] = iso()
            st["last_result"] = "배정 없음"
            save_state(st)
        return 0

    ev = {
        "source": "hermes",
        "to": w,
        "status": "doing",
        "task": f"[{c['id']}] {c['title']}",
        "summary": (f"헤르메스 -> {w}: [{c['id']}] {c['title']} 를 가져가세요. "
                    f"(우선순위 {c['prio']} · 부하 {load:.1f} · 헤르메스 조율)"),
    }
    if dry:
        log(f"[dry-run] 배정 예정 → {w} · {c['id']} {c['title']} · load={load:.2f}")
        print(json.dumps(ev, ensure_ascii=False))
        return 0
    ok = post_event(ev)
    st.setdefault("assignments", {})[c["id"]] = {"worker": w, "ts": iso(),
                                                "title": c["title"], "posted": ok}
    st["last_run"] = iso()
    st["last_result"] = f"{w} ← {c['id']} ({'게시' if ok else '게시 실패'})"
    st["load1"] = load
    save_state(st)
    log(f"배정 → {w} · {c['id']} {c['title']} · /events {'ok' if ok else 'fail'}")
    return 0


def _self_test() -> int:
    """임시 폴더로 규칙만 검사한다. 실제 큐·상태 파일은 안 건드림."""
    global QUEUE_ROOT, STATUS_DIR, STATE_PATH, EVENTS_JSONL, EVENTS_URL
    import tempfile

    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond

    def mk_ticket(root, name, **fm):
        d = root / "대기"
        d.mkdir(parents=True, exist_ok=True)
        lines = "".join(f'{k}: "{v}"\n' for k, v in fm.items())
        (d / name).write_text(f"---\n{lines}---\n\n## 작업 지시\n{fm.get('body','')}\n",
                              encoding="utf-8")

    def mk_status(sdir, worker, status, minutes_ago=0, ticket=None):
        sdir.mkdir(parents=True, exist_ok=True)
        ts = (now() - timedelta(minutes=minutes_ago)).replace(microsecond=0).isoformat()
        (sdir / f"{worker}.json").write_text(json.dumps(
            {"worker": worker, "status": status, "ticket": ticket,
             "updated_at": ts, "last_seen": ts}, ensure_ascii=False), encoding="utf-8")

    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        root, sdir, evpath = t / "queue", t / "status", t / "events.jsonl"
        QUEUE_ROOT, STATUS_DIR, EVENTS_JSONL = root, sdir, evpath
        STATE_PATH = t / "state.json"
        EVENTS_URL = "http://127.0.0.1:1/none"   # 테스트에서는 절대 안 쏨
        (root / "진행중").mkdir(parents=True)
        for w in WORKERS:
            (root / "진행중" / w).mkdir(parents=True, exist_ok=True)
        evpath.write_text("", encoding="utf-8")

        # 1) 전부 놀고 있으면 피클2가 먼저, 우선순위 낮은 숫자 티켓
        for w in ("pickle_2", "keyring_2", "keyring", "hermes"):
            mk_status(sdir, w, "idle", 1)
        mk_ticket(root, "261212-70_문서_요약.md", id="261212-70", title="문서 요약",
                  owner="any", prio="5", tier="normal")
        mk_ticket(root, "261212-71_코드_패치.md", id="261212-71", title="코드 패치",
                  owner="any", prio="1", tier="heavy")
        w, c = decide_assignment(0.5, {})
        check("놀고 있으면 피클2가 우선순위 1번 티켓을 받음",
              w == "pickle_2" and c["id"] == "261212-71")

        # 2) 피클2가 쉬는 중이면 다음(키링2)
        mk_status(sdir, "pickle_2", "limit_waiting", 1)
        w, c = decide_assignment(0.5, {})
        check("피클2가 한도로 쉬는 중이면 키링2가 받음",
              w == "keyring_2" and c["id"] == "261212-71")

        # 3) 피클2·키링2 다 쉬면 키링1은 가벼운 일만
        mk_status(sdir, "keyring_2", "near_limit", 1)
        w, c = decide_assignment(0.5, {})
        check("무거운 일은 키링1에게 안 감(가벼운 티켓으로)",
              w == "keyring" and c["id"] == "261212-70")

        # 4) 상태 파일이 10분 넘게 그대로면 모름 → 안 줌
        for w2 in ("pickle_2", "keyring_2", "keyring", "hermes"):
            mk_status(sdir, w2, "idle", 40)
        w, c = decide_assignment(0.5, {})
        check("상태 파일이 10분 넘게 그대로면 아무도 못 받음", w is None)

        # 5) 부하 10 이상이면 헤르메스 제외, 15 이상이면 무거운 일 제외
        check("부하 10+ → 헤르메스 제외", fit("hermes", {}, "문서 정리", 10.5) is not None)
        check("부하 15+ → 무거운 일 제외", fit("keyring_2", {"tier": "heavy"}, "코드", 15.5) is not None)
        check("부하 15+ → 가벼운 일은 가능", fit("keyring_2", {"tier": "normal"}, "문서", 15.5) is None)

        # 6) 헤르메스는 문서·정리만, 코드 일은 안 감
        check("헤르메스에 코드 일 안 줌", fit("hermes", {}, "server.py 패치", 1.0) is not None)
        check("헤르메스에 문서 정리 줌", fit("hermes", {}, "문서 정리 요약", 1.0) is None)

        # 7) resume_after 가 안 지났으면 못 가져감
        for w2 in ("pickle_2", "keyring_2", "keyring", "hermes"):
            mk_status(sdir, w2, "idle", 1)
        future = (now() + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
        mk_ticket(root, "261212-72_한도대기.md", id="261212-72", title="한도 대기",
                  owner="any", prio="0", tier="normal", resume_after=future)
        w, c = decide_assignment(0.5, {})
        check("resume_after 전 티켓은 안 줌", c["id"] != "261212-72")

        # 8) 같은 티켓을 같은 일꾼에게 30분 안에 다시 안 줌
        st = {"assignments": {"261212-71": {"worker": "pickle_2", "ts": iso()}}}
        w, c = decide_assignment(0.5, st)
        check("30분 안에 같은 티켓은 누구에게도 다시 안 줌", c["id"] != "261212-71")
        old = (now() - timedelta(minutes=45)).replace(microsecond=0).isoformat()
        st = {"assignments": {"261212-71": {"worker": "pickle_2", "ts": old}}}
        w, c = decide_assignment(0.5, st)
        check("30분 지나면 다시 줄 수 있음", c["id"] == "261212-71")

        # 9) 진행중 티켓을 들고 있으면 바쁨
        (root / "진행중" / "pickle_2" / "261212-66_테스트.md").write_text(
            '---\nid: "261212-66"\n---\n', encoding="utf-8")
        mk_status(sdir, "pickle_2", "idle", 1)
        check("진행중 티켓 들고 있으면 바쁨", busy_worker("pickle_2") is not None)
        (root / "진행중" / "pickle_2" / "261212-66_테스트.md").unlink()

        # 10) 최근 doing 알림을 받은 일꾼은 바쁨
        evpath.write_text(json.dumps({"source": "hermes", "to": "keyring_2",
                                      "status": "doing", "task": "[X] 일",
                                      "ts": iso()}, ensure_ascii=False) + "\n",
                          encoding="utf-8")
        check("최근 doing 알림 받은 일꾼은 바쁨", busy_worker("keyring_2") is not None)
        evpath.write_text(json.dumps({"source": "hermes", "to": "keyring_2",
                                      "status": "doing", "task": "[X] 일",
                                      "ts": (now() - timedelta(minutes=90)).replace(microsecond=0).isoformat()},
                                     ensure_ascii=False) + "\n", encoding="utf-8")
        check("90분 전 doing 알림은 바쁨으로 안 봄", busy_worker("keyring_2") is None)

        # 11) muse 티켓·보류 티켓은 안 집음
        mk_ticket(root, "muse_261212-80.md", id="261212-80", title="뮤즈", owner="any", prio="0")
        mk_ticket(root, "261212-81_보류.md", id="261212-81", title="보류", owner="any",
                  prio="0", status="보류")
        for w2 in ("pickle_2", "keyring_2", "keyring", "hermes"):
            mk_status(sdir, w2, "idle", 1)
        w, c = decide_assignment(0.5, {})
        check("muse·보류 티켓은 안 집음", w is not None and c["id"] not in ("261212-80", "261212-81"))

        # 12) 음악앱 티켓은 한 번에 한 명에게만
        (root / "진행중" / "keyring" / "261212-56_music.md").write_text(
            '---\nid: "261212-56"\ntitle: "음악앱 가수검색"\n---\n', encoding="utf-8")
        mk_ticket(root, "261212-82_music.html_음악앱_수정.md", id="261212-82",
                  title="music.html 음악앱 수정", owner="any", prio="0", tier="normal")
        w, c = decide_assignment(0.5, {})
        check("음악앱 티켓은 다른 일꾼에게 안 줌", w is None or c["id"] != "261212-82")

        # 13) 티켓 제목·번호 읽기
        p = root / "대기" / "261212-71_코드_패치.md"
        meta, _ = parse_fm(p)
        check("제목을 frontmatter 에서 읽음", title_of(p, meta) == "코드 패치")

        # 19) 60분+ 무응답(한도 추정) 일꾼은 자동 우회 배정
        mk_status(sdir, "pickle_2", "idle", 1)
        p2f = sdir / "pickle_2.json"
        p2d = json.loads(p2f.read_text(encoding="utf-8"))
        p2d["source"] = "watcher"
        p2d["last_activity_at"] = (now() - timedelta(minutes=75)).isoformat()
        p2f.write_text(json.dumps(p2d), encoding="utf-8")
        mk_status(sdir, "keyring_2", "idle", 1)
        w, c = decide_assignment(0.5, {})
        check("60분+ 무응답(한도 추정) 일꾼은 자동 우회해 다음 일꾼에게 배정", w == "keyring_2")

    print("SELF-TEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _self_test()
    try:
        return run_once(a.dry_run)
    except Exception as exc:
        import traceback
        log(f"[error] {exc}\n{__import__('err_squeeze').tb3(traceback.format_exc())}")
        return 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
