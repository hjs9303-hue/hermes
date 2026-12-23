#!/usr/bin/env python3
"""조율 당번(분산 조율) — 누구든 조율할 수 있게, 한 명이 쉬어도 멈추지 않게 (지우님 #207).

한 줄: 조율은 이제 뮤즈 혼자 하는 게 아니에요. 당번표(임대)를 한 사람만 잡고,
그 사람이 막히거나 조용해지면 5분 안에 다음 사람에게 자동으로 넘어가요.

쓰는 법 (누구나):
  python3 ~/.hermes/scripts/coord_duty.py status                 # 지금 당번이 누구인지
  python3 ~/.hermes/scripts/coord_duty.py take   --who pickle_2  # 내가 조율 당번 잡기 (30분)
  python3 ~/.hermes/scripts/coord_duty.py brief  --who pickle_2  # 조율 안건 보기 (당번만)
  python3 ~/.hermes/scripts/coord_duty.py release --who pickle_2 # 당번 내려놓기
  python3 ~/.hermes/scripts/coord_duty.py tick                   # 타이머가 5분마다 부름

규칙 문서: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/분산_조율_규칙_20261212.md
읽기 전용 원칙: 티켓을 옮기거나 파일을 고치지 않아요. 판단·알림만 해요.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
QUEUE = SHARE / "백로그_큐" / "대기"
INPROG = SHARE / "백로그_큐" / "진행중"
LOCK = SHARE / ".coord_duty.lock"
LEASE = SHARE / "coord_duty.json"
LOG = SHARE / "coord_duty_log.md"

TOKEN = _hs_read("factory_supervisor")
# 공개 주소는 2026-12-13 TLS 장애로 계속 실패한다. 서버 안에서만 부르므로 로컬만 쓴다.
EVENTS = ["http://127.0.0.1:8090/events"]
BACKLOG = "http://127.0.0.1:8082/api/backlog"
SNAPSHOT = "/home/fred9303/.hermes/services/runtime/dashboard/hot_cache/backlog_snapshot.json"

LEASE_MIN = 30          # 당번 임기 (분)
SILENT_MIN = 20         # 이만큼 조용하면 다른 사람에게 넘긴다 (임기 안이라도)
LONG_WAIT_SEC = 2 * 3600
STALE_SEC = 2 * 3600
FM_HOURS = 6 * 3600

# 조율 당번 순서 — 앞쪽이 먼저. 뮤즈2(2026-12-13 합류 예정)까지 미리 넣어 둔다.
CHAIN = ["muse", "muse2", "pickle_2", "pickle", "queing", "keyring", "keyring_2",
         "keyring_3", "hermes", "hermes2", "pickle_3"]
NAME_KR = {"muse": "뮤즈", "muse2": "뮤즈2", "pickle": "피클", "pickle_2": "피클2",
           "pickle_3": "피클3", "keyring": "키링", "keyring_2": "키링2", "keyring_3": "키링3",
           "queing": "큐잉", "hermes": "헤르메스", "hermes2": "헤르메스2"}


def kr(who):
    return NAME_KR.get(who, who)


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def parse_ts(ts):
    try:
        return time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return 0


# ---------------------------------------------------------------- 잠금/임대
class FileLock:
    """당번표를 두 사람이 동시에 못 잡게 하는 짧은 잠금.

    mkdir 은 NAS에서도 한 번만 성공해요(원자적). 잡고 있던 프로세스가 죽어
    20초 넘게 남아 있으면 낡은 잠금으로 보고 치워요.
    """

    STALE = 20

    def __init__(self, path=LOCK, wait=8.0):
        self.path = path
        self.wait = wait

    def __enter__(self):
        deadline = time.time() + self.wait
        while True:
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > self.STALE:
                        os.rmdir(self.path)
                        continue
                except OSError:
                    pass
                if time.time() > deadline:
                    raise RuntimeError("당번표 잠금 대기 실패(다른 사람이 잡는 중)")
                time.sleep(0.2)

    def __exit__(self, *a):
        try:
            os.rmdir(self.path)
        except OSError:
            pass
        return False


def read_lease():
    try:
        return json.loads(LEASE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_lease(d):
    tmp = LEASE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, LEASE)


def log_line(text):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"- {now_iso()} {text}\n")
    except Exception as exc:
        print("[warn] 조율 기록 실패:", exc)


def log_tail(n=8):
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
        return lines[-n:]
    except Exception:
        return []


# ---------------------------------------------------------------- 상태 읽기
def fetch_backlog():
    try:
        with urllib.request.urlopen(BACKLOG, timeout=12) as r:
            return json.load(r)
    except Exception:
        pass
    try:
        with open(SNAPSHOT, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _parse_pending_file(p):
    try:
        head = p.read_text(encoding="utf-8", errors="replace")[:1500]
    except Exception:
        return None
    m = re.match(r"^---\n(.*?)\n---\n", head, re.S)
    if not m:
        return None
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.split("#")[0].strip().strip('"')
    try:
        rc = int(meta.get("return_count") or 0)
    except ValueError:
        rc = 0
    return {"id": meta.get("id") or p.stem, "file": p.name,
            "created": meta.get("created") or "",
            "owner": meta.get("owner") or "any",
            "prio": meta.get("prio") or meta.get("priority") or "",
            "resume_after": meta.get("resume_after") or "",
            "return_count": rc,
            "title": (meta.get("title") or p.stem)[:40]}


def pending():
    """대기열 목록. 261213-47: 안 바뀐 파일은 다시 읽지 않는다(캐시)."""
    try:
        from queue_scan_cache import scan
        items, changed, total = scan(QUEUE, _parse_pending_file, tag="coord_pending")
        if changed:
            log_line("대기열 %d건 중 %d건만 다시 읽음" % (total, changed))
        return items
    except Exception as exc:
        log_line("[queue-cache] %s" % exc)
    out = []
    try:
        names = sorted(QUEUE.glob("*.md"))
    except Exception:
        return out
    for p in names:
        if p.suffix != ".md" or ".bak" in p.name:
            continue
        d = _parse_pending_file(p)
        if d is not None:
            out.append(d)
    return out


def agents_now(d):
    out = []
    for a in d.get("agents") or []:
        who = (a.get("who") or "").lower()
        if not who:
            continue
        out.append({"who": who, "name": a.get("name") or kr(who),
                    "active": [i.get("id") for i in (a.get("active") or [])],
                    "last": a.get("last_activity") or "",
                    "busy": bool(a.get("busy") or a.get("active"))})
    return out


def idle_agents(d):
    return [a for a in agents_now(d) if not a["active"]]


# ---------------------------------------------------------------- 안건 만들기
def agenda(d=None):
    """지금 조율이 필요한 것만 골라 쉬운 말로. (판단만, 손대지 않음)"""
    d = d if d is not None else fetch_backlog()
    now = time.time()
    items = []
    tickets = pending()
    idle = idle_agents(d)
    idle_names = ", ".join(kr(a["who"]) for a in idle) or "없음"

    for t in tickets:
        c = parse_ts(t["created"])
        if t["resume_after"]:
            continue  # 잠근 티켓은 조율 대상 아님
        if c and now - c > LONG_WAIT_SEC:
            items.append({"kind": "long_wait", "id": t["id"],
                          "text": f"{t['id']} {t['title']} — {int((now - c) // 3600)}시간째 대기 (owner={t['owner']})",
                          "do": "가져갈 사람을 정하거나, 닫거나, 쪼개요"})
        if t["return_count"] >= 2:
            items.append({"kind": "repeated", "id": t["id"],
                          "text": f"{t['id']} {t['title']} — {t['return_count']}번 반납됨 (owner={t['owner']})",
                          "do": "막힌 이유를 확인하고 도와줄 사람을 붙여요"})
    # 진행중 2시간 넘게 갱신 없음
    for col in d.get("columns") or []:
        if col.get("key") != "진행중":
            continue
        for it in col.get("items") or []:
            ts = parse_ts(it.get("updated_iso") or it.get("claimed_at") or "")
            if ts and now - ts > STALE_SEC:
                items.append({"kind": "stale", "id": it.get("id"),
                              "text": f"{it.get('id')} {str(it.get('title') or '')[:40]} — {int((now - ts) // 3600)}시간째 갱신 없음 (잡은 사람 {it.get('owner') or it.get('agent') or '?'})",
                              "do": "살아 있는지 물어보고, 아니면 대기로 돌려요"})
    free = [t for t in tickets if not t["resume_after"]]
    if idle and free:
        items.append({"kind": "idle", "id": "-",
                      "text": f"일 안 하는 사람: {idle_names} · 대기 티켓 {len(free)}건",
                      "do": "한 사람에 1건씩 붙여요 (self_take.py)"})
    sig = "|".join(sorted(i["id"] + i["kind"] for i in items)) or "none"
    return {"items": items, "sig": sig, "idle": idle, "wait": len(free)}


def pick_next(d, agenda_items=None, exclude=None):
    """다음 당번 — 일 안 하는 사람 우선, 그다음 가장 오래 조용한 사람.

    exclude: 방금 임기가 끝났거나 조용해진 당번. 같은 사람에게 또 주지 않는다.
    """
    ag = agents_now(d)
    if not ag:
        return next((w for w in CHAIN if w != exclude), CHAIN[0])
    present = {a["who"] for a in ag}
    order = [w for w in CHAIN if w in present] + sorted(present - set(CHAIN))
    order = [w for w in order if w != exclude]
    if not order:
        return exclude or CHAIN[0]
    idle = [a["who"] for a in ag if not a["active"]]
    for w in order:
        if w in idle:
            return w
    # 다 바쁘면 가장 오래 조용한 사람
    return min(order, key=lambda w: parse_ts(next((a["last"] for a in ag if a["who"] == w), "")) or 0)


def supervisor_alive():
    """무토큰 감독관(factory-supervisor)이 도는 중인가.

    261213-42 / 피클 2026-12-13 06:06 규약: 일상 배정·QA는 감독관이 전담한다.
    감독관이 살아 있으면 조율 당번은 같은 배정 알림을 또 만들지 않는다(토큰 절약).
    """
    import subprocess
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", "--quiet",
                            "factory-supervisor.timer"], timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def post_event(who, task, summary, status="doing", key=None):
    # 261213-48: same-notification dedup
    try:
        from notify_dedup import should_send
        _ok, _note = should_send("coord_duty", who, task, summary, key=key)
        if not _ok:
            log_line("알림 생략: %s · %s · %s" % (who, task[:40], _note))
            return "skipped"
    except Exception as _e:
        log_line("[dedup] %s" % _e)
    # 261213-51: 여러 명에게 보낼 때는 to 를 목록으로 한 이벤트만 쓴다(같은 글 복사 금지)
    if isinstance(who, (list, tuple, set)):
        _who = [str(x) for x in who if str(x).strip()]
    elif isinstance(who, str) and ("," in who or "/" in who):
        _who = [x.strip() for x in who.replace("/", ",").split(",") if x.strip()]
    else:
        _who = who
    body = json.dumps({"source": "coord_duty", "to": _who, "task": task,
                       "status": status, "summary": summary}, ensure_ascii=False).encode()
    for url in EVENTS:
        try:
            req = urllib.request.Request(
                url, data=body,
                headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
                method="POST")
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read(200)
            return url
        except Exception:
            continue
    return None


# ---------------------------------------------------------------- 명령
def cmd_status(args):
    d = read_lease()
    now = time.time()
    holder = d.get("holder")
    until = parse_ts(d.get("until"))
    if not holder:
        print("조율 당번: 없음 (누구든 take 로 잡을 수 있어요)")
    elif until > now:
        print(f"조율 당번: {kr(holder)} ({holder}) · {int((until - now) // 60)}분 남음 · "
              f"{d.get('taken_at', '')} 부터")
    else:
        print(f"조율 당번: {kr(holder)} 였지만 임기 끝남({d.get('until')}) — 다음 사람이 take 하면 넘어가요")
    print("다음 차례:", kr(pick_next(fetch_backlog(), exclude=holder)))
    tail = log_tail(3)
    if tail:
        print("최근 기록:")
        for line in tail:
            print("  ", line)
    return 0


def cmd_take(args):
    who = args.who.lower()
    now = time.time()
    with FileLock():
        d = read_lease()
        until = parse_ts(d.get("until"))
        holder = d.get("holder")
        if holder and holder != who and until > now:
            print(f"TAKEN_ALREADY:{holder}:{d.get('until')} — 지금은 {kr(holder)}가 조율 중이에요")
            return 1
        if holder and holder != who:
            log_line(f"당번 인계 {kr(holder)} → {kr(who)} (임기 만료 {d.get('until')})")
        d = {"holder": who, "holder_kr": kr(who), "taken_at": now_iso(),
             "until": time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime(now + args.minutes * 60)),
             "note": args.note or "",
             "last_assigned": d.get("last_assigned") or {}}
        write_lease(d)
    if not holder or holder != who:
        log_line(f"당번 시작 {kr(who)} ({args.minutes}분)")
    print(f"OK:{who}:{d['until']}")
    return 0


def cmd_renew(args):
    who = args.who.lower()
    with FileLock():
        d = read_lease()
        if d.get("holder") != who:
            print(f"NOT_HOLDER:{d.get('holder')}")
            return 1
        d["until"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime(time.time() + args.minutes * 60))
        write_lease(d)
    print(f"RENEWED:{who}:{d['until']}")
    return 0


def cmd_release(args):
    who = (args.who or "").lower()
    with FileLock():
        d = read_lease()
        if who and d.get("holder") not in (who, None):
            print(f"NOT_HOLDER:{d.get('holder')}")
            return 1
        d = {"holder": None, "taken_at": d.get("taken_at"), "until": d.get("until"),
             "released_at": now_iso(), "released_by": who or d.get("holder"),
             "note": args.note or "", "last_assigned": d.get("last_assigned") or {}}
        write_lease(d)
    log_line(f"당번 내려놓음 {kr(who) if who else ''}")
    print("RELEASED")
    return 0


def cmd_brief(args):
    who = (args.who or "").lower() if args.who else ""
    d = read_lease()
    holder = d.get("holder")
    if who and holder and holder != who and parse_ts(d.get("until")) > time.time():
        print(f"NOT_DUTY:{holder} — 지금은 {kr(holder)}가 조율 중이에요. 같은 일을 두 번 하지 않게 비켜 주세요.")
        return 1
    a = agenda()
    print(f"=== 조율 안건 ({now_iso()}) 당번={kr(holder) if holder else '없음'} ===")
    if not a["items"]:
        print("지금 조율할 것 없음 — 막힌 티켓도, 놀고 있는 사람도 없어요.")
    for i, it in enumerate(a["items"], 1):
        print(f"{i}. {it['text']}")
        print(f"   → {it['do']}")
    print(f"\n대기 {a['wait']}건")
    if holder:
        print(f"안건을 처리했으면 `python3 ~/.hermes/scripts/coord_duty.py release --who {holder}` 로 넘겨 주세요.")
    return 0


def cmd_tick(args):
    """5분마다: 조율이 필요하면 당번을 정해 알린다. 필요 없으면 조용히 끝낸다."""
    d = fetch_backlog()
    now = time.time()
    a = agenda(d)
    lease = read_lease()
    holder = lease.get("holder")
    until = parse_ts(lease.get("until"))
    needs = bool(a["items"])

    # 1) 조용해진 당번은 내려놓는다 (한 명이 쉬어도 멈추지 않게)
    if holder and until <= now:
        log_line(f"당번 만료 {kr(holder)} ({lease.get('until')}) — 다음 사람에게 넘길 수 있음")
        holder = None
    elif holder:
        ag = {x["who"]: x for x in agents_now(d)}
        last = parse_ts((ag.get(holder) or {}).get("last") or "")
        # 기준: 마지막 활동과 당번을 받은 시각 중 늦은 쪽 → 당번을 받고 20분은 기다려 준다
        base = max(last, parse_ts(lease.get("taken_at") or ""))
        if base and now - base > SILENT_MIN * 60:
            log_line(f"당번 {kr(holder)} {SILENT_MIN}분 조용 — 다른 사람에게 넘김")
            with FileLock():
                cur = read_lease()
                if cur.get("holder") == holder:
                    write_lease({"holder": None, "until": cur.get("until"),
                                 "taken_at": cur.get("taken_at"),
                                 "released_at": now_iso(), "released_by": "tick",
                                 "note": "조용해서 넘김",
                                 "last_assigned": cur.get("last_assigned") or {}})
            holder = None

    if not needs:
        print("COORD_IDLE sig=none")
        return 0

    # 2) 당번이 없으면 다음 사람을 정해 알린다 (같은 안건 30분에 한 번만)
    #    261213-42: 무토큰 감독관이 살아 있으면 일상 배정·알림은 그쪽 몫이라 여기서는 조용히 끝낸다.
    last_assign = lease.get("last_assigned") or {}
    if not holder and supervisor_alive():
        print("COORD_SUPERVISED sig=%s (감독관 전담)" % a["sig"][:60])
        return 0
    if not holder:
        if (last_assign.get("sig") == a["sig"]
                and now - parse_ts(last_assign.get("ts") or "") < 1800):
            print("COORD_WAIT sig=%s (방금 알림함)" % a["sig"][:60])
            return 0
        prev = lease.get("holder")
        who = pick_next(d, exclude=prev)
        with FileLock():
            cur = read_lease()
            if cur.get("holder") and cur["holder"] != who and parse_ts(cur.get("until")) > time.time():
                who = cur["holder"]  # 그새 누가 잡았으면 그대로 둔다
            if not cur.get("holder") or parse_ts(cur.get("until")) <= time.time():
                write_lease({"holder": who, "holder_kr": kr(who), "taken_at": now_iso(),
                             "until": time.strftime("%Y-%m-%dT%H:%M:%S+09:00",
                                                    time.localtime(now + LEASE_MIN * 60)),
                             "assigned_by": "tick", "agenda_sig": a["sig"],
                             "last_assigned": {"sig": a["sig"], "ts": now_iso(), "who": who}})
        lines = [f"{i['text']} → {i['do']}" for i in a["items"][:3]]
        summary = (" / ".join(lines))[:800]
        sent = post_event(who, "조율 당번이 되었어요 (5분 점검)",
                          f"막힌 것 {len(a['items'])}건이에요. `python3 ~/.hermes/scripts/coord_duty.py brief --who {who}` 로 안건을 보고 한 가지만 처리해 주세요. 규칙: 공유/분산_조율_규칙_20261212.md · " + summary,
                          key="coord_assign:" + a["sig"])
        log_line(f"당번 배정 {kr(who)} · 안건 {len(a['items'])}건 · 알림 {'ok' if sent else '실패'}")
        print(f"COORD_ASSIGNED:{who} items={len(a['items'])}")
        return 0

    # 3) 당번이 살아 있으면 조용히 기다린다 (알림 반복 금지)
    print(f"COORD_HANDLED:{holder} items={len(a['items'])}")
    return 0


def cmd_log(args):
    for line in log_tail(args.n):
        print(line)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="조율 당번 (분산 조율)")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("status"); s.set_defaults(fn=cmd_status)
    s = sub.add_parser("take"); s.add_argument("--who", required=True)
    s.add_argument("--minutes", type=int, default=LEASE_MIN); s.add_argument("--note", default="")
    s.set_defaults(fn=cmd_take)
    s = sub.add_parser("renew"); s.add_argument("--who", required=True)
    s.add_argument("--minutes", type=int, default=LEASE_MIN); s.set_defaults(fn=cmd_renew)
    s = sub.add_parser("release"); s.add_argument("--who", default="")
    s.add_argument("--note", default=""); s.set_defaults(fn=cmd_release)
    s = sub.add_parser("brief"); s.add_argument("--who", default=""); s.set_defaults(fn=cmd_brief)
    s = sub.add_parser("tick"); s.set_defaults(fn=cmd_tick)
    s = sub.add_parser("log"); s.add_argument("--n", type=int, default=8); s.set_defaults(fn=cmd_log)
    args = p.parse_args(argv)
    if not getattr(args, "fn", None):
        p.print_help()
        return 2
    return args.fn(args)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
