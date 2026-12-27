#!/usr/bin/env python3
"""사내 연락망 (team_bus) — 토픽 구독형 · info/wake 분리 · 퇴역 이름 차단.

2026-12-18 지우님 정정(#38168) 반영 (티켓 261218-47).

쓰는 법
  python3 team_bus.py send <#토픽> "내용" [--from 이름] [--kind info|wake|limit_hit|heartbeat|progress] [--ticket 261218-47]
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
    """최근 공지 확인 현황: [{notice_id, topic, ts, summary, acked, total, pending, acks}]261227-273 TEAM_BUS_SLIM_V1 (기본 ON · 롤백: TEAM_BUS_SLIM_V1=0):
  2,444줄(110KB) 단일 파일의 보조/유틸을 zr_modules/ 5파트로 분리하고 기존 이름은 전부 그대로 재수출
  (기존 CLI·import 100% 호환 · 동작 변경 0 · 옛 슬림화 5도우미·load_gate fail-closed 포함 원문 그대로).
    team_bus_part_store.py   자동 ack·지연 재시도 DLQ·고정 공지(pin) 저장 보조
    team_bus_part_redis.py   Redis RESP/파이프·토픽/구독자·부스터 배달(load_gate fail-closed 포함)
    team_bus_part_signal.py  TB_SIGNAL_HOOK(한도 잠금·심박) + 발송 멱등(TB_SEND_IDEM)
    team_bus_part_ask.py     ask/reply 대화·만료/재배정·하이브 2단 필터
    team_bus_part_hub.py     ntfy/n8n 허브 푸시
  이 진입점은 공지·KG 브리핑·send/publish/inbox/log/ack·CLI(main) 만 맡는다.
  롤백: TEAM_BUS_SLIM_V1=0 → ~/.hermes/backups/pickle_3/261227_next4_comm/team_bus_legacy_261227-273.py
        스냅샷을 그대로 불러 이 모듈 namespace 를 통째로 되돌린다.
"""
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

# ---------- 261227-273 TEAM_BUS_SLIM_V1: 보조/유틸을 zr_modules/team_bus_part_*.py 로 분리(이름 그대로 재수출) ----------
#   롤백: TEAM_BUS_SLIM_V1=0 → 이 파일 끝에서 분할 전 원본 스냅샷으로 namespace 를 통째로 되돌린다(1초 원복).
from zr_modules import (  # noqa: E402
    team_bus_part_store, team_bus_part_redis, team_bus_part_signal,
    team_bus_part_ask, team_bus_part_hub,
)

_PART_MODULES = (
    team_bus_part_store, team_bus_part_redis, team_bus_part_signal,
    team_bus_part_ask, team_bus_part_hub,
)


def _tb_join_namespaces():
    """진입점(team_bus) ↔ 파트 모듈의 전역 이름을 합집합으로 맞춘다(queue_board 분할과 같은 방식).

    - 파트가 정의한 이름(밑줄 포함)을 이 진입점으로 가져온다(이미 있는 진입점 이름이 우선).
    - 진입점의 전체 이름을 각 파트 전역에 주입한다 → 파트 함수가 다른 파트/진입점의
      함수·상수를 그대로 호출할 수 있다(런타임 이름 조회는 각 모듈 __dict__).
    """
    for _m in _PART_MODULES:
        for _k, _v in list(vars(_m).items()):
            if _k.startswith("__") and _k.endswith("__"):
                continue
            globals().setdefault(_k, _v)
    _all = {_k: _v for _k, _v in globals().items()
            if not (_k.startswith("__") and _k.endswith("__"))}
    for _m in _PART_MODULES:
        _md = vars(_m)
        for _k, _v in _all.items():
            if _k not in _md:
                _md[_k] = _v
    return _all


# ---------- 261227 LASTSHOT-2: 6경계 3값(task_id·lease_gen) 페이로드 자동 기록 (롤백 BOUNDARY_TRACE3_V1=0) ----------
def _tb_boundary3_on():
    return os.environ.get("BOUNDARY_TRACE3_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _tb_boundary3(ticket="", task_id="", lease_gen=""):
    """선택 인자/환경변수(HERMES_TICKET_ID·HERMES_LEASE_EPOCH)가 있을 때만 task_id·lease_gen 을 싣는다(하위호환 100%)."""
    out = {}
    if not _tb_boundary3_on():
        return out
    tid = str(task_id or ticket or os.environ.get("HERMES_TICKET_ID", "") or "").strip()
    if tid:
        out["task_id"] = tid[:80]
    lg = str(lease_gen or os.environ.get("HERMES_LEASE_EPOCH", "") or os.environ.get("HERMES_LEASE_GEN", "") or "").strip()
    if lg:
        out["lease_gen"] = int(lg) if lg.isdigit() else lg[:20]
    return out


def send(topic, summary, source="", kind="info", ticket="", idem_key="", task_id="", lease_gen=""):
    """토픽으로 한 통. info 는 적재만, wake 는 구독자 깨움.

    261227-11 TB_SEND_IDEM_V1(기본 ON): 저장 먼저 → 깨우기 나중 순서를 지키고,
    같은 전송을 다시 보내면(재전송) 저장·깨우기를 한 번만 한다. 0 이면 종전 그대로.
    """
    subs, t = subscribers(topic)
    if t not in topics():
        return {"ok": False, "detail": "모르는 토픽 %s (topics 로 목록 확인)" % topic}
    if _blocked(source):
        return {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
    _idem_on = _tb_send_idem_on()
    _signal_kind = kind  # 261227 TB_SIGNAL_HOOK_V1: 원래 kind(heartbeat/limit_hit 등) 보존
    booster_res = None
    if not _idem_on:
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
    payload.update(_tb_boundary3(ticket=ticket, task_id=task_id, lease_gen=lease_gen))   # 261227 LASTSHOT-2
    _ik = ""
    if _idem_on:
        _ik = "team:send:idem:" + _tb_send_idem_fingerprint(t, source, summary, ticket, idem_key)
        try:
            _prev_raw = redis("GET", _ik) or ""
        except Exception:
            _prev_raw = ""
        _prev = None
        if _prev_raw:
            try:
                _prev = json.loads(_prev_raw)
            except Exception:
                _prev = None
        if isinstance(_prev, dict) and _prev.get("done") is True:
            # 이미 끝난 같은 전송 — 다시 저장·깨우지 않고 그 결과를 돌려준다(처리 1회).
            _dup = dict(_prev.get("result") or {})
            _dup["duplicate"] = True
            _dup["idempotent"] = True
            return _dup
        if isinstance(_prev, dict) and _prev.get("pending") is True:
            # 앞선 시도가 저장 뒤 깨우기 전에 끊김 — 같은 메시지로 남은 깨우기만 마저 한다.
            _pp = _prev.get("payload") if isinstance(_prev.get("payload"), dict) else None
            if _pp is not None:
                payload = _pp
                msg_id = str(payload.get("id") or msg_id)
                _psubs = payload.get("to") if isinstance(payload.get("to"), list) else subs
                if not _tb_send_logged(msg_id):
                    _tb_send_persist(payload, t, kind)
                notice_id, woken = _tb_send_wake(payload, t, kind, _psubs, source, summary, ticket)
                _out = {"ok": True, "id": msg_id, "notice_id": notice_id, "topic": t,
                        "kind": kind, "subscribers": _psubs, "woken": woken,
                        "duplicate": True, "idempotent": True, "resumed": True}
                try:
                    redis("SET", _ik, json.dumps({"done": True, "id": msg_id, "result": _out},
                                                 ensure_ascii=False), "EX", str(TB_SEND_IDEM_TTL_SEC))
                except Exception:
                    pass
                return _out
            return {"ok": True, "id": _prev.get("id") or msg_id, "duplicate": True,
                    "idempotent": True, "topic": t, "kind": kind, "subscribers": subs, "woken": []}
        # 이번 전송을 먼저 잡는다(동시 재전송이면 하나만 저장·깨운다).
        try:
            _claim = redis("SET", _ik, json.dumps({"pending": True, "id": msg_id, "payload": payload},
                                                  ensure_ascii=False),
                           "NX", "EX", str(TB_SEND_IDEM_TTL_SEC))
        except Exception:
            _claim = "OK"
        if str(_claim or "").strip() != "OK":
            try:
                _pv = json.loads(redis("GET", _ik) or "{}")
            except Exception:
                _pv = {}
            if isinstance(_pv, dict) and _pv.get("done") is True:
                _dup = dict(_pv.get("result") or {})
                _dup["duplicate"] = True
                _dup["idempotent"] = True
                return _dup
            return {"ok": True, "id": (_pv or {}).get("id") or msg_id, "duplicate": True,
                    "idempotent": True, "topic": t, "kind": kind, "subscribers": subs, "woken": []}
    try:
        _tb_send_persist(payload, t, kind)
    except Exception:
        if _ik:
            try:
                redis("DEL", _ik)
            except Exception:
                pass
        raise
    notice_id, woken = _tb_send_wake(payload, t, kind, subs, source, summary, ticket)
    if _idem_on:
        try:
            booster_res = _booster_deliver(summary, source, topic=t)
        except Exception:
            booster_res = None
    _out = {"ok": True, "id": msg_id, "notice_id": notice_id, "topic": t, "kind": kind, "subscribers": subs, "woken": woken}
    if booster_res:
        _out["booster"] = booster_res
    try:
        _hub = team_bus_hub_push(payload, reason="send_" + kind)   # 261226-142: ntfy + n8n
        if _hub.get("ok"):
            _out["hub"] = _hub
    except Exception:
        pass
    try:
        _sig = _tb_signal_hook(source, _signal_kind, summary, ticket=ticket, allow_pattern=True)
        if _sig:
            _out["signal_hook"] = _sig
    except Exception:
        pass
    if _ik:
        try:
            redis("SET", _ik, json.dumps({"done": True, "id": msg_id, "result": _out},
                                         ensure_ascii=False), "EX", str(TB_SEND_IDEM_TTL_SEC))
        except Exception:
            pass
    return _out


def publish(to, summary, source="muse", kind="", task_id="", lease_gen=""):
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
    payload.update(_tb_boundary3(task_id=task_id, lease_gen=lease_gen))   # 261227 LASTSHOT-2
    now_ts = str(time.time())
    _pj = json.dumps(payload, ensure_ascii=False)
    if _pipe_v1_enabled():
        # 261226 PIPE_V1: LOG_ALL 적재 + 대상 인박스 + ack_wait 등록을 소켓 1연결로 묶는다 (5→1)
        _cmds = [("LPUSH", LOG_ALL, _pj), ("LTRIM", LOG_ALL, "0", str(LOG_MAX - 1))]
        for t in targets:
            _cmds += [("LPUSH", "team:inbox:" + t, _pj), ("LTRIM", "team:inbox:" + t, "0", "99")]
            if t not in ("any", "all"):
                _cmds.append(("HSET", "q:team:ack_wait", f"{t}|{msg_id}", now_ts))
        redis_pipe(*_cmds)
    else:
        _jsonl(LOG_ALL, payload, LOG_MAX)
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
    try:
        _sig = _tb_signal_hook(source, kind, summary, allow_pattern=False)
        if _sig:
            _pout["signal_hook"] = _sig
    except Exception:
        pass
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



def _opt(args, name, default=""):
    if name in args:
        i = args.index(name)
        v = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
        return v
    return default


def _norm_sender_args(args):
    """261226-P1-WORKERS-REGISTRY-SSOT: --from 별칭·표시명을 정본 일꾼 ID로 번역(workers_registry.json).
    실패해도 원래 값을 그대로 둔다 — 세달이 로그를 막지 않는다. 롤백: WORKERS_REGISTRY_V1=0."""
    try:
        if os.environ.get("WORKERS_REGISTRY_V1", "1") == "0" or "--from" not in args:
            return args
        i = list(args).index("--from")
        if i + 1 >= len(args):
            return args
        sd = str(Path.home() / ".hermes" / "scripts")
        if sd not in sys.path:
            sys.path.insert(0, sd)
        from zr_modules.workers_registry import resolve_worker_id as _rwi
        new = _rwi(args[i + 1])
        if new and new != args[i + 1]:
            out = list(args)
            out[i + 1] = new
            return out
    except Exception:
        pass
    return args


def main():
    argv = sys.argv[1:]
    cmd = argv[0] if argv else "topics"
    args = _norm_sender_args(argv[1:])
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
        idem_key = _opt(args, "--idem-key", "")
        _b3_task = _opt(args, "--task-id", "")
        _b3_gen = _opt(args, "--lease-gen", "")
        if len(args) < 2:
            print("쓰기: send <#토픽> \"내용\" [--from 이름] [--kind info|wake] [--idem-key 키]")
            return 2
        r = send(args[0], " ".join(args[1:]), source=src, kind=kind, ticket=ticket, idem_key=idem_key,
                 task_id=_b3_task, lease_gen=_b3_gen)
    elif cmd == "publish":
        src = _opt(args, "--from", "muse")
        kind = _opt(args, "--kind", "")
        _b3_task = _opt(args, "--task-id", "")
        _b3_gen = _opt(args, "--lease-gen", "")
        r = publish(args[0], " ".join(args[1:]), source=src, kind=kind,
                    task_id=_b3_task, lease_gen=_b3_gen) if len(args) >= 2 else \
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
        _clean = cleanup_open_asks()   # 261226-141: 방치된 open 질문 0토큰 분류·정리
        _reassign = reassign_unanswered_asks()   # 261226-224: 단일 책임자 무응답 타임아웃 재배정
        _recalled = recall_stale_asks()
        _ids = escalate_stale_asks()
        _acks = escalate_stale_acks()
        _auto = auto_ack_stale_human()
        _dlq = process_retry_dlq()
        r = {"ok": True, "expired_count": len(_expired), "expired": _expired[:20],
             "ask_cleanup": _clean, "reassign": _reassign,
             "recalled": _recalled, "recalled_count": len(_recalled),
             "escalated": _ids, "count": len(_ids), "escalated_acks": _acks, "ack_count": len(_acks),
             "auto_acked_human_stale": _auto, "auto_ack_count": len(_auto),
             "retry_dlq": {"retried": _dlq.get("retried_count", 0), "dead": _dlq.get("dead_count", 0),
                           "disabled": _dlq.get("disabled", False)}}
        if _tb_ask_expire_honest_on():
            r["expired_unanswered_count"] = (len(_expired)
                                              + len((_clean or {}).get("expired_unanswered") or []))
    elif cmd in ("reassign-asks", "reassign_asks"):
        _tsec = int(args[0]) if args and args[0].isdigit() else ASK_REASSIGN_TIMEOUT_SEC
        r = reassign_unanswered_asks(timeout_sec=_tsec)
    elif cmd == "ask-cleanup":
        r = cleanup_open_asks()
        r["ok"] = True
    elif cmd == "hive-classify":
        _txt = " ".join(args)
        _st, _cat, _gd = hive_classify(_txt)
        r = {"ok": True, "stage": _st, "category": _cat, "guide": _gd}
    elif cmd == "hub-test":
        _msg = " ".join(args) or "[team_bus] hub 연결 점검"
        r = team_bus_hub_push({"id": "hubtest_%d" % int(time.time()), "topic": "#총괄",
                               "kind": "wake", "from": "team_bus", "summary": _msg,
                               "ticket": ""}, reason="hub_test")
        r["ok"] = bool(r.get("ntfy") == 200 and r.get("n8n") == 200)
    else:
        print(__doc__)
        return 0
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r.get("ok") else 1


# ---------- 261227-273 TEAM_BUS_SLIM_V1: namespace 합집합 완성 + 롤백 스위치 ----------
_TB_NAMESPACE = _tb_join_namespaces()
_TB_SLIM_ENV = "TEAM_BUS_SLIM_V1"
_TB_LEGACY_SNAPSHOT = os.path.join(
    HOME, ".hermes", "backups", "pickle_3", "261227_next4_comm",
    "team_bus_legacy_261227-273.py")


def _tb_slim_on():
    """TEAM_BUS_SLIM_V1=0 이면 분할 전 원본 스냅샷으로 1초 원복(기본 ON)."""
    return os.environ.get(_TB_SLIM_ENV, "1").strip() != "0"


_TB_LEGACY_MAIN = None
if not _tb_slim_on():
    try:
        import importlib.util as _ilu_tb
        if os.path.isfile(_TB_LEGACY_SNAPSHOT):
            _spec_tb = _ilu_tb.spec_from_file_location(
                "team_bus_legacy_261227_273", _TB_LEGACY_SNAPSHOT)
            _leg_tb = _ilu_tb.module_from_spec(_spec_tb)
            _spec_tb.loader.exec_module(_leg_tb)
            globals().update({_k: _v for _k, _v in vars(_leg_tb).items()
                              if not (_k.startswith("__") and _k.endswith("__"))})
            _TB_LEGACY_MAIN = getattr(_leg_tb, "main", None)
            print("[team_bus] TEAM_BUS_SLIM_V1=0 → 분할 전 원본 스냅샷 사용", file=sys.stderr)
        else:
            print("[team_bus] TEAM_BUS_SLIM_V1=0 이지만 스냅샷 없음 — 슬림 경로 유지: %s"
                  % _TB_LEGACY_SNAPSHOT, file=sys.stderr)
    except Exception as _exc_tb:
        print("[team_bus] TEAM_BUS_SLIM_V1=0 스냅샷 로드 실패 — 슬림 경로 유지: %s"
              % _exc_tb, file=sys.stderr)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit((_TB_LEGACY_MAIN or main)())
