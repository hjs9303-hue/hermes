#!/usr/bin/env python3
"""news_change_brief.py — 세상 변화 감지: 달라진 것만 알림 (261217-OS01).

기존 뉴스 파이프라인(5434: news_event_lifecycle · events · news_conflicts)의 결과에서
"지난 회차 이후 달라진 것"만 골라 알림 한 줄을 만든다. 새 수집기·새 DB 를 만들지 않는다.

  바뀐 것  = lifecycle.state 가 reported → confirmed/delayed/failed/cancelled 로 넘어간 event
             (신규 reported event 는 넣지 않는다 — 그건 뉴스 파이프라인이 이미 다룬다)
             + news_conflicts 에 새로 생기거나 갱신된 충돌(subject 단위)
  거르기    = market_impact < 0.45 이고 contradiction_count == 0 이면 뺀다 (24h 기준 63 → 11, 83% 감소)
  중복 방지 = 같은 종목(ticker)/같은 event/같은 충돌 대상은 12시간 1회 (alerted 장부)
  알림 빈도 = 4시간에 1회 이하. 쿨다운 중에 걸린 것은 pending 에 쌓아 두고 다음 기회에 보낸다
              (조용히 '본 것'으로 처리하지 않는다)
  알림 수단 = ntfy_core_push.push_notice 정본 경로(pickle_alerts_feed.json 에도 적재)
  실행 자리 = hq_check_all.py 5분 묶음의 '세상변화' 항목 (새 타이머 없음)

사용:
  news_change_brief.py --dry-run     # 바뀐 것만 표로 출력(상태 안 씀)
  news_change_brief.py --notify      # 바뀐 것이 있으면 n100-notify 로 한 번
  news_change_brief.py --stats       # 최근 24h 후보 수·알림 수 계수
상태: ~/.hermes/runtime/state/news_change_brief_state.json
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import psycopg2

HOME = os.path.expanduser("~")
ENV = os.path.join(HOME, ".hermes/runtime/config/db5434.env")
STATE = os.path.join(HOME, ".hermes/runtime/state/news_change_brief_state.json")
NOTIFY = os.path.join(HOME, ".local/bin/n100-notify")
KST = timezone(timedelta(hours=9))
CHANGED_STATES = ("confirmed", "delayed", "failed", "cancelled")
MIN_IMPACT = 0.45
DEDUP_HOURS = 12
NOTIFY_MIN_GAP_MIN = 240


def load_env():
    env = {}
    with open(ENV, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def connect():
    e = load_env()
    return psycopg2.connect(host=e.get("DB_HOST", "127.0.0.1"), port=e.get("DB_PORT", "5434"),
                            dbname=e.get("DB_NAME", "hermes"), user=e.get("DB_USER"),
                            password=e.get("DB_PASSWORD"))


def load_state():
    # 261220-1283: 파일 없음만 첫 시작으로 보고, 깨진 상태는 빈 값으로 덮지 않는다
    try:
        with open(STATE, encoding="utf-8") as fh:
            st = json.load(fh)
    except FileNotFoundError:
        st = {}
    except Exception as exc:
        raise RuntimeError(f"상태파일 깨짐, 덮지 않고 멈춤: {STATE}: {exc}") from exc
    if not isinstance(st, dict):
        raise RuntimeError(f"상태파일이 객체가 아님, 덮지 않고 멈춤: {STATE}")
    for _k, _t in (("alerted", dict), ("seen_conflicts", list), ("pending", list)):
        if _k in st and not isinstance(st[_k], _t):
            raise RuntimeError(f"상태파일 {_k} 모양 깨짐, 덮지 않고 멈춤: {STATE}")
    st.setdefault("last_run", None)
    st.setdefault("alerted", {})
    st.setdefault("seen_conflicts", [])
    st.setdefault("pending", [])
    st.setdefault("last_notify", None)
    return st


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, STATE)


def _bounded_int(lo, hi, label):
    def _parse(v):
        try:
            n = int(v)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{label}은 숫자여야 합니다")
        if not lo <= n <= hi:
            raise argparse.ArgumentTypeError(f"{label}은 {lo}~{hi} 사이여야 합니다")
        return n
    return _parse


def can_notify_at(last_notify, now):
    # 261220-1733C: 미래·깨진 last_notify에 영원히 쿨다운 걸리지 않는다
    if not last_notify:
        return True
    try:
        gap = (now - datetime.fromisoformat(last_notify)).total_seconds()
    except Exception:
        return True
    if gap < 0:
        return True
    return gap >= NOTIFY_MIN_GAP_MIN * 60


def fetch_changed(conn, since, limit=200):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit은 1~1000 정수여야 합니다")
    cur = conn.cursor()
    cur.execute("""
        SELECT l.event_id, l.state, l.confirmation_count, l.contradiction_count,
               l.updated_at, e.summary, e.sentiment, e.market_impact,
               e.primary_tickers, e.event_type
        FROM news_event_lifecycle l
        JOIN events e ON e.id = l.event_id
        WHERE l.state = ANY(%s) AND l.updated_at >= %s
        ORDER BY l.updated_at DESC LIMIT %s
    """, (list(CHANGED_STATES), since, limit))
    events = [{
        "kind": "event_state", "event_id": int(r[0]), "state": r[1],
        "confirm": int(r[2] or 0), "contradict": int(r[3] or 0),
        "at": r[4].isoformat() if r[4] else None,
        "summary": (r[5] or "")[:200], "sentiment": float(r[6] or 0),
        "impact": float(r[7] or 0), "tickers": r[8] or [], "event_type": r[9] or "",
    } for r in cur.fetchall()]
    cur.execute("""
        SELECT conflict_id, subject, positive_events, negative_events, last_seen
        FROM news_conflicts WHERE last_seen >= %s ORDER BY last_seen DESC LIMIT %s
    """, (since, limit))
    conflicts = [{"kind": "conflict", "conflict_id": r[0], "subject": r[1],
                  "pos": len(r[2] or []), "neg": len(r[3] or []),
                  "at": r[4].isoformat() if r[4] else None} for r in cur.fetchall()]
    cur.close()
    return events, conflicts


def _num(v):  # 261220-1852B
    if isinstance(v, bool):
        return 0.0
    try:
        n = float(v)
    except (TypeError, ValueError):
        return 0.0
    return n if n == n and abs(n) != float("inf") else 0.0


def is_significant(e):
    if not isinstance(e, dict):  # 261220-1852B
        return False
    if e.get("kind") == "conflict":
        return True
    if e.get("kind") != "event_state":
        return False
    return _num(e.get("impact")) >= MIN_IMPACT or _num(e.get("contradict")) > 0


def keys_of(e):
    if not isinstance(e, dict):  # 261220-1852B
        return []
    if e.get("kind") == "event_state":
        try:
            event_id = int(e.get("event_id"))
        except (TypeError, ValueError):
            return []
        tickers = e.get("tickers") if isinstance(e.get("tickers"), (list, tuple)) else []
        return ["event:%d" % event_id] + ["tk:%s" % str(t) for t in tickers[:2]]
    if e.get("kind") == "conflict":
        return ["cf:%s" % str(e.get("subject") or "")]
    return []


def dedupe(items, state, now):
    if not isinstance(state, dict):  # 261220-1852B
        state = {}
    alerted = state.get("alerted")
    seen = dict(alerted) if isinstance(alerted, dict) else {}
    cutoff = (now - timedelta(hours=DEDUP_HOURS)).isoformat()
    seen = {k: v for k, v in seen.items() if isinstance(v, str) and v >= cutoff}
    seen_raw = state.get("seen_conflicts")
    seen_conf = {x for x in seen_raw if isinstance(x, (str, int))} if isinstance(seen_raw, (list, tuple, set)) else set()
    fresh, skipped = [], 0
    for e in items if isinstance(items, (list, tuple)) else []:
        if not isinstance(e, dict) or e.get("kind") not in ("event_state", "conflict") or not keys_of(e):
            skipped += 1
            continue
        if e["kind"] == "conflict" and e.get("conflict_id") in seen_conf:
            skipped += 1
            continue
        ks = keys_of(e)
        if any(k in seen for k in ks):
            skipped += 1
            continue
        e["_keys"] = ks
        fresh.append(e)
        for k in ks:          # 같은 배치 안에서도 같은 종목·같은 사건을 두 번 보내지 않는다
            seen[k] = now.isoformat()
    return fresh, skipped, seen


def line_of(e):
    if not isinstance(e, dict):  # 261220-1852B
        return ""
    if e.get("kind") == "conflict":
        return "충돌 | %s | 긍정 %d vs 부정 %d" % (str(e.get("subject") or ""), int(_num(e.get("pos"))), int(_num(e.get("neg"))))
    sentiment = _num(e.get("sentiment"))
    sign = "호재" if sentiment > 0 else "악재" if sentiment < 0 else "중립"
    tickers = e.get("tickers") if isinstance(e.get("tickers"), (list, tuple)) else []
    tk = ",".join(map(str, tickers[:3])) or "-"
    summary = e.get("summary") if isinstance(e.get("summary"), str) else ""
    return "%s | %s | 영향 %.2f | %s | %s" % (str(e.get("state") or ""), sign, _num(e.get("impact")), tk,
                                               summary.replace("\n", " ")[:90])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--notify", action="store_true")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--hours", type=_bounded_int(1, 720, "--hours"), default=24)
    ap.add_argument("--limit", type=_bounded_int(1, 1000, "--limit"), default=200)
    a = ap.parse_args()
    now = datetime.now(KST)
    st = load_state()
    since_s = st.get("last_run") or (now - timedelta(hours=a.hours)).isoformat()
    since = datetime.fromisoformat(since_s).astimezone(timezone.utc)

    conn = connect()
    events, conflicts = fetch_changed(conn, since, a.limit)
    conn.close()
    candidates = [e for e in events if is_significant(e)] + conflicts
    alerted_before = dict(st.get("alerted") or {})
    fresh, skipped, seen = dedupe(candidates, st, now)
    pending = list(st.get("pending") or [])
    # 쿨다운 중에 밀려 있던 것 + 이번에 새로 걸린 것
    todo, todo_keys = [], []
    fresh_ids = {id(e) for e in fresh}
    for e in pending + fresh:
        if not isinstance(e, dict) or e.get("kind") not in ("event_state", "conflict"):
            continue
        ks_raw = e.get("_keys")  # 261220-1852B
        ks = [k for k in ks_raw if isinstance(k, str)] if isinstance(ks_raw, (list, tuple)) else []
        if not ks:
            ks = keys_of(e)
        if not ks:
            continue
        kk = "|".join(sorted(ks))
        if kk in todo_keys:
            continue
        if id(e) not in fresh_ids and any(k in alerted_before for k in ks):
            continue
        todo_keys.append(kk)
        todo.append(e)
    print("since=%s | changed_state_events=%d | conflicts=%d | significant=%d | to_alert=%d | pending_prev=%d | dup_skipped=%d"
          % (since_s, len(events), len(conflicts), len(candidates), len(todo), len(pending), skipped))
    if a.stats:
        print("--stats: 변경 이벤트 %d 중 영향큰 것 %d (%.0f%%) — 알림에서 걸러진 %d"
              % (len(events), len(candidates), 100.0 * len(candidates) / max(len(events), 1), len(events) - len(candidates)))
    for e in todo[:15]:
        print("  -", line_of(e))

    can_notify = can_notify_at(st.get("last_notify"), now)

    if a.dry_run or a.stats:
        print("dry-run — 상태 파일을 쓰지 않았다")
        return

    if a.notify and todo:
        if can_notify:
            title = "세상 변화 %d건" % len(todo)
            body = "\n".join(line_of(e) for e in todo[:5])
            try:
                try:
                    import ntfy_core_push as _ncp
                except ImportError:
                    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                    import ntfy_core_push as _ncp
                _res = _ncp.push_notice("news_change_brief", title, body, gap_min=0, again_hours=0)
                if not _res.get("ok"):
                    raise RuntimeError("push_notice %s" % str(_res.get("reason") or _res)[:120])
                print("NOTIFIED", len(todo))
                st["last_notify"] = now.isoformat()
                for e in todo:
                    for k in (e.get("_keys") or keys_of(e)):
                        seen[k] = now.isoformat()
                st["seen_conflicts"] = sorted(set((st.get("seen_conflicts") or []) + [c["conflict_id"] for c in conflicts]))[-2000:]
                st["pending"] = []
            except Exception as ex:
                print("NOTIFY_FAILED", str(ex)[:120])
                st["pending"] = todo[-100:]
                for e in todo:
                    for k in (e.get("_keys") or keys_of(e)):
                        seen.pop(k, None)
                st["alerted"] = seen
                st["last_run"] = now.isoformat()
                save_state(st)
                return 1
        else:
            print("COOLDOWN — pending 에 쌓아 둔다 (%d건)" % len(todo))
            st["pending"] = todo[-100:]
            for e in todo:
                for k in (e.get("_keys") or keys_of(e)):
                    seen.pop(k, None)

    st["alerted"] = seen
    st["last_run"] = now.isoformat()
    save_state(st)
    print("state saved", STATE)


if __name__ == "__main__":
    sys.exit(main() or 0)
