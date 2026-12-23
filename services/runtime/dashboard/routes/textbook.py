"""교재 취향 원클릭 피드백 라우트 (261221-TB-PREF1).

GET  /api/textbook/pref?scope=ict_chart     -> 현재 취향 5축 + 선호 일치도 + 칩 목록
POST /api/textbook/feedback {scope, feedback, doc_id} -> 기록 + EWMA 재집계 결과

server.py 는 잠금이라 고치지 않는다. ops_quick 패턴대로 system.py(GET)·
life.py(POST)에서 한 줄씩 위임받는다. 공부(study_*)/투자(ict_*) 저장소는
textbook_pref.py 가 물리 분리한다.
끄기: TEXTBOOK_PREF_V1=0 / TEXTBOOK_FEEDBACK_V1=0 (모듈이 판단).
"""
import importlib.util
import json
import os
import urllib.parse
from pathlib import Path

_PREF_PATH = Path.home() / ".hermes" / "scripts" / "textbook_pref.py"
_mod = None


def _pref():
    global _mod
    if _mod is None:
        spec = importlib.util.spec_from_file_location("textbook_pref", _PREF_PATH)
        _mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_mod)
    return _mod


def _chips(mod):
    return [{"key": k, "label": mod.FEEDBACK_LABELS[k]} for k in mod.FEEDBACK]


def handle_textbook_get(handler, path, query=None):
    if path == "/api/textbook/feedback":
        try:
            handler.send_response(405)
            handler.send_header("Allow", "POST")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
        except Exception:
            pass
        return True
    if path != "/api/textbook/pref":
        return False
    q = urllib.parse.parse_qs(query or "")
    scope = (q.get("scope") or ["ict"])[0]
    try:
        mod = _pref()
        pref = mod.load_pref(scope)
        handler._send_json({
            "ok": True, "scope": pref["scope"], "pref": pref,
            "chips": _chips(mod),
            "pref_block": mod.pref_block(scope),
            "paper_ui": os.environ.get("PAPER_UI_V1", "1") != "0",
        })
    except ValueError as exc:
        handler._send_json({"ok": False, "error": str(exc)[:200]}, 400)
    except Exception as exc:  # noqa: BLE001
        handler._send_json({"ok": False, "error": "textbook_pref_failed: %s"
                            % str(exc)[:160]}, 503)
    return True


def _same_origin(handler):
    try:
        o = urllib.parse.urlparse(handler.headers.get("Origin", ""))
        return o.netloc == handler.headers.get("Host") and o.scheme in ("http", "https")
    except Exception:  # noqa: BLE001
        return False


def handle_textbook_post(handler, post_path, query=None):
    if post_path != "/api/textbook/feedback":
        return False
    if not _same_origin(handler):
        handler._send_json({"ok": False, "error": "Same-origin request required"}, 403)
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
    try:
        mod = _pref()
        result = mod.record_feedback(
            body.get("scope") or "ict", str(body.get("feedback") or ""),
            doc_id=str(body.get("doc_id") or ""))
        handler._send_json(result, 200 if result.get("ok") else 503)
    except ValueError as exc:
        handler._send_json({"ok": False, "error": str(exc)[:200]}, 400)
    except Exception as exc:  # noqa: BLE001
        handler._send_json({"ok": False, "error": "textbook_feedback_failed: %s"
                            % str(exc)[:160]}, 503)
    return True
