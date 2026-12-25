#!/usr/bin/env python3
"""사내 연락망 (team_bus) — 토픽 구독형 · info/wake 분리 · 퇴역 이름 차단.

2026-12-18 지우님 정정(#38168) 반영 (티켓 261218-47).

쓰는 법
  python3 team_bus.py send <#토픽> "내용" [--from 이름] [--kind info|wake] [--ticket 261218-47]
  python3 team_bus.py inbox <이름> [--limit 20]
  python3 team_bus.py topics
  python3 team_bus.py log [#토픽] [--limit 20]
  python3 team_bus.py ask <#토픽> "질문" [--from 이름] [--ticket 번호]   # 질문+구독자 wake
  python3 team_bus.py reply <질문id> "답장" [--from 이름]                  # 답장+질문자 wake
  python3 team_bus.py asks                                                # 열린 질문 목록
  python3 team_bus.py ack <이름> "내용"            # 옛 방식(전체 수신확인)
  python3 team_bus.py ack <이름> <notice_id> "1줄 의견"  # 공지별 수신확인
  python3 team_bus.py notices [--limit 10]        # 최근 공지 확인 현황
  python3 team_bus.py publish <to> "내용" [--from 이름]   # 옛 직접 주소(호환)

규칙
- 발신자는 토픽(#코어 · #앱QA · #큐정돈 · #보안 · #총괄 · #긴급비상)만 단다.
  팀별 구독자는 ~/.hermes/registry/team_topics.json 한 곳에서 정한다.
- info(기본): 0원 적재. 로그·대시보드에만 남기고 아무도 깨우지 않는다.
- wake: 구독자에게만 q:team:wake:<이름> 채널로 신호를 보낸다(wake_subscriber 가 받는다).
- 퇴역 이름(muse_3 · 조율팀 · gemini_2~5 · teams.json retired)은 보내기·받기 모두 막는다.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
if not os.path.isdir(os.path.join(HOME, ".hermes", "registry")):
    HOME = os.environ.get("HERMES_BASE_HOME", "/home/fred9303")
# 261220-1167 (keyring_4): 공유 뿌리·큐 뿌리·이벤트 파일은 config/system_ssot.json 한 곳에서 읽는다.
# 값은 그대로 두고 읽는 자리만 1원화한다. ssot 가 없거나 깨지면 아래 기본값으로 떨어진다.
def _ssot_load():
    try:
        with open(os.path.join(HOME, ".hermes", "config", "system_ssot.json"),
                  encoding="utf-8") as _f:
            _d = json.load(_f)
        return _d if isinstance(_d, dict) else {}
    except Exception:
        return {}


_SSOT = _ssot_load()

TOPICS_FILE = os.path.join(HOME, ".hermes", "registry", "team_topics.json")
TEAMS_FILE = os.path.join(HOME, ".hermes", "registry", "teams.json")
KG_DB_PATH = os.environ.get("HERMES_KG_DB", os.path.join(HOME, ".hermes", "data", "kg.db"))
LOG_ALL = "team:log"


def kg_1hop_brief(kg_path=KG_DB_PATH, ticket_node_id="", max_chars=600):
    """kg.db 1-hop 이웃 최대 12줄, 600자 캡 브리핑 (KG_INJECT_V1=0 즉시 롤백)."""
    if os.getenv("KG_INJECT_V1", "1") == "0":
        return ""
    if not ticket_node_id:
        return ""
    try:
        import kg_store as _kgs
        return _kgs.kg_1hop_brief(kg_path, ticket_node_id, max_chars=max_chars)
    except Exception:
        pass
    import sqlite3
    if not os.path.exists(kg_path):
        return "kg_status=miss"
    try:
        con = sqlite3.connect(f"file:{kg_path}?mode=ro", uri=True, timeout=0.5)
    except sqlite3.Error:
        return "kg_status=miss"
    try:
        rows = con.execute(
            "SELECT e.rel, COALESCE(n.id, e.dst), COALESCE(n.title,'') FROM edges e "
            "LEFT JOIN nodes n ON n.id = e.dst WHERE e.src = ? "
            "ORDER BY e.weight DESC LIMIT 12",
            (ticket_node_id,),
        ).fetchall()
    except sqlite3.Error:
        return "kg_status=miss"
    finally:
        con.close()
    if not rows:
        return ""
    lines = [f"- {rel}: {nid or ''} {title}".strip() for rel, nid, title in rows]
    return ("\n".join(lines))[:max_chars]


def _inject_kg_brief(text, ticket=""):
    """배정/전달 메시지 끝부분에 1-hop 600자 캡 브리핑을 붙인다."""
    if os.getenv("KG_INJECT_V1", "1") == "0":
        return text, ""
    tid = (ticket or "").strip()
    if not tid:
        m = re.search(r"\b(26\d{4}-[A-Z0-9-]+)\b", str(text or ""))
        if m:
            tid = m.group(1)
    if not tid:
        return text, ""
    node_id = tid if tid.startswith("ticket:") else f"ticket:{tid}"
    brief = kg_1hop_brief(KG_DB_PATH, node_id, max_chars=600)
    if not brief:
        return text, ""
    if brief == "kg_status=miss":
        return f"{text}\n[kg_status=miss]", brief
    return f"{text}\n[KG 1-hop]\n{brief}", brief
LOG_MAX = 500
TOPIC_MAX = 200

# 261220-923: 공지별 수신확인 표. wake 발송이거나 📢 공지면 수신표를 만든다.
NOTICES_FILE = os.environ.get(
    "TEAM_BUS_NOTICES_FILE",
    os.path.join(HOME, ".hermes", "state", "team_notices.json"))
NOTICES_MAX = 200


def _notices_load():
    d = _load(NOTICES_FILE, {})
    return d if isinstance(d, dict) else {}


def _notices_save(d):
    try:
        os.makedirs(os.path.dirname(NOTICES_FILE), exist_ok=True)
        tmp = f"{NOTICES_FILE}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, NOTICES_FILE)
    except Exception:
        pass


def _notice_create(msg_id, topic, source, summary, subs, ticket=""):
    with _file_lock(NOTICES_FILE):  # 261225-87탄: auto_ack 와 동시 쓰기 직렬화
        d = _notices_load()
        d[msg_id] = {"notice_id": msg_id, "topic": topic, "from": source,
                     "summary": summary[:300], "ticket": ticket,
                     "ts": time.strftime("%F %T"),
                     "pending": list(subs), "acks": {}}
        if len(d) > NOTICES_MAX:  # 오래된 것부터 정리
            for k in sorted(d, key=lambda x: d[x].get("ts", ""))[:len(d) - NOTICES_MAX]:
                del d[k]
        _notices_save(d)
    return msg_id


def notices(limit=10):
    """최근 공지 확인 현황: [{notice_id, topic, ts, summary, acked, total, pending, acks}]"""
    d = _notices_load()
    rows = sorted(d.values(), key=lambda x: x.get("ts", ""), reverse=True)[:limit]
    out = []
    for n in rows:
        acks = n.get("acks", {}) or {}
        pending = [w for w in n.get("pending", []) if w not in acks]
        auto_acks = sum(1 for v in acks.values() if isinstance(v, dict) and v.get("auto"))
        out.append({"notice_id": n.get("notice_id"), "topic": n.get("topic"),
                    "from": n.get("from"), "ts": n.get("ts"),
                    "summary": n.get("summary"), "ticket": n.get("ticket", ""),
                    "acked": len(acks), "auto_acked": auto_acks,
                    "total": len(n.get("pending", [])),
                    "pending": pending, "acks": acks})
    return out


# ---------- 261225-87탄: 양방향 자동 ack + 지연 재시도 DLQ (TEAM_BUS_AUTO_ACK=0 즉시 롤백) ----------
# - auto_ack(): 수신(배달) 확인을 0원으로 기록 — 공지 수신표(team_notices.json) + ack_wait→acked + DLQ 완료.
# - enqueue_retry(): 쿨다운·부하게이트·잠금·기동오류로 못 깨운 wake 를 state/team_bus_retry_dlq.jsonl 에 적재.
# - process_retry_dlq(): 백오프(기본 60/300/900초) 지난 항목을 최대 3회 재발행, 24h TTL·초과 시 dead.
AUTO_ACK_DEFAULT = "1"
RETRY_DLQ_FILE = os.environ.get(
    "TEAM_BUS_RETRY_DLQ_FILE",
    os.path.join(HOME, ".hermes", "state", "team_bus_retry_dlq.jsonl"))
RETRY_LOCK_FILE = os.environ.get(
    "TEAM_BUS_RETRY_LOCK_FILE",
    os.path.join(HOME, ".hermes", "state", "team_bus_retry_dlq.lock"))
RETRY_MAX = int(os.environ.get("TEAM_BUS_RETRY_MAX", "3"))
RETRY_TTL_SEC = int(os.environ.get("TEAM_BUS_RETRY_TTL_SEC", str(24 * 3600)))
RETRY_BACKOFF = tuple(
    int(x) for x in os.environ.get("TEAM_BUS_RETRY_BACKOFF", "60,300,900").split(",") if x.strip())
RETRY_DLQ_MAX_PENDING = int(os.environ.get("TEAM_BUS_RETRY_DLQ_MAX", "400"))
_AUTO_ACK_SKIP = {"미정", "총괄팀", "실행팀", "지원팀", "any", "all", "전체", "모두", "unknown",
                  "nvidia_team", "openrouter_team"}


def auto_ack_enabled():
    """TEAM_BUS_AUTO_ACK=0 이면 자동 ack·DLQ 모두 OFF (1초 롤백)."""
    return os.environ.get("TEAM_BUS_AUTO_ACK", AUTO_ACK_DEFAULT) != "0"


def _file_lock(path, timeout=2.0):
    """state 파일 동시 쓰기 직렬화용 짧은 flock 컨텍스트 (실패해도 호출 흐름은 계속)."""
    import contextlib
    import fcntl

    @contextlib.contextmanager
    def _cm():
        fd = None
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            fd = os.open(path + ".flock", os.O_CREAT | os.O_RDWR, 0o664)
            end = time.time() + float(timeout)
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.time() >= end:
                        break
                    time.sleep(0.02)
        except OSError:
            pass
        try:
            yield
        finally:
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    os.close(fd)
                except OSError:
                    pass

    return _cm()


def _dlq_load():
    out = {}
    try:
        with open(RETRY_DLQ_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                k = e.get("key") if isinstance(e, dict) else None
                if k:
                    out[k] = e
    except FileNotFoundError:
        pass
    except OSError:
        pass
    return out


def _dlq_save(d):
    """원자적 재작성. done 은 통계로 옮겨 지우고, dead 는 1h·최근 200건만 남긴다(파일 비대 방지)."""
    try:
        os.makedirs(os.path.dirname(RETRY_DLQ_FILE) or ".", exist_ok=True)
        tmp = f"{RETRY_DLQ_FILE}.tmp.{os.getpid()}"
        cutoff = time.time() - 3600
        rows = []
        for e in d.values():
            st = e.get("status")
            if st == "done":
                continue
            if st == "dead" and float(e.get("updated_epoch") or 0) < cutoff:
                continue
            rows.append(e)
        rows.sort(key=lambda x: float(x.get("updated_epoch") or 0))
        dead_over = sum(1 for x in rows if x.get("status") == "dead") - 200
        out_rows = []
        for x in rows:
            if dead_over > 0 and x.get("status") == "dead":
                dead_over -= 1
                continue
            out_rows.append(x)
        with open(tmp, "w", encoding="utf-8") as f:
            for e in out_rows:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        os.replace(tmp, RETRY_DLQ_FILE)
    except OSError:
        pass


def auto_ack(who, msg_id, note="auto_ack", source="wake_subscriber"):
    """261225-87탄: 수신 확인을 기계가 자동 기록 (0원·0토큰·idempotent).
    q:team:auto_ack/acked 갱신 + team_notices.json acks[who] auto 표시 + 대기 중 DLQ 완료."""
    w = (who or "").strip().lstrip("@")
    mid = str(msg_id or "").strip()
    if not auto_ack_enabled():
        return {"ok": False, "disabled": True, "who": w, "msg_id": mid}
    if not w or not mid or w in _AUTO_ACK_SKIP:
        return {"ok": False, "detail": "skip_target", "who": w, "msg_id": mid}
    key = f"{w}|{mid}"
    now_ts = time.time()
    now_s = time.strftime("%F %T")
    already = False
    moved = 0
    try:
        already = redis("HEXISTS", "q:team:auto_ack", key) == "1"
        wait_raw = redis("HGET", "q:team:ack_wait", key)
        if wait_raw:
            if redis("HDEL", "q:team:ack_wait", key) == "1":
                redis("HSET", "q:team:acked", key, str(now_ts))
                redis("HINCRBY", "q:team:ack_stats", "by_auto_ack", "1")
                moved = 1
            try:
                lat_ms = max(0.0, (now_ts - float(wait_raw)) * 1000.0)
                redis("RPUSH", "q:team:auto_ack_lat_ms", f"{lat_ms:.3f}")
                redis("LTRIM", "q:team:auto_ack_lat_ms", "-500", "-1")
            except ValueError:
                pass
        redis("HSET", "q:team:auto_ack", key, str(now_ts))
        redis("EXPIRE", "q:team:auto_ack", str(3 * 24 * 3600))
    except Exception:  # noqa: BLE001 - Redis 장애가 본 흐름을 막지 않는다
        pass
    notice_hit = 0
    try:
        with _file_lock(NOTICES_FILE):
            d = _notices_load()
            n = d.get(mid)
            if isinstance(n, dict):
                acks = n.setdefault("acks", {})
                if w in (n.get("pending") or []) or w in acks:
                    if w not in acks or acks[w].get("auto"):
                        acks[w] = {"note": note, "auto": True, "ts": now_s, "via": source}
                        notice_hit = 1
                        d[mid] = n
                        _notices_save(d)
    except Exception:  # noqa: BLE001 - 공지표 실패가 ack 자체를 막지 않는다
        pass
    try:
        _dlq_mark_done(w, mid, "auto_ack")
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "who": w, "msg_id": mid, "moved": moved, "notice_acked": notice_hit,
            "duplicate": already, "ts": now_s}


def _dlq_mark_done(who, msg_id, reason=""):
    key = f"{who}|{msg_id}"
    with _file_lock(RETRY_LOCK_FILE):
        d = _dlq_load()
        e = d.get(key)
        if not e or e.get("status") != "pending":
            return False
        e["status"] = "done"
        e["last_reason"] = str(reason or "delivered")[:120]
        e["updated_epoch"] = time.time()
        e["updated_at"] = time.strftime("%F %T")
        d[key] = e
        _dlq_save(d)
    try:
        redis("HINCRBY", "q:team:dlq_stats", "done", "1")
    except Exception:  # noqa: BLE001
        pass
    return True


def enqueue_retry(who, payload, reason):
    """배달 실패(cooldown/load_gate/lock_held/spawn_error) wake 를 DLQ에 적재한다."""
    w = (who or "").strip().lstrip("@")
    if not auto_ack_enabled():
        return {"ok": False, "disabled": True}
    if not w or w in _AUTO_ACK_SKIP:
        return {"ok": False, "skipped": True, "detail": "skip_target"}
    rs = str(reason or "")
    if rs.startswith("gate:") or rs.startswith("skip:"):
        return {"ok": False, "skipped": True, "detail": "policy_gate"}
    payload = payload if isinstance(payload, dict) else {}
    mid = str(payload.get("id") or "")
    if not mid:
        return {"ok": False, "detail": "no_msg_id"}
    key = f"{w}|{mid}"
    now = time.time()
    with _file_lock(RETRY_LOCK_FILE):
        d = _dlq_load()
        old = d.get(key)
        if old and old.get("status") == "pending":
            old["last_reason"] = rs[:120]
            old["seen_count"] = int(old.get("seen_count") or 1) + 1
            d[key] = old
            _dlq_save(d)
            return {"ok": True, "duplicate": True, "key": key, "attempts": old.get("attempts", 0)}
        if old and old.get("status") in ("done", "dead"):
            return {"ok": False, "skipped": True, "detail": f"already_{old['status']}"}
        if sum(1 for x in d.values() if x.get("status") == "pending") >= RETRY_DLQ_MAX_PENDING:
            return {"ok": False, "skipped": True, "detail": "dlq_full"}
        backoff0 = RETRY_BACKOFF[0] if RETRY_BACKOFF else 60
        slim = {k: payload.get(k) for k in (
            "id", "topic", "kind", "from", "summary", "ticket", "ts", "to",
            "reply_to", "thread_id", "ask", "reply") if k in payload}
        slim["retry"] = True
        e = {"key": key, "who": w, "msg_id": mid, "reason": rs[:120],
             "attempts": 0, "first_at": now, "next_at": now + backoff0,
             "expires_at": now + RETRY_TTL_SEC, "status": "pending",
             "last_reason": rs[:120], "updated_epoch": now,
             "updated_at": time.strftime("%F %T"), "payload": slim}
        d[key] = e
        _dlq_save(d)
    try:
        redis("HINCRBY", "q:team:dlq_stats", "enqueued", "1")
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "key": key, "next_at": e["next_at"], "expires_at": e["expires_at"]}


def process_retry_dlq(now=None, limit=30):
    """기한이 된 DLQ 항목을 다시 q:team:wake:<who> 로 재발행. 최대 3회 백오프, 24h TTL."""
    if not auto_ack_enabled():
        return {"ok": True, "disabled": True, "retried": [], "retried_count": 0,
                "dead": [], "dead_count": 0, "done_skip": []}
    now = time.time() if now is None else float(now)
    retried, dead, done_skip = [], [], []
    with _file_lock(RETRY_LOCK_FILE):
        d = _dlq_load()
        due = sorted(
            (float(e.get("next_at") or 0), k) for k, e in d.items()
            if e.get("status") == "pending" and float(e.get("next_at") or 0) <= now)
        for _, key in due[:int(limit)]:
            e = d[key]
            who = e.get("who") or ""
            mid = e.get("msg_id") or ""
            if now > float(e.get("expires_at") or 0):
                e["status"] = "dead"
                e["last_reason"] = "ttl_expired"
                e["updated_epoch"] = now
                e["updated_at"] = time.strftime("%F %T", time.localtime(now))
                d[key] = e
                dead.append(key)
                continue
            try:
                if redis("HEXISTS", "q:team:acked", f"{who}|{mid}") == "1":
                    e["status"] = "done"
                    e["last_reason"] = "already_acked"
                    e["updated_epoch"] = now
                    d[key] = e
                    done_skip.append(key)
                    continue
            except Exception:  # noqa: BLE001
                pass
            if int(e.get("attempts") or 0) >= RETRY_MAX:
                e["status"] = "dead"
                e["last_reason"] = "max_attempts"
                e["updated_epoch"] = now
                e["updated_at"] = time.strftime("%F %T", time.localtime(now))
                d[key] = e
                dead.append(key)
                continue
            attempts = int(e.get("attempts") or 0) + 1
            e["attempts"] = attempts
            bo = RETRY_BACKOFF[min(attempts, len(RETRY_BACKOFF) - 1)] if RETRY_BACKOFF else 60
            e["next_at"] = now + bo
            e["updated_epoch"] = now
            e["updated_at"] = time.strftime("%F %T", time.localtime(now))
            payload = dict(e.get("payload") or {})
            payload["id"] = mid
            payload["retry_attempt"] = attempts
            e["payload"] = payload
            d[key] = e
            try:
                redis("PUBLISH", f"q:team:wake:{who}", json.dumps(payload, ensure_ascii=False))
                redis("HINCRBY", "q:team:dlq_stats", "republished", "1")
                retried.append(key)
            except Exception as exc:  # noqa: BLE001
                e["last_reason"] = f"republish_err:{str(exc)[:80]}"
        _dlq_save(d)
    if dead:
        try:
            redis("HINCRBY", "q:team:dlq_stats", "dead", str(len(dead)))
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "disabled": False, "retried": retried, "retried_count": len(retried),
            "dead": dead, "dead_count": len(dead), "done_skip": done_skip}


def dlq_status():
    d = _dlq_load()
    now = time.time()
    pend = [e for e in d.values() if e.get("status") == "pending"]
    dead = [e for e in d.values() if e.get("status") == "dead"]
    by_reason = {}
    for e in pend:
        r = str(e.get("reason") or "-").split(":")[0]
        by_reason[r] = by_reason.get(r, 0) + 1
    return {"ok": True, "enabled": auto_ack_enabled(), "pending": len(pend),
            "due_now": sum(1 for e in pend if float(e.get("next_at") or 0) <= now),
            "dead": len(dead), "max_attempts": RETRY_MAX, "ttl_sec": RETRY_TTL_SEC,
            "backoff": list(RETRY_BACKOFF), "by_reason": by_reason, "file": RETRY_DLQ_FILE}


# 261220-SYS1: 고정 공지판(--pin) 10건 유지 + 월별 jsonl 아카이브 + 기상 델타(최대 3건)
MAX_PINS = 10
PIN_FILE = Path(os.environ.get(
    "TEAM_BUS_PIN_FILE",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/고정공지.json"))
PIN_ARCHIVE_DIR = Path(os.environ.get(
    "TEAM_BUS_PIN_ARCHIVE_DIR",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/archive"))


def add_pin(pin_file: Path | None = None, archive_dir: Path | None = None,
            author: str = "미상", text: str = "", scope: str = "all") -> dict:
    """고정 공지 추가: 최신 10건만 유지하고 초과분은 월별 jsonl에 append."""
    pin_file = Path(PIN_FILE if pin_file is None else pin_file)
    archive_dir = Path(PIN_ARCHIVE_DIR if archive_dir is None else archive_dir)
    body = str(text or "").strip()
    if not body:
        raise ValueError("PIN_TEXT_EMPTY")
    data = json.loads(pin_file.read_text(encoding="utf-8")) if pin_file.exists() else {"last_seq": 0, "pins": []}
    seq = int(data.get("last_seq", 0)) + 1
    item = {
        "seq": seq,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "author": str(author or "미상"),
        "scope": str(scope or "all"),
        "text": body,
    }
    data["last_seq"] = seq
    pins_list = list(data.get("pins") or [])
    pins_list.append(item)

    if len(pins_list) > MAX_PINS:
        overflow = pins_list[:-MAX_PINS]
        pins_list = pins_list[-MAX_PINS:]
        archive_dir.mkdir(parents=True, exist_ok=True)
        arch = archive_dir / f"고정공지_{time.strftime('%Y-%m')}.jsonl"
        with arch.open("a", encoding="utf-8") as f:
            for row in overflow:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    data["pins"] = pins_list
    pin_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = pin_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(pin_file)
    return item


def get_unacked_pins_for_wake(pin_file: Path | None = None,
                              worker_status_file: Path | None = None,
                              worker_id: str = "",
                              max_inject: int = 3) -> tuple[list[dict], int]:
    """기상 시 last_ack_pin 이후 미확인 고정 공지 최대 max_inject건 추출 (0토큰)."""
    pin_file = Path(PIN_FILE if pin_file is None else pin_file)
    if worker_status_file is None:
        worker_status_file = Path(HOME) / ".hermes" / "worker_status" / f"{worker_id}.json"
    else:
        worker_status_file = Path(worker_status_file)
    st = json.loads(worker_status_file.read_text(encoding="utf-8")) if worker_status_file.exists() else {}
    last_ack = int(st.get("last_ack_pin", 0))
    if not pin_file.exists():
        return [], last_ack
    pin_data = json.loads(pin_file.read_text(encoding="utf-8"))
    pending = [
        p for p in pin_data.get("pins", [])
        if int(p.get("seq", 0)) > last_ack and p.get("scope", "all") in {"all", worker_id}
    ]
    if not pending:
        return [], last_ack
    batch = pending[-max_inject:]
    return batch, int(batch[-1]["seq"])


def ack_pin(worker_status_file: Path, ack_seq: int) -> None:
    """단조 증가 비교(ack_seq > last_ack_pin) 후 worker_status/<id>.json에 영수증 기록."""
    worker_status_file = Path(worker_status_file)
    st = json.loads(worker_status_file.read_text(encoding="utf-8")) if worker_status_file.exists() else {}
    if int(ack_seq) > int(st.get("last_ack_pin", 0)):
        st["last_ack_pin"] = int(ack_seq)
        worker_status_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = worker_status_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        tmp.replace(worker_status_file)

# 지우님 정정(#38168)에 이름을 직접 댄 퇴역 표기. teams.json retired 와 합쳐 쓴다.
RETIRED_EXTRA = {"조율팀", "gemini_2", "gemini_3", "gemini_4", "gemini_5"}


def redis(*args):
    return subprocess.run(["redis-cli", "--raw"] + list(args),
                          capture_output=True, text=True, timeout=10).stdout.strip()


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def topics():
    return _load(TOPICS_FILE, {}).get("topics", {})


def _retired():
    d = _load(TEAMS_FILE, {})
    return set(d.get("retired", [])) | RETIRED_EXTRA


def _blocked(name):
    """퇴역 이름이면 True. (정규 이름과 빈 값은 통과)"""
    n = (name or "").strip().lstrip("@")
    return bool(n) and n in _retired()


def subscribers(topic):
    t = topic if topic.startswith("#") else "#" + topic
    return [w for w in topics().get(t, []) if not _blocked(w)], t


def _jsonl(key, payload, cap):
    redis("LPUSH", key, json.dumps(payload, ensure_ascii=False))
    redis("LTRIM", key, "0", str(cap - 1))


def _mark_redis_ack(who, note="받았어요"):
    """수신 확인을 Redis 해시(q:team:ack_wait -> q:team:acked, team:ack:last)에 기록한다."""
    w = (who or "").strip().lstrip("@")
    if not w:
        return 0
    now_ts = str(time.time())
    moved = 0
    keys_raw = redis("HKEYS", "q:team:ack_wait")
    for k in (keys_raw.splitlines() if keys_raw else []):
        if k.startswith(w + "|"):
            if redis("HDEL", "q:team:ack_wait", k) == "1":
                redis("HSET", "q:team:acked", k, now_ts)
                moved += 1
    if moved:
        redis("HINCRBY", "q:team:ack_stats", "by_team_bus", str(moved))
    redis("HSET", "team:ack:last", w, json.dumps(
        {"at": time.strftime("%F %T"), "note": note, "moved": moved}, ensure_ascii=False))
    return moved


def _booster_deliver(summary, source, topic=""):
    """261220: [부스트모드 ...] 지시를 booster_control 에 반영하고 대상 키링 인박스에 넣으며,
    load_gate·쿨다운(300초)을 지켜 깨운다. 실패해도 본 메시지 흐름을 막지 않는다."""
    if not re.match(r"\s*\[부스트모드", str(summary or "")):
        return None
    try:
        import booster_control as _bc
    except Exception:
        return None
    try:
        res = _bc.apply_message(summary, by=source)
    except Exception as e:
        return {"ok": False, "detail": "booster err:%s" % str(e)[:60]}
    if not res or not res.get("ok") or res.get("action") == "status":
        return res
    tgs = res.get("targets") or []
    payload = {"id": "tb_%d_booster" % int(time.time() * 1000), "topic": topic or "#부스터",
               "kind": "info", "from": source, "summary": summary, "ticket": "",
               "ts": time.strftime("%F %T")}
    try:
        import load_gate as _lg
        lg_ok = bool(_lg.check(persist=False).get("allowed", True))
    except Exception:
        lg_ok = True
    now_ts = time.time()
    woken, skipped = [], []
    for b in tgs:
        targets = [b]
        try:
            lim = int(_bc.effective_slot_limit(b))
        except Exception:
            lim = 1
        if res.get("action") == "on" and lim > 1:
            targets += _bc.slot_folders(b)[1:lim]
        for w in targets:
            try:
                _jsonl("team:inbox:" + w, payload, 100)
                redis("HSET", "q:team:ack_wait", f"{w}|{payload['id']}", str(now_ts))
            except Exception:
                pass
            if not lg_ok:
                skipped.append(f"{w}:load_gate")
                continue
            cd_key = "q:booster:last_wake:" + w
            try:
                last = float(redis("GET", cd_key) or 0)
            except Exception:
                last = 0.0
            if now_ts - last < 300:
                skipped.append(f"{w}:cooldown")
                continue
            try:
                redis("SET", cd_key, str(now_ts), "EX", "900")
                redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
                woken.append(w)
            except Exception:
                skipped.append(f"{w}:err")
    res["woken"] = woken
    res["wake_skipped"] = skipped
    res["load_gate_ok"] = lg_ok
    return res


def send(topic, summary, source="", kind="info", ticket=""):
    """토픽으로 한 통. info 는 적재만, wake 는 구독자 깨움."""
    subs, t = subscribers(topic)
    if t not in topics():
        return {"ok": False, "detail": "모르는 토픽 %s (topics 로 목록 확인)" % topic}
    if _blocked(source):
        return {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
    booster_res = None
    try:
        booster_res = _booster_deliver(summary, source, topic=t)
    except Exception:
        booster_res = None
    kind = "wake" if kind == "wake" else "info"
    now = time.strftime("%F %T")
    msg_id = "tb_%d_%d" % (int(time.time() * 1000), os.getpid())
    summary_out, kg_brief = _inject_kg_brief(summary, ticket=ticket)
    payload = {"id": msg_id, "topic": t, "kind": kind, "from": source, "summary": summary_out,
               "ticket": ticket, "ts": now, "to": subs}
    if kg_brief:
        payload["kg_brief"] = kg_brief
    _jsonl(LOG_ALL, payload, LOG_MAX)
    _jsonl("team:topic:" + t, payload, TOPIC_MAX)
    redis("PUBLISH", "team:topic:" + t, json.dumps(payload, ensure_ascii=False))
    woken = []
    notice_id = ""
    if kind == "wake" or "📢" in summary:
        notice_id = _notice_create(msg_id, t, source, summary, subs, ticket)
    if kind == "wake":
        now_ts = str(time.time())
        for w in subs:
            # 261225-87탄: 수신 자동 ack 보다 먼저 대기표를 등록해야 레이스가 없다
            redis("HSET", "q:team:ack_wait", f"{w}|{msg_id}", now_ts)
            redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
            _jsonl("team:inbox:" + w, payload, 100)
            woken.append(w)
    _out = {"ok": True, "id": msg_id, "notice_id": notice_id, "topic": t, "kind": kind, "subscribers": subs, "woken": woken}
    if booster_res:
        _out["booster"] = booster_res
    return _out


def publish(to, summary, source="muse"):
    """옛 직접 주소. 팀 이름은 teams.json 으로 풀고, 퇴역 이름은 막는다."""
    if _blocked(source):
        return {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
    _bdel = None
    if re.match(r"\s*\[부스트모드", str(summary or "")):
        try:
            _bdel = _booster_deliver(summary, source, topic="publish")
        except Exception:
            _bdel = None
    d = _load(TEAMS_FILE, {})
    targets = d.get("teams", {}).get(to)
    if targets is None:
        if to in ("any", "all"):
            targets = ["any"]
        else:
            targets = [to]
    targets = [t for t in targets if not _blocked(t)]
    if not targets:
        return {"ok": False, "detail": "퇴역·없는 받는 사람: %s" % to}
    now = time.strftime("%F %T")
    msg_id = "tb_%d_%d" % (int(time.time() * 1000), os.getpid())
    payload = {"id": msg_id, "to": targets, "from": source, "summary": summary, "ts": now, "kind": "info"}
    _jsonl(LOG_ALL, payload, LOG_MAX)
    now_ts = str(time.time())
    for t in targets:
        _jsonl("team:inbox:" + t, payload, 100)
        if t not in ("any", "all"):
            redis("HSET", "q:team:ack_wait", f"{t}|{msg_id}", now_ts)
    try:
        if any(k in str(to).lower() for k in ("gemini", "all", "모두", "전체", "bridge")):
            _evf = _SSOT.get("events_file") or "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
            # 261224-5YR-TOKEN-WASTE1: /events -> team_bus 미러 -> 여기서 다시 events 로 되쓰는 echo 가
            # 같은 요약을 두 번 남겼다(20:15~21:15 원문+echo 같은요약 41쌍). 최근 180초 안에 같은
            # 요약(공백·숫자 정규화)이 이미 있으면 echo 를 건너뛴다. 지문이 다르면 그대로 쓴다.
            _dup = False
            try:
                import re as _re, time as _t
                _norm = _re.sub(r"\s+", " ", _re.sub(r"\d+", "#", str(summary or ""))).strip()
                _cut = _t.time() - 180
                with open(_evf, encoding="utf-8", errors="ignore") as _rf:
                    _rf.seek(0, 2)
                    _sz = _rf.tell()
                    _rf.seek(max(0, _sz - 120000))
                    _lines = _rf.read().splitlines()
                for _ln in reversed(_lines[-400:]):
                    try:
                        _o = json.loads(_ln)
                    except Exception:
                        continue
                    _on = _re.sub(r"\s+", " ", _re.sub(r"\d+", "#", str(_o.get("summary") or ""))).strip()
                    if _norm and _on and (_on == _norm or (len(_norm) >= 30 and (_on.startswith(_norm[:200]) or _norm.startswith(_on[:200])))):
                        _dup = True
                        break
            except Exception:
                _dup = False
            if not _dup:
                _ev_rec = {"id": msg_id, "ts": now, "source": source, "to": str(to), "summary": summary, "_from_team_bus": True}
                with open(_evf, "a", encoding="utf-8") as _f:
                    _f.write(json.dumps(_ev_rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    _pout = {"ok": True, "id": msg_id, "to": targets}
    if _bdel:
        _pout["booster"] = _bdel
    return _pout


def inbox(who, limit=20):
    out = redis("LRANGE", "team:inbox:" + who, "0", str(limit - 1))
    lines = out.splitlines() if out else []
    if lines and not _blocked(who):
        _mark_redis_ack(who, note="inbox_read")
    return lines


def log(topic="", limit=20):
    key = LOG_ALL if not topic else "team:topic:" + (topic if topic.startswith("#") else "#" + topic)
    out = redis("LRANGE", key, "0", str(limit - 1))
    return out.splitlines() if out else []


def ack(who, note="받았어요", notice_id=""):
    if _blocked(who):
        return {"ok": False, "detail": "퇴역 이름 차단: %s" % who}
    notice = None
    if notice_id:
        with _file_lock(NOTICES_FILE):
            d = _notices_load()
            if notice_id not in d:
                return {"ok": False, "detail": "모르는 공지 %s (notices 로 목록 확인)" % notice_id}
            d[notice_id].setdefault("acks", {})[who] = {
                "note": note, "ts": time.strftime("%F %T")}
            _notices_save(d)
            n = d[notice_id]
        notice = {"notice_id": notice_id, "acked": len(n["acks"]),
                  "total": len(n.get("pending", [])),
                  "pending": [w for w in n.get("pending", []) if w not in n["acks"]]}
    moved = _mark_redis_ack(who, note=note)
    msg = json.dumps({"from": who, "note": note, "ts": time.strftime("%F %T"), "moved": moved},
                     ensure_ascii=False)
    return {"ok": True, "moved": moved, "notice": notice, "subscribers": redis("PUBLISH", "team:ack", msg)}


def ack_status(who=""):
    wait_raw = redis("HKEYS", "q:team:ack_wait")
    wait_keys = [k for k in (wait_raw.splitlines() if wait_raw else []) if not who or k.startswith(who + "|")]
    acked_cnt = redis("HLEN", "q:team:acked") or "0"
    last_info = redis("HGET", "team:ack:last", who) if who else ""
    return {"ok": True, "ack_wait": len(wait_keys), "acked_total": int(acked_cnt) if acked_cnt.isdigit() else 0,
            "waiting_keys": wait_keys[:20], "last": json.loads(last_info) if last_info else None}



# ---------- 261219-893: ask / reply 양방향 대화 (최대 2왕복) ----------
ASK_MAX_HOPS = 3          # 티켓당 질문(왕복) 상한 (261219-S12: 3회 초과 차단)
ASK_DEDUPE_SEC = 600      # 같은 질문 10분 내 중복 금지
ASK_UNANSWERED_SEC = 600  # 261219-S12: 질문 10분 무응답이면 총괄로 자동 에스컬레이션
CONV_DIR = (_SSOT.get("shared_root") or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유") + "/대화록"
QUEUE_ROOT = _SSOT.get("queue_root") or "/home/fred9303/.hermes/local_queue/백로그_큐"


def _hgetall_dict(key):
    raw = redis("HGETALL", key)
    lines = raw.splitlines() if raw else []
    out = {}
    for i in range(0, len(lines) - 1, 2):
        out[lines[i]] = lines[i + 1]
    return out


def _conversation_log(kind, qid, topic, ticket, who, text):
    """대화록/ 에 1줄 기록 (0원). 실패해도 대화는 계속."""
    try:
        os.makedirs(CONV_DIR, exist_ok=True)
        day = time.strftime("%F")
        path = os.path.join(CONV_DIR, "사내연락망_%s.md" % day)
        line = "- %s %s %s%s [%s] %s: %s (id=%s)\n" % (
            time.strftime("%H:%M"), kind, topic or "", (" " + ticket) if ticket else "",
            ticket or "-", who or "-", re.sub(r"\s+", " ", text)[:300], qid)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def _ticket_append(ticket, qid, kind, who, text):
    """해당 티켓 ## 협업대화 절에 1줄 자동 기록. 티켓을 못 찾으면 조용히 넘어간다."""
    if not ticket:
        return
    try:
        import glob
        hits = []
        for pat in ("대기", "진행중/*", "진행중", "보류", "완료", "완료/*"):
            hits += glob.glob(os.path.join(QUEUE_ROOT, pat, "*%s*.md" % ticket))
        if not hits:
            return
        path = sorted(hits, key=os.path.getmtime)[-1]
        line = "- %s %s [%s] %s: %s (id=%s)\n" % (
            time.strftime("%F %H:%M"), kind, ticket, who or "-",
            re.sub(r"\s+", " ", text)[:300], qid)
        with open(path, encoding="utf-8") as f:
            cur = f.read()
        if "## 협업대화" in cur:
            head, tail = cur.split("## 협업대화", 1)
            # 절 첫 줄들 바로 뒤에 넣는다
            nl = tail.find("\n")
            new = head + "## 협업대화" + (tail[:nl + 1] if nl >= 0 else "\n") + line + (tail[nl + 1:] if nl >= 0 else "")
        else:
            new = cur.rstrip("\n") + "\n\n## 협업대화\n" + line
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
    except Exception:
        pass


def _ask_needs_decision(ticket, topic, source, hops, max_hops):
    """261219-S12: 왕복 상한 도달 → #총괄 에 결정 요청 wake 1회 (같은 티켓 30분 쿨다운)."""
    if not ticket:
        return False
    key = "team:ask:decision:" + str(ticket)
    if redis("SET", key, "1", "NX", "EX", "1800") != "OK":
        return False
    try:
        subs, t = subscribers("#총괄")
        now = time.strftime("%F %T")
        msg = ("[핑퐁 상한] %s 질문·답변이 %s회를 넘어 추가 왕복을 막았습니다. "
               "총괄이 결정(진행/보류/종결)을 내려 주세요. — 보낸이 %s") % (ticket, max_hops, source or "미상")
        payload = {"id": "tb_%d_%d" % (int(time.time() * 1000), os.getpid()), "topic": "#총괄",
                   "kind": "wake", "from": "team_bus", "summary": msg, "ticket": ticket,
                   "ts": now, "to": subs, "decision_request": True}
        _jsonl(LOG_ALL, payload, LOG_MAX)
        _jsonl("team:topic:#총괄", payload, TOPIC_MAX)
        for w in subs:
            redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
            _jsonl("team:inbox:" + w, payload, 100)
        _conversation_log("decision", "dec-" + str(ticket), "#총괄", ticket, source, msg)
        _ticket_append(ticket, "dec-" + str(ticket), "decision", "team_bus", msg)
        return True
    except Exception:
        return False


def _worker_state(name):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import worker_verdict
        return str(worker_verdict.judge(name).get("state") or "unknown")
    except Exception:
        return "unknown"


def recall_stale_asks(min_age=300, limit=50):
    """261220-924 (2): 열린 ask 가 5분 무응답이면 구독자에게 1회 자동 재호출.
    같은 qid 에는 한 번만(재호출 표시). 대화 왕복 상한은 그대로. 0원.
    """
    out = []
    raw = redis("LRANGE", "team:ask:open", "0", str(int(limit) - 1))
    for qid in (raw.splitlines() if raw else []):
        if not qid.strip():
            continue
        d = _hgetall_dict("team:ask:" + qid)
        if not d or (d.get("status") or "open") != "open":
            continue
        if d.get("recalled_at"):
            continue
        try:
            age = time.time() - time.mktime(time.strptime(d.get("ts") or "", "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if age < int(min_age):
            continue
        subs, t = subscribers(d.get("topic") or "")
        if not subs:
            continue
        now = time.strftime("%F %T")
        msg = ("[5분 무응답 재호출] %s 질문 %s 에 아직 답이 없습니다. 답장(reply) 부탁드려요. 질문: %s" % (
            d.get("ticket") or "-", qid, (d.get("summary") or "")[:120]))
        payload = {"id": "rc_%d_%d" % (int(time.time() * 1000), os.getpid()),
                   "topic": t, "kind": "wake", "from": "team_bus", "summary": msg,
                   "ticket": d.get("ticket") or "", "ts": now, "to": subs,
                   "recall": True, "reply_to": qid,
                   "thread_id": d.get("thread_id") or ""}
        _jsonl(LOG_ALL, payload, LOG_MAX)
        redis("PUBLISH", "team:topic:" + t, json.dumps(payload, ensure_ascii=False))
        for w in subs:
            redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
            _jsonl("team:inbox:" + w, payload, 100)
        redis("HSET", "team:ask:" + qid, "recalled_at", now)
        out.append(qid)
    return out


def escalate_stale_asks(min_age=ASK_UNANSWERED_SEC, limit=50):
    """261219-S12: 10분 넘게 답 없는 열린 질문 → 수신자가 휴먼/미확인이면 총괄(pickle_2·muse)로 넘김.

    새 프로세스·크론 없이 기존 5분 정리 주기(auto_queue_self_heal)가 부른다. 0원.
    반환: 에스컬레이션한 질문 id 목록.
    """
    out = []
    _st_cache = {}   # 261224 AI협업 점검: 질문마다 구독자 14명 judge 를 다시 돌려 46초 걸리던 것 → 1회만
    raw = redis("LRANGE", "team:ask:open", "0", str(int(limit) - 1))
    for qid in (raw.splitlines() if raw else []):
        if not qid.strip():
            continue
        d = _hgetall_dict("team:ask:" + qid)
        if not d or (d.get("status") or "open") != "open":
            continue
        if d.get("escalated_at"):
            continue
        try:
            age = time.time() - time.mktime(time.strptime(d.get("ts") or "", "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if age < int(min_age):
            continue
        subs, t = subscribers(d.get("topic") or "")
        if not subs:
            continue
        states = {}
        for _w in subs:
            if _w not in _st_cache:
                _st_cache[_w] = _worker_state(_w)
            states[_w] = _st_cache[_w]
        # 누구 하나라도 받을 수 있으면 그대로 둔다. 전원 휴먼/미확인일 때만 넘긴다.
        if any(st not in ("human", "unknown") for st in states.values()):
            continue
        asker = d.get("from") or ""
        targets = [w for w in ("pickle_2", "muse") if w not in subs and w != asker]
        now = time.strftime("%F %T")
        msg = ("[무응답 10분] %s 질문 %s 이 %d분째 답이 없습니다(수신자 상태: %s). "
               "인계: %s. 질문: %s") % (
            d.get("ticket") or "-", qid, int(age // 60),
            ", ".join("%s=%s" % (w, st) for w, st in states.items()),
            ",".join(targets) or "-", (d.get("summary") or "")[:120])
        payload = {"id": "tb_%d_%d" % (int(time.time() * 1000), os.getpid()), "topic": t,
                   "kind": "wake", "from": "team_bus", "summary": msg,
                   "ticket": d.get("ticket") or "", "ts": now,
                   "to": targets or subs, "escalate": True, "reply_to": qid}
        _jsonl(LOG_ALL, payload, LOG_MAX)
        redis("PUBLISH", "team:topic:" + t, json.dumps(payload, ensure_ascii=False))
        for w in (targets or subs):
            redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
            _jsonl("team:inbox:" + w, payload, 100)
            redis("HSET", "q:team:ack_wait", "%s|%s" % (w, qid), str(time.time()))
        redis("HSET", "team:ask:" + qid, "escalated_at", now, "escalated_to", ",".join(targets or subs))
        _conversation_log("escalate", qid, t, d.get("ticket") or "", "team_bus", msg)
        if d.get("ticket"):
            _ticket_append(d.get("ticket"), qid, "escalate", "team_bus", msg)
        out.append(qid)
    return out


def escalate_stale_acks(min_age=ASK_UNANSWERED_SEC, limit=80, max_items=8):
    """261219-S12: q:team:ack_wait 에서 10분 넘게 수신확인 없는 wake → 수신자가 휴먼/미확인이면 총괄로 넘김.

    여러 건은 한 통으로 묶어 총괄 inbox 를 채우지 않는다(최대 max_items 건, 나머지는 다음 주기).
    """
    out = []
    raw = redis("HKEYS", "q:team:ack_wait")
    now = time.time()
    for k in (raw.splitlines() if raw else [])[:int(limit)]:
        if "|" not in k:
            continue
        who, mid = k.split("|", 1)
        if who in ("미정", "총괄팀", "실행팀", "지원팀", "any", "all") or who.startswith("__"):
            continue
        try:
            ts = float(redis("HGET", "q:team:ack_wait", k) or 0)
        except Exception:
            continue
        age = now - ts
        if age < int(min_age):
            continue
        st = _worker_state(who)
        if st not in ("human", "unknown"):
            continue
        key = "team:ack:esc:" + k
        if redis("SET", key, "1", "NX", "EX", "3600") != "OK":
            continue
        out.append((who, mid, int(age // 60), st))
        if len(out) >= int(max_items):
            break
    if out:
        targets = ["pickle_2"]
        if out and all(w != "muse" for w, *_ in out):
            targets.append("muse")
        lines = ["%s %s(%d분, %s)" % (who, mid, age, st) for who, mid, age, st in out]
        msg = "[무응답 10분] wake %d건이 수신확인 없음 — %s" % (len(out), "; ".join(lines)[:400])
        payload = {"id": "tb_%d_%d" % (int(time.time() * 1000), os.getpid()), "topic": "#총괄",
                   "kind": "wake", "from": "team_bus", "summary": msg, "ts": time.strftime("%F %T"),
                   "to": targets, "escalate": True}
        _jsonl(LOG_ALL, payload, LOG_MAX)
        for w in targets:
            redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
            _jsonl("team:inbox:" + w, payload, 100)
    return ["%s|%s" % (who, mid) for who, mid, _, _ in out]


def auto_ack_stale_human(min_age=3600, limit=500):
    """261219-F08: 휴먼 상태로 1시간 넘은 wake 수신대기를 자동 ack 정리한다.

    총괄 에스컬레이션(10분)이 지난 뒤에도 휴먼이라 못 받는 건만 정리해
    인박스 노이즈를 줄인다. 미확인·활동 중 수신자는 건드리지 않는다.
    기존 5분 정리 주기(auto_queue_self_heal -> escalate-stale)에 함께 탄다.
    """
    out = []
    raw = redis("HKEYS", "q:team:ack_wait")
    now = time.time()
    states = {}
    for k in (raw.splitlines() if raw else [])[:int(limit)]:
        if "|" not in k:
            continue
        who, mid = k.split("|", 1)
        if who in ("미정", "총괄팀", "실행팀", "지원팀", "any", "all") or who.startswith("__") or who.startswith("-"):
            continue
        try:
            ts = float(redis("HGET", "q:team:ack_wait", k) or 0)
        except Exception:
            continue
        if now - ts < int(min_age):
            continue
        if who not in states:
            states[who] = _worker_state(who)
        if states[who] != "human":
            continue
        if redis("HDEL", "q:team:ack_wait", k) == "1":
            redis("HSET", "q:team:acked", k, str(now))
            out.append(k)
    if out:
        redis("HINCRBY", "q:team:ack_stats", "by_auto_human_stale", str(len(out)))
    return out


ASK_EXPIRE_HOURS = 24  # 261224 AI협업 점검: 24시간 넘게 답 없는 열린 질문 만료(적체 해소)


def expire_stale_asks(max_age_hours=ASK_EXPIRE_HOURS):
    """team:ask:open 목록을 훑어 닫힌 항목은 빼고, 오래(기본 24시간) 방치된 열린 질문은
    status=expired 로 닫아 목록에서 뺀다. (261224 AI협업 점검: 목록 200칸 상한에 답변분·
    오래된 질문이 쌓여 586건이 open 으로 적체되던 것 정리. 키 삭제 없음·0원)"""
    out = []
    now = time.time()
    now_s = time.strftime("%F %T")
    raw = redis("LRANGE", "team:ask:open", "0", "-1")
    for qid in (raw.splitlines() if raw else []):
        qid = qid.strip()
        if not qid:
            continue
        d = _hgetall_dict("team:ask:" + qid)
        if not d:
            redis("LREM", "team:ask:open", "0", qid)
            continue
        st = d.get("status") or "open"
        if st != "open":
            redis("LREM", "team:ask:open", "0", qid)   # 답변·만료 등 닫힌 항목은 목록에서 정리
            continue
        try:
            age = now - time.mktime(time.strptime(d.get("ts") or "", "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if age < float(max_age_hours) * 3600:
            continue
        redis("HSET", "team:ask:" + qid, "status", "expired", "expired_at", now_s)
        redis("LREM", "team:ask:open", "0", qid)
        out.append(qid)
    return out


def ask(topic, question, source="", ticket="", max_hops=ASK_MAX_HOPS):
    """토픽 구독자에게 질문하고 답장을 기다린다. 티켓당 max_hops 왕복 상한, 10분 중복 금지."""
    if _blocked(source):
        return {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
    subs, t = subscribers(topic)
    if t not in topics():
        return {"ok": False, "detail": "모르는 토픽 %s (topics 로 목록 확인)" % topic}
    if not subs:
        return {"ok": False, "detail": "구독자 없는 토픽 %s" % t}
    q = re.sub(r"\s+", " ", question or "").strip()
    if not q:
        return {"ok": False, "detail": "빈 질문"}
    dedupe_key = "team:ask:dedupe:" + hashlib.sha1(
        ("%s|%s|%s" % (ticket or "", t, q)).encode("utf-8")).hexdigest()
    if redis("EXISTS", dedupe_key) == "1":
        return {"ok": False, "detail": "같은 질문 10분 내 중복 금지 (%s)" % (redis("GET", dedupe_key) or ""),
                "dedupe": True}
    hops = 0
    if ticket:
        try:
            hops = int(redis("HGET", "team:ask:hops", ticket) or "0")
        except Exception:
            hops = 0
        if hops >= int(max_hops):
            # 261219-S12: 상한 도달 = 핑퐁 차단 + 총괄/보류 결정 요청으로 넘김(1회만)
            decided = _ask_needs_decision(ticket, t, source, hops, max_hops)
            return {"ok": False, "detail": "왕복 상한(%s) 도달 — 티켓 %s 핑퐁 차단, 총괄 결정 요청" % (max_hops, ticket),
                    "max_hops": True, "hops": hops, "decision_requested": decided}
    now = time.strftime("%F %T")
    qid = "q_%d_%d" % (int(time.time() * 1000), os.getpid())
    # 261220-924: 카톡식 thread_id 묶기 — 같은 티켓의 질문·답장·후속 질문이 한 스레드로 이어진다
    thread_id = ""
    try:
        if ticket:
            thread_id = redis("GET", "team:thread:ticket:" + str(ticket)) or ""
        if not thread_id:
            thread_id = "th_%d_%d" % (int(time.time() * 1000), os.getpid())
            if ticket:
                redis("SET", "team:thread:ticket:" + str(ticket), thread_id)
    except Exception:
        thread_id = ""
    # 261219-S04: 막힘 보고는 10분 무응답을 기다리지 않고 총괄에게 바로
    # 답장(reply)과 인수인계 정리를 요청한다. 중복 금지·왕복 상한은 그대로.
    handoff_to = []
    if "[막힘보고]" in q:
        handoff_to = [w for w in ("pickle_2", "muse") if w not in subs and w != source]
    wake_to = list(subs) + handoff_to
    q_out, kg_brief = _inject_kg_brief(q, ticket=ticket)
    payload = {"id": qid, "topic": t, "kind": "wake", "from": source, "summary": q_out,
               "ticket": ticket, "ts": now, "to": wake_to, "ask": True,
               "handoff_request": bool(handoff_to), "handoff_to": handoff_to,
               "thread_id": thread_id}
    if kg_brief:
        payload["kg_brief"] = kg_brief
    _jsonl(LOG_ALL, payload, LOG_MAX)
    _jsonl("team:topic:" + t, payload, TOPIC_MAX)
    redis("PUBLISH", "team:topic:" + t, json.dumps(payload, ensure_ascii=False))
    now_ts = str(time.time())
    for w in wake_to:
        redis("HSET", "q:team:ack_wait", "%s|%s" % (w, qid), now_ts)  # 261225-87탄: publish 보다 먼저
        redis("PUBLISH", "q:team:wake:" + w, json.dumps(payload, ensure_ascii=False))
        _jsonl("team:inbox:" + w, payload, 100)
    redis("HSET", "team:ask:" + qid,
          "id", qid, "topic", t, "from", source, "ticket", ticket or "",
          "summary", q, "ts", now, "hops", str(hops + 1), "status", "open",
          "thread_id", thread_id)
    redis("LPUSH", "team:ask:open", qid)
    redis("LTRIM", "team:ask:open", "0", "199")
    redis("SET", dedupe_key, qid, "EX", str(ASK_DEDUPE_SEC))
    if ticket:
        redis("HINCRBY", "team:ask:hops", ticket, "1")
    _conversation_log("ask", qid, t, ticket, source, q)
    _ticket_append(ticket, qid, "ask", source, q)
    return {"ok": True, "id": qid, "topic": t, "from": source, "ticket": ticket,
            "hops": hops + 1, "max_hops": int(max_hops), "subscribers": subs,
            "woken": wake_to, "handoff_to": handoff_to, "thread_id": thread_id}


def reply(qid, text, source=""):
    """질문 qid 에 답장하고 질문자에게 wake 를 보낸다."""
    if _blocked(source):
        return {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
    d = _hgetall_dict("team:ask:" + qid)
    if not d:
        return {"ok": False, "detail": "없는 질문 id: %s" % qid}
    asker = d.get("from") or ""
    t = d.get("topic") or ""
    ticket = d.get("ticket") or ""
    thread_id = d.get("thread_id") or ""
    txt = re.sub(r"\s+", " ", text or "").strip()
    if not txt:
        return {"ok": False, "detail": "빈 답장"}
    now = time.strftime("%F %T")
    rpayload = {"id": qid, "topic": t, "kind": "wake", "from": source, "to": [asker] if asker else [],
                "summary": txt, "ticket": ticket, "ts": now, "reply_to": qid, "reply": True,
                "thread_id": thread_id}
    _jsonl(LOG_ALL, rpayload, LOG_MAX)
    _jsonl("team:topic:" + t, rpayload, TOPIC_MAX) if t else None
    redis("LPUSH", "team:reply:" + qid, json.dumps(rpayload, ensure_ascii=False))
    redis("LTRIM", "team:reply:" + qid, "0", "49")
    redis("HSET", "team:ask:" + qid, "status", "answered", "answered_at", now,
          "answered_by", source or "", "answer", txt[:500])
    # 261224 AI협업 점검: 답변된 질문은 열린 목록에서 즉시 뺀다(200칸 상한을 답변분이 차지하던 문제)
    redis("LREM", "team:ask:open", "0", qid)
    woken = []
    if asker:
        redis("HSET", "q:team:ack_wait", "%s|%s" % (asker, qid), str(time.time()))  # 261225-87탄: publish 보다 먼저
        redis("PUBLISH", "q:team:wake:" + asker, json.dumps(rpayload, ensure_ascii=False))
        _jsonl("team:inbox:" + asker, rpayload, 100)
        woken.append(asker)
    _conversation_log("reply", qid, t, ticket, source, txt)
    _ticket_append(ticket, qid, "reply", source, txt)
    return {"ok": True, "id": qid, "to": asker or None, "woken": woken, "ticket": ticket,
            "thread_id": thread_id}


def asks(limit=20):
    """열린 질문 목록(최근)."""
    out = []
    raw = redis("LRANGE", "team:ask:open", "0", str(limit - 1))
    for qid in (raw.splitlines() if raw else []):
        d = _hgetall_dict("team:ask:" + qid)
        if d:
            out.append(d)
    return out


def _opt(args, name, default=""):
    if name in args:
        i = args.index(name)
        v = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
        return v
    return default


def main():
    argv = sys.argv[1:]
    cmd = argv[0] if argv else "topics"
    args = argv[1:]
    if cmd == "--pin":
        src = _opt(args, "--from", "") or "미상"
        scope = _opt(args, "--scope", "all") or "all"
        if not args:
            print("쓰기: --pin \"내용\" [--from 이름] [--scope all|이름]")
            return 2
        item = add_pin(author=src, text=" ".join(args), scope=scope)
        r = {"ok": True, "pin": item}
        print(json.dumps(r, ensure_ascii=False))
        return 0
    if cmd == "send":
        if "--pin" in args:
            args = [a for a in args if a != "--pin"]
            src = _opt(args, "--from", "") or "미상"
            scope = _opt(args, "--scope", "all") or "all"
            if not args:
                print("쓰기: send --pin \"내용\" [--from 이름] [--scope all|이름]")
                return 2
            item = add_pin(author=src, text=" ".join(args), scope=scope)
            print(json.dumps({"ok": True, "pin": item}, ensure_ascii=False))
            return 0
        src = _opt(args, "--from", "") or "미상"
        kind = _opt(args, "--kind", "info")
        ticket = _opt(args, "--ticket", "")
        if len(args) < 2:
            print("쓰기: send <#토픽> \"내용\" [--from 이름] [--kind info|wake]")
            return 2
        r = send(args[0], " ".join(args[1:]), source=src, kind=kind, ticket=ticket)
    elif cmd == "publish":
        src = _opt(args, "--from", "muse")
        r = publish(args[0], " ".join(args[1:]), source=src) if len(args) >= 2 else \
            {"ok": False, "detail": "publish <to> \"내용\""}
    elif cmd in ("inbox", "in"):
        who = args[0] if args else ""
        for line in inbox(who):
            print(line)
        return 0
    elif cmd in ("log", "show"):
        topic = args[0] if args and args[0].startswith("#") else ""
        for line in log(topic):
            print(line)
        return 0
    elif cmd == "topics":
        for t, ws in topics().items():
            print(t, "->", ", ".join(ws))
        return 0
    elif cmd == "ask":
        src = _opt(args, "--from", "") or "미상"
        ticket = _opt(args, "--ticket", "")
        max_hops = _opt(args, "--max-hops", "") or ASK_MAX_HOPS
        if len(args) < 2:
            print("쓰기: ask <#토픽> \"질문\" [--from 이름] [--ticket 번호] [--max-hops 2]")
            return 2
        r = ask(args[0], " ".join(args[1:]), source=src, ticket=ticket, max_hops=int(max_hops))
    elif cmd == "reply":
        src = _opt(args, "--from", "") or "미상"
        if len(args) < 2:
            print("쓰기: reply <질문id> \"답장\" [--from 이름]")
            return 2
        r = reply(args[0], " ".join(args[1:]), source=src)
    elif cmd == "asks":
        for d in asks():
            print(json.dumps(d, ensure_ascii=False))
        return 0
    elif cmd == "ack":
        who = args[0] if args else ""
        rest = args[1:]
        if rest and rest[0].startswith("tb_"):
            r = ack(who, " ".join(rest[1:]) or "받았어요", notice_id=rest[0])
        else:
            r = ack(who, " ".join(rest) or "받았어요")
    elif cmd == "notices":
        lim = _opt(args, "--limit", "10")
        for n in notices(limit=int(lim) if lim.isdigit() else 10):
            print(json.dumps(n, ensure_ascii=False))
        return 0
    elif cmd == "pins":
        if PIN_FILE.exists():
            print(PIN_FILE.read_text(encoding="utf-8"))
        else:
            print(json.dumps({"last_seq": 0, "pins": []}, ensure_ascii=False))
        return 0
    elif cmd == "ack-pin":
        if len(args) < 2 or not args[1].isdigit():
            print("쓰기: ack-pin <워커이름> <seq>")
            return 2
        ws_path = Path(HOME) / ".hermes" / "worker_status" / f"{args[0]}.json"
        ack_pin(ws_path, int(args[1]))
        r = {"ok": True, "worker": args[0], "last_ack_pin": int(args[1])}
    elif cmd in ("ack-status", "ack_status"):
        r = ack_status(args[0] if args else "")
    elif cmd in ("auto-ack-stale", "auto_ack_stale"):
        _auto = auto_ack_stale_human()
        r = {"ok": True, "auto_acked_human_stale": _auto, "auto_ack_count": len(_auto)}
    elif cmd in ("retry-dlq", "retry_dlq"):
        r = process_retry_dlq()
    elif cmd in ("dlq-status", "dlq_status"):
        r = dlq_status()
    elif cmd in ("auto-ack", "auto_ack"):
        if len(args) < 2:
            print("쓰기: auto-ack <워커이름> <메시지id>")
            return 2
        r = auto_ack(args[0], args[1])
    elif cmd in ("escalate-stale", "escalate_stale"):
        _expired = expire_stale_asks()
        _recalled = recall_stale_asks()
        _ids = escalate_stale_asks()
        _acks = escalate_stale_acks()
        _auto = auto_ack_stale_human()
        _dlq = process_retry_dlq()
        r = {"ok": True, "expired_count": len(_expired), "expired": _expired[:20],
             "recalled": _recalled, "recalled_count": len(_recalled),
             "escalated": _ids, "count": len(_ids), "escalated_acks": _acks, "ack_count": len(_acks),
             "auto_acked_human_stale": _auto, "auto_ack_count": len(_auto),
             "retry_dlq": {"retried": _dlq.get("retried_count", 0), "dead": _dlq.get("dead_count", 0),
                           "disabled": _dlq.get("disabled", False)}}
    else:
        print(__doc__)
        return 0
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())


def emit_sleep_event(ev_type, agent, **kw):
    """#35 휴먼처리 4단계 양방향 프로토콜 (AGENT_SLEEP/HANDOFF_ACK/AGENT_WAKE/WAKE_ACK, SLEEP_PROTO_V1=0 시 OFF)."""
    import json as _j, os as _o, time as _t
    from pathlib import Path as _P
    if _o.getenv("SLEEP_PROTO_V1", "1") == "0":
        return None
    allowed = ("AGENT_SLEEP", "HANDOFF_ACK", "AGENT_WAKE", "WAKE_ACK")
    if ev_type not in allowed:
        raise ValueError(f"invalid ev_type: {ev_type}")
    rec = {"ts": int(_t.time()), "ts_kst": _t.strftime("%Y-%m-%d %H:%M:%S KST"), "type": ev_type, "agent": agent, **kw}
    bus = _P("~/.hermes/state/sleep_timeline.jsonl").expanduser()
    bus.parent.mkdir(parents=True, exist_ok=True)
    with open(bus, "a", encoding="utf-8") as f:
        f.write(_j.dumps(rec, ensure_ascii=False) + "\n")
    return rec
