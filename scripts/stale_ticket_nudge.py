#!/usr/bin/env python3
"""stale_ticket_nudge.py — 1시간 넘게 기록이 없는 진행중 티켓 담당자에게 쪽지로 이유를 묻는다.

티켓 261215-17 (지우님 지시 2026-12-15). 토큰 0 스크립트.
- 진행중 폴더를 훑어 마지막 수정이 60분을 넘긴 티켓의 담당자(폴더 이름)에게
  쪽지 한 번을 보낸다. 쪽지 길은 inbox.py와 같은 이벤트 게시판이며,
  받는 사람 파일함(~/.hermes/inbox/<이름>.jsonl)으로 배달된다.
  등급은 next라 들고 있는 사람을 깨우지 않는다(261215-35 시범 결론).
- 같은 티켓에는 3시간에 한 번만 묻는다(상태 파일로 중복 방지).
- 답장이 오면 그 한 줄을 티켓 본문에 옮겨 적는다.
- 3시간 안에 답이 없으면 총괄팀(뮤즈1·뮤즈2)에게 회수 후보로 한 줄 알린다.
  티켓을 강제로 회수하거나 담당자를 바꾸지 않는다.
- 새 타이머를 만들지 않고 factory-supervisor 실행 뒤에 붙여 돌며,
  이 스크립트 안에서 15분에 한 번만 실제로 훑는다(--throttle-min).

사용법:
  stale_ticket_nudge.py                 # 미리보기(보내지 않음)
  stale_ticket_nudge.py --apply         # 실제 쪽지 보내기
  stale_ticket_nudge.py --apply --force # 15분 간격 무시하고 지금 훑기
시험용 격리: --queue-dir / --state / --mock-send-file / --mock-replies-file / --now-epoch
"""
import argparse
import fcntl
import json
import os
import re
import sys
import time
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
DEFAULT_QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
DEFAULT_STATE = "/home/fred9303/.hermes/state/stale_ticket_nudge.json"
LOG_FILE = "/home/fred9303/.hermes/logs/stale_ticket_nudge.log"
# 261227-156: 직접 게시는 queue_board_notify.post_event 정본으로 교체 (실패 시 Redis 폴백)
SOURCE = "stale_ticket_watch"
STALE_SEC = 60 * 60
REASK_SEC = 3 * 60 * 60
ESCALATE_TO = ["muse", "muse_2"]  # 총괄팀에서 지금 일하는 두 사람
SKIP_OWNERS = {"any", ""}


def fmt_ts(epoch):
    return datetime.fromtimestamp(epoch, KST).strftime("%Y-%m-%d %H:%M")


def iso(epoch):
    return datetime.fromtimestamp(epoch, KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
        if isinstance(st, dict):
            st.setdefault("tickets", {})
            return st
    except (OSError, ValueError) as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"last_scan_at": 0, "tickets": {}}


def save_state(path, st):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def parse_ticket(path):
    tid, title = "", os.path.basename(path)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            head = fh.read(3000)
    except OSError:
        return tid, title
    m = re.search(r'^id:\s*"?([^"\n]+)"?\s*$', head, re.M)
    if m:
        tid = m.group(1).strip()
    m = re.search(r'^title:\s*"?([^"\n]+)"?\s*$', head, re.M)
    if m:
        title = m.group(1).strip()
    if not tid:
        m = re.search(r"(2612\d\d-\d+)", os.path.basename(path))
        tid = m.group(1) if m else os.path.basename(path)
    return tid, title


def _is_manual_only(owner):
    if not owner or owner in SKIP_OWNERS:
        return False
    for base in (os.path.expanduser("~/.hermes/worker_status"), "/home/fred9303/.hermes/worker_status"):
        p = os.path.join(base, "%s.json" % owner)
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    d = json.load(fh)
                mo = d.get("manual_only")
                return mo is True or str(mo or "").strip().lower() in ("true", "1", "yes")
            except Exception:
                return False
    return False


def scan_in_progress(queue):
    rows = []
    base = os.path.join(queue, "진행중")
    if not os.path.isdir(base):
        return rows
    for owner in sorted(os.listdir(base)):
        folder = os.path.join(base, owner)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".md") or ".bak" in name or ".tmp" in name:
                continue
            path = os.path.join(folder, name)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            tid, title = parse_ticket(path)
            rows.append({"owner": owner, "name": name, "path": path,
                         "mtime": mtime, "id": tid, "title": title})
    return rows


def find_ticket_file(queue, entry):
    if entry.get("path") and os.path.isfile(entry["path"]):
        return entry["path"]
    name = entry.get("name") or ""
    if not name:
        return ""
    for sub in ("진행중", "대기", "완료", "보류"):
        base = os.path.join(queue, sub)
        if not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            if name in files:
                return os.path.join(root, name)
    return ""


class Sender:
    def __init__(self, mock_file):
        self.mock_file = mock_file
        self.sent = []

    def send(self, to, summary):
        if self.mock_file:
            rec = {"id": "mock_%d" % (len(self.sent) + 1), "source": SOURCE,
                   "to": to, "summary": summary, "level": "next"}
            with open(self.mock_file, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.sent.append(rec)
            return rec["id"]
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in sys.path:
            sys.path.insert(0, _d)
        from queue_board_notify import post_event  # 261227-156 정본 (Redis 폴백)
        raw = post_event({"source": SOURCE, "to": to, "summary": summary,
                          "level": "next"}, quiet=True)
        if raw is None:
            raise RuntimeError("쪽지 전송 응답 이상: post_event 실패")
        try:
            res = json.loads(raw or "{}")
        except ValueError:
            res = {"ok": True}
        if not res.get("ok"):
            raise RuntimeError("쪽지 전송 응답 이상: %s" % str(res)[:200])
        self.sent.append({"id": res.get("id"), "to": to, "summary": summary})
        return res.get("id") or ""


def fetch_reply(question_id, owner, mock_replies_file):
    """질문 쪽지에 붙은 담당자 답장 한 건을 돌려준다. 없으면 None."""
    if not question_id:
        return None
    if mock_replies_file:
        try:
            with open(mock_replies_file, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        rows = data.get(question_id) or []
        for r in rows:
            if r.get("source") == owner:
                return r
        return None
    sys.path.insert(0, "/home/fred9303")
    from bridge_modules import inbox_mod  # noqa: E402
    _tid, rows = inbox_mod.thread_of(question_id)
    for r in rows:
        if str(r.get("id") or "") == question_id:
            continue
        if str(r.get("reply_to") or "") == question_id or r.get("source") == owner:
            if r.get("source") == owner:
                return r
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="실제로 쪽지를 보낸다")
    ap.add_argument("--force", action="store_true", help="15분 간격을 무시한다")
    ap.add_argument("--throttle-min", type=int, default=15)
    ap.add_argument("--queue-dir", default=os.environ.get("STALE_QUEUE_DIR", DEFAULT_QUEUE))
    ap.add_argument("--state", default=os.environ.get("STALE_STATE", DEFAULT_STATE))
    ap.add_argument("--mock-send-file", default=os.environ.get("STALE_MOCK_SEND", ""))
    ap.add_argument("--mock-replies-file", default=os.environ.get("STALE_MOCK_REPLIES", ""))
    ap.add_argument("--now-epoch", type=float, default=0)
    args = ap.parse_args()

    now = args.now_epoch or time.time()
    result = {"at": iso(now), "apply": bool(args.apply), "scanned": 0,
              "stale": 0, "asked": [], "answered": [], "escalated": [],
              "skipped_throttle": False, "errors": []}

    lock_fh = None
    if args.apply:
        os.makedirs(os.path.dirname(args.state), exist_ok=True)
        lock_fh = open(args.state + ".lock", "w")
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            result["skipped_throttle"] = True
            result["note"] = "다른 실행이 돌고 있어 건너뜀"
            print(json.dumps(result, ensure_ascii=False))
            return 0

    state = load_state(args.state)
    if (args.apply and not args.force and args.throttle_min > 0
            and now - float(state.get("last_scan_at") or 0) < args.throttle_min * 60):
        result["skipped_throttle"] = True
        print(json.dumps(result, ensure_ascii=False))
        return 0

    sender = Sender(args.mock_send_file)
    tickets_state = state.setdefault("tickets", {})
    rows = scan_in_progress(args.queue_dir)
    result["scanned"] = len(rows)
    live_keys = set()

    for row in rows:
        key = row["id"]
        if _is_manual_only(row["owner"]):
            if args.apply and os.path.isfile(row["path"]):
                try:
                    import queue_gate_helpers as _qgh_n
                    _qgh_n.reap_stale(args.queue_dir)
                except Exception:
                    pass
            continue
        live_keys.add(key)
        age = now - row["mtime"]
        entry = tickets_state.get(key)

        # 1) 먼저 답장이 왔는지 본다 (묻고 3시간 안이든 지났든)
        if entry and entry.get("question_id") and not entry.get("copied_reply_id"):
            try:
                reply = fetch_reply(entry["question_id"], entry.get("owner") or row["owner"],
                                    args.mock_replies_file)
            except Exception as exc:  # 답장 조회 실패가 전체를 막지 않게
                result["errors"].append("답장 조회 실패 %s: %s" % (key, str(exc)[:120]))
                reply = None
            if reply:
                text = " ".join(str(reply.get("summary") or "").split())[:300]
                rid = str(reply.get("id") or "reply")
                if args.apply:
                    target = find_ticket_file(args.queue_dir, entry)
                    if target:
                        with open(target, "a", encoding="utf-8") as fh:
                            fh.write("\n- %s 쪽지 답 (%s): %s\n"
                                     % (iso(now), entry.get("owner") or row["owner"], text))
                    entry["copied_reply_id"] = rid
                    entry["answered_at"] = now
                result["answered"].append({"id": key, "owner": row["owner"],
                                           "reply": text})
                continue

        if age <= STALE_SEC or row["owner"] in SKIP_OWNERS:
            continue
        result["stale"] += 1

        # 2) 묻고 3시간이 안 지났으면 다시 묻지 않는다
        if entry and now - float(entry.get("asked_at") or 0) < REASK_SEC:
            continue

        # 3) 묻고 3시간이 지났는데 답이 없으면 총괄팀에 회수 후보로 한 번만 알린다
        if (entry and entry.get("question_id") and not entry.get("copied_reply_id")
                and not entry.get("escalated_at")):
            msg = ("회수 후보: 티켓 %s 「%s」 담당 %s, 마지막 기록 %s. "
                   "쪽지로 이유를 물은 지 3시간이 지났는데 답이 없습니다. "
                   "회수할지는 총괄팀이 정해 주세요."
                   % (key, row["title"], row["owner"], fmt_ts(row["mtime"])))
            if args.apply:
                for to in ESCALATE_TO:
                    if to != row["owner"]:
                        sender.send(to, msg)
                entry["escalated_at"] = now
            result["escalated"].append({"id": key, "owner": row["owner"]})
            continue

        # 답을 받았거나 총괄팀에 알린 뒤에도 3시간은 다시 묻지 않는다
        if entry and (entry.get("escalated_at") or entry.get("copied_reply_id")):
            last = max(float(entry.get("asked_at") or 0),
                       float(entry.get("escalated_at") or 0),
                       float(entry.get("answered_at") or 0))
            if now - last < REASK_SEC:
                continue

        # 4) 새로 묻는다 (처음이거나, 답·알림 뒤 3시간이 지나 다시 오래된 경우)
        msg = ("티켓 %s 「%s」 마지막 기록이 %s라 1시간이 넘었습니다. "
               "지금 어디까지 됐고 왜 60분째인지 한 줄로 답해 주세요. "
               "정상 작업 중이면 '진행 중' 한 줄이면 됩니다. "
               "답장은 이 쪽지에 답장으로 남겨 주세요."
               % (key, row["title"], fmt_ts(row["mtime"])))
        if args.apply:
            qid = sender.send(row["owner"], msg)
            tickets_state[key] = {"id": key, "title": row["title"],
                                  "owner": row["owner"], "name": row["name"],
                                  "path": row["path"], "asked_at": now,
                                  "question_id": qid, "mtime_at_ask": row["mtime"]}
        result["asked"].append({"id": key, "owner": row["owner"],
                                "last_record": fmt_ts(row["mtime"]),
                                "age_min": int(age // 60)})

    # 오래된 상태 정리: 진행중에 없고 답했거나 알린 지 7일 지난 것
    if args.apply:
        for key in list(tickets_state):
            e = tickets_state[key]
            done_at = float(e.get("answered_at") or e.get("escalated_at") or 0)
            if key not in live_keys and done_at and now - done_at > 7 * 86400:
                del tickets_state[key]
                continue
            # 261229 수리(slot2_statfix2): 답·알림 기록이 없어도 이미 진행중에서 빠진(완료·아카이브)
            # 티켓의 고아 항목은 정리한다. 종전엔 done_at 이 없으면 영원히 남아 '무응답 11일'
            # 같은 지연 오탐을 만들었다(실측 23건 모두 진행중에 없음·경로도 사라짐).
            if key not in live_keys:
                _p = str(e.get("path") or "")
                try:
                    _asked = float(e.get("asked_at") or 0)
                except (TypeError, ValueError):
                    _asked = 0.0
                if (not _p or not os.path.exists(_p)) or (_asked > 0 and now - _asked > 3 * 86400):
                    tickets_state.pop(key, None)
        state["last_scan_at"] = now
        save_state(args.state, state)
        try:
            os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(result, ensure_ascii=False) + "\n")
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
