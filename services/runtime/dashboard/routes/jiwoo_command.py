"""261218-72: 어디서나 지우님 승인 — 단일 승인 통로 /api/jiwoo-command.

- GET  /api/jiwoo-command            → 최근 명령 목록 + 대기 건수
- POST /api/jiwoo-command            → {action:"submit"|"approve"|"reject", ...}
    submit : {target, prompt}  → 대기 상태로 기록
    approve/reject : {id, reason?} → 상태 변경 + events.jsonl 한 줄

상태 파일: ~/.hermes/state/jiwoo_command.json  (원자적 쓰기)
목표: 승인은 한 곳으로 모으고, 지우님 승인 없이는 실행하지 않는다.
"""
from __future__ import annotations

import json
import os
import urllib.parse
from datetime import datetime
from pathlib import Path

STATE_PATH = Path(os.path.expanduser("~/.hermes/state/jiwoo_command.json"))
EVENTS_PATH = Path(
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/events.jsonl"
)
MAX_ITEMS = 60
TARGETS = {
    "coord": "총괄팀",
    "gemini": "제미나이",
    "dev": "실행팀",
    "hermes": "헤르메스",
}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _load() -> dict:
    try:
        d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d
    except Exception:
        pass
    return {"items": []}


def _save(data: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def _event(text: str, status: str = "note") -> None:
    try:
        row = {
            "ts": _now(),
            "source": "지우님 승인",
            "to": "all",
            "status": status,
            "task": text[:200],
            "summary": text[:400],
        }
        with EVENTS_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _same_origin(handler) -> bool:
    origin = urllib.parse.urlparse(handler.headers.get("Origin", ""))
    host = handler.headers.get("Host", "")
    return origin.netloc == host and origin.scheme in ("http", "https")


def _publish_refresh() -> None:
    """다른 화면(협업관제 SSE)이 1초 안에 다시 읽도록 redis 로 알린다.

    261218-72 후속(keyring1-1): 승인/반려는 events.jsonl 에만 남아서
    다른 탭은 15초 폴링을 기다려야 했다. SSE 리스너가 듣는 채널로 신호를 보낸다.
    redis 가 없거나 끊겨도 저장 자체는 이미 끝났으므로 조용히 넘어간다.
    """
    try:
        import redis as _redis
        _rc = _redis.Redis(host="127.0.0.1", port=6379,
                           socket_connect_timeout=0.3, socket_timeout=0.5)
        _rc.publish("hermes:collab:refresh", "jiwoo-command")
    except Exception:
        pass


def serve_get(handler, query=None) -> bool:
    data = _load()
    items = data.get("items", [])
    pending = sum(1 for it in items if it.get("status") == "pending")
    handler._send_json(
        {
            "ok": True,
            "items": items[:30],
            "pending": pending,
            "total": len(items),
            "targets": TARGETS,
            "ts": _now(),
        }
    )
    return True


def serve_post(handler) -> bool:
    if not _same_origin(handler):
        handler._send_json({"ok": False, "error": "Same-origin request required"}, 403)
        return True
    try:
        length = int(handler.headers.get("Content-Length", "0") or "0")
        if not 0 < length <= 8192:
            raise ValueError("요청 크기를 확인해 주세요 (8KB까지)")
        body = json.loads(handler.rfile.read(length).decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("요청 형식이 달라요")
    except Exception as exc:
        handler._send_json({"ok": False, "error": str(exc)[:160]}, 400)
        return True

    action = str(body.get("action") or "").strip()
    data = _load()
    items = data.get("items", [])

    if action == "submit":
        target = str(body.get("target") or "coord").strip()[:20] or "coord"
        prompt = str(body.get("prompt") or "").strip()[:2000]
        if not prompt:
            handler._send_json({"ok": False, "error": "지시 내용이 비어 있어요"}, 400)
            return True
        now = _now()
        item = {
            "id": "jc_" + datetime.now().strftime("%Y%m%d_%H%M%S"),
            "ts": now,
            "target": target,
            "target_label": TARGETS.get(target, target),
            "prompt": prompt,
            "status": "pending",
            "decided_at": "",
            "reason": "",
        }
        items.insert(0, item)
        data["items"] = items[:MAX_ITEMS]
        _save(data)
        _publish_refresh()
        _event("지우님 승인 대기: [%s] %s" % (item["target_label"], prompt[:160]), "pending")
        handler._send_json({"ok": True, "item": item, "pending": sum(1 for x in data["items"] if x.get("status") == "pending")})
        return True

    if action in ("approve", "reject"):
        cid = str(body.get("id") or "").strip()
        if not cid:
            handler._send_json({"ok": False, "error": "id 가 필요해요"}, 400)
            return True
        hit = None
        for it in items:
            if it.get("id") == cid:
                hit = it
                break
        if not hit:
            handler._send_json({"ok": False, "error": "그런 명령이 없어요"}, 404)
            return True
        if hit.get("status") != "pending":
            handler._send_json({"ok": False, "error": "이미 처리된 명령이에요 (%s)" % hit.get("status")}, 409)
            return True
        hit["status"] = "approved" if action == "approve" else "rejected"
        hit["decided_at"] = _now()
        hit["reason"] = str(body.get("reason") or "").strip()[:400]
        _save(data)
        _publish_refresh()
        word = "승인" if action == "approve" else "반려"
        _event("지우님 %s: [%s] %s" % (word, hit.get("target_label", ""), hit.get("prompt", "")[:160]),
               "next" if action == "approve" else "note")
        handler._send_json({"ok": True, "item": hit})
        return True

    handler._send_json({"ok": False, "error": "action 은 submit, approve, reject 중 하나여야 해요"}, 400)
    return True
