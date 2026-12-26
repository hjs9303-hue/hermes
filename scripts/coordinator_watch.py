#!/usr/bin/env python3
"""공장 조율 감시자 (지우 지시 2026-12-12) — 읽기 전용 판정만.

5분마다 /api/backlog(서버 스냅샷, 45초 캐시)와 백로그_큐/대기/ 티켓 머리말을 읽고:
 - 누가 작업 중인지, 누가 마지막으로 언제 일했는지
 - 진행중인데 2시간 넘게 갱신 없는 티켓(만료 후보)
 - **대기만 2시간 넘은 티켓** (#165 규칙)
 - **같은 티켓이 2번 이상 대기로 돌아온 경우**(return_count, #165 규칙)
를 판정해 결과를 파일에 남긴다. 티켓을 집거나 옮기지는 않는다 — 조율은 사람이/본체가 한다.
반복 알림 방지: 같은 상태면 파일만 갱신하고 /events는 상태가 바뀔 때만 1건 남긴다.
"""
import json, re, time, urllib.request
from pathlib import Path

import sys as _sys
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
_here = str(Path(__file__).resolve().parent)
if _here not in _sys.path:
    _sys.path.insert(0, _here)
try:
    from handoff_target import recommend as handoff_recommend
except Exception:  # 규칙 파일이 없어도 감시자는 돌아야 한다
    handoff_recommend = None

STATE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/coordinator_state.json")
LOG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/coordinator_log.md")
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
EVENTS_URL = "http://127.0.0.1:8090/events"
TOKEN = _hs_read("factory_supervisor")
FM = re.compile(r"^---\n(.*?)\n---\n", re.S)
LONG_WAIT_SEC = 2 * 3600   # 대기에만 2시간 넘으면 피클에게 알린다


def fetch():
    with urllib.request.urlopen("http://127.0.0.1:8082/api/backlog", timeout=15) as r:
        return json.load(r)


def parse(ts):
    try:
        return time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return 0


def _read_head(p, limit=1500):
    """2026-12-26 구조개선(keyring_4): frontmatter 닫힘 --- 까지 읽는다.
    [:1500] 로 자르면 frontmatter 가 1500자를 넘는 티켓(대기 44건)이
    FM.match 실패로 pending_meta 에서 조용히 사라졌다.
    롤백: COORD_FM_READ_V1=0 → 이전 [:1500]."""
    import os as _os
    if _os.environ.get("COORD_FM_READ_V1", "1") == "0":
        return p.read_text(encoding="utf-8")[:limit]
    txt = p.read_text(encoding="utf-8", errors="ignore")
    if txt.startswith("---"):
        end = txt.find("\n---", 3)
        if end > 0:
            cut = end + 5
            if txt[end + 4:end + 5] != "\n":
                cut = end + 4
            if cut <= 20000:
                return txt[:cut]
    return txt[:limit]


def pending_meta():
    """대기/ 티켓 머리말만 읽는다(본문은 안 읽는다)."""
    out = []
    try:
        paths = sorted(QUEUE.glob("*.md"))
    except Exception:
        return out
    for p in paths:
        try:
            head = _read_head(p)
        except Exception:
            continue
        m = FM.match(head)
        meta = {}
        if not m:
            continue
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.split("#")[0].strip().strip('"')
        try:
            rc = int(meta.get("return_count") or 0)
        except ValueError:
            rc = 0
        out.append({"id": meta.get("id") or p.stem, "created": meta.get("created") or "",
                    "return_count": rc, "owner": meta.get("owner") or "any",
                    "title": (meta.get("title") or p.stem)[:24],
                    "fallback_owner": meta.get("fallback_owner") or "",
                    "body": head})
    return out


def post_event(ev):
    req = urllib.request.Request(
        EVENTS_URL, data=json.dumps(ev, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.read(200).decode()
    except Exception as exc:
        print("[warn] /events 게시 실패:", exc)
        return None


def main():
    d = fetch()
    now = time.time()
    agents = d.get("agents") or []
    active = []
    stale = []
    for a in agents:
        for it in a.get("active") or []:
            active.append(f"{a.get('name')} · {it.get('id')} {str(it.get('title') or '')[:30]}")
            since = parse(it.get("since") or it.get("updated") or "")
            if since and now - since > 2 * 3600:
                stale.append(f"{it.get('id')} ({now - since:.0f}초째 갱신 없음)")

    long_wait, repeated = [], []
    for t in pending_meta():
        c = parse(t["created"])
        if c and now - c > LONG_WAIT_SEC:
            long_wait.append(f"{t['id']} ({int((now - c) // 3600)}시간째 대기 · owner={t['owner']})")
        if t["return_count"] >= 2:
            repeated.append(f"{t['id']} ({t['return_count']}회 반납 · owner={t['owner']})")

    # 인계 대상 추천(#168) — 자동으로 넘기지 않는다. 적어만 둔다.
    handoff_recs = []
    if handoff_recommend:
        busy = [a.get("name") for a in agents
                if a.get("name") and (a.get("active") or [])]
        holding = {}
        for a in agents:
            for it in a.get("active") or []:
                for f in re.findall(r"[A-Za-z0-9_./-]+\.(?:py|html|js|css|json|md|sh|yaml|yml)",
                                    str(it.get("title") or "")):
                    holding[f.lower()] = (a.get("name") or "").lower()
        for t in pending_meta():
            if t["return_count"] < 1:
                continue
            try:
                rec = handoff_recommend({"owner": t["owner"],
                                         "fallback_owner": t["fallback_owner"],
                                         "title": t["title"]}, t["body"], busy=busy,
                                        holding=holding)
            except Exception as exc:
                rec = {"target": "?", "mode": "error", "reason": str(exc)}
            handoff_recs.append({"id": t["id"], "owner": t["owner"], **rec})

    new_wait = d.get("counts", {}).get("대기", 0)
    last_any = max([parse(a.get("last_activity") or "") for a in agents] + [0])
    idle_min = int((now - last_any) // 60) if last_any else -1
    needs = bool(stale) or bool(long_wait) or bool(repeated) or (new_wait > 0 and idle_min >= 10 and not active)
    sig = (f"active={len(active)} stale={','.join(stale)} idle={idle_min} wait={new_wait} "
           f"long2h={len(long_wait)} repeat={len(repeated)}")
    prev = {}
    if STATE.exists():
        try:
            prev = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    changed = prev.get("sig") != sig
    STATE.write_text(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "sig": sig,
        "active": active, "stale": stale, "idle_min": idle_min, "wait": new_wait,
        "long_wait": long_wait, "repeated": repeated, "needs_coordination": needs,
        "handoff_recommendations": handoff_recs,
        "handoff_note": "추천만 적는다. 실제 handoff --to 는 확인 후 사람/본체가 한다(#168).",
        "note": "감시자 판정(읽기전용). 실제 배정은 본체/사람이 한다."}, ensure_ascii=False, indent=1), encoding="utf-8")
    if changed:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"- {time.strftime('%Y-%m-%dT%H:%M:%S+09:00')} active={len(active)} stale={stale} "
                    f"idle={idle_min}분 wait={new_wait} long2h={len(long_wait)} repeat={len(repeated)} needs={needs}\n")
    # 병목이 새로 생긴 순간에만 피클에게 1건(#165: 2시간 대기·2회 반납은 피클에게 알린다)
    # 261213-42: 같은 안건은 키로 묶어 한 번만 — 상태 파일이 초기화돼도 반복 발송을 막는다.
    issue_key = "watch:" + "|".join(sorted(
        [x.split(" ")[0] for x in (repeated + long_wait + stale)])) if needs else ""
    send = needs and not prev.get("needs_coordination")
    if send:
        try:
            from notify_dedup import should_send
            _ok, _why = should_send("coordinator_watch", "pickle", "협업 병목",
                                    " / ".join(repeated + long_wait + stale),
                                    gap_min=120, key=issue_key or None)
            if not _ok:
                print("[dedup] 병목 알림 생략:", _why)
                send = False
        except Exception as _e:
            print("[warn] dedup 모듈 없음:", _e)
    if send:
        rows = []
        if repeated:
            rows.append("2회 이상 반납: " + ", ".join(repeated[:3]))
        if long_wait:
            rows.append("2시간 넘게 대기: " + ", ".join(long_wait[:3]))
        if stale:
            rows.append("2시간 넘게 갱신 없는 진행중: " + ", ".join(stale[:3]))
        if not rows:
            rows.append(f"대기 {new_wait}건 · 작업중 0명 · {idle_min}분 조용")
        post_event({"source": "coordinator_watch", "to": "pickle",
                    "task": "협업 병목 감지 — 나눠줄지/쪼갤지/닫을지 판단 필요",
                    "status": "blocked",
                    "summary": " / ".join(rows)[:800]})
    print("COORD_OK", sig, "needs=", needs)
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    # 261220-338: 도움말/오타 인자에도 감시가 돌지 않게 (호출처는 전부 무인자)
    _args = _sys.argv[1:]
    _usage = "사용법: coordinator_watch.py  (무인자만 조율 감시 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=_sys.stderr); raise SystemExit(2)
    raise SystemExit(main())
