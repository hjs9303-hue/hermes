#!/usr/bin/env python3
"""queue_renotify.py — 대기 티켓 '다시 알림'과 무응답 담당 자동 풀기 (티켓 261213-42 ④).

무엇을 하나
  * 대기/ 티켓 중 담당(owner)이 정해진 것이 RENOTIFY_AFTER_MIN(기본 45분) 넘게
    아무 진행 없이 남아 있으면, 담당에게 '다시 알림'을 한 번 보낸다.
  * 같은 티켓에 다시 알림을 REMIND_MAX(기본 2)번 보냈는데도 응답(진행 기록·파일 수정)이
    없으면 owner 를 any 로 풀어 다른 사람이 가져가게 하고 피클에게 알린다.
  * 알림은 notify_dedup 으로 묶는다(같은 알림을 짧은 사이에 두 번 보내지 않는다).

안전장치
  * 승인·사람 확인이 필요한 티켓(승인, 확인 대기, 지우님, 잠금, 한도 …)은 건드리지 않는다.
  * resume_after·보류·long_running 표시가 있으면 건너뛴다.
  * 한 번에 MAX_FLIP(기본 1)건만 공용 전환한다(한꺼번에 풀리지 않게).
  * 다시 알림도 한 번에 MAX_SEND(기본 2)건까지만 보낸다(알림 폭탄 방지).

상태: ~/.hermes/state/queue_renotify.json
사용
  python3 ~/.hermes/scripts/queue_renotify.py --dry-run
  python3 ~/.hermes/scripts/queue_renotify.py --max-send 2
"""
import argparse
import json
import os
import re
import time
import urllib.request
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
WAIT = QUEUE / "대기"
STATE = Path(os.path.expanduser("~/.hermes/state/queue_renotify.json"))
LOG = Path(os.path.expanduser("~/.hermes/logs/queue_renotify.log"))
EVENTS_URL = os.environ.get("QUEUE_EVENTS_URL", "http://127.0.0.1:8090/events")
def _load_bridge_token():
    import os as _os
    _v = _os.environ.get('PICKLE_BRIDGE_TOKEN')
    if _v:
        return _v
    try:
        with open(_os.path.expanduser('~/.hermes/.env'), encoding='utf-8') as _f:
            for _l in _f:
                if _l.startswith('PICKLE_BRIDGE_TOKEN='):
                    return _l.split('=',1)[1].strip().strip(chr(34)).strip(chr(39))
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return ''
TOKEN = os.environ.get("QUEUE_TOKEN", _load_bridge_token())
SOURCE = "queue_renotify"

RENOTIFY_AFTER_MIN = 45
REMIND_MAX = 2
MIN_GAP_MIN = 30
FM = re.compile(r"^---\n(.*?)\n---\n", re.S)
SAFE_OWNERS = {"any", "all", "", "-", "none"}
BLOCK_WORDS = ("승인", "확인 대기", "확인 필요", "사람 확인", "지우님", "잠금",
               "한도 초과", "한도에 걸", "결정 필요", "결정 대기", "보류", "resume_after")


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), msg))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def load_state(path=None):
    p = Path(path) if path else STATE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(d, path=None):
    p = Path(path) if path else STATE
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except Exception as exc:
        log("state 저장 실패: %s" % exc)


def parse_ts(s):
    try:
        return time.mktime(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return 0.0


def read_ticket(p: Path):
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    m = FM.match(text)
    if not m:
        return None
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.split(" #")[0].strip().strip('"').strip("'")
    return {"meta": meta, "text": text, "head_m": m}


ACK_STATE = Path(os.path.expanduser("~/.hermes/state/ack_state.json"))
EVENTS_LOG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
ACK_TICKET_RE = re.compile(r"(?<![0-9A-Za-z-])(?:auto_)?2612\d{2}-(?:[A-Za-z]+\d+|\d+)(?![0-9A-Za-z])")
_ACK_OK_STATUS = ("acked", "started", "done", "returned", "handed")


def load_ack_index():
    """수신 확인(acked)된 티켓 → {사람: 확인 시각} (261218-RC01 P0-3).

    출처 1) ack_tracker.py 가 갱신하는 ~/.hermes/state/ack_state.json
        workers[<사람>] 의 status 가 acked/started/... 이고 task·ticket_id 에 티켓 번호가 있을 때.
    출처 2) Redis q:team:acked (worker|eid → 확인 시각). eid 를 events.jsonl 의 id/thread_id 로
        찾아 그 알림의 task·summary 에 적힌 티켓 번호와 이어 붙인다.
    못 읽으면 빈 dict → 예전 동작(시간·진행 기록만 봄) 그대로 폴백.
    """
    idx = {}

    def add(tid, worker, at):
        d = idx.setdefault(str(tid), {})
        if not d.get(worker) or str(at) > str(d.get(worker) or ""):
            d[worker] = str(at)

    try:
        st = json.loads(ACK_STATE.read_text(encoding="utf-8"))
        for w, v in (st.get("workers") or {}).items():
            if not isinstance(v, dict):
                continue
            if str(v.get("status") or "") not in _ACK_OK_STATUS:
                continue
            blob = "%s %s" % (v.get("task") or "", v.get("ticket_id") or "")
            at = v.get("ack_at") or v.get("sent_at") or ""
            for tid in set(ACK_TICKET_RE.findall(blob)):
                add(tid, w, at)
    except Exception as exc:
        log("ack_state 읽기 실패(폴백): %s" % exc)

    try:
        import redis as _redis
        r = _redis.Redis(db=int(os.environ.get("QUEUE_ACK_REDIS_DB", "0")), decode_responses=True,
                         socket_connect_timeout=1, socket_timeout=2)
        acked = r.hgetall("q:team:acked") or {}
        if acked:
            eids = set(str(k).split("|", 1)[1] for k in acked if "|" in str(k))
            ev_by_id = {}
            try:
                lines = EVENTS_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-3000:]
            except OSError:
                lines = []
            for line in lines:
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                eid = str(e.get("id") or e.get("thread_id") or "")
                if eid in eids:
                    ev_by_id[eid] = e
            for k, ack_ts in acked.items():
                if "|" not in str(k):
                    continue
                w, eid = str(k).split("|", 1)
                e = ev_by_id.get(eid)
                if not e:
                    continue
                try:
                    if float(ack_ts) + 1 < parse_ts(e.get("ts")):
                        continue
                except Exception:
                    pass
                blob = "%s %s" % (e.get("task") or "", e.get("summary") or "")
                for tid in set(ACK_TICKET_RE.findall(blob)):
                    add(tid, w, e.get("ts") or "")
    except Exception as exc:
        log("Redis q:team:acked 읽기 실패(폴백): %s" % exc)
    return idx


def post_event(ev):
    body = json.dumps(ev, ensure_ascii=False).encode()
    req = urllib.request.Request(EVENTS_URL, data=body,
                                 headers={"Authorization": "Bearer " + TOKEN,
                                          "Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            r.read(200)
        return True
    except Exception as exc:
        log("event 실패: %s" % exc)
        return False


def set_owner(text, head_m, owner_new, extra):
    head = head_m.group(1)
    if re.search(r"(?m)^owner:", head):
        head2 = re.sub(r"(?m)^owner:.*$", 'owner: "%s"' % owner_new, head, count=1)
    else:
        head2 = head + '\nowner: "%s"' % owner_new
    for k, v in extra.items():
        if re.search(r"(?m)^%s:" % re.escape(k), head2):
            head2 = re.sub(r"(?m)^%s:.*$" % re.escape(k), '%s: "%s"' % (k, v), head2, count=1)
        else:
            head2 = head2 + '\n%s: "%s"' % (k, v)
    return text.replace(head_m.group(1), head2, 1)


def main():
    ap = argparse.ArgumentParser(description="대기 티켓 다시 알림·무응답 담당 풀기")
    ap.add_argument("--queue", type=Path, default=QUEUE)
    ap.add_argument("--state", type=Path, default=STATE)
    ap.add_argument("--after-min", type=int, default=RENOTIFY_AFTER_MIN)
    ap.add_argument("--max-send", type=int, default=2)
    ap.add_argument("--max-flip", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.after_min < 1:
        ap.error("--after-min은 1 이상이어야 합니다")
    if a.max_send < 0 or a.max_flip < 0:
        ap.error("--max-send와 --max-flip은 0 이상이어야 합니다")
    wait = a.queue / "대기"
    if not wait.is_dir():
        print(json.dumps({"skipped": "대기 폴더 없음", "path": str(wait)}, ensure_ascii=False))
        return 0

    st = load_state(a.state)
    now = time.time()
    tickets = []
    for p in sorted(wait.glob("*.md")):
        if ".bak" in p.name:
            continue
        t = read_ticket(p)
        if not t:
            continue
        meta = t["meta"]
        owner = (meta.get("owner") or "any").strip().lower()
        if owner in SAFE_OWNERS:
            continue
        if (meta.get("status") or "").strip() in ("보류", "완료"):
            continue
        if meta.get("resume_after") or str(meta.get("long_running", "")).lower() == "true":
            continue
        body = t["text"][t["head_m"].end():]
        if any(w in t["text"] for w in BLOCK_WORDS):
            continue
        created = parse_ts(meta.get("created")) or p.stat().st_mtime
        mtime = p.stat().st_mtime
        age_min = (now - created) / 60
        if age_min < a.after_min:
            continue
        tickets.append({"path": p, "id": meta.get("id") or p.stem.split("_")[0],
                        "owner": owner, "title": (meta.get("title") or p.stem)[:40],
                        "created": created, "mtime": mtime, "age_min": age_min,
                        "prio": meta.get("prio") or meta.get("priority") or "50",
                        "text": t["text"], "head_m": t["head_m"], "meta": meta})

    # 261218-RC01 P0-3: 이미 수신 확인(acked)된 알림은 다시 알리지 않는다(읽기 실패 시 빈 dict → 예전 동작).
    ack_idx = load_ack_index() if tickets else {}
    for t in tickets:
        _acks = ack_idx.get(str(t["id"])) or {}
        if t["owner"] in _acks:
            _at = str(_acks.get(t["owner"]) or "")
            if parse_ts(_at) and parse_ts(_at) + 1 < t["created"]:
                continue          # 티켓이 생기기 전의 옛 확인은 세지 않는다
            t["acked_at"] = _at

    # 응답(진행 기록)이 있었으면 기록을 지운다.
    for t in tickets:
        rec = st.get(t["id"])
        if rec and t["mtime"] > float(rec.get("mtime") or 0) + 1:
            st.pop(t["id"], None)

    tickets.sort(key=lambda x: (str(x["prio"]), -x["age_min"]))
    result = {"reminded": [], "flipped": [], "acked_skipped": [], "candidates": len(tickets), "dry_run": bool(a.dry_run)}

    flips = 0
    sends = 0
    for t in tickets:
        if t.get("acked_at"):
            # 261218-RC01 P0-3: 담당이 이미 수신 확인(acked)한 건 — 다시 알림·담당 풀기 대상에서 뺀다.
            result["acked_skipped"].append({"id": t["id"], "owner": t["owner"], "ack_at": t["acked_at"]})
            continue
        rec = st.get(t["id"]) or {"sent": 0, "first_ts": now, "mtime": t["mtime"], "owner": t["owner"]}
        if rec.get("owner") and rec["owner"] != t["owner"]:
            rec = {"sent": 0, "first_ts": now, "mtime": t["mtime"], "owner": t["owner"]}
        sent = int(rec.get("sent") or 0)
        last = float(rec.get("last_ts") or 0)

        if sent >= REMIND_MAX:
            if flips >= a.max_flip:
                continue
            _rn_ts = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
            extra = {"owner_before_renotify": t["owner"],
                     "renotify_count": str(sent),
                     "renotified_at": _rn_ts,
                     # 261214: 무응답으로 내려온 일꾼은 감독관이 곧바로 다시 넘기지 않도록 표시를 남긴다.
                     "released_from": t["owner"],
                     "released_at": _rn_ts}
            new_text = set_owner(t["text"], t["head_m"], "any", extra)
            # 261214: 담당을 풀 때 claimed_by/claimed_at 도 비운다. 안 비우면 대기 폴더에
            # 옛 담당 이름이 남아 '선점된 것처럼' 보이고 다른 확인 도구가 헛짚는다.
            new_text = re.sub(r"(?m)^claimed_by:.*$", 'claimed_by: ""', new_text, count=1)
            result["flipped"].append({"id": t["id"], "owner": t["owner"]})
            if not a.dry_run:
                try:
                    t["path"].write_text(new_text, encoding="utf-8")
                except Exception as exc:
                    log("owner 변경 실패 %s: %s" % (t["id"], exc))
                    continue
                st.pop(t["id"], None)
                post_event({"source": SOURCE, "to": "pickle",
                            "task": "[%s] 다시 알림 %d회 무응답 — 담당 풀기" % (t["id"], sent),
                            "status": "notice",
                            "summary": "%s 담당이 다시 알림 %d회에 응답하지 않아 owner를 any로 풀었습니다(261213-42④). "
                                       "다른 사람이 가져갈 수 있습니다." % (t["owner"], sent)})
                log("FLIP %s owner %s -> any (renotify %d)" % (t["id"], t["owner"], sent))
            flips += 1
            continue

        if sends >= a.max_send:
            continue
        if last and (now - last) < MIN_GAP_MIN * 60:
            continue
        try:
            from notify_dedup import should_send
            _ok, _why = should_send(SOURCE, t["owner"], "다시 알림 %s" % t["id"],
                                    t["title"], gap_min=MIN_GAP_MIN,
                                    key="renotify:%s:%d" % (t["id"], sent + 1))
            if not _ok:
                continue
        except Exception:
            pass
        result["reminded"].append({"id": t["id"], "owner": t["owner"],
                                   "age_min": int(t["age_min"]), "nth": sent + 1})
        if not a.dry_run:
            post_event({"source": SOURCE, "to": t["owner"],
                        "task": "[%s] 다시 알림 — 아직 대기 중" % t["id"],
                        "status": "queued",
                        "summary": "%s 티켓이 %d분째 대기 중입니다(owner=%s, pri=%s). "
                                   "가져갈 수 있으면 claim, 지금 못 하면 다른 사람이 가져가도록 "
                                   "handoff 해 주세요. 응답이 없으면 2번째 알림 뒤 owner가 any로 풀립니다."
                                   % (t["id"], int(t["age_min"]), t["owner"], t["prio"])})
            st[t["id"]] = {"sent": sent + 1, "first_ts": rec.get("first_ts") or now,
                           "last_ts": now, "mtime": t["mtime"], "owner": t["owner"]}
            log("REMIND %s -> %s (%d번째, %d분 대기)" % (t["id"], t["owner"], sent + 1, int(t["age_min"])))
        sends += 1

    result["unacked_candidates"] = len(tickets) - len(result["acked_skipped"])
    if not a.dry_run:
        save_state(st, a.state)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
