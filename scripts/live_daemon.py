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


def _ask_free_gemini(q: str, ctx_text: str) -> str:
    # 롤백 스위치: LIVE_AI_TIER2=0 이면 2단(무료 Flash) 호출을 끄고 0토큰 답으로 떨어진다.
    if os.environ.get("LIVE_AI_TIER2", "1") == "0":
        return ""
    key = _load_gemini_key()
    if not key:
        return ""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
    prompt = (
        "너는 N100 가족 작업장의 0원 상시 관제 비서다. 아래 팩트만 근거로 쉬운 한글 2~3줄로 답하라. 추측 금지.\n\n"
        f"[실시간 팩트]\n{ctx_text[:3000]}\n\n[질문]\n{q}"
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 300, "temperature": 0.2}}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "X-Hermes-Agent": "live_daemon"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.loads(r.read().decode("utf-8"))
            return d["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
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


def _h7_fast_worker_reply(target: str, question: str, qid: str, rkey: str) -> None:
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
            ans = _ask_free_gemini(prompt, ctx) or ""
        except Exception:
            ans = ""
        if not ans:
            ans = f"{st_ko} (최근로그 {len(recent)}건)"
    except Exception as e:
        ans = f"[{target}] 응답 생성 오류: {e}"
    ans = ans.strip()[:350]
    try:
        import redis as _rds
        rc = _rds.Redis(db=0, decode_responses=True, socket_connect_timeout=2)
        rc.lpush(rkey, json.dumps({"qid": qid, "from": target, "answer": ans,
                                   "status": "answered_proxy", "answered_proxy": True}, ensure_ascii=False))
        rc.expire(rkey, 180)
        if "본인직접" not in question:  # 대리답변 완료 마킹: 본체 중복 답변 차단
            rc.setex(f"v1:hive:answered_proxy:{qid}", 3600, target)
    except Exception:
        pass
    try:
        subprocess.run(
            ["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"), "send", "#총괄",
             f"[{target} 즉답 answered_proxy {qid}] {ans}", "--from", target, "--kind", "info"],
            capture_output=True, text=True, timeout=4
        )
    except Exception:
        pass


def _h7_handle_ask(ql: str):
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
    _h7_thr.Thread(target=_h7_fast_worker_reply, args=(target, question, qid, rkey), daemon=True).start()
    try:
        import redis as _rds
        rc = _rds.Redis(db=0, decode_responses=True, socket_connect_timeout=2)
        hit = rc.brpop(rkey, timeout=int(os.getenv("HIVE_BRPOP_WAIT", "4")))
        if hit:
            body = json.loads(hit[1])
            return {"ok": True, "mode": "live_reply", "qid": qid, "reply": body.get("answer", ""), "detail": res}
    except Exception:
        pass
    return {"ok": True, "mode": "async_pending", "qid": qid, "reply": f"{target}에게 질문 전달 완료({qid}, 기동={res.get('woke_now')}). 답변 대기 중.", "detail": res}

def handle_query(q: str) -> dict:
    ql = (q or "").strip()
    if ql.lower().startswith("ask "):
        _ares = _h7_handle_ask(ql)
        if _ares is not None:
            return _ares
    if any(k in ql for k in ("하이브 링", "하이브링", "교차감사", "링 상태")):
        try:
            from zr_modules import hive_peer_watchdog as _hpw_ring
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
        ans = _ask_free_gemini(ql, f"{att}\n\n{brief}")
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
                from zr_modules import hive_peer_watchdog as _hpw_ring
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
                from zr_modules import hive_peer_watchdog as _hpw_ring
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
            from zr_modules import hive_peer_watchdog as _hpw_spoke
            _hpw_spoke.tick()
        except Exception:
            pass
        _t.sleep(max(60, int(interval)))


if __name__ == "__main__":
    try:
        import threading as _hth
        _hth.Thread(target=_hive_spoke_loop, args=(int(os.getenv("HIVE_SPOKE_INTERVAL", "180")),), daemon=True).start()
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
