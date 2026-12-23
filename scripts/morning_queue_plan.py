#!/usr/bin/env python3
"""morning_queue_plan.py — 아침 자동 계획 (261212-206, 지우님 승인).

지우님이 지시하지 않아도 아침에 "오늘 할 일"이 준비돼 있게, 매일 08:00 큐를 읽어
한 장으로 정리한다. LLM 호출 0 — 파일과 서버 스냅샷만 읽는다.

하는 일
  1) /api/backlog 스냅샷(없으면 폴더 직접)에서 대기·진행중 티켓을 읽는다.
  2) 일꾼별로 먼저 집을 3건(우선순위 숫자 오름차순, 같으면 오래된 것)을 고른다.
  3) 2시간 넘게 대기만 한 티켓, 손이 비어 보이는 일꾼을 표시한다.
  4) 공유/일일계획/YYYY-MM-DD.md 로 저장하고 /events 에 하루 1건 알린다.

사용)
  python3 ~/.hermes/scripts/morning_queue_plan.py            # 오늘 계획 만들기(하루 1회)
  python3 ~/.hermes/scripts/morning_queue_plan.py --dry-run  # 화면에만
  python3 ~/.hermes/scripts/morning_queue_plan.py --force    # 이미 만들어도 다시
"""
from __future__ import annotations
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query

import json
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUEUE = Path(os.environ.get("MQP_QUEUE") or
             "/home/fred9303/.hermes/local_queue/백로그_큐")
PLAN_DIR = Path(os.environ.get("MQP_PLAN_DIR") or
                "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/일일계획")
STATE = Path(os.environ.get("MQP_STATE") or
             (Path.home() / ".hermes" / "state" / "morning_queue_plan.json"))
BACKLOG_API = os.environ.get("MQP_API") or "http://127.0.0.1:8082/api/backlog"
EVENTS_URL = os.environ.get("MQP_EVENTS") or "http://127.0.0.1:8090/events"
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
    except OSError:
        pass
    return ''
TOKEN = os.environ.get("MQP_TOKEN") or _load_bridge_token()
KST = timezone(timedelta(hours=9))
LONG_WAIT_SEC = 2 * 3600
PER_WORKER = 3
WORKERS = ["pickle_2", "keyring", "keyring_2", "hermes", "muse", "queing", "pickle_3", "muse_2"]
FM = re.compile(r"^---\n(.*?)\n---\n", re.S)


def now() -> datetime:
    return datetime.now(KST)


def parse_ts(text):
    if not text:
        return None
    s = str(text).strip().strip('"')
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
                "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[:25], fmt) if "%z" in fmt else datetime.strptime(s[:19], fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=KST)
        except ValueError:
            continue
    return None


def prio_value(raw):
    if raw is None:
        return 50
    s = str(raw).strip().lower()
    try:
        return int(float(s))
    except ValueError:
        return {"urgent": 0, "highest": 0, "high": 1, "상": 1,
                "normal": 5, "medium": 5, "보통": 5, "low": 9, "하": 9}.get(s, 50)


def parse_ticket(path: Path):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    m = FM.match(text)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" not in line or line.strip().startswith("#"):
                continue
            k, v = line.split(":", 1)
            meta[k.strip()] = v.split("#")[0].strip().strip('"')
    title = meta.get("title") or path.stem
    return {
        "id": meta.get("id") or path.stem.split("_")[0],
        "title": title,
        "owner": (meta.get("owner") or "any").lower(),
        "prio": prio_value(meta.get("prio", meta.get("priority"))),
        "size": meta.get("size") or "",
        "created": parse_ts(meta.get("created")),
        "claimed_by": (meta.get("claimed_by") or "").lower(),
        "file": str(path),
    }


def from_folders():
    wait, doing = [], []
    for p in qdb_query.list_paths(QUEUE, "대기"):
        if ".bak" in p.name:
            continue
        t = parse_ticket(p)
        if t:
            wait.append(t)
    for d in sorted((QUEUE / "진행중").iterdir()) if (QUEUE / "진행중").exists() else []:
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            if ".bak" in p.name:
                continue
            t = parse_ticket(p)
            if t:
                t["claimed_by"] = t["claimed_by"] or d.name
                doing.append(t)
    return wait, doing


def from_api():
    try:
        with urllib.request.urlopen(BACKLOG_API, timeout=15) as r:
            data = json.load(r)
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("ok") is not True:
        return None
    wait, doing = [], []
    for col in data.get("columns", []):
        key = col.get("key")
        if key not in ("대기", "진행중"):
            continue
        for it in col.get("items", []):
            if not isinstance(it, dict) or not it.get("id"):
                continue
            rel = it.get("rel") or it.get("file") or ""
            path = Path(rel) if str(rel).startswith("/") else (QUEUE / str(rel))
            t = parse_ticket(path) if path.exists() else None
            if t is None:
                t = {"id": str(it.get("id")), "title": it.get("title") or it.get("file") or "",
                     "owner": str(it.get("owner") or "any").lower(),
                     "prio": prio_value(it.get("prio", it.get("priority"))),
                     "size": it.get("size") or "", "created": parse_ts(it.get("created")),
                     "claimed_by": str(it.get("claimed_by") or "").lower(),
                     "file": str(path)}
            else:
                # 서버 스냅샷의 priority 는 priority 키만 읽어 기본값(9)이 섞인다 → 머리말 값(prio 포함)을 우선
                t["owner"] = str(it.get("owner") or t["owner"]).lower()
                if it.get("claimed_by"):
                    t["claimed_by"] = str(it["claimed_by"]).lower()
            (wait if key == "대기" else doing).append(t)
    if not wait and not doing:
        return None
    return wait, doing


def sort_key(t):
    created = t["created"] or now()
    return (t["prio"], created.timestamp())


def build_plan(wait, doing):
    lines = []
    today = now().strftime("%Y-%m-%d")
    lines.append(f"# 오늘 할 일 — {today}")
    lines.append("")
    lines.append(f"- 대기 {len(wait)}건 · 진행중 {len(doing)}건 "
                 f"(아침 자동 계획, 지시 없이 만들었어요)")
    lines.append("")

    # 일꾼별 먼저 할 일
    by_owner = {}
    for t in wait:
        by_owner.setdefault(t["owner"], []).append(t)
    owners = [w for w in WORKERS if w in by_owner] + \
             sorted(o for o in by_owner if o not in WORKERS)
    lines.append("## 일꾼별 먼저 집을 일")
    if not owners:
        lines.append("- 대기 티켓이 없어요.")
    for owner in owners:
        bucket = sorted(by_owner[owner], key=sort_key)
        lines.append(f"### {owner} ({len(bucket)}건 대기)")
        for t in bucket[:PER_WORKER]:
            extra = f" · 규모 {t['size']}" if t["size"] else ""
            lines.append(f"- pri {t['prio']} · [{t['id']}] {t['title']}{extra}")
        if len(bucket) > PER_WORKER:
            lines.append(f"- … 그 밖에 {len(bucket) - PER_WORKER}건")
        lines.append("")

    # 오래 기다린 티켓
    old = [t for t in wait if t["created"] and (now() - t["created"]).total_seconds() > LONG_WAIT_SEC]
    old.sort(key=sort_key)
    lines.append("## 2시간 넘게 대기만 한 티켓")
    if not old:
        lines.append("- 없어요.")
    for t in old[:10]:
        hours = int((now() - t["created"]).total_seconds() // 3600)
        lines.append(f"- [{t['id']}] {t['title']} · owner {t['owner']} · {hours}시간째 대기")
    lines.append("")

    # 지금 하는 일
    lines.append("## 지금 하는 일")
    if not doing:
        lines.append("- 없어요.")
    for t in sorted(doing, key=sort_key)[:10]:
        who = t["claimed_by"] or t["owner"]
        lines.append(f"- {who} · [{t['id']}] {t['title']}")
    lines.append("")
    lines.append("---")
    lines.append(f"만든 때: {now().strftime('%Y-%m-%d %H:%M')} KST · "
                 "다음 일은 앞선 티켓 머리말 chain 으로 자동으로 이어져요.")
    return "\n".join(lines) + "\n"


def post_event(summary):
    body = json.dumps({"source": "pickle_2", "to": "pickle",
                       "task": f"오늘 할 일 자동 계획 ({now().strftime('%Y-%m-%d')})",
                       "status": "doing", "summary": summary}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(EVENTS_URL, data=body, method="POST",
                                 headers={"Authorization": f"Bearer {TOKEN}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status < 400
    except Exception:
        return False


def main(argv):
    import sys
    _usage = "사용법: morning_queue_plan.py [--dry-run] [--force]  (무인자=오늘 계획 저장·알림)"
    if argv in (["-h"], ["--help"]):
        print(_usage); return 0
    if any(a not in ("--dry-run", "--force") for a in argv) or len(argv) != len(set(argv)):
        print(_usage, file=sys.stderr); return 2
    dry = "--dry-run" in argv
    force = "--force" in argv
    today = now().strftime("%Y-%m-%d")
    got = from_api()
    src = "backlog API"
    if got is None:
        got = from_folders()
        src = "폴더 직접 읽기"
    wait, doing = got
    text = build_plan(wait, doing)
    dest = PLAN_DIR / f"{today}.md"

    if dry:
        print(f"[미리보기 · {src}] {dest}")
        print(text)
        return 0

    st = {}
    if STATE.exists():
        try:
            st = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            st = {}
    if st.get("last_date") == today and not force:
        print(f"오늘 계획은 이미 만들었습니다: {dest}")
        return 0

    PLAN_DIR.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    top = []
    for owner in WORKERS:
        bucket = sorted([t for t in wait if t["owner"] == owner], key=sort_key)
        if bucket:
            top.append(f"{owner} {bucket[0]['id']}")
    summary = (f"대기 {len(wait)}건·진행중 {len(doing)}건 · 먼저 집을 일: "
               + (", ".join(top[:5]) if top else "없음")
               + f" · 문서: 공유/일일계획/{today}.md ({src})")
    ok = post_event(summary)
    st["last_date"] = today
    st["last_doc"] = str(dest)
    st["last_event_ok"] = ok
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"오늘 계획 저장: {dest} ({src}) · event {'ok' if ok else 'fail'}")
    print(summary)
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys
    sys.exit(main(sys.argv[1:]))
