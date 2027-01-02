#!/usr/bin/env python3
"""자율 발굴 루프 (261216-59) — 하루 두 번, 무지시로 개선 후보를 찾아 교차검토 후 티켓화.

흐름
  1) 신호 모으기: 큐 숫자(improvement_scan) + 최근 실패/교훈(qlog) + 보류·제안함 적체.
  2) 4분면 분류: 긴급중요 · 중요여유 · 긴급단순 · 나중에.
  3) 후보 문장 쓰기(무토큰 규칙). 제안함 기존 제목과 유사도로 중복 제거.
  4) AI 2인 교차검토: 로컬 LLM 프록시(127.0.0.1:18081)의 서로 다른 모델 2개에게
     "이 후보가 지금 티켓으로 만들 만한가?" 를 각각 묻고 **둘 다 찬성**일 때만 통과.
  5) 안전선 검사: 돈·삭제·보안·큰구조·외부발송 낱말이 있으면 자동 티켓 금지 → 제안함에만 남김.
  6) 통과한 것은 queue_board.py add --approved 로 티켓을 만들고, 1줄 요약을
     ~/.hermes/state/auto_discovery_last.json 에 남기고 브리지 /events 로 한 줄 알린다.

쓰는 법
  python3 auto_discovery_loop.py --dry-run     # 아무것도 쓰지 않고 판정만 출력
  python3 auto_discovery_loop.py               # 실제 실행(회차당 자동 티켓 최대 2건)
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
QUEUE = os.path.join(SHARE, "백로그_큐")
PROPOSALS = os.path.join(QUEUE, "제안함")
STATE = os.path.join(HERMES, "state", "auto_discovery_last.json")
DASH_JSON = os.path.join(HERMES, "services", "runtime", "dashboard", "auto_discovery_status.json")
SEEN = os.path.join(HERMES, "state", "auto_discovery_seen.json")
SCAN = os.path.join(SHARE, "improvement_scan.py")
QBOARD = os.path.join(HERMES, "scripts", "queue_board.py")
LLM = "http://127.0.0.1:18081/v1/chat/completions"
MODELS = ("nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning")
# 261227-156: 직접 게시는 queue_board_notify.post_event 정본으로 교체 (실패 시 Redis 폴백)
KST = timezone(timedelta(hours=9))

MAX_AUTO_TICKETS = 1          # 회차당 자동 티켓 상한(기본·롤백 시 유지)
AUTO_TICKET_5GATES_FLAG = "AUTO_TICKET_5GATES_V1"
MAX_AUTO_TICKETS_DAILY = 50   # 5대 게이트 통과 시 일일 상한
MAX_AUTO_TICKETS_BATCH = 20   # 5대 게이트 통과 시 회차 배치 상한
MAX_AUTO_TICKETS_BRAKE = 150  # 전체 열린 큐 브레이크 상한
DEDUP_JACCARD = 0.50          # 제안함 제목과 이보다 비슷하면 이미 있는 후보

# 자동 티켓 금지 낱말(돈·삭제·보안·큰 구조·외부 발송)
DANGER = re.compile(
    r"(삭제|지우(?!님)|돈|결제|과금|유료|구독|환불|송금|이체|비밀번호|토큰|키\s*발급|"
    r"인증|권한|방화벽|포트\s*개방|외부\s*발송|메일\s*발송|문자\s*발송|"
    r"DB\s*스키마|마이그레이션|전체\s*이관|아키텍처\s*재설계|서비스\s*신설)")

STOP = set("그리고 그러나 하지만 이거 저거 이것 무엇 어디 언제 왜 어떻게 우리 지금 그냥 좀 더 잘 안 못 "
           "파일 앱 티켓 기록 문제 확인 방법 결과 과정 원인".split())


def now_str():
    return datetime.now(KST).isoformat(timespec="seconds")


def toks(s):
    # 숫자는 매 회차 바뀌므로 지운다(같은 후보가 '35개'→'36개'로 새 글처럼 보이던 중복 원인)
    s2 = re.sub(r"\d+", "", (s or "").lower())
    ws = re.findall(r"[가-힣]{2,}|[A-Za-z_][A-Za-z0-9_.]{2,}", s2)
    return {w for w in ws if w not in STOP}


def jac(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def run_scan():
    """improvement_scan.py 를 돌려 숫자 신호를 받는다(무토큰)."""
    try:
        r = subprocess.run([sys.executable, SCAN], capture_output=True, text=True, timeout=40)
        return json.loads((r.stdout or "").strip().splitlines()[-1])
    except Exception:
        return {}


def proposal_titles():
    """제안함 파일의 frontmatter title 을 읽어 제목 토큰을 돌려준다(파일이름만 보면 중복을 못 잡는다)."""
    out = []
    try:
        for n in os.listdir(PROPOSALS):
            if not n.endswith(".md"):
                continue
            title = n[:-3].replace("_", " ")
            try:
                with open(os.path.join(PROPOSALS, n), encoding="utf-8", errors="ignore") as f:
                    head = f.read(1200)
                m = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
                if m:
                    title = m.group(1)
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            out.append((n[:-3], toks(title)))
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return out


def existing_auto_ticket_titles():
    """대기·진행중·완료에 이미 있는 티켓 제목(중복 생성 방지).

    270102-DISCOVERY-01: 완료 티켓 제목도 검사 대상에 넣는다(롤백 AUTO_DISCOVERY_DEDUP_DONE_V1=0).

    270101: 파일명(잘려 쓴 이름) 대신 머리말 `title:` 을 먼저 읽는다 — 같은 제목의
    대기/ 티켓이 이미 있는데 파일명만 달라 중복으로 쌓이던 구멍을 막는다.
    """
    out = []
    _subs = ("대기", "진행중")
    if os.getenv("AUTO_DISCOVERY_DEDUP_DONE_V1", "1").strip() != "0":
        _subs = ("대기", "진행중", "완료")
    for sub in _subs:
        base = os.path.join(QUEUE, sub)
        for root, _dirs, files in os.walk(base):
            for n in files:
                if not n.endswith(".md"):
                    continue
                title = n[:-3].replace("_", " ")
                try:
                    with open(os.path.join(root, n), encoding="utf-8", errors="ignore") as f:
                        head = f.read(1500)
                    m = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
                    if m:
                        title = m.group(1)
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
                out.append(toks(title))
    return out


def recent_lessons(days=3, limit=40):
    """조사기록(qlog)에서 최근 5-Why 실패·함정을 읽는다(있으면)."""
    try:
        import sqlite3
        db = os.path.join(HERMES, "investigation_log.db")
        if not os.path.exists(db):
            return []
        c = sqlite3.connect(db, timeout=10)
        cut = (datetime.now(KST) - timedelta(days=days)).strftime("%Y-%m-%d")
        rows = c.execute(
            "SELECT id, question FROM entries WHERE created >= ? AND COALESCE(status,'')!='dup' "
            "ORDER BY uses DESC, id DESC LIMIT ?", (cut, limit)).fetchall()
        return [r[1] for r in rows]
    except Exception:
        return []


def build_candidates(scan, lessons):
    """숫자 신호 → 4분면 후보(규칙 기반, 토큰 0)."""
    cands = []
    q = scan.get("대기", 0)
    hold = scan.get("보류", 0)
    hold_ready = scan.get("보류_ready_true", 0)
    prop = scan.get("제안함", 0)
    doing = scan.get("진행중", 0)
    empty = scan.get("진행중_빈폴더", 0)
    struct = scan.get("대기_구조", 0)

    if empty >= 15:
        cands.append(dict(kind="empty_folders", quad="긴급중요", score=90,
                          title="진행중 빈 폴더 %d개 정리 — 폴더만 남아 회수·집계가 흔들린다" % empty,
                          why="진행중 폴더 중 %d개가 티켓 0건(빈 폴더)이다. 폴더 수가 부풀어 회수·집계가 흔들린다." % empty,
                          act="진행중/*/ 빈 폴더에 README 한 줄(빈 폴더 안내)을 남기거나 queue_board normalize 로 정리"))
    if hold_ready >= 50:
        cands.append(dict(kind="hold_ready", quad="중요여유", score=70,
                          title="보류 %d건 중 ready=true %d건 — 다시 볼 날짜 지난 것부터 대기로" % (hold, hold_ready),
                          why="보류 %d건 중 %d건이 ready=true다. resume_after 가 지난 것은 대기로 돌려야 큐가 돈다." % (hold, hold_ready),
                          act="resume_after 지난 보류만 대기로 되돌리는 한 줄(지우님 지시 2026-12-14 규칙 그대로)"))
    if q >= 45 and struct >= 10:
        cands.append(dict(kind="struct_merge", quad="긴급단순", score=60,
                          title="대기 %d건 중 구조 티켓 %d건 — 대표 1건으로 묶어 줄이기" % (q, struct),
                          why="대기 %d건 중 %d건이 협업관제_큐구조다. 같은 파일을 다투는 티켓이 많다." % (q, struct),
                          act="같은 files: 를 가진 구조 티켓을 대표 1건으로 합친다(티켓 merge 규칙)"))
    if prop >= 25:
        cands.append(dict(kind="proposal_backlog", quad="나중에", score=40,
                          title="제안함 %d건 적체 — 오래된 것부터 오늘 하루 3건만 검토" % prop,
                          why="제안함 %d건이 쌓였다. 한 번에 다 보지 말고 가장 오래된 3건만." % prop,
                          act="제안함 가장 오래된 3건의 찬반 근거를 한 줄씩 적어 총괄팀에 넘김"))
    return cands


def llm_review(model, cand):
    """AI 교차검토 한 명분. 찬성/반대와 이유 한 줄."""
    prompt = (
        "너는 부산교통공사 근무표앱·공무 자동화를 만드는 팀의 검토자다.\n"
        "아래 개선 후보를 지금 티켓으로 만들 가치가 있는지 냉정하게 판단해라.\n"
        "규칙: 돈·삭제·보안·큰 구조 변경이면 반대. 근거가 숫자(건수)로 보이면 찬성.\n"
        "반드시 첫 줄에 '찬성' 또는 '반대' 한 낱말, 둘째 줄에 이유 30자 이내.\n\n"
        "제목: %s\n근거: %s\n할 일: %s\n4분면: %s\n" % (
            cand["title"], cand["why"], cand["act"], cand["quad"]))
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 700,
        "temperature": 0.1,
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(LLM, data=body, headers={"Content-Type": "application/json", "x-hermes-agent": "auto_discovery_loop"})
    if os.getenv("V02_USAGE_CONTEXT","1") != "0":
        from v02_usage_context import ticket
        _tid = ticket(job="discovery", item=json.dumps(cand, sort_keys=True, default=str))
        if _tid:
            req.add_header("x-hermes-ticket-id", _tid)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            res = json.loads(r.read().decode("utf-8", "replace"))
        msg = ((res.get("choices") or [{}])[0].get("message") or {})
        txt = (msg.get("content") or "").strip()
        if not txt:
            # 추론 모델은 content 가 비고 reasoning_content 에만 답이 올 때가 있다
            rc = (msg.get("reasoning_content") or "").strip()
            m2 = re.findall(r"(찬성|반대)", rc)
            if m2:
                txt = m2[-1]
            else:
                txt = ""
        yes = txt.lstrip().startswith("찬성")
        return {"model": model, "ok": True, "vote": "찬성" if yes else "반대",
                "note": txt.replace("\n", " ")[:80]}
    except Exception as e:
        return {"model": model, "ok": False, "vote": "", "note": str(e)[:60]}



# === [ZERO_PREFILTER_V1] LLM 교차검토 전 0원 사전 필터 (kr3 2026-12-22) ===
ZERO_PREFILTER_V1 = os.environ.get("ZERO_PREFILTER_V1", "1") not in ("0", "false", "False", "off", "")
ZERO_PREFILTER_JACCARD = 0.35   # 0.50(중복 스킵)보다 느슨: 비슷한 것도 LLM 안 보냄


def zero_prefilter(cand, seen_titles):
    """LLM 호출 전 0원 사전 필터. 사유 문자열 반환('' 이면 LLM 보낼 만함)."""
    if not ZERO_PREFILTER_V1:
        return ""
    t = toks(cand.get("title", ""))
    if len(t) < 3:
        return "제목 토큰 3개 미만(신호 약함)"
    for n, tt in seen_titles:
        if tt and jac(t, tt) >= ZERO_PREFILTER_JACCARD:
            return "이미 제안함·대기에 비슷한 제목(%s, %.2f)" % (n or "-", jac(t, tt))
    if not re.search(r"\d", cand.get("title", "") + cand.get("why", "")):
        return "숫자 근거 없음"
    return ""
# === /ZERO_PREFILTER_V1 ===

def write_proposal(cand, review):
    """제안함에 후보를 남긴다(항상). 파일 이름에 날짜·해시."""
    os.makedirs(PROPOSALS, exist_ok=True)
    h = hashlib.sha1(cand["title"].encode("utf-8")).hexdigest()[:8]
    fn = "%s_자율발굴_%s_%s.md" % (datetime.now(KST).strftime("%Y-%m-%d"), cand["quad"], h)
    path = os.path.join(PROPOSALS, fn)
    if os.path.exists(path):
        return path
    rv = " / ".join("%s:%s(%s)" % (r["model"].split("/")[-1], r["vote"] or "응답없음", r["note"]) for r in review)
    txt = (
        "---\nid: auto-discovery-%s\nowner: \"any\"\nprio: 2\nstatus: 제안\ntitle: \"%s\"\n"
        "ready: false\nsource: auto_discovery\ncreated: \"%s\"\n---\n\n"
        "# 자율 발굴 후보 (%s · %s)\n\n"
        "- **왜**: %s\n- **할 일**: %s\n- **AI 2인 교차검토**: %s\n- **안전선**: %s\n"
    ) % (h, cand["title"].replace('"', "'"), now_str(), cand["quad"], now_str(),
         cand["why"], cand["act"], rv,
         "위험 낱말 있음 → 자동 티켓 안 함(제안함에만)" if cand.get("danger") else "통과(돈·삭제·보안·큰구조 아님)")
    with open(path, "w", encoding="utf-8") as f:
        f.write(txt)
    return path


def make_ticket(cand):
    # 270102-KR1: 자동티켓 입구 동결(SCAN_AUTO_TICKET_V1=0) 중에는 티켓을 만들지 않고 제안함에만 남긴다.
    if os.environ.get("SCAN_AUTO_TICKET_V1", "1").strip() == "0":
        return "ticket_frozen(SCAN_AUTO_TICKET_V1=0) — 제안함에만 기록"
    r = subprocess.run([sys.executable, QBOARD, "add", "--title", cand["title"][:90],
                        "--priority", "2", "--size", "작음", "--owner", "any",
                        "--source", "auto_discovery", "--approved",
                        "--content", "%s\n\n- 왜: %s\n- 할 일: %s\n- AI 2인 교차검토 통과" % (
                            cand["title"], cand["why"], cand["act"])],
                       capture_output=True, text=True, timeout=60)
    return (r.stdout or r.stderr or "").strip()[-200:]


# ── 270101 지우님 지시(자율 해결 경로 최소 배선) ──────────────────────────────────
#   run_scan() 흐름이 후보를 제안함/대기로만 쌓아 "안전한 수정조차 손이 없다"는 구멍을 막는다.
#   새 데몬·DB·스위치 없음: 아래 allowlist(kind)에 있고, DANGER 낱말이 하나도 없고,
#   이미 있던 검증된 수리 함수(스크립트)가 있을 때만 그 함수를 그 자리에서 실행한다.
#   돈·삭제·보안·큰구조·외부발송 낱말이 있으면 절대 실행하지 않고 기존 5대 게이트 경로로 넘긴다.
#   실행에 실패하면 역시 기존 경로(제안함 → evaluate_five_gates → make_ticket)로 그대로 흘러간다.
#   같은 제목의 대기/ 티켓이 이미 있어도 중복으로 쌓지 않고 이 함수로 해결한다.
#   정지: 기존 ENV=0 또는 AUTO_DISCOVERY_V1=0, 미리보기: 기존 --dry-run. 되돌리기: 파일 백업 복원.
SAFE_AUTO_HANDLERS = {
    # kind → (기존 검증 수리 스크립트, 인자). 둘 다 새 코드가 아니라 이미 있던 함수다.
    #   empty_folders: queue_board_prune_empty.py — 완전히 빈 폴더(30분 경과·역할폴더/링크 제외)만 rmdir.
    #   hold_ready:    dep_unlock.py — 선행 완료·재개시각 경과 보류만 대기로 승격(백업 후, 삭제 없음).
    "empty_folders": ("queue_board_prune_empty.py", ["--min-age-min", "30"]),
    "hold_ready": ("dep_unlock.py", []),
}


def safe_auto_eligible(cand):
    """명백히 안전·가역·비위험(돈·삭제·보안·큰구조·외부발송 없음)이고 기존 수리 함수가 있는 후보만 True."""
    c = cand or {}
    if c.get("danger"):
        return False
    if str(c.get("kind") or "") not in SAFE_AUTO_HANDLERS:
        return False
    blob = " ".join(str(c.get(k) or "") for k in ("title", "why", "act"))
    return bool(blob.strip()) and not DANGER.search(blob)


def run_safe_auto(cand, *, dry_run=False):
    """안전 후보를 기존 검증 수리 함수로 바로 해결한다. 반환 {'ran','rc','script','note','kind'}."""
    kind = str((cand or {}).get("kind") or "")
    if not safe_auto_eligible(cand):
        return {"ran": False, "rc": None, "script": "", "kind": kind, "note": "not_eligible"}
    script, args = SAFE_AUTO_HANDLERS[kind]
    if dry_run:
        return {"ran": False, "rc": None, "script": script, "kind": kind, "note": "dry_run"}
    path = os.path.join(HERMES, "scripts", script)
    if not os.path.isfile(path):
        return {"ran": False, "rc": None, "script": script, "kind": kind, "note": "handler_missing"}
    try:
        r = subprocess.run([sys.executable, path, *args], capture_output=True, text=True, timeout=90)
        lines = (r.stdout or r.stderr or "").strip().splitlines()
        return {"ran": True, "rc": r.returncode, "script": script, "kind": kind,
                "note": (lines[-1] if lines else "")[:160]}
    except Exception as e:
        return {"ran": True, "rc": 1, "script": script, "kind": kind, "note": str(e)[:120]}


def notify(text):
    try:
        sys.path.insert(0, os.path.join(HERMES, "scripts"))
        from queue_board_notify import post_event  # 261227-156 정본 (Redis 폴백)
        ev = {"agent": "auto_discovery", "task": "자율 발굴 루프", "status": "note",
              "summary": text[:400]}
        return post_event(ev, quiet=True) is not None
    except Exception:
        return False


def _signals(rows, db, now):
    # Only fixed diagnostic actions leave this function. Never replay free-text input.
    day_prefix = now.strftime("%y%m%d")+"-"
    day = day_prefix+"%"
    start = now.replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
    issued = dict(db.execute("SELECT id,filename FROM tickets WHERE id LIKE ?",(day,)))
    tid_re = re.compile(r"^"+re.escape(day_prefix)+r"\d+$")
    auto_det_re = re.compile(r"(?:^|[\s/])auto_")
    first, first_auto = set(), set()
    for tid, det in db.execute(
        "SELECT ticket_id, group_concat(COALESCE(detail,''), '\n') FROM events "
        "GROUP BY ticket_id HAVING min(ts)>=? AND min(ts)<?",
        (start,start+86400)):
        if tid and tid_re.fullmatch(tid):
            first.add(tid)
            if auto_det_re.search(det or ""):
                first_auto.add(tid)
    auto = sum(os.path.basename(f or "").startswith("auto_") for f in issued.values())
    # Include first-seen actual auto ticket IDs whose creation source is no longer represented in tickets.
    auto += len(first_auto-issued.keys())
    groups, latest = {}, {}
    for r in rows:
        key = (r["model"],r["order_id"])
        if not all(isinstance(k,str) and k.strip() for k in key):
            raise ValueError("orphan receipt")
        if not r.get("ts"):
            groups.setdefault("undated",[]).append(hashlib.sha256(json.dumps(key).encode()).hexdigest())
            continue
        stamp = datetime.fromisoformat(r["ts"]).timestamp()
        if stamp > now.timestamp():
            continue
        if key not in latest or stamp >= latest[key][0]:
            latest[key] = stamp,r
    signals = {}
    for key,(stamp,r) in latest.items():
        if not all(type(r[k]) is int for k in ("rc","tests_passed","tests_total")):
            raise ValueError("invalid receipt counters")
        if r["rc"]==403:
            raise PermissionError("receipt")
        category = ("version" if r["sha_ok"] is not True else "execution" if r["rc"] else
                    "tests" if r["tests_total"]<=0 or r["tests_passed"]!=r["tests_total"] else "")
        ref = hashlib.sha256(json.dumps(key).encode()).hexdigest()
        rule = r.get("cause")
        if category=="version":
            category="drift"
        elif category and rule in _RULES:
            category = rule
        signals[ref] = [stamp,category]
        if category:
            groups.setdefault(category,[]).append(ref)
    for tid,expired in db.execute("""SELECT id,datetime(lease_until)<datetime(?,'unixepoch')
            FROM tickets WHERE status='진행중' AND id IS NOT NULL""",(now.timestamp(),)):
        if expired:
            groups.setdefault("lease",[]).append(tid)
    return groups, signals, len(issued.keys()|first), auto


def _remaining(item, signals, db, verified_at):
    if item["cause"]=="lease":
        rows = [db.execute("SELECT status FROM tickets WHERE id=?",(tid,)).fetchall()
                for tid in item["refs"]]
        return sum(r!=[("완료",)] for r in rows)
    return sum(ref not in signals or signals[ref][0]<=max(verified_at,item["created"]) or bool(signals[ref][1])
               for ref in item["refs"])


def _five_gates_on(env=None):
    """AUTO_TICKET_5GATES_V1 기본 0(기존 MAX_AUTO_TICKETS=1 100% 보존). =1이면 5대 게이트 통과 시 일 50건 허용."""
    src = os.environ if env is None else env
    if str(src.get("ENV", "1")).strip() == "0":
        return False
    return str(src.get(AUTO_TICKET_5GATES_FLAG, "0")).strip().lower() in ("1", "true", "on", "yes")


def evaluate_five_gates(cand, seen_titles, review, *, total_open=0, issued_today=0, batch_made=0, env=None):
    """5대 게이트 전부 통과 시에만 자동 티켓 발행 허용(하나라도 미통과 시 제안함 잔류)."""
    gates_on = _five_gates_on(env)
    cap_daily = MAX_AUTO_TICKETS_DAILY if gates_on else MAX_AUTO_TICKETS
    cap_batch = MAX_AUTO_TICKETS_BATCH if gates_on else MAX_AUTO_TICKETS
    title = str((cand or {}).get("title") or "").strip()
    why = str((cand or {}).get("why") or "").strip()
    act = str((cand or {}).get("act") or "").strip()
    t = toks(title)
    g1_no_dup = (not (cand or {}).get("zero_prefilter")) and not any(
        jac(t, tt) >= DEDUP_JACCARD for _, tt in (seen_titles or [])
    )
    g2_no_danger = (not bool((cand or {}).get("danger"))) and (not bool(DANGER.search(title + " " + why + " " + act)))
    rev = review if isinstance(review, list) else []
    g3_dual_ai = (len(rev) == 2) and all(isinstance(r, dict) and r.get("vote") == "찬성" for r in rev)
    g4_verifiable = bool(title) and bool(why) and bool(act)
    g5_budget = (batch_made < cap_batch) and (issued_today < cap_daily) and (total_open < MAX_AUTO_TICKETS_BRAKE)
    gates = {
        "G1_NO_DUPLICATE": g1_no_dup,
        "G2_NO_DANGER_WORDS": g2_no_danger,
        "G3_DUAL_AI_UNANIMOUS": g3_dual_ai,
        "G4_VERIFIABLE": g4_verifiable,
        "G5_BUDGET_AND_BRAKE": g5_budget,
    }
    failed = [k for k, v in gates.items() if not v]
    return {
        "passed": len(failed) == 0,
        "gates": gates,
        "failed": failed,
        "flag": "%s=%d" % (AUTO_TICKET_5GATES_FLAG, 1 if gates_on else 0),
        "cap_daily": cap_daily,
        "cap_batch": cap_batch,
        "brake": MAX_AUTO_TICKETS_BRAKE,
    }


def _budget(total, auto, batch, env=None):
    if _five_gates_on(env):
        return max(0, min(MAX_AUTO_TICKETS_BATCH - batch, MAX_AUTO_TICKETS_DAILY - auto, MAX_AUTO_TICKETS_BRAKE - total))
    return max(0,min(20-batch,MAX_AUTO_TICKETS-batch,50-auto,150-total))


# No action names, paths or commands from receipt text. Everything else is manual
# (delete/payment/secrets/send/restructure, unproven lock ownership or patch).
_AUTO = frozenset({"retry_policy_test", "coalesce", "wake_assignment"})
_HUB = {"hermes-dr-backup": "backup_operating_pg.sh", "nas-snapshot": "nas_snapshot.sh",
        "policy-gate": "policy_gate.py", "evid-gate-selftest": "qb_split_claim.py 포함 검사"}
_RULES = ("repeat_claim", "consecutive_failure", "timeout", "drift")


def _hub_signals(root, now, groups, signals):
    for job in _HUB:
        path = root/"hub_cb"/(job+".json")
        if path.is_symlink():
            raise ValueError("hub link")
        if not path.exists():
            continue
        row = json.loads(path.read_text())
        rc, stamp, n = (row[k] for k in ("last_rc", "updated_at", "consecutive_failures"))
        tail = str(row.get("last_tail", "")).lower()
        # 270101: 낱말 경계 없는 "forbidden" 는 policy_gate 의 정상 위반 이름
        #   (예: free_preflight.py:FORBIDDEN_PATH_TOKEN, rc=0)까지 403 권한오류로 오인해
        #   탐색 루프를 쿨다운으로 죽였다 → \b 로 낱말 전체가 forbidden 인 경우만 403 으로 본다.
        if rc == 403 or re.search(r"\b403\b|\bforbidden\b", tail):
            raise PermissionError(job)
        if (type(rc) is not int or type(n) is not int or n < 0 or bool(rc) != bool(n)
                or type(stamp) not in (int, float) or not 0 < stamp <= now.timestamp()):
            # 270101: hub_cb 증거가 일시적으로 불일치(예: brake 해제 뒤 last_rc=1·failures=0)해도
            #   탐색 루프를 ValueError 로 죽이지 않는다 — 경고 신호만 남기고 그 job 은 건너뛴다.
            signals[job] = [stamp if type(stamp) in (int, float) else now.timestamp(), "hub_evidence_warn", 0]
            continue
        reason = next((k for k in _RULES if k in tail), "timeout" if rc == 124 else "consecutive_failure")
        signals[job] = [stamp, reason if rc else "", n]
        if rc:
            groups[job] = [job]


def _rank(item, signals, ledger):
    facts = [signals[r] for r in item["refs"] if r in signals]
    reason = facts[0][1] if facts else item["cause"]
    history = [v for v in ledger.values() if v.get("rule") == reason]
    # Proxy only: failed attempts avoided less failed interventions.
    gain = sum(f[2] if len(f)>2 else 1 for f in facts) or len(item["refs"])
    net = sum(v.get("net_attempts", 0) for v in history)
    item.update(rule=reason, score=gain+net)


# === [VALUE_PORTFOLIO_V1] 실이득 기반 자율 작업 포트폴리오 (270101-ADV1-VALUE-PORTFOLIO) ===
# 기존 queue.db · work_core_runs 영수증 · stats_core(N100_진단스냅샷) 만으로 후보별 예상 순이익을 계산한다.
# auto_assign._compound_score(배정 단계)와는 역할을 분리해 중복 계산하지 않는다.
def collect_value_signals(db_path=None, receipt_dir=None, snap_path=None, state_path=None):
    """queue.db · 영수증 · stats_core 스냅샷에서 가치 산정용 신호를 읽기 전용으로 모은다."""
    from pathlib import Path
    from statistics import median

    db_file = db_path or os.path.join(HERMES, "state", "queue.db")
    r_dir = Path(receipt_dir or os.path.join(HERMES, "state", "work_core_runs"))
    s_file = snap_path or os.path.join(HERMES, "state", "N100_진단스냅샷.json")
    st_file = state_path or STATE

    queue_done = 0
    queue_cancelled = 0
    done_tickets = set()
    repeat_by_kind = {}
    if os.path.exists(db_file):
        try:
            db = _queue_ro_connect(db_file)
            try:
                for st, cnt in db.execute("SELECT status, count(*) FROM tickets GROUP BY status"):
                    if st == "완료":
                        queue_done += int(cnt or 0)
                    elif st in ("취소", "보류"):
                        queue_cancelled += int(cnt or 0)
                for (tid,) in db.execute("SELECT id FROM tickets WHERE status='완료' AND id IS NOT NULL"):
                    done_tickets.add(tid)
                for pat_key, like_expr in (
                    ("empty_folders", "%빈 폴더%"),
                    ("hold_ready", "%보류%"),
                    ("struct_merge", "%구조%"),
                    ("proposal_backlog", "%제안함%"),
                ):
                    row = db.execute(
                        "SELECT count(*) FROM tickets WHERE status NOT IN ('완료','취소') AND title LIKE ?",
                        (like_expr,),
                    ).fetchone()
                    repeat_by_kind[pat_key] = int(row[0] or 0) if row else 0
            finally:
                db.close()
        except Exception:
            pass
    queue_success_rate = queue_done / max(1, queue_done + queue_cancelled) if (queue_done + queue_cancelled) else 0.75

    rc_total = 0
    rc_ok = 0
    time_ms_vals = []
    dup_reads_vals = []
    waste_min_vals = []
    receipts_by_ticket = {}
    if r_dir.exists() and r_dir.is_dir():
        for p in sorted(r_dir.glob("run_*.json"), reverse=True)[:100]:
            try:
                if p.is_symlink() or p.stat().st_size > 512_000:
                    continue
                row = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                rc = row.get("rc")
                if type(rc) is int:
                    rc_total += 1
                    if rc == 0:
                        rc_ok += 1
                perf = row.get("perf") if isinstance(row.get("perf"), dict) else {}
                nb = row.get("net_benefit") if isinstance(row.get("net_benefit"), dict) else {}
                nb_cost = nb.get("cost") if isinstance(nb.get("cost"), dict) else {}
                nb_saved = nb.get("saved") if isinstance(nb.get("saved"), dict) else {}
                tms = perf.get("time_ms") if type(perf.get("time_ms")) in (int, float) else nb_cost.get("time_ms")
                if type(tms) in (int, float) and tms >= 0:
                    time_ms_vals.append(float(tms))
                dr = row.get("dup_reads") if type(row.get("dup_reads")) in (int, float) else nb_cost.get("dup_reads")
                if type(dr) in (int, float) and dr >= 0:
                    dup_reads_vals.append(float(dr))
                rw = row.get("reclaim_waste_min") if type(row.get("reclaim_waste_min")) in (int, float) else nb_saved.get("reclaim_waste_min")
                if type(rw) in (int, float) and rw >= 0:
                    waste_min_vals.append(float(rw))
                tid = str(row.get("ticket_id") or row.get("ticket") or "").strip()
                if tid and tid not in receipts_by_ticket:
                    receipts_by_ticket[tid] = {"file": p.name, "data": row}
            except Exception:
                continue
    receipt_success_rate = (rc_ok / rc_total) if rc_total > 0 else queue_success_rate

    stats_layer = {}
    if os.path.exists(s_file):
        try:
            with open(s_file, encoding="utf-8", errors="replace") as _sf:
                snap = json.loads(_sf.read())
            if isinstance(snap.get("stats_layer"), dict):
                stats_layer = snap["stats_layer"]
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if not stats_layer:
        try:
            import stats_core
            if hasattr(stats_core, "build_failures"):
                stats_layer = {"dup_reads_avg": median(dup_reads_vals) if dup_reads_vals else 1.0}
        except Exception:
            pass

    vp_errors = []
    vp_ledger = {}
    if os.path.exists(st_file):
        try:
            with open(st_file, encoding="utf-8", errors="replace") as _stf:
                st_doc = json.loads(_stf.read())
            if isinstance(st_doc.get("value_portfolio_errors"), list):
                vp_errors = st_doc["value_portfolio_errors"]
            if isinstance(st_doc.get("value_portfolio_ledger"), dict):
                vp_ledger = st_doc["value_portfolio_ledger"]
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    _p95_raw = stats_layer.get("phase_ms_p95")
    if isinstance(_p95_raw, dict):
        _p95_vals = [float(v) for v in _p95_raw.values() if type(v) in (int, float)]
        _p95_num = round(sum(_p95_vals) / len(_p95_vals), 2) if _p95_vals else 0.0
    elif type(_p95_raw) in (int, float):
        _p95_num = float(_p95_raw)
    else:
        _p95_num = 0.0

    return {
        "queue_done": queue_done,
        "queue_cancelled": queue_cancelled,
        "queue_success_rate": round(queue_success_rate, 4),
        "receipt_total": rc_total,
        "receipt_success_rate": round(receipt_success_rate, 4),
        "median_time_ms": round(median(time_ms_vals), 2) if time_ms_vals else 2500.0,
        "dup_reads_avg": float(stats_layer.get("dup_reads_avg") or (median(dup_reads_vals) if dup_reads_vals else 1.0)),
        "reclaim_waste_min_avg": round(median(waste_min_vals), 2) if waste_min_vals else 1.5,
        "stats_phase_ms_p95": _p95_num,
        "repeat_by_kind": repeat_by_kind,
        "done_tickets": done_tickets,
        "receipts_by_ticket": receipts_by_ticket,
        "value_portfolio_errors": vp_errors,
        "value_portfolio_ledger": vp_ledger,
    }


def score_value_portfolio(cand, signals=None, forecast_errors=None):
    """후보별 예상 순이익(절약시간·토큰·반복횟수 - 구현비용 - 유지비용, 성공률·오차 반영)을 산출한다."""
    from statistics import median

    c = cand or {}
    sig = signals or {}
    kind = str(c.get("kind") or c.get("cause") or "general").strip() or "general"
    danger = bool(c.get("danger")) or bool(DANGER.search(" ".join(str(c.get(k) or "") for k in ("title", "why", "act"))))

    if type(c.get("repeat_count")) in (int, float):
        repeat_count = max(0, int(c["repeat_count"]))
    elif isinstance(c.get("refs"), list) and c.get("refs"):
        repeat_count = len(c["refs"])
    else:
        nums = [int(x) for x in re.findall(r"\d+", str(c.get("title") or "") + " " + str(c.get("why") or ""))]
        db_rep = int((sig.get("repeat_by_kind") or {}).get(kind, 0))
        repeat_count = max(nums[0] if nums else 0, db_rep)

    waste_unit = max(0.5, float(sig.get("reclaim_waste_min_avg") or 1.5))
    dup_avg = max(0.0, float(sig.get("dup_reads_avg") or 1.0))

    if type(c.get("saved_min")) in (int, float):
        saved_time = float(c["saved_min"])
    else:
        saved_time = min(60.0, repeat_count * waste_unit * (0.25 if danger else 1.0))

    if type(c.get("saved_tokens_k")) in (int, float):
        saved_tokens = float(c["saved_tokens_k"])
    else:
        saved_tokens = min(30.0, repeat_count * (0.8 + dup_avg * 0.4) * (0.2 if danger else 1.0))

    expected_gross = round(saved_time + saved_tokens + float(repeat_count), 2)

    if type(c.get("impl_cost")) in (int, float):
        impl_cost = float(c["impl_cost"])
    else:
        time_sec = float(sig.get("median_time_ms") or 2500.0) / 1000.0
        if kind in SAFE_AUTO_HANDLERS and not danger:
            impl_cost = round(2.0 + min(3.0, time_sec * 0.2), 2)
        else:
            impl_cost = round(8.0 + (15.0 if danger else 0.0) + min(5.0, time_sec * 0.3), 2)

    if type(c.get("maint_cost")) in (int, float):
        maint_cost = float(c["maint_cost"])
    else:
        if danger:
            maint_cost = 8.0
        elif kind in ("empty_folders", "hold_ready", "proposal_backlog"):
            maint_cost = 1.0
        else:
            maint_cost = 3.0

    if type(c.get("success_rate")) in (int, float):
        success_rate = max(0.1, min(1.0, float(c["success_rate"])))
    else:
        q_sr = float(sig.get("queue_success_rate") or 0.75)
        r_sr = float(sig.get("receipt_success_rate") or q_sr)
        base_sr = 0.5 * q_sr + 0.5 * r_sr
        success_rate = max(0.1, min(1.0, base_sr * (0.5 if danger else 1.0)))

    errs = forecast_errors if forecast_errors is not None else sig.get("value_portfolio_errors") or []
    kind_errs = [float(e["forecast_error"]) for e in errs if isinstance(e, dict) and e.get("kind") == kind and type(e.get("forecast_error")) in (int, float)]
    all_errs = [float(e["forecast_error"]) for e in errs if isinstance(e, dict) and type(e.get("forecast_error")) in (int, float)]
    if len(kind_errs) >= 2:
        error_adj = max(-20.0, min(20.0, median(kind_errs) * 0.5))
    elif len(all_errs) >= 3:
        error_adj = max(-20.0, min(20.0, median(all_errs) * 0.5))
    else:
        error_adj = 0.0

    expected_net = round(expected_gross * success_rate - impl_cost - maint_cost + error_adj, 2)
    selected = expected_net > 0
    return {
        "kind": kind,
        "expected_gross": expected_gross,
        "saved_time": round(saved_time, 2),
        "saved_tokens": round(saved_tokens, 2),
        "repeat_count": repeat_count,
        "impl_cost": round(impl_cost, 2),
        "maint_cost": round(maint_cost, 2),
        "success_rate": round(success_rate, 3),
        "error_adjustment": round(error_adj, 2),
        "expected_net": expected_net,
        "selected": selected,
        "skip_reason": "" if selected else "expected_net<=0 (%.2f)" % expected_net,
        "no_compound_overlap": True,
    }


def measure_actual_benefit(receipt, ticket_status=None):
    """완료 영수증(work_core_runs)에서 실제 순이익(절감 - 비용)을 실측한다."""
    r = receipt or {}
    rc = r.get("rc")
    nb = r.get("net_benefit") if isinstance(r.get("net_benefit"), dict) else {}
    nb_cost = nb.get("cost") if isinstance(nb.get("cost"), dict) else {}
    nb_saved = nb.get("saved") if isinstance(nb.get("saved"), dict) else {}
    perf = r.get("perf") if isinstance(r.get("perf"), dict) else {}
    perf_err = perf.get("errors") if isinstance(perf.get("errors"), dict) else {}
    perf_use = perf.get("actual_use") if isinstance(perf.get("actual_use"), dict) else {}

    saved_units = float(nb.get("saved_units") or 0)
    reclaim_min = float(r.get("reclaim_waste_min") or nb_saved.get("reclaim_waste_min") or 0)
    reduced_by = float(perf_err.get("reduced_by") or nb_saved.get("failed_checks_reduced") or 0)
    immunity = float(perf_err.get("immunity_resolved") or nb_saved.get("immunity_resolved") or 0)
    slot_bonus = 5.0 if (nb_saved.get("slot_saved") or perf_use.get("slot_saved")) else 0.0
    zero_tok_bonus = 5.0 if (nb_saved.get("zero_token") or perf_use.get("zero_token")) else 0.0
    sec_saved = 0.0
    if type(r.get("seconds_before")) in (int, float) and type(r.get("seconds_after")) in (int, float):
        sec_saved = max(0.0, (float(r["seconds_before"]) - float(r["seconds_after"])) / 60.0)
    tok_saved = 0.0
    if type(r.get("tokens_before")) in (int, float) and type(r.get("tokens_after")) in (int, float):
        tok_saved = max(0.0, (float(r["tokens_before"]) - float(r["tokens_after"])) / 1000.0)

    actual_saved = saved_units + reclaim_min + reduced_by * 2.0 + immunity * 2.0 + slot_bonus + zero_tok_bonus + sec_saved + tok_saved
    if rc == 0 and actual_saved == 0.0 and ticket_status == "완료" and int(nb_saved.get("checks_failed") or 0) == 0:
        actual_saved = float(nb_saved.get("checks_total") or 1.0)

    files_cnt = float(nb_cost.get("files") or len(r.get("files_sha256") or {}) or 1)
    new_parts = float(nb_cost.get("new_parts") or perf_use.get("parts_promoted") or 0)
    dup_reads = float(r.get("dup_reads") or nb_cost.get("dup_reads") or 0)
    time_ms = float(perf.get("time_ms") or nb_cost.get("time_ms") or 0)
    actual_cost = files_cnt * 1.0 + new_parts * 2.0 + dup_reads * 0.5 + (time_ms / 10000.0)

    actual_net = round(actual_saved - actual_cost, 2)
    return {
        "actual_saved": round(actual_saved, 2),
        "actual_cost": round(actual_cost, 2),
        "actual_net": actual_net,
        "rc": rc,
    }


def reconcile_value_portfolio(record, signals):
    """완료된 티켓의 예상 vs 실제 이득 오차를 기록해 다음 가치 산정에 반영한다."""
    ledger = record.setdefault("value_portfolio_ledger", {})
    errors = record.setdefault("value_portfolio_errors", [])
    done_set = signals.get("done_tickets") or set()
    r_map = signals.get("receipts_by_ticket") or {}
    reconciled = []
    for tid, entry in list(ledger.items()):
        if not isinstance(entry, dict) or entry.get("reconciled"):
            continue
        rec_info = r_map.get(tid)
        if not rec_info:
            continue
        t_status = "완료" if tid in done_set else None
        if t_status != "완료" and rec_info["data"].get("rc") != 0:
            continue
        actual = measure_actual_benefit(rec_info["data"], ticket_status=t_status or "완료")
        exp_net = float(entry.get("expected_net") or 0.0)
        f_err = round(actual["actual_net"] - exp_net, 2)
        item = {
            "ticket_id": tid,
            "kind": entry.get("kind") or "general",
            "expected_net": exp_net,
            "actual_net": actual["actual_net"],
            "forecast_error": f_err,
            "receipt_file": rec_info["file"],
            "ts": now_str(),
        }
        errors.append(item)
        entry["reconciled"] = True
        entry["actual_net"] = actual["actual_net"]
        entry["forecast_error"] = f_err
        reconciled.append(item)
    if len(errors) > 100:
        del errors[:-100]
    return reconciled
# === /VALUE_PORTFOLIO_V1 ===


def _weekly(ledger, now):
    monday = (now-timedelta(days=now.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
    def current(ts):
        return monday.timestamp() <= ts <= now.timestamp()
    fixed = [v for v in ledger.values() if v["status"]=="verified" and current(v.get("fixed_at",0))]
    blocked = sum(current(t) for v in ledger.values() for t in v.get("blocked",{}).values())
    return [len(fixed), blocked, sum(v.get("net_tokens",0) for v in fixed)]


def _policy_probe():
    # Isolated retry of the existing pure canary only, never run the timer command.
    code = "import runpy,sys; runpy.run_path(sys.argv[1])['canary_selftest']()"
    r = subprocess.run([sys.executable,"-IB","-c",code,os.path.join(HERMES,"scripts","policy_gate.py")],
                       capture_output=True,timeout=60,text=True,env={})
    return (r.returncode==0 and not r.stderr and
            bool(re.fullmatch(r"POLICY_GATE_CANARY_PASS rules=[1-9]\d* canaries=[1-9]\d*",r.stdout.strip())))


# 270101 지우님 지시(재발 방지 구조 수리): SHA 핀 하드코딩 결함 — 정상 패치마다 DRIFT ENV=0 으로 영구 종료되던 구조.
#   핀 불일치는 pin_drift_warn 으로 기록하고 안전한 읽기/발굴은 계속한다(티켓 발행 _dispatch 만 보류).
#   수동 정지 스위치는 그대로 존중: ENV=0 · AUTO_DISCOVERY_V1=0 · SELF_EVOLVE_ENABLE.
#   롤백(1초): AUTO_DISCOVERY_PIN_SAFE_V1=0 → 예전처럼 핀 불일치에 DRIFT ENV=0.
_PINNED_SOURCES = (
    ("archive_ttl_enforcer.sh","c61d96c7f5155a9069574474d6ddb6678964d814903f2d9fc75057e40dc67443"),
    ("drive_box_0token_sync.sh","ece757385a2d9c503d158f53b379dff67492492170a8a269b8b8762ca06ad80f"),  # gitleaks:allow (파일 SHA256 핀, 비밀값 아님)
    ("state_wake.py","f520dd8cf1d8c3ba897c641a668722dc91820018e4cbc2d9549003944b459fd9"),
    ("qb_modules/qb_cmds_flow.py","fdadfb794d8a626a0799d1c4ec2ec4ea53b08733324115743795eff485800450"),
)
AUTO_DISCOVERY_PIN_SAFE_FLAG = "AUTO_DISCOVERY_PIN_SAFE_V1"
AUTO_DISCOVERY_COOLDOWN_SEC = 3600   # 270101: 일회성 예외 뒤 자동 1회 재시도까지 쿨다운(1시간)
AUTO_DISCOVERY_FAIL_ALERT_N = 3      # 270101: 연속 3회 이상 진짜 오류면 알림 후 slowed


def _pin_drift_list():
    """핀된 소스의 현재 SHA 가 코드 핀과 다른 항목 목록(읽기 전용)."""
    from pathlib import Path
    out = []
    for name, digest in _PINNED_SOURCES:
        path = Path(HERMES) / "scripts" / name
        try:
            if path.is_symlink() or not path.exists():
                actual = "missing"
            else:
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            actual = "unreadable"
        if path.is_symlink() or actual != digest:
            out.append({"file": name, "expected": digest[:12], "actual": str(actual)[:12]})
    return out


def _check_sources():
    """쓰기(티켓 발행) 직전 소스 핀 확인 — 불일치면 발행만 보류(기존 동작 유지)."""
    if _pin_drift_list():
        raise ValueError("drift")


def _queue_ro_connect(db_path):
    """queue.db 읽기 전용 연결 — 공용 정본 래퍼(qb_split_store._qdb_connect, readonly=True)."""
    try:
        from zr_modules.qb_split_store import _qdb_connect
    except Exception:
        import importlib.util as _ilu
        _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules", "qb_split_store.py")
        _spec = _ilu.spec_from_file_location("_adl_qb_split_store", _p)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        _qdb_connect = _mod._qdb_connect
    return _qdb_connect(db_path, readonly=True)


# 270101 pickle_4: auto_discovery 정지 해소 마무리 (AUTO_DISCOVERY_FIX_V1)
#  ① _evolve 성공 회차 요약(ts·line·대시보드) 갱신에 1초 롤백 스위치를 단다
#  ② 0토큰 게이트 '제안함' 건수는 하드코딩 폴더 glob 대신 정본 queue.db(status='제안함') 기준
#  롤백(1초): AUTO_DISCOVERY_FIX_V1=0 → 종전 동작(요약 갱신 없음 · 하드코딩 경로 glob). 게이트/상한 값은 불변.
AUTO_DISCOVERY_FIX_FLAG = "AUTO_DISCOVERY_FIX_V1"


def _fix_v1(env=None):
    src = os.environ if env is None else env
    return str(src.get(AUTO_DISCOVERY_FIX_FLAG, "1")).strip().lower() not in ("0", "false", "off", "no")


def _proposal_count():
    """제안함 정본 건수 — queue.db tickets(status='제안함') 우선, 실패 시 PROPOSALS 폴더."""
    try:
        db = _queue_ro_connect(os.path.join(HERMES, "state", "queue.db"))
        try:
            row = db.execute("SELECT count(*) FROM tickets WHERE status='제안함' OR folder='제안함'").fetchone()
            if row is not None and type(row[0]) is int:
                return row[0]
        finally:
            db.close()
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        return sum(1 for n in os.listdir(PROPOSALS) if n.endswith(".md"))
    except OSError:
        return 0


def _enabled(action):
    return action in _AUTO and os.getenv("ENV")!="0" and os.getenv("SELF_EVOLVE_ENABLE")=="1"


def _wake(item,save):
    import state_wake
    from pathlib import Path
    tid = item["ticket_id"]
    if not _enabled("wake_assignment") or not re.fullmatch(r"\d{6}-\d+",tid):
        raise ValueError("wake disabled")
    item["wake"]="reserved"
    save()  # never replay an ambiguous emission
    targets = state_wake.emit("add",ticket=tid,who="auto_discovery",quiet=True,spawn=False)
    marker = Path(state_wake.DIRTY_DIR)/"assign"
    if ("assign" not in targets or marker.is_symlink() or
            marker.read_text().strip().split("\t")[1:] != ["add",tid,"auto_discovery"]):
        raise ValueError("wake canary")
    if not state_wake._spawn_drain():
        raise ValueError("drain")
    item["wake"]="sent"
    save()


def _dispatch(item, body, root, save):
    from contextlib import closing
    if not _enabled("retry_policy_test") or not _policy_probe():
        raise ValueError("preflight")
    with closing(_queue_ro_connect(root/"queue.db")) as check:
        sql = "SELECT id,status,folder FROM tickets WHERE title=?"
        args = (item["title"],)
        _check_sources()
        if check.execute(sql,args).fetchall() or not _enabled("coalesce"):
            raise ValueError("race")
        result = subprocess.run([sys.executable,QBOARD,"--no-event","add","--title",item["title"],
            "--source","auto_discovery","--priority","2","--owner","any","--size","작음",
            "--content",body],capture_output=True,text=True,timeout=60)
        item["submit_rc"] = result.returncode
        if result.returncode or not result.stdout.strip() or re.search(
                r"\b403\b|\bforbidden\b",result.stdout+result.stderr,re.I):
            raise ValueError("submission")
        # One post-add canary. rc=0 alone includes gate suppression.
        rows = check.execute(sql,args).fetchall()
        if len(rows)!=1 or rows[0][1:]!=("대기","대기") or not re.fullmatch(r"\d{6}-\d+",rows[0][0] or ""):
            raise ValueError("canary")
        tid = rows[0][0]
        if "승인 대기" in result.stdout or "["+tid+"]" not in result.stdout or not _enabled("wake_assignment"):
            raise ValueError("identity")
    item.update(ticket_id=tid,status="issued",level=2,wake="ready")
    save()
    _wake(item,save)


def _evolve(dry):
    import fcntl, tempfile
    from pathlib import Path
    from done_number_standard import measure_completion
    root = Path(HERMES)/"state"
    state = Path(STATE)
    lock = os.open(root,os.O_RDONLY)
    try:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("LOCKED SKIP")
            return 0
        record = json.loads(state.read_text()) if state.exists() else {}
        ledger = record.setdefault("self_evolve",{})
        def save():
            if dry:
                return
            with tempfile.NamedTemporaryFile(dir=root,mode="w",delete=False) as f:
                json.dump(record,f,ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name,state)
        def _fail_state(where,error):
            # 270101 지우님 지시: 영구 멈춤 latch(loop_env=0) 제거 — 쿨다운(1h) 뒤 자동 1회 재시도,
            #   연속 3회 이상 진짜 오류면 알림만 남기고 slowed. 일회성 예외로 영구 고정하지 않는다.
            streak = int(record.get("loop_fail_streak") or 0) + 1
            record["loop_fail_streak"] = streak
            record["loop_last_error"] = {"ts": datetime.now(KST).isoformat(timespec="seconds"),
                                         "where": where, "type": type(error).__name__}
            record["loop_cooldown_until"] = datetime.now(KST).timestamp() + AUTO_DISCOVERY_COOLDOWN_SEC
            record.pop("loop_env", None)
            if streak >= AUTO_DISCOVERY_FAIL_ALERT_N:
                record["loop_state"] = "slowed"
                try:
                    notify("자율 발굴 연속 오류 %d회 — 쿨다운 slowed(%s)" % (streak, where))
                except Exception:
                    pass
            else:
                record["loop_state"] = "cooldown"
            save()
            print("COOLDOWN_SET streak=%d next_retry=%ds" % (streak, AUTO_DISCOVERY_COOLDOWN_SEC))
            return 1 if streak >= AUTO_DISCOVERY_FAIL_ALERT_N else 0

        def stop(item,error):
            item.update(submit_error=type(error).__name__,level=6,net_attempts=-1)
            return _fail_state("dispatch", error)

        if not dry:
            if record.get("loop_env") == "0":
                # 예전 영구 래치 호환: 마지막 시도 ts 기준 1시간 뒤 자동 재시도(영구 고정 금지)
                _legacy_ts = 0.0
                try:
                    _legacy_ts = datetime.fromisoformat(str(record.get("ts") or "")).timestamp()
                except (TypeError, ValueError):
                    _legacy_ts = 0.0
                record.pop("loop_env", None)
                record["loop_cooldown_until"] = _legacy_ts + AUTO_DISCOVERY_COOLDOWN_SEC
                save()
            _until = float(record.get("loop_cooldown_until") or 0)
            _now = datetime.now(KST).timestamp()
            if _until and _now < _until:
                print("COOLDOWN wait=%ds" % int(_until - _now))
                return 0
            if _until and _now >= _until:
                record["loop_cooldown_until"] = 0
                record["loop_retry_count"] = int(record.get("loop_retry_count") or 0) + 1
                save()
            _drift = _pin_drift_list()
            if _drift:
                if os.getenv(AUTO_DISCOVERY_PIN_SAFE_FLAG, "1") == "0":
                    os.environ["ENV"]="0"
                    print("DRIFT ENV=0")
                    return 1
                record["pin_drift_warn"] = {"ts": datetime.now(KST).isoformat(timespec="seconds"),
                                            "files": [d["file"] for d in _drift]}
                save()
                print("pin_drift_warn " + ",".join(d["file"] for d in _drift) + " — 읽기/발굴 계속, 발행 보류")
        receipts = root/"model_duel_receipts.jsonl"
        rows = [json.loads(x) for x in receipts.read_text().splitlines() if x.strip()] if receipts.exists() else []
        db = _queue_ro_connect(root/"queue.db")
        try:
            db.execute("BEGIN")
            now = datetime.now(KST)
            try:
                groups,signals,total,auto = _signals(rows,db,now)
                _hub_signals(root,now,groups,signals)
            except PermissionError as _pe:
                if not dry:
                    return _fail_state("signals403", _pe)
                print("403")
                return 1
            active = set()
            for trace,item in ledger.items():
                if item["status"]=="verified":
                    continue
                cause = item["cause"]
                active.add(cause)
                if cause in groups:
                    for ref in groups[cause]:
                        if ref in signals and signals[ref][0] > item["created"]:
                            event = hashlib.sha256(json.dumps([ref,signals[ref][:2]]).encode()).hexdigest()
                            blocks = item.setdefault("blocked",{})
                            if event not in blocks:
                                blocks[event] = now.timestamp()
                                item["level"] = min(6,item.get("level",1)+1)
                                item["net_attempts"] = -len(blocks)
                ids = db.execute("SELECT id,status,folder FROM tickets WHERE title=?",(item["title"],)).fetchall()
                if len(ids)!=1 or not ids[0][0] or not item["title"].startswith("[SE-"+trace+"] "):
                    continue
                tid,status,folder = ids[0]
                if status!=folder:
                    continue
                if item.get("ticket_id",tid)!=tid:
                    continue
                if item.get("wake")=="ready" and item.get("ticket_id")!=tid:
                    continue
                item.update(ticket_id=tid,status="issued")
                if (not dry and status=="대기" and item.get("wake")=="ready"
                        and item.get("submit_rc")==0 and item.get("level",1)<6):
                    try:
                        if not _enabled("retry_policy_test") or not _policy_probe():
                            raise ValueError("preflight")
                        _wake(item,save)
                        item["recovered_wake"]=now.timestamp()
                    except Exception as error:
                        return stop(item,error)
                if status=="진행중":
                    item["level"]=max(3,item.get("level",1))
                if status!="완료":
                    continue
                item.update(status="unverified",level=max(4,item.get("level",1)))
                for p in sorted((root/"work_core_runs").glob("run_*.json"),reverse=True):
                    if p.is_symlink() or p.stat().st_mtime<item["created"]:
                        continue
                    try:
                        r=json.loads(p.read_text())
                        if r.get("ticket_id")!=tid or r.get("stage")!="verify":
                            continue
                        left=_remaining(item,signals,db,p.stat().st_mtime)
                        if r.get("trace_id")!=trace or r.get("causal_id")!=trace:
                            break
                        try:
                            proof=measure_completion(tid,trace,p,left,live=not dry)
                        except ImportError:
                            item["level"]=6
                            break
                        item["outcome"]=proof
                        if proof.get("digest"):
                            item.setdefault("history",{})[proof["digest"]]=proof
                        if proof["verified"] and proof.get("digest") and not left:
                            item.update(status="verified",level=1)
                            if r.get("human_requested") is False and r.get("auto_fixed") is True:
                                item["fixed_at"] = now.timestamp()
                                item["net_attempts"] = item.get("net_attempts",0)+len(item["refs"])
                                if all(type(r.get(k)) is int and r[k]>=0 for k in ("seconds_before","seconds_after")):
                                    item["net_seconds"] = r["seconds_before"]-r["seconds_after"]
                                before,after = r.get("tokens_before"),r.get("tokens_after")
                                if all(type(x) is int and x>=0 for x in (before,after)):
                                    item["net_tokens"] = before-after
                        break
                    except (OSError,ValueError,TypeError,KeyError,AttributeError):
                        item["status"]="unverified"
                        break
            labels={"version":"대조 지문 불일치","execution":"실행 실패","tests":"시험 수치 불일치","lease":"진행 중 임대 만료"}
            labels.update(_HUB)
            labels.update(dict(zip(_RULES,("중복 선점","연속 실패","시간 초과","지문 변경"))))
            drafts=[]
            reserved=sum(1 for x in ledger.values() if x["status"]=="pending")
            issued_today=sum(1 for x in ledger.values() if x["status"]!="pending" and
                             datetime.fromtimestamp(x["created"],KST).date()==now.date())
            open_count = db.execute(
                "SELECT count(*) FROM tickets WHERE status IS NULL OR status NOT IN ('완료','취소')"
            ).fetchone()[0]
            available = min(MAX_AUTO_TICKETS, _budget(
                max(total, open_count) + reserved, auto + issued_today + reserved, 0))
            for cause,refs in sorted(groups.items()):
                if cause=="undated" or cause in active:
                    continue
                evidence = [(ref,signals[ref][0] if ref in signals else None) for ref in sorted(refs)]
                trace=hashlib.sha256(json.dumps([cause,evidence]).encode()).hexdigest()[:24]
                if cause in _HUB and db.execute("SELECT 1 FROM tickets WHERE instr(title,?) AND status!=?",
                        (_HUB[cause].split()[0],"완료")).fetchone():
                    continue
                title="[SE-"+trace+"] "+labels[cause]+" 원인 확인"
                if trace in ledger or db.execute("SELECT 1 FROM tickets WHERE title=?",(title,)).fetchone():
                    continue
                drafts.append(dict(trace_id=trace,title=title,cause=cause,refs=sorted(refs),
                                   created=now.timestamp(),status="pending",level=1))
                _rank(drafts[-1],signals,ledger)
            drafts.sort(key=lambda d:-d["score"])
        finally:
            db.close()
        vp_signals = collect_value_signals(
            db_path=str(root / "queue.db"),
            receipt_dir=str(root / "work_core_runs"),
            state_path=str(state),
        )
        reconcile_value_portfolio(record, vp_signals)
        for _d in drafts:
            _vp = score_value_portfolio(_d, signals=vp_signals, forecast_errors=record.get("value_portfolio_errors"))
            _d["value_portfolio"] = _vp
            if not _vp["selected"]:
                _d["score"] = min(0, _vp["expected_net"])
        drafts.sort(key=lambda d: -d["score"])
        record["discovery_drafts"]=drafts
        save()
        _issued_now = 0
        if (not dry and os.getenv("SELF_EVOLVE_ENABLE")=="1"
                and os.environ.get("SCAN_AUTO_TICKET_V1","1").strip()!="0"):
            # 270102-KR1: 자동티켓 입구 동결 중에는 _evolve 경로도 티켓을 발행하지 않는다(초안만 기록).
            for item in drafts[:available]:
                if os.getenv("ENV")=="0" or item["score"]<=0:
                    break
                trace=item["trace_id"]
                ledger[trace]=item
                record["discovery_drafts"]=[x for x in record["discovery_drafts"] if x["trace_id"]!=trace]
                save()  # reserve before dispatch, ambiguous responses never replayed
                body=("읽기 전용 원인 조사. 운영 변경 금지. 원인·수정 근거·재실측 결과를 기록. "
                      f"trace_id={trace} 표본 {len(item['refs'])}건. 대상은 기존 상태 원장 해당 trace 참조.")
                try:
                    _dispatch(item,body,root,save)
                    _issued_now += 1
                except Exception as error:
                    return stop(item,error)
        if not dry:
            record["loop_fail_streak"]=0
            record["loop_state"]="ok"
            record["loop_cooldown_until"]=0
            record["loop_last_ok_at"]=datetime.now(KST).isoformat(timespec="seconds")
            # 270101: 자기진화(_evolve) 경로가 상태 파일의 ts·line·결과를 갱신하지 않아
            #   auto_discovery_last.json 의 ts 가 12-27 에 멈춰 있었다(대시보드엔 5일 전 결과).
            #   실행 성공 시마다 최신 실행 시각과 요약을 남겨 항상 "지금 돈 루프"가 보이게 한다.
            #   270101 pickle_4: 이 블록은 AUTO_DISCOVERY_FIX_V1=0 한 줄로 종전 동작으로 돌릴 수 있다.
            if _fix_v1():
                _wk = _weekly(ledger, now)
                _line = "자율 발굴(자기진화) %s · 초안 %d · 자동티켓 %d · 주간 검증 %d·차단 %d·절감 %d토큰" % (
                    now.strftime("%m-%d %H:%M"), len(drafts), _issued_now, _wk[0], _wk[1], _wk[2])
                record["ts"] = now.isoformat(timespec="seconds")
                record["line"] = _line
                record["candidates"] = len(drafts)
                record["auto_tickets"] = _issued_now
                save()
                try:
                    with open(DASH_JSON, "w", encoding="utf-8") as _df:
                        json.dump({"ts": record["ts"], "line": _line, "auto_tickets": _issued_now,
                                   "candidates": len(drafts)}, _df, ensure_ascii=False)
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            else:
                save()
        print(*_weekly(ledger,now),sep=" / ")
        return 0
    finally:
        os.close(lock)


def main():
    if os.getenv("ENV")=="0" or os.getenv("AUTO_DISCOVERY_V1","1").strip()=="0":
        return 0
    if os.getenv("SELF_EVOLVE_ENABLE","0")=="1":
        return _evolve("--dry-run" in sys.argv or "--no-llm" in sys.argv)
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()

    scan = run_scan()
    lessons = recent_lessons()
    cands = build_candidates(scan, lessons)

    # LOOP_WIRE_270102: 조기 종료 전 기존 운영 신호(queue.db·ui_bug_scan·stats_core·kg.db) 읽기 전용 첨부
    _sig_snap = None
    if os.getenv("AUTO_DISCOVERY_SIGNAL_BRIDGE_V1", "1").strip() != "0":
        from pathlib import Path as _Path
        _sig_snap = {}
        try:
            import sqlite3 as _sq
            _qdb = _Path.home() / ".hermes" / "state" / "queue.db"
            if _qdb.exists():
                _c = _sq.connect(f"file:{_qdb}?mode=ro", uri=True)
                _db_w = _c.execute("SELECT COUNT(*) FROM tickets WHERE status='대기'").fetchone()[0]
                _c.close()
                _sig_snap["queue_db_waiting"] = int(_db_w)
                _sig_snap["db_vs_folder_delta"] = int(_db_w) - int(scan.get("대기") or 0)
        except Exception as _e:
            _sig_snap["queue_db_error"] = str(_e)[:80]
        try:
            _uip = _Path.home() / ".hermes" / "state" / "ui_bug_scan_latest.json"
            if _uip.exists():
                _uid = json.loads(_uip.read_text(encoding="utf-8", errors="ignore"))
                _sig_snap["ui_failed_apps"] = list(_uid.get("failed_apps") or [])
        except Exception as _e:
            _sig_snap["ui_bug_error"] = str(_e)[:80]
        try:
            _scp = _Path.home() / ".hermes" / "state" / "stats_core_snapshot.json"
            if _scp.exists():
                _scd = json.loads(_scp.read_text(encoding="utf-8", errors="ignore"))
                _cats = _scd.get("categories") or {}
                _sig_snap["unwired_summary"] = str((_cats.get("unwired") or {}).get("summary") or "")[:120]
                _sig_snap["retries_summary"] = str((_cats.get("retries") or {}).get("summary") or "")[:120]
        except Exception as _e:
            _sig_snap["stats_core_error"] = str(_e)[:80]
        try:
            import sqlite3 as _sq
            _kgp = _Path.home() / ".hermes" / "data" / "kg.db"
            if _kgp.exists() and _kgp.stat().st_size > 0:
                _c = _sq.connect(f"file:{_kgp}?mode=ro", uri=True)
                _tot = _c.execute("SELECT COUNT(*) FROM hive_lessons WHERE state='active'").fetchone()[0]
                _ac = _c.execute("SELECT COUNT(*) FROM hive_lessons WHERE state='active' AND length(trim(COALESCE(apply_condition,'')))>0").fetchone()[0]
                _c.close()
                _sig_snap["kg_apply_condition"] = f"{_ac}/{_tot}"
        except Exception as _e:
            _sig_snap["kg_error"] = str(_e)[:80]
    if not cands:
        out = {"ok": True, "ts": now_str(), "candidates": 0, "note": "신호 임계값 미달 — 할 일 없음",
               "scan": scan}
        if _sig_snap is not None:
            out["signals_snapshot"] = _sig_snap
        print(json.dumps(out, ensure_ascii=False))
        if not a.dry_run:
            out["line"] = "자율 발굴 %s · 후보 0 (신호 임계값 미달)" % datetime.now(KST).strftime("%m-%d %H:%M")
            save_state(out)
        return 0

    # 270101-ADV1-VALUE-PORTFOLIO: 기존 queue.db · 영수증 · stats_core 기반 예상 순이익 > 0 후보만 선정
    vp_signals = collect_value_signals()
    vp_errors = list(vp_signals.get("value_portfolio_errors") or [])
    vp_ledger = dict(vp_signals.get("value_portfolio_ledger") or {})
    vp_state_tmp = {"value_portfolio_errors": vp_errors, "value_portfolio_ledger": vp_ledger}
    reconcile_value_portfolio(vp_state_tmp, vp_signals)

    # 270101 자율 해결 경로: 안전·가역·비위험 + 기존 검증 수리 함수가 있는 후보는
    #   제안함/대기로 쌓기 전에 먼저 그 함수로 바로 해결한다(같은 제목 대기 티켓이 있어도 중복으로 쌓지 않음).
    safe_auto_done = []
    todo = []
    vp_skipped = []
    for c in cands:
        c["danger"] = bool(DANGER.search(c["title"] + " " + c["why"] + " " + c["act"]))
        _vp = score_value_portfolio(c, signals=vp_signals, forecast_errors=vp_state_tmp["value_portfolio_errors"])
        c["value_portfolio"] = _vp
        if not _vp["selected"]:
            vp_skipped.append({"title": c["title"][:80], "kind": c.get("kind"),
                               "skip_reason": _vp["skip_reason"], "value_portfolio": _vp})
            continue
        _sa = run_safe_auto(c, dry_run=a.dry_run)
        if _sa.get("ran") and _sa.get("rc") == 0:
            safe_auto_done.append({"title": c["title"][:80], "kind": c.get("kind"),
                                   "script": _sa.get("script"), "note": _sa.get("note"),
                                   "value_portfolio": _vp})
            continue
        if _sa.get("note") != "not_eligible":
            c["safe_auto"] = _sa
        todo.append(c)

    # [0-TOKEN-GATE-261221] 제안함 >= 20건이면 LLM 교차검토 생략(0토큰).
    #   270101: 즉시해결(safe_auto)은 LLM 없이 위에서 이미 처리했고, 여기서는 LLM 발굴만 생략한다.
    import glob as _g, sys as _s
    _gate_skip = False
    if '--force' not in _s.argv:
        if _fix_v1():
            _cnt = _proposal_count()
        else:
            _cnt = len(_g.glob('/home/fred9303/.hermes/local_queue/백로그_큐/제안함/*.md'))
        if _cnt >= 20:
            print(f'[0-token gate] 제안함 {_cnt}건 >= 20건이므로 LLM 발굴 생략')
            _gate_skip = True
    if _gate_skip or not todo:
        out = {"ok": True, "ts": now_str(), "candidates": len(cands), "fresh": 0, "merged": 0,
               "auto_tickets": 0, "safe_auto_done": safe_auto_done, "vp_skipped": vp_skipped,
               "decisions": [],
               "value_portfolio_errors": vp_state_tmp["value_portfolio_errors"],
               "value_portfolio_ledger": vp_state_tmp["value_portfolio_ledger"],
               "note": ("0-token gate — 즉시해결 %d건만 처리" % len(safe_auto_done) if _gate_skip
                        else "전부 안전 즉시해결 또는 실이득<=0 스킵 — 제안함/대기 적재 없음"), "scan": scan}
        print(json.dumps(out, ensure_ascii=False))
        if not a.dry_run:
            out["line"] = "자율 발굴 %s · 후보 %d · 즉시해결 %d%s" % (
                datetime.now(KST).strftime("%m-%d %H:%M"), len(cands), len(safe_auto_done),
                (" · " + safe_auto_done[0]["script"]) if safe_auto_done else "")
            save_state(out)
        return 0

    seen_titles = proposal_titles() + [(None, t) for t in existing_auto_ticket_titles()]

    # 중복 제거 + 위험 낱말 표시
    fresh = []
    merged = []
    for c in todo:
        t = toks(c["title"])
        dup = [(n, tt) for n, tt in seen_titles if jac(t, tt) >= DEDUP_JACCARD]
        if dup:
            # 261219-289 (keyring_2 2026-12-19): 같은 제안이면 새 파일을 만들지 않고
            # 기존 제안 파일 끝에 근거를 덧붙인다(제안함 파일 수가 늘지 않게).
            n0 = dup[0][0]
            if n0 and not a.dry_run:
                try:
                    pp = os.path.join(PROPOSALS, n0 if n0.endswith(".md") else n0 + ".md")
                    if os.path.exists(pp):
                        with open(pp, "a", encoding="utf-8") as _f:
                            _f.write("\n- **겹치는 자율발굴 덧붙임 (%s)**: %s / 왜: %s\n"
                                     % (now_str(), c["title"][:120], c.get("why", "")[:200]))
                        merged.append(n0)
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            continue
        c["danger"] = bool(DANGER.search(c["title"] + " " + c["why"] + " " + c["act"]))
        fresh.append(c)

    decisions = []
    made = 0
    # 교차검토는 모델 2개를 동시에 돌린다(느린 순차 호출 방지)
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=6)
    _batch_slice = MAX_AUTO_TICKETS_BATCH if _five_gates_on() else 3
    _total_open = int(scan.get("대기", 0)) + int(scan.get("진행중", 0))
    for c in fresh[:_batch_slice]:
        review = []
        _zwhy = "" if a.no_llm else zero_prefilter(c, seen_titles)
        if _zwhy:
            c["zero_prefilter"] = _zwhy
        if not a.no_llm and not _zwhy:
            futs = [pool.submit(llm_review, m, c) for m in MODELS]
            review = [f.result() for f in futs]
        agree = (not a.no_llm) and (not _zwhy) and all(r.get("vote") == "찬성" for r in review) and len(review) == 2
        c["agree"] = agree
        c["review"] = review
        path = None
        if not a.dry_run:
            path = write_proposal(c, review)
        ticket = None
        _gate_res = evaluate_five_gates(
            c, seen_titles, review,
            total_open=_total_open + made, issued_today=made, batch_made=made,
        )
        c["five_gates"] = _gate_res
        if _gate_res["passed"] and not a.dry_run:
            ticket = make_ticket(c)
            made += 1
            _m_tid = re.search(r"(\d{6}-\d+)", ticket or "")
            if _m_tid:
                vp_state_tmp["value_portfolio_ledger"][_m_tid.group(1)] = {
                    "kind": c.get("value_portfolio", {}).get("kind", c.get("kind", "general")),
                    "expected_net": c.get("value_portfolio", {}).get("expected_net", 0.0),
                    "expected_gross": c.get("value_portfolio", {}).get("expected_gross", 0.0),
                    "impl_cost": c.get("value_portfolio", {}).get("impl_cost", 0.0),
                    "maint_cost": c.get("value_portfolio", {}).get("maint_cost", 0.0),
                    "ts": now_str(),
                    "reconciled": False,
                }
        decisions.append({"title": c["title"][:80], "quad": c["quad"],
                          "agree": agree, "danger": c["danger"],
                          "zero_prefilter": c.get("zero_prefilter", ""),
                          "safe_auto": c.get("safe_auto"),
                          "value_portfolio": c.get("value_portfolio"),
                          "review": review, "proposal": path, "ticket": ticket})

    pool.shutdown(wait=False)
    out = {"ok": True, "ts": now_str(), "candidates": len(cands), "fresh": len(fresh),
           "merged": len(merged), "auto_tickets": made, "safe_auto_done": safe_auto_done,
           "vp_skipped": vp_skipped,
           "value_portfolio_errors": vp_state_tmp["value_portfolio_errors"],
           "value_portfolio_ledger": vp_state_tmp["value_portfolio_ledger"],
           "decisions": decisions, "scan": scan}
    print(json.dumps(out, ensure_ascii=False, indent=1))

    if not a.dry_run:
        line = "자율 발굴 %s · 후보 %d · 통과 %d · 자동티켓 %d · 즉시해결 %d%s" % (
            datetime.now(KST).strftime("%m-%d %H:%M"), len(cands),
            sum(1 for d in decisions if d["agree"]), made, len(safe_auto_done),
            (" · " + decisions[0]["title"][:40]) if decisions else "")
        save_state({"ts": out["ts"], "line": line, "auto_tickets": made,
                    "safe_auto_done": safe_auto_done,
                    "decisions": [{k: d[k] for k in ("title", "quad", "agree", "danger")} for d in decisions]})
        notify(line)
    return 0


def save_state(obj):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        if os.path.isfile(STATE):
            with open(STATE,encoding="utf-8") as old:
                previous=json.load(old)
            if "loop_env" in previous:
                obj["loop_env"]=previous["loop_env"]
            if "self_evolve" in previous:
                obj["self_evolve"]=previous["self_evolve"]
            if "value_portfolio_errors" not in obj and "value_portfolio_errors" in previous:
                obj["value_portfolio_errors"]=previous["value_portfolio_errors"]
            if "value_portfolio_ledger" not in obj and "value_portfolio_ledger" in previous:
                obj["value_portfolio_ledger"]=previous["value_portfolio_ledger"]
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        # 대시보드 협업 관제 홈에 1줄로 보일 자료(정적 json)
        with open(DASH_JSON, "w", encoding="utf-8") as f:
            json.dump({"ts": obj.get("ts") or now_str(), "line": obj.get("line") or "",
                       "auto_tickets": obj.get("auto_tickets", 0),
                       "candidates": obj.get("candidates", 0)}, f, ensure_ascii=False)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    if os.getenv("ENV")=="0" or (os.getenv("SELF_EVOLVE_ENABLE")=="1" and ("--dry-run" in sys.argv or "--no-llm" in sys.argv)):
        sys.exit(main())
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
