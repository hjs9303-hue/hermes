#!/usr/bin/env python3
"""사내 연락망 (team_bus) — 토픽 구독형 · info/wake 분리 · 퇴역 이름 차단.

2026-12-18 지우님 정정(#38168) 반영 (티켓 261218-47).

쓰는 법
  python3 team_bus.py send <#토픽> "내용" [--from 이름] [--kind info|wake|limit_hit|heartbeat|progress] [--ticket 261218-47]
  python3 team_bus.py inbox <이름> [--limit 20]
  python3 team_bus.py topics
  python3 team_bus.py log [#토픽] [--limit 20]
  python3 team_bus.py ask <#토픽> "질문" [--from 이름] [--ticket 번호]   # 질문+구독자 wake
  python3 team_bus.py reply <질문id> "답장" [--from 이름] [--verdict PASS|FAIL|HOLD|UNKNOWN] [--request-id id]  # 답장+질문자 wake (261228 COMM-RECIPE10-WIRE ①01~02)
  python3 team_bus.py asks                                                # 열린 질문 목록
  python3 team_bus.py rtt <질문id> [--limit-ms 1000]                      # 4단 영수증 RTT 검증(COMM_RTT_RECEIPT_V1)
  python3 team_bus.py ack <이름> "내용"            # 옛 방식(전체 수신확인)
  python3 team_bus.py ack <이름> <notice_id> "1줄 의견"  # 공지별 수신확인
  python3 team_bus.py notices [--limit 10]        # 최근 공지 확인 현황
  python3 team_bus.py publish <to> "내용" [--from 이름]   # 옛 직접 주소(호환)
  python3 team_bus.py send <#토픽> "내용" --kind wake [--force-all] [--dry-run] [--reply-of ID] [--no-wake-on-ack]  # 261229 연락코어 실시간(영향필터·ACK영수증)

규칙
- 발신자는 토픽(#코어 · #앱QA · #큐정돈 · #보안 · #총괄 · #긴급비상)만 단다.
  팀별 구독자는 ~/.hermes/registry/team_topics.json 한 곳에서 정한다.
- info(기본): 0원 적재. 로그·대시보드에만 남기고 아무도 깨우지 않는다.
- wake: 구독자에게만 q:team:wake:<이름> 채널로 신호를 보낸다(wake_subscriber 가 받는다).
- 퇴역 이름(muse_3 · 조율팀 · gemini_2~5 · teams.json retired)은 보내기·받기 모두 막는다.
"""
import os
import sys

# ══════════════ 261228 COMM_RTT_RECEIPT_V1: 1초 양방향 통신 4단 영수증 (request→receive→reply→ack) ══════════════
# V1.1 comm.py(1초 양방향 통신 가이드)의 순수 검증기 verify_rtt 를 그대로 흡수하고, 기존 ask→inbox→reply→inbox 흐름의
#   네 지점에서 origin/peer 각각 같은 머신 monotonic_ns + boot_id(clock_id) 로 4단 영수증을 남긴다.
#   · 새 버스·폴링·DB 없음: 기존 Redis 리스트 team:rtt:<qid> · 기존 payload 에 작은 rtt 문맥 필드만.
#   · ask()=request / 받는 쪽 inbox 읽기=receive / reply()=reply / 원 요청자 inbox 읽기=ack.
#   · 검증: `team_bus.py rtt <질문id> [--limit-ms 1000]` → verify_rtt 결과(JSON). 자동 재발송·강제 깨우기 없음.
# 롤백: COMM_RTT_RECEIPT_V1=0 → 기록·검증·payload rtt 필드 전부 OFF(종전 동작 그대로, 1초 원복).
_COMM_RTT_ENV = "COMM_RTT_RECEIPT_V1"
_COMM_RTT_PHASES = ("request", "receive", "reply", "ack")
_COMM_RTT_CLOCK = [None]


def _comm_rtt_on():
    return os.environ.get(_COMM_RTT_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _comm_rtt_int(v, default):
    try:
        n = int(str(v).strip())
        return n if n > 0 else default
    except Exception:
        return default


def _comm_rtt_ttl():
    return _comm_rtt_int(os.environ.get("COMM_RTT_TTL_SEC", "21600"), 21600)


def _comm_rtt_clock_id():
    """이 머신 부팅 세대 id — 재부팅(시계 세대 변경)이면 값이 달라져 CLOCK_EPOCH_CHANGED 로 잡힌다."""
    if _COMM_RTT_CLOCK[0] is None:
        cid = ""
        try:
            with open("/proc/sys/kernel/random/boot_id", encoding="utf-8") as _crt_fh:
                cid = _crt_fh.read().strip()
        except Exception:
            cid = ""
        _COMM_RTT_CLOCK[0] = ("boot-" + cid[:13]) if cid else ("pid-%d" % os.getpid())
    return _COMM_RTT_CLOCK[0]


def _comm_rtt_word(s):
    return isinstance(s, str) and bool(s.strip())


def _comm_rtt_sha_ok(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def verify_rtt(rows, expected, limit_ms=1000):
    """V1.1 comm.py verify_rtt 순수 판정기(로직 동일). 임의 입력의 인증이 아니라 영수증 일관성·origin 단조시계 RTT 검증."""
    def result(status, reason, **kw):
        return dict(status=status, reason=reason, **kw)
    keys = ("request_id", "nonce", "revision", "attempt", "request_sha")
    if type(limit_ms) is not int or limit_ms <= 0 or not isinstance(expected, dict) or not isinstance(rows, (list, tuple)):
        return result("FAIL", "INPUT_INVALID")
    if (any(not _comm_rtt_word(expected.get(k)) for k in keys + ("origin", "peer") if k != "attempt") or
            type(expected.get("attempt")) is not int or expected["attempt"] < 0 or
            not _comm_rtt_sha_ok(expected.get("request_sha")) or expected["origin"] == expected["peer"]):
        return result("FAIL", "CONTEXT_INVALID")
    stages = {}
    for x in rows:
        if not isinstance(x, dict) or x.get("phase") not in _COMM_RTT_PHASES:
            return result("FAIL", "BAD_EVENT")
        if any(type(x.get(k)) is not type(expected[k]) or x.get(k) != expected[k] for k in keys):
            return result("FAIL", "CORRELATION_MISMATCH")
        phase = x["phase"]
        if phase in stages and stages[phase] != x:
            return result("FAIL", "CONFLICTING_DUPLICATE")
        stages[phase] = x
    missing = [p for p in _COMM_RTT_PHASES if p not in stages]
    if missing:
        return result("HOLD", "MISSING_STAGE", missing=missing)
    r, v, p, a = (stages[k] for k in _COMM_RTT_PHASES)
    es = (r, v, p, a)
    if any(not _comm_rtt_word(x.get("event_id")) for x in es) or len({x["event_id"] for x in es}) != 4:
        return result("FAIL", "EVENT_ID_INVALID")
    if [x.get("actor") for x in es] != [expected["origin"], expected["peer"], expected["peer"], expected["origin"]]:
        return result("FAIL", "ACTOR_MISMATCH")
    if r.get("prev_id") not in (None, "") or any(y.get("prev_id") != x["event_id"] for x, y in zip(es, es[1:])):
        return result("FAIL", "CAUSAL_CHAIN_MISMATCH")
    if not _comm_rtt_sha_ok(p.get("reply_sha")) or a.get("reply_sha") != p["reply_sha"]:
        return result("FAIL", "REPLY_DIGEST_MISMATCH")
    if any(type(x.get("mono_ns")) is not int or x["mono_ns"] < 0 or not _comm_rtt_word(x.get("clock_id")) for x in es):
        return result("FAIL", "CLOCK_INVALID")
    if r["clock_id"] != a["clock_id"] or v["clock_id"] != p["clock_id"]:
        return result("HOLD", "CLOCK_EPOCH_CHANGED")
    elapsed = a["mono_ns"] - r["mono_ns"]
    if elapsed < 0 or p["mono_ns"] < v["mono_ns"]:
        return result("FAIL", "CLOCK_REVERSED")
    return result("PASS" if elapsed <= limit_ms * 1_000_000 else "FAIL",
                  "RTT_OK" if elapsed <= limit_ms * 1_000_000 else "RTT_EXCEEDED",
                  rtt_ms=elapsed / 1_000_000)


def _comm_rtt_key(qid):
    return "team:rtt:" + str(qid)


def _comm_rtt_event(qid, phase, ctx, actor, reply_sha=None):
    """한 단계 영수증 1건. event_id·prev_id 는 qid 로 결정적(체인 고정), 시각은 같은 머신 monotonic_ns."""
    import time as _crt_time
    idx = _COMM_RTT_PHASES.index(phase)
    return {
        "phase": phase,
        "event_id": "%s:%s" % (qid, phase),
        "prev_id": None if idx == 0 else "%s:%s" % (qid, _COMM_RTT_PHASES[idx - 1]),
        "actor": actor or "",
        "clock_id": _comm_rtt_clock_id(),
        "mono_ns": int(_crt_time.monotonic_ns()),
        "reply_sha": reply_sha,
        "request_id": str(ctx.get("request_id") or qid),
        "nonce": ctx.get("nonce") or "",
        "revision": ctx.get("revision") or "v1",
        "attempt": int(ctx.get("attempt") or 0),
        "request_sha": ctx.get("request_sha") or "",
        "origin": ctx.get("origin") or "",
        "peer": ctx.get("peer") or "",
    }


def _comm_rtt_ctx(obj):
    """payload 에 실린 rtt 문맥(7키)만 꺼낸다. rtt 표시가 없으면 None."""
    if not isinstance(obj, dict) or obj.get("rtt") is not True:
        return None
    return {k: obj.get(k) for k in ("request_id", "nonce", "revision", "attempt", "request_sha", "origin", "peer")}


def _comm_rtt_hash_fields(ctx):
    """ask 해시(team:ask:<qid>)에 남길 rtt 문맥 필드(redis HSET 가변 인자). 문맥 없으면 빈 목록."""
    if not ctx:
        return []
    return ["rtt_nonce", str(ctx.get("nonce") or ""), "rtt_revision", str(ctx.get("revision") or "v1"),
            "rtt_attempt", str(ctx.get("attempt") or 0), "rtt_request_sha", str(ctx.get("request_sha") or ""),
            "rtt_origin", str(ctx.get("origin") or ""), "rtt_peer", str(ctx.get("peer") or "")]


def _comm_rtt_scan(who, lines):
    """인박스에서 읽은 줄들 중 ask(받는 쪽)→receive, reply(원 요청자)→ack 영수증 이벤트를 만든다.
    저장 전에 phase 별 SET NX 로 1회만 남긴다(같은 줄을 다시 읽어도 첫 영수증 유지). 실패는 본 흐름을 막지 않는다."""
    if not _comm_rtt_on() or not lines:
        return []
    import json as _crt_json
    w = (who or "").strip().lstrip("@")
    out = []
    seen = set()
    for line in lines:
        if ('"ask"' not in line) and ('"reply_to"' not in line):
            continue
        try:
            obj = _crt_json.loads(line)
        except Exception:
            continue
        ctx = _comm_rtt_ctx(obj)
        if ctx is None:
            continue
        if obj.get("ask") is True:
            qid = obj.get("id")
            phase = "receive"
            peer = ctx.get("peer") or ""
            if peer and peer != w:
                continue   # 지정 응답자가 아닌 다른 구독자의 열람은 receive 영수증이 아니다
            ev = _comm_rtt_event(qid, phase, ctx, w)
        elif obj.get("reply") is True and obj.get("reply_to"):
            qid = obj.get("reply_to")
            phase = "ack"
            origin = ctx.get("origin") or ""
            if origin and origin != w:
                continue   # 원 요청자만 ack(실제 reply 열람·기록)
            ev = _comm_rtt_event(qid, phase, ctx, w, reply_sha=(obj.get("reply_sha") or obj.get("body_sha256")))
        else:
            continue
        if not qid or (qid, phase) in seen:
            continue
        seen.add((qid, phase))
        out.append((qid, phase, ev))
    return out


def _comm_rtt_record_redis(qid, phase, ctx, actor, reply_sha=None):
    """ask/reply 쪽에서 한 단계 영수증을 기록한다(phase 별 1회, 실패해도 본 흐름 계속). RTT OFF 면 아무것도 안 한다."""
    if not _comm_rtt_on() or not qid or phase not in _COMM_RTT_PHASES:
        return False
    try:
        ttl = str(_comm_rtt_ttl())
        if redis("SET", _comm_rtt_key(qid) + ":seen:" + phase, "1", "NX", "EX", ttl) != "OK":
            return False
        ev = _comm_rtt_event(qid, phase, ctx or {}, actor, reply_sha=reply_sha)
        redis("LPUSH", _comm_rtt_key(qid), json.dumps(ev, ensure_ascii=False))
        redis("LTRIM", _comm_rtt_key(qid), "0", "23")
        redis("EXPIRE", _comm_rtt_key(qid), ttl)
        return True
    except Exception:
        return False


def comm_rtt_verify(qid, limit_ms=None):
    """저장된 4단 영수증을 verify_rtt 로 검증한다. 한도 기본 1000ms(COMM_RTT_LIMIT_MS)."""
    if not _comm_rtt_on():
        return {"ok": False, "disabled": True, "reason": "COMM_RTT_RECEIPT_V1=0", "request_id": str(qid)}
    lm = _comm_rtt_int(limit_ms if limit_ms is not None else os.environ.get("COMM_RTT_LIMIT_MS", "1000"), 1000)
    raw = redis("LRANGE", _comm_rtt_key(qid), "0", "-1")
    rows = []
    for line in (raw.splitlines() if raw else []):
        try:
            x = json.loads(line)
        except Exception:
            continue
        if isinstance(x, dict):
            rows.append(x)
    if not rows:
        return {"ok": False, "status": "HOLD", "reason": "NO_RECEIPT", "request_id": str(qid), "limit_ms": lm}
    req = next((x for x in rows if x.get("phase") == "request"), None)
    if req is None:
        return {"ok": False, "status": "HOLD", "reason": "MISSING_STAGE", "missing": ["request"],
                "request_id": str(qid), "limit_ms": lm}
    expected = {k: req.get(k) for k in ("request_id", "nonce", "revision", "attempt", "request_sha", "origin", "peer")}
    if not expected.get("peer"):
        # 다중 대상이라 peer 미정(빈 값)이던 요청은 실제 응답자(reply actor)를 peer로 확정해 검증(원본 저장값은 그대로).
        rep = next((x for x in rows if x.get("phase") == "reply"), None)
        if rep and _comm_rtt_word(rep.get("actor")):
            expected["peer"] = rep["actor"]
            rows = [dict(x, peer=expected["peer"]) if not x.get("peer") else x for x in rows]
    res = verify_rtt(rows, expected, lm)
    out = dict(res)
    out["ok"] = (res.get("status") == "PASS")
    out["request_id"] = str(qid)
    out["limit_ms"] = lm
    out["stages"] = sorted({x.get("phase") for x in rows if isinstance(x.get("phase"), str)})
    return out
# ══════════════ /261228 COMM_RTT_RECEIPT_V1 ══════════════

# ══════════════ 261228-CPU-SHARE: inbox CLI 패스트패스 (한 번 계산·공유 코어) ══════════════
# 문제(06:40 실측): `python3 team_bus.py inbox <who>` 한 번이 파이썬 기동 + zr_modules 5파트·zr_core 임포트
#   + NAS 마운트 확인(CIFS stat, 부하 시 1~3초)까지 해서 호출당 user 0.31s+sys 0.07s CPU, 벽시계 3.0s.
#   live_comm 이 3분마다 8명분을 subprocess 8번으로 부르면 24초·3.0 CPU초가 그냥 사라진다.
# 해법: inbox 는 Redis LRANGE 한 줄이면 끝난다 — 무거운 임포트·NAS 확인 **전에** 소켓 RESP 로 바로 읽고 끝낸다.
#   변화가 없으면 LRANGE 0..19 결과를 그대로(상시 3~6ms) 즉시 반환. 무거운 전체 JSONL 스캔 없음(정본은 이미 Redis).
# 롤백: TEAM_BUS_FAST_INBOX_V1=0 → 이 블록을 건너뛰고 종전 경로 100% 그대로(1초 원복).
_TB_FAST_INBOX_ENV = "TEAM_BUS_FAST_INBOX_V1"
_TB_FAST_RETIRED_EXTRA = {"조율팀", "gemini_2", "gemini_3", "gemini_4", "gemini_5"}


def _tb_fast_home():
    h = os.path.expanduser("~")
    if not os.path.isdir(os.path.join(h, ".hermes", "registry")):
        h = os.environ.get("HERMES_BASE_HOME", "/home/fred9303")
    return h


def _tb_fast_resp_encode(cmd):
    out = [b"*%d\r\n" % len(cmd)]
    for a in cmd:
        b = a if isinstance(a, bytes) else str(a).encode("utf-8")
        out.append(b"$%d\r\n%s\r\n" % (len(b), b))
    return b"".join(out)


def _tb_fast_resp_read(f):
    """RESP2 응답 1개 → redis-cli --raw stdout.strip() 과 같은 문자열(zr_modules.team_bus_part_redis 와 동일 규칙)."""
    line = f.readline()
    if not line:
        raise OSError("redis eof")
    t, body = line[:1], line[1:-2]
    if t in (b"+", b"-"):
        return body.decode("utf-8", "replace")
    if t == b":":
        return body.decode("ascii", "replace")
    if t == b"$":
        n = int(body)
        if n < 0:
            return ""
        data = f.read(n + 2)
        if len(data) < n + 2:
            raise OSError("redis short read")
        return data[:n].decode("utf-8", "replace")
    if t == b"*":
        n = int(body)
        if n < 0:
            return ""
        return "\n".join(_tb_fast_resp_read(f) for _ in range(n))
    raise OSError("redis bad reply")


def _tb_fast_pipe(cmds, timeout=5.0):
    """RESP2 소켓 1연결로 명령 목록을 파이프라인 실행(_resp_call 과 같은 응답 규칙)."""
    import socket
    host = os.environ.get("TEAM_BUS_REDIS_HOST", "127.0.0.1")
    port = int(os.environ.get("TEAM_BUS_REDIS_PORT", "6379"))
    payload = b"".join(_tb_fast_resp_encode(c) for c in cmds)
    s = socket.create_connection((host, port), timeout=timeout)
    try:
        s.settimeout(timeout)
        s.sendall(payload)
        f = s.makefile("rb")
        try:
            out = []
            for _ in cmds:
                try:
                    out.append(_tb_fast_resp_read(f).strip())
                except Exception:
                    break
            return out
        finally:
            f.close()
    finally:
        try:
            s.close()
        except OSError:
            pass


def _tb_fast_retired():
    """teams.json retired + 상수 퇴역명 — _retired() 와 같은 값(무거운 임포트 없이)."""
    import json
    try:
        with open(os.path.join(_tb_fast_home(), ".hermes", "registry", "teams.json"), encoding="utf-8") as f:
            d = json.load(f)
        return set(d.get("retired", [])) | _TB_FAST_RETIRED_EXTRA
    except Exception:
        return set(_TB_FAST_RETIRED_EXTRA)


def _tb_fast_blocked(name):
    n = (name or "").strip().lstrip("@")
    return bool(n) and n in _tb_fast_retired()


def _tb_fast_inbox_cli(argv):
    """`team_bus.py inbox|in <who> [--limit N]` 패스트패스. 처리했으면 exit code(int), 아니면 None(종전 경로)."""
    import json
    import time
    if os.environ.get(_TB_FAST_INBOX_ENV, "1").strip() == "0":
        return None
    if not argv or argv[0] not in ("inbox", "in"):
        return None
    rest = list(argv[1:])
    if "--from" in rest:  # --from 이 있으면 종전 _norm_sender_args 경로에 맡긴다
        return None
    limit = 20
    if "--limit" in rest:
        i = rest.index("--limit")
        try:
            limit = max(1, int(rest[i + 1]))
        except Exception:
            limit = 20
        del rest[i:i + 2]
    who = rest[0] if rest else ""
    try:
        raw = (_tb_fast_pipe([("LRANGE", "team:inbox:" + who, "0", str(limit - 1))]) or [""])[0]
    except Exception:
        return None  # Redis 소켓 실패 → 종전 경로(redis-cli 폴백 포함)
    lines = raw.splitlines() if raw else []
    if lines and not _tb_fast_blocked(who):
        # _mark_redis_ack(who, note="inbox_read") 와 같은 동작 — 소켓 1연결 파이프라인.
        w = (who or "").strip().lstrip("@")
        if w:
            now_ts = str(time.time())
            try:
                keys_raw = (_tb_fast_pipe([("HKEYS", "q:team:ack_wait")]) or [""])[0]
                hits = [k for k in (keys_raw.splitlines() if keys_raw else []) if k.startswith(w + "|")]
                moved = 0
                if hits:
                    cmds = []
                    for k in hits:
                        cmds += [("HDEL", "q:team:ack_wait", k), ("HSET", "q:team:acked", k, now_ts)]
                    outs = _tb_fast_pipe(cmds)
                    moved = sum(1 for i in range(len(hits)) if (outs[2 * i] if 2 * i < len(outs) else "") == "1")
                tail = []
                if moved:
                    tail.append(("HINCRBY", "q:team:ack_stats", "by_team_bus", str(moved)))
                tail.append(("HSET", "team:ack:last", w, json.dumps(
                    {"at": time.strftime("%F %T"), "note": "inbox_read", "moved": moved}, ensure_ascii=False)))
                _tb_fast_pipe(tail)
            except Exception:
                pass
        # 261228 COMM_RTT_RECEIPT_V1: ask 줄을 읽은 수신자=receive, reply 줄을 읽은 원 요청자=ack 영수증(phase 별 1회).
        try:
            _rtt_evs = _comm_rtt_scan(who, lines)
            if _rtt_evs:
                _rtt_ttl = str(_comm_rtt_ttl())
                _rtt_sets = _tb_fast_pipe(
                    [("SET", _comm_rtt_key(_q) + ":seen:" + _ph, "1", "NX", "EX", _rtt_ttl)
                     for _q, _ph, _ev in _rtt_evs])
                _rtt_cmds = []
                for _i, (_q, _ph, _ev) in enumerate(_rtt_evs):
                    if (_rtt_sets[_i] if _i < len(_rtt_sets) else "") != "OK":
                        continue
                    _rtt_cmds += [("LPUSH", _comm_rtt_key(_q), json.dumps(_ev, ensure_ascii=False)),
                                  ("LTRIM", _comm_rtt_key(_q), "0", "23"),
                                  ("EXPIRE", _comm_rtt_key(_q), _rtt_ttl)]
                if _rtt_cmds:
                    _tb_fast_pipe(_rtt_cmds)
        except Exception:
            pass
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__" and sys.argv[1:2] and sys.argv[1] in ("inbox", "in"):
    _tb_fast_rc = _tb_fast_inbox_cli(sys.argv[1:])
    if _tb_fast_rc is not None:
        raise SystemExit(_tb_fast_rc)
# ══════════════════ /261228-CPU-SHARE 패스트패스 끝 ══════════════════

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


def _notice_create(msg_id, topic, source, summary, subs, ticket="", selective=False):
    with _file_lock(NOTICES_FILE):  # 261225-87탄: auto_ack 와 동시 쓰기 직렬화
        d = _notices_load()
        if selective and msg_id in d:
            return ""
        d[msg_id] = {"notice_id": msg_id, "topic": topic, "from": source,
                     "summary": summary[:300], "ticket": ticket,
                     "ts": time.strftime("%F %T"),
                     "pending": list(subs), "acks": {}}
        if selective:
            d[msg_id]["delivered"] = []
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
        _row = {"notice_id": n.get("notice_id"), "topic": n.get("topic"),
                "from": n.get("from"), "ts": n.get("ts"),
                "summary": n.get("summary"), "ticket": n.get("ticket", ""),
                "acked": len(acks), "auto_acked": auto_acks,
                "total": len(n.get("pending", [])),
                "pending": pending, "acks": acks}
        if "delivered" in n and _info_mode():
            _row["reach"] = _info_reach(n)
        _e5a = None
        try:
            _e5a = extra5_comm_notice_view(n)
        except Exception:
            _e5a = None
        if _e5a:
            _row["extra5_archive"] = _e5a
        out.append(_row)
    return out


# ───────────── 261228 EXTRA5_COMM_RECEIPT_V1: 통신·브리지 영수증 판정(extra5_contracts) 얇은 훅 ─────────────
# 기본 ON(261228 슬롯2 승격). 미설정=ON, EXTRA5_COMM_RECEIPT_V1=0/off/no/false/빈값 이면 1초 롤백(관측 키 없음).
#   · message_identity        : send() 가 실제로 만든 요청(msg_id·actor·target·generation·kind·body)의 다이제스트(관측).
#   · receipt_decision        : 기존 멱등 원장(team:send:idem:*) 조회결과 → 다음 행동 판정(관측, 실행 아님).
#   · archive_notice_candidate: notices()/ack() 공지가 보관 후보(terminal·pending 0·열린 참조 0·retention 경과)인지 관측.
# 관측 전용: 기존 send/notices/ack 의 저장·wake·반환 의미는 그대로이고 결과 dict 에 extra5_comm / extra5_archive 만 곁들인다.
# 계약 모듈 없음·예외 시 조용히 생략(기존 동작). 계약 자체 롤백: EXTRA5_CONTRACTS_V1=0.
_EXTRA5_COMM_ENV = "EXTRA5_COMM_RECEIPT_V1"
_EXTRA5_COMM_RETENTION_DEFAULT_SEC = 7 * 24 * 3600
_EXTRA5_COMM_MOD = [False]


def extra5_comm_receipt_enabled():
    """기본 ON(261228 슬롯2 승격) — 미설정=ON / 명시 1·true·on·yes=ON / 0·off·no·false·빈값=1초 롤백."""
    v = os.environ.get(_EXTRA5_COMM_ENV)
    if v is None:
        return True
    return v.strip().lower() in ("1", "true", "on", "yes")


def _extra5_comm_mod():
    """zr_modules/extra5_contracts 지연 import(1회 캐시). 없거나 오류면 None."""
    if _EXTRA5_COMM_MOD[0] is False:
        _m = None
        try:
            from zr_modules import extra5_contracts as _m0
            _m = _m0
        except Exception:
            try:
                import extra5_contracts as _m1
                _m = _m1
            except Exception:
                _m = None
        _EXTRA5_COMM_MOD[0] = _m
    return _EXTRA5_COMM_MOD[0] or None


def extra5_message_identity(request):
    """계약 message_identity 얇은 래퍼. 꺼짐/모듈 없음/예외면 None."""
    if not extra5_comm_receipt_enabled():
        return None
    try:
        _m = _extra5_comm_mod()
        return _m.message_identity(request) if _m is not None else None
    except Exception:
        return None


def extra5_receipt_decision(request, lookup, receipt=None, first_submit=False, enabled=True):
    """계약 receipt_decision 얇은 래퍼. 꺼짐/모듈 없음/예외면 None(판정 없음)."""
    if not extra5_comm_receipt_enabled():
        return None
    try:
        _m = _extra5_comm_mod()
        if _m is None:
            return None
        return _m.receipt_decision(request, lookup, receipt, first_submit, enabled)
    except Exception:
        return None


def extra5_archive_notice_candidate(notice, now, retention, refs_known, open_refs):
    """계약 archive_notice_candidate 얇은 래퍼. 꺼짐/모듈 없음/예외면 None."""
    if not extra5_comm_receipt_enabled():
        return None
    try:
        _m = _extra5_comm_mod()
        if _m is None:
            return None
        return bool(_m.archive_notice_candidate(notice, now, retention, refs_known, open_refs))
    except Exception:
        return None


# ───────────── 261231 L6-SET2: team_bus L6 계약(기본 OFF · TEAM_BUS_L6_CONTRACT_V1=1) ─────────────
# 설계 02: 같은 idem_key·다른 payload_sha → 재발송 보류(충돌), ACK 는 소비 증거 참조만 반환(업무 완료 아님).
# 기본 OFF 라 기존 send/ack 동작·반환은 그대로이고, 켰을 때만 보류 dict · l6_evidence_ref 가 붙는다.
_TB_L6_CONTRACT_ENV = "TEAM_BUS_L6_CONTRACT_V1"


def _tb_l6_contract_on():
    return os.environ.get(_TB_L6_CONTRACT_ENV, "0").strip().lower() in ("1", "true", "on", "yes")


def _tb_l6_payload_sha(topic, source, summary, ticket):
    """같은 idem_key 아래 논리 입력의 정규 지문(키 정렬 JSON·UTF-8·소문자 64자)."""
    canon = json.dumps({"topic": str(topic or ""), "source": str(source or ""),
                        "summary": str(summary or ""), "ticket": str(ticket or "")},
                       ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _tb_l6_idem_conflict(prev, topic, source, summary, ticket, idem_key=""):
    """같은 idem_key 의 기존 기록(prev)와 지금 내용을 대조 — 다르거나 대조 불가면 보류 dict, 같으면 None."""
    try:
        cur = _tb_l6_payload_sha(topic, source, summary, ticket)
        old = str(prev.get("payload_sha") or "")
        if old == cur:
            return None
        return {"ok": False, "hold": True,
                "reason": ("idem_payload_conflict" if old else "idem_payload_unverifiable"),
                "idem_key": str(idem_key or ""), "existing_sha": old[:16], "payload_sha": cur[:16],
                "detail": "같은 idem_key 의 기존 전송과 내용이 다르거나 대조 불가 — 재발송 보류(L6 계약)"}
    except Exception:
        return None


def _tb_l6_ack_evidence(notice, who, notice_id, acked_at=""):
    """design 02: ACK 는 notice_id·원 발신 task_id(ticket)·수신자·세대를 대조한 소비 증거 참조만 돌려준다."""
    if not _tb_l6_contract_on() or not isinstance(notice, dict):
        return None
    pend = list(notice.get("pending") or [])
    w = str(who or "")
    return {"notice_id": str(notice.get("notice_id") or notice_id or ""),
            "task_id": str(notice.get("ticket") or ""),
            "recipient": w,
            "recipient_expected": (w in pend) or (w in (notice.get("acks") or {})),
            "lease_gen": str(notice.get("lease_gen") or ""),
            "origin_ts": str(notice.get("ts") or ""),
            "acked_at": str(acked_at or ""),
            "note": "ACK = 소비 증거 참조만(업무 완료 아님)"}


def _extra5_comm_request_from_payload(payload):
    """team_bus payload → message_identity 요청 dict. 필수 필드가 비면 None."""
    if not isinstance(payload, dict):
        return None
    to = payload.get("to")
    target = payload.get("topic") or ((to[0] if to else "") if isinstance(to, list) else str(to or ""))
    gen = payload.get("lease_gen")
    if gen in (None, ""):
        gen = payload.get("task_id") or "0"
    actor = str(payload.get("from") or "").strip()
    req = {"request_id": str(payload.get("id") or "").strip(),
           "actor": actor,
           "actor_verified": bool(actor) and not _blocked(actor),
           "target": str(target or "").strip(),
           "generation": str(gen).strip(),
           "kind": str(payload.get("kind") or "").strip(),
           "body": str(payload.get("summary") or "")}
    if not all(req[k] for k in ("request_id", "actor", "target", "generation", "kind")) or not req["body"].strip():
        return None
    return req


def _extra5_comm_idem_receipt(digest, request_id, idem_state):
    """기존 멱등 원장 조회 결과 → (lookup, receipt, first_submit). 없는 증거를 만들지 않는다."""
    if idem_state == "done":
        return "FOUND", {"request_id": request_id, "digest": digest, "trusted": True,
                          "state": "TERMINAL", "rc": 0, "verdict_verified": True}, False
    if idem_state == "pending":
        return "FOUND", {"request_id": request_id, "digest": digest, "trusted": True,
                          "state": "PERSISTED"}, False
    if idem_state == "absent":
        return "ABSENT", None, True
    return "UNKNOWN", None, False


def extra5_comm_send_view(payload, idem_state="unknown"):
    """send() 관측용 — message_identity + receipt_decision. 꺼짐/예외면 None."""
    if not extra5_comm_receipt_enabled():
        return None
    try:
        req = _extra5_comm_request_from_payload(payload)
        if req is None:
            return None
        digest = extra5_message_identity(req)
        if not digest:
            return None
        lookup, receipt, first = _extra5_comm_idem_receipt(digest, req["request_id"], idem_state)
        decision = extra5_receipt_decision(req, lookup, receipt, first_submit=first)
        return {"flag": _EXTRA5_COMM_ENV, "enabled": True, "mode": "observe_only",
                "identity": digest, "lookup": lookup, "decision": decision,
                "note": "observational only — send/idem behavior unchanged"}
    except Exception:
        return None


def _extra5_comm_send_attach(out, payload, idem_state):
    """반환 dict 에 관측용 extra5_comm 를 곁들인다 — 훅이 실패해도 기존 반환은 그대로."""
    try:
        _v = extra5_comm_send_view(payload, idem_state)
        if _v:
            out["extra5_comm"] = _v
    except Exception:
        pass
    return out


def _extra5_comm_int_env(name, default):
    try:
        _v = int(str(os.environ.get(name, "")).strip() or default)
        return _v if _v >= 0 else default
    except Exception:
        return default


def _extra5_comm_ts_epoch(ts):
    """공지 ts('%F %T' 로컬시각) → epoch 초. 해석 불가면 None."""
    try:
        return time.mktime(time.strptime(str(ts or "").strip(), "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None


def _extra5_comm_notice_refs(notice):
    """공지의 열린 참조 수 — team:ask:open 의 같은 ticket 열린 질문 수(읽기 전용).

    반환 (refs_known, open_refs). 열린 질문 목록을 끝까지 확인 못 하면 refs_known=False(보관 후보 아님).
    """
    try:
        ticket = str(notice.get("ticket") or "").strip()
        raw = redis("LRANGE", "team:ask:open", "0", "49")
        qids = [q for q in (raw.splitlines() if raw else []) if q.strip()]
        if len(qids) >= 50:
            return False, 0
        if not qids:
            return ("0" == str(redis("EXISTS", "team:ask:open") or "0").strip()), 0
        if not ticket:
            return True, 0
        cnt = 0
        for qid in qids:
            if str(redis("HGET", "team:ask:" + qid, "ticket") or "").strip() == ticket:
                cnt += 1
        return True, cnt
    except Exception:
        return False, 0


def extra5_comm_notice_view(n, now=None, retention=None, refs_known=None, open_refs=None):
    """notices()/ack() 공지 → archive_notice_candidate 관측 판정. 꺼짐/예외면 None."""
    if not extra5_comm_receipt_enabled():
        return None
    try:
        if not isinstance(n, dict):
            return None
        acks = n.get("acks", {}) or {}
        pending = [w for w in (n.get("pending") or []) if w not in acks]
        closed_at = _extra5_comm_ts_epoch(n.get("ts"))
        if refs_known is None or open_refs is None:
            refs_known, open_refs = _extra5_comm_notice_refs(n)
        retention_sec = (_extra5_comm_int_env("EXTRA5_COMM_NOTICE_RETENTION_SEC",
                                              _EXTRA5_COMM_RETENTION_DEFAULT_SEC)
                         if retention is None else retention)
        now_ts = float(time.time() if now is None else now)
        notice = {"terminal_verified": len(pending) == 0, "pending": pending, "closed_at": closed_at}
        cand = extra5_archive_notice_candidate(notice, now_ts, retention_sec,
                                               bool(refs_known), int(open_refs))
        return {"flag": _EXTRA5_COMM_ENV, "enabled": True, "mode": "observe_only",
                "candidate": bool(cand), "pending_count": len(pending),
                "refs_known": bool(refs_known), "open_refs": int(open_refs),
                "retention_sec": int(retention_sec),
                "age_sec": None if closed_at is None else round(now_ts - closed_at, 1),
                "note": "observational only — notices/ack output unchanged"}
    except Exception:
        return None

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


# ---------- 261228 TB_IMPACT_FILTER_LOG_V1: 119·S74 영향 대상 필터 실배선 (로그·메타만 · wake 수신자 무변경) ----------
#   문제: zr_modules/team_bus_unified_v1.py 의 filter_impacted_workers / build_impact_notice(119·S74)는 구현만 있고 호출자 0.
#   해법: send() 가 만든 공지의 후보(토픽 구독자 subs)로 부품을 실제 호출해 '영향 대상 필터 결과'만 메타·로그로 남긴다.
#         · 실제 wake 수신자(subs·woken)는 절대 바꾸지 않는다(차단 금지). applied_to_wake 는 항상 False.
#         · 영향 신호: 요약에 이름이 적힌 후보(subscribers)만 impacted 로 본다(파일→담당자 지도는 아직 없음).
#           changed_files 는 요약·티켓의 파일 이름 토큰을 기록만 한다(향후 file_owners 연결용).
#         · 기록: 반환 _out["impact_filter"] + Redis 리스트 q:team:impact_filter_log(최근 200건·TTL 3일)
#                 + 통계 해시 q:team:impact_filter_stats(probed/notice_ready/no_impact/rollback/skipped_total).
#   롤백: TB_IMPACT_FILTER_LOG_V1=0 → 이 기록 전부 건너뜀(종전 send() 그대로, 1초 원복).
_TB_IFL_ENV = "TB_IMPACT_FILTER_LOG_V1"
_TB_IFL_LOG_KEY = "q:team:impact_filter_log"
_TB_IFL_STAT_KEY = "q:team:impact_filter_stats"
_TB_IFL_LOG_MAX = 200
_TB_IFL_TTL_SEC = 3 * 24 * 3600
_TB_IFL_FILE_RE = None


def _tb_ifl_on():
    """261228 TB_IMPACT_FILTER_LOG_V1 스위치(기본 ON). 0 이면 기록 전부 건너뜀."""
    return os.environ.get(_TB_IFL_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _tb_ifl_changed_files(text):
    """요약·티켓에 적힌 파일 이름 토큰(최대 8개). 기록용 — 파일→담당자 지도 없음."""
    global _TB_IFL_FILE_RE
    if _TB_IFL_FILE_RE is None:
        _TB_IFL_FILE_RE = re.compile(
            r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9_./~-]*[A-Za-z0-9_-]\.(?:py|json|jsonl|md|sh|js|html|css|yaml|yml))"
            r"(?![A-Za-z0-9_])")
    out = []
    for _m in _TB_IFL_FILE_RE.finditer(str(text or "")):
        _f = _m.group(1).strip("~./")
        if _f and _f not in out:
            out.append(_f[:100])
        if len(out) >= 8:
            break
    return out


def _tb_ifl_mentioned(subs, text):
    """후보(subscribers) 중 요약에 이름이 적힌 워커만 impacted 신호로 뽑는다(최대 10명)."""
    txt = str(text or "")
    if not txt:
        return []
    out = []
    for _w in (subs or []):
        _n = str(_w or "").strip()
        if len(_n) < 2 or _n in out:
            continue
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(_n) + r"(?![A-Za-z0-9_])", txt):
            out.append(_n)
        if len(out) >= 10:
            break
    return out


def _tb_impact_filter_log(topic, kind, subs, source, summary, ticket, msg_id, woken):
    """119·S74 부품을 send() 에서 실제 호출 — 결과는 로그·메타로만 남기고 wake 는 건드리지 않는다."""
    if not _tb_ifl_on():
        return None
    try:
        _mod = _tb_unified_mod()
    except Exception:
        _mod = None
    if _mod is None:
        return None
    _cands = [str(w) for w in (subs or []) if str(w or "").strip()]
    _cf = _tb_ifl_changed_files("%s %s" % (summary or "", ticket or ""))
    _hit = _tb_ifl_mentioned(_cands, summary)
    try:
        _res = _mod.build_impact_notice(
            _mod.load_canonical_roster(Path(os.path.join(HOME, ".hermes", "worker_status"))),
            request_id=str(msg_id or ""),
            core_change=str(summary or ""),
            changed_files=_cf or None,
            file_owners=None,
            impacted=_hit or None,
            candidates=_cands,
            sender=str(source or ""),
            now_ts=time.time(),
        )
    except Exception:
        return None
    if not isinstance(_res, dict):
        return None
    _flt = _res.get("filter") if isinstance(_res.get("filter"), dict) else {}
    _rt_sel = _tb_rt_selection(msg_id)
    _meta = {
        "status": str(_res.get("status") or ""),
        "filter_status": str(_flt.get("status") or ""),
        "topic": str(topic or ""),
        "kind": str(kind or ""),
        "candidate_count": int(_flt.get("candidate_count") or len(_cands)),
        "notify_count": int(_flt.get("notify_count") or 0),
        "impacted": [str(x) for x in (_flt.get("impacted") or [])][:10],
        "skipped_count": int(_flt.get("skipped_count") or 0),
        "impact_source": "mention_in_summary" if _hit else "none",
        "changed_files": _cf[:8],
        "applied_to_wake": bool(_rt_sel.get("applied")),
        "wake_mode": str(_rt_sel.get("mode") or ("all" if kind == "wake" else "info")),
        "wake_targets": [str(x) for x in (_rt_sel.get("targets") or [])][:10],
        "wake_prevented_count": (len(_rt_sel.get("skipped") or []) if _rt_sel else 0),
        "actual_wake_count": len(woken or []),
        "at": time.strftime("%F %T"),
    }
    try:
        if _meta["status"] == "ROLLBACK_SAFE_STOP":
            _cnt_name = "rollback"
        elif _meta["notify_count"] > 0:
            _cnt_name = "notice_ready"
        else:
            _cnt_name = "no_impact"
        _pj = json.dumps(dict(_meta, msg_id=str(msg_id or "")), ensure_ascii=False)
        _cmds = [("LPUSH", _TB_IFL_LOG_KEY, _pj),
                 ("LTRIM", _TB_IFL_LOG_KEY, "0", str(_TB_IFL_LOG_MAX - 1)),
                 ("EXPIRE", _TB_IFL_LOG_KEY, str(_TB_IFL_TTL_SEC)),
                 ("HINCRBY", _TB_IFL_STAT_KEY, "probed", "1"),
                 ("HINCRBY", _TB_IFL_STAT_KEY, _cnt_name, "1")]
        if _meta["skipped_count"] > 0:
            _cmds.append(("HINCRBY", _TB_IFL_STAT_KEY, "skipped_total", str(_meta["skipped_count"])))
        if _meta.get("applied_to_wake"):
            _cmds.append(("HINCRBY", _TB_IFL_STAT_KEY, "wake_filtered", "1"))
            if _meta.get("wake_prevented_count"):
                _cmds.append(("HINCRBY", _TB_IFL_STAT_KEY, "wake_prevented_total",
                              str(_meta["wake_prevented_count"])))
        redis_pipe(*_cmds)
    except Exception:
        pass
    return _meta


# ---------- 261229 연락코어 실시간 업그레이드 (TEAM_BUS_IMPACT_WAKE_V1 · TEAM_BUS_REDIS_SIGNAL_V1 · TEAM_BUS_ACK_STATE_V1) ----------
#   · TEAM_BUS_IMPACT_WAKE_V1(기본 1): kind=wake 에서 17명 전원 대신 영향받는 수신자만(최대 2명, 명시 @이름 우선) 깨운다.
#     영향필터 build_impact_notice 가 notify_count 0 이면 정본 기록만(0명 wake). --force-all · kind=emergency · 긴급 키워드/ #긴급비상 은 전원.
#     롤백: TEAM_BUS_IMPACT_WAKE_V1=0 → 이 필터를 건너뛴다(PINPOINT/전원 wake 종전 그대로).
#   · TEAM_BUS_REDIS_SIGNAL_V1(기본 1): 저장 직후 기존 Redis 채널 hermes:bus:rev 로 {id,topic,rev,targets} 1줄 + INCR hermes:bus:seq.
#   · TEAM_BUS_ACK_STATE_V1(기본 1): 발신자 영수증에 ACCEPTED/DELIVERED/ACKED/REJECTED(사유 코드) 4상태 + dedup 시 receipt_id 참조 + reply_of/no_wake_on_ack.
#   부품: zr_modules/team_bus_comms_rt.py (새 데몬·DB·브로커 0)
def _rt_mod():
    try:
        from zr_modules import team_bus_comms_rt as _m
        return _m
    except Exception:
        return None


def _tb_rt_public(sel):
    _m = _rt_mod()
    if _m is None:
        return {}
    try:
        return _m.public_selection(sel)
    except Exception:
        return {}


def _tb_rt_selection(msg_id):
    _m = _rt_mod()
    if _m is None:
        return {}
    try:
        return _m.get_selection(msg_id)
    except Exception:
        return {}


def _tb_rt_rejected(reason_code, detail="", topic="", source="", kind=""):
    _m = _rt_mod()
    if _m is None:
        return {}
    try:
        return _m.rejected_receipt(reason_code, detail, topic, source, kind)
    except Exception:
        return {}


# ---------- 261230 TB_OCCUPY_WAKE_V1: 파일 점유·범위 충돌·잠금 공지 → info 라도 관련 일꾼 1~2명 wake ----------
#   문제: "[점유] pickle_4 → x.py" 같은 파일 점유·충돌·락 공지가 kind=info 라서 DELIVERED(info_record_only, woken=0)
#        로 묻혀, 정작 그 파일을 쥔/만지는 일꾼이 모른 채 같은 파일을 만질 수 있었다.
#   해법: 기존 _tb_rt_select 와 같은 재료(_rt.build_selection·explicit_mentions·impact_wake_max)로
#        "그 파일을 지금 쥔 일꾼(core_lock 예약 + 진행중 티켓 target/file 1회 스캔) + 요약에 이름이 적힌 구독자"
#        만 최대 2명 wake 한다(전원 wake 0 · 메시지 kind/기록은 그대로 info).
#   조건: 요약에 점유/충돌/잠금 낱말 + 실제 파일명(.py 등) 토큰이 함께 있을 때만.
#   롤백(1초): TB_OCCUPY_WAKE_V1=0 → 종전 info 그대로(깨우기 없음).
_TB_OCC_WAKE_ENV = "TB_OCCUPY_WAKE_V1"
_TB_OCC_KW = ("점유", "충돌", "core_lock", "범위 공유", "열린 잠금", "잠금", "재잠금", "락 해제", "겹침", "선점", "동시수정")
_TB_OCC_QUEUE = Path(os.path.join(HOME, ".hermes", "local_queue", "백로그_큐"))
_TB_OCC_STATE = Path(os.path.join(HOME, ".hermes", "state", "core_lock_reservations.json"))


def _tb_occ_wake_on():
    return os.environ.get(_TB_OCC_WAKE_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _tb_occ_files(summary, ticket=""):
    return _tb_ifl_changed_files("%s %s" % (summary or "", ticket or ""))


def _tb_occ_notice(summary, ticket=""):
    s = str(summary or "")
    if not any(k in s for k in _TB_OCC_KW):
        return False
    return bool(_tb_occ_files(s, ticket))


def _tb_occ_holders(files, strict=False):
    """바뀐 파일을 지금 쥐고 있는 일꾼 이름: core_lock 예약 + 진행중 티켓 target/files(가벼운 1회 스캔)."""
    names = {os.path.basename(str(f)).lower() for f in (files or []) if f}
    out = []
    if not names:
        return out
    def matches(path):
        p = str(path).strip()
        return any(p == f or p.endswith("/" + f) for f in files)
    try:
        d = json.loads(_TB_OCC_STATE.read_text(encoding="utf-8"))
        for pth, rec in (d.get("reservations") or {}).items():
            if (matches(pth) if strict else os.path.basename(str(pth)).lower() in names):
                who = str(rec.get("who") or "").strip()
                if who and who not in out:
                    out.append(who)
    except Exception:
        pass
    try:
        base = _TB_OCC_QUEUE / "진행중"
        if base.exists():
            cands = []
            for x in sorted(base.iterdir()):
                if x.is_file() and x.suffix == ".md" and ".bak" not in x.name:
                    cands.append((x.parent.name, x))
                elif x.is_dir() and not x.name.startswith("."):
                    for p in sorted(x.glob("*.md")):
                        if ".bak" not in p.name and not p.name.startswith("."):
                            cands.append((x.name, p))
            for holder, p in (cands if strict else cands[:40]):
                try:
                    low = p.read_text(encoding="utf-8", errors="ignore")[:4000]
                    if strict:
                        head = low.split("\n---", 1)[0]
                        fields = re.findall(r"^(?:target_file|files):[ \t]*(.*)$", head, re.M)
                        if not any(matches(f) for f in _tb_ifl_changed_files(" ".join(fields))):
                            continue
                        if holder == "진행중":
                            actor = re.search(r'^claimed_by:[ \t]*"?([A-Za-z0-9_]+)', head, re.M)
                            holder = actor.group(1) if actor else ""
                    low = low.lower()
                except Exception:
                    continue
                if any(n in low for n in names):
                    who = holder or "?"
                    if who not in out and who != "진행중":
                        out.append(who)
    except Exception:
        pass
    return out


def _tb_occ_plan(subs, source, summary, ticket=""):
    """점유/충돌 공지면 wake 계획(dict), 아니면 None."""
    try:
        if not _tb_occ_wake_on() or not _tb_occ_notice(summary, ticket):
            return None
    except Exception:
        return None
    files = _tb_occ_files(summary, ticket)
    holders = _tb_occ_holders(files)
    mentions = _tb_ifl_mentioned(subs, summary)
    try:
        _rt = _rt_mod()
        if _rt is not None:
            subs_l = [str(w) for w in (subs or []) if str(w or "").strip()]
            exp = _rt.explicit_mentions(subs_l, summary)
            sel = _rt.build_selection(subs=subs_l, impacted=list(holders) + list(mentions),
                                      explicit=exp, sender=source, max_n=_rt.impact_wake_max())
            return {"notice": True, "files": files[:8], "holders": holders[:8], "mentions": mentions[:8],
                    "mode": str(sel.get("mode") or ""),
                    "targets": [str(x) for x in (sel.get("targets") or [])],
                    "notify_count": int(sel.get("notify_count") or 0)}
    except Exception:
        pass
    tg = [w for w in (holders + mentions) if w and w != source]
    return {"notice": True, "files": files[:8], "holders": holders[:8], "mentions": mentions[:8],
            "mode": "fallback", "targets": tg[:2], "notify_count": len(set(tg))}


def _tb_rt_select(payload, t, subs, source, summary, ticket, msg_id):
    """261229 TEAM_BUS_IMPACT_WAKE_V1: wake 대상을 고른다(override=True 면 호출자가 targets 로 교체).

    우선순위: 전원 예외(--force-all/긴급) → ack 재귀 차단(no_wake_on_ack) → 명시 @이름 → 영향필터 mention → 최대 2명.
    영향필터 부품이 꺼져 있으면(ROLLBACK_SAFE_STOP 등) override=False 로 두어 기존 PINPOINT/전원 경로에 맡긴다.
    """
    _rt = _rt_mod()
    if _rt is None:
        return {"override": False, "applied": False, "mode": "module_missing", "targets": [], "skipped": []}
    if not _rt.impact_wake_on():
        return {"override": False, "applied": False, "mode": "flag_off", "targets": [], "skipped": []}
    try:
        subs_l = [str(w) for w in (subs or []) if str(w or "").strip()]
        _max = _rt.impact_wake_max()
        _broadcast = False
        try:
            _broadcast = _rt.is_broadcast_announcement(t, summary, payload)
        except Exception:
            _broadcast = False
        if payload.get("force_all") is True or _broadcast or _rt.is_emergency(t, summary, payload):
            _sel = {"override": True, "applied": False,
                    "mode": ("force_all" if payload.get("force_all") is True
                             else "broadcast_all" if _broadcast else "emergency"),
                    "targets": subs_l, "skipped": [], "explicit": [], "impacted": [],
                    "notify_count": 0, "max": _max}
            _rt.remember_selection(msg_id, _sel)
            return _sel
        if payload.get("no_wake_on_ack") is True:
            _sel = {"override": True, "applied": True, "mode": "no_wake_on_ack", "targets": [],
                    "skipped": subs_l, "explicit": [], "impacted": [], "notify_count": 0, "max": _max}
            _rt.remember_selection(msg_id, _sel)
            return _sel
        _explicit = _rt.explicit_mentions(subs_l, summary)
        _impacted = []
        _filter_ok = False
        _mod = _tb_unified_mod()
        if _mod is not None:
            _cf = _tb_ifl_changed_files("%s %s" % (summary or "", ticket or ""))
            _hit = _tb_ifl_mentioned(subs_l, summary)
            _res = _mod.build_impact_notice(
                _mod.load_canonical_roster(Path(os.path.join(HOME, ".hermes", "worker_status"))),
                request_id=str(msg_id or ""), core_change=str(summary or ""),
                changed_files=_cf or None, file_owners=None, impacted=_hit or None,
                candidates=subs_l, sender=str(source or ""), now_ts=time.time())
            if isinstance(_res, dict):
                _flt = _res.get("filter") if isinstance(_res.get("filter"), dict) else {}
                if str(_flt.get("status") or "") == "IMPACT_FILTERED":
                    _filter_ok = True
                    _impacted = [str(x) for x in (_flt.get("impacted") or [])]
        if not _filter_ok:
            _sel = {"override": False, "applied": False, "mode": "filter_unavailable",
                    "targets": [], "skipped": subs_l, "explicit": _explicit, "impacted": [],
                    "notify_count": 0, "max": _max}
            _rt.remember_selection(msg_id, _sel)
            return _sel
        _sel = _rt.build_selection(subs=subs_l, impacted=_impacted, explicit=_explicit,
                                   sender=source, max_n=_max)
        _rt.remember_selection(msg_id, _sel)
        return _sel
    except Exception as exc:
        return {"override": False, "applied": False, "mode": "error", "error": str(exc)[:80],
                "targets": [], "skipped": []}


# ---------- TEAM_BUS_PINPOINT_V1 (261229-439): #총괄 전원 wake -> 담당자 1명 핀셋 호출 ----------
# #총괄 kind=wake 는 기본으로 담당자 1명만 깨운다(긴급 공지만 전원 유지).
# 롤백: TEAM_BUS_PINPOINT_V1=0 -> 종전처럼 구독자 전원 wake.
_TB_PINPOINT_ENV = "TEAM_BUS_PINPOINT_V1"
_TB_PINPOINT_TOPICS = ("#총괄",)
_TB_PINPOINT_EMERGENCY = ("긴급", "비상", "[긴급]", "[비상]", "\U0001F6A8")


def _tb_pinpoint_on():
    return os.environ.get(_TB_PINPOINT_ENV, "1").strip() != "0"


def _tb_pinpoint_subs(t, subs, source, summary, ticket=""):
    """(#총괄 wake 대상, 모드). 긴급이면 전원, 지명(@이름/담당=이름)이면 그 1명,
    없으면 _pick_ask_owners 로 건강한 담당자 1명. 후보가 없으면 전원(폴백)."""
    subs = list(subs or [])
    if not _tb_pinpoint_on() or t not in _TB_PINPOINT_TOPICS or not subs:
        return subs, "off"
    s = str(summary or "")
    if any(w in s for w in _TB_PINPOINT_EMERGENCY):
        return subs, "emergency"
    named = []
    for m in re.finditer(r"@([A-Za-z0-9_]+)", s):
        if m.group(1) in subs and m.group(1) not in named:
            named.append(m.group(1))
    if not named:
        m = re.search(r"(?:담당|책임|핀셋)\s*[:=]\s*@?([A-Za-z0-9_]+)", s)
        if m and m.group(1) in subs:
            named.append(m.group(1))
    if named:
        return named[:1], "named"
    try:
        owner, _backup = _pick_ask_owners(subs, source=source)
    except Exception:
        owner = ""
    if owner:
        return [owner], "owner"
    return subs, "fallback"


# ---------- 261230 HIVEMIND 폐루프 ①: comms3 req_id 폴백(관측 전용 · 차단 0) ----------
# 문제: ticket 이 빈 값이거나 한글·# 티켓명이면 comms3 계약이 req_id="" 로 받아 invalid_req_id →
#       매 전송 REJECTED(비차단) 기록 → 발신자 영수증 소음(12-30 실측 영수증 2,050건 중 1,286건).
# 해법: 티켓이 계약 형식(영숫자 시작 [A-Za-z0-9._-]{2,127} · '..' 없음)이면 티켓 그대로,
#       아니면 메시지 id 로 'TB-<msg_id>' 를 만들어 넘긴다. 계약 판정 로직·차단 0 은 그대로.
# 롤백(1초): TEAM_BUS_COMMS3_REQID_FIX_V1=0 → 종전대로 ticket or "" 를 넘긴다.
_TB_C3_REQ_ENV = "TEAM_BUS_COMMS3_REQID_FIX_V1"
_TB_C3_REQ_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")


def _tb_c3_reqid_on():
    return os.environ.get(_TB_C3_REQ_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _tb_c3_req_id(ticket, msg_id):
    """comms3 announce_decision 에 넘길 req_id — 티켓이 계약 형식이 아니면 메시지 id 기반."""
    t = str(ticket or "").strip()
    if t and ".." not in t and _TB_C3_REQ_RE.match(t):
        return t
    mid = str(msg_id or "").strip()
    cand = ("TB-" + mid) if mid else ""
    if cand and ".." not in cand and _TB_C3_REQ_RE.match(cand):
        return cand
    return t


# ---------- 261231 SLOT3 TEAM_BUS_AUTO_TRIM_V1: 240자 초과 공지 요약 자동 축약(기본 ON · =0 1초 롤백) ----------
# 문제: comms3 계약(comms_3layer_simplify.MAX_SUMMARY_LEN=240)이 240자 초과 요약을
#       summary_too_long:<n>>240 으로 REJECTED → 발신자 영수증 comms3_rejected·재발송 소음.
# 해법: team_bus.send() 가 240자를 넘는 요약만 앞 235자 + '…'(236자 ≤ 240)로 안전 축약해
#       발신·comms3 판정에 쓰고, 원문은 payload["summary_orig"] 에 그대로 보존(별도 필드)하며
#       _out["auto_trim"]·~/.hermes/logs/team_bus_auto_trim.log 에 원문 길이를 남긴다.
#       240자 이하 요약은 100% 무변경(공백 포함 원문 그대로).
# 롤백(1초): TEAM_BUS_AUTO_TRIM_V1=0 → 종전처럼 원문 그대로 보낸다.
_TB_TRIM_ENV = "TEAM_BUS_AUTO_TRIM_V1"
_TB_TRIM_LIMIT = 240      # comms3 MAX_SUMMARY_LEN 과 같은 값
_TB_TRIM_KEEP = 235       # 앞 235자 + '…' = 236자
_TB_TRIM_LOG = os.path.join(HOME, ".hermes", "logs", "team_bus_auto_trim.log")


def _tb_auto_trim_on():
    """TEAM_BUS_AUTO_TRIM_V1(기본 1 · =0 이면 원문 그대로=롤백)."""
    return os.environ.get(_TB_TRIM_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _tb_trim_summary(summary):
    """240자 초과 공지 요약 → 앞 235자 + '…'(≤240자). 240자 이하·비문자열은 None(축약 안 함=무변경)."""
    if not isinstance(summary, str):
        return None
    norm = " ".join(summary.split())   # comms3 계약 _clean() 과 같은 셈법
    if len(norm) <= _TB_TRIM_LIMIT:
        return None
    return norm[:_TB_TRIM_KEEP].rstrip() + "…"


def _tb_trim_log(orig, trimmed, topic, source, ticket=""):
    """축약 사건 1줄 기록(best-effort · 실패 무시)."""
    try:
        _p = os.path.dirname(_TB_TRIM_LOG)
        if _p:
            os.makedirs(_p, exist_ok=True)
        with open(_TB_TRIM_LOG, "a", encoding="utf-8") as _f:
            _f.write("%s %s\n" % (time.strftime("%F %T"), json.dumps(
                {"topic": str(topic), "from": str(source), "ticket": str(ticket or ""),
                 "orig_len": len(orig), "trim_len": len(trimmed)}, ensure_ascii=False)))
    except Exception:
        pass


def _axis3_bus_note(payload):
    """261230 AXIS3_HIVEMIND: team_bus 발신 1건을 3축 메시지 저장소에 적재((msg_id,req_id) 중복 차단+체인). 롤백 AXIS3_HIVEMIND_V1=0."""
    import importlib
    _d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axis3_core_modules")
    if _d not in sys.path:
        sys.path.insert(0, _d)
    _g = importlib.import_module("axis3_glue")
    return _g.bus_ingest_note(payload)


# ---------- 261230 TB_CAUSAL_HINT_V1: 실패·회수·reclaim wake 공지에 인과축 1줄 경고 (causal -> 연락) ----------
# 문제: 인과축(core_kit.causal_lookup)이 연락코어 발신에 연결돼 있지 않아(261230 감사 team_bus causal=1),
#       실패·회수·reclaim wake 가 "직전 변경·면역기록·자주 원인" 없이 날아간다.
# 해법: 실패·회수·reclaim 낱말이 있는 wake 공지 1건에만 기존 core_kit.causal_lookup 을 best-effort 1회 호출해
#       1줄 경고('⚠️ [인과축] <상태> — <핵심 이유>')를 summary 끝·payload["causal_hint"] 에 덧붙인다.
# 규칙: 일반(info·비실패) 메시지는 손대지 않는다. 조회 실패는 조용히 넘어간다(silent fallback, 원문 그대로).
#       교차감사 요청문("미완/실패 표식 없음") 같은 상투문은 실패 공지로 보지 않는다.
# 롤백(1초): TB_CAUSAL_HINT_V1=0 → 종전 발신 그대로.
_TB_CAUSAL_ENV = "TB_CAUSAL_HINT_V1"
_TB_CAUSAL_KW = ("[막힘보고]", "반납", "회수", "reclaim", "실패", "fail", "FAIL", "error", "ERROR", "차단", "중단", "타임아웃")
_TB_CAUSAL_SKIP = ("이종 교차감사 요청", "미완/실패 표식 없음")


def _tb_causal_hint_on():
    return os.environ.get(_TB_CAUSAL_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _tb_causal_hint_trigger(kind, summary):
    """실패·회수·reclaim 계열 wake 인가. 일반 info·비실패 메시지는 False."""
    if str(kind or "").strip().lower() != "wake":
        return False
    s = str(summary or "")
    if any(x in s for x in _TB_CAUSAL_SKIP):
        return False
    low = s.lower()
    for k in _TB_CAUSAL_KW:
        if k.isascii():
            if k.lower() in low:
                return True
        elif k in s:
            return True
    return False


def _tb_causal_hint_line(summary, ticket=""):
    """기존 core_kit.causal_lookup 1회 호출 → 1줄 경고. 실패 시 ('', None)(silent fallback)."""
    try:
        import importlib
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        _ck = importlib.import_module("zr_modules.core_kit")
        _fn = getattr(_ck, "causal_lookup", None)
        if not callable(_fn):
            return "", None
        res = _fn(query=str(summary or "")[:160], ticket_id=str(ticket or ""), limit=3)
        if not isinstance(res, dict) or not res.get("ok"):
            return "", None
        st = str(res.get("status") or "")
        kr = str(res.get("status_kr") or st)
        rs = [str(x).strip() for x in (res.get("reasons") or []) if str(x).strip()]
        why = rs[0] if rs else ""
        if len(rs) > 1:
            why = (why + " · " + rs[1])[:160]
        line = ("⚠️ [인과축] %s%s" % (kr or st, (" — " + why) if why else ""))[:220]
        return line, res
    except Exception:
        return "", None


def _tb_causal_hint_apply(kind, summary, ticket=""):
    """(1줄 경고, 조회 결과). 스위치 OFF·비대상·조회 실패는 ('', None)."""
    try:
        if not _tb_causal_hint_on() or not _tb_causal_hint_trigger(kind, summary):
            return "", None
        return _tb_causal_hint_line(summary, ticket)
    except Exception:
        return "", None


def _info_mode():
    mode = os.getenv("TEAM_BUS_INFO_WAKE_V1", "observe_only")
    if os.getenv("ENV") == "0" or mode == "0":
        return ""
    return "selective" if mode == "1" else "observe_only"


def _info_targets(payload):
    # 광역 토픽 자체는 근거가 아니다. 파일이 명시되면 주제 구독만으로 넓히지 않는다.
    try:
        rt = _rt_mod()
        if not rt or not rt.impact_wake_on() or payload.get("no_wake_on_ack"):
            return []
        topic = payload["topic"]
        current, _ = subscribers(topic)
        subs = [w for w in payload["to"] if w in current]
        text = payload.get("summary_orig") or payload["summary"]
        files = _tb_occ_files(text, payload["ticket"])
        explicit = rt.explicit_mentions(subs, re.sub(r"(?<=\w)@", " ", text))
        if files and _tb_occ_notice(text, payload["ticket"]) and not _tb_occ_wake_on():
            return []
        hits = _tb_occ_holders(files, strict=True) if files else []
        if not files and not explicit and "@" not in text and topic not in ("#총괄", "#경고"):
            if 0 < len(set(subs)) <= rt.impact_wake_max() and set(subs) < set(topics().get("#총괄", [])):
                hits = subs
        return rt.build_selection(subs, hits, explicit, payload["from"], rt.impact_wake_max())["targets"]
    except Exception:
        return []


def _info_reach(n):
    targets = n.get("pending", [])
    delivered = [w for w in targets if w in n["delivered"]]
    acks = n.get("acks", {})
    received = [w for w in delivered if w in acks]
    applied = [w for w in received if acks[w].get("applied")]
    verified = [w for w in applied if acks[w].get("verified")]
    return dict(recorded=True, selected=targets, delivered=delivered, received=received,
                applied=applied, verified=verified)


def _info_dispatch(payload, targets):
    mid = payload["id"]
    if not targets or not _tb_send_logged(mid):
        return "", []
    nid = _notice_create(mid, payload["topic"], payload["from"], payload["summary"],
                         targets, payload["ticket"], selective=True)
    saved = _notices_load().get(mid, {})
    if not nid or "delivered" not in saved:
        return "", []
    delivered = []
    for w in targets:
        try:
            if redis("HSET", "q:team:ack_wait", w + "|" + mid, str(time.time())) not in ("0", "1"):
                continue
            _wake_push(w, dict(payload, to=targets))
            # 발행 호출만으로 전달 성공을 단정하지 않는다.
            rows = redis("LRANGE", "team:inbox:" + w, "0", "99") or ""
            if any(json.loads(row).get("id") == mid for row in rows.splitlines()):
                delivered.append(w)
        except Exception:
            continue
    with _file_lock(NOTICES_FILE):
        d = _notices_load()
        if mid in d:
            d[mid]["delivered"] = delivered
            _notices_save(d)
    return nid, delivered


def send(topic, summary, source="", kind="info", ticket="", idem_key="", task_id="", lease_gen="",
         force_all=False, reply_of="", no_wake_on_ack=False, dry_run=False):
    """토픽으로 한 통. info 기본 관찰, TEAM_BUS_INFO_WAKE_V1=1 선택 기상, ENV=0 원복.

    261227-11 TB_SEND_IDEM_V1(기본 ON): 저장 먼저 → 깨우기 나중 순서를 지키고,
    같은 전송을 다시 보내면(재전송) 저장·깨우기를 한 번만 한다. 0 이면 종전 그대로.
    """
    subs, t = subscribers(topic)
    if t not in topics():
        _rj = {"ok": False, "detail": "모르는 토픽 %s (topics 로 목록 확인)" % topic}
        _rj.update(_tb_rt_rejected("unknown_topic", "모르는 토픽 %s" % t, t, source, kind))
        return _rj
    if _blocked(source):
        _rj = {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
        _rj.update(_tb_rt_rejected("retired_source", "퇴역 이름 발신 차단: %s" % source, t, source, kind))
        return _rj
    _trim_orig = None   # 261231 SLOT3 TEAM_BUS_AUTO_TRIM_V1: 240자 초과 요약만 축약(원문은 summary_orig 보존)
    if _tb_auto_trim_on():
        try:
            _trimmed = _tb_trim_summary(summary)
            if _trimmed is not None and _trimmed != summary:
                _trim_orig, summary = summary, _trimmed
        except Exception:
            _trim_orig = None
    _idem_on = _tb_send_idem_on()
    _e5_idem_state = "unknown"   # 261228 EXTRA5_COMM_RECEIPT_V1 관측용 — 멱등 원장 조회 상태
    _signal_kind = kind  # 261227 TB_SIGNAL_HOOK_V1: 원래 kind(heartbeat/limit_hit 등) 보존
    booster_res = None
    if not _idem_on:
        try:
            booster_res = _booster_deliver(summary, source, topic=t)
        except Exception:
            booster_res = None
    _rt_emergency = (str(kind or "").strip().lower() == "emergency")
    kind = "wake" if (kind == "wake" or _rt_emergency) else "info"
    now = time.strftime("%F %T")
    msg_id = "tb_%d_%d" % (int(time.time() * 1000), os.getpid())
    summary_out, kg_brief = _inject_kg_brief(summary, ticket=ticket)
    _causal_hint, _causal_res = _tb_causal_hint_apply(kind, summary, ticket)
    if _causal_hint:
        summary_out = str(summary_out or "") + "\n" + _causal_hint
    payload = {"id": msg_id, "topic": t, "kind": kind, "from": source, "summary": summary_out,
               "ticket": ticket, "ts": now, "to": subs}
    if kg_brief:
        payload["kg_brief"] = kg_brief
    if _causal_hint:
        payload["causal_hint"] = _causal_hint
    if _trim_orig is not None:
        payload["summary_orig"] = _trim_orig   # 261231 SLOT3: 축약 전 원문 보존(별도 필드)
        payload["summary_trimmed"] = {"orig_len": len(_trim_orig), "len": len(summary), "limit": _TB_TRIM_LIMIT}
        _tb_trim_log(_trim_orig, summary, t, source, ticket)
    if _rt_emergency:
        payload["emergency"] = True          # 261229 kind=emergency → 전원 wake 예외
    if force_all:
        payload["force_all"] = True          # 261229 --force-all → 영향필터 예외(전원 wake)
    if reply_of:
        payload["reply_of"] = str(reply_of)[:160]   # 261229 ACK 재귀 방지: reply_of 가 있으면
        payload["no_wake_on_ack"] = True            #        그 메시지의 ACK 로는 다시 깨우지 않는다
    elif no_wake_on_ack:
        payload["no_wake_on_ack"] = True
    payload.update(_tb_boundary3(ticket=ticket, task_id=task_id, lease_gen=lease_gen))   # 261227 LASTSHOT-2
    _mode = _info_mode() if _signal_kind == "info" else ""
    _targets = _info_targets(payload) if _mode else []
    _active = _mode == "selective"
    if dry_run:
        # 261229 TEAM_BUS_IMPACT_WAKE_V1 --dry-run: 저장·깨우기·영수증 기록 없이 결정만 보여준다.
        _dsel = None
        if kind == "wake":
            try:
                _dsel = _tb_rt_select(payload, t, subs, source, summary, ticket, msg_id)
            except Exception:
                _dsel = None
        _dwake, _dpp = (list(subs), "off")
        if kind == "wake":
            _dwake, _dpp = _tb_pinpoint_subs(t, subs, source, summary, ticket)
            if isinstance(_dsel, dict) and _dsel.get("override"):
                _dwake = list(_dsel.get("targets") or [])
        _dout_occ = _tb_occ_plan(subs, source, summary, ticket) if kind == "info" and not _active else None
        if _dout_occ:
            _dwake = list(_dout_occ.get("targets") or [])
            _dpp = "occupy_wake"
        _dout = {"ok": True, "dry_run": True, "id": msg_id, "topic": t, "kind": kind,
                 "subscribers": subs, "woken": [], "would_wake": _dwake, "pinpoint": _dpp}
        if _mode:
            _dout["info_mode"], _dout["candidates"] = _mode, _targets
            if _active or not _dout_occ:
                _dout["would_wake"] = _targets if _active else []
        if _causal_hint:
            _dout["causal_hint"] = _causal_hint
        if _dsel is not None:
            _dout["impact_wake"] = _tb_rt_public(_dsel)
        if _dout_occ is not None:
            _dout["occupy_wake"] = _dout_occ
        if payload.get("no_wake_on_ack"):
            _dout["no_wake_on_ack"] = True
        if payload.get("reply_of"):
            _dout["reply_of"] = payload.get("reply_of")
        if _trim_orig is not None:
            _dout["auto_trim"] = {"applied": True, "orig_len": len(_trim_orig), "len": len(summary)}
        return _dout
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
        if _tb_l6_contract_on() and isinstance(_prev, dict) and (_prev.get("done") is True or _prev.get("pending") is True):
            _l6_hold = _tb_l6_idem_conflict(_prev, t, source, summary, ticket, idem_key)
            if _l6_hold is not None:
                return _l6_hold
        if isinstance(_prev, dict) and _prev.get("done") is True:
            # 이미 끝난 같은 전송 — 다시 저장·깨우지 않고 그 결과를 돌려준다(처리 1회).
            _dup = dict(_prev.get("result") or {})
            _dup["duplicate"] = True
            _dup["idempotent"] = True
            _e5p = _prev.get("payload") if isinstance(_prev.get("payload"), dict) else payload
            _dup = _extra5_comm_send_attach(_dup, dict(_e5p, id=_dup.get("id") or _e5p.get("id") or msg_id), "done")
            _rtm_d = _rt_mod()
            if _rtm_d is not None and _rtm_d.ack_state_on():
                try:
                    _rtm_d.attach_receipt_ref(redis, _dup, _dup.get("id") or msg_id)
                except Exception:
                    pass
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
                _pwake_subs, _ = (_tb_pinpoint_subs(t, _psubs, source, summary, ticket)
                                  if kind == "wake" else (list(_psubs), "off"))
                if kind == "wake":
                    try:
                        _prt = _tb_rt_select(payload, t, _psubs, source, summary, ticket, msg_id)
                    except Exception:
                        _prt = None
                    if isinstance(_prt, dict) and _prt.get("override"):
                        _pwake_subs = list(_prt.get("targets") or [])
                if _active and payload.get("kind") == "info":
                    notice_id, woken = _info_dispatch(payload, _info_targets(payload))
                elif kind == "wake" and payload.get("no_wake_on_ack") is True:
                    notice_id, woken = "", []
                else:
                    notice_id, woken = _tb_send_wake(payload, t, kind, _pwake_subs, source, summary, ticket)
                _out = {"ok": True, "id": msg_id, "notice_id": notice_id, "topic": t,
                        "kind": kind, "subscribers": _psubs, "woken": woken,
                        "duplicate": True, "idempotent": True, "resumed": True}
                if _active:
                    saved = _notices_load().get(msg_id, {})
                    if "delivered" in saved:
                        _out.update(notice_id=msg_id, reach=_info_reach(saved))
                try:
                    redis("SET", _ik, json.dumps({"done": True, "id": msg_id, "result": _out},
                                                 ensure_ascii=False), "EX", str(TB_SEND_IDEM_TTL_SEC))
                except Exception:
                    pass
                return _extra5_comm_send_attach(_out, payload, "pending")
            _ret = {"ok": True, "id": _prev.get("id") or msg_id, "duplicate": True,
                    "idempotent": True, "topic": t, "kind": kind, "subscribers": subs, "woken": []}
            return _extra5_comm_send_attach(_ret, payload, "pending")
        # 이번 전송을 먼저 잡는다(동시 재전송이면 하나만 저장·깨운다).
        try:
            _pend_rec = {"pending": True, "id": msg_id, "payload": payload}
            if _tb_l6_contract_on():
                _pend_rec["payload_sha"] = _tb_l6_payload_sha(t, source, summary, ticket)
            _claim = redis("SET", _ik, json.dumps(_pend_rec,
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
                _e5p = _pv.get("payload") if isinstance(_pv.get("payload"), dict) else payload
                _dup = _extra5_comm_send_attach(_dup, dict(_e5p, id=_dup.get("id") or _e5p.get("id") or msg_id), "done")
                _rtm_d = _rt_mod()
                if _rtm_d is not None and _rtm_d.ack_state_on():
                    try:
                        _rtm_d.attach_receipt_ref(redis, _dup, _dup.get("id") or msg_id)
                    except Exception:
                        pass
                return _dup
            _ret = {"ok": True, "id": (_pv or {}).get("id") or msg_id, "duplicate": True,
                    "idempotent": True, "topic": t, "kind": kind, "subscribers": subs, "woken": []}
            return _extra5_comm_send_attach(_ret, payload, "pending")
        _e5_idem_state = "absent"
    try:
        _tb_send_persist(payload, t, kind)
    except Exception:
        if _ik:
            try:
                redis("DEL", _ik)
            except Exception:
                pass
        raise
    _wake_subs, _pp_mode = (_tb_pinpoint_subs(t, subs, source, summary, ticket)
                          if kind == "wake" else (list(subs), "off"))
    _rt_sel = None
    if kind == "wake":
        try:
            _rt_sel = _tb_rt_select(payload, t, subs, source, summary, ticket, msg_id)
        except Exception:
            _rt_sel = None
        if isinstance(_rt_sel, dict) and _rt_sel.get("override"):
            _wake_subs = list(_rt_sel.get("targets") or [])
    # 261230 TB_OCCUPY_WAKE_V1: 파일 점유·충돌·잠금 공지는 info 라도 관련 일꾼 1~2명 wake
    _occ_plan = None
    if kind == "info" and not _active:
        try:
            _occ_plan = _tb_occ_plan(subs, source, summary, ticket)
        except Exception:
            _occ_plan = None
    if _active:
        notice_id, woken = _info_dispatch(payload, _targets)
        _rt_info = _rt_mod()
        if _rt_info:
            _rt_info.remember_selection(msg_id, dict(mode="info_selective", applied=bool(woken),
                                                       targets=woken, skipped=[w for w in subs if w not in woken]))
    elif kind == "wake" and payload.get("no_wake_on_ack") is True:
        notice_id, woken = "", []      # 261229 ACK 에 대한 ACK(재귀 알림) 금지 — 기록만
    elif _occ_plan and _occ_plan.get("targets"):
        notice_id, woken = _tb_send_wake(payload, t, "wake", _occ_plan["targets"], source, summary, ticket)
    else:
        notice_id, woken = _tb_send_wake(payload, t, kind, _wake_subs, source, summary, ticket)
    _rt_sig = None
    _rtm_s = _rt_mod()
    if _rtm_s is not None:
        try:
            _rt_sig = _rtm_s.publish_signal(redis, msg_id, t, kind,
                                            woken if kind == "wake" or _active else subs)   # 261229 Redis 변경 신호
        except Exception:
            _rt_sig = None
    if _idem_on:
        try:
            booster_res = _booster_deliver(summary, source, topic=t)
        except Exception:
            booster_res = None
    # 261230 AXIS3_HIVEMIND_CORE: 발신 1건을 3축 메시지 저장소((msg_id,req_id) 중복차단 + 인과 체인)에 적재
    _ax3n = None
    try:
        _ax3n = _axis3_bus_note({"id": msg_id, "ticket": ticket, "topic": t, "kind": kind,
                                 "from": source, "summary": summary, "ts": payload.get("ts")})
    except Exception:
        _ax3n = None
    _out = {"ok": True, "id": msg_id, "notice_id": notice_id, "topic": t, "kind": kind, "subscribers": subs, "woken": woken, "pinpoint": _pp_mode}
    if _mode:
        _out.update(info_mode=_mode, candidates=_targets, actual_wake_count=len(woken))
        if _active:
            n = _notices_load().get(notice_id, {}) if notice_id else {}
            if "delivered" in n:
                _out["reach"] = _info_reach(n)
            else:
                _out["reach"] = dict(recorded=_tb_send_logged(msg_id), selected=_targets,
                                     delivered=[], received=[], applied=[], verified=[])
    if _trim_orig is not None:
        _out["auto_trim"] = {"applied": True, "orig_len": len(_trim_orig), "len": len(summary), "limit": _TB_TRIM_LIMIT}
    if _causal_hint:
        _out["causal_hint"] = _causal_hint
    if isinstance(_occ_plan, dict) and _occ_plan.get("targets"):
        _out["occupy_wake"] = _occ_plan
    if isinstance(_rt_sel, dict) and _rt_sel and _rt_sel.get("mode") != "flag_off":
        _out["impact_wake"] = _tb_rt_public(_rt_sel)
    if isinstance(_rt_sig, dict) and _rt_sig.get("ok"):
        _out["redis_signal"] = _rt_sig
    if booster_res:
        _out["booster"] = booster_res
    if isinstance(_ax3n, dict) and _ax3n.get("status") not in (None, "bypassed"):
        _out["axis3"] = {"status": _ax3n.get("status"), "dedup": bool(_ax3n.get("dedup"))}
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
    try:
        _ifl = _tb_impact_filter_log(t, kind, subs, source, summary, ticket, msg_id, woken)
        if _ifl:
            _out["impact_filter"] = _ifl
    except Exception:
        pass
    if _ik:
        try:
            _done_rec = {"done": True, "id": msg_id, "result": _out}
            if _tb_l6_contract_on():
                _done_rec["payload_sha"] = _tb_l6_payload_sha(t, source, summary, ticket)
            redis("SET", _ik, json.dumps(_done_rec,
                                         ensure_ascii=False), "EX", str(TB_SEND_IDEM_TTL_SEC))
        except Exception:
            pass
    _e5v = None
    try:
        _e5v = extra5_comm_send_view(payload, _e5_idem_state)
    except Exception:
        _e5v = None
    if _e5v:
        _out["extra5_comm"] = _e5v   # 261228 EXTRA5_COMM_RECEIPT_V1 관측 전용(기본 ON · =0 롤백)
    _c3v = None
    try:   # 261228 COMMS_3LAYER(구조개선-16): 공지 계약 판정 관측 전용(차단 0 · 기존 반환 흐름 변경 0)
        from zr_modules import comms_3layer_contract as _c3
        # 261230 HIVEMIND 폐루프 ①: req_id 폴백(빈/한글 티켓 → invalid_req_id 소음 제거 · =0 롤백)
        _c3_req = _tb_c3_req_id(ticket, msg_id) if _tb_c3_reqid_on() else (ticket or "")
        _c3v = _c3.announce_decision(_c3_req, _signal_kind, source, t, summary)
        if _c3v:
            _out["comms3"] = {"action": _c3v.get("action"), "allowed": bool(_c3v.get("allowed")),
                              "reason": str(_c3v.get("reason") or "")[:160], "req_id": _c3_req[:140]}
    except Exception:
        pass
    # ---------- 261229 TEAM_BUS_ACK_STATE_V1: 발신자 영수증 JSON (ACCEPTED/DELIVERED/ACKED/REJECTED) ----------
    _rtm = _rt_mod()
    if _rtm is not None and _rtm.ack_state_on():
        try:
            _sj = _tb_rt_public(_rt_sel) if isinstance(_rt_sel, dict) else {}
            _delivered_ok = True if kind == "info" and not _mode else bool(woken)
            _dmode = str(_sj.get("mode") or "")
            if not _dmode:
                _dmode = "legacy_all" if kind == "wake" else "info_record_only"
            if _occ_plan and woken:
                _dmode = "occupy_wake"
            _rej_reason, _rej_detail = "", ""
            if isinstance(_c3v, dict) and str(_c3v.get("action") or "") == "REJECTED":
                _rej_reason = "comms3_rejected"
                _rej_detail = str(_c3v.get("reason") or "comms3 REJECTED")[:160]
            _ack_pending = list(woken) if kind == "wake" else (list(subs) if notice_id else [])
            if _occ_plan and woken:
                _ack_pending = list(woken)
            if _active:
                _dmode = "info_selective" if woken else "info_record_only"
                _ack_pending = list(woken)
            elif _mode and not woken:
                _ack_pending = []
            _ack_state = _rtm.make_ack_state(
                accepted=True, delivered_ok=_delivered_ok, delivery_mode=_dmode,
                targets=(woken if (kind == "wake" or _active or (_occ_plan and woken)) else []), ack_pending=_ack_pending,
                ack_required=bool(_ack_pending), rejected_reason=_rej_reason,
                rejected_detail=_rej_detail, reply_of=payload.get("reply_of") or "",
                no_wake_on_ack=bool(payload.get("no_wake_on_ack")))
            _rid = "rcpt_" + str(msg_id)
            _rtm.save_receipt(redis, msg_id, _rid, _ack_state, t, kind, source)
            if _active and notice_id:
                for w in _notices_load().get(notice_id, {}).get("acks", {}):
                    if w in woken:
                        _ack_state = _rtm.ack_receipt(redis, msg_id, w) or _ack_state
            _out["receipt_id"] = _rid
            _out["ack_state"] = _ack_state
        except Exception:
            pass
    if os.getenv("ENV", "1").strip() != "0" and os.getenv("TEAM_BUS_SELECTIVE_ACK_V1", "0").strip() == "1":
        try:
            _out["selective_ack"] = _tb_selective_ack_plan(
                t, kind, subs, source, summary, ticket, woken,
                observe_only=(os.getenv("TEAM_BUS_SELECTIVE_ACK_ENFORCE_V1", "0").strip() != "1"),
            )
        except Exception:
            pass
    return _out


def _tb_selective_ack_plan(topic, kind, subs, source, summary, ticket="", woken=None, *, observe_only=True):
    """270101 TEAM_BUS_SELECTIVE_ACK_V1: 관련 워커 선택 기상 + 6단계 상태(기록→전달→수신→적용→검증)."""
    woken_list = list(woken or [])
    subs_list = [str(s).strip() for s in (subs or []) if str(s).strip()]
    src = str(source or "").strip().lower()
    text = f"{topic or ''} {ticket or ''} {summary or ''}"
    mentioned_files = sorted(set(re.findall(r"\b[A-Za-z0-9_.-]+\.(?:py|sh|json|md|patch)\b", text)))
    low = text.lower()
    relevant = []
    for w in subs_list:
        wl = w.lower()
        if wl == src:
            continue
        if wl in low or (wl.split("_")[0] in low and len(wl.split("_")[0]) >= 3):
            relevant.append(w)
    skipped = [w for w in subs_list if w not in relevant]
    is_info_only = (str(kind or "").lower() == "info" and not woken_list)
    stages = {
        "recorded": True,
        "delivered": bool(woken_list) or (not observe_only and bool(relevant)),
        "received": False,
        "applied": False,
        "verified": False,
        "info_record_only": is_info_only,
    }
    return {
        "v": 1,
        "observe_only": bool(observe_only),
        "mentioned_files": mentioned_files[:10],
        "selected_workers": relevant[:8],
        "skipped_workers": skipped[:20],
        "actual_wake_count": len(woken_list) if observe_only else len(set(woken_list) | set(relevant)),
        "stages": stages,
        "rollback": "TEAM_BUS_SELECTIVE_ACK_V1=0",
    }


# ---------- 261228 TB_PUBLISH_WAKE_V1: publish() 수신자 깨우기(q:team:wake:*) ----------
# 문제(08:15 실측): publish() 는 인박스 적재·ack_wait 등록만 하고 q:team:wake:<대상> 을 발행하지 않아,
#   publish 로만 받는 일꾼은 깨우기 없이 인박스를 보지 못했다(옛 직접 주소 규약의 빈틈).
# 해법: publish() 가 명시적 대상(정본 workers_registry 의 실제 일꾼)에게 가벼운 깨우기 신호를 보낸다.
#   · any/all 등 브로드캐스트 가짜 대상·미등록 이름(운영 추적명)·퇴역 이름·발신자 자신은 깨우지 않는다(인박스 적재는 종전대로).
#   · 피클1(pickle)은 pickle1_wake_gate 가 허용(지우님 결재·진짜 비상)할 때만 깨운다(내부 교통정리 재라우팅 없음).
#   · 디바운스: 대상별 TB_PUBLISH_WAKE_DEBOUNCE_SEC(기본 60초) 1회 + 최근 실제 깨움(q:team:woken)
#     TB_PUBLISH_WAKE_RECENT_SEC(기본 300초) 안이면 생략 → 폭주 방지.
#   · wake 채널 메시지는 깨우기용 사본(kind=wake, topic=publish)만 싣는다 — 인박스 원문 payload 는 종전 그대로.
# 롤백: TB_PUBLISH_WAKE_V1=0 → 종전 publish() 그대로(깨우기 없음, 1초 원복).
_TB_PW_ENV = "TB_PUBLISH_WAKE_V1"
_TB_PW_SKIP = {"any", "all", "전체", "모두", "총괄팀", "실행팀", "지원팀", "설계감리팀", "미정", "unknown",
               "pickle_3_app"}  # pickle_3_app = registry role 'N100 systemd 자동깨우기 제외'


def _tb_pw_on():
    return os.environ.get(_TB_PW_ENV, "1").strip() != "0"


def _tb_pw_int(env_name, default):
    try:
        v = int(str(os.environ.get(env_name, str(default))).strip() or default)
        return max(0, v)
    except Exception:
        return default


def _tb_pw_target_ok(t):
    """깨워도 되는 명시적 대상인가 — 정본 workers_registry 의 실제 일꾼(team_code 보유·pool 제외)만. 자가점검 __test 접두는 허용."""
    tt = str(t or "").strip().lstrip("@")
    if not tt or tt in _TB_PW_SKIP or _blocked(tt):
        return False
    if tt.startswith("__test"):
        return True
    try:
        _wreg_p = os.path.join(HOME, ".hermes", "state", "workers_registry.json")
        if not os.path.exists(_wreg_p):
            _wreg_p = os.path.join(HOME, ".hermes", "registry", "workers_registry.json")
        reg = _load(_wreg_p, {})
        w = ((reg or {}).get("workers") or {}).get(tt) or {}
        if not w or not w.get("team_code") or w.get("entry_type") == "pool" or w.get("dormant"):
            return False
        return True
    except Exception:
        return False


def _tb_pw_pickle1_ok(payload, target):
    """피클1(pickle)은 pickle1_wake_gate 허용(지우님 결재·진짜 비상)일 때만 깨운다."""
    try:
        from pickle1_wake_gate import decide_wake as _p1dw
        rec = dict(payload or {})
        rec.setdefault("source", rec.get("from") or "")
        return bool(_p1dw(rec, target).get("allow"))
    except Exception:
        return False


def _tb_publish_wake(targets, payload, msg_id, source=""):
    """publish() 저장 뒤 명시적 대상에게 q:team:wake:<대상> 깨우기 신호를 보낸다(디바운스 포함)."""
    cd = _tb_pw_int("TB_PUBLISH_WAKE_DEBOUNCE_SEC", 60)
    recent = _tb_pw_int("TB_PUBLISH_WAKE_RECENT_SEC", 300)
    src_n = str(source or "").strip().lstrip("@")
    woken, skipped = [], []
    wake_payload = dict(payload or {})
    wake_payload["kind"] = "wake"
    wake_payload["topic"] = "publish"
    wj = json.dumps(wake_payload, ensure_ascii=False)
    cmds = []
    now_t = time.time()
    for t in targets:
        if not _tb_pw_target_ok(t):
            skipped.append("%s:not_worker" % t)
            continue
        tt = str(t).strip().lstrip("@")
        if src_n and tt == src_n:
            skipped.append("%s:self" % t)
            continue
        if tt.lower() in ("pickle", "pickle_1") and not _tb_pw_pickle1_ok(wake_payload, tt):
            skipped.append("%s:pickle1_gate" % t)
            continue
        if recent > 0:
            try:
                _last = float(redis("HGET", "q:team:woken", tt) or 0)
            except Exception:
                _last = 0.0
            if _last and (now_t - _last) < recent:
                skipped.append("%s:recent" % t)
                continue
        if cd > 0:
            try:
                _got = redis("SET", "q:team:publish_wake_cd:" + tt, str(msg_id), "NX", "EX", str(cd))
            except Exception:
                _got = "OK"
            if str(_got or "").strip() != "OK":
                skipped.append("%s:debounce" % t)
                continue
        cmds.append(("PUBLISH", "q:team:wake:" + tt, wj))
        woken.append(t)
    if woken:
        cmds.append(("HINCRBY", "q:team:publish_wake_stats", "woken", str(len(woken))))
    if skipped:
        cmds.append(("HINCRBY", "q:team:publish_wake_stats", "skipped", str(len(skipped))))
    if cmds:
        try:
            redis_pipe(*cmds)
        except Exception:
            pass
    return woken, skipped


_EVENT_FIELDS = {'llm.request': ['event_id', 'prompt_sha256', 'model', 'origin_worker', 'hop_count', 'ts_utc'], 'llm.response': ['event_id', 'prompt_sha256', 'model', 'tokens_in', 'tokens_out', 'ms', 'ts_utc'], 'llm.rate_limited': ['event_id', 'model', 'retry_after_s', 'origin_worker', 'ts_utc'], 'llm.circuit_open': ['event_id', 'model', 'open_until_ts', 'origin_worker', 'ts_utc'], 'worker.wake': ['event_id', 'worker', 'ticket_id', 'fencing_epoch', 'ts_utc'], 'control.backpressure': ['event_id', 'band', 'load_gate_readonly_cap', 'emergency_bypass', 'ts_utc']}


def _triad_event(event, source, to):
    if not isinstance(event,dict) or event.get("type") not in _EVENT_FIELDS:
        return "UNKNOWN_EVENT"
    if any(event.get(k) in (None,"") for k in _EVENT_FIELDS[event["type"]]):
        return "MISSING_FIELDS"
    hop=event.get("hop_count",0)
    if type(hop) is not int or not 0<=hop<=3:
        return "HOP_LIMIT_EXCEEDED"
    origin=str(event.get("origin_worker") or "").strip().lstrip("@")
    if origin and (origin==str(to).lstrip("@") or (hop and origin==str(source).lstrip("@"))):
        return "ECHO_STORM_SELF_LOOP"
    if event["type"]=="worker.wake":
        from zr_modules.control_plane_v1 import worker_dispatch_state
        if to!=event["worker"] or type(event["fencing_epoch"]) is not int or event["fencing_epoch"]<1:
            return "INVALID_WAKE"
        d=worker_dispatch_state(to)
        if not d["allowed"]:
            return d["reason"]
    return ""


def _triad_append(path, raw):
    import fcntl
    if len(raw)>4096 or not raw.endswith(b"\n") or b"\n" in raw[:-1]:
        raise ValueError("EVENT_FRAME")
    fd=os.open(path,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o640)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if os.write(fd,raw)!=len(raw):
            raise OSError("short event")
    finally:
        os.close(fd)


def publish(to, summary, source="muse", kind="", task_id="", lease_gen="", *, event=None):
    """옛 직접 주소. 팀 이름은 teams.json 으로 풀고, 퇴역 이름은 막는다."""
    if _blocked(source):
        return {"ok": False, "detail": "퇴역 이름 발신 차단: %s" % source}
    typed=event is not None and os.getenv("ENV")!="0"
    if typed:
        reason=_triad_event(event,source,to)
        if reason:
            return {"ok":False,"dropped":True,"reason":reason}
        try:
            raw=(json.dumps(event,ensure_ascii=False,allow_nan=False)+"\n").encode()
            if len(raw)>4096:
                raise ValueError()
        except (ValueError,TypeError):
            return {"ok":False,"reason":"EVENT_FRAME"}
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
    if typed:
        if event.get("origin_worker") in targets:
            return {"ok":False,"reason":"ECHO_STORM_SELF_LOOP"}
        if event["type"]=="worker.wake" and targets!=[to]:
            return {"ok":False,"reason":"INVALID_WAKE"}
        try:
            _triad_append(_SSOT.get("events_file") or "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl",raw)
        except (OSError,ValueError):
            return {"ok":False,"reason":"EVENT_APPEND"}
        payload["event"]=event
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
        if not typed and any(k in str(to).lower() for k in ("gemini", "all", "모두", "전체", "bridge")):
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
    _pw_woken, _pw_skipped = [], []
    if _tb_pw_on():
        try:
            _pw_woken, _pw_skipped = _tb_publish_wake(targets, payload, msg_id, source=source)
        except Exception:
            _pw_woken, _pw_skipped = [], []
    _pout = {"ok": True, "id": msg_id, "to": targets}
    if _pw_woken:
        _pout["woken"] = _pw_woken
    if _pw_skipped:
        _pout["wake_skipped"] = _pw_skipped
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
        # 261228 COMM_RTT_RECEIPT_V1: 느린 경로(inbox() 직접 호출)도 같은 receive/ack 영수증을 남긴다.
        try:
            _rtt_ttl = str(_comm_rtt_ttl())
            for _q, _ph, _ev in _comm_rtt_scan(who, lines):
                if redis("SET", _comm_rtt_key(_q) + ":seen:" + _ph, "1", "NX", "EX", _rtt_ttl) != "OK":
                    continue
                redis("LPUSH", _comm_rtt_key(_q), json.dumps(_ev, ensure_ascii=False))
                redis("LTRIM", _comm_rtt_key(_q), "0", "23")
                redis("EXPIRE", _comm_rtt_key(_q), _rtt_ttl)
        except Exception:
            pass
    return lines


def log(topic="", limit=20):
    key = LOG_ALL if not topic else "team:topic:" + (topic if topic.startswith("#") else "#" + topic)
    out = redis("LRANGE", key, "0", str(limit - 1))
    return out.splitlines() if out else []


def ack(who, note="받았어요", notice_id=""):
    if _blocked(who):
        return {"ok": False, "detail": "퇴역 이름 차단: %s" % who}
    notice = None
    if not notice_id and _info_mode() and note.partition(" ")[0] in ("applied", "verified"):
        return {"ok": False, "detail": "공지 ID 필요"}
    if notice_id:
        with _file_lock(NOTICES_FILE):
            d = _notices_load()
            if notice_id not in d:
                return {"ok": False, "detail": "모르는 공지 %s (notices 로 목록 확인)" % notice_id}
            n = d[notice_id]
            acks = n.setdefault("acks", {})
            entry = {"note": note, "ts": time.strftime("%F %T")}
            if "delivered" in n and _info_mode():
                if who not in n["delivered"]:
                    return {"ok": False, "detail": "대상 아님"}
                prev = acks.get(who, {})
                entry.update({k: prev[k] for k in ("applied", "verified") if k in prev})
                phase, _, proof = note.partition(" ")
                if phase in ("applied", "verified"):
                    if (not prev or not _comm_rtt_sha_ok(proof)
                            or (phase in entry and entry[phase] != proof)
                            or (phase == "verified" and (not entry.get("applied") or proof == entry["applied"]))):
                        return {"ok": False, "detail": "이전 단계 또는 증거 확인 필요"}
                    entry[phase] = proof
            acks[who] = entry
            _notices_save(d)
            if "delivered" in n and _info_mode() and _notices_load().get(notice_id, {}).get("acks", {}).get(who) != entry:
                return {"ok": False, "detail": "수신표 저장 미확인"}
            n = d[notice_id]
        notice = {"notice_id": notice_id, "acked": len(n["acks"]),
                  "total": len(n.get("pending", [])),
                  "pending": [w for w in n.get("pending", []) if w not in n["acks"]]}
        if _tb_l6_contract_on():
            _l6ev = _tb_l6_ack_evidence(n, who, notice_id, acked_at=(n.get("acks") or {}).get(who, {}).get("ts", ""))
            if _l6ev is not None:
                notice["l6_evidence_ref"] = _l6ev
        _e5a = None
        try:
            _e5a = extra5_comm_notice_view(n)
        except Exception:
            _e5a = None
        if _e5a:
            notice["extra5_archive"] = _e5a
    if notice_id and "delivered" in n and _info_mode():
        notice["reach"] = _info_reach(n)
        key = who + "|" + notice_id
        moved = int(redis("HDEL", "q:team:ack_wait", key) == "1")
        if moved:
            redis("HSET", "q:team:acked", key, str(time.time()))
    else:
        moved = _mark_redis_ack(who, note=note)
    if notice_id:
        try:
            _rtm_ack = _rt_mod()
            if _rtm_ack is not None and _rtm_ack.ack_state_on():
                _rtm_ack.ack_receipt(redis, notice_id, who)   # 261229 ACK_STATE: 수신확인 → ACKED
        except Exception:
            pass
    msg = json.dumps({"from": who, "note": note, "ts": time.strftime("%F %T"), "moved": moved},
                     ensure_ascii=False)
    return {"ok": True, "moved": moved, "notice": notice, "subscribers": redis("PUBLISH", "team:ack", msg)}


def ack_status(who=""):
    wait_raw = redis("HKEYS", "q:team:ack_wait")
    wait_keys = [k for k in (wait_raw.splitlines() if wait_raw else []) if not who or k.startswith(who + "|")]
    acked_raw = redis("HLEN", "q:team:acked")
    acked_cnt = acked_raw or "0"
    last_info = redis("HGET", "team:ack:last", who) if who else ""
    view = {}
    if os.getenv("OFA_ENGINE_V1") == "1" and os.getenv("ENV") != "0":
        try:
            import ofa_decision_engine_v1 as ofa
            view["ofa_read_only"] = ofa.decide(ofa.CORE_OPS, ofa.MAP_OUTCOME, "FOUND" if acked_raw and acked_raw.isdigit() else "ERROR", ofa.AXIS_TIME, side_effect=False)
        except Exception as exc:
            view["ofa_read_only"] = {"verdict": "BLOCK_AUTO", "reason_code": "OFA_ERROR",
                                     "error": type(exc).__name__}
    return {**view,"ok": True, "ack_wait": len(wait_keys), "acked_total": int(acked_cnt) if acked_cnt.isdigit() else 0,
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
        _rt_force = "--force-all" in args
        if _rt_force:
            args = [a for a in args if a != "--force-all"]
        _rt_nwack = "--no-wake-on-ack" in args
        if _rt_nwack:
            args = [a for a in args if a != "--no-wake-on-ack"]
        _rt_dry = "--dry-run" in args
        if _rt_dry:
            args = [a for a in args if a != "--dry-run"]
        _rt_reply_of = _opt(args, "--reply-of", "")
        if len(args) < 2:
            print("쓰기: send <#토픽> \"내용\" [--from 이름] [--kind info|wake|emergency] [--idem-key 키] [--force-all] [--reply-of ID] [--no-wake-on-ack] [--dry-run]")
            return 2
        r = send(args[0], " ".join(args[1:]), source=src, kind=kind, ticket=ticket, idem_key=idem_key,
                 task_id=_b3_task, lease_gen=_b3_gen, force_all=_rt_force, reply_of=_rt_reply_of,
                 no_wake_on_ack=_rt_nwack, dry_run=_rt_dry)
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
        _cr10_verdict = _opt(args, "--verdict", "")
        _cr10_req_id = _opt(args, "--request-id", "")
        if len(args) < 2:
            print("쓰기: reply <질문id> \"답장\" [--from 이름] [--verdict PASS|FAIL|HOLD|UNKNOWN]")
            return 2
        r = reply(args[0], " ".join(args[1:]), source=src,
                  verdict=_cr10_verdict, request_id=_cr10_req_id)
    elif cmd == "asks":
        for d in asks():
            print(json.dumps(d, ensure_ascii=False))
        return 0
    elif cmd == "rtt":
        _rtt_lm = _opt(args, "--limit-ms", "")
        r = comm_rtt_verify(args[0], int(_rtt_lm) if _rtt_lm.isdigit() else None) if args else \
            {"ok": False, "detail": "쓰기: rtt <질문id> [--limit-ms 1000]"}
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
        _dead = sweep_dead_target_acks()   # 261228 ACK_DEAD_TARGET_SWEEP_V1: 만료·죽은 수신 대상 유령 ack_wait → q:team:ack_expired
        _dlq = process_retry_dlq()
        r = {"ok": True, "expired_count": len(_expired), "expired": _expired[:20],
             "ask_cleanup": _clean, "reassign": _reassign,
             "recalled": _recalled, "recalled_count": len(_recalled),
             "escalated": _ids, "count": len(_ids), "escalated_acks": _acks, "ack_count": len(_acks),
             "auto_acked_human_stale": _auto, "auto_ack_count": len(_auto),
             "dead_target_swept": _dead[:20], "dead_target_count": len(_dead),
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
