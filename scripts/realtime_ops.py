#!/usr/bin/env python3
"""realtime_ops.py — 실시간 소통 다섯 가지 (2026-12-15, 티켓 261215-25, 뮤즈2).

사용자 승인 제안 다섯 가지를 한 도구로 만들었다. 전체 알림은 늘리지 않고
해당 한 명에게만 보내며, 보낸 기록을 남겨 같은 말을 반복하지 않는다.

  1) 모아보기 묶어 읽기
     realtime_ops.py digest <내이름> [--mark] [--expire-hours 48 --apply]
     realtime_ops.py digest --all            # 사람별 모아보기 안 읽은 건수만
  2) 막힌 일 전용 호출 (이유 분명한 대기 일만, 한 명씩, 답 없으면 다음 사람)
     realtime_ops.py unstick [--apply] [--limit 3] [--escalate-after-min 120]
  3) 파일 겹침 사전 확인 (시작 전에 묻기)
     realtime_ops.py file-check <내이름> <파일...> [--ask]
     겹치면 종료 코드 2, 안 겹치면 0.
  4) 제안 검토 담당 깨우기 (결재 검토 상태 기준, 담당 한 명만)
     realtime_ops.py review-wake [--apply] [--stale-min 30] [--limit 3]
  5) 완료 증거 보완 호출 (최근 완료 중 다섯 가지 빠진 것, 끝낸 사람에게만)
     realtime_ops.py evidence [--apply] [--recent 40] [--limit 3]

  6) 팀 단위 협업 (대표 한 명만 깨우고 나머지는 모아보기로만)
     realtime_ops.py team <보내는사람> <총괄팀|실행팀|지원팀> "내용" [--ticket 261215-29] [--urgent]
  7) 총괄팀 질의 (뮤즈1·뮤즈2 중 한 명에게만)
     realtime_ops.py ask-hq <보내는사람> "질문" [--ticket 번호] [--urgent]
  8) 총괄팀 지시 (티켓 번호 없으면 안 보내짐)
     realtime_ops.py direct <총괄팀사람> <팀이름|사람이름> "지시" --ticket 번호
  9) 지원팀 지원 요청 (확인할 자리와 끝난 모양 필수)
     realtime_ops.py support <보내는사람> "요청" --kind 조사|검수|복합 --where "폴더/파일" --done "끝난 모양" [--ticket 번호]
 10) 답 기다리는 호출 보기와 다음 사람 넘기기
     realtime_ops.py pending [--apply]     # --apply 면 2시간 넘게 안 읽은 건 다음 사람에게
     realtime_ops.py hq-queue              # 총괄팀이 답할 질의만

  realtime_ops.py all [--apply]   # 점검 묶음용 (새 타이머 없음)

기본은 미리보기(dry-run)다. 실제로 보내려면 --apply 를 붙인다.
쉬는 사람(제미나이 다섯, 피클1, 피클2)은 깨우지 않는다.
보낸 기록: ~/.hermes/state/realtime_ops.json (같은 건 6시간 안 재전송 금지)
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home()
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
INBOX_DIR = HOME / ".hermes" / "inbox"
STATE_PATH = HOME / ".hermes" / "state" / "realtime_ops.json"
EVENTS_URL = "http://127.0.0.1:8090/events"
TOKEN_FILE = HOME / ".hermes" / "registry" / "secrets" / "factory_supervisor.secret"
KST = timezone(timedelta(hours=9))

RESTING = {"gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5", "pickle", "pickle_4"}
KR = {"keyring": "키링1", "keyring_4": "키링4", "keyring_3": "키링3", "keyring_2": "키링2",
      "keyring_5": "키링5", "pickle_3": "피클3", "pickle_2": "피클4", "pickle": "피클1",
      "pickle_4": "피클2", "muse": "뮤즈1", "muse_2": "뮤즈2", "hermes": "헤르메스",
      "hermes_2": "헤르메스2", "queing": "큐잉1", "queing_2": "큐잉2", "queing": "큐"}
ALIAS = {v: k for k, v in KR.items()}
ALIAS.update({"키링": "keyring", "피클": "pickle", "뮤즈": "muse", "muse2": "muse_2"})
TEAM_CHAIN = {
    "총괄팀": ["muse", "muse_2"],
    "실행팀": ["keyring", "keyring_4", "keyring_3", "keyring_2", "keyring_5", "pickle_3", "pickle_2"],
    "지원팀": ["queing", "queing_2", "hermes", "hermes_2"],
}
FIVE = ["결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리"]


def kr(name):
    return KR.get(name, name)


def norm(name):
    n = str(name or "").strip().split()[0].strip("()") if str(name or "").strip() else ""
    return ALIAS.get(n, n)


def now_ts():
    return time.time()


def parse_ts(v):
    try:
        return datetime.fromisoformat(str(v).replace(" ", "T")).timestamp()
    except Exception:
        return 0.0


# ---------- 상태 / 전송 ----------
def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def recently_sent(st, key, hours=6):
    return now_ts() - float((st.get("sent") or {}).get(key, 0)) < hours * 3600


def person_cooldown(st, kind, person, hours=2):
    """같은 사람에게 같은 종류 호출을 2시간 안에 또 보내지 않는다."""
    for k, at in (st.get("sent") or {}).items():
        if k.startswith(kind + ":") and k.endswith(":" + person) and now_ts() - float(at) < hours * 3600:
            return True
    return False


def mark_sent(st, key):
    st.setdefault("sent", {})[key] = now_ts()


def send(to, summary, level="next", source="muse_2", task="실시간 소통 (261215-25)"):
    """한 명에게만 쪽지. level=now 면 받는 쪽 깨우기까지 이어진다(inbox_mod)."""
    if to in RESTING:
        return {"ok": False, "skipped": "쉬는 사람"}
    payload = {"source": source, "to": to, "summary": summary, "level": level,
               "task": task}
    headers = {"Content-Type": "application/json"}
    try:
        tk = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        tk = ""
    if tk:
        headers["Authorization"] = "Bearer " + tk
        headers["X-Factory-Token"] = tk
    req = urllib.request.Request(EVENTS_URL, data=json.dumps(payload, ensure_ascii=False).encode(),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode() or "{}")


# ---------- 티켓 읽기 ----------
def frontmatter(path):
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}, ""
    meta = {}
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            for line in text[3:end].splitlines():
                m = re.match(r"^([A-Za-z_가-힣]+):\s*(.*)$", line)
                if m:
                    meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
            body = text[end + 4:]
    return meta, body


def tickets(folder):
    d = QUEUE / folder
    if not d.is_dir():
        return []
    return sorted([p for p in d.glob("*.md") if ".bak" not in p.name],
                  key=lambda p: p.stat().st_mtime, reverse=True)


def in_progress():
    out = []
    base = QUEUE / "진행중"
    if base.is_dir():
        for sub in sorted(base.iterdir()):
            if sub.is_dir():
                for p in sub.glob("*.md"):
                    if ".bak" not in p.name:
                        out.append((sub.name, p))
    return out


# ---------- 1) 모아보기 묶어 읽기 ----------
def inbox_rows(agent):
    f = INBOX_DIR / (agent + ".jsonl")
    rows = []
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
    return rows


def read_ids(agent):
    f = INBOX_DIR / (agent + ".read.json")
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def mark_read(agent, ids):
    if not ids:
        return 0
    st = read_ids(agent)
    when = datetime.now(KST).isoformat(timespec="seconds")
    n = 0
    for i in ids:
        if i and i not in st:
            st[i] = when
            n += 1
    f = INBOX_DIR / (agent + ".read.json")
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)
    return n


def level_of(rec):
    lv = str(rec.get("level") or "").strip().lower()
    if lv in ("now", "next", "digest"):
        return lv
    return "now" if rec.get("urgent") else "next"


def digest_rows(agent, old_hours=12):
    """모아보기(digest) + 오래된 일반(next) 쪽지. digest 등급을 아직 아무도
    안 쓰는 상태라, 12시간 지난 일반 쪽지도 모아보기 후보로 묶는다."""
    read = read_ids(agent)
    out = []
    for r in inbox_rows(agent):
        if r.get("id") in read:
            continue
        lv = level_of(r)
        if lv == "digest":
            out.append(r)
        elif lv == "next" and parse_ts(r.get("ts")) and \
                now_ts() - parse_ts(r.get("ts")) > old_hours * 3600:
            out.append(r)
    return out


def cmd_digest(args):
    if args.all:
        counts = {}
        for f in sorted(INBOX_DIR.glob("*.jsonl")):
            agent = f.stem
            if agent.endswith(".urgent") or agent == "all":
                continue
            n = len(digest_rows(agent))
            if n:
                counts[agent] = n
        if not counts:
            print("모아보기 안 읽은 쪽지 없음")
        else:
            print("모아보기 안 읽은 쪽지: " + ", ".join(
                "%s %d건" % (kr(k), v) for k, v in sorted(counts.items(), key=lambda x: -x[1])))
        return 0
    agent = norm(args.agent)
    rows = digest_rows(agent)
    if not rows:
        print("%s 모아보기 새 쪽지 없음" % kr(agent))
        return 0
    by_src = defaultdict(list)
    for r in rows:
        by_src[r.get("source") or "?"].append(r)
    print("%s 모아보기 %d건 (보낸 사람 %d명) — 한 번에 묶어 읽으세요"
          % (kr(agent), len(rows), len(by_src)))
    for src, items in sorted(by_src.items(), key=lambda x: -len(x[1])):
        print("- %s %d건" % (kr(src), len(items)))
        for r in items[-3:]:
            print("    %s %s" % (str(r.get("ts") or "")[5:16],
                                  str(r.get("summary") or "")[:90]))
        if len(items) > 3:
            print("    … 앞의 %d건은 같은 묶음이라 줄였어요" % (len(items) - 3))
    expired = [r for r in rows
               if parse_ts(r.get("ts")) and now_ts() - parse_ts(r.get("ts")) > args.expire_hours * 3600]
    if expired:
        print("오래된 모아보기 %d건(%d시간 지남)은 읽지 않아도 되는 것으로 정리할 수 있어요"
              % (len(expired), args.expire_hours))
        if args.apply:
            n = mark_read(agent, [r.get("id") for r in expired])
            print("정리했어요: %d건 읽음 처리" % n)
    if args.mark:
        n = mark_read(agent, [r.get("id") for r in rows])
        print("묶음 전체 %d건 읽음 처리했어요" % n)
    return 0


# ---------- 2) 막힌 일 전용 호출 ----------
def blocked_chain(meta):
    chain = []
    owner = norm(meta.get("owner") or "")
    if owner and owner not in ("any", "all") and owner not in RESTING:
        chain.append(owner)
    dec = str(meta.get("decision_owner") or "").strip()
    for team, members in TEAM_CHAIN.items():
        if team in dec:
            chain += [m for m in members if m not in chain and m not in RESTING]
    if "muse_2" not in chain:
        chain.append("muse_2")
    return chain


def cmd_unstick(args):
    st = load_state()
    esc = st.setdefault("unstick", {})
    today = datetime.now(KST).strftime("%Y-%m-%d")
    sent = 0
    checked = 0
    for p in tickets("대기"):
        meta, _ = frontmatter(p)
        reason = (meta.get("blocked_reason") or "").strip()
        if not reason:
            continue
        if str(meta.get("wait_human") or "").lower() in ("yes", "true"):
            continue  # 사장님 결정 대기 — 깨우지 않는다
        from datetime import datetime as _dt
        from ticket_bug_scan import resume_due_now
        if str(meta.get("resume_after") or "").strip() and not resume_due_now(meta.get("resume_after"), _dt.now()):
            continue  # 재개 시각이 미래
        checked += 1
        tid = meta.get("id") or p.stem
        chain = blocked_chain(meta)
        rec = esc.get(tid) or {}
        idx = int(rec.get("idx", 0))
        last = float(rec.get("at", 0))
        # 답(읽음)이 없으면 다음 사람으로
        if rec and now_ts() - last >= args.escalate_after_min * 60:
            prev = rec.get("to")
            if prev and rec.get("event_id") not in read_ids(prev):
                idx = min(idx + 1, len(chain) - 1)
        target = chain[idx] if chain else "muse_2"
        key = "unstick:%s:%s" % (tid, target)
        if recently_sent(st, key, hours=6) or person_cooldown(st, "unstick", target):
            continue
        title = meta.get("title") or p.stem
        msg = ("막힌 일 전용 호출이에요. '%s' 일이 %s 이유로 멈춰 있어요. "
               "결정 한 줄을 남기거나, 맡을 사람을 정해 주세요. 답이 없으면 다음 분께 넘깁니다."
               % (title[:60], reason[:80]))
        print("%s → %s님: %s" % (tid, kr(target), title[:50]))
        if args.apply:
            res = send(target, msg, level="now")
            if res.get("ok"):
                mark_sent(st, key)
                esc[tid] = {"idx": idx, "to": target, "at": now_ts(),
                            "event_id": res.get("id")}
                sent += 1
            else:
                print("  보내지 못했어요: %s" % str(res)[:120])
        else:
            sent += 1
        if sent >= args.limit:
            break
    if args.apply:
        save_state(st)
    print("막힌 일 %d건 확인, %s %d건" % (checked, "호출" if args.apply else "호출 예정", sent))
    return 0


# ---------- 3) 파일 겹침 사전 확인 ----------
def file_set(meta):
    raw = ",".join(str(meta.get(k) or "") for k in ("files", "wait_file"))
    out = set()
    for part in re.split(r"[,;\s]+", raw):
        part = part.strip().strip("`\"'")
        if part:
            out.add(os.path.basename(part))
    return out


def cmd_file_check(args):
    agent = norm(args.agent)
    want = {os.path.basename(f) for f in args.files}
    hits = []
    for holder, p in in_progress():
        if holder == agent:
            continue
        meta, body = frontmatter(p)
        overlap = want & file_set(meta)
        if not overlap:
            # files 칸이 비어 있는 티켓이 많아 본문 언급도 본다
            overlap = {w for w in want if w in body}
        if overlap:
            hits.append((holder, p, sorted(overlap), meta))
    if not hits:
        print("겹침 없음: %s — 바로 시작해도 돼요" % ", ".join(sorted(want)))
        return 0
    for holder, p, overlap, meta in hits:
        print("겹침: %s 를 %s님이 '%s' 일로 잡고 있어요"
              % (", ".join(overlap), kr(holder), (meta.get("title") or p.stem)[:50]))
        if args.ask and holder not in RESTING:
            msg = ("파일 겹침 사전 확인이에요. %s님이 %s 를 시작하려는데 "
                   "지금 잡고 계신 일과 겹쳐요. 언제쯤 놓으실지 한 줄만 답해 주세요."
                   % (kr(agent), ", ".join(overlap)))
            res = send(holder, msg, level="next", source=agent if agent else "muse_2")
            print("  %s님께 물었어요 (%s)" % (kr(holder), "보냄" if res.get("ok") else res))
    return 2


# ---------- 4) 제안 검토 담당 깨우기 ----------
def cmd_review_wake(args):
    state_file = QUEUE / "제안함" / "_결재검토상태.json"
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except Exception as e:
        print("결재 검토 상태를 읽지 못했어요: %s" % e)
        return 1
    st = load_state()
    sent = 0
    stale = 0
    # 261220-WAKE1: 보관·종료된 건, 지금 단계가 아닌 쪽 담당, 이미 의견이 있는 건은
    # 부르지 않는다. 실물이 제안함에 없는데 상태 JSON 만 남아 같은 호출이 반복되던 것.
    # 기준은 261219-932 집계 쪽(실물 없음 제외)과 같게 맞춘다.
    prop_dir = QUEUE / "제안함"
    try:
        active_names = {p.name for p in prop_dir.glob("*.md")
                        if ".bak" not in p.name and not p.name.startswith("_")}
    except OSError:
        active_names = set()
    active_names.discard("orphan_목록.md")
    TERMINAL_STAGES = ("done", "boss", "보강요청", "자동닫기후보")
    # 근거없음_*.md 는 지원팀 보고서지 결재 검토할 제안 문서가 아니다.
    NOT_PROPOSAL = ("근거없음",)
    skipped = Counter()
    for fname, entry in data.items():
        if not isinstance(entry, dict):
            continue
        cur_stage = str(entry.get("stage") or "dev")
        if cur_stage in TERMINAL_STAGES:
            skipped["이미 끝난 결재"] += 1
            continue
        if fname.startswith(NOT_PROPOSAL):
            skipped["제안 문서 아님"] += 1
            continue
        if entry.get("orphan") or fname not in active_names:
            skipped["제안함에 실물 없음"] += 1
            continue
        for stage in ("dev", "coord"):
            cur = entry.get(stage) or {}
            reviewer = norm(cur.get("reviewer") or "")
            assigned = float(cur.get("assigned_at") or 0)
            if not reviewer or reviewer in RESTING or not assigned:
                continue
            if cur.get("verdict"):
                skipped["이미 의견 있음"] += 1
                continue
            if stage != cur_stage:
                skipped["지금 단계 아님"] += 1
                continue
            if now_ts() - assigned < args.stale_min * 60:
                continue
            stale += 1
            key = "review:%s:%s:%s" % (fname, stage, reviewer)
            if recently_sent(st, key, hours=6) or person_cooldown(st, "review", reviewer):
                continue
            team = "실행팀" if stage == "dev" else "총괄팀"
            title = entry.get("title") or fname
            msg = ("제안 검토 호출이에요. %s 의견이 비어 '%s' 결재가 막혀 있어요. "
                   "찬성·주의·반대 중 하나로 한두 줄만 남겨 주세요. 기안 본인은 검토할 수 없어요."
                   % (team, str(title)[:50]))
            print("%s %s 검토 → %s님" % (fname[:40], team, kr(reviewer)))
            if args.apply:
                res = send(reviewer, msg, level="now")
                if res.get("ok"):
                    mark_sent(st, key)
                    sent += 1
                else:
                    print("  보내지 못했어요: %s" % str(res)[:120])
            else:
                sent += 1
            if sent >= args.limit:
                break
        if sent >= args.limit:
            break
    if args.apply:
        save_state(st)
    if skipped:
        print("걸러낸 건: " + " · ".join("%s %d" % (k, v) for k, v in skipped.most_common()))
    print("오래 비어 있는 검토 %d건 확인, %s %d건"
          % (stale, "깨움" if args.apply else "깨울 예정", sent))
    return 0


# ---------- 5) 완료 증거 보완 호출 ----------
def cmd_evidence(args):
    st = load_state()
    sent = 0
    weak = 0
    for p in tickets("완료")[:args.recent]:
        meta, body = frontmatter(p)
        missing = [f for f in FIVE if not re.search(re.escape(f) + r"\s*[:：]\s*\S", body)]
        if not missing:
            continue
        weak += 1
        who = norm(meta.get("claimed_by") or meta.get("owner") or "")
        if not who or who in ("any", "all") or who in RESTING:
            continue
        tid = meta.get("id") or p.stem
        key = "evidence:%s:%s" % (tid, who)
        if recently_sent(st, key, hours=24):
            continue
        title = meta.get("title") or p.stem
        msg = ("완료 증거 보완 호출이에요. '%s' 완료 기록에 %s 가 비어 있어요. "
               "확인한 자리와 건수, 증거 파일을 티켓에 한 줄씩 채워 주세요."
               % (str(title)[:50], ", ".join(missing)))
        print("%s → %s님 (빠짐: %s)" % (tid, kr(who), ", ".join(missing)))
        if args.apply:
            res = send(who, msg, level="next")
            if res.get("ok"):
                mark_sent(st, key)
                sent += 1
            else:
                print("  보내지 못했어요: %s" % str(res)[:120])
        else:
            sent += 1
        if sent >= args.limit:
            break
    if args.apply:
        save_state(st)
    print("최근 완료 %d건 중 증거 약한 것 %d건, %s %d건"
          % (args.recent, weak, "보완 호출" if args.apply else "호출 예정", sent))
    return 0


# ---------- 6~10) 팀·총괄·지원 소통 길 (261215-29) ----------
HQ = ["muse", "muse_2"]
SUPPORT_CHAINS = {
    "복합": ["queing", "queing_2", "hermes", "hermes_2"],
    "조사": ["hermes", "hermes_2", "queing", "queing_2"],
    "검수": ["hermes", "hermes_2", "queing", "queing_2"],
    "문서": ["hermes", "hermes_2", "queing", "queing_2"],
}
TEAM_ALIAS = {"총괄": "총괄팀", "실행": "실행팀", "지원": "지원팀",
              "총괄팀": "총괄팀", "실행팀": "실행팀", "지원팀": "지원팀"}


def load_score(person, order=0):
    """들고 있는 일과 안 읽은 쪽지가 적을수록 낮다. 순서는 분업 우선순위."""
    busy = sum(1 for holder, _ in in_progress() if holder == person)
    read = read_ids(person)
    unread = sum(1 for r in inbox_rows(person) if r.get("id") not in read)
    return busy * 10 + unread / 10.0 + order * 3, busy, unread


def pick(chain, exclude="", order_penalty=True):
    cands = []
    for i, m in enumerate(chain):
        if m in RESTING or m == exclude:
            continue
        score, busy, unread = load_score(m, i if order_penalty else 0)
        cands.append((score, i, m, busy, unread))
    if not cands:
        return None
    cands.sort()
    return cands[0][2]


def route_send(kind, frm, team, chain, summary, level="next", ticket="", dry=False):
    """대표 한 명만 깨우고, 같은 팀 나머지는 모아보기로만 받는다."""
    rep = pick(chain, exclude=frm)
    if not rep:
        print("보낼 사람이 없어요 (쉬는 사람만 남음)")
        return None
    others = [m for m in chain if m not in RESTING and m != frm and m != rep]
    print("%s 대표: %s님 (깨움) / 모아보기: %s"
          % (team, kr(rep), ", ".join(kr(o) for o in others) or "없음"))
    if dry:
        print("[미리보기] %s" % summary[:160])
        return rep
    st = load_state()
    dedupe = "%s:%s:%s" % (kind, frm, summary[:80])
    if recently_sent(st, dedupe, hours=0.5):
        print("같은 내용을 방금 보냈어요. 중복이라 보내지 않습니다.")
        return None
    task = "소통 길 (%s)" % (ticket or "261215-29")
    res = send(rep, summary, level=level, source=frm, task=task)
    if not res.get("ok"):
        print("보내지 못했어요: %s" % str(res)[:160])
        return None
    mark_sent(st, dedupe)
    for o in others:
        send(o, "[모아보기] %s 대표 %s님께 간 내용이에요. 답은 대표만 하면 됩니다. %s"
             % (team, kr(rep), summary), level="digest", source=frm, task=task)
    threads = st.setdefault("threads", {})
    tid = "%s-%d-%s" % (kind, int(now_ts()), rep)
    threads[tid] = {"kind": kind, "from": frm, "team": team, "chain": chain,
                    "to": rep, "tried": [rep], "event_id": res.get("id"),
                    "ticket": ticket, "summary": summary[:200], "at": now_ts()}
    # 오래된 기록 정리 (7일)
    for k in [k for k, v in threads.items() if now_ts() - float(v.get("at", 0)) > 7 * 86400]:
        del threads[k]
    save_state(st)
    print("보냈어요: %s님께 (%s)" % (kr(rep), res.get("id")))
    return rep


def cmd_team(args):
    frm = norm(args.sender)
    team = TEAM_ALIAS.get(args.team)
    if not team:
        print("팀 이름은 총괄팀, 실행팀, 지원팀 중 하나예요")
        return 1
    msg = " ".join(args.message)
    summary = ("[%s 협업] %s님이 팀에 묻습니다. %s "
               "대표로 받으신 분만 답해 주세요. 나머지는 모아보기로만 받습니다."
               % (team, kr(frm), msg))
    if args.ticket:
        summary += " 관련 티켓 %s에 결정과 결과를 한 줄로 남겨 주세요." % args.ticket
    return 0 if route_send("team", frm, team, TEAM_CHAIN[team], summary,
                           level="now" if args.urgent else "next",
                           ticket=args.ticket, dry=args.dry) else 1


def cmd_ask_hq(args):
    frm = norm(args.sender)
    msg = " ".join(args.message)
    summary = ("[총괄팀 질의] %s님이 묻습니다. %s "
               "총괄팀 대표로 받으신 분만 답해 주세요. 답은 쪽지 답장으로 하고, "
               "결정은 관련 티켓에 한 줄로 남겨 주세요." % (kr(frm), msg))
    if args.ticket:
        summary += " 관련 티켓: %s" % args.ticket
    return 0 if route_send("ask-hq", frm, "총괄팀", HQ, summary,
                           level="now" if args.urgent else "next",
                           ticket=args.ticket, dry=args.dry) else 1


def cmd_direct(args):
    frm = norm(args.sender)
    if frm not in HQ + ["pickle", "pickle_4"]:
        print("총괄팀 지시는 총괄팀 사람만 보낼 수 있어요 (보낸 사람: %s)" % kr(frm))
        return 1
    msg = " ".join(args.message)
    summary = ("[총괄팀 지시] %s님이 지시합니다. 티켓 %s: %s "
               "티켓을 먼저 읽고 진행 기록을 남기며 해 주세요. 막히면 총괄팀 질의로 물어봐 주세요."
               % (kr(frm), args.ticket, msg))
    team = TEAM_ALIAS.get(args.target)
    if team:
        return 0 if route_send("direct", frm, team, TEAM_CHAIN[team], summary,
                               level="now" if args.urgent else "next",
                               ticket=args.ticket, dry=args.dry) else 1
    target = norm(args.target)
    if target in RESTING:
        print("%s님은 쉬는 중이라 깨우지 않아요. 팀 이름으로 보내면 다른 분이 받습니다." % kr(target))
        return 1
    print("지시 대상: %s님" % kr(target))
    if args.dry:
        print("[미리보기] %s" % summary[:160])
        return 0
    res = send(target, summary, level="now" if args.urgent else "next",
               source=frm, task="소통 길 (%s)" % args.ticket)
    print("보냈어요: %s" % res.get("id") if res.get("ok") else "보내지 못했어요: %s" % str(res)[:160])
    return 0 if res.get("ok") else 1


def cmd_support(args):
    frm = norm(args.sender)
    msg = " ".join(args.message)
    chain = SUPPORT_CHAINS[args.kind]
    summary = ("[지원팀 지원 요청·%s] %s님이 요청합니다. %s "
               "확인할 자리: %s / 끝난 모양: %s. "
               "확인한 자리와 건수, 증거 파일을 함께 남겨야 완료로 인정됩니다."
               % (args.kind, kr(frm), msg, args.where, args.done))
    if args.ticket:
        summary += " 관련 티켓: %s" % args.ticket
    return 0 if route_send("support", frm, "지원팀", chain, summary,
                           level="now" if args.urgent else "next",
                           ticket=args.ticket, dry=args.dry) else 1


def pending_threads(st=None):
    st = st or load_state()
    out = []
    for tid, t in sorted((st.get("threads") or {}).items(),
                         key=lambda kv: float(kv[1].get("at", 0))):
        to = t.get("to")
        if to and t.get("event_id") not in read_ids(to):
            out.append((tid, t))
    return out


def cmd_pending(args):
    st = load_state()
    rows = pending_threads(st)
    if args.kind:
        rows = [(i, t) for i, t in rows if t.get("kind") == args.kind]
    if not rows:
        print("답 기다리는 호출 없음")
        return 0
    moved = 0
    for tid, t in rows:
        age_min = int((now_ts() - float(t.get("at", 0))) / 60)
        print("- %s %s님 → %s님 (%s, %d분째 안 읽음) %s"
              % (t.get("kind"), kr(t.get("from")), kr(t.get("to")),
                 t.get("team"), age_min, str(t.get("summary") or "")[:70]))
        if args.apply and age_min >= args.after_min and moved < args.limit:
            chain = [m for m in (t.get("chain") or [])
                     if m not in RESTING and m not in (t.get("tried") or [])
                     and m != t.get("from")]
            nxt = pick(chain, exclude=t.get("from")) if chain else None
            if not nxt:
                print("  넘길 다음 사람이 없어요")
                continue
            res = send(nxt, "[넘겨받기] %s님이 %s에 보낸 내용이 %d분째 답이 없어 %s님께 넘깁니다. %s"
                       % (kr(t.get("from")), t.get("team"), age_min, kr(nxt),
                          t.get("summary")), level="next",
                       source=t.get("from") or "muse_2",
                       task="소통 길 (%s)" % (t.get("ticket") or "261215-29"))
            if res.get("ok"):
                t["to"] = nxt
                t.setdefault("tried", []).append(nxt)
                t["event_id"] = res.get("id")
                t["at"] = now_ts()
                moved += 1
                print("  → %s님께 넘겼어요" % kr(nxt))
    if args.apply:
        save_state(st)
        print("다음 사람에게 넘긴 것 %d건" % moved)
    return 0


def cmd_hq_queue(args):
    rows = [(i, t) for i, t in pending_threads() if t.get("kind") == "ask-hq"]
    if not rows:
        print("총괄팀이 답할 질의 없음")
        return 0
    for tid, t in rows:
        age_min = int((now_ts() - float(t.get("at", 0))) / 60)
        print("- %s님 질의 → %s님 (%d분째) %s"
              % (kr(t.get("from")), kr(t.get("to")), age_min,
                 str(t.get("summary") or "")[:90]))
    return 0



def main():
    ap = argparse.ArgumentParser(description="실시간 소통 다섯 가지")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("digest", help="모아보기 묶어 읽기")
    d.add_argument("agent", nargs="?", default="")
    d.add_argument("--all", action="store_true")
    d.add_argument("--mark", action="store_true", help="묶음 전체 읽음 처리")
    d.add_argument("--expire-hours", type=int, default=48)
    d.add_argument("--apply", action="store_true", help="오래된 모아보기 정리 실행")

    u = sub.add_parser("unstick", help="막힌 일 전용 호출")
    u.add_argument("--apply", action="store_true")
    u.add_argument("--limit", type=int, default=3)
    u.add_argument("--escalate-after-min", type=int, default=120)

    f = sub.add_parser("file-check", help="파일 겹침 사전 확인")
    f.add_argument("agent")
    f.add_argument("files", nargs="+")
    f.add_argument("--ask", action="store_true", help="잡고 있는 분께 언제 놓을지 묻기")

    r = sub.add_parser("review-wake", help="제안 검토 담당 깨우기")
    r.add_argument("--apply", action="store_true")
    r.add_argument("--stale-min", type=int, default=30)
    r.add_argument("--limit", type=int, default=3)

    e = sub.add_parser("evidence", help="완료 증거 보완 호출")
    e.add_argument("--apply", action="store_true")
    e.add_argument("--recent", type=int, default=40)
    e.add_argument("--limit", type=int, default=3)

    tm = sub.add_parser("team", help="팀 단위 협업 (대표 한 명만 깨움)")
    tm.add_argument("sender"); tm.add_argument("team"); tm.add_argument("message", nargs="+")
    tm.add_argument("--ticket", default=""); tm.add_argument("--urgent", action="store_true")
    tm.add_argument("--dry", action="store_true")

    ah = sub.add_parser("ask-hq", help="총괄팀 질의")
    ah.add_argument("sender"); ah.add_argument("message", nargs="+")
    ah.add_argument("--ticket", default=""); ah.add_argument("--urgent", action="store_true")
    ah.add_argument("--dry", action="store_true")

    dr = sub.add_parser("direct", help="총괄팀 지시 (티켓 번호 필수)")
    dr.add_argument("sender"); dr.add_argument("target"); dr.add_argument("message", nargs="+")
    dr.add_argument("--ticket", required=True); dr.add_argument("--urgent", action="store_true")
    dr.add_argument("--dry", action="store_true")

    sp = sub.add_parser("support", help="지원팀 지원 요청")
    sp.add_argument("sender"); sp.add_argument("message", nargs="+")
    sp.add_argument("--kind", choices=["조사", "검수", "문서", "복합"], default="조사")
    sp.add_argument("--where", required=True); sp.add_argument("--done", required=True)
    sp.add_argument("--ticket", default=""); sp.add_argument("--urgent", action="store_true")
    sp.add_argument("--dry", action="store_true")

    pd = sub.add_parser("pending", help="답 기다리는 호출 보기/넘기기")
    pd.add_argument("--apply", action="store_true")
    pd.add_argument("--after-min", type=int, default=120)
    pd.add_argument("--limit", type=int, default=3)
    pd.add_argument("--kind", default="")

    sub.add_parser("hq-queue", help="총괄팀이 답할 질의만")

    a = sub.add_parser("all", help="점검 묶음용 한 번에")
    a.add_argument("--apply", action="store_true")
    a.add_argument("--limit", type=int, default=3)

    args = ap.parse_args()
    if args.cmd == "digest":
        if not args.all and not args.agent:
            print("사용법: realtime_ops.py digest <내이름> 또는 digest --all")
            return 1
        return cmd_digest(args)
    if args.cmd == "unstick":
        return cmd_unstick(args)
    if args.cmd == "file-check":
        return cmd_file_check(args)
    if args.cmd == "review-wake":
        return cmd_review_wake(args)
    if args.cmd == "evidence":
        return cmd_evidence(args)
    if args.cmd == "team":
        return cmd_team(args)
    if args.cmd == "ask-hq":
        return cmd_ask_hq(args)
    if args.cmd == "direct":
        return cmd_direct(args)
    if args.cmd == "support":
        return cmd_support(args)
    if args.cmd == "pending":
        return cmd_pending(args)
    if args.cmd == "hq-queue":
        return cmd_hq_queue(args)
    if args.cmd == "all":
        print("[모아보기]")
        cmd_digest(argparse.Namespace(all=True, agent="", mark=False,
                                      expire_hours=48, apply=False))
        print("[막힌 일]")
        cmd_unstick(argparse.Namespace(apply=args.apply, limit=args.limit,
                                       escalate_after_min=120))
        print("[검토 담당]")
        cmd_review_wake(argparse.Namespace(apply=args.apply, stale_min=30, limit=args.limit))
        print("[증거 보완]")
        cmd_evidence(argparse.Namespace(apply=args.apply, recent=40, limit=args.limit))
        print("[답 기다리는 호출 넘기기]")
        cmd_pending(argparse.Namespace(apply=args.apply, after_min=120,
                                       limit=args.limit, kind=""))
        print("[파일 겹침] 시작 전에 file-check 로 따로 확인하세요")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
