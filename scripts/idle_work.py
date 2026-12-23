#!/usr/bin/env python3
"""놀면 일을 만들어요 — 에이전트가 빈둥거리면 시스템이 일감을 하나 만들어 줍니다 (지우님 #203).

한 줄: 아무 티켓도 안 잡고 10분 넘게 조용한 에이전트가 있으면,
준비된 일감 후보(공유/일감_후보.json)에서 아직 안 쓴 것을 하나 꺼내
"누구든 가져가세요(owner=any)" 티켓으로 대기열에 올려요.

쓰는 법 (누구나):
  python3 ~/.hermes/scripts/idle_work.py status              # 지금 누가 놀고 있나
  python3 ~/.hermes/scripts/idle_work.py pool               # 일감 후보 목록
  python3 ~/.hermes/scripts/idle_work.py pool --md          # 사람이 읽는 목록 다시 쓰기
  python3 ~/.hermes/scripts/idle_work.py tick               # 타이머가 10분마다 부름
  python3 ~/.hermes/scripts/idle_work.py tick --dry-run     # 만들지 않고 미리보기
  python3 ~/.hermes/scripts/idle_work.py hand --who pickle_2  # 나 놀고 있으면 일 하나 받기

안전 규칙:
  - 티켓을 지우거나 옮기지 않아요. 새 티켓을 '추가'만 해요.
  - 돈 쓰기·삭제·비밀 파일·금지 경로(/mnt/nas_10tb/인우 등)는 후보에 없어요.
  - 한 번에 최대 1건, 동시에 열려 있는 자동 일감 최대 3건, 같은 후보는 24시간에 한 번.
  - 역할로 제한하지 않아요. 누구든 가져갈 수 있게 owner=any 로 올려요.

규칙 문서: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/일감_후보.md
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
QUEUE = SHARE / "백로그_큐"
POOL_JSON = SHARE / "일감_후보.json"
POOL_MD = SHARE / "일감_후보.md"
STATE = SHARE / "idle_work_state.json"
LOG = SHARE / "idle_work_log.md"
QUEUE_TOOL = Path.home() / ".hermes/scripts/queue_board.py"

TOKEN = _hs_read("factory_supervisor")
# 공개 주소는 2026-12-13 TLS 장애로 계속 실패한다. 서버 안에서만 부르므로 로컬만 쓴다.
EVENTS = ["http://127.0.0.1:8090/events"]
BACKLOG = "http://127.0.0.1:8082/api/backlog"
SNAPSHOT = Path.home() / ".hermes/services/runtime/dashboard/hot_cache/backlog_snapshot.json"

IDLE_MIN = 10          # 이만큼 조용하고 티켓이 없으면 '놀고 있다'로 봐요
MAX_NEW_PER_TICK = 1   # 한 번 점검에 만드는 티켓 수
MAX_OPEN_IDLE = 3      # 동시에 열려 있는 자동 일감 수
COOLDOWN_H = 24        # 같은 후보를 다시 쓰기까지
PRIORITY = 5           # 낮은 편(1이 가장 급함). 진짜 일을 밀어내지 않게.
SOURCE_TAG = "idle_work"
NO_EVENT = False


# ---------------------------------------------------------------- 기본 도구
def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def parse_ts(ts):
    try:
        return time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return 0


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- 읽기: 에이전트·큐
def fetch_backlog(backlog_file=None):
    if backlog_file:
        return read_json(backlog_file, {})
    try:
        with urllib.request.urlopen(BACKLOG, timeout=12) as r:
            return json.load(r)
    except Exception:
        pass
    return read_json(SNAPSHOT, {})


def agents(d):
    out = []
    for a in d.get("agents") or []:
        who = (a.get("who") or "").lower()
        if not who:
            continue
        out.append({"who": who, "name": a.get("name") or who,
                    "active": [i.get("id") for i in (a.get("active") or [])],
                    "last": a.get("last_activity") or "",
                    "working": bool(a.get("working")),
                    "state": a.get("state") or ""})
    return out


def idle_agents(d, idle_min=IDLE_MIN):
    """티켓 없이 조용한 사람. 활동 기록이 아예 없으면(미확인) 세지 않아요."""
    now = time.time()
    idle = []
    for a in agents(d):
        if a["active"] or a["working"]:
            continue
        t = parse_ts(a["last"])
        if not t:
            continue
        quiet = (now - t) / 60
        if quiet >= idle_min:
            idle.append({**a, "quiet_min": int(quiet)})
    idle.sort(key=lambda x: -x["quiet_min"])
    return idle


def read_meta(path):
    try:
        head = Path(path).read_text(encoding="utf-8", errors="replace")[:2000]
    except Exception:
        return {}
    m = re.match(r"^---\n(.*?)\n---\n", head, re.S)
    if not m:
        return {}
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.split("#")[0].strip().strip('"').strip("'")
    if not meta.get("title"):
        # queue_board 는 제목을 앞머리가 아니라 본문 첫 줄(# 제목)에 적어요
        body = Path(path).read_text(encoding="utf-8", errors="replace")
        for line in body.splitlines():
            if line.startswith("# "):
                meta["title"] = line[2:].strip()
                break
    return meta


def tickets(root, cols=("대기", "진행중")):
    out = []
    for col in cols:
        for p in sorted((Path(root) / col).glob("*.md")):
            if ".bak" in p.name:
                continue
            m = read_meta(p)
            out.append({"col": col, "file": p.name, "path": str(p),
                        "id": m.get("id") or p.stem, "title": m.get("title") or "",
                        "owner": (m.get("owner") or "any").lower(),
                        "source": m.get("source") or "",
                        "created": m.get("created") or ""})
    return out


def open_idle_tickets(root):
    return [t for t in tickets(root) if t["source"].startswith(SOURCE_TAG)]


# ---------------------------------------------------------------- 일감 후보
def load_pool(path=POOL_JSON):
    data = read_json(path, [])
    if isinstance(data, dict):
        data = data.get("items") or []
    return [c for c in data if isinstance(c, dict) and c.get("key") and c.get("title")]


def pool_markdown(pool):
    lines = ["# 일감 후보 (놀면 일을 만들어요 · #261212-203)", "",
             "에이전트가 티켓 없이 10분 넘게 조용하면 `idle_work.py tick` 이 여기서 하나 꺼내",
             "`owner=any` 티켓으로 대기열에 올려요. 누구든 가져가면 돼요.",
             "", f"- 후보 {len(pool)}개 · 같은 후보는 {COOLDOWN_H}시간에 한 번 · 동시에 최대 {MAX_OPEN_IDLE}건",
             "", "| 번호 | 일감 | 규모 | 예상 | 무엇을 하나 |", "|---|---|---|---|---|"]
    for i, c in enumerate(pool, 1):
        what = " / ".join(c.get("할일") or [])[:160]
        lines.append(f"| {i} | {c['title']} | {c.get('size', '작음')} | {c.get('est', '30분')} | {what} |")
    lines += ["", "## 공통 안전 규칙", "",
              "- 지우님 허락 없이 지우기·결제·계정 변경은 하지 않아요.",
              "- 비밀 파일(토큰·비밀번호)과 금지 경로(`/mnt/nas_10tb/인우/`)는 열지 않아요.",
              "- 확인한 것과 확인 못 한 것을 나눠서, 쉬운 말로 한 장으로 남겨요.",
              "", "정본: `공유/일감_후보.json` · 도구: `~/.hermes/scripts/idle_work.py`", ""]
    return "\n".join(lines)


def pick_candidate(pool, state, open_keys):
    used = state.get("used") or {}
    now = time.time()
    for c in pool:
        key = c["key"]
        if key in open_keys:
            continue
        last = parse_ts(used.get(key, ""))
        if last and now - last < COOLDOWN_H * 3600:
            continue
        return c
    return None


# ---------------------------------------------------------------- 쓰기: 티켓·기록
def ticket_body(c, idle_names):
    lines = [f"# {c['title']}", "",
             f"자동으로 만든 일감이에요 (#{SOURCE_TAG}). 놀고 있던 사람: {idle_names or '없음'}.", "",
             "## 무엇을 하나", ""]
    for step in c.get("할일") or []:
        lines.append(f"- {step}")
    lines += ["", "## 확인", "", f"- {c.get('확인') or '한 장으로 정리해서 받을곳에 남겨요.'}", "",
              "## 하지 말 것", "",
              "- 지우님 허락 없이 지우기·결제·계정 바꾸기 (이 일감은 읽고 정리만 해요).",
              "- 비밀 파일(토큰·비밀번호) 열기, 금지 경로(`/mnt/nas_10tb/인우/`) 접근.",
              ""]
    return "\n".join(lines).rstrip()


def create_ticket(c, root, idle_names, dry_run=False, owner="any"):
    root = Path(root)
    title = c["title"]
    body = ticket_body(c, idle_names)
    if dry_run:
        return {"dry_run": True, "title": title, "key": c["key"]}
    cmd = [sys.executable, str(QUEUE_TOOL), "--root", str(root), "--no-event", "add",
           "--title", title, "--owner", owner, "--priority", str(PRIORITY),
           "--size", c.get("size") or "작음", "--est", c.get("est") or "30분",
           "--source", f"{SOURCE_TAG}:{c['key']}", "--content", body]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        return {"ok": False, "rc": proc.returncode, "out": out, "err": err}
    m = re.search(r"\[([0-9A-Za-z\-]+)\]", out)
    return {"ok": True, "id": m.group(1) if m else "", "file": "", "out": out, "title": title}


def post_event(to, task, summary, status="assigned"):
    if NO_EVENT:
        return None
    body = json.dumps({"source": SOURCE_TAG, "to": to, "task": task,
                       "status": status, "summary": summary}, ensure_ascii=False).encode()
    for url in EVENTS:
        try:
            req = urllib.request.Request(url, data=body, method="POST",
                                         headers={"Authorization": f"Bearer {TOKEN}",
                                                  "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read(200)
            return url
        except Exception:
            continue
    return None


def log_line(text, path=LOG):
    if NO_EVENT:
        return
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# 놀면 일을 만들어요 — 기록\n\n"
                            "에이전트가 놀 때 만든 일감과 결과만 한 줄씩 적어요.\n\n", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"- {now_iso()} {text}\n")
    except Exception:
        pass


# ---------------------------------------------------------------- 명령
def cmd_status(a):
    d = fetch_backlog(a.backlog_file)
    idle = idle_agents(d, a.idle_min)
    pool = load_pool(a.pool)
    state = read_json(a.state, {})
    opened = open_idle_tickets(a.root)
    print(f"# 놀고 있는 사람 점검 ({now_iso()})")
    print(f"- 기준: 티켓 없이 {a.idle_min}분 넘게 조용한 사람")
    if idle:
        for x in idle:
            print(f"  · {x['name']}({x['who']}) — {x['quiet_min']}분째 조용")
    else:
        print("  · 없음 (모두 일하는 중이거나 신호가 막 들어왔어요)")
    print(f"- 열려 있는 자동 일감: {len(opened)}/{MAX_OPEN_IDLE}")
    for t in opened:
        print(f"  · [{t['id']}] {t['col']} · {t['title'][:50]} ({t['source']})")
    used = state.get("used") or {}
    fresh = [c for c in pool if not used.get(c["key"])]
    print(f"- 후보 {len(pool)}개 · 아직 한 번도 안 쓴 후보 {len(fresh)}개")
    print(f"- 오늘 만든 일감: {state.get('date', '-')} 기준 {len(state.get('created') or [])}건")
    return 0


def cmd_pool(a):
    pool = load_pool(a.pool)
    state = read_json(a.state, {})
    used = state.get("used") or {}
    if a.md:
        Path(a.pool_md).write_text(pool_markdown(pool), encoding="utf-8")
        print(f"사람이 읽는 목록을 다시 썼어요: {a.pool_md} (후보 {len(pool)}개)")
        return 0
    print(f"# 일감 후보 {len(pool)}개")
    for i, c in enumerate(pool, 1):
        u = used.get(c["key"])
        mark = f" · 마지막 {u}" if u else " · 아직 안 씀"
        print(f"{i:2d}. [{c['key']}] {c['title']} ({c.get('size', '작음')}, {c.get('est', '30분')}){mark}")
    return 0


def cmd_tick(a):
    root = Path(a.root)
    d = fetch_backlog(a.backlog_file)
    idle = idle_agents(d, a.idle_min)
    pool = load_pool(a.pool)
    state = read_json(a.state, {})
    opened = open_idle_tickets(root)
    open_keys = {t["source"].split(":", 1)[1] for t in opened if ":" in t["source"]}
    today = time.strftime("%Y-%m-%d")
    if state.get("date") != today:
        state = {"date": today, "created": [], "used": state.get("used") or {}}
    names = ", ".join(x["name"] for x in idle)

    if not idle:
        print("IDLE_NONE: 놀고 있는 사람 없음 — 일감 안 만듦")
        return 0
    if len(opened) >= MAX_OPEN_IDLE:
        print(f"IDLE_OPEN_CAP: 자동 일감 {len(opened)}건이 이미 열려 있음 — 안 만듦")
        return 0
    cand = pick_candidate(pool, state, open_keys)
    if not cand:
        print("POOL_EMPTY: 쓸 수 있는 후보 없음 (다 열려 있거나 24시간 안에 씀)")
        return 0

    made = 0
    for i in range(0, min(a.max_new, MAX_NEW_PER_TICK)):
        if not cand:
            break
        res = create_ticket(cand, root, names, dry_run=a.dry_run, owner=a.owner)
        if res.get("dry_run"):
            print(f"[미리보기] 만들 티켓: {res['title']} · 후보 {res['key']} · 놀던 사람: {names}")
            made += 1
        elif res.get("ok"):
            state.setdefault("created", []).append({"id": res.get("id"), "key": cand["key"], "at": now_iso()})
            state.setdefault("used", {})[cand["key"]] = now_iso()
            write_json(a.state, state)
            log_line(f"일감 만듦 [{res.get('id')}] {cand['title']} · 놀던 사람: {names}")
            post_event(a.owner, f"[{res.get('id')}] 놀 때 할 일: {cand['title']}",
                       f"놀고 있던 사람({names})이 있어서 후보 '{cand['key']}'로 일감을 만들었어요. 누구든 가져가세요.")
            print(f"IDLE_MADE: [{res.get('id')}] {cand['title']} (후보 {cand['key']}, 놀던 사람: {names})")
            made += 1
        else:
            print(f"IDLE_FAIL: {res.get('out')} {res.get('err')}")
            return 1
        open_keys.add(cand["key"])
        cand = pick_candidate(pool, state, open_keys)
    if made == 0:
        print("IDLE_NONE_MADE")
    return 0


def cmd_hand(a):
    """놀고 있는 내가 직접 부를 때: 후보 하나를 내 이름으로 받아요."""
    root = Path(a.root)
    pool = load_pool(a.pool)
    state = read_json(a.state, {})
    opened = open_idle_tickets(root)
    open_keys = {t["source"].split(":", 1)[1] for t in opened if ":" in t["source"]}
    mine = [t for t in opened if t["owner"] == (a.who or "").lower()]
    if mine:
        print(f"이미 내 앞으로 열린 자동 일감이 있어요: [{mine[0]['id']}] {mine[0]['title']}")
        return 0
    cand = pick_candidate(pool, state, open_keys)
    if not cand:
        print("POOL_EMPTY: 지금 꺼낼 후보가 없어요")
        return 0
    d = fetch_backlog(a.backlog_file)
    names = f"{a.who} (본인 신청)"
    res = create_ticket(cand, root, names, dry_run=a.dry_run, owner=(a.who or "any").lower())
    if res.get("dry_run"):
        print(f"[미리보기] {res['title']} (후보 {res['key']})")
        return 0
    if not res.get("ok"):
        print(f"IDLE_FAIL: {res.get('out')} {res.get('err')}")
        return 1
    state.setdefault("used", {})[cand["key"]] = now_iso()
    write_json(a.state, state)
    log_line(f"본인 신청 [{res.get('id')}] {cand['title']} · {a.who}")
    print(f"IDLE_MADE: [{res.get('id')}] {cand['title']} → {a.who}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="놀면 일을 만들어요 (자동 일감)")
    p.add_argument("--root", default=str(QUEUE), help="백로그 큐 폴더")
    p.add_argument("--pool", default=str(POOL_JSON))
    p.add_argument("--pool-md", default=str(POOL_MD))
    p.add_argument("--state", default=str(STATE))
    p.add_argument("--backlog-file", default=None, help="시험용: 백로그 JSON 파일")
    p.add_argument("--idle-min", type=int, default=IDLE_MIN)
    p.add_argument("--no-event", action="store_true", help="시험용: /events·기록 파일에 쓰지 않음")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sp = sub.add_parser("pool"); sp.add_argument("--md", action="store_true")
    sp = sub.add_parser("tick")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--max-new", type=int, default=MAX_NEW_PER_TICK)
    sp.add_argument("--owner", default="any")
    sp = sub.add_parser("hand")
    sp.add_argument("--who", default="pickle_2")
    sp.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    global NO_EVENT
    NO_EVENT = bool(a.no_event)
    return {"status": cmd_status, "pool": cmd_pool, "tick": cmd_tick, "hand": cmd_hand}[a.cmd](a)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
