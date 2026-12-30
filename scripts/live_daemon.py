import subprocess
#!/usr/bin/env python3
"""N100 상시 관제 창구 데몬 v2 (0토큰 3종 팩트 + 가짜 working 분리 + 무료 Gemini Flash 1~2초 대화)."""
import json
import os
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
import live_comm as lc  # noqa: E402
import ctx_compress as cc  # noqa: E402

# ══════════════ 261228 LIVE_DAEMON_MODULE_FRESH_V1: 코어 모듈 갱신 감지 → 안전 reload ══════════════
# 문제(08:09 실측): live_daemon 은 상주 프로세스라 _hive_spoke_loop(180초)의
#   `from zr_modules import hive_peer_watchdog` 가 파이썬 모듈 캐시를 재사용해, 파일을 패치해도
#   재시작 전까지 옛 코드를 계속 돌렸다(08:00 패치 → 08:09 tick 에서 옛 규칙으로 배정).
# 해법: 주요 코어 모듈 파일의 (mtime_ns, size) 서명을 주기 점검하고, 내용(sha256)이 바뀌면
#   importlib.reload 로 그 자리에서 교체한다(실패하면 옛 모듈 유지·기록, 파일이 고쳐지면 다음 tick 재시도).
#   live_daemon.py 자체가 바뀌면 reload 할 수 없으므로 graceful self-restart(os.execv, 실패 시 exit→systemd).
# 롤백: LIVE_DAEMON_MODULE_FRESH_V1=0 → 종전처럼 모듈 캐시 그대로(1초 원복).
#   점검 주기: LIVE_DAEMON_MODULE_FRESH_INTERVAL_SEC(기본 60초), spoke 루프(180초)에서도 매 회 점검.
_MF_ENV = "LIVE_DAEMON_MODULE_FRESH_V1"
_MF_WATCH = ("live_comm", "ctx_compress", "zr_modules.hive_peer_watchdog", "free_llm_helper")
_MF_STATE = Path.home() / ".hermes/state/live_daemon_module_fresh.json"
_MF_SELF = os.path.abspath(__file__)
_MF_SEEN = {}
_MF_SELF_SEEN = {}
_MF_LOCK = __import__("threading").Lock()


def _mf_on() -> bool:
    return os.getenv(_MF_ENV, "1").strip() != "0"


def _mf_now() -> str:
    import time as _mft
    return _mft.strftime("%F %T")


def _mf_file_of(name: str) -> str:
    m = sys.modules.get(name)
    f = getattr(m, "__file__", None) if m is not None else None
    if f:
        return os.path.abspath(f)
    try:
        import importlib.util as _ilu
        sp = _ilu.find_spec(name)
        if sp and sp.origin:
            return os.path.abspath(sp.origin)
    except Exception:
        pass
    return ""


def _mf_sig(path: str):
    try:
        st = os.stat(path)
        return [int(st.st_mtime_ns), int(st.st_size)]
    except OSError:
        return None


def _mf_sha(path: str) -> str:
    try:
        import hashlib as _mhl
        with open(path, "rb") as f:
            return _mhl.sha256(f.read()).hexdigest()
    except Exception:
        return ""


def _mf_record(ev: dict) -> None:
    try:
        _MF_STATE.parent.mkdir(parents=True, exist_ok=True)
        d = {}
        if _MF_STATE.is_file():
            try:
                d = json.loads(_MF_STATE.read_text(encoding="utf-8"))
            except Exception:
                d = {}
        d["updated"] = _mf_now()
        d["pid"] = os.getpid()
        evs = d.get("events") if isinstance(d.get("events"), list) else []
        evs.append(ev)
        d["events"] = evs[-20:]
        d["seen"] = {k: {"sig": v.get("sig"), "sha": str(v.get("sha") or "")[:12],
                         "reloads": int(v.get("reloads") or 0), "at": v.get("at")}
                     for k, v in list(_MF_SEEN.items())}
        tmp = str(_MF_STATE) + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, _MF_STATE)
    except Exception:
        pass


def _mf_baseline(name: str, reloaded: bool = False) -> None:
    """모듈이 지금 로드된 시점의 파일 서명을 기준으로 기록한다."""
    if not _mf_on():
        return
    try:
        path = _mf_file_of(name)
        sig = _mf_sig(path) if path else None
        if not sig:
            return
        with _MF_LOCK:
            prev = _MF_SEEN.get(name) or {}
            _MF_SEEN[name] = {"sig": sig, "sha": _mf_sha(path), "at": _mf_now(), "path": path,
                              "reloads": int(prev.get("reloads") or 0) + (1 if reloaded else 0)}
    except Exception:
        pass


def _mf_import(name: str):
    """import 후 최초 1회 로드 시점 서명을 기준으로 기록한다(캐시 히트라도 기준이 없으면 지금 파일 기준)."""
    import importlib as _mil
    m = _mil.import_module(name)
    if name not in _MF_SEEN:
        _mf_baseline(name)
    return m


def _mf_self_baseline() -> None:
    try:
        sig = _mf_sig(_MF_SELF)
        if sig:
            _MF_SELF_SEEN["sig"] = sig
            _MF_SELF_SEEN["sha"] = _mf_sha(_MF_SELF)
    except Exception:
        pass


def _mf_reload_module(name: str, m, path: str):
    """importlib.reload 와 같은 효과(모듈 dict 제자리 재실행) — 단, __pycache__ 의 옛 .pyc 재사용을
    피하려고 소스에서 직접 compile→exec 한다(같은 초·같은 크기로 바뀐 파일도 새 코드로 반영).
    이미 이 모듈 객체를 잡고 있는 참조(다른 모듈의 from-import 포함)도 그대로 새 코드를 본다."""
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    code = compile(src, path, "exec")
    exec(code, m.__dict__)   # noqa: S102 - 신뢰된 ~/.hermes/scripts 코어 모듈의 정본 소스
    return m


def _mf_check() -> dict:
    """주요 코어 모듈 파일 변경 감지 → importlib.reload. live_daemon.py 변경은 restart=True 로 알린다."""
    out = {"checked": 0, "reloaded": [], "restart": False, "skipped": []}
    if not _mf_on():
        return out
    for name in list(_MF_WATCH):
        try:
            m = sys.modules.get(name)
            if m is None:
                continue   # 아직 안 쓴 모듈 — 다음 import 때 새 코드로 자연히 로드
            path = _mf_file_of(name) or ((_MF_SEEN.get(name) or {}).get("path") or "")
            if not path:
                continue
            sig = _mf_sig(path)
            if not sig:
                continue
            out["checked"] += 1
            prev = _MF_SEEN.get(name)
            if prev is None:
                _mf_baseline(name)
                continue
            if prev.get("sig") == sig:
                continue
            sha = _mf_sha(path)
            if sha and sha == prev.get("sha"):
                with _MF_LOCK:
                    prev["sig"] = sig   # 내용은 같고 mtime 만 바뀜(touch) → 기준만 갱신
                continue
            try:
                _mf_reload_module(name, m, path)
                _mf_baseline(name, reloaded=True)
                out["reloaded"].append(name)
                _mf_record({"action": "reload", "module": name, "sha": sha[:12],
                            "reloads": (_MF_SEEN.get(name) or {}).get("reloads")})
                try:
                    print("module_fresh reload", name, sha[:12], flush=True)
                except Exception:
                    pass
            except Exception as exc:
                out["skipped"].append("%s:%s" % (name, type(exc).__name__))
                _mf_record({"action": "reload_error", "module": name,
                            "error": ("%s: %s" % (type(exc).__name__, exc))[:200]})
        except Exception:
            continue
    try:
        if _MF_SELF_SEEN.get("sig"):
            ssig = _mf_sig(_MF_SELF)
            if ssig and ssig != _MF_SELF_SEEN.get("sig"):
                ssha = _mf_sha(_MF_SELF)
                if ssha and ssha != _MF_SELF_SEEN.get("sha"):
                    out["restart"] = True
                else:
                    _MF_SELF_SEEN["sig"] = ssig
    except Exception:
        pass
    return out


def _mf_self_restart(why: str = "self_changed") -> None:
    """live_daemon.py 자체가 바뀌면 reload 대신 graceful self-restart (execv, 실패 시 exit→systemd Restart=always)."""
    _mf_record({"action": "self_restart", "why": why, "pid": os.getpid()})
    try:
        print("module_fresh self_restart", why, flush=True)
    except Exception:
        pass
    try:
        os.execv(sys.executable, [sys.executable, _MF_SELF])
    except Exception:
        os._exit(0)


def _mf_watch_loop(interval: int = 60) -> None:
    """코어 모듈 파일 변경을 주기 점검(기본 60초) — reload 또는 self-restart."""
    import time as _mft
    while True:
        _mft.sleep(max(10, int(interval)))
        try:
            _r = _mf_check()
            if _r.get("restart"):
                _mf_self_restart("live_daemon.py_changed")
        except Exception:
            pass


if _mf_on():
    _mf_baseline("live_comm")
    _mf_baseline("ctx_compress")
    _mf_self_baseline()

Q_ROOT = Path.home() / ".hermes/local_queue/백로그_큐"
BRIEF_DOC = Path.home() / ".hermes/local_rules/01_프로젝트별_작업현황.md"
# 롤백 스위치: LEGACY_PATH_047=0 이면 퇴역 이름(muse_3) 포함 기존 목록 유지
_LEGACY_PATH_047 = os.environ.get("LEGACY_PATH_047", "1") != "0"
WORKERS = (
    ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_4")
    if _LEGACY_PATH_047
    else ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_3", "muse_4")
)


def _load_gemini_key() -> str:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    env_p = Path.home() / ".hermes/.env"
    if env_p.is_file():
        for line in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("GEMINI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _ask_free_gemini(q: str, ctx_text: str, *, l6_packets=None) -> str:
    # 롤백 스위치: LIVE_AI_TIER2=0 이면 2단(무료 Flash) 호출을 끄고 0토큰 답으로 떨어진다.
    if os.environ.get("LIVE_AI_TIER2", "1") == "0":
        return ""
    prompt = (
        "너는 N100 가족 작업장의 0원 상시 관제 비서다. 아래 팩트만 근거로 쉬운 한글 2~3줄로 답하라. 추측 금지.\n\n"
        f"[실시간 팩트]\n{ctx_text[:3000]}\n\n[질문]\n{q}"
    )
    # 261226-P1-LLM-PROXY-UNIFY-4: 외부 Gemini API 직통 호출 폐지 → free_llm_helper 단일 경유
    #   서킷브레이커·모델 격리를 무료 헬퍼와 공유한다. 실패하면 빈 답 → 0토큰 답으로 떨어진다.
    try:
        _flh = _mf_import("free_llm_helper")
        _res = _flh._call_endpoint(
            "gemini", [{"role": "user", "content": prompt}], model="gemini-2.5-flash",
            max_tokens=300, timeout=8, temperature=0.2,
            **(_flh._l6_keys(l6_packets, "gemini") if l6_packets is not None else {}))
        if _res.get("ok") and _res.get("text"):
            return str(_res["text"]).strip()
        _rr = _flh.free_round_robin(prompt, max_tokens=300, timeout=8, agent="live_daemon", max_tries=2)
        if _rr and _rr.strip():
            return _rr.strip()
    except Exception:
        pass
    return ""


def _attendance_summary() -> tuple[str, list]:
    facts = [lc.live_fact(w) for w in WORKERS]
    alive = [f["agent"] for f in facts if f["pid_alive"]]
    fake_work = [f["agent"] for f in facts if not f["pid_alive"] and f["status"] == "working"]
    human = [f["agent"] for f in facts if f["quota_dead"] or f["status"] == "human"]
    idle = [f["agent"] for f in facts if not f["pid_alive"] and not f["quota_dead"] and f["status"] not in ("human", "working")]
    reply = (
        f"실제 실행 중 {len(alive)}명({', '.join(alive) or '없음'}) · "
        f"프로세스 꺼진 가짜working {len(fake_work)}명({', '.join(fake_work) or '없음'}) · "
        f"대기 {len(idle)}명 · 휴먼/한도 {len(human)}명({', '.join(human) or '없음'})이에요."
    )
    return reply, facts



# === 7탄 P0: 하이브마인드 양방향 ask 선점 + 0토큰 즉답 + Redis BRPOP ===
import re as _h7_re, uuid as _h7_uuid
_H7_ZERO = _h7_re.compile(r"(상태|소유권|누가|선행|진행|완료|대기|영수증|부하|디스크|출석)")


# 261228-C2 LIVE_DAEMON_REAL_REPLY_V1: 대리응답(proxy_ack)과 본체 실제 답장(reply)을 분리한다.
#   대리응답이 본체 답장을 막지 않게(차단 마커 제거 + 본체 reply 우선 대기). 롤백: LIVE_DAEMON_REAL_REPLY_V1=0.
def _h7_real_reply_v1() -> bool:
    return os.getenv("LIVE_DAEMON_REAL_REPLY_V1", "1") != "0"


def _h7_is_proxy_ack(body) -> bool:
    try:
        return (bool(body.get("proxy_ack")) or bool(body.get("answered_proxy"))
                or str(body.get("status") or "") in ("proxy_ack", "answered_proxy"))
    except Exception:
        return False


def _h7_fast_worker_reply(target: str, question: str, qid: str, rkey: str, *, l6_packets=None) -> None:
    if os.getenv("HIVE_FAST_REPLY_V1", "1") != "1":
        return
    ans = ""
    try:
        fact = lc.live_fact(target)
        tb_log = os.path.expanduser("~/.hermes/local_queue/team_bus.jsonl")
        recent = []
        if os.path.isfile(tb_log):
            for ln in open(tb_log, encoding="utf-8", errors="ignore").read().splitlines()[-120:]:
                if target in ln:
                    recent.append(ln[-160:])
        qd_ko = "한도초과(대기중)" if fact.get("quota_dead") else "할당량 정상"
        alive_ko = "프로세스 살아있음" if fact.get("pid_alive") else "프로세스 꺼짐"
        st_ko = f"[{target}] 상태={fact.get('status')}, 티켓={fact.get('ticket') or '없음'}, {qd_ko}, {alive_ko}"
        ctx = f"{st_ko}\n최근로그:\n" + "\n".join(recent[-4:])
        prompt = f"너는 N100 일꾼 '{target}'이다. 아래 한국어 요약과 로그만 근거로 질문에 자연스러운 한국어 1~2줄로 즉답하라(영어/boolean 직역 금지).\n기본상태: {st_ko}\n질문: {question}\n\n{ctx}"
        try:
            ans = _ask_free_gemini(prompt, ctx, l6_packets=l6_packets) or ""
        except Exception:
            ans = ""
        if not ans:
            ans = f"{st_ko} (최근로그 {len(recent)}건)"
    except Exception as e:
        ans = f"[{target}] 응답 생성 오류: {e}"
    ans = ans.strip()[:350]
    _real_v1 = _h7_real_reply_v1()
    try:
        import redis as _rds
        rc = _rds.Redis(db=0, decode_responses=True, socket_connect_timeout=2)
        if _real_v1:
            rc.lpush(rkey, json.dumps({"qid": qid, "from": target, "answer": ans,
                                       "status": "proxy_ack", "proxy_ack": True,
                                       "answered_proxy": False, "reply_kind": "proxy_ack"}, ensure_ascii=False))
            rc.expire(rkey, 180)
            # 비차단 표식만 남긴다. 본체 답장 차단 마커(v1:hive:answered_proxy)는 설정하지 않는다.
            rc.setex(f"v1:hive:proxy_ack:{qid}", 1800, target)
        else:
            rc.lpush(rkey, json.dumps({"qid": qid, "from": target, "answer": ans,
                                       "status": "answered_proxy", "answered_proxy": True}, ensure_ascii=False))
            rc.expire(rkey, 180)
            if "본인직접" not in question:  # 대리답변 완료 마킹: 본체 중복 답변 차단
                rc.setex(f"v1:hive:answered_proxy:{qid}", 3600, target)
    except Exception:
        pass
    try:
        if _real_v1:
            subprocess.run(
                ["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"), "send", "#총괄",
                 f"[대리응답 proxy_ack → {target} {qid}] {ans}", "--from", "live_daemon", "--kind", "info"],
                capture_output=True, text=True, timeout=4
            )
        else:
            subprocess.run(
                ["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"), "send", "#총괄",
                 f"[{target} 즉답 answered_proxy {qid}] {ans}", "--from", target, "--kind", "info"],
                capture_output=True, text=True, timeout=4
            )
    except Exception:
        pass


def _h7_handle_ask(ql: str, *, l6_packets=None):
    if os.getenv("HIVE_REPLY_V1", "1") != "1":
        return None
    parts = ql.split(None, 2)
    if len(parts) < 3:
        return {"ok": True, "mode": "0-token", "reply": "형식: ask <일꾼> <질문>"}
    target, question = parts[1].strip(), parts[2].strip()
    if _H7_ZERO.search(question):
        att, _ = _attendance_summary()
        return {"ok": True, "mode": "0-token-fast", "reply": f"[{target} 즉답] {att}"}
    qid = f"q_{_h7_uuid.uuid4().hex[:10]}"
    rkey = f"v1:hive:reply:{qid}"
    res = lc.ask_worker(target, f"[qid:{qid} reply_to:{rkey}] {question}", wake=False, sender="live_daemon")
    import threading as _h7_thr
    _h7_thr.Thread(target=_h7_fast_worker_reply, args=(target, question, qid, rkey), kwargs={"l6_packets": l6_packets}, daemon=True).start()
    try:
        import redis as _rds
        rc = _rds.Redis(db=0, decode_responses=True, socket_connect_timeout=2)
        _wait = int(os.getenv("HIVE_BRPOP_WAIT", "4"))
        if not _h7_real_reply_v1():
            hit = rc.brpop(rkey, timeout=_wait)
            if hit:
                body = json.loads(hit[1])
                return {"ok": True, "mode": "live_reply", "qid": qid, "reply": body.get("answer", ""), "detail": res}
        else:
            import time as _h7_time
            _deadline = _h7_time.time() + max(1, _wait)
            _proxy = None
            while True:
                _remain = _deadline - _h7_time.time()
                if _remain <= 0:
                    break
                hit = rc.brpop(rkey, timeout=max(1, int(_remain + 0.999)))
                if not hit:
                    break
                try:
                    body = json.loads(hit[1])
                except Exception:
                    continue
                if _h7_is_proxy_ack(body):
                    _proxy = body  # 대리응답은 본체 답장이 아니다 — 본체 reply 를 계속 기다린다
                    continue
                return {"ok": True, "mode": "live_reply", "qid": qid, "reply": body.get("answer", ""),
                        "reply_kind": "reply", "detail": res}
            if _proxy is not None:
                return {"ok": True, "mode": "proxy_ack", "qid": qid, "reply": _proxy.get("answer", ""),
                        "proxy_ack": True, "reply_kind": "proxy_ack", "detail": res}
    except Exception:
        pass
    return {"ok": True, "mode": "async_pending", "qid": qid, "reply": f"{target}에게 질문 전달 완료({qid}, 기동={res.get('woke_now')}). 답변 대기 중.", "detail": res}

def handle_query(q: str, *, l6_packets=None) -> dict:
    ql = (q or "").strip()
    if ql.lower().startswith("ask "):
        _ares = _h7_handle_ask(ql, l6_packets=l6_packets)
        if _ares is not None:
            return _ares
    if any(k in ql for k in ("하이브 링", "하이브링", "교차감사", "링 상태")):
        try:
            _hpw_ring = _mf_import("zr_modules.hive_peer_watchdog")
            return {"ok": True, "mode": "0-token", "reply": _hpw_ring.ring_status().get("brief_line") or "하이브 링 상태 없음"}
        except Exception:
            pass
    if any(k in ql for k in ("출석", "일꾼", "키링", "뮤즈", "상태", "누구", "가짜")):
        reply, facts = _attendance_summary()
        return {"ok": True, "mode": "0-token", "reply": reply, "facts": facts}
    if any(k in ql for k in ("프로젝트", "현황", "요약")) and BRIEF_DOC.is_file():
        txt = BRIEF_DOC.read_text(encoding="utf-8", errors="ignore")
        return {"ok": True, "mode": "0-token-doc", "reply": txt[:700]}
    if any(k in ql for k in ("대기", "보류", "제안", "큐", "티켓")):
        counts = {d: len(list((Q_ROOT / d).glob("*.md"))) if (Q_ROOT / d).is_dir() else 0 for d in ("대기", "진행중", "보류", "제안함", "완료")}
        reply = f"대기 {counts['대기']}건 · 진행중 {counts['진행중']}건 · 보류 {counts['보류']}건 · 제안함 {counts['제안함']}건 · 완료 {counts['완료']}건이에요."
        return {"ok": True, "mode": "0-token", "reply": reply, "counts": counts}
    if ql.startswith("ask "):
        parts = ql.split(" ", 2)
        if len(parts) >= 3:
            res = lc.ask_worker(parts[1], parts[2], wake=True, sender="live_daemon")
            return {"ok": True, "mode": "0-token+wake", "reply": f"{parts[1]}에게 전달 완료(즉시 기동: {res['woke_now']}).", "detail": res}
    hits = cc.search_text(ql, limit=3, max_chars=800) if ql else []
    if hits:
        return {"ok": True, "mode": "0-token-fts", "reply": hits[0][:300], "hits": hits}
    if ql:
        att, _ = _attendance_summary()
        brief = BRIEF_DOC.read_text(encoding="utf-8", errors="ignore")[:1800] if BRIEF_DOC.is_file() else ""
        ans = _ask_free_gemini(ql, f"{att}\n\n{brief}", l6_packets=l6_packets)
        if ans:
            return {"ok": True, "mode": "free-gemini-flash", "reply": ans}
    return {"ok": True, "mode": "0-token", "reply": "출석/프로젝트/대기/ask <일꾼> <메시지> 또는 자연어 질문을 주시면 바로 답해드려요."}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        # 261225-P1-QUEUE-TRANSITION-LOOP-FIX: 클라이언트가 응답 전에 끊으면
        # wfile.write 가 BrokenPipeError 를 내 socketserver 스레드에 Traceback 을 쏟았다
        # (immunity_journal_digest #ca6642356b821425). 조용히 닫고 끝낸다.
        # LIVE_DAEMON_BP_V1=0 이면 예전 동작(예외 전파).
        _bp_guard = os.environ.get("LIVE_DAEMON_BP_V1", "1") != "0"
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            if not _bp_guard:
                raise
            self.close_connection = True
            return

    def log_message(self, format, *args):
        return

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/ping":
            self._send(200, {"ok": True, "service": "hermes-live-daemon-v2"})
            return
        if u.path == "/hive_ring":
            try:
                _hpw_ring = _mf_import("zr_modules.hive_peer_watchdog")
                self._send(200, _hpw_ring.ring_status())
            except Exception as _e:
                self._send(200, {"ok": False, "error": type(_e).__name__})
            return
        q = parse_qs(u.query).get("q", [""])[0]
        self._send(200, handle_query(q))

    def do_POST(self):
        ln = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(ln).decode("utf-8", errors="ignore") if ln else "{}"
        try:
            d = json.loads(raw)
        except Exception:
            d = {"q": raw}
        if urlparse(self.path).path == "/hive/signal":
            try:
                _hpw_ring = _mf_import("zr_modules.hive_peer_watchdog")
                self._send(200, _hpw_ring.signal_from_n8n(d if isinstance(d, dict) else {"text": raw}))
            except Exception as _e:
                self._send(200, {"ok": False, "error": type(_e).__name__})
            return
        self._send(200, handle_query(d.get("q") or d.get("message") or ""))


def _hive_spoke_loop(interval: int = 180) -> None:
    """중앙 스포크 백업: live_daemon 기존 프로세스 안에서 2홉 링을 동일 모듈로 주기 점검(새 데몬 0)."""
    if os.getenv("HIVE_RING_V1", "1") == "0" or os.getenv("HIVE_SPOKE_V1", "1") == "0":
        return
    import time as _t
    while True:
        try:
            _mf_r = _mf_check()   # 261228: 코어 모듈 파일이 바뀌었으면 여기서 안전 reload (캐시된 옛 코드 방지)
            if _mf_r.get("restart"):
                _mf_self_restart("live_daemon.py_changed")
        except Exception:
            pass
        try:
            _hpw_spoke = _mf_import("zr_modules.hive_peer_watchdog")
            _hpw_spoke.tick()
        except Exception:
            pass
        _t.sleep(max(60, int(interval)))


if __name__ == "__main__":
    try:
        import threading as _hth
        _hth.Thread(target=_hive_spoke_loop, args=(int(os.getenv("HIVE_SPOKE_INTERVAL", "180")),), daemon=True).start()
        if _mf_on():
            _hth.Thread(target=_mf_watch_loop,
                        args=(int(os.getenv("LIVE_DAEMON_MODULE_FRESH_INTERVAL_SEC", "60")),), daemon=True).start()
    except Exception:
        pass
    srv = ThreadingHTTPServer(("127.0.0.1", 8088), Handler)
    srv.serve_forever()

def ask_nvidia_proxy(prompt: str, timeout: float = 8.0) -> str | None:
    import os as _os, json as _json, urllib.request as _ur
    if _os.environ.get("NVIDIA_PROXY_V1", "1") == "0":
        return None
    try:
        req = _ur.Request(
            "http://127.0.0.1:18081/v1/chat/completions",
            data=_json.dumps({"model": "auto", "messages": [{"role": "user", "content": prompt[:600]}], "max_tokens": 200}).encode(),
            headers={"Content-Type": "application/json", "x-hermes-agent": "live_daemon"},
        )
        with _ur.urlopen(req, timeout=timeout) as r:
            d = _json.loads(r.read().decode())
        return (d.get("choices") or [{}])[0].get("message", {}).get("content")
    except Exception:
        return None
