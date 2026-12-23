"""원클릭 운영 라우트 (261220-912 · keyring_4).

GET  /api/ops/impact-top3  → 최근 24시간 완료 티켓 중 사용자 앱(교번·음악·공부·투자·뉴스)
                              실제 변화 3줄 (0원: 파일 머리말만 읽는다, LLM 호출 없음)
POST /api/ops/run-standard → 화이트리스트 5종 서브커맨드만 실행
                              (clean-all · qa-all · deploy-check · queue-health · news-check)
                              임의 셸 명령은 받지 않는다.

server.py 는 444 잠금이라 고치지 않는다. system.py / life.py 에서 한 줄씩 부른다.
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
SCRIPTS = HOME / ".hermes" / "scripts"
RUN_STANDARD = SCRIPTS / "run_standard.py"
QUEUE_ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
STATE_DIR = HOME / ".hermes" / "runtime" / "state"
IMPACT_CACHE = STATE_DIR / "ops_impact_top3_cache.json"
RUN_LOCK = Path("/tmp/ops_run_standard.lock")

KST = timezone(timedelta(hours=9))

# 화이트리스트: 이름 → (서브커맨드 인자, 화면 라벨)
WHITELIST = {
    "clean-all": ([], "청소 점검"),
    "qa-all": ([], "앱 건강검진"),
    "deploy-check": ([], "모듈·서버 점검"),
    "queue-health": ([], "큐 진단"),
    "news-check": ([], "뉴스 점검"),
}
WHITELIST_KO = {
    "clean-all": "청소",
    "qa-all": "전수QA",
    "deploy-check": "재기동체크",
    "queue-health": "큐진단",
    "news-check": "뉴스점검",
}

# 사용자 앱 분류(파일명·제목에서 찾는다)
APP_KEYS = (
    ("교번", ("교번", "shift", "shift-app")),
    ("음악", ("음악", "musewave", "music", "뮤직")),
    ("공부", ("공부", "study", "학습")),
    ("투자", ("투자", "invest", "investment", "증시")),
    ("뉴스", ("뉴스", "news")),
)
IMPACT_WINDOW_HOURS = 24
IMPACT_CACHE_TTL = 30  # 초


def _now_kst():
    return datetime.now(KST)


def _app_of(text):
    t = (text or "").lower()
    for label, keys in APP_KEYS:
        for k in keys:
            if k in t:
                return label
    return ""


def _read_head(path, limit=4000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _front(text, key):
    m = __import__("re").search(r"^%s:\s*\"?(.+?)\"?\s*$" % key, text, __import__("re").M)
    return m.group(1).strip() if m else ""


def _clean_title(t):
    t = str(t or "").strip()
    t = t.replace("[", "[").replace("]", "]")
    if len(t) > 48:
        t = t[:47] + "…"
    return t


def impact_top3():
    """최근 24시간 완료 티켓 중 사용자 앱 변화 3줄. 캐시 60초."""
    now = _now_kst()
    try:
        if IMPACT_CACHE.exists():
            age = time.time() - IMPACT_CACHE.stat().st_mtime
            if 0 <= age < IMPACT_CACHE_TTL:
                c = json.loads(IMPACT_CACHE.read_text(encoding="utf-8"))
                c["cached"] = True
                return c
    except Exception:  # noqa: BLE001
        pass

    out = {"ok": True, "ts": now.isoformat(timespec="seconds"),
           "window_hours": IMPACT_WINDOW_HOURS, "items": [], "count": 0,
           "source": "완료/ 최근 24시간(머리말만 읽음, 0원)", "cached": False}
    done = QUEUE_ROOT / "완료"
    cutoff = time.time() - IMPACT_WINDOW_HOURS * 3600
    cands = []
    try:
        if done.is_dir():
            stack = [done]
            scanned = 0
            while stack and scanned < 4000:
                d = stack.pop()
                try:
                    with os.scandir(d) as it:
                        for e in it:
                            scanned += 1
                            if e.is_dir(follow_symlinks=False):
                                stack.append(Path(e.path))
                                continue
                            if not e.name.endswith(".md"):
                                continue
                            try:
                                st = e.stat()
                            except OSError:
                                continue
                            if st.st_mtime < cutoff:
                                continue
                            cands.append((st.st_mtime, e.path))
                except OSError:
                    continue
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:160]
        return out

    # completed_at 이 있으면 그것으로 24시간을 판정한다(mtime 은 재검증으로 갱신될 수 있다)
    rows = []
    for mtime, p in cands:
        head = _read_head(p, 3500)
        title = _front(head, "title") or Path(p).stem
        app = _app_of(Path(p).name + " " + title)
        if not app:
            continue
        at = _front(head, "completed_at")
        dt = None
        try:
            if at:
                dt = datetime.fromisoformat(at.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=KST)
                dt = dt.astimezone(KST)
        except Exception:  # noqa: BLE001
            dt = None
        if dt is not None:
            if (now - dt).total_seconds() > IMPACT_WINDOW_HOURS * 3600:
                continue
            if dt > now + timedelta(minutes=5):
                continue
        when = dt.strftime("%H:%M") if dt else datetime.fromtimestamp(mtime, KST).strftime("%H:%M")
        rows.append((dt.timestamp() if dt else mtime, app, _front(head, "id") or "", title, when))

    rows.sort(reverse=True)
    picked = []
    seen_title = set()
    for _ts, app, tid, title, when in rows:
        if title in seen_title:
            continue
        seen_title.add(title)
        picked.append({"app": app, "ticket": tid,
                       "title": _clean_title(title), "at": when,
                       "line": "%s · %s (%s)" % (app, _clean_title(title), when)})
        if len(picked) >= 3:
            break

    out["items"] = picked
    out["count"] = len(picked)
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = IMPACT_CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        tmp.replace(IMPACT_CACHE)
    except Exception:  # noqa: BLE001
        pass
    return out


POST_ONLY_PATHS = ("/api/ops/run-standard",)


def _clean_brief_title(text):
    import re as _re
    s = str(text or "")
    s = _re.sub(r"\[[^\]]*\]", " ", s)
    s = _re.sub(r"\b\d{6}-[A-Z0-9][A-Z0-9\-]*\b", " ", s)
    s = _re.sub(r"\b[\w\uAC00-\uD7A3-]+\.(?:html|js|json|md|sh|py|db|css)\b", " ", s, flags=_re.I)
    s = _re.sub(r"\s+", " ", s).strip()
    return s[:72]


def morning_card_data(query=None):
    """GET /api/morning-card — 10초 아침 성적표 데이터 (0원, LLM 호출 없음)."""
    q = query or {}
    v1_q = (q.get("morning_card_v1") or q.get("v1") or [""])[0]
    if str(v1_q).strip() == "0":
        enabled = False
    elif str(v1_q).strip() == "1":
        enabled = True
    else:
        enabled = os.getenv("MORNING_CARD_V1", "1") != "0"

    now_iso = _now_kst().isoformat(timespec="seconds")
    if not enabled:
        return {"ok": True, "enabled": False, "ts": now_iso}

    # 1) 상태 배지 1줄 (연결 정상 / 잠깐 지연 / 확인 필요)
    fails = []
    load1 = None
    hb_path = HOME / ".hermes" / "state" / "outbox_heartbeat.json"
    if hb_path.exists():
        try:
            hb = json.loads(hb_path.read_text(encoding="utf-8"))
            fails = list(hb.get("contract_fails") or [])
            if hb.get("load1") is not None:
                load1 = float(hb.get("load1"))
        except Exception:
            pass
    if load1 is None:
        try:
            load1 = float(Path("/proc/loadavg").read_text().split()[0])
        except Exception:
            load1 = None

    if fails:
        status_badge, status_level = "확인 필요", "error"
        status_detail = f"점검 항목 {len(fails)}건"
    elif (load1 is not None and load1 >= 8.0) or not QUEUE_ROOT.exists():
        status_badge, status_level = "잠깐 지연", "warn"
        status_detail = "집계 대기" if not QUEUE_ROOT.exists() else f"부하 {round(load1, 1)}"
    else:
        status_badge, status_level = "연결 정상", "ok"
        status_detail = "정상 동작 중"

    # 2) 어제 달라진 것 최대 3줄
    changes = []
    changes_note = ""
    if not (QUEUE_ROOT / "완료").exists():
        changes_note = "집계 대기"
    else:
        try:
            imp = impact_top3()
            for it in (imp.get("items") or [])[:3]:
                ttl = _clean_brief_title(it.get("title") or it.get("line") or "")
                if ttl:
                    changes.append({
                        "app": it.get("app") or "",
                        "title": ttl,
                        "at": it.get("at") or "",
                    })
        except Exception:
            changes_note = "집계 대기"

    # 3) 결재 버튼 최대 3개 (score 상위, 0건이면 "오늘 누를 것 없음")
    approvals = []
    approvals_note = ""
    prop_dir = QUEUE_ROOT / "제안함"
    if not prop_dir.exists():
        approvals_note = "집계 대기"
    else:
        try:
            slib = str(HOME / ".hermes" / "shared" / "lib")
            if slib not in sys.path:
                sys.path.insert(0, slib)
            from priority_score import score_ticket  # type: ignore
        except Exception:
            score_ticket = None

        scored = []
        for pf in sorted(prop_dir.glob("*.md")):
            nm = pf.name
            if nm.startswith(("_", "근거없음")) or ".bak" in nm:
                continue
            head = _read_head(pf, 3000)
            if not head:
                continue
            ttl = _front(head, "title")
            if not ttl:
                import re as _re
                mh = _re.search(r"(?m)^#\s+(.+)$", head)
                ttl = mh.group(1).strip() if mh else pf.stem
            try:
                mtime = pf.stat().st_mtime
            except OSError:
                mtime = time.time()
            meta = {
                "title": ttl,
                "origin": _front(head, "origin"),
                "severity": _front(head, "severity"),
                "created_ts": mtime,
            }
            sc_res = score_ticket(meta, head) if score_ticket else {"score": 50, "tier": "normal"}
            scored.append((
                int(sc_res.get("score", 50)),
                mtime,
                {
                    "file": nm,
                    "title": _clean_brief_title(ttl) or nm,
                    "score": int(sc_res.get("score", 50)),
                    "tier": sc_res.get("tier", "normal"),
                },
            ))
        scored.sort(key=lambda x: (-x[0], x[1]))
        approvals = [row for _, _, row in scored[:3]]

    # 4) 전체 큐 요약 (결측/실패 시 "집계 대기", 0원 오표시 금지)
    queue_counts = {}
    for col in ("대기", "진행중", "보류", "제안함", "완료"):
        dpath = QUEUE_ROOT / col
        if dpath.exists():
            try:
                if col == "진행중":
                    _ps = list(dpath.glob("*.md")) + list(dpath.glob("*/*.md"))
                    queue_counts[col] = sum(1 for p in _ps if not p.name.startswith("_") and ".bak" not in p.name)
                else:
                    queue_counts[col] = sum(1 for p in dpath.glob("*.md") if not p.name.startswith("_") and ".bak" not in p.name)
            except OSError:
                queue_counts[col] = "집계 대기"
        else:
            queue_counts[col] = "집계 대기"

    return {
        "ok": True,
        "enabled": True,
        "ts": now_iso,
        "status": {"badge": status_badge, "level": status_level, "detail": status_detail},
        "changes": changes,
        "changes_note": changes_note or ("어제 완료된 변화가 아직 없어요" if not changes else ""),
        "approvals": approvals,
        "approvals_empty": approvals_note or ("오늘 누를 것 없음" if not approvals else ""),
        "queue_counts": queue_counts,
        "cost_text": "집계 대기",
    }


def handle_ops_get(handler, path, query=None):
    """GET /api/ops/impact-top3, /api/morning-card — 다른 GET 이면 False.

    261220-912: /api/ops/run-standard 는 POST 전용이다. GET 으로 오면 라우트가
    없는 것처럼 404 로 흘리지 않고 405 + Allow 헤더로 답한다(실측 게이트가
    메서드를 무시하고 GET 으로 찌를 때 '라우트 없음' 오판을 막는다).
    """
    if path in POST_ONLY_PATHS:
        try:
            handler.send_response(405)
            handler.send_header("Allow", "POST")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
        except Exception:  # noqa: BLE001
            pass
        return True
    if path == "/api/morning-card":
        try:
            handler._send_json(morning_card_data(query))
        except Exception as exc:  # noqa: BLE001
            handler._send_json({"ok": False, "error": "morning_card_failed: %s" % str(exc)[:160]}, 503)
        return True
    if path != "/api/ops/impact-top3":
        return False
    try:
        d = impact_top3()
        verdict = []
        for it in d.get("items", []):
            verdict.append(it.get("line", ""))
        d["lines"] = verdict[:3]
        handler._send_json(d)
    except Exception as exc:  # noqa: BLE001
        handler._send_json({"ok": False, "error": "impact_top3_failed: %s" % str(exc)[:160]}, 503)
        return True
    return True


def _same_origin(handler):
    try:
        o = urllib.parse.urlparse(handler.headers.get("Origin", ""))
        return o.netloc == handler.headers.get("Host") and o.scheme in ("http", "https")
    except Exception:  # noqa: BLE001
        return False


def _run_one(sub, timeout=60):
    """화이트리스트 1종 실행, 핵심 3줄 반환."""
    t0 = time.time()
    cp = subprocess.run(
        [sys.executable, str(RUN_STANDARD), sub],
        capture_output=True, text=True, timeout=timeout,
    )
    lines = [ln.strip() for ln in ((cp.stdout or "") + "\n" + (cp.stderr or "")).splitlines() if ln.strip()]
    picked = []
    for ln in lines:
        if ln.startswith("exit:") or ln.startswith("ERR:"):
            continue
        picked.append(ln[:200])
        if len(picked) >= 3:
            break
    if not picked:
        picked = ["(출력 없음 — rc=%s)" % cp.returncode]
    return {"sub": sub, "label": WHITELIST_KO.get(sub, sub),
            "rc": cp.returncode, "ok": cp.returncode == 0,
            "lines": picked, "elapsed_s": round(time.time() - t0, 2)}


def handle_ops_post(handler, post_path, query=None):
    """POST /api/ops/run-standard — 화이트리스트 5종만."""
    if post_path != "/api/ops/run-standard":
        return False
    if not _same_origin(handler):
        handler._send_json({"ok": False, "error": "Same-origin request required"}, 403)
        return True
    if not RUN_STANDARD.exists():
        handler._send_json({"ok": False, "error": "run_standard.py 없음"}, 503)
        return True
    try:
        n = int(handler.headers.get("Content-Length", "0") or "0")
    except ValueError:
        n = 0
    if n > 4096:
        handler._send_json({"ok": False, "error": "본문이 너무 큽니다"}, 400)
        return True
    raw = handler.rfile.read(n) if 0 < n <= 4096 else b""
    try:
        body = json.loads(raw.decode("utf-8") or "{}") if raw else {}
        if not isinstance(body, dict):
            body = {}
    except Exception:  # noqa: BLE001
        handler._send_json({"ok": False, "error": "JSON 본문이 아닙니다"}, 400)
        return True
    sub = str(body.get("sub") or body.get("cmd") or "").strip()
    if sub not in WHITELIST:
        handler._send_json({"ok": False, "error": "허용되지 않은 명령입니다",
                            "allowed": sorted(WHITELIST.keys())}, 400)
        return True
    # 같은 시각 한 건만(단순 잠금 락: 60초 지난 락은 무시)
    try:
        if RUN_LOCK.exists() and (time.time() - RUN_LOCK.stat().st_mtime) < 60:
            handler._send_json({"ok": False, "error": "다른 명령이 실행 중입니다"}, 429)
            return True
        RUN_LOCK.write_text(str(time.time()), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    try:
        res = _run_one(sub)
        res["at"] = _now_kst().isoformat(timespec="seconds")
        res["label_ko"] = WHITELIST_KO.get(sub, sub)
        handler._send_json(res)
    except subprocess.TimeoutExpired:
        handler._send_json({"ok": False, "sub": sub, "error": "시간 초과(60초)"}, 200)
    except Exception as exc:  # noqa: BLE001
        handler._send_json({"ok": False, "sub": sub, "error": str(exc)[:160]}, 503)
    finally:
        try:
            RUN_LOCK.unlink()
        except OSError:
            pass
    return True
