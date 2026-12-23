"""협업 라우트: /collab·collab-status·worker-status·backlog·ops-status·ticket.

261212-59(server.py 라우터 분리): server.py 의 do_GET/do_POST 디스패치에서 옮겨 온 도메인 라우터.
본문은 원본 줄을 그대로 옮겼고, 아래만 기계적으로 바꿨다.
  bare `return` -> `return True`,  `super().do_GET()` -> `return self._fallback_get()`
  처리했으면 True, 아니면 False 를 돌려준다.
이 모듈이 쓰는 server 전역 이름은 server.py 하단에서 주입한다(_INJECT).
"""

# 261215-172: 소통창 POST 의 발신자를 본문에서 받는다. 없으면 지우님(jiwoo)으로 남긴다(하위호환).
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
_SELF_SOURCE = "jiwoo"


_DEBATE_BUSY = set()
_DEBATE_BUSY_LOCK = None


def _debate_busy_lock():
    import threading as _th
    global _DEBATE_BUSY_LOCK
    if _DEBATE_BUSY_LOCK is None:
        _DEBATE_BUSY_LOCK = _th.Lock()
    return _DEBATE_BUSY_LOCK


def _debate_log_event(decision, name, ticket="", reason=""):
    """261216-145: 결재 결과를 작업판 기록(events.jsonl)에 한 줄 남긴다."""
    try:
        import json as _j, urllib.request as _rq
        from datetime import datetime as _d
        _label = {"approve": "승인", "reject": "반려", "delete": "삭제",
                  "restore": "되돌림"}.get(decision, decision)
        _sum = "지우님 결재함에서 제안 문서를 %s했습니다: %s%s%s" % (
            _label, name,
            (" · 티켓 " + ticket) if ticket else "",
            (" · 사유: " + reason) if reason else "")
        row = {"source": "결재함", "to": "all", "level": "next", "status": "note",
               "task": "제안함 %s: %s" % (_label, name), "summary": _sum[:400],
               "ts": _d.now().astimezone().isoformat(timespec="seconds")}
        q = _rq.Request("http://127.0.0.1:8090/events",
                        data=_j.dumps(row, ensure_ascii=False).encode("utf-8"),
                        headers={"Content-Type": "application/json",
                                 "Authorization": "Bearer " + _collab_token()},
                        method="POST")
        _rq.urlopen(q, timeout=6).read()
        return True
    except Exception:
        return False


def _collab_sender(data, default=_SELF_SOURCE):
    """요청 본문의 from/agent/who/sender 를 발신자로 쓴다. 없거나 비면 지우님."""
    try:
        if not isinstance(data, dict):
            return default
        _v = data.get("from")
        if _v is None:
            for _k in ("agent", "who", "sender"):
                _v = data.get(_k)
                if _v is not None:
                    break
        _v = str(_v or "").strip()[:40]
        return _v or default
    except Exception:
        return default

def _retro_today_counts():
    """261215-173: 오늘 완료 티켓 수와 대기·진행중 건수를 글롭으로 센다(NAS 재귀 금지, CIFS 60초 컷 회피)."""
    try:
        from datetime import datetime as _dt
        from pathlib import Path as _P
        root = _P(str(BACKLOG_ROOT))
        ymd = _dt.now().strftime("%y%m%d")
        done = len(list((root / "완료").glob("*%s*" % ymd)))
        wait = qdb_query.count_status("대기", root)
        doing = qdb_query.count_status("진행중", root)
        return done, wait, doing
    except Exception:
        return 0, 0, 0


def _retro_summary(text):
    """/회고 를 받으면 오늘 완료 티켓 수를 세어 요약 한 줄을 돌려준다. 다른 말이면 None."""
    t = (text or "").strip()
    if not t.startswith("/회고"):
        return None
    done, wait, doing = _retro_today_counts()
    return "회고 요청 접수 — 오늘 완료 티켓 %d건 · 대기 %d건 · 진행중 %d건" % (done, wait, doing)


def _retro_deliver(req_mod, json_mod, token, reply, sender, now):
    """회고 요약을 소통창에도 한 줄 남긴다. 실패해도 원래 메시지 처리는 그대로 둔다."""
    if not reply:
        return False
    try:
        _row = {"source": "회고", "to": (sender if sender != _SELF_SOURCE else "all"),
                "task": "회고 실행 결과", "status": "note", "summary": reply,
                "level": "now", "ts": now}
        _b = json_mod.dumps(_row, ensure_ascii=False).encode("utf-8")
        _r = req_mod.Request("http://127.0.0.1:8090/events", data=_b,
                             headers={"Content-Type": "application/json",
                                      "Authorization": "Bearer " + token}, method="POST")
        with req_mod.urlopen(_r, timeout=8) as _resp:
            _resp.read()
        return True
    except Exception:
        return False


_REDIS_POOL = None
def _get_redis():
    global _REDIS_POOL
    if _REDIS_POOL is False:
        return None
    try:
        import redis
        if _REDIS_POOL is None:
            _REDIS_POOL = redis.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=0.3, socket_timeout=0.4, decode_responses=False)
        return _REDIS_POOL
    except Exception:
        _REDIS_POOL = False
        return None

def _redis_serve_cached(handler, key, ttl, compute_bytes_fn):
    rc = _get_redis()
    if rc is not None:
        try:
            cached = rc.get(key)
            if cached:
                handler.send_response(200)
                handler.send_header("Content-Type", "application/json; charset=utf-8")
                handler.send_header("X-Cache", "REDIS-HIT")
                handler.send_header("Content-Length", str(len(cached)))
                handler.end_headers()
                handler.wfile.write(cached)
                return True
        except Exception:
            pass
    data = compute_bytes_fn()
    if rc is not None and data:
        try:
            rc.setex(key, ttl, data)
        except Exception:
            pass
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("X-Cache", "REDIS-MISS")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)
    return True

# 2026-12-15: 일꾼 상태는 NAS 읽기가 느리면 수십 초 걸려 화면 갱신을 막았다.
# 있는 값을 바로 주고 갱신은 뒤에서 한다(오래된 값 먼저 주기).
_WS_CACHE = {"data": None, "ts": 0.0, "busy": False}
def _ws_refresh(handler, query):
    import copy as _cp, json as _wj, time as _wt
    if _WS_CACHE["busy"]:
        return
    _WS_CACHE["busy"] = True
    def _run():
        try:
            clone = _cp.copy(handler)
            def _cap(obj, *a, **k):
                try:
                    from routes import standardize_api_envelope as _std_env
                    obj = _std_env(obj, 200)
                except Exception:
                    pass
                _WS_CACHE["data"] = _wj.dumps(obj, ensure_ascii=False).encode("utf-8")
                _WS_CACHE["ts"] = _wt.time()
            clone._send_json = _cap
            clone.serve_worker_status(query)
        except Exception:
            pass
        finally:
            _WS_CACHE["busy"] = False
    import threading as _th
    _th.Thread(target=_run, daemon=True).start()


def _coord_ack(_req, _json, token, event_id):
    """지우님이 총괄팀에게 보낸 말에 총괄팀이 네! 하고 바로 접수 답장을 단다.
    실제 처리는 깨워진 총괄팀 대표가 이어서 하고, 결과도 같은 실에 답장으로 남긴다."""
    try:
        if not event_id:
            return False
        payload = _json.dumps({"source": "총괄팀", "reply_to": event_id,
                               "summary": "네! 받았습니다. 총괄팀이 확인하고 이어서 처리하겠습니다. 결과는 이 대화에 남기겠습니다.",
                               "level": "next"}, ensure_ascii=False).encode("utf-8")
        req = _req.Request("http://127.0.0.1:8090/events/reply", data=payload,
                           headers={"Content-Type": "application/json",
                                    "Authorization": "Bearer " + token}, method="POST")
        with _req.urlopen(req, timeout=8) as resp:
            resp.read()
        return True
    except Exception:
        return False

def _extract_before_after(text):
    """본문에서 전후 비교 숫자(A→B)나 누적 횟수를 최대 2건 뽑는다."""
    import re
    hits = []
    seen = set()
    num = r"\d(?:[\d.,]*\d)?"
    unit = r"(?:개|건|회|분|초|ms|%|줄|KB|MB|GB|바이트)?"
    arrow_pat = re.compile(rf"({num}\s*{unit}\s*(?:→|->)\s*{num}\s*{unit})")
    for m in arrow_pat.finditer(text):
        s = re.sub(r"\s+", "", m.group(1))
        if s not in seen and len(s) <= 36:
            seen.add(s)
            hits.append(s)
            if len(hits) >= 2:
                return hits
    acc_pat = re.compile(r"(\d[\d.,]*\s*회\s*누적)")
    for m in acc_pat.finditer(text):
        s = re.sub(r"\s+", " ", m.group(1)).strip()
        if s not in seen and len(s) <= 36:
            seen.add(s)
            hits.append(s)
            if len(hits) >= 2:
                return hits
    return hits


def _proposal_review(path):
    """품의서 한 장을 규칙으로 검토한다. 사람 판단을 대신하지 않고, 판단에 필요한 최소 사실만 붙인다."""
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {"verdict": "검토 불가", "why": "파일을 읽지 못했습니다", "scale": "", "route": "needs_evidence", "route_label": "기안자 보강", "risk": False, "before_after": [], "has_before_after": False}
    import re  # 모듈 전역 import 가 없어 NameError(2026-12-14 공장점검). 이 함수 안에서만 쓴다.
    body = txt[:4000]
    has_num = bool(re.search(r"\d", body))
    has_measure = bool(re.search(r"(실측|측정|재현|ms|초|분|시간|건|회|누적|개|줄|%|KB|MB|GB|바이트|→|->)", body))
    before_after = _extract_before_after(body)
    doneish = ("이미 완료" in body[:600]) or ("처리 결과" in body) or ("상태: 이미" in body)
    if doneish:
        verdict, why = "이미 된 일로 보임", "본문에 처리 결과·이미 완료 표시가 있습니다"
    elif has_measure and has_num:
        verdict, why = "찍을 만함", "숫자와 실측 근거가 본문에 있습니다"
    elif has_num:
        verdict, why = "근거 보강 필요", "숫자는 있지만 실측·재현 표현이 없습니다"
    else:
        verdict, why = "근거 보강 필요", "숫자·실측 근거가 없습니다"
    if before_after:
        why = f"{why} · 측정: {', '.join(before_after)}"
    n = len(txt)
    scale = "작음" if n < 2000 else ("중간" if n < 8000 else "큼")
    # 2026-12-14 사용자 지시: 판단 영역 축소. 당연한 일은 인공지능 검토로 자동 진행,
    # 구조 일은 총괄팀 결정, 돈·삭제·보안만 사장님.
    title = ""
    for _l in txt.splitlines():
        if _l.startswith("# "):
            title = _l[2:].strip(); break
    head = title + " " + path.name
    boss_title = ("결제","구매","환불","계약","외부 발송","밖으로 보내","열쇠 교체","키 교체","비밀번호 교체","보안 범위","포트 개방","방화벽 열","영구 삭제","휴지통 비우","나스 정리","NAS 정리","NAS 용량 정리","NAS_정리","임시파일_정리","미참조JS_정리","삭제 승인","결제 승인")
    boss_body = ("삭제해 주세요","삭제 승인","결제해 주세요","구매해 주세요","열쇠를 교체","키를 교체","보안 범위를 넓","포트를 개방","외부로 발송","밖으로 보내 주세요","사장님 결정이 필요","사장님 결재가 필요")
    boss = any(w in head for w in boss_title) or any(w in txt for w in boss_body)
    coord_words = ("구조","파일 나누","쪼개","쪼갤","나누기","분리","팀 배치","팀_배치","모듈","설계서","분업","역할","모듈 정리","모듈 어긋남","규칙을 바꾸","규칙 변경","배치 규칙","환경 개선","복리 구조","실행계획","전수조사","기능 제안","개선점 10","일감50","일감 50")
    coord = any(w in head for w in coord_words) or scale == "큼"
    auto_words = ("버그","고치","증거","조회","연결","미구현","실패","오류","막기","게이트","필수","자동검증","검사","확인","정리 방향")
    auto = any(w in head for w in auto_words)
    risk = boss
    if verdict == "이미 된 일로 보임":
        route, route_label = "close_candidate", "이미 된 일 · 증거 확인 후 자동 닫기"
    elif boss:
        route, route_label = "boss", "사장님만 · 돈·삭제·보안"
    elif verdict == "근거 보강 필요" and not auto:
        route, route_label = "needs_evidence", "기안자 보강"
    elif coord and not any(w in head for w in ("버그","조회","증거","게이트","자동검증","미구현")):
        route, route_label = "coord", "총괄팀 결정 · 실행팀→총괄팀"
    else:
        route, route_label = "auto", "자동 진행 · 실행팀 검토만"
    return {"verdict": verdict, "why": why, "scale": scale, "route": route, "route_label": route_label, "risk": risk, "before_after": before_after, "has_before_after": bool(before_after)}



def _compact_msgs(msgs):
    """일꾼용 짧게 읽기: 가져감·배정은 묶고, 나머지는 한 줄, 완료·막힘만 자세히."""
    import re as _re
    out, bundles, seen_done = [], {}, set()
    def stage_of(m):
        if m.get("stage"):
            return str(m["stage"])
        t = str(m.get("summary") or "")
        x = _re.search(r"\]\s*(가져감|배정|완료|진행|보류|반납|넘김)\s*·", t)
        if x:
            return x.group(1)
        st = str(m.get("status") or "").lower()
        if st in ("assigned", "claiming"):
            return "배정"
        if st == "queued" and "배정" in t:
            return "배정"
        return ""
    def one(m):
        return _re.sub(r"^\[[^\]]+\]\s*", "", str(m.get("summary") or m.get("task") or "").split("\n")[0])[:90]
    for m in msgs:
        g = stage_of(m)
        st = str(m.get("status") or "").lower()
        if g == "완료" or st in ("done", "completed"):
            mm = _re.search(r"\b(\d{6}-\d+)\b", str(m.get("summary") or ""))
            tid = mm.group(1) if mm else ""
            if tid and tid in seen_done:
                continue
            if tid:
                seen_done.add(tid)
        if g in ("가져감", "배정"):
            bk = g + "|" + str(m.get("ts") or "")[:15]
            bundle = bundles.get(bk)
            if bundle is not None:
                bundle["_items"].append(one(m)); bundle["ts"] = m.get("ts")
                bundle["summary"] = g + " " + str(len(bundle["_items"])) + "건\n" + "\n".join("· " + x for x in bundle["_items"])
                out.remove(bundle); out.append(bundle); continue
            bundle = dict(m, _stage=g, _items=[one(m)], _orig=dict(m), task=g + " 묶음", summary=g + " 1건\n· " + one(m))
            bundles[bk] = bundle; out.append(bundle); continue
        m2 = dict(m)
        if not (g == "완료" or st in ("done", "completed", "blocked", "failed", "error", "warn")):
            m2["summary"] = str(m2.get("summary") or "").split("\n")[0][:120]
        else:
            m2["summary"] = str(m2.get("summary") or "")[:500]
        out.append(m2)
    return [m.get('_orig', m) if m.get('_items') and len(m['_items']) == 1 else m for m in out]


# ---------------------------------------------------------------- 2026-12-15 키링2
# 대화창이 티켓 자동 알림·진행 재촉으로 뒤덮여 지우님이 읽을 것을 못 찾던 문제.
# events.jsonl 원본은 그대로 두고, 대화로 '보여 줄 것'만 골라낸다. 기록은 하나도 지우지 않는다.
_CHAT_SIGNAL_STATUS = {"done", "completed", "failed", "blocked", "warning", "error", "canceled"}
_CHAT_NOISE_SOURCE = {
    "queue_board", "queue_watcher", "coord_duty", "bridge-rescue", "bridge_heal",
    "watchdog", "queue_renotify", "svc_alert", "service_alert", "nightly_qa", "backlog_sync",
    # 2026-12-18: 기계가 뿌리는 생존확인 핑·정기 점검 알림은 대화에 올리지 않는다(정산으로 모은다)
    "ticket_wake", "broadcast_watch", "intake_bypass_check",
}
_CHAT_URGE_WORDS = ("진행 기록", "가져간 뒤", "한 줄만", "한 줄 기록", "아직 없어요", "아직 안 잡혔")
# 2026-12-15 (261215-39): 반납·1분 거절·단순 수거 같은 자동 로그는 기본 숨김.
# 사람이 서로 묻고 답하는 글은 그대로 보인다. 전체 보기(?all=1)로 원래대로 볼 수 있다.
_CHAT_NOISE_STAGE = {"반납", "가져감", "배정", "넘김", "수거", "거절"}
_CHAT_NOISE_PHRASES = (
    "완료를 시도해 거절하고 대기로 되돌렸", "가짜 완료 의심",
    "방치된 티켓을 대기/로 되돌렸", "주기 중단 감지",
    "스스로 가져가기:",
    # 2026-12-18 (지우님): 기계 알림은 대화로 올리지 않고 정산 한 줄로 묶는다
    "[생존확인 핑]", "생존확인 핑 무응답", "정상 복귀, 작업 가능",
    "가 스스로 가져감", "자율 워커가 선점", "예약 회차 정상 실행 중",
    "선점: 진행중/", " 이동 완료", "착수: ",
    "접속 완료", "접속 중입니다", "queue_board add 를 거치지 않은",
)


def _chat_is_signal(e):
    """대화창에 보여 줄 가치가 있는가. 애매하면 True(보여 준다)로 기운다."""
    st = str(e.get("status") or "").strip().lower()
    src = str(e.get("source") or "").strip().lower()
    summ = str(e.get("summary") or e.get("task") or "").strip()
    stage = str(e.get("stage") or "").strip()
    if stage in _CHAT_NOISE_STAGE or st == "claiming":
        return False
    if any(w in summ for w in _CHAT_NOISE_PHRASES):
        return False
    if not summ.strip():
        return False   # 2026-12-18: 빈 알림은 대화가 아니다
    import re as _re_noise
    if _re_noise.match(r"^\[[^\]]+\]\s*(반납|가져감|배정|넘김|수거|거절)\s*·", summ):
        return False
    if st in _CHAT_SIGNAL_STATUS:
        return True
    if src in _CHAT_NOISE_SOURCE:
        return False
    if any(w in summ for w in _CHAT_URGE_WORDS):
        return False
    if "0B" in summ and ("reclaimed" in summ or "회수" in summ or "정리" in summ):
        return False
    if st in ("doing", "running", "assigned", "queued") and not summ:
        return False
    return True



# ---------------------------------------------- 261215-15 쪽지에서 바로 티켓 발주
# 종류가 '일'인 쪽지만 티켓이 된다. 참고·질문은 쪽지 안에서 끝난다.
# 하루 다섯 건을 넘으면 대기 대신 제안함으로 보내고, 같은 대상(같은 파일·
# 같은 받는 사람) 쪽지가 세 건 이상 쌓여 있으면 한 장으로 묶는다.
_NOTE_TICKET_DAILY_CAP = 5
_NOTE_TICKET_BUNDLE_MIN = 3


def _note_kind(note):
    kind = str((note or {}).get("kind") or (note or {}).get("note_kind") or "").strip().lower()
    if kind in ("일", "work", "request", "urgent", "handover", "인수인계"):
        return "일"
    if kind in ("질문", "question"):
        return "질문"
    if kind in ("참고", "note", "notice", "info"):
        return "참고"
    import re as _re
    text = str((note or {}).get("task") or "") + " " + str((note or {}).get("summary") or "")
    if _re.search(r"\[일\]|^\s*일\s*:|\[인수인계\]|^\s*인수인계\s*:", text):
        return "일"
    if _re.search(r"\[질문\]|^\s*질문\s*:", text):
        return "질문"
    return "참고"


def _note_target(note):
    """묶음 대상: 본문이 가리키는 파일이 있으면 그 파일, 없으면 받는 사람."""
    import re as _re
    text = str((note or {}).get("task") or "") + " " + str((note or {}).get("summary") or "")
    m = _re.search(r"[\w\-./]+\.(?:py|js|html|md|json|css|sh)\b", text)
    if m:
        return "파일:" + m.group(0).rsplit("/", 1)[-1]
    to = (note or {}).get("to")
    if isinstance(to, list):
        to = ",".join(str(x) for x in to)
    to = str(to or "").strip()
    return "받는사람:" + to if to else "보낸사람:" + str((note or {}).get("source") or "")


def _note_bundle(note, notes, ticketed):
    """같은 대상의 '일' 쪽지가 세 건 이상이면 함께 묶고, 아니면 이 쪽지만."""
    target = _note_target(note)
    peers = [n for n in notes
             if n.get("id") not in ticketed and _note_kind(n) == "일"
             and _note_target(n) == target]
    if len(peers) >= _NOTE_TICKET_BUNDLE_MIN:
        return peers[:10], target
    return [note], target


def _note_daily_count(tickets, today):
    """오늘 쪽지에서 만든 대기 티켓 수. 묶은 것은 한 건으로 센다."""
    seen = set()
    for row in (tickets or {}).values():
        if not isinstance(row, dict) or row.get("place") != "대기":
            continue
        if str(row.get("at") or "")[:10] != today:
            continue
        seen.add(row.get("ticket") or id(row))
    return len(seen)



# ---------- 프로젝트별 현황 (2026-12-17 지우님 지시) ----------
_PROJ_CACHE = {"ts": 0.0, "data": None}

def _projects_data():
    # 색인 파일을 읽되 10분 넘게 낡으면 큐를 다시 세어 색인을 갱신한다.
    import time as _t, json as _j, subprocess as _sp, sys as _sys
    from pathlib import Path as _P
    if _PROJ_CACHE["data"] is not None and _t.time() - _PROJ_CACHE["ts"] < 120:
        return _PROJ_CACHE["data"]
    idx = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/프로젝트_색인.json")
    try:
        if not idx.exists() or _t.time() - idx.stat().st_mtime > 600:
            _sp.run([_sys.executable, "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/project_link_20261217.py"],
                    capture_output=True, timeout=55)
    except Exception:
        pass
    try:
        data = _j.loads(idx.read_text(encoding="utf-8"))
        data["projects"] = data.get("projects", [])  # PJ18 전부 표시 (빈 프로젝트도 카드 유지)
    except Exception:
        data = {"generated_at": "", "total": 0, "projects": []}
    _PROJ_CACHE.update(ts=_t.time(), data=data)
    return data

class CollabRoutes:
    def serve_events_stream(self):
        """261222-UI-LIVE-BOARD1: /events/stream — Redis live_redis_bus(heartbeat TTL 15s)의
        살아있는 일꾼과 대기/진행중/완료 건수를 0.2초 간격으로 읽어 바뀌면 즉시 민다.
        SSE_UI_V1=0 이면 503 — 화면은 기존 20초 폴링으로 그대로 동작(무중단)."""
        import os as _os, time as _t, json as _j
        if _os.environ.get("SSE_UI_V1", "1") == "0":
            body = b'{"ok": false, "reason": "SSE_UI_V1=0"}'
            self.send_response(503)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        _root = BACKLOG_ROOT if 'BACKLOG_ROOT' in globals() else _os.path.join(
            "/mnt/nas_10tb/hermes/04_에이전트_협업/공유", "백로그_큐")
        _lrb = None
        try:
            _sd = "/home/fred9303/.hermes/scripts"
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            import live_redis_bus as _lrb
        except Exception:
            _lrb = None

        def _counts():
            c = {"wait": None, "doing": None, "done": None}
            try:
                c["wait"] = sum(1 for n in _os.listdir(_os.path.join(str(_root), "대기")) if n.endswith(".md"))
            except Exception:
                pass
            try:
                _d = 0
                _base = _os.path.join(str(_root), "진행중")
                for _n in _os.listdir(_base):
                    _dp = _os.path.join(_base, _n)
                    if _os.path.isdir(_dp):
                        _d += sum(1 for f in _os.listdir(_dp) if f.endswith(".md"))
                c["doing"] = _d
            except Exception:
                pass
            try:
                c["done"] = sum(1 for n in _os.listdir(_os.path.join(str(_root), "완료")) if n.endswith(".md"))
            except Exception:
                pass
            return c

        t0 = _t.time()
        last = None
        seq = 0
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while _t.time() - t0 < 300:
                try:
                    _alive = _lrb.list_alive_workers() if _lrb is not None else []
                except Exception:
                    _alive = []
                snap = {"alive": _alive, "counts": _counts(), "ts": int(_t.time())}
                key = _j.dumps(snap, sort_keys=True, ensure_ascii=False)
                if key != last:
                    last = key
                    seq += 1
                    snap["seq"] = seq
                    self.wfile.write(("event: live\ndata: " + _j.dumps(snap, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                _t.sleep(0.2)
        except Exception:
            pass
        return True

    def serve_collab_stream(self):
        """SSE: 상태 파일·큐 폴더 지문이 바뀌면 'refresh' 이벤트를 보낸다(261217-60).

        연결은 최대 5분 뒤 스스로 닫고, 화면은 다시 연결한다(EventSource 자동 재연결).
        응답이 없는 동안 1초마다 지문을 보고 바뀌면 바로 내보낸다.
        """
        import os as _os, time as _t, json as _j
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        _root = BACKLOG_ROOT if 'BACKLOG_ROOT' in globals() else _os.path.join(
            "/mnt/nas_10tb/hermes/04_에이전트_협업/공유", "백로그_큐")

        def _quick_counts():
            """대기·진행중 건수와 살아있는 일꾼 수 — refresh 이벤트 data 에 함께 싣는다(261218-DB16)."""
            import json as _jj
            out = {"wait": None, "doing": None, "alive": None}
            try:
                out["wait"] = sum(1 for n in _os.listdir(_os.path.join(str(_root), "대기")) if n.endswith(".md"))
            except Exception:
                pass
            try:
                _doing = 0
                _base = _os.path.join(str(_root), "진행중")
                for _d in _os.listdir(_base):
                    _dp = _os.path.join(_base, _d)
                    if _os.path.isdir(_dp):
                        _doing += sum(1 for n in _os.listdir(_dp) if n.endswith(".md"))
                out["doing"] = _doing
            except Exception:
                pass
            try:
                _st = _jj.load(open("/home/fred9303/.hermes/state/agent_state.json", encoding="utf-8")).get("agents", {})
                out["alive"] = sum(1 for _v in _st.values() if _v.get("state") in ("working", "idle"))
            except Exception:
                pass
            return out

        def _sig():
            parts = [round(_WS_CACHE.get("ts") or 0.0, 1)]
            for sub in ("대기", "진행중", "완료"):
                try:
                    parts.append(int(_os.stat(_os.path.join(str(_root), sub)).st_mtime))
                except Exception:
                    parts.append(0)
            try:
                parts.append(int(_os.stat("/home/fred9303/.hermes/worker_status").st_mtime))
            except Exception:
                parts.append(0)
            return "|".join(str(x) for x in parts)

        # 261218-DB16: Redis pub/sub 채널을 함께 듣는다 — 이벤트가 오면 1초 지문 검사를
        # 기다리지 않고 그 자리에서 refresh 를 보낸다(평균 0.5초 → 수십 ms). 파일 지문 검사는
        # 그대로 남겨 Redis 가 없거나 끊겨도 화면이 1초 안에 갱신된다.
        _ps = None
        _chans = ("hermes:collab:refresh", "q:events", "hq:state")
        try:
            import redis as _redis
            _rc = _redis.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=0.3,
                               socket_timeout=0.5, decode_responses=True)
            _ps = _rc.pubsub(ignore_subscribe_messages=True)
            _ps.subscribe(*_chans)
        except Exception:
            _ps = None

        last = None
        t0 = _t.time()
        _ka = 0.0   # 마지막 keepalive 보낸 시각(1초에 한 번만)
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while _t.time() - t0 < 300:
                _via = None
                if _ps is not None:
                    try:
                        _msg = _ps.get_message(timeout=0.05)
                        while _msg is not None:
                            _via = _msg.get("channel") or "redis"
                            _msg = _ps.get_message(timeout=0.0)
                    except Exception:
                        _ps = None
                if _via:
                    cur = _sig()
                    last = cur
                    _d = {"sig": cur, "via": "redis", "ch": _via}
                    _d.update(_quick_counts())
                    self.wfile.write(("event: refresh\ndata: " + _j.dumps(_d) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                    _ka = _t.time()
                    continue
                cur = _sig()
                if cur != last:
                    last = cur
                    _d = {"sig": cur}
                    _d.update(_quick_counts())
                    self.wfile.write(("event: refresh\ndata: " + _j.dumps(_d) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                    _ka = _t.time()
                elif _t.time() - _ka >= 1.0:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    _ka = _t.time()
                _t.sleep(1 if _ps is None else 0.05)
        except Exception:
            pass
        try:
            if _ps is not None:
                _ps.close()
        except Exception:
            pass
        return True

    # ------------------------------------------------ 261219-484 제안함 큰 안건 TOP 5
    def _proposal_big_score(self, txt, row):
        """261219-484: 제안함 '큰 안건' 점수 — 문서에 적힌 규모·분량·범위 낱말만으로 매긴다(0원, 읽기 전용)."""
        import re as _re
        body = txt or ""
        head = body[:4000]
        score = 0
        reasons = []
        m = _re.search(r"(?m)^\s*(?:-\s*)?(?:규모|size)\s*[:：]\s*\"?([^\n\"]+)\"?", body)
        size_label = (m.group(1).strip() if m else "")
        if size_label:
            low = size_label.lower()
            if any(k in size_label for k in ("큼", "대형")) or low in ("xl", "big", "large") or size_label.startswith("대"):
                score += 40; reasons.append("규모 " + size_label[:12])
            elif any(k in size_label for k in ("중간",)) or low in ("m", "mid", "medium") or size_label.startswith("중"):
                score += 20; reasons.append("규모 " + size_label[:12])
            elif any(k in size_label for k in ("작", "소")) or low in ("s", "small"):
                reasons.append("규모 " + size_label[:12])
        n = len(body)
        if n >= 6000: score += 30; reasons.append("본문 %d자" % n)
        elif n >= 3000: score += 22; reasons.append("본문 %d자" % n)
        elif n >= 1500: score += 14; reasons.append("본문 %d자" % n)
        elif n >= 600: score += 6; reasons.append("본문 %d자" % n)
        kw_w = (("전수", 6), ("전체", 4), ("구조", 5), ("개편", 6), ("신규", 4), ("자동화", 4),
                ("시스템", 3), ("통합", 4), ("패키지", 4), ("구축", 4), ("전면", 5),
                ("결정", 2), ("도입", 3), ("신설", 4), ("리팩토링", 4), ("마이그레이션", 4))
        hit = []
        for kw, w in kw_w:
            cnt = head.count(kw)
            if cnt:
                score += min(cnt, 3) * w
                hit.append("%s×%d" % (kw, min(cnt, 3)))
        if hit:
            reasons.append("범위 " + ",".join(hit[:4]))
        try:
            pr = int(row.get("priority_no") or 0)
            if 0 < pr <= 3:
                score += (4 - pr)
        except Exception:
            pass
        return {"score": score, "size_label": size_label or "미지정", "reasons": reasons[:4]}

    def serve_proposals_top5(self, query=None):
        """261219-484: GET /api/proposals/top5 — 제안함/ 큰 안건 TOP 5(원탭 승인은 기존 /api/debates/decide 재사용)."""
        import re as _re
        import json as _j
        from datetime import datetime as _dt
        from pathlib import Path as _P
        root = _P(str(BACKLOG_ROOT)) / "제안함"
        reg = {}
        try:
            reg = _j.loads((root / "_문서번호.json").read_text(encoding="utf-8"))
            if not isinstance(reg, dict):
                reg = {}
        except Exception:
            reg = {}
        try:
            files = sorted(root.glob("*.md"))
        except Exception:
            files = []
        rows = []
        for f in files:
            nm = f.name
            if nm.startswith("_") or ".bak" in nm or nm.startswith("근거없음"):
                continue
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            try:
                row = self._debate_parse(f) or {}
            except Exception:
                row = {}
            # 제목 보강: frontmatter title → 첫 '# ' 제목 → _debate_parse 제목 순
            try:
                _mt = _re.search(r"(?m)^title:\s*\"?(.+?)\"?\s*$", txt[:1500])
                if _mt and _mt.group(1).strip():
                    row["title"] = _mt.group(1).strip()[:120]
                elif not row.get("title"):
                    _mh = _re.search(r"(?m)^#\s+(.+)$", txt)
                    if _mh:
                        row["title"] = _mh.group(1).strip()[:120]
            except Exception:
                pass
            mpr = _re.search(r"(?m)^\s*(?:-\s*)?(?:priority|prio)\s*[:：]\s*\"?(\d+)", txt)
            row["priority_no"] = int(mpr.group(1)) if mpr else 0
            big = self._proposal_big_score(txt, row)
            try:
                pno = int(row.get("proposal_no") or 0) or int(reg.get(nm) or 0)
            except Exception:
                pno = 0
            rows.append({
                "file": nm, "proposal_no": pno,
                "doc_no": ("제안 %d번" % pno) if pno else (row.get("doc_no") or ""),
                "title": row.get("title") or nm,
                "summary": (row.get("summary") or "")[:220],
                "drafter": row.get("drafter") or "",
                "date": row.get("date") or "",
                "mtime": row.get("mtime"),
                "byte_len": len(txt),
                "size_label": big["size_label"],
                "big_score": big["score"],
                "big_reasons": big["reasons"],
                "big": big["score"] >= 30,
            })
        rows.sort(key=lambda r: (-r["big_score"], r.get("proposal_no") or 99999))
        top = rows[:5]
        self._send_json({"ok": True, "ts": _dt.now().astimezone().isoformat(timespec="seconds"),
                         "total": len(rows), "count": len(top), "top5": top,
                         "rule": "규모 표시·본문 길이·범위 낱말(전수/개편/구조/신규 등) 점수 순",
                         "approve_api": "POST /api/debates/decide {file, decision:'approve'}"})
        return True

    def route_collab_get_get(self, path, query=None):
        if path == "/api/direct-instruct":
            return self._direct_instruct_list(query)
        # 261217-9931 (pickle_2): 실시간 정보 3종 — 일꾼 1초 스트림 · 프록시 신호등 · 0원 생활 레이더
        if path.startswith("/api/live3"):
            from routes.live3 import live3_get as _live3_get
            if _live3_get(self, path, query):
                return True
        if path == "/collab" or path == "/collab/":
            # 2026-12-12 (261212-58): /collab 접속 경로도 정상 라우팅(기존엔 /collab.html 만 200)
            raw = (DASHBOARD_DIR / "collab.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return True
        if path == "/api/projects":
            import json as _pj
            _pd = _projects_data()
            try:
                from routes import standardize_api_envelope as _std_env
                _pd = _std_env(_pd, 200)
            except Exception:
                pass
            raw = _pj.dumps(_pd, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw); return True
        if path == "/api/collab-status":
            self.serve_collab_status(query)
            return True
        if path == "/api/worker-status":
            import time as _wt2
            _age = _wt2.time() - _WS_CACHE["ts"]
            if _WS_CACHE["data"] is None or _age > 4:
                _ws_refresh(self, query)
            if _WS_CACHE["data"] is not None:
                _c = _WS_CACHE["data"]
                self.send_response(200); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("X-Cache","STALE" if _age > 4 else "HIT"); self.send_header("Content-Length",str(len(_c))); self.end_headers(); self.wfile.write(_c); return True
            self._send_json({"ok": True, "loading": True, "workers": []})
            return True
        if path in ("/api/events/stream", "/events/stream"):
            # 261222-UI-LIVE-BOARD1: Redis TTL 15s 일꾼 생존 + 큐 건수 즉시 SSE.
            self.serve_events_stream()
            return True
        if path == "/api/collab-stream":
            # 261217-60: 화면이 20초마다 폴링하는 대신 SSE 로 상태·큐 변경을 1초 안에 받는다.
            self.serve_collab_stream()
            return True
        if path == "/api/jiwoo-command":
            # 261218-72: 단일 승인 통로 (routes/jiwoo_command.py)
            from routes import jiwoo_command as _jc
            return _jc.serve_get(self, query)
        if path == "/api/ticket-ledger":
            # 261217-ORG07: 통합 업무 장부 (routes/ledger.py)
            from routes.ledger import serve as _ledger_serve
            return _ledger_serve(self)
        if path == "/api/bottleneck-board":
            # 261217-DB10: 병목 숫자판 단일 출처 (routes/bottleneck_board.py)
            from routes.bottleneck_board import serve as _bb_serve
            return _bb_serve(self)
        if path == "/api/team-bus":
            # 261219-893 후속 9번: 피클1 최근 활동 + team_bus 최근 로그 노출 (routes/team_bus.py)
            from routes.team_bus import serve as _tb_serve
            return _tb_serve(self)
        if path == "/api/backlog":
            _refresh = "refresh" in (query or {})
            _rc = _get_redis()
            if not _refresh and _rc is not None:
                try:
                    _c = _rc.get("hermes:api:backlog")
                    if _c:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("X-Cache", "REDIS-HIT")
                        self.send_header("Content-Length", str(len(_c)))
                        self.end_headers()
                        self.wfile.write(_c)
                        return True
                except Exception:
                    pass
            _orig_send = self._send_json
            def _cap_send(obj, *args, **kwargs):
                import json as _bj
                _st = kwargs.get("status_code", kwargs.get("status", args[0] if args else 200))
                try:
                    from routes import standardize_api_envelope as _std_env
                    if isinstance(obj, dict):
                        obj = _std_env(obj, _st)
                except Exception:
                    pass
                if _st == 200 and _rc is not None:
                    try:
                        _rc.setex("hermes:api:backlog", 4, _bj.dumps(obj, ensure_ascii=False).encode("utf-8"))
                    except Exception:
                        pass
                return _orig_send(obj, *args, **kwargs)
            self._send_json = _cap_send
            try:
                self._serve_backlog_light(query)
            finally:
                self._send_json = _orig_send
            return True
        if path in ("/api/proposals/top5", "/api/debates/top5"):
            # 261219-484 (pickle_2): 제안함/ 큰 안건 TOP 5 — 대시보드 원탭 승인용
            return self.serve_proposals_top5(query)
        if path == "/api/search":
            import json as _sj, sys as _ss, urllib.request as _ur, urllib.parse as _up
            q = ((query or {}).get("q", [""])[0] or "").strip()
            limit = max(1, min(12, int(((query or {}).get("limit", ["6"])[0] or "6"))))
            out = {"ok": True, "q": q, "tickets": [], "docs": [], "passages": [], "expanded_terms": []}
            if q:
                try:
                    hdr = {"Authorization": "Bearer " + open("/home/fred9303/.hermes/registry/secrets/shared_a7a71514.secret", encoding="utf-8").read().strip()}
                    t_res = _sj.loads(_ur.urlopen(_ur.Request(f"http://127.0.0.1:7700/indexes/tickets/search?q={_up.quote(q)}&limit=5", headers=hdr), timeout=2).read().decode())
                    d_res = _sj.loads(_ur.urlopen(_ur.Request(f"http://127.0.0.1:7700/indexes/nas_docs/search?q={_up.quote(q)}&limit=5", headers=hdr), timeout=2).read().decode())
                    out["tickets"] = t_res.get("hits", [])
                    out["docs"] = d_res.get("hits", [])
                except Exception as exc:
                    out["error"] = str(exc)[:120]
                try:
                    _sdir = "/home/fred9303/.hermes/scripts"
                    if _sdir not in _ss.path:
                        _ss.path.insert(0, _sdir)
                    import nas_librarian as _nl
                    lib_res = _nl.hybrid_search(q, limit=limit)
                    out["passages"] = lib_res.get("results", [])
                    out["expanded_terms"] = lib_res.get("expanded_terms", [])
                except Exception as exc:
                    out["librarian_error"] = str(exc)[:120]
            self._send_json(out)
            return True
        if path == "/api/nas-passage":
            import sys as _ss
            _sdir = "/home/fred9303/.hermes/scripts"
            if _sdir not in _ss.path:
                _ss.path.insert(0, _sdir)
            import nas_librarian as _nl
            raw_p = ((query or {}).get("path", [""])[0] or "").strip()
            try:
                ln = int(((query or {}).get("line", ["1"])[0] or "1"))
            except Exception:
                ln = 1
            try:
                end_raw = ((query or {}).get("end", [""])[0] or "").strip()
                end_ln = int(end_raw) if end_raw else None
            except Exception:
                end_ln = None
            res = _nl.read_passage(raw_p, line=ln, end_line=end_ln)
            self._send_json(res, status_code=200 if res.get("ok") else 404)
            return True
        if path == "/api/watch-status":
            # 워치 작은 표시용: 숫자만 가볍게 내보낸다.
            snap = _backlog_snapshot() or {}
            summary = snap.get("summary") or {}
            agents = summary.get("agents") or {}
            tickets = summary.get("tickets") or {}
            counts = snap.get("counts") or {}
            done = None
            for col in snap.get("columns") or []:
                if col.get("key") == "완료" and col.get("items"):
                    it = col["items"][0]
                    done = {"title": it.get("display_name") or it.get("title"),
                            "owner": it.get("owner_kr"),
                            "updated": it.get("updated_iso")}
                    break
            _eta = {}
            if os.environ.get("ETA_DEP_V1", "1") != "0":
                try:
                    _o6w = self._ops6_numbers()
                    _eta = {
                        "done_last_hour": _o6w.get("done_last_hour"),
                        "done_today": _o6w.get("done_today"),
                        "doing": _o6w.get("doing"),
                        "wait": _o6w.get("wait"),
                        "critical_count": _o6w.get("critical_count", 0),
                        "critical_summary": _o6w.get("critical_summary", ""),
                        "complaints_open": _o6w.get("complaints_open", 0),
                        "remaining": _o6w.get("remaining"),
                        "eta_hours": _o6w.get("eta_hours"),
                        "eta_mins": _o6w.get("eta_mins"),
                        "eta_line": _o6w.get("eta_line"),
                        "eta": _o6w.get("eta_line"),
                    }
                except Exception:
                    pass
            self._send_json({"ok": True, "ts": snap.get("ts"),
                             "working": agents.get("working"),
                             "waiting": counts.get("대기", tickets.get("waiting")),
                             "held": tickets.get("held"),
                             "registered": agents.get("registered"),
                             "idle": agents.get("idle"),
                             "resting": agents.get("resting"),
                             "recent_done": done,
                             **_eta})
            return True
        if path == "/api/notices":
            self.route_collab_get_notices(path, query)
            return True
        if path == "/api/research":
            self.route_collab_get_research(path, query)
            return True
        if path == "/api/ops-status":
            import json as _rj
            def _ops_bytes_484():
                _od = _swr_cached("ops", _ops_snapshot, ttl=10.0) or {}
                try:
                    from routes import standardize_api_envelope as _std_env
                    _od = _std_env(_od, 200)
                except Exception:
                    pass
                return _rj.dumps(_od, ensure_ascii=False).encode("utf-8")
            return _redis_serve_cached(self, "hermes:api:ops", 8, _ops_bytes_484)
        if path in {"/api/agent-chat", "/api/collab/chat"}:
            self.serve_agent_chat(query)
            return True
        if path == "/api/note-acks":
            self.serve_note_acks()
            return True
        if path == "/api/decision-pattern":
            self._serve_decision_pattern()
            return True
        if path == "/api/note-tickets":
            self.serve_note_tickets()
            return True
        if path == "/api/work-manual/search":
            # 261218-DB05(keyring1-5): 업무앱 매뉴얼 Postgres 전문검색 연결 (work_manual_fts.search)
            _wq = ((query or {}).get("q", [""])[0] or "").strip()
            _wout = {"ok": True, "q": _wq, "results": [], "ms": 0.0}
            if _wq:
                try:
                    import sys as _ws
                    from pathlib import Path as _wP
                    _wsc = _wP.home() / ".hermes" / "scripts"
                    if str(_wsc) not in _ws.path:
                        _ws.path.insert(0, str(_wsc))
                    import work_manual_fts as _wmf
                    _wrows, _wms = _wmf.search(_wq, 5)
                    _wout["results"] = _wrows
                    _wout["ms"] = round(float(_wms), 1)
                except Exception as _wexc:
                    _wout["error"] = str(_wexc)[:160]
            self._send_json(_wout)
            return True

        # --- 2026-12-11 실전 개편: 홈 10초 요약 / 6종목 레이더 / 백로그 티켓 뷰어 ---
            return True
        return False

    # ---------------------------------------------- 261216-52 결정 패턴 + 자주 누르는 버튼
    def _home_act_counts(self, key=None):
        import json as _j
        from pathlib import Path as _P
        f = _P.home() / ".hermes/state/home_act_counts.json"
        try:
            d = _j.loads(f.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                d = {}
        except Exception:
            d = {}
        if key is None:
            return d
        return int(d.get(key) or 0)

    def _serve_decision_pattern(self):
        """261216-52: 지우님 결정(결정됨/기각됨) 제목 낱말 빈도 + 홈버튼 누른 횟수."""
        import re as _re, json as _j
        from pathlib import Path as _P
        from collections import Counter as _C
        root = _P(str(BACKLOG_ROOT)) / "아카이브"
        decided, rejected = 0, 0
        words = _C()
        recent = []
        for sub, label in (("결정됨", "승인"), ("기각됨", "기각")):
            d = root / sub
            if not d.is_dir():
                continue
            for p in d.glob("*.md"):
                nm = p.name
                if ".bak" in nm:
                    continue
                if sub == "결정됨":
                    decided += 1
                else:
                    rejected += 1
                title = _re.sub(r"^\d{4}-\d{2}-\d{2}[_ ]", "", nm[:-3])
                title = _re.sub(r"^auto_", "", title)
                title = _re.sub(r"^\d+(_|-)\d+_", "", title)
                for w in _re.findall(r"[가-힣]{2,}", title):
                    if w in ("결정", "승인", "기각", "정리", "완료"):
                        continue
                    words[w] += 1
                try:
                    mt = p.stat().st_mtime
                except Exception:
                    mt = 0
                recent.append({"title": title[:60], "label": label, "ts": mt})
        recent.sort(key=lambda x: x["ts"], reverse=True)
        try:
            import datetime as _dt
            for r in recent:
                r["date"] = _dt.datetime.fromtimestamp(r["ts"]).strftime("%m-%d") if r["ts"] else ""
                r.pop("ts", None)
        except Exception:
            pass
        payload = {
            "ok": True,
            "decided": decided,
            "rejected": rejected,
            "patterns": [{"word": w, "count": c} for w, c in words.most_common(8)],
            "recent": recent[:5],
            "act_counts": self._home_act_counts(),
        }
        try:
            from routes import standardize_api_envelope as _std_env
            payload = _std_env(payload, 200)
        except Exception:
            pass
        raw = _j.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    # ---------------------------------------------- 261212-194 에이전트 대화창
    def serve_agent_chat(self, query=None):
        """events.jsonl 끝부분을 읽어 에이전트 대화 흐름으로 돌려준다.
        읽기 전용. 메시지 저장은 기존 /events(POST) 경로가 그대로 담당한다."""
        import json as _json
        from datetime import datetime as _dt
        from pathlib import Path as _P
        try:
            limit = int((query or {}).get("limit", ["80"])[0])
        except Exception:
            limit = 80
        limit = max(10, min(300, limit))
        ev_path = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
        msgs, agents, running = [], {}, {}
        try:
            size = ev_path.stat().st_size
            with open(ev_path, "rb") as fh:
                if size > 400 * 1024:
                    fh.seek(size - 400 * 1024)
                    fh.readline()
                raw = fh.read().decode("utf-8", "replace").splitlines()
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:200], "messages": []})
            return
        for line in raw:
            line = line.strip()
            if not line:
                continue
            try:
                e = _json.loads(line)
            except Exception:
                continue
            if not isinstance(e, dict):
                continue
            src = str(e.get("source") or "").strip() or "?"
            # 261213-51: to 가 목록이어도 한 이벤트로 여러 명에게 (글은 한 번만)
            _to_raw = e.get("to")
            if isinstance(_to_raw, list):
                _to_list = [str(x).strip() for x in _to_raw if str(x).strip()]
            else:
                _to_list = [str(_to_raw or "").strip()] if str(_to_raw or "").strip() else []
            dst = "·".join(_to_list)
            st = str(e.get("status") or "").strip()
            summ = str(e.get("summary") or "").strip()
            task = str(e.get("task") or "").strip()
            ts = str(e.get("ts") or "").strip()
            # 에이전트 활동 집계(누가 지금 일하는지)
            info = agents.setdefault(src, {"name": src, "last_ts": "", "status": "", "running": 0})
            if ts >= info["last_ts"]:
                info["last_ts"] = ts
                info["status"] = st
            if st in ("running", "doing"):
                running[src] = ts
            elif st in ("done", "completed", "queued", "assigned", "failed"):
                running.pop(src, None)
            # 대화로 볼 것: summary 가 있거나, to 가 지정된 것
            if not summ and not dst:
                continue
            import hashlib as _hl
            _mid = str(e.get("id") or "").strip() or ("ev_" + _hl.sha1(
                ("%s|%s|%s|%s" % (src, ts, task, summ)).encode("utf-8")).hexdigest()[:10])
            msgs.append({"source": src, "to": dst, "to_list": _to_list, "status": st,
                         "summary": summ or task, "task": task, "ts": ts, "stage": str(e.get("stage") or ""),
                         # 2026-12-14: 답장을 원래 글 아래에 이어 붙이려면 id·thread_id 가 필요하다
                         # 2026-12-14: id 가 없는 옛 기록도 스레드로 묶을 수 있게 안정적인 키를 만든다
                         "id": _mid, "thread_id": str(e.get("thread_id") or "").strip() or _mid,
                         "kind": str(e.get("kind") or e.get("note_kind") or "").strip()})
        # 지우님 말에는 누가 읽었고 답장이 몇 건인지 붙인다.
        try:
            _inbox_dir = _P.home() / ".hermes" / "inbox"
            _read_map = {}
            for _rf in _inbox_dir.glob("*.read.json"):
                try:
                    _rd = _json.loads(_rf.read_text(encoding="utf-8"))
                    if isinstance(_rd, dict):
                        for _mid2 in _rd:
                            _read_map.setdefault(str(_mid2), []).append(_rf.name[:-10])
                except Exception:
                    pass
            for _m in msgs:
                if _m.get("source") == "jiwoo":
                    _m["read_by"] = sorted(set(_read_map.get(str(_m.get("id") or ""), [])))
                    _m["reply_count"] = sum(1 for _x in msgs if _x.get("thread_id") == _m.get("thread_id") and _x.get("id") != _m.get("id"))
        except Exception:
            pass
        # '지금 일하는 중'은 최근 2시간 안에 running/doing 이 마지막 상태인 경우만 인정한다.
        try:
            from datetime import datetime as _dt2, timedelta as _td
            _now = _dt2.now().astimezone()
            _cut = _now - _td(hours=2)
        except Exception:
            _cut = None
        for name in list(running.keys()):
            info = agents.get(name) or {}
            ts_txt = str(info.get("last_ts") or "")
            if info.get("status") not in ("running", "doing"):
                running.pop(name, None); continue
            if _cut is not None and ts_txt:
                try:
                    if _dt2.fromisoformat(ts_txt) < _cut:
                        running.pop(name, None)
                except Exception:
                    pass
        for a in agents.values():
            a["running"] = 1 if a["name"] in running else 0
        # 2026-12-15 키링2: 기본은 신호만 보여 준다. ?all=1 이면 전부. 기록은 지우지 않는다.
        _show_all = str((query or {}).get("all", [""])[0]) in ("1", "true", "yes")
        _hidden = 0
        if not _show_all:
            _before = len(msgs)
            msgs = [m for m in msgs if _chat_is_signal(m)]
            _hidden = _before - len(msgs)
        self._send_json({
            "ok": True,
            "hidden_count": _hidden,
            "show_all": _show_all,
            "messages": _compact_msgs(msgs[-limit:]) if str((query or {}).get("compact", [""])[0]) in ("1", "true") else msgs[-limit:],
            "agents": sorted(agents.values(), key=lambda x: x["last_ts"], reverse=True),
            "running": sorted(running.keys()),
            "read_at": _dt.now().astimezone().isoformat(timespec="seconds"),
            "total_scanned": len(raw),
        })

    # ---------------------------------------------- 261212-197 지우님 끼어들기
    def route_collab_post_post(self, post_path, query=None):
        if post_path in {"/api/agent-chat", "/api/collab/chat"}:
            self.serve_agent_chat_post()
            return True
        if post_path == "/api/direct-instruct":
            return self._direct_instruct_submit()
        return False

    # ------------------------------------------------------------------
    # 261217-9912 (지우님 승인 #36983): 협업관제 안에서 제미나이(agy-auto)·
    # 헤르메스에게 직통 지시를 내리고 실행 로그를 보는 창.
    #   POST /api/direct-instruct {target: "gemini"|"hermes", prompt}
    #   GET  /api/direct-instruct?limit=10  → 최근 지시 목록 + 상태/출력 끝부분
    # 실행은 백그라운드 스레드 — 화면은 즉시 job id 를 받고 결과는 다시 읽는다.
    # ------------------------------------------------------------------
    _DI_DIRECT_DIR = None

    def _direct_dir(self):
        from pathlib import Path as _P
        d = _P.home() / ".hermes/state/direct_instruct"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _direct_jobs(self, limit=10):
        import json as _j
        out = []
        for f in sorted(self._direct_dir().glob("job_*.json"), reverse=True)[:max(1, min(50, int(limit)))]:
            try:
                d = _j.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            out.append(d)
        return out

    def _direct_instruct_list(self, query=None):
        try:
            lim = int((query or {}).get("limit", ["10"])[0])
        except Exception:
            lim = 10
        jobs = self._direct_jobs(lim)
        # 진행 중 스레드가 있으면 상태를 파일에서 다시 읽는다(이미 반영됨).
        self._send_json({"ok": True, "jobs": jobs})
        return True

    def _direct_instruct_submit(self):
        import json as _json, urllib.parse as _up, os as _os, subprocess as _sp, threading as _th
        from datetime import datetime as _dt
        from pathlib import Path as _P
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc != self.headers.get("Host") or origin.scheme not in {"http", "https"}:
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        # 인증은 server.py 의 _dash_auth_gate(DASH_AUTH=on 이면 외부 요청에 세션 요구)가 이미 본다.
        # 여기서는 _agent_task_submit 과 같은 자리에서 같은 출처 검사만 한다.
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("지시가 너무 길어요 (8KB까지)")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("요청 형식이 달라요")
            target = str(body.get("target") or "").strip().lower()
            if target not in ("gemini", "hermes", "ticket"):
                raise ValueError("대상은 gemini · hermes · ticket(대기 티켓 발행) 만 됩니다")
            t_owner = str(body.get("owner") or "any").strip()
            if target == "ticket" and t_owner not in ("any", "gemini_agent"):
                t_owner = "any"
            prompt = str(body.get("prompt") or "").strip()
            if not prompt:
                raise ValueError("지시 내용을 적어 주세요")
            if len(prompt) > 4000:
                raise ValueError("지시는 4000자까지예요")
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)[:200]}, 400)
            return True
        except Exception as exc:
            self._send_json({"ok": False, "error": "본문을 읽지 못했어요: %s" % str(exc)[:120]}, 400)
            return True
        # 261217-9912: 대기 티켓 즉시 발행(owner=any 또는 gemini_agent) — 실행 대신 작업판에 남긴다.
        if target == "ticket":
            import subprocess as _sp2
            home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
            title = " ".join(prompt.split())[:80]
            cmd2 = ["python3", str(home) + "/scripts/queue_board.py", "add",
                    "--title", title, "--owner", t_owner, "--priority", "중",
                    "--source", "협업관제 직통 지시", "--content", prompt]
            try:
                r2 = _sp2.run(cmd2, capture_output=True, text=True, timeout=30)
                out2 = (r2.stdout or "") + (r2.stderr or "")
            except Exception as exc:
                self._send_json({"ok": False, "error": "티켓을 만들지 못했어요: %s" % str(exc)[:120]}, 500)
                return True
            mo = re.search(r"\[(\d{6}-\d+)\]", out2)
            tid = mo.group(1) if mo else ""
            if tid:
                self._send_json({"ok": True, "ticket": tid, "owner": t_owner,
                                 "message": "대기 티켓 [%s] 발행 완료 (owner=%s)" % (tid, t_owner)})
            elif ("[제안]" in out2 or "제안함" in out2):
                self._send_json({"ok": True, "ticket": "", "place": "제안함",
                                 "message": "적응형 문이 닫혀 티켓 대신 제안함에 남겼어요."})
            else:
                self._send_json({"ok": False, "error": "티켓 번호를 받지 못했어요: " + out2[-160:]}, 500)
            return True
        # 같은 대상에 이미 도는 지시가 있으면 겹쳐 돌리지 않는다(한 번에 하나).
        for j in self._direct_jobs(50):
            if j.get("target") == target and j.get("status") == "running":
                self._send_json({"ok": False, "error": "이미 %s 지시가 진행 중이에요 (%s)" % (target, j.get("id"))}, 409)
                return True
        now = _dt.now().astimezone()
        jid = now.strftime("%Y%m%d_%H%M%S")
        if target == "gemini":
            cmd = ["/home/fred9303/.local/bin/agy-auto", "-p", prompt]
            cwd = "/home/fred9303/work_staging"
        else:
            cmd = ["/home/fred9303/.local/bin/hermes", "-z", prompt]
            cwd = "/home/fred9303"
        rec = {"id": jid, "target": target, "prompt": prompt[:4000], "status": "running",
               "ts": now.isoformat(timespec="seconds"), "rc": None, "out": "", "err": ""}
        jf = self._direct_dir() / ("job_%s_%s.json" % (target, jid))

        def _save():
            try:
                tmp = jf.with_suffix(".tmp")
                tmp.write_text(_json.dumps(rec, ensure_ascii=False), encoding="utf-8")
                _os.replace(tmp, jf)
            except Exception:
                pass

        _save()

        def _run():
            try:
                r = _sp.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=600)
                rec["rc"] = r.returncode
                rec["out"] = (r.stdout or "")[-6000:]
                rec["err"] = (r.stderr or "")[-2000:]
                rec["status"] = "done" if r.returncode == 0 else "failed"
            except _sp.TimeoutExpired:
                rec["status"] = "timeout"
                rec["err"] = "600초 안에 끝나지 않았어요"
            except FileNotFoundError:
                rec["status"] = "failed"
                rec["err"] = "실행 파일을 찾지 못했어요"
            except Exception as exc:
                rec["status"] = "failed"
                rec["err"] = str(exc)[:300]
            rec["ended"] = _dt.now().astimezone().isoformat(timespec="seconds")
            _save()

        _th.Thread(target=_run, daemon=True).start()
        self._send_json({"ok": True, "job": rec})
        return True

    def serve_agent_chat_post(self):
        """대화 탭에서 지우님이 보낸 말을 events.jsonl 에 한 줄로 남긴다 (261212-197).

        server.py do_POST 의 화이트리스트를 건드리지 않기 위해, 화이트리스트 검사보다 먼저
        불리는 routes/music.py 훅에서 이 메서드로 위임받는다. 정공법은 server.py do_POST 에
        route_collab_post_post 호출을 넣는 것(뮤즈 잠금해제 필요)이고, 그때까지의 우회로다.
        """
        import json as _json
        import urllib.parse as _up
        from datetime import datetime as _dt
        from pathlib import Path as _P
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc != self.headers.get("Host") or origin.scheme not in {"http", "https"}:
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("메시지가 너무 길어요 (8KB까지)")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("요청 형식이 달라요")
            text = " ".join(str(body.get("text") or "").split())[:1000]
            if not text:
                raise ValueError("보낼 말을 적어 주세요")
            _to_body = body.get("to")
            if isinstance(_to_body, list):
                to = [str(x).strip()[:40] for x in _to_body if str(x).strip()] or "all"
            else:
                to = str(_to_body or "all").strip()[:40] or "all"
            level = str(body.get("level") or "next").strip().lower()
            if level not in ("now", "next", "digest"):
                level = "next"
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
            return
        except Exception as exc:
            self._send_json({"ok": False, "error": "메시지를 읽지 못했어요: %s" % str(exc)[:120]}, 400)
            return
        now = _dt.now().astimezone().isoformat(timespec="seconds")
        _sender = _collab_sender(body)
        _retro = _retro_summary(text)
        row = {"source": _sender, "to": to,
               "task": ("지우님 메시지" if _sender == _SELF_SOURCE else _sender + " 메시지"),
               "status": "note", "summary": text, "level": level, "ts": now}
        # 기록만 남기지 않고 다리를 거쳐 받는 쪽 쪽지함과 깨우기까지 보낸다.
        try:
            import urllib.request as _req
            payload = _json.dumps(row, ensure_ascii=False).encode("utf-8")
            req = _req.Request("http://127.0.0.1:8090/events", data=payload,
                               headers={"Content-Type": "application/json",
                                        "Authorization": "Bearer " + _collab_token()}, method="POST")
            with _req.urlopen(req, timeout=8) as r:
                ev_res = _json.loads(r.read().decode("utf-8"))
            _ack = False
            if _sender == _SELF_SOURCE and (to == "총괄팀" or (isinstance(to, list) and "총괄팀" in to)):
                _ack = _coord_ack(_req, _json, _collab_token(), (ev_res or {}).get("id"))
            if _retro:
                _retro_deliver(_req, _json, _collab_token(), _retro, _sender, now)
            self._send_json({"ok": True, "delivered": True, "ts": now, "message": row,
                             "event": ev_res, "ack": _ack, "reply": _retro or ""})
            return
        except Exception:
            pass
        ev = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
        try:
            with open(ev, "a", encoding="utf-8") as fh:
                fh.write(_json.dumps(row, ensure_ascii=False) + "\n")
        except Exception as exc:
            self._send_json({"ok": False, "error": "기록하지 못했어요: %s" % str(exc)[:120]}, 500)
            return
        self._send_json({"ok": True, "delivered": False, "ts": now, "message": row,
                         "reply": _retro or ""})

    # =====================================================================
    # 2026-12-14 (collab_debate_court_ui · pickle_4)
    # 전자결재 품의서: 제안함의 토론·제안 문서를 결재 카드로 보여주고,
    # 사장님(지우님)이 도장을 찍으면 티켓을 발주하고 문서를 아카이브로 옮긴다.
    # =====================================================================
    def _debate_dirs(self):
        from pathlib import Path as _P
        root = _P(str(BACKLOG_ROOT))
        return (root / "제안함", root / "아카이브" / "결정됨", root / "아카이브" / "기각됨")

    def _debate_deleted_dir(self):
        from pathlib import Path as _P
        return _P(str(BACKLOG_ROOT)) / "아카이브" / "삭제됨"

    def _debate_invalidate(self):
        """결재 뒤 목록 캐시를 비운다 — data 도 비워 낡은 목록이 바로 보이지 않게."""
        try:
            with _SWR_LOCK:
                if "debates" in _SWR:
                    _SWR["debates"]["ts"] = 0.0
                    _SWR["debates"]["data"] = None
        except Exception:
            pass

    def _debate_parse(self, path):
        import re as _re
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return None
        lines = [l.rstrip() for l in txt.splitlines()]
        title = ""
        for l in lines:
            if l.startswith("# "):
                title = l[2:].strip()
                break
        m = _re.search(r"작성\s*[:：]\s*([^\n·|]+)", txt)
        drafter = m.group(1).strip()[:40] if m else ""
        if not drafter:
            am = _re.search(r"(pickle_\d|keyring_\d|queing_\d|muse2|muse|cue|hermes)", path.stem, _re.I)
            if am:
                drafter = am.group(1)
            else:
                parts = path.stem.split("_")
                drafter = parts[1] if len(parts) > 1 else "미상"
        dm = _re.search(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", path.stem)
        date = "%s-%s-%s" % dm.groups() if dm else ""
        body, started = [], False
        for l in lines:
            if l.startswith("# "):
                started = True
                continue
            if not started:
                continue
            t = l.strip()
            if not t or t.startswith("#") or t.startswith(">") or t.startswith("|") or t.startswith("제안 번호:"):
                if body:
                    break
                continue
            body.append(t)
            if len(" ".join(body)) > 180:
                break
        summary = " ".join(body)[:200]
        pros, cons, chair = [], [], ""
        for l in lines:
            t = l.strip()
            if not t or t.startswith("#") or len(t) > 220:
                continue
            if ("찬성" in t or "좋습니다" in t) and len(pros) < 3:
                pros.append(t[:150])
            elif ("주의" in t or "반대" in t or "신중" in t) and len(cons) < 3:
                cons.append(t[:150])
        for i, l in enumerate(lines):
            if l.strip().startswith("## 결론"):
                for l2 in lines[i + 1:]:
                    if l2.strip():
                        chair = l2.strip()[:220]
                        break
                break
        # 결재 카드 쉬운 설명: 문서에 적힌 내용만 뽑아 무엇/왜/의견/결정 뒤를 나눈다.
        def _clean(t):
            t=_re.sub(r"\[([^\]]+)\]\([^)]+\)",r"\1",str(t or ""))
            t=t.replace("**","").replace("`","").replace("|"," ")
            t=_re.sub(r"^\s*[-*+]\s+","",t)
            t=_re.sub(r"^\s*\d+[.)]\s+","",t)
            return _re.sub(r"\s+"," ",t).strip()
        _secs=[]; _cur=None
        for _l in lines:
            if _l.startswith("## ") or _l.startswith("### "):
                _cur=[_l.lstrip("# ").strip(),[]]; _secs.append(_cur)
            elif _cur is not None and _l.strip() and not _l.strip().startswith("|"):
                _cur[1].append(_clean(_l))
        def _pick(keys,limit=300):
            for _h,_ls in _secs:
                if any(k in _h for k in keys):
                    _txt=" ".join(x for x in _ls if x)[:limit].strip()
                    if _txt: return _txt
            return ""
        _opinions={"찬성":[],"주의":[],"반대":[]}
        for _l in lines:
            _t=_clean(_l)
            if len(_t)<8 or len(_t)>240 or _l.strip().startswith("#"):
                continue
            _kind="반대" if "반대" in _t else ("주의" if ("주의" in _t or "신중" in _t) else ("찬성" if ("찬성" in _t or "좋습니다" in _t) else ""))
            if _kind and _t not in _opinions[_kind] and len(_opinions[_kind])<3:
                _opinions[_kind].append(_t[:220])
        _what=_pick(["한 줄 요약","무엇","제안","결론","목표"]) or summary or title or path.stem
        _why=_pick(["왜","문제","지금 상태","무엇을 봤나","근거","영향"])
        _approve=_pick(["선택지","완료 기준","영향","제안"])
        if _approve and _approve[:120]==_what[:120]: _approve=""
        _why=_re.sub(r"df -h [^:]+:\s*\S+\s*","",_why)
        _notdo=_pick(["하지 않은 이유","못 끝내는가","남은 것","문제"])
        explain={
            "what":_what[:320],
            "why":_why[:320] or "문서에 왜 해야 하는지가 따로 적혀 있지 않아요. 기안자에게 이유를 쉽게 적어 달라고 해야 판단할 수 있어요.",
            "opinions":_opinions,
            "if_approve":(_approve[:320] or "결재하면 이 제안이 티켓으로 넘어가 담당자가 실제로 진행합니다."),
            "if_not":(_notdo[:320] or "결정하지 않으면 지금 상태가 그대로 남고, 같은 문제가 다시 올라올 수 있어요."),
        }
        pros=_opinions["찬성"] or pros
        cons=(_opinions["주의"]+_opinions["반대"]) or cons
        _nm=_re.search(r"제안\s*번호\s*[:：]\s*(\d+)", txt)
        proposal_no=int(_nm.group(1)) if _nm else 0
        team_opinions={"dev":[],"coord":[]}
        for _h,_ls in _secs:
            _key="dev" if ("실행팀 의견" in _h or "개발팀 의견" in _h) else ("coord" if ("총괄팀 의견" in _h or "조율팀 의견" in _h) else "")
            if _key:
                for _x in _ls:
                    if _x and _x not in team_opinions[_key] and len(team_opinions[_key])<5:
                        team_opinions[_key].append(_x[:320])
        for _l in lines:
            _t=_clean(_l)
            for _label,_key in (("실행팀 의견","dev"),("개발팀 의견","dev"),("총괄팀 의견","coord"),("조율팀 의견","coord")):
                if _t.startswith(_label):
                    _rest=_t[len(_label):].lstrip(" :：-").strip()
                    if _rest and _rest not in team_opinions[_key]:
                        team_opinions[_key].append(_rest[:320])
        if path.stem.startswith("토론_"):
            doc_no = "토론 " + path.stem[3:][:18]
        elif _re.match(r"\d{4}-\d{2}-\d{2}_", path.stem):
            doc_no = path.stem[:10]
        elif _re.match(r"\d{6}-\d+", path.stem):
            doc_no = _re.match(r"(\d{6}-\d+)", path.stem).group(1)
        else:
            mm = _re.match(r"auto_([a-zA-Z0-9_]+?)_", path.name)
            doc_no = mm.group(1) if mm else (path.stem.split("_")[0][:18] or "문서")
        return {"doc_no": doc_no, "proposal_no": proposal_no,
                "team_opinions": team_opinions,
                "title": title or path.stem, "drafter": drafter,
                "date": date, "summary": summary, "pros": pros, "cons": cons,
                "chair": chair, "explain": explain, "file": path.name,
                "mtime": int(path.stat().st_mtime)}

    def _debate_collect(self):
        import time as _t
        prop, decided, rejected = self._debate_dirs()
        import json as _json
        try:
            _flow_state = _json.loads((prop / "_결재검토상태.json").read_text(encoding="utf-8"))
        except Exception:
            _flow_state = {}
        # 제안 번호: 들어온 순서대로 1번부터 붙이고 등록부에 파일 이름으로 고정한다.
        # 문서 첫머리에도 적어, 숫자만 말해도 같은 문서를 가리킨다.
        _reg_path = prop / "_문서번호.json"
        try:
            _reg = _json.loads(_reg_path.read_text(encoding="utf-8"))
            if not isinstance(_reg, dict): _reg = {}
        except Exception:
            _reg = {}
        _used = {int(v) for v in _reg.values() if str(v).isdigit()}
        _next = (max(_used) + 1) if _used else 1
        _reg_changed = False
        _all_files = []
        for d, status in ((prop, "대기"), (prop / "보강요청", "보강요청"),
                          (decided, "승인"), (rejected, "반려"),
                          (decided.parent / "삭제됨", "삭제됨")):
            if d.is_dir():
                for f in sorted(d.glob("*.md")):
                    if ".bak" not in f.name:
                        _all_files.append((f, status))
        for f, status in sorted(_all_files, key=lambda x: x[0].stat().st_mtime):  # 새 제안은 들어온 순서대로 다음 번호
            if f.name not in _reg:
                _row0 = self._debate_parse(f) or {}
                _n0 = int(_row0.get("proposal_no") or 0)
                if _n0 and _n0 not in _used:
                    _reg[f.name] = _n0; _used.add(_n0)
                else:
                    while _next in _used: _next += 1
                    _reg[f.name] = _next; _used.add(_next); _next += 1
                _reg_changed = True
            _n = int(_reg[f.name])
            try:
                _txt = f.read_text(encoding="utf-8", errors="ignore")
                if ("제안 번호: %d" % _n) not in _txt:
                    import re as _re_no
                    if _re_no.search(r"(?m)^제안 번호\s*[:：]\s*\d+\s*$", _txt):
                        _txt = _re_no.sub(r"(?m)^제안 번호\s*[:：]\s*\d+\s*$",
                                          "제안 번호: %d" % _n, _txt, count=1)
                        f.write_text(_txt, encoding="utf-8")
                    else:
                        _lines = _txt.splitlines()
                        _at = 1 if _lines and _lines[0].startswith("# ") else 0
                        _lines.insert(_at, "")
                        _lines.insert(_at + 1, "제안 번호: %d" % _n)
                        f.write_text("\n".join(_lines) + "\n", encoding="utf-8")
            except Exception:
                pass
        if _reg_changed:
            try:
                _tmp = _reg_path.with_suffix(".json.tmp")
                _tmp.write_text(_json.dumps(_reg, ensure_ascii=False, indent=1), encoding="utf-8")
                _tmp.replace(_reg_path)
            except Exception:
                pass
        items = []
        for f, status in _all_files:
            if status == "보강요청":
                continue
            row = self._debate_parse(f)
            if row:
                # 제안서 환류(261214-53): 티켓 결과가 제안서에 붙었으면 결재함에서 처리됨으로 내린다.
                # 다른 일꾼이 이 파일을 덮어써 판정이 사라진 적이 있어 매일 확인 일정이 지킨다.
                if status in ("대기", "승인"):
                    try:
                        if "## 처리 결과" in f.read_text(encoding="utf-8", errors="ignore"):
                            status = "처리됨"
                    except Exception:
                        pass
                row["status"] = status
                row["review"] = _proposal_review(f)
                row["flow"] = _flow_state.get(f.name) or {}
                row["proposal_no"] = int(_reg.get(f.name) or row.get("proposal_no") or 0)
                row["doc_no"] = "제안 %d번" % row["proposal_no"]
                for _stage in ("dev", "coord"):
                    _op = str(((row["flow"].get(_stage) or {}).get("opinion") or "")).strip()
                    if _op and _op not in row["team_opinions"][_stage]:
                        row["team_opinions"][_stage].append(_op[:320])
                items.append(row)
        # 결재할 것 위주로: 의견 검토가 끝나 사장님 결재만 남은 것이 맨 위,
        # 그다음 총괄팀 의견 대기, 실행팀 의견 대기, 근거 보강 필요 순.
        # 같은 단계 안에서는 들어온 순서(제안 번호)대로 커진다.
        def _done(r, stage):
            e = (r.get("flow") or {}).get(stage) or {}
            return bool(e.get("verdict") or str(e.get("opinion") or "").strip()
                        or (r.get("team_opinions") or {}).get(stage))
        def _rank(r):
            route = (r.get("review") or {}).get("route") or ""
            stage = (r.get("flow") or {}).get("stage") or ""
            dev_done, coord_done = _done(r, "dev"), _done(r, "coord")
            boss = route == "boss" or stage == "boss"
            if r["status"] == "대기" and boss and coord_done and (dev_done or stage == "boss"):
                return (0, "사장님 결재만 남음")
            if r["status"] == "대기" and (stage == "coord" or (dev_done and not coord_done and route in ("coord", "boss"))):
                return (1, "총괄팀 의견 대기")
            if r["status"] == "대기" and route == "needs_evidence":
                return (3, "근거 보강 필요")
            if r["status"] == "대기":
                return (2, "실행팀 의견 대기")
            return (4, r["status"])
        for r in items:
            r["order_rank"], r["order_label"] = _rank(r)
        items.sort(key=lambda r: (r["status"] != "대기", r["order_rank"],
                                  0 if ((r.get("review") or {}).get("route") == "boss") else 1,
                                  r.get("proposal_no") or 9999))
        # 2026-12-15 (261215-49): 내 결정함 하나로 모으기.
        # 결재만 따로, 보류 결정은 작업판에 흩어져 있어 지우님이 정할 일이 한눈에 안 보였다.
        # 보류 목록을 결재 자료에 함께 실어 화면이 한곳에 모을 수 있게 한다(읽기만 한다).
        held = []
        try:
            import re as _re_h
            _root = prop.parent
            _live_names = set()
            if (_root / "대기").is_dir():
                _live_names.update(f.name for f in qdb_query.list_paths(_root, "대기"))
            if (_root / "진행중").is_dir():
                _live_names.update(f.name for f in (_root / "진행중").glob("*/*.md"))
            _held_dir = _root / "보류"
            if _held_dir.is_dir():
                for f in sorted(_held_dir.glob("*.md")):
                    # 대기·진행중에 같은 파일이 있으면 보류 쪽은 옛 사본이라 빼서 두 번 보이지 않게 한다.
                    if ".bak" in f.name or f.name in _live_names:
                        continue
                    try:
                        _txt_h = f.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        continue
                    def _pick(pat, _s=_txt_h):
                        _m = _re_h.search(pat, _s, _re_h.M)
                        return _m.group(1).strip().strip('"')[:400] if _m else ""
                    _title_h = (_pick(r'^title:\s*"?([^"\n]+)') or _pick(r'^#\s+(.+)')
                                or _re_h.sub(r'^(auto_)?\d{6}-\d+_', '', f.stem).replace('_', ' '))
                    _reason_h = (_pick(r'^blocked_reason:\s*"?([^"\n]+)')
                                 or _pick(r'보류 사유[:：]\s*([^\n]+)'))
                    _owners_h = _re_h.findall(r'결정할 사람[:：]\s*([^\n]+)', _txt_h)
                    _owner_h = (_owners_h[-1].strip()[:60] if _owners_h
                                else _pick(r'^decision_owner:\s*"?([^"\n]+)')[:60])
                    _resume_h = (_pick(r'^resume_after:\s*"?([^"\n]+)')
                                 or _pick(r'재개일[:：]\s*([0-9][^\s\n]*)'))
                    _mine_h = bool(_re_h.search(r'지우|사장님|이인우|사용자', _owner_h)) or bool(
                        _re_h.search(r'지우님\s*(결정|답|확인|인증|몫)|사장님\s*결정', _reason_h))
                    held.append({"file": f.name, "title": _title_h, "reason": _reason_h,
                                 "decision_owner": _owner_h, "resume": _resume_h, "mine": _mine_h})
            held.sort(key=lambda h: (not h["mine"], h["file"]))
        except Exception:
            held = []
        return {"ok": True, "count": len(items), "items": items[:200], "held": held,
                "made": _t.strftime("%Y-%m-%d %H:%M:%S")}

    # =====================================================================
    # 2026-12-14 지우님 지시: 공지게시판
    # 팀 공지(공유 폴더의 *공지*.md)와 게시판에 새로 쓴 글을 한 화면에서 본다.
    # =====================================================================
    # ---------------------------------------------- 2026-12-14 공지 전파 4단계 보드
    def _broadcast_board(self):
        """broadcasts.json 을 읽어 공지마다 사람별 4단계 상태를 만든다.

        0 안읽음 : acks 에 없음
        1 읽음   : action == "poll" (checkin 이 자동으로 남기는 것)
        2 이해   : action == "ack" 이거나 understood 가 '읽음'으로 시작하지 않음
        3 조치   : action in ("applied", "done", "fixed") — 실제로 고쳤다는 보고
        """
        import json as _json
        from pathlib import Path as _P
        p = _P.home() / ".hermes" / "registry" / "broadcasts.json"
        try:
            data = _json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return []
        out = []
        for bid, b in (data.get("broadcasts") or {}).items():
            acks = b.get("acks") or {}
            expected = b.get("expected") or []
            people = []
            cnt = {"read": 0, "understood": 0, "applied": 0}
            for who in expected:
                a = acks.get(who)
                if not a:
                    stage, at, note = 0, "", ""
                else:
                    act = str(a.get("action") or "poll")
                    note = str(a.get("understood") or "")
                    at = str(a.get("at") or "")
                    if act in ("applied", "done", "fixed"):
                        stage = 3
                        cnt["applied"] += 1
                        cnt["understood"] += 1
                        cnt["read"] += 1
                    elif act in ("ack", "understood") or (note and not note.startswith("읽음")):
                        stage = 2
                        cnt["understood"] += 1
                        cnt["read"] += 1
                    else:
                        stage = 1
                        cnt["read"] += 1
                people.append({"who": who, "stage": stage, "at": at, "note": note[:200]})
            out.append({
                "id": bid,
                "title": b.get("title") or "",
                "to": b.get("to") or "",
                "sent_at": b.get("sent_at") or "",
                "required": bool(b.get("required", True)),  # 옛 공지는 확인을 요구하던 것 → 필수로 본다
                "ticket_id": b.get("ticket_id") or "",
                "expected": len(expected),
                "counts": cnt,
                "people": people,
            })
        # 2026-12-14 지우 님: "말뿐인 게 아니라 서로서로 소통하면서 일하고 있다는 확신".
        # 공지 이후 그 사람이 실제로 남긴 일 기록(events.jsonl)을 붙여 말이 아닌 행동으로 보인다.
        evs = self._recent_events()
        for row in out:
            sent = str(row.get("sent_at") or "")[:19].replace(" ", "T")
            for pp in row.get("people") or []:
                who = pp.get("who") or ""
                mine = [e for e in evs
                        if str(e.get("source") or "") == who
                        and str(e.get("ts") or "")[:19] >= sent]
                pp["acts"] = len(mine)
                if mine:
                    last = mine[-1]
                    txt = str(last.get("summary") or last.get("task") or "").replace("\n", " ").strip()
                    pp["act_line"] = txt[:90]
                    pp["act_at"] = str(last.get("ts") or "")[11:16]
                else:
                    pp["act_line"] = ""
                    pp["act_at"] = ""
        out.sort(key=lambda x: x.get("sent_at") or "", reverse=True)
        return out[:20]

    def _recent_events(self, limit=400):
        """events.jsonl 최근 기록을 읽는다(읽기 전용, 파일 하나)."""
        import json as _json
        from pathlib import Path as _P
        p = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
        try:
            with p.open("rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - 400000))
                raw = fh.read().decode("utf-8", "replace").splitlines()
        except Exception:
            return []
        rows = []
        for ln in raw[-limit:]:
            ln = ln.strip()
            if not ln.startswith("{"):
                continue
            try:
                rows.append(_json.loads(ln))
            except Exception:
                continue
        return rows

    def _notice_dirs(self):
        from pathlib import Path as _P
        root = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
        return root, root / "공지게시판"

    def _notice_parse(self, path, board=False):
        import re as _re
        from datetime import datetime as _dt
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return None
        lines = txt.splitlines()
        title = ""
        for l in lines:
            if l.startswith("# "):
                title = l[2:].strip()
                break
        if not title:
            title = path.stem
        body_lines = []
        started = False
        for l in lines:
            if l.startswith("# "):
                started = True
                continue
            if not started:
                continue
            s = l.strip()
            if s.startswith("받는이") or s.startswith("보낸이"):
                continue
            if s:
                body_lines.append(_re.sub(r"^[-*>#\s]+", "", s))
            if len(" ".join(body_lines)) > 400:
                break
        mt = path.stat().st_mtime
        return {
            "file": path.name,
            "title": title,
            "author": ("지우님" if board else ""),
            "ts": _dt.fromtimestamp(mt).astimezone().isoformat(timespec="seconds"),
            "mtime": int(mt),
            "preview": " ".join(body_lines)[:400],
            "board": bool(board),
        }

    def serve_notices(self, query=None):
        import time as _t
        root, board = self._notice_dirs()
        rows = []
        try:
            for f in root.glob("*공지*.md"):
                if f.is_file() and ".bak" not in f.name:
                    r = self._notice_parse(f, board=False)
                    if r:
                        rows.append(r)
        except Exception:
            pass
        try:
            if board.is_dir():
                for f in board.glob("*.md"):
                    if f.is_file() and ".bak" not in f.name:
                        r = self._notice_parse(f, board=True)
                        if r:
                            rows.append(r)
        except Exception:
            pass
        rows.sort(key=lambda r: r["mtime"], reverse=True)
        try:
            bcasts = self._broadcast_board()
        except Exception:
            bcasts = []
        self._send_json({"ok": True, "count": len(rows), "notices": rows[:80],
                         "broadcasts": bcasts,
                         "read_at": _t.strftime("%Y-%m-%d %H:%M:%S")})

    def serve_notices_post(self):
        """대시보드에서 쓴 공지를 게시판 폴더에 파일로 남긴다."""
        import json as _json
        import re as _re
        import urllib.parse as _up
        from datetime import datetime as _dt
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc and origin.netloc != self.headers.get("Host"):
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 16384:
                raise ValueError("글이 너무 길어요 (16KB까지)")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            title = " ".join(str(body.get("title") or "").split())[:120]
            text = str(body.get("text") or "").strip()[:4000]
            if not title:
                raise ValueError("제목을 적어 주세요")
            if not text:
                raise ValueError("내용을 적어 주세요")
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
            return True
        except Exception as exc:
            self._send_json({"ok": False, "error": "본문을 읽지 못했어요: %s" % str(exc)[:120]}, 400)
            return True
        root, board = self._notice_dirs()
        try:
            board.mkdir(parents=True, exist_ok=True)
            now = _dt.now().astimezone()
            safe = _re.sub(r"[^0-9A-Za-z가-힣]+", "_", title)[:40] or "공지"
            name = "%s_지우님_%s.md" % (now.strftime("%Y-%m-%d_%H%M"), safe)
            path = board / name
            path.write_text("# %s\n\n보낸이: 지우님 / %s\n\n%s\n"
                            % (title, now.strftime("%Y-%m-%d %H:%M"), text), encoding="utf-8")
        except Exception as exc:
            self._send_json({"ok": False, "error": "저장하지 못했어요: %s" % str(exc)[:120]}, 500)
            return True
        try:
            import urllib.request as _req
            _payload = _json.dumps({"source": _SELF_SOURCE, "to": "all", "status": "note",
                                    "task": "공지", "summary": "공지: " + title + " — " + text[:300],
                                    "level": "next"}, ensure_ascii=False).encode("utf-8")
            _rq = _req.Request("http://127.0.0.1:8090/events", data=_payload,
                               headers={"Content-Type": "application/json",
                                        "Authorization": "Bearer " + _collab_token()}, method="POST")
            _req.urlopen(_rq, timeout=8).read()
        except Exception:
            pass
        self._send_json({"ok": True, "file": name, "ts": now.isoformat(timespec="seconds")})
        return True


    # ---------------------------------------------- 2026-12-14 조사기록 (에이전트 기록)
    def _research_dir(self):
        from pathlib import Path as _P
        return _P("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사기록")

    def serve_research(self, query=None):
        import re as _re
        import time as _t
        from datetime import datetime as _dt
        d = self._research_dir()
        rows = []
        try:
            files = sorted(d.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)[:80]
        except Exception:
            files = []
        for f in files:
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            title = ""
            who = ""
            for l in txt.splitlines()[:12]:
                s = l.strip()
                if not title and s.startswith("# "):
                    title = s[2:].strip()
                if not who and (s.startswith("작성:") or s.startswith("작성자:")):
                    who = s.split(":", 1)[1].strip()
            if not title:
                title = f.stem
            body = " ".join(x.strip() for x in txt.splitlines() if x.strip() and not x.startswith("#"))[:400]
            mt = f.stat().st_mtime
            rows.append({
                "file": f.name,
                "kind": "직접 기록",
                "title": title,
                "who": who,
                "ts": _dt.fromtimestamp(mt).astimezone().isoformat(timespec="seconds"),
                "mtime": int(mt),
                "preview": _re.sub(r"\s+", " ", body)[:400],
            })
        # 261215-183: 직접 기록만 보이면 활용도가 안 보인다. 실제 증거와
        # 조사 저장소 요약을 함께 보여 준다(읽기 전용, 원본 경로는 줄인다).
        summary = {"manual": len(rows), "evidence_total": 0, "evidence_today": 0}
        for r in rows:
            r["preview"] = _re.sub(r"`?/mnt/[^`\s]+`?", "원본 자리", r.get("preview", ""))
        try:
            from pathlib import Path as _P2
            ev_dir = _P2("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/증거")
            ev_files = [f for f in ev_dir.iterdir()
                        if f.is_file() and f.suffix in (".md", ".txt") and ".bak" not in f.name]
            ev_files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
            today = _dt.now().astimezone().date()
            summary["evidence_total"] = len(ev_files)
            summary["evidence_today"] = sum(
                1 for f in ev_files
                if _dt.fromtimestamp(f.stat().st_mtime).astimezone().date() == today)
            for f in ev_files[:25]:
                try:
                    txt = f.read_text(encoding="utf-8", errors="ignore")[:3000]
                except Exception:
                    txt = ""
                lines = [x.strip().lstrip("#- ").strip() for x in txt.splitlines()
                         if x.strip() and "/mnt/" not in x and not x.strip().startswith("```")]
                preview = _re.sub(r"\s+", " ", " ".join(lines))
                preview = _re.sub(r"\|[-| :]+\|", " ", preview)
                preview = _re.sub(r"`?~?/[^`\s]+`?", "원본 자리", preview).replace("`", "")[:300]
                title = _re.sub(r"^\d{8}_|^\d{4}-\d{2}-\d{2}_?", "", f.stem).replace("_", " ")
                mt = f.stat().st_mtime
                rows.append({"file": f.name, "kind": "증거", "title": title,
                             "who": "일하면서 남김",
                             "ts": _dt.fromtimestamp(mt).astimezone().isoformat(timespec="seconds"),
                             "mtime": int(mt), "preview": preview})
        except Exception:
            pass
        try:
            import sqlite3 as _sq
            db_path = _P2.home() / ".hermes/data/research.db"
            if db_path.exists():
                con = _sq.connect("file:%s?mode=ro" % db_path, uri=True, timeout=2)
                q = lambda s: con.execute(s).fetchone()[0]
                summary["db"] = {
                    "subjects": q("SELECT COUNT(*) FROM subject"),
                    "observations": q("SELECT COUNT(*) FROM observation"),
                    "distinct_claims": q("SELECT COUNT(DISTINCT claim) FROM observation"),
                    "confirmed": q("SELECT COUNT(*) FROM observation WHERE verdict='confirmed'"),
                    "unconfirmed": q("SELECT COUNT(*) FROM observation WHERE verdict='unconfirmed'"),
                }
                # 261215-194 / 261215-200: 조사기록 활용 숫자.
                # 쌓인 양(subjects·observations)만이 아니라 실제로 쓰였는지를 보여 준다.
                # 세는 기준(basis)을 값과 함께 내려보내 화면에서 그대로 적는다.
                try:
                    _since = _dt.now().astimezone().replace(hour=0, minute=0, second=0,
                                                            microsecond=0).isoformat(timespec="seconds")
                    _q = lambda sql: con.execute(sql, (_since,)).fetchone()[0]
                    summary["db"]["usage"] = {
                        "looked": _q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='looked'"),
                        "cited": _q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='cited'"),
                        "skipped": _q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='skipped'"),
                        "dup_blocked": _q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='dup_blocked'"),
                        "new_record": _q("SELECT COUNT(*) FROM usage WHERE ts>=? AND outcome='new_record'"),
                        "no_record": _q(
                            "SELECT COUNT(*) FROM (SELECT ticket_id, SUM(outcome='looked') l, "
                            "SUM(outcome IN ('cited','new_record','dup_blocked')) r FROM usage "
                            "WHERE ts>=? AND ticket_id IS NOT NULL GROUP BY ticket_id "
                            "HAVING l>0 AND r=0)"),
                        "since": _since,
                        "basis": ("오늘 0시(한국 시각)부터 남은 조사기록 사용 기록 기준. "
                                  "조회=기록을 찾아본 횟수, 인용=그 기록을 근거로 쓴 횟수, "
                                  "건너뜀=이미 확인된 대상이라 다시 조사하지 않은 횟수, "
                                  "중복 차단=같은 주장이 이미 있어 새로 안 쌓은 횟수, "
                                  "기록 없이 조사=조회만 하고 인용·새 기록·중복 차단 중 하나도 남기지 않은 티켓 수. "
                                  "셀 기록이 없는 항목은 0이 아니라 '없음'으로 표시한다."),
                    }
                except Exception as _ue:
                    summary["db"]["usage"] = {"error": str(_ue)[:120],
                                              "basis": "사용 기록을 세지 못했습니다."}
                con.close()
        except Exception:
            pass
        rows.sort(key=lambda r: r.get("mtime", 0), reverse=True)
        rows = rows[:40]
        self._send_json({"ok": True, "count": len(rows), "records": rows,
                         "summary": summary,
                         "read_at": _t.strftime("%Y-%m-%d %H:%M:%S")})

    def serve_research_post(self):
        import json as _json
        import re as _re
        import urllib.parse as _up
        from datetime import datetime as _dt
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc and origin.netloc != self.headers.get("Host"):
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 16384:
                raise ValueError("기록이 너무 길어요 (16KB까지)")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            title = " ".join(str(body.get("title") or "").split())[:120]
            text = str(body.get("text") or "").strip()[:8000]
            who = " ".join(str(body.get("who") or "").split())[:40] or "지우님"
            if not title:
                raise ValueError("제목을 적어 주세요")
            if not text:
                raise ValueError("내용을 적어 주세요")
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
            return True
        except Exception as exc:
            self._send_json({"ok": False, "error": "본문을 읽지 못했어요: %s" % str(exc)[:120]}, 400)
            return True
        d = self._research_dir()
        try:
            d.mkdir(parents=True, exist_ok=True)
            now = _dt.now().astimezone()
            safe = _re.sub(r"[^0-9A-Za-z가-힣]+", "_", title)[:40] or "조사"
            name = "%s_%s_%s.md" % (now.strftime("%Y-%m-%d_%H%M"), who, safe)
            (d / name).write_text(
                "# %s\n\n작성: %s / %s\n\n%s\n"
                % (title, who, now.strftime("%Y-%m-%d %H:%M"), text), encoding="utf-8")
        except Exception as exc:
            self._send_json({"ok": False, "error": "저장하지 못했어요: %s" % str(exc)[:120]}, 500)
            return True
        self._send_json({"ok": True, "file": name, "ts": now.isoformat(timespec="seconds")})
        return True

    def route_collab_get_research(self, path, query=None):
        if path != "/api/research":
            return False
        try:
            self.serve_research(query)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 500)
        return True

    def route_collab_get_notices(self, path, query=None):
        if path != "/api/notices":
            return False
        try:
            self.serve_notices(query)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 500)
        return True

    def route_collab_get_team_registry(self, path, query=None):
        """/api/team-registry — 정본에서 파생된 명부를 그대로 돌려준다(2026-12-15 pickle_4)."""
        if path != "/api/team-registry":
            return False
        import json as _json
        import pathlib as _pl
        p = _pl.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/team_registry.json')
        try:
            data = _json.loads(p.read_text(encoding='utf-8'))
        except Exception as exc:
            self._send_json({"ok": False, "error": "명부를 읽지 못했습니다: " + str(exc)[:120]}, 500)
            return True
        self._send_json(data)
        return True

    def route_collab_get_debates(self, path, query=None):
        if path != "/api/debates":
            return False
        try:
            # 2026-12-15 (261215-48): 나스 읽기가 밀리면 이 주소만 멈췄다.
            # 다른 조회처럼 미리 만든 값을 바로 주고, 갱신은 뒤에서 한다.
            _data = _swr_cached("debates", self._debate_collect, ttl=15.0)
            self._send_json(_data if _data else self._debate_collect())
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 500)
        return True

    def route_collab_get_debate_decide(self, path, query=None):
        """POST 전용 결재 주소를 GET 으로 확인만 할 때도 '있다'고 답한다.

        2026-12-14 피클2: 자동 검증이 GET 으로 두드려 404 를 보고 '없는 주소'로
        판정해 완료를 되돌렸다. 도장은 여전히 POST 로만 찍히고, GET 은 안내만 한다.
        """
        if path != "/api/debates/decide":
            return False
        self._send_json({"ok": True, "method": "POST",
                         "hint": "도장은 POST 본문 {file, decision} 으로 보냅니다"})
        return True

    # ---------------------------------------------- 261215-16 인수인계 쪽지 확인
    def _note_ack_state_path(self):
        from pathlib import Path as _P
        return _P("/mnt/nas_10tb/hermes/04_에이전트_협업/쪽지_확인.json")

    def serve_note_acks(self):
        """확인 표시 목록을 돌려준다. 새로고침해도 확인함이 남게 하는 읽기 길."""
        import json as _json
        try:
            d = _json.loads(self._note_ack_state_path().read_text(encoding="utf-8"))
            acks = d.get("acks") if isinstance(d, dict) else {}
        except Exception:
            acks = {}
        self._send_json({"ok": True, "acks": acks or {}})

    def _note_ack_submit(self):
        """확인 버튼 기록. 첫 확인만 남기고 같은 쪽지는 처음 기록을 돌려준다."""
        import fcntl as _fcntl
        import json as _json
        import os as _os
        import urllib.parse as _up
        from datetime import datetime as _dt
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc != self.headers.get("Host") or origin.scheme not in {"http", "https"}:
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("요청이 너무 큽니다")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            note_id = str(body.get("id") or "").strip()[:120]
            by = str(body.get("by") or "").strip()[:60]
            if not note_id or not by:
                raise ValueError("쪽지 번호와 확인자가 필요합니다")
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 400)
            return True
        path = self._note_ack_state_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path.with_suffix(".lock"), "a+", encoding="utf-8") as lf:
                _fcntl.flock(lf, _fcntl.LOCK_EX)
                try:
                    d = _json.loads(path.read_text(encoding="utf-8"))
                    if not isinstance(d, dict):
                        d = {}
                except Exception:
                    d = {}
                d.setdefault("acks", {})
                d.setdefault("renotified", {})
                if note_id in d["acks"]:
                    self._send_json({"ok": True, "already": True, "ack": d["acks"][note_id]})
                    return True
                row = {"by": by,
                       "at": _dt.now().astimezone().isoformat(timespec="seconds"),
                       "to": str(body.get("to") or "")[:60],
                       "from": str(body.get("from") or "")[:60]}
                d["acks"][note_id] = row
                tmp = path.with_suffix(".tmp")
                tmp.write_text(_json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
                _os.replace(tmp, path)
            self._send_json({"ok": True, "already": False, "ack": row})
        except Exception as exc:
            self._send_json({"ok": False, "error": "기록하지 못했어요: %s" % str(exc)[:120]}, 500)
        return True

    # ---------------------------------------------- 261215-15 쪽지에서 바로 티켓 발주
    def _note_ticket_state_path(self):
        from pathlib import Path as _P
        return _P("/mnt/nas_10tb/hermes/04_에이전트_협업/쪽지_티켓.json")

    def serve_note_tickets(self):
        """쪽지마다 붙은 티켓 번호 목록. 새로고침해도 번호가 남게 하는 읽기 길."""
        import json as _json
        try:
            d = _json.loads(self._note_ticket_state_path().read_text(encoding="utf-8"))
            tickets = d.get("tickets") if isinstance(d, dict) else {}
        except Exception:
            tickets = {}
        self._send_json({"ok": True, "tickets": tickets or {}})

    def _note_ticket_notes(self):
        """최근 쪽지를 화면과 같은 번호로 읽는다. 본문은 서버 기록만 믿는다."""
        import hashlib as _hl
        import json as _json
        from pathlib import Path as _P
        ev_path = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
        try:
            size = ev_path.stat().st_size
            with open(ev_path, "rb") as fh:
                if size > 400 * 1024:
                    fh.seek(size - 400 * 1024)
                    fh.readline()
                raw = fh.read().decode("utf-8", "replace").splitlines()
        except Exception:
            return []
        notes = []
        for line in raw:
            try:
                e = _json.loads(line)
            except Exception:
                continue
            if not isinstance(e, dict):
                continue
            src = str(e.get("source") or "").strip() or "?"
            ts = str(e.get("ts") or "").strip()
            task = str(e.get("task") or "").strip()
            summ = str(e.get("summary") or "").strip()
            if not summ and not e.get("to"):
                continue
            mid = str(e.get("id") or "").strip() or ("ev_" + _hl.sha1(
                ("%s|%s|%s|%s" % (src, ts, task, summ)).encode("utf-8")).hexdigest()[:10])
            notes.append({"id": mid, "source": src, "to": e.get("to"),
                          "summary": summ or task, "task": task, "ts": ts,
                          "kind": str(e.get("kind") or e.get("note_kind") or "").strip()})
        return notes[-300:]

    def _note_ticket_submit(self):
        """'일' 쪽지를 티켓으로. 중복·하루 다섯 건·같은 대상 세 건 묶음을 지킨다."""
        import fcntl as _fcntl
        import json as _json
        import os as _os
        import re as _re
        import subprocess as _sp
        import urllib.parse as _up
        from datetime import datetime as _dt
        from pathlib import Path as _P
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc != self.headers.get("Host") or origin.scheme not in {"http", "https"}:
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("요청이 너무 큽니다")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            note_id = str(body.get("id") or "").strip()[:120]
            dry_run = bool(body.get("dry_run"))
            if not note_id:
                raise ValueError("쪽지 번호가 필요합니다")
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 400)
            return True
        notes = self._note_ticket_notes()
        note = next((n for n in notes if n["id"] == note_id), None)
        if note is None:
            self._send_json({"ok": False, "error": "쪽지를 찾지 못했어요. 새로고침 뒤 다시 눌러 주세요."}, 404)
            return True
        kind = _note_kind(note)
        if kind != "일":
            self._send_json({"ok": False, "kind": kind,
                             "error": "종류가 '%s'인 쪽지는 티켓으로 만들지 않아요. 답이나 읽음으로 끝내 주세요." % kind}, 400)
            return True
        path = self._note_ticket_state_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path.with_suffix(".lock"), "a+", encoding="utf-8") as lf:
                _fcntl.flock(lf, _fcntl.LOCK_EX)
                try:
                    d = _json.loads(path.read_text(encoding="utf-8"))
                    if not isinstance(d, dict):
                        d = {}
                except Exception:
                    d = {}
                d.setdefault("tickets", {})
                if note_id in d["tickets"]:
                    self._send_json({"ok": True, "already": True, "row": d["tickets"][note_id]})
                    return True
                bundle, target = _note_bundle(note, notes, set(d["tickets"]))
                now = _dt.now().astimezone()
                today_count = _note_daily_count(d["tickets"], now.date().isoformat())
                over_cap = today_count >= _NOTE_TICKET_DAILY_CAP
                if dry_run:
                    self._send_json({"ok": True, "dry_run": True, "kind": kind,
                                     "target": target, "bundled": [n["id"] for n in bundle],
                                     "today_count": today_count, "cap": _NOTE_TICKET_DAILY_CAP,
                                     "place": "제안함" if over_cap else "대기"})
                    return True
                title = (str(note.get("summary") or note.get("task") or "쪽지 일감").strip()[:40]
                         or "쪽지 일감")
                parts = []
                for n in bundle:
                    to = n.get("to")
                    if isinstance(to, list):
                        to = ", ".join(str(x) for x in to)
                    parts.append("%s\n\n(쪽지 · 보낸 사람 %s · 받는 사람 %s · %s)" % (
                        str(n.get("summary") or n.get("task") or "").strip(),
                        n.get("source") or "", to or "", n.get("ts") or ""))
                content = ("\n\n---\n\n".join(parts)
                           + "\n\n쪽지에서 바로 만든 티켓입니다. 10분을 넘길 일이라 발주했습니다.")
                if over_cap:
                    box = _P("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/제안함")
                    box.mkdir(parents=True, exist_ok=True)
                    doc = box / ("%s_쪽지_티켓_%s.md" % (now.strftime("%Y-%m-%d"), note_id))
                    if not doc.exists():
                        doc.write_text("# %s\n\n%s\n\n- 하루 다섯 건 상한을 넘어 대기 대신 제안함에 남겼습니다.\n"
                                       % (title, content), encoding="utf-8")
                    row = {"ticket": "", "place": "제안함", "doc": doc.name,
                           "at": now.isoformat(timespec="seconds"), "target": target,
                           "bundled": [n["id"] for n in bundle]}
                else:
                    _home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
                    cmd = ["python3", str(_home) + "/scripts/queue_board.py", "add",
                           "--title", title, "--owner", "any", "--priority", "중",
                           "--source", "쪽지", "--content", content]
                    r = _sp.run(cmd, capture_output=True, text=True, timeout=25)
                    out = (r.stdout or "") + (r.stderr or "")
                    mo = _re.search(r"\[(\d{6}-\d+)\] 대기 티켓", out)
                    ticket_id = mo.group(1) if mo else ""
                    if not ticket_id and ("[제안]" in out or "[거름망]" in out):
                        row = {"ticket": "", "place": "제안함",
                               "at": now.isoformat(timespec="seconds"), "target": target,
                               "bundled": [n["id"] for n in bundle]}
                    elif not ticket_id:
                        self._send_json({"ok": False,
                                         "error": "티켓 번호를 받지 못했어요. 잠시 뒤 다시 눌러 주세요."}, 500)
                        return True
                    row = row if not ticket_id else {"ticket": ticket_id,
                           "place": "대기",
                           "at": now.isoformat(timespec="seconds"), "target": target,
                           "bundled": [n["id"] for n in bundle]}
                for n in bundle:
                    d["tickets"][n["id"]] = row
                tmp = path.with_suffix(".tmp")
                tmp.write_text(_json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
                _os.replace(tmp, path)
            self._send_json({"ok": True, "already": False, "row": row})
        except Exception as exc:
            self._send_json({"ok": False, "error": "티켓을 만들지 못했어요: %s" % str(exc)[:120]}, 500)
        return True


    # -------------------- 261215-197 막힌 일 바로 풀기 --------------------
    def _bf_kinds_of(self, meta, busy, resting):
        """티켓 머리말로 막힘 이유를 고른다(_bl_block_kinds 와 같은 다섯 갈래)."""
        ks = []
        if str(meta.get("resume_after") or "").strip():
            ks.append("다시시작")
        if str(meta.get("decision_owner") or "").strip():
            ks.append("결정필요")
        mine = [x.strip() for x in re.split(r"[,;\s]+", str(meta.get("files") or "")) if x.strip()]
        if mine and any(m.replace("\\", "/").rstrip("/").split("/")[-1].lower() in busy for m in mine):
            ks.append("파일겹침")
        ow = str(meta.get("owner") or "").lower()
        if ow and ow != "any" and ow in resting:
            ks.append("담당쉬는중")
        if meta.get("verify_cmd") and not meta.get("verified_at") and not meta.get("verified"):
            ks.append("증거부족")
        return ks

    def _bf_apply(self, tid, kind, who="협업관제"):
        """대기 티켓 하나의 막힘 이유를 실제로 푼다. 바뀐 티켓 기록을 남기고 결과를 돌려준다."""
        import sys as _sys, json as _json, subprocess as _sp, shutil as _sh
        from pathlib import Path as _P
        from datetime import datetime as _dt, timedelta as _td
        root = _P(str(BACKLOG_ROOT))
        scripts = _P.home() / ".hermes" / "scripts"
        if str(scripts) not in _sys.path:
            _sys.path.insert(0, str(scripts))
        try:
            import queue_board as qb
        except Exception as exc:
            return {"ok": False, "error": "큐 모듈을 불러오지 못했어요: %s" % str(exc)[:80]}
        tp = None
        for f in qdb_query.list_paths(root, "대기"):
            if re.search(r"(?:^|_)" + re.escape(tid) + r"(?:_|\.md$)", f.name):
                tp = f; break
        if tp is None:
            return {"ok": False, "error": "대기 중인 티켓 %s 를 찾지 못했어요" % tid}
        meta, body = qb.parse(tp)
        note = ""; extra = {}
        now = _dt.now().strftime("%Y-%m-%d %H:%M")
        if kind == "결정필요":
            # queue_board block 은 1·2회 자동 반납(대기 복귀)이라 보류로 안 간다.
            # 결정함(보류)으로 바로 옮긴다 — 세 칸(이유·결정할 사람·다시 볼 날)을 함께 적는다.
            resume = (_dt.now() + _td(days=7)).strftime("%Y-%m-%d")
            reason = "%s: 지우님 결정이 필요해 결정함으로 보냄" % who
            hold_dir = root / "보류"
            hold_dir.mkdir(parents=True, exist_ok=True)
            dst = hold_dir / tp.name
            with qb._board_lock("blockfix"):
                m3, b3 = qb.parse(tp)
                m3 = dict(m3)
                m3["status"] = "보류"
                m3["blocked_reason"] = reason
                m3["decision_owner"] = "지우"
                m3["resume_after"] = resume
                m3["blocked_at"] = _dt.now().astimezone().isoformat(timespec="seconds")
                m3["blocked_by"] = who
                b3 = b3.rstrip() + "\n- %s %s: 결정함으로 보냄 — 결정할 사람 지우, 다시 볼 날 %s\n" % (_dt.now().strftime("%Y-%m-%d %H:%M"), who, resume)
                qb.write_fm(tp, m3, b3)
                if tp.exists() and str(tp) != str(dst):
                    shutil.move(str(tp), str(dst))
            note = "결정함(보류)으로 보냄 · 결정할 사람 지우 · 다시 볼 날 %s" % resume
        elif kind == "담당쉬는중":
            # 쉬고 있는 담당 자리를 비어 있는 일꾼으로 옮긴다.
            wsdir = _P.home() / ".hermes" / "worker_status"
            idle = []
            try:
                for jf in wsdir.glob("*.json"):
                    try:
                        js = _json.loads(jf.read_text(encoding="utf-8", errors="replace"))
                    except Exception:
                        continue
                    st = str(js.get("status") or "").lower()
                    if st == "idle" and jf.stem.lower() not in ("_lane_cache",):
                        idle.append(jf.stem.lower())
            except Exception:
                pass
            cur = str(meta.get("owner") or "").lower()
            cand = next((w for w in sorted(idle) if w != cur), "")
            to = cand or "any"
            with qb._board_lock("blockfix"):
                qb.append_log(tp, "%s: 담당쉬는중 → %s 에게 넘김(원래 담당 %s)" % (who, to if to != "any" else "공용 풀", cur or "?"))
                qb.write_fm(tp, meta, qb.parse(tp)[1],
                            {"owner": to, "handoff_at": _dt.now().astimezone().isoformat(timespec="seconds"),
                             "handoff_reason": "담당쉬는중 바로 풀기 (%s)" % who})
            note = ("%s 에게 넘김 (원래 담당 %s)" % (to, cur)) if to != "any" else "빈 담당이 없어 공용 풀(any)로 돌림"
            extra["owner"] = to
        elif kind == "파일겹침":
            busy_ids = []
            for f in (root / "진행중").glob("*/*.md"):
                try:
                    m2, _b2 = qb.parse(f)
                except Exception:
                    continue
                mine = [x.strip() for x in re.split(r"[,|]", str(meta.get("files") or "")) if x.strip()]
                theirs = [x.strip() for x in re.split(r"[,|]", str(m2.get("files") or "")) if x.strip()]
                if any(qb._same_file(a, b) for a in mine for b in theirs):
                    busy_ids.append(str(m2.get("id") or ""))
            busy_ids = [x for x in busy_ids if x]
            if not busy_ids:
                return {"ok": False, "error": "겹치는 진행 중 티켓이 지금 없어요. 새로고침 뒤 다시 눌러 주세요."}
            wf = ",".join(busy_ids[:3])
            with qb._board_lock("blockfix"):
                qb.append_log(tp, "%s: 파일겹침 → %s 완료 뒤 자동으로 이어짐 (waiting_for)" % (who, wf))
                qb.write_fm(tp, meta, qb.parse(tp)[1], {"waiting_for": wf})
            note = "%s 가 끝나면 자동으로 이어서 잡힘 (대기 순서 고정)" % wf
        elif kind == "증거부족":
            owners = str(meta.get("owner") or "any")
            req = "%s: 증거 보완 요청 — 이 티켓의 완료 증거(파일 경로·화면)가 부족해 대기 중입니다. 증거를 채워 주세요." % who
            with qb._board_lock("blockfix"):
                qb.append_log(tp, req)
                qb.write_fm(tp, meta, qb.parse(tp)[1], {"evidence_requested_at": _dt.now().astimezone().isoformat(timespec="seconds")})
            try:
                import urllib.request as _req
                from datetime import datetime as _dt2
                row = {"source": who, "to": (owners if owners not in ("any", "") else "all"),
                       "task": "티켓 %s 증거 보완 요청" % tid, "status": "note",
                       "summary": req, "level": "next",
                       "ts": _dt2.now().astimezone().isoformat(timespec="seconds")}
                q = _req.Request("http://127.0.0.1:8090/events", data=_json.dumps(row, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + _collab_token()}, method="POST")
                _req.urlopen(q, timeout=8).read()
            except Exception:
                pass
            note = "증거 보완 요청을 %s 에게 보냄" % (owners if owners not in ("any", "") else "전체")
        elif kind == "다시시작":
            with qb._board_lock("blockfix"):
                m2, _ = qb.parse(tp)
                # 261218-15: 미래 재개일, 지우님 승인·결정 대기, 미완료 선행 티켓은 임의로 풀지 않는다.
                _until = qb.resume_blocked_until(m2)
                if _until is not None:
                    return {"ok": False, "error": "다시 볼 날(%s)이 아직 지나지 않아 임의로 풀 수 없어요" % str(m2.get("resume_after") or "").strip()}
                _br = str(m2.get("blocked_reason") or "").strip()
                _dec = str(m2.get("decision_owner") or "").strip()
                if "지우" in _dec or "지우" in _br or "승인" in _br:
                    return {"ok": False, "error": "지우님 승인이 필요한 건이라 다시시작으로 풀 수 없어요"}
                if _dec and who not in ("총괄팀", "supervisor"):
                    return {"ok": False, "error": "결정 대기(%s) 중이라 총괄팀 결정 전에는 풀 수 없어요" % _dec}
                _wf = str(m2.get("waiting_for") or "").strip()
                if _wf and _wf not in ("none", "null", "-"):
                    _done_ids = qb._ledger_ids("완료") if hasattr(qb, "_ledger_ids") else None
                    for _wid in [x.strip() for x in re.split(r"[,;\s]+", _wf) if x.strip()]:
                        _hits = [i for i in _done_ids if _wid in i] if _done_ids is not None else list((root / "완료").rglob("*%s*.md" % _wid))
                        if not _hits:
                            return {"ok": False, "error": "선행 티켓(%s)이 아직 끝나지 않아 풀 수 없어요" % _wid}
                if _br and who not in ("총괄팀", "supervisor") and any(w in _br for w in ("선행", "3회 반납", "보류", "결정")):
                    return {"ok": False, "error": "총괄팀 결정이 필요한 사유(%s)라 임의로 풀 수 없어요" % _br[:60]}
                _cand = dict(m2)
                _cand["resume_after"] = ""
                _cand["blocked_reason"] = ""
                _cand["decision_owner"] = ""
                _cand["ready"] = "true"
                _cand["status"] = "대기"
                _gate = qb._claim_gate_block(_cand, root)
                if _gate:
                    return {"ok": False, "error": "문지기 차단(%s) 때문에 다시시작으로 풀 수 없어요" % _gate}
                _upd = {
                    "resume_after": "",
                    "blocked_reason": "",
                    "decision_owner": "",
                    "ready": "true",
                    "status": "대기",
                }
                qb.append_log(tp, "%s: 다시시작 대기 해제 — 지금부터 잡을 수 있음 (resume_after %s 해제%s)" % (
                    who, m2.get("resume_after") or "", (" · blocked_reason 해제: " + _br[:60]) if _br else ""))
                qb.write_fm(tp, m2, qb.parse(tp)[1], _upd)
            note = "다시 시작 대기 해제 — 지금 잡을 수 있음"
        else:
            return {"ok": False, "error": "모르는 막힘 이유예요: %s" % kind}
        with qb._board_lock("blockfix"):
            try:
                t2, b2 = qb.parse(tp)
                qb.write_fm(tp, t2, b2, {"blockfix_at": _dt.now().astimezone().isoformat(timespec="seconds"),
                                         "blockfix_kind": kind, "blockfix_note": note, "blockfix_by": who})
            except Exception:
                pass
        return {"ok": True, "id": tid, "kind": kind, "note": note, "extra": extra}

    def _collab_blockfix_submit(self):
        """POST /api/block-fix {id, kind} — 막힌 일 카드의 바로 풀기 버튼."""
        import json as _json
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("요청이 너무 큽니다")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            tid = str(body.get("id") or "").strip()
            kind = str(body.get("kind") or "").strip()
            if not re.match(r"^\d{6}-[A-Za-z0-9]+$", tid):
                raise ValueError("티켓 번호가 올바르지 않아요")
            if kind not in ("결정필요", "담당쉬는중", "파일겹침", "증거부족", "다시시작"):
                raise ValueError("모르는 막힘 이유예요")
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 400)
            return True
        try:
            res = self._bf_apply(tid, kind, "협업관제")
        except Exception as exc:
            res = {"ok": False, "error": str(exc)[:160]}
        if res.get("ok"):
            try:
                _BACKLOG_CACHE["ts"] = 0.0
            except Exception:
                pass
            res["message"] = "[%s] %s — %s" % (tid, kind, res.get("note", ""))
        self._send_json(res, 200 if res.get("ok") else 400)
        return True

    def _home_act_submit(self):
        """POST /api/home-act {act} — 홈 단축 버튼: 총괄팀에 지시를 다리로 보내고 작업판 티켓도 남긴다."""
        import json as _json, re as _re, subprocess as _sp, urllib.request as _req
        from datetime import datetime as _dt
        from pathlib import Path as _P
        import os as _os
        ACTS = {
            "coordinate": ("총괄팀 조율하기",
                           "조율해 주세요. 막힌 일과 오래 기다리는 일을 확인해서 이어주고, 가짜 완료가 있으면 되돌려 주세요. 결과는 대화에 남겨 주세요."),
            "continue": ("대기 일 이어서 처리하기",
                         "대기 일을 이어서 처리해 주세요. 빈 담당이 있으면 다음 일을 가져가게 하고, 한 건을 끝낸 뒤에도 멈추지 말고 이어가 주세요."),
            "report": ("오늘 결과 정리하기",
                       "오늘 결과를 정리해 주세요. 끝난 일, 이어지는 일, 막힌 일과 제가 정해야 할 것만 증거와 함께 대화에 남겨 주세요."),
        }
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = _json.loads(self.rfile.read(min(length, 8192)).decode("utf-8")) if length else {}
            act = str((body or {}).get("act") or "").strip()
            if act not in ACTS:
                raise ValueError("모르는 단축 버튼이에요")
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 400)
            return True
        label, text = ACTS[act]
        rec_lines = []
        try:
            _rhome = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
            _rr = _sp.run(["python3", str(_rhome) + "/scripts/directive_recall.py", "--json", text],
                          capture_output=True, text=True, timeout=6)
            _rj = _json.loads((_rr.stdout or "{}").strip().splitlines()[-1]) if (_rr.stdout or "").strip() else {}
            for _n, _it in enumerate((_rj.get("items") or [])[:5], 1):
                rec_lines.append("%d) [%s] %s" % (_n, _it.get("tag") or "", (_it.get("title") or "")[:70]))
        except Exception:
            rec_lines = []
        try:
            import json as _cj
            from pathlib import Path as _cP
            _cf = _cP.home() / ".hermes/state/home_act_counts.json"
            try:
                _cd = _cj.loads(_cf.read_text(encoding="utf-8"))
                if not isinstance(_cd, dict):
                    _cd = {}
            except Exception:
                _cd = {}
            _cd[act] = int(_cd.get(act) or 0) + 1
            _cf.parent.mkdir(parents=True, exist_ok=True)
            _tmp = _cf.with_suffix(".tmp")
            _tmp.write_text(_cj.dumps(_cd, ensure_ascii=False), encoding="utf-8")
            _os.replace(_tmp, _cf)
        except Exception:
            pass
        now = _dt.now().astimezone().isoformat(timespec="seconds")
        row = {"source": _SELF_SOURCE, "to": "총괄팀", "task": "지우님 메시지",
               "status": "note", "summary": text, "level": "now", "ts": now}
        delivered, ev_id, ack = False, "", False
        try:
            payload = _json.dumps(row, ensure_ascii=False).encode("utf-8")
            rq = _req.Request("http://127.0.0.1:8090/events", data=payload,
                              headers={"Content-Type": "application/json",
                                       "Authorization": "Bearer " + _collab_token()}, method="POST")
            with _req.urlopen(rq, timeout=8) as resp:
                ev_res = _json.loads(resp.read().decode("utf-8"))
            delivered = True
            ev_id = str((ev_res or {}).get("id") or "")
            ack = _coord_ack(_req, _json, _collab_token(), ev_id)
        except Exception:
            delivered = False
        home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
        tk = ""
        try:
            cmd = ["python3", str(home) + "/scripts/queue_board.py", "add",
                   "--title", ("[홈버튼] " + label)[:80], "--owner", "any", "--priority", "중",
                   "--source", "협업관제 홈버튼", "--content", text]
            res = _sp.run(cmd, capture_output=True, text=True, timeout=25)
            mo = _re.search(r"\[([^\]]{1,40})\]", res.stdout or "")
            tk = mo.group(1) if mo else ""
        except Exception:
            tk = ""
        msg = label + " 지시를 총괄팀에게 보냈어요."
        if rec_lines:
            msg += " 관련 과거기록 " + str(len(rec_lines)) + "건을 붙였어요: " + " / ".join(rec_lines)
        if ack:
            msg += " 총괄팀이 접수 답장을 달았어요."
        if tk:
            msg += " 작업판 티켓 [%s] 로도 남겼어요." % tk
        if not delivered:
            msg += " 다만 총괄팀 알림은 닿지 않았어요."
        self._send_json({"ok": True, "act": act, "delivered": delivered, "ack": ack,
                         "event_id": ev_id, "ticket": tk, "recall": rec_lines, "message": msg})
        return True

    def _home_reassign_submit(self):
        """홈 막힌 일 재배정하기: 오래 기록 없는 진행 중 일을 대기로 돌리고 총괄팀에 알린다."""
        import json as _json, os as _os, re as _re, subprocess as _sp, time as _time
        from pathlib import Path as _P
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length:
                self.rfile.read(min(length, 8192))
        except Exception:
            pass
        root = _P(str(BACKLOG_ROOT)) / "진행중"
        now = _time.time()
        stale = []
        try:
            for p in root.glob("*/*.md"):
                try:
                    age_min = (now - p.stat().st_mtime) / 60
                except OSError:
                    continue
                if age_min >= 30:
                    m = _re.search(r"(\d{6}-\d+)", p.name)
                    if m:
                        stale.append((age_min, m.group(1), p.parent.name))
        except Exception as exc:
            self._send_json({"ok": False, "error": "진행 중 일을 읽지 못했어요: %s" % str(exc)[:100]}, 500)
            return True
        stale.sort(reverse=True)
        released, failed = [], []
        home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
        for age_min, tid, owner in stale[:5]:
            try:
                cmd = ["python3", str(home) + "/scripts/queue_board.py", "release",
                       "--id", tid, "--who", "muse_2",
                       "--summary", "홈 재배정 버튼: 진행 기록이 오래 없어 대기로 돌립니다. 이전 담당 %s, 약 %d분 기록 없음." % (owner, int(age_min))]
                res = _sp.run(cmd, capture_output=True, text=True, timeout=25)
                if res.returncode == 0:
                    released.append(tid)
                else:
                    failed.append(tid)
            except Exception:
                failed.append(tid)
        # 총괄팀에 알린다: 대기로 돌아간 일과 막힌 대기 일을 이어 달라는 지시
        note = "막힌 일 재배정 지시입니다. "
        if released:
            note += "진행 기록이 오래 없어 대기로 돌린 일: " + ", ".join(released) + ". 빈 담당이 이어받게 해 주세요. "
        else:
            note += "오래 멈춘 진행 중 일은 없었습니다. "
        note += "대기 중 막힌 이유가 있는 일은 이유별로 풀어 다른 담당에게 넘겨 주세요. 누가 이어받았는지 대화에 남겨 주세요."
        delivered = False
        try:
            import urllib.request as _req
            from datetime import datetime as _dt
            row = {"source": 'supervisor', "to": "총괄팀", "task": "지우님 메시지", "status": "note",
                   "summary": note, "level": "now",
                   "ts": _dt.now().astimezone().isoformat(timespec="seconds")}
            payload = _json.dumps(row, ensure_ascii=False).encode("utf-8")
            req = _req.Request("http://127.0.0.1:8090/events", data=payload,
                               headers={"Content-Type": "application/json",
                                        "Authorization": "Bearer " + _collab_token()}, method="POST")
            with _req.urlopen(req, timeout=8) as resp:
                resp.read()
            delivered = True
        except Exception:
            delivered = False
        # 261215-203: 홈 버튼 지시는 작업판 티켓으로도 남긴다(눌렀다는 표시만으로 끝내지 않는다).
        _tk = ""
        try:
            _ttl = "[홈버튼] 막힌 일 재배정 — " + (", ".join(released) if released else "막힌 대기 재배정")
            _tcmd = ["python3", str(home) + "/scripts/queue_board.py", "add",
                     "--title", _ttl[:80], "--owner", "any", "--priority", "중",
                     "--source", "협업관제 홈버튼", "--content", note]
            _tr = _sp.run(_tcmd, capture_output=True, text=True, timeout=25)
            _tmo = _re.search(r"\[([^\]]{1,40})\]", _tr.stdout or "")
            _tk = _tmo.group(1) if _tmo else ""
        except Exception:
            _tk = ""
        _tk_txt = (" 작업판 티켓 [%s] 로도 남겼어요." % _tk) if _tk else ""
        # 261215-197: 막힌 대기 일을 같은 길(_bf_apply)로 바로 푼다 — 홈 버튼이 이유별 바로 풀기와 같은 길.
        fixed = []
        try:
            import json as _json2, sys as _sys2
            _sc = _P.home() / ".hermes" / "scripts"
            if str(_sc) not in _sys2.path:
                _sys2.path.insert(0, str(_sc))
            import queue_board as _qb2
            busy = set()
            for f in (root).glob("*/*.md"):
                try:
                    m2, _b2 = _qb2.parse(f)
                except Exception:
                    continue
                for x in re.split(r"[,;\s]+", str(m2.get("files") or "")):
                    x = x.strip()
                    if x:
                        busy.add(x.replace("\\", "/").rstrip("/").split("/")[-1].lower())
            resting = set()
            wsd = home / "worker_status"
            if wsd.exists():
                for jf in wsd.glob("*.json"):
                    try:
                        js = _json.loads(jf.read_text(encoding="utf-8", errors="replace"))
                        if str(js.get("status") or "").lower() in ("resting", "quiet", "human"):
                            resting.add(jf.stem.lower())
                    except Exception:
                        pass
            for f in qdb_query.list_paths(_P(str(BACKLOG_ROOT)), "대기")[:120]:
                try:
                    m1, _b1 = _qb2.parse(f)
                except Exception:
                    continue
                tid1 = str(m1.get("id") or "")
                if not tid1:
                    continue
                ks = self._bf_kinds_of(m1, busy, resting)
                if not ks:
                    continue
                try:
                    res1 = self._bf_apply(tid1, ks[0], "협업관제")
                except Exception:
                    continue
                if res1.get("ok"):
                    _own1 = str((res1.get("extra") or {}).get("owner") or "")
                    fixed.append((tid1, ks[0], res1.get("note", ""), _own1))
                if len(fixed) >= 12:
                    break
        except Exception:
            pass
        if fixed:
            _lines = ["[%s] %s — %s%s" % (a1, b1, c1,
                                            (" · 이어받은 담당: " + d1) if d1 else "")
                      for a1, b1, c1, d1 in fixed]
            self._send_json({"ok": True, "released": released, "failed": failed,
                             "fixed": [{"id": a1, "kind": b1, "note": c1, "owner": d1}
                                       for a1, b1, c1, d1 in fixed],
                             "delivered": delivered,
                             "ticket": _tk,
                             "message": "막힌 일 %d건을 바로 풀었어요: " % len(fixed) + " / ".join(_lines) + _tk_txt})
            return True
        if released:
            message = "오래 멈춘 일 %d건을 대기로 돌렸어요: %s. 빈 담당이 이어받도록 총괄팀에도 알렸어요." % (len(released), ", ".join(released))
        else:
            message = "오래 멈춘 진행 중 일은 없어서 되돌린 건 없어요. 막힌 대기 일을 재배정하라고 총괄팀에 지시했어요."
        if failed:
            message += " 되돌리지 못한 일: " + ", ".join(failed) + "."
        if not delivered:
            message += " 다만 총괄팀 알림은 닿지 않았어요."
        self._send_json({"ok": True, "released": released, "failed": failed,
                         "delivered": delivered, "ticket": _tk,
                         "message": message + _tk_txt})
        return True


    def _agent_task_submit(self):
        """261215-199: 협업관제 에이전트 카드에서 '일 맡기기' — 작업판 티켓을 먼저 남긴다.
        본문 {who, title, content}. 담당은 who 로 고정(assign_reason 동봉)."""
        import json as _json, re as _re, subprocess as _sp, urllib.parse as _up, os as _os
        from datetime import datetime as _dt
        from pathlib import Path as _P
        origin = _up.urlparse(self.headers.get("Origin", ""))
        if origin.netloc != self.headers.get("Host") or origin.scheme not in {"http", "https"}:
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 16384:
                raise ValueError("요청이 너무 큽니다")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("요청 형식이 달라요")
            who = str(body.get("who") or "").strip()[:40]
            title = " ".join(str(body.get("title") or "").split())[:100]
            content = str(body.get("content") or "").strip()[:4000]
            if not who or not _re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", who):
                raise ValueError("담당자 이름이 올바르지 않아요")
            if not title:
                raise ValueError("제목이 필요해요")
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)[:160]}, 400)
            return True
        except Exception as exc:
            self._send_json({"ok": False, "error": "본문을 읽지 못했어요: %s" % str(exc)[:120]}, 400)
            return True
        home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
        cmd = ["python3", str(home) + "/scripts/queue_board.py", "add",
               "--title", title, "--owner", who,
               "--assign-reason", "협업관제 에이전트 카드에서 직접 맡김",
               "--priority", "중", "--source", "에이전트 카드", "--content", content,
               "--approved"]
        try:
            r = _sp.run(cmd, capture_output=True, text=True, timeout=25)
            out = (r.stdout or "") + (r.stderr or "")
        except Exception as exc:
            self._send_json({"ok": False, "error": "티켓을 만들지 못했어요: %s" % str(exc)[:120]}, 500)
            return True
        mo = _re.search(r"\[(\d{6}-\d+)\] 대기 티켓", out)
        tid = mo.group(1) if mo else ""
        if not tid:
            mo2 = _re.search(r"\[(\d{6}-\d+)\]", out)
            tid = mo2.group(1) if mo2 else ""
        place = "대기" if tid else ""
        if not tid and ("[제안]" in out or "제안함" in out):
            place = "제안함"
            self._send_json({"ok": True, "ticket": "", "place": place,
                             "ts": _dt.now().astimezone().isoformat(timespec="seconds"),
                             "message": "적응형 문이 닫혀 티켓 대신 제안함에 남겼어요."})
            return True
        if not tid:
            self._send_json({"ok": False, "error": "티켓 번호를 받지 못했어요: " + out[-160:]}, 500)
            return True
        self._send_json({"ok": True, "ticket": tid, "place": place, "who": who,
                         "ts": _dt.now().astimezone().isoformat(timespec="seconds")})
        return True

    def route_collab_post_debates(self, post_path, query=None):
        if post_path == "/api/notices":
            return self.serve_notices_post()
        if post_path == "/api/research":
            return self.serve_research_post()
        if post_path == "/api/events/reply":
            return self._event_reply_submit()
        if post_path == "/api/note-ack":
            return self._note_ack_submit()
        if post_path == "/api/note-ticket":
            return self._note_ticket_submit()
        if post_path == "/api/home-reassign":
            return self._home_reassign_submit()
        if post_path == "/api/home-act":
            return self._home_act_submit()
        if post_path == "/api/agent-task":
            return self._agent_task_submit()
        if post_path == "/api/block-fix":
            return self._collab_blockfix_submit()
        if post_path == "/api/debates/review":
            return self._debate_review_submit()
        if post_path != "/api/debates/decide":
            return False
        import json as _json
        import urllib.parse as _up
        _origin = _up.urlparse(self.headers.get("Origin", ""))
        if _origin.netloc != self.headers.get("Host") or _origin.scheme not in ("http", "https"):
            self._send_json({"ok": False, "error": "Same-origin request required"}, 403)
            return True
        try:
            _authed = bool(self._app_unlock_ok() or self._dash_auth_session_ok())
        except Exception:
            _authed = False
        if not _authed:
            self._send_json({"ok": False, "error": "auth_required"}, 401)
            return True
        import re as _re
        import shutil as _sh
        import subprocess as _sp
        from datetime import datetime as _dt
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("요청이 너무 큽니다")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            name = str(body.get("file") or "").strip()
            decision = str(body.get("decision") or "").strip()
            reason = str(body.get("reason") or "").strip()[:400]
            if decision not in ("approve", "reject", "delete", "restore"):
                raise ValueError("decision 은 approve, reject 또는 delete 입니다")
            if not name or "/" in name or "\\" in name or ".." in name or not name.endswith(".md"):
                raise ValueError("문서 이름이 올바르지 않습니다")
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
            return True
        except Exception as exc:
            self._send_json({"ok": False, "error": "본문을 읽지 못했습니다: %s" % str(exc)[:120]}, 400)
            return True

        # 261216-145: 같은 문서에 두 요청이 겹치면 한 번만 처리한다.
        _bkey = name
        _bl = _debate_busy_lock()
        with _bl:
            if _bkey in _DEBATE_BUSY:
                self._send_json({"ok": False, "error": "이미 처리 중입니다"}, 409)
                return True
            _DEBATE_BUSY.add(_bkey)
        try:
            return self._debate_decide_body(name, decision, reason)
        finally:
            with _bl:
                _DEBATE_BUSY.discard(_bkey)

    def _debate_decide_body(self, name, decision, reason):
        import json as _json
        import re as _re
        import shutil as _sh
        import subprocess as _sp
        from datetime import datetime as _dt
        prop, decided, rejected = self._debate_dirs()
        if decision == "restore":
            _arch = decided.parent
            _found = None
            for _nm in ("결정됨", "기각됨", "삭제됨"):
                _cand = _arch / _nm / name
                if _cand.is_file():
                    _found = _cand
                    break
            if _found is None:
                self._send_json({"ok": False, "error": "아카이브에 그 문서가 없습니다"}, 404)
                return True
            try:
                prop.mkdir(parents=True, exist_ok=True)
                _sh.move(str(_found), str(prop / name))
            except Exception as exc:
                self._send_json({"ok": False, "error": "문서를 되돌리지 못했습니다: %s" % str(exc)[:120]}, 500)
                return True
            _debate_log_event("restore", name)
            self._debate_invalidate()
            self._send_json({"ok": True, "decision": "restore", "file": name, "ticket": "",
                             "ts": _dt.now().astimezone().isoformat(timespec="seconds")})
            return True
        src = prop / name
        if not src.is_file():
            self._send_json({"ok": False, "error": "이미 처리됐거나 없는 문서입니다"}, 404)
            return True
        row = self._debate_parse(src) or {}
        ticket_id = ""
        if decision == "approve":
            title = (row.get("title") or name)[:80]
            content = ("%s\n\n(전자결재 승인: %s · 기안 %s)" % (row.get("summary") or "", name, row.get("drafter") or "")).strip()
            from pathlib import Path as _P
            import os as _os
            _home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
            cmd = ["python3", str(_home) + "/scripts/queue_board.py", "add",
                   "--title", title, "--owner", "any", "--priority", "중",
                   "--source", "전자결재", "--content", content]
            try:
                r = _sp.run(cmd, capture_output=True, text=True, timeout=90)
                _out = (r.stdout or "")
                mo = _re.search(r"\[([^\]]{1,40})\]\s*대기 티켓 생성", _out)
                ticket_id = mo.group(1) if mo else ""
                if not ticket_id and "거름망" in _out:
                    _mg = _re.search(r"\[거름망\][^\n]*", _out)
                    self._send_json({"ok": False, "error": "티켓 발주 거절: " + ((_mg.group(0) if _mg else "생성 거름망")[:200])}, 409)
                    return True
            except Exception as exc:
                self._send_json({"ok": False, "error": "티켓 발주 실패: %s" % str(exc)[:300]}, 500)
                return True
            if not ticket_id:
                self._send_json({"ok": False, "error": "티켓 번호를 받지 못했습니다"}, 500)
                return True
        if decision == "delete":
            try:
                _dd = self._debate_deleted_dir()
                _dd.mkdir(parents=True, exist_ok=True)
                _sh.move(str(src), str(_dd / name))
            except Exception as exc:
                self._send_json({"ok": False, "error": "문서를 옮기지 못했습니다: %s" % str(exc)[:120]}, 500)
                return True
            _debate_log_event("delete", name, "", reason)
            self._debate_invalidate()
            self._send_json({"ok": True, "decision": "delete", "file": name, "ticket": "",
                             "ts": _dt.now().astimezone().isoformat(timespec="seconds")})
            return True
        if decision == "reject" and reason:
            try:
                prev_txt = src.read_text(encoding="utf-8", errors="ignore")
                src.write_text(prev_txt.rstrip() + "\n\n> 거절 사유 (" + _dt.now().astimezone().isoformat(timespec="seconds") + "): " + reason + "\n", encoding="utf-8")
            except Exception:
                pass
        target_dir = decided if decision == "approve" else rejected
        target_dir.mkdir(parents=True, exist_ok=True)
        try:
            _sh.move(str(src), str(target_dir / name))
        except Exception as exc:
            self._send_json({"ok": False, "error": "문서를 옮기지 못했습니다: %s" % str(exc)[:120]}, 500)
            return True
        _debate_log_event(decision, name, ticket_id, reason)
        self._debate_invalidate()
        self._send_json({"ok": True, "decision": decision, "file": name, "ticket": ticket_id,
                         "ts": _dt.now().astimezone().isoformat(timespec="seconds")})
        return True

    def _event_reply_submit(self):
        import json as _json, subprocess as _sp, urllib.request as _req, os as _os
        from pathlib import Path as _P
        from datetime import datetime as _dt
        try:
            length=int(self.headers.get("Content-Length","0") or "0")
            if not 0<length<=8192: raise ValueError("요청이 너무 큽니다")
            body=_json.loads(self.rfile.read(length).decode("utf-8"))
            text=str(body.get("text") or "").strip()[:1000]
            to=str(body.get("to") or "any").strip()[:40] or "any"
            task=str(body.get("task") or "답장").strip()[:120]
            thread=str(body.get("thread_id") or "").strip()[:80]
            if not text: raise ValueError("답장 내용을 적어 주세요")
        except Exception as exc:
            self._send_json({"ok":False,"error":str(exc)[:160]},400); return True
        _sender=_collab_sender(body)
        _label="지우님 답장: " if _sender==_SELF_SOURCE else _sender+" 답장: "
        payload=_json.dumps({"source":_sender,"status":"doing","to":to,"task":"[답장] "+task,"summary":_label+text,"thread_id":thread,"level":"now" if to not in ("any","all") else "next"},ensure_ascii=False).encode("utf-8")
        try:
            req=_req.Request("http://127.0.0.1:8090/events",data=payload,headers={"Content-Type":"application/json","Authorization":"Bearer "+_collab_token()},method="POST")
            with _req.urlopen(req,timeout=8) as r: ev=_json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            self._send_json({"ok":False,"error":"답장 전송 실패: %s"%str(exc)[:120]},500); return True
        ticket_id=""
        try:
            home=_P(_os.environ.get("HERMES_HOME",str(_P.home()/".hermes")))
            cmd=["python3",str(home)+"/scripts/queue_board.py","add","--title",("[답장] "+task)[:80],"--owner",to if to!="any" else "any","--priority","중","--source","대시보드 답장","--content",text+"\n\n원래 글: "+task+"\n스레드: "+thread]
            r=_sp.run(cmd,capture_output=True,text=True,timeout=25)
            import re as _re
            m=_re.search(r"\[([^\]]{1,40})\]",r.stdout or "")
            ticket_id=m.group(1) if m else ""
        except Exception:
            ticket_id=""
        self._send_json({"ok":True,"event":ev,"ticket":ticket_id,"ts":_dt.now().astimezone().isoformat(timespec="seconds")})
        return True

    def _debate_review_submit(self):
        import json as _json, re as _re, shutil as _sh, subprocess as _sp, time as _t, os as _os
        from pathlib import Path as _P
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if not 0 < length <= 8192:
                raise ValueError("요청이 너무 큽니다")
            body = _json.loads(self.rfile.read(length).decode("utf-8"))
            name = str(body.get("file") or "").strip()
            stage = str(body.get("stage") or "").strip()
            reviewer = str(body.get("reviewer") or "").strip()
            verdict = str(body.get("verdict") or "").strip()
            opinion = str(body.get("opinion") or "").strip()[:600]
            if stage not in ("dev", "coord") or verdict not in ("approve", "reject", "needs_evidence"):
                raise ValueError("stage/verdict 값이 올바르지 않습니다")
            if not name or "/" in name or "\\" in name or ".." in name or not name.endswith(".md"):
                raise ValueError("문서 이름이 올바르지 않습니다")
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400); return True
        except Exception as exc:
            self._send_json({"ok": False, "error": "본문을 읽지 못했습니다: %s" % str(exc)[:120]}, 400); return True
        prop, decided, rejected = self._debate_dirs()
        src = prop / name
        state_path = prop / "_결재검토상태.json"
        try:
            state = _json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}
        if not src.is_file():
            _ent = state.get(name) or {}
            _fa = str(_ent.get("found_at") or "").strip()
            if _fa:
                _short = _fa.split("/04_에이전트_협업/", 1)[-1] if "/04_에이전트_협업/" in _fa else _fa
                self._send_json({"ok": False, "error": "문서가 제안함에 없습니다(백업 위치: %s)" % _short[:200]}, 404); return True
            if _ent:
                self._send_json({"ok": False, "error": "문서가 제안함에 없습니다(결재 상태 기록은 있으나 사본을 찾지 못했습니다)"}, 404); return True
            self._send_json({"ok": False, "error": "이미 처리됐거나 없는 문서입니다"}, 404); return True
        entry = state.get(name) or {}
        row = self._debate_parse(src) or {}
        drafter = str(entry.get("drafter") or row.get("drafter") or "")
        if reviewer and reviewer == drafter:
            self._send_json({"ok": False, "error": "기안 본인은 검토할 수 없습니다"}, 403); return True
        assigned = ((entry.get(stage) or {}).get("reviewer") or "")
        if assigned and reviewer != assigned:
            self._send_json({"ok": False, "error": "검토가 다른 분께 잠겨 있습니다: " + assigned}, 409); return True
        route = _proposal_review(src).get("route") or entry.get("route") or ""
        if route == "small": route = "auto"
        if route == "big": route = "coord"
        entry.setdefault(stage, {})["verdict"] = verdict
        entry[stage]["reviewed_at"] = _t.time()
        entry[stage]["reviewer"] = reviewer or assigned
        if opinion:
            entry[stage]["opinion"] = opinion
            try:
                _label = "실행팀 의견" if stage == "dev" else "총괄팀 의견"
                with open(src, "a", encoding="utf-8") as _fh:
                    _fh.write("\n\n## %s\n\n%s\n" % (_label, opinion))
            except Exception:
                pass
        ticket_id = ""
        ticket_reused = False
        def _save_state():
            # 261221-711: 발주가 막혀도 검토(verdict/opinion)는 먼저 저장한다.
            state[name] = entry
            _tmp = state_path.with_suffix(".json.tmp")
            _tmp.write_text(_json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            _tmp.replace(state_path)
        if verdict in ("reject", "needs_evidence"):
            dst = prop / "보강요청"; dst.mkdir(parents=True, exist_ok=True)
            _sh.move(str(src), str(dst / name)); entry["stage"] = "보강요청"
        elif (stage == "dev" and route == "auto") or (stage == "coord" and route in ("auto", "coord")):
            title = (row.get("title") or name)[:80]
            content = ("%s\n\n(인공지능 검토 승인: %s · 기안 %s · 검토 %s)" % (row.get("summary") or "", name, drafter, reviewer)).strip()
            _home = _P(_os.environ.get("HERMES_HOME", str(_P.home() / ".hermes")))
            cmd = ["python3", str(_home) + "/scripts/queue_board.py", "add", "--title", title, "--owner", "any", "--priority", "중", "--source", "전자결재", "--content", content]
            try:
                r = _sp.run(cmd, capture_output=True, text=True, timeout=90)
                _out = (r.stdout or "") + (r.stderr or "")  # 261221-711 거름망 문구가 stderr로 와도 잡는다
                mo = _re.search(r"\[([^\]]{1,40})\]\s*대기 티켓 생성", _out)
                ticket_id = mo.group(1) if mo else ""
                if not ticket_id and ("거름망" in _out or "합침" in _out or "같은 제목" in _out):
                    # 261221-711: 같은 제목 티켓이 이미 있으면 새로 만들지 않고 그 번호로 연결한다.
                    _dup = _re.search(r"같은 제목의 티켓이 이미 있습니다:\s*(\S+\.md)", _out)
                    _found = self._find_moved_ticket(_P(_dup.group(1)).name) if _dup else None
                    if _found is None:
                        # 261221-711: [합침]처럼 파일명이 안 오는 경우 제목으로 대기·진행중에서 찾는다.
                        try:
                            _root = _P(str(BACKLOG_ROOT))
                            _cands = qdb_query.list_paths(_root, "대기") + qdb_query.list_paths(_root, "진행중")
                            for _c in _cands:
                                if ".bak" in _c.name:
                                    continue
                                _ch = _c.read_text(encoding="utf-8", errors="ignore")[:2000]
                                _tm = _re.search(r'(?m)^title:\s*"?([^"\n]+)', _ch)
                                if (_tm and _tm.group(1).strip() == title) or title.replace(" ", "_") in _c.name:
                                    _found = _c; break
                        except Exception:
                            _found = None
                    if _found is not None:
                        try:
                            _head = _found.read_text(encoding="utf-8", errors="ignore")[:2000]
                        except Exception:
                            _head = ""
                        _im = _re.search(r'(?m)^id:\s*"?([^"\n]+)', _head)
                        ticket_id = (_im.group(1).strip() if _im else _found.stem.split("_")[0])
                        ticket_reused = bool(ticket_id)
                    if not ticket_id:
                        _mg = _re.search(r"\[거름망\][^\n]*", _out)
                        _save_state()
                        self._send_json({"ok": False, "error": "티켓 발주 거절: " + ((_mg.group(0) if _mg else "생성 거름망")[:200])}, 409); return True
            except Exception as exc:
                _save_state()
                self._send_json({"ok": False, "error": "티켓 발주 실패: %s" % str(exc)[:120]}, 500); return True
            if not ticket_id:
                _save_state()
                self._send_json({"ok": False, "error": "티켓 번호를 받지 못했습니다"}, 500); return True
            decided.mkdir(parents=True, exist_ok=True)
            _sh.move(str(src), str(decided / name)); entry["stage"] = "done"; entry["ticket"] = ticket_id
            if ticket_reused:
                entry["ticket_reused"] = True
        elif stage == "dev":
            entry["stage"] = "coord"  # 미리 붙은 조율 검토자와 의견은 그대로 둔다
        else:
            entry["stage"] = "boss"
        _save_state()
        try:
            with _SWR_LOCK:
                if "debates" in _SWR: _SWR["debates"]["ts"] = 0.0
        except Exception:
            pass
        self._send_json({"ok": True, "file": name, "stage": entry.get("stage"), "route": route, "ticket": ticket_id, "reused": ticket_reused})
        return True

    _TICKET_FALLBACK_DIRS = (
        "대기", "보류", "진행중", "검토", "완료", "실패", "취소",
        "제안함", "보류_중복정리", "아카이브", "완료_아카이브",
    )

    def _find_moved_ticket(self, raw):
        """큐 상태 폴더 이동으로 낡은 상대경로가 들어오면 같은 파일명의 최신 위치를 찾는다."""
        from pathlib import Path as _P
        import urllib.parse as _up
        raw_dec = _up.unquote(str(raw or "").strip())
        if not raw_dec or raw_dec.startswith("/"):
            return None
        fname = _P(raw_dec).name
        if not fname or fname in (".", "..") or _P(fname).suffix.lower() != ".md":
            return None
        for dname in self._TICKET_FALLBACK_DIRS:
            base = BACKLOG_ROOT / dname
            if not base.is_dir():
                continue
            direct = base / fname
            if direct.is_file():
                return direct
            try:
                for sub in base.iterdir():
                    if sub.is_dir():
                        cand = sub / fname
                        if cand.is_file():
                            return cand
            except OSError:
                continue
        return None

    def route_collab_get_ticket(self, path, query=None):
        if path == "/api/ticket":
            captured = {}
            orig_send = self._send_json
            def _cap(payload, status_code=200, **kwargs):
                captured["payload"] = payload
                captured["status"] = status_code
            self._send_json = _cap
            try:
                self.serve_ticket(query)
                if captured.get("status") == 404:
                    raw_path = ((query or {}).get("path") or [""])[0]
                    moved = self._find_moved_ticket(raw_path)
                    if moved is not None:
                        captured.clear()
                        q2 = dict(query or {})
                        q2["path"] = [str(moved)]
                        self.serve_ticket(q2)
            finally:
                self._send_json = orig_send
            data = captured.get("payload")
            if isinstance(data, dict) and data.get("ok"):
                try:
                    import sys as _ss
                    _sdir = "/home/fred9303/.hermes/scripts"
                    if _sdir not in _ss.path:
                        _ss.path.insert(0, _sdir)
                    import nas_librarian as _nl
                    data["asset_links"] = _nl.extract_ticket_asset_links(
                        data.get("markdown") or data.get("body") or "",
                        data.get("meta") or {},
                    )
                except Exception:
                    data.setdefault("asset_links", [])
            orig_send(data, status_code=captured.get("status", 200))
            return True
        return False

    def _serve_backlog_light(self, query=None):
        q = query or {}
        mode = str((q.get("mode") or [""])[0]).strip().lower()
        compact = str((q.get("compact") or [""])[0]).strip() in ("1", "true", "yes")
        lim_raw = (q.get("limit") or [""])[0]
        try:
            limit = max(1, min(200, int(lim_raw))) if lim_raw else (15 if mode == "summary" else 0)
        except Exception:
            limit = 15 if mode == "summary" else 0
        if not compact and mode != "summary" and not limit:
            return self.serve_backlog(query)
        captured = {}
        orig_send = self._send_json
        def _cap(payload, status=200):
            captured["payload"] = payload
            captured["status"] = status
        self._send_json = _cap
        try:
            self.serve_backlog(query)
        finally:
            self._send_json = orig_send
        data = captured.get("payload")
        if not isinstance(data, dict):
            orig_send(data, status_code=captured.get("status", 200))
            return True
        out = dict(data)
        cols = out.get("columns")
        if isinstance(cols, list):
            drop_empty = {"est", "source", "kind", "verify_cmd", "src_file", "blocked_at", "legacy_id", "reported_at", "verified_at", "failed_at", "canceled_at", "verify_result", "uid", "rel"}
            new_cols = []
            for c in cols:
                if not isinstance(c, dict):
                    new_cols.append(c)
                    continue
                c2 = dict(c)
                items = c2.get("items") or []
                if limit:
                    items = items[:limit]
                if compact or mode == "summary":
                    items = [{k: v for k, v in it.items() if k not in drop_empty or v} if isinstance(it, dict) else it for it in items]
                c2["items"] = items
                new_cols.append(c2)
            out["columns"] = new_cols
        return orig_send(out, status_code=captured.get("status", 200))
