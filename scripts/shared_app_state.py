#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shared_app_state.py — 전 앱 공통 개인 상태 10필드 계약 (2026-12-29 슬롯4).

한 줄 요약
  `settings · resume · bookmark · check` 4종 상태를 서버(SQLite 또는 파일) 정본에 두고
  `localStorage`는 표시 캐시로만 쓴다. 새 계정 시스템·독립 DB 데몬을 만들지 않는다.
  경량 SQLite 1파일(기본 ~/.hermes/data/shared_app_state.db) · 파일 어댑터 · 표준 라이브러리 HTTP 어댑터.

논리 10필드 (그대로 계약)
  profile_id · app_id · state_type(settings|resume|bookmark|check) · state_key · value
  revision · updated_at · device_id · operation_id · archived_at

규칙
  · 적용 우선순위: 기기별 재정의(device_id=<기기>) → 사용자 공통(device_id='user') → 앱 기본값 → 없음.
  · 충돌: 단순 최신 시각(LWW) 승리 금지. `revision`(CAS) 비교 → 다르면 conflict와 안내 문구
          "다른 기기에서 8장까지 읽었어요. [이어보기] [유지]" 를 돌려준다(선택은 호출자/사용자가 한다).
  · 중복 반영 방지: `operation_id` 고유 — 같은 op를 다시 보내면 applied=False · duplicate=True.
  · 삭제 0: `archive`는 archived_at만 채운다(SQL DELETE 없음).
  · 운동 세트 원본·시험 결과 원본·교번 변경 원본은 각 앱 정본에 두고 여기에는 포인터/설정만 둔다.

롤백(1초)
  SHARED_APP_STATE_V1=0 → 읽기는 disabled, 쓰기는 거부(파일·DB 무변경) rc 0.

CLI
  python3 ~/.hermes/scripts/shared_app_state.py --selftest
  python3 ~/.hermes/scripts/shared_app_state.py put --profile p1 --app study --type settings --key theme --value '{"v":"dark"}' --device user --expected 0
  python3 ~/.hermes/scripts/shared_app_state.py get|resolve|archive|list ...
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCHEMA = "shared_app_state/v1"
VERSION = "1.0.0"
ENV_FLAG = "SHARED_APP_STATE_V1"
KST = dt.timezone(dt.timedelta(hours=9))

STATE_TYPES = ("settings", "resume", "bookmark", "check")
FIELDS = ("profile_id", "app_id", "state_type", "state_key", "value",
          "revision", "updated_at", "device_id", "operation_id", "archived_at")
USER_DEVICE = "user"   # 사용자 공통(모든 기기 공유) 범위. 기기별 재정의는 실제 device_id 값.
DEFAULT_DB = "~/.hermes/data/shared_app_state.db"
MAX_VALUE_CHARS = 65536


def is_enabled() -> bool:
    return str(os.environ.get(ENV_FLAG, "1")).strip() != "0"


def now_iso(now: dt.datetime | None = None) -> str:
    return (now or dt.datetime.now(KST)).isoformat(timespec="seconds")


def _disabled(op: str) -> dict[str, Any]:
    return {"ok": False, "disabled": True, "env": ENV_FLAG + "=0", "op": op, "schema": SCHEMA}


def _json_text(value: Any) -> str:
    txt = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(txt) > MAX_VALUE_CHARS:
        raise ValueError("value too large")
    return txt


def _load_value(txt: Any) -> Any:
    if txt is None:
        return None
    if isinstance(txt, (dict, list)):
        return txt
    try:
        return json.loads(str(txt))
    except (ValueError, TypeError):
        return txt


def _validate(profile_id: Any, app_id: Any, state_type: Any, state_key: Any,
              device_id: Any, expected_revision: Any) -> None:
    for name, v in (("profile_id", profile_id), ("app_id", app_id), ("state_key", state_key)):
        if not isinstance(v, str) or not v.strip() or len(v) > 128:
            raise ValueError(f"{name} must be a non-empty string <= 128")
    if state_type not in STATE_TYPES:
        raise ValueError(f"state_type must be one of {STATE_TYPES}")
    if not isinstance(device_id, str) or not device_id.strip() or len(device_id) > 64:
        raise ValueError("device_id must be a non-empty string <= 64")
    if expected_revision is not None:
        int(expected_revision)


def contract_fields() -> list[str]:
    return list(FIELDS)


def _conflict_message(current: dict[str, Any], incoming_value: Any) -> str:
    """충돌 안내 — 읽기 이어보기 예시 문구를 그대로 만든다."""
    val = _load_value(current.get("value"))
    if current.get("state_type") == "resume" and isinstance(val, dict):
        page = val.get("chapter") or val.get("page")
        if page is None and isinstance(val.get("position"), dict):
            page = val["position"].get("chapter") or val["position"].get("page")
        if isinstance(page, (int, float)) or (isinstance(page, str) and page.strip().isdigit()):
            return f"다른 기기에서 {int(page)}장까지 읽었어요. [이어보기] [유지]"
    return "다른 기기에서 더 최신 기록이 있어요. [이어보기] [유지]"


def _evaluate_put(current: dict[str, Any] | None, *, value_text: str,
                  profile_id: str, app_id: str, state_type: str, state_key: str,
                  device_id: str, operation_id: str, expected_revision: int | None,
                  now: str) -> dict[str, Any]:
    """순수 CAS 판정 — current가 None이면 신규(revision 1)."""
    cur_rev = int(current.get("revision") or 0) if current else 0
    exp = 0 if expected_revision is None else int(expected_revision)
    if cur_rev != exp:
        cur_out = dict(current) if current else None
        if cur_out is not None:
            cur_out["value"] = _load_value(cur_out.get("value"))
        return {
            "ok": False, "conflict": True, "applied": False, "duplicate": False,
            "current_revision": cur_rev, "expected_revision": exp,
            "current": cur_out,
            "message": _conflict_message(current, value_text) if current else
                       "다른 기기에서 먼저 기록했어요. [이어보기] [유지]",
            "choices": ["이어보기", "유지"],
            "instruction": "이어보기=상대 기록을 채택, 유지=현재 revision으로 다시 보내 덮어쓰기.",
        }
    row = {
        "profile_id": profile_id, "app_id": app_id, "state_type": state_type,
        "state_key": state_key, "value": value_text, "revision": cur_rev + 1,
        "updated_at": now, "device_id": device_id, "operation_id": operation_id,
        "archived_at": None,
    }
    return {"ok": True, "conflict": False, "applied": True, "duplicate": False,
            "action": "update" if current else "insert", "row": row, "revision": row["revision"]}


def _public_row(row: dict[str, Any]) -> dict[str, Any]:
    """10필드 그대로 + value는 원래 타입으로 복원."""
    out = {k: row.get(k) for k in FIELDS}
    out["value"] = _load_value(row.get("value"))
    return out


# ───────────────────────── SQLite 정본 ─────────────────────────
class SQLiteStateStore:
    def __init__(self, db_path: str | os.PathLike | None = None):
        if db_path is None:
            db_path = os.environ.get("SHARED_APP_STATE_DB") or DEFAULT_DB
        self.db_path = Path(str(db_path)).expanduser()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(self.db_path), timeout=20, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=20000")
        try:
            con.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        con.execute(
            """CREATE TABLE IF NOT EXISTS app_state (
                profile_id TEXT NOT NULL,
                app_id TEXT NOT NULL,
                state_type TEXT NOT NULL CHECK(state_type IN ('settings','resume','bookmark','check')),
                state_key TEXT NOT NULL,
                value TEXT NOT NULL DEFAULT 'null',
                revision INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL,
                device_id TEXT NOT NULL DEFAULT 'user',
                operation_id TEXT NOT NULL DEFAULT '',
                archived_at TEXT,
                PRIMARY KEY (profile_id, app_id, state_type, state_key, device_id)
            )"""
        )
        con.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_app_state_operation "
            "ON app_state(operation_id) WHERE operation_id <> ''"
        )
        return con

    @staticmethod
    def _row(row: sqlite3.Row | dict | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def _find_op(self, con: sqlite3.Connection, operation_id: str) -> dict[str, Any] | None:
        if not operation_id:
            return None
        r = con.execute("SELECT * FROM app_state WHERE operation_id=?", (operation_id,)).fetchone()
        return self._row(r)

    def _current(self, con: sqlite3.Connection, profile_id: str, app_id: str,
                 state_type: str, state_key: str, device_id: str) -> dict[str, Any] | None:
        r = con.execute(
            "SELECT * FROM app_state WHERE profile_id=? AND app_id=? AND state_type=? "
            "AND state_key=? AND device_id=?",
            (profile_id, app_id, state_type, state_key, device_id),
        ).fetchone()
        return self._row(r)

    def put(self, profile_id: str, app_id: str, state_type: str, state_key: str, value: Any, *,
            device_id: str = USER_DEVICE, operation_id: str = "",
            expected_revision: int | None = None, now: dt.datetime | None = None) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("put")
        _validate(profile_id, app_id, state_type, state_key, device_id, expected_revision)
        value_text = _json_text(value)
        operation_id = str(operation_id or "")
        ts = now_iso(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            if operation_id:
                op_row = self._find_op(con, operation_id)
                if op_row is not None:
                    con.execute("COMMIT")
                    return {"ok": True, "applied": False, "duplicate": True, "conflict": False,
                            "revision": int(op_row["revision"]), "item": _public_row(op_row),
                            "operation_id": operation_id}
            current = self._current(con, profile_id, app_id, state_type, state_key, device_id)
            res = _evaluate_put(current, value_text=value_text, profile_id=profile_id, app_id=app_id,
                                state_type=state_type, state_key=state_key, device_id=device_id,
                                operation_id=operation_id, expected_revision=expected_revision, now=ts)
            if res.get("conflict"):
                con.execute("COMMIT")
                return res
            row = res["row"]
            if res["action"] == "insert":
                con.execute(
                    "INSERT INTO app_state (profile_id, app_id, state_type, state_key, value, revision,"
                    " updated_at, device_id, operation_id, archived_at) VALUES (?,?,?,?,?,?,?,?,?,NULL)",
                    (row["profile_id"], row["app_id"], row["state_type"], row["state_key"],
                     row["value"], row["revision"], row["updated_at"], row["device_id"], row["operation_id"]),
                )
            else:
                con.execute(
                    "UPDATE app_state SET value=?, revision=?, updated_at=?, operation_id=?, archived_at=NULL "
                    "WHERE profile_id=? AND app_id=? AND state_type=? AND state_key=? AND device_id=?",
                    (row["value"], row["revision"], row["updated_at"], row["operation_id"],
                     profile_id, app_id, state_type, state_key, device_id),
                )
            con.execute("COMMIT")
            return {"ok": True, "conflict": False, "applied": True, "duplicate": False,
                    "action": res["action"], "revision": row["revision"],
                    "item": _public_row(self._current(con, profile_id, app_id, state_type, state_key, device_id)),
                    "operation_id": operation_id}
        except sqlite3.IntegrityError:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            if operation_id:
                op_row = self._find_op(con, operation_id)
                if op_row is not None:
                    return {"ok": True, "applied": False, "duplicate": True, "conflict": False,
                            "revision": int(op_row["revision"]), "item": _public_row(op_row),
                            "operation_id": operation_id}
            raise
        finally:
            con.close()

    def get(self, profile_id: str, app_id: str, state_type: str, state_key: str,
            device_id: str = USER_DEVICE, *, include_archived: bool = False) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("get")
        con = self._connect()
        try:
            row = self._current(con, profile_id, app_id, state_type, state_key, device_id)
        finally:
            con.close()
        if row is None or (row.get("archived_at") and not include_archived):
            return {"ok": True, "found": False, "item": None}
        return {"ok": True, "found": True, "item": _public_row(row)}

    def resolve(self, profile_id: str, app_id: str, state_type: str, state_key: str,
                device_id: str, defaults: Any = None) -> dict[str, Any]:
        """기기별 재정의 → 사용자 공통 → 앱 기본값 → 없음."""
        if not is_enabled():
            return _disabled("resolve")
        _validate(profile_id, app_id, state_type, state_key, device_id, None)
        chain: list[dict[str, Any]] = []
        checked: list[str] = []
        con = self._connect()
        try:
            if device_id != USER_DEVICE:
                checked.append(f"device:{device_id}")
                drow = self._current(con, profile_id, app_id, state_type, state_key, device_id)
                if drow and not drow.get("archived_at"):
                    chain.append({"scope": "device", "device_id": device_id, "row": drow})
            checked.append(f"user:{USER_DEVICE}")
            urow = self._current(con, profile_id, app_id, state_type, state_key, USER_DEVICE)
            if urow and not urow.get("archived_at"):
                chain.append({"scope": "user", "device_id": USER_DEVICE, "row": urow})
        finally:
            con.close()
        if chain:
            top = chain[0]
            row = top["row"]
            return {"ok": True, "source": top["scope"], "value": _load_value(row["value"]),
                    "revision": int(row["revision"]), "item": _public_row(row),
                    "checked": checked, "fallback_chain": [c["scope"] for c in chain]}
        if defaults is not None:
            return {"ok": True, "source": "default", "value": defaults, "revision": 0,
                    "item": None, "checked": checked + ["app_default"]}
        return {"ok": True, "source": "none", "value": None, "revision": 0,
                "item": None, "checked": checked + ["app_default"]}

    def archive(self, profile_id: str, app_id: str, state_type: str, state_key: str,
                device_id: str = USER_DEVICE, *, expected_revision: int | None = None,
                operation_id: str = "", now: dt.datetime | None = None) -> dict[str, Any]:
        """소프트 보관 — archived_at만 채운다(DELETE 없음)."""
        if not is_enabled():
            return _disabled("archive")
        _validate(profile_id, app_id, state_type, state_key, device_id, expected_revision)
        ts = now_iso(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            if operation_id:
                op_row = self._find_op(con, operation_id)
                if op_row is not None:
                    con.execute("COMMIT")
                    return {"ok": True, "applied": False, "duplicate": True, "conflict": False,
                            "revision": int(op_row["revision"]), "item": _public_row(op_row)}
            current = self._current(con, profile_id, app_id, state_type, state_key, device_id)
            if current is None:
                con.execute("COMMIT")
                return {"ok": False, "found": False, "error": "not_found"}
            cur_rev = int(current["revision"])
            if expected_revision is not None and int(expected_revision) != cur_rev:
                con.execute("COMMIT")
                cur_out = _public_row(current)
                return {"ok": False, "conflict": True, "current_revision": cur_rev,
                        "expected_revision": int(expected_revision), "current": cur_out,
                        "message": _conflict_message(current, None), "choices": ["이어보기", "유지"]}
            new_rev = cur_rev + 1
            con.execute(
                "UPDATE app_state SET archived_at=?, revision=?, updated_at=?, operation_id=? "
                "WHERE profile_id=? AND app_id=? AND state_type=? AND state_key=? AND device_id=?",
                (ts, new_rev, ts, str(operation_id or ""), profile_id, app_id, state_type, state_key, device_id),
            )
            con.execute("COMMIT")
            return {"ok": True, "applied": True, "archived_at": ts, "revision": new_rev}
        finally:
            con.close()

    def list_states(self, profile_id: str | None = None, app_id: str | None = None,
                    state_type: str | None = None, *, include_archived: bool = False) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("list")
        sql = "SELECT * FROM app_state WHERE 1=1"
        args: list[Any] = []
        if profile_id:
            sql += " AND profile_id=?"; args.append(profile_id)
        if app_id:
            sql += " AND app_id=?"; args.append(app_id)
        if state_type:
            sql += " AND state_type=?"; args.append(state_type)
        if not include_archived:
            sql += " AND archived_at IS NULL"
        sql += " ORDER BY profile_id, app_id, state_type, state_key, device_id"
        con = self._connect()
        try:
            rows = [dict(r) for r in con.execute(sql, args).fetchall()]
        finally:
            con.close()
        return {"ok": True, "count": len(rows), "items": [_public_row(r) for r in rows]}


# ───────────────────────── 파일 어댑터 ─────────────────────────
def _safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9가-힣._-]", "_", str(s))[:80] or "_"


class FileStateStore:
    """같은 계약을 JSON 파일 정본으로 — 앱별 소형 저장/이전용(디렉터리 1개)."""

    def __init__(self, root_dir: str | os.PathLike):
        self.root = Path(root_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    def _file(self, profile_id: str, app_id: str) -> Path:
        d = self.root / _safe_name(profile_id)
        d.mkdir(parents=True, exist_ok=True)
        return d / (_safe_name(app_id) + ".json")

    @contextlib.contextmanager
    def _locked(self, profile_id: str, app_id: str):
        f = self._file(profile_id, app_id)
        lock = f.with_name(f.name + ".lock")
        with open(lock, "a+", encoding="utf-8") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                doc = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
            except (OSError, ValueError):
                doc = {}
            if not isinstance(doc, dict):
                doc = {}
            doc.setdefault("schema", "shared_app_state_file/v1")
            doc.setdefault("items", {})
            yield f, doc
            tmp = f.with_name(f.name + f".tmp.{os.getpid()}")
            tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, f)

    @staticmethod
    def _k(state_type: str, state_key: str, device_id: str) -> str:
        return f"{state_type}\x1f{state_key}\x1f{device_id}"

    def put(self, profile_id: str, app_id: str, state_type: str, state_key: str, value: Any, *,
            device_id: str = USER_DEVICE, operation_id: str = "",
            expected_revision: int | None = None, now: dt.datetime | None = None) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("put")
        _validate(profile_id, app_id, state_type, state_key, device_id, expected_revision)
        value_text = _json_text(value)
        operation_id = str(operation_id or "")
        ts = now_iso(now)
        with self._locked(profile_id, app_id) as (_f, doc):
            if operation_id:
                for row in doc["items"].values():
                    if row.get("operation_id") == operation_id:
                        return {"ok": True, "applied": False, "duplicate": True, "conflict": False,
                                "revision": int(row["revision"]), "item": _public_row(row),
                                "operation_id": operation_id}
            key = self._k(state_type, state_key, device_id)
            current = doc["items"].get(key)
            res = _evaluate_put(current, value_text=value_text, profile_id=profile_id, app_id=app_id,
                                state_type=state_type, state_key=state_key, device_id=device_id,
                                operation_id=operation_id, expected_revision=expected_revision, now=ts)
            if res.get("conflict"):
                return res
            doc["items"][key] = res["row"]
            return {"ok": True, "conflict": False, "applied": True, "duplicate": False,
                    "action": res["action"], "revision": res["row"]["revision"],
                    "item": _public_row(res["row"]), "operation_id": operation_id}

    def get(self, profile_id: str, app_id: str, state_type: str, state_key: str,
            device_id: str = USER_DEVICE, *, include_archived: bool = False) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("get")
        f = self._file(profile_id, app_id)
        if not f.is_file():
            return {"ok": True, "found": False, "item": None}
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": True, "found": False, "item": None}
        row = (doc.get("items") or {}).get(self._k(state_type, state_key, device_id))
        if not row or (row.get("archived_at") and not include_archived):
            return {"ok": True, "found": False, "item": None}
        return {"ok": True, "found": True, "item": _public_row(row)}

    def resolve(self, profile_id: str, app_id: str, state_type: str, state_key: str,
                device_id: str, defaults: Any = None) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("resolve")
        _validate(profile_id, app_id, state_type, state_key, device_id, None)
        f = self._file(profile_id, app_id)
        doc = {}
        if f.is_file():
            try:
                doc = json.loads(f.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                doc = {}
        items = doc.get("items") or {}
        checked: list[str] = []
        order: list[tuple[str, str]] = []
        if device_id != USER_DEVICE:
            checked.append(f"device:{device_id}")
            order.append(("device", device_id))
        checked.append(f"user:{USER_DEVICE}")
        order.append(("user", USER_DEVICE))
        for scope, dev in order:
            row = items.get(self._k(state_type, state_key, dev))
            if row and not row.get("archived_at"):
                return {"ok": True, "source": scope, "value": _load_value(row["value"]),
                        "revision": int(row["revision"]), "item": _public_row(row),
                        "checked": checked}
        if defaults is not None:
            return {"ok": True, "source": "default", "value": defaults, "revision": 0,
                    "item": None, "checked": checked + ["app_default"]}
        return {"ok": True, "source": "none", "value": None, "revision": 0,
                "item": None, "checked": checked + ["app_default"]}

    def archive(self, profile_id: str, app_id: str, state_type: str, state_key: str,
                device_id: str = USER_DEVICE, *, expected_revision: int | None = None,
                operation_id: str = "", now: dt.datetime | None = None) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("archive")
        ts = now_iso(now)
        with self._locked(profile_id, app_id) as (_f, doc):
            key = self._k(state_type, state_key, device_id)
            row = doc["items"].get(key)
            if row is None:
                return {"ok": False, "found": False, "error": "not_found"}
            if expected_revision is not None and int(expected_revision) != int(row["revision"]):
                return {"ok": False, "conflict": True, "current_revision": int(row["revision"]),
                        "expected_revision": int(expected_revision), "current": _public_row(row),
                        "message": _conflict_message(row, None), "choices": ["이어보기", "유지"]}
            row["revision"] = int(row["revision"]) + 1
            row["updated_at"] = ts
            row["archived_at"] = ts
            row["operation_id"] = str(operation_id or "")
            return {"ok": True, "applied": True, "archived_at": ts, "revision": row["revision"]}

    def list_states(self, profile_id: str | None = None, app_id: str | None = None,
                    state_type: str | None = None, *, include_archived: bool = False) -> dict[str, Any]:
        if not is_enabled():
            return _disabled("list")
        out: list[dict[str, Any]] = []
        profs = [_safe_name(profile_id)] if profile_id else [p.name for p in self.root.iterdir() if p.is_dir()]
        for pname in profs:
            pdir = self.root / pname
            if not pdir.is_dir():
                continue
            files = [pdir / (_safe_name(app_id) + ".json")] if app_id else list(pdir.glob("*.json"))
            for f in files:
                if not f.is_file():
                    continue
                try:
                    doc = json.loads(f.read_text(encoding="utf-8")) or {}
                except (OSError, ValueError):
                    continue
                for row in (doc.get("items") or {}).values():
                    if state_type and row.get("state_type") != state_type:
                        continue
                    if row.get("archived_at") and not include_archived:
                        continue
                    out.append(_public_row(row))
        out.sort(key=lambda r: (r.get("profile_id") or "", r.get("app_id") or "",
                                r.get("state_type") or "", r.get("state_key") or "", r.get("device_id") or ""))
        return {"ok": True, "count": len(out), "items": out}


# ───────────────────────── HTTP 어댑터(표준 라이브러리 · 데몬 등록 없음) ─────────────────────────
class _StateHandler(BaseHTTPRequestHandler):
    store: Any = None

    def log_message(self, fmt: str, *args: Any) -> None:  # 조용히
        return

    def _send(self, obj: Any, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _q(self) -> dict[str, str]:
        u = urllib.parse.urlparse(self.path)
        return {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}

    def do_GET(self) -> None:  # noqa: N802
        u = urllib.parse.urlparse(self.path)
        q = self._q()
        try:
            if u.path == "/api/shared-state/health":
                self._send({"ok": True, "schema": SCHEMA, "version": VERSION, "fields": FIELDS})
            elif u.path == "/api/shared-state/get":
                self._send(self.store.get(q.get("profile_id", ""), q.get("app_id", ""),
                                          q.get("state_type", ""), q.get("state_key", ""),
                                          device_id=q.get("device_id", USER_DEVICE)))
            elif u.path == "/api/shared-state/resolve":
                defaults = json.loads(q["defaults"]) if q.get("defaults") else None
                self._send(self.store.resolve(q.get("profile_id", ""), q.get("app_id", ""),
                                              q.get("state_type", ""), q.get("state_key", ""),
                                              q.get("device_id", USER_DEVICE), defaults=defaults))
            elif u.path == "/api/shared-state/list":
                self._send(self.store.list_states(q.get("profile_id"), q.get("app_id"), q.get("state_type")))
            else:
                self._send({"ok": False, "error": "not_found"}, 404)
        except Exception as exc:  # noqa: BLE001
            self._send({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 400)

    def do_POST(self) -> None:  # noqa: N802
        u = urllib.parse.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            if not isinstance(body, dict):
                raise ValueError("body must be object")
            if u.path == "/api/shared-state/put":
                self._send(self.store.put(
                    body.get("profile_id", ""), body.get("app_id", ""),
                    body.get("state_type", ""), body.get("state_key", ""), body.get("value"),
                    device_id=body.get("device_id", USER_DEVICE),
                    operation_id=body.get("operation_id", ""),
                    expected_revision=body.get("expected_revision"),
                ))
            elif u.path == "/api/shared-state/archive":
                self._send(self.store.archive(
                    body.get("profile_id", ""), body.get("app_id", ""),
                    body.get("state_type", ""), body.get("state_key", ""),
                    device_id=body.get("device_id", USER_DEVICE),
                    expected_revision=body.get("expected_revision"),
                    operation_id=body.get("operation_id", ""),
                ))
            else:
                self._send({"ok": False, "error": "not_found"}, 404)
        except Exception as exc:  # noqa: BLE001
            self._send({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 400)


def serve_http(store: Any, host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, threading.Thread]:
    """표준 라이브러리 HTTP 어댑터를 인-프로세스로 띄운다(시험·어댑터용 · 자동 시작/등록 없음)."""
    handler = type("BoundStateHandler", (_StateHandler,), {"store": store})
    srv = ThreadingHTTPServer((host, int(port)), handler)
    th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    th.start()
    return srv, th


class HttpStateClient:
    def __init__(self, base_url: str, timeout: float = 3.0):
        self.base_url = str(base_url).rstrip("/")
        self.timeout = float(timeout)

    def _req(self, method: str, path: str, body: dict[str, Any] | None = None,
             query: dict[str, Any] | None = None) -> dict[str, Any]:
        url = self.base_url + path
        if query:
            q = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
                 for k, v in query.items() if v is not None}
            url += "?" + urllib.parse.urlencode(q)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            raise ConnectionError(f"state http unreachable: {type(exc).__name__}") from exc

    def health(self) -> dict[str, Any]:
        return self._req("GET", "/api/shared-state/health")

    def put(self, profile_id: str, app_id: str, state_type: str, state_key: str, value: Any, *,
            device_id: str = USER_DEVICE, operation_id: str = "",
            expected_revision: int | None = None) -> dict[str, Any]:
        return self._req("POST", "/api/shared-state/put", {
            "profile_id": profile_id, "app_id": app_id, "state_type": state_type,
            "state_key": state_key, "value": value, "device_id": device_id,
            "operation_id": operation_id, "expected_revision": expected_revision,
        })

    def get(self, profile_id: str, app_id: str, state_type: str, state_key: str,
            device_id: str = USER_DEVICE) -> dict[str, Any]:
        return self._req("GET", "/api/shared-state/get", query={
            "profile_id": profile_id, "app_id": app_id, "state_type": state_type,
            "state_key": state_key, "device_id": device_id})

    def resolve(self, profile_id: str, app_id: str, state_type: str, state_key: str,
                device_id: str, defaults: Any = None) -> dict[str, Any]:
        return self._req("GET", "/api/shared-state/resolve", query={
            "profile_id": profile_id, "app_id": app_id, "state_type": state_type,
            "state_key": state_key, "device_id": device_id,
            "defaults": defaults if defaults is not None else None})

    def archive(self, profile_id: str, app_id: str, state_type: str, state_key: str,
                device_id: str = USER_DEVICE, *, expected_revision: int | None = None,
                operation_id: str = "") -> dict[str, Any]:
        return self._req("POST", "/api/shared-state/archive", {
            "profile_id": profile_id, "app_id": app_id, "state_type": state_type,
            "state_key": state_key, "device_id": device_id,
            "expected_revision": expected_revision, "operation_id": operation_id,
        })

    def list_states(self, profile_id: str | None = None, app_id: str | None = None,
                    state_type: str | None = None) -> dict[str, Any]:
        return self._req("GET", "/api/shared-state/list", query={
            "profile_id": profile_id, "app_id": app_id, "state_type": state_type})


class OfflineQueue:
    """오프라인 재전송 — operation_id를 고정해 같은 작업을 여러 번 보내도 한 번만 반영된다."""

    def __init__(self, client: Any):
        self.client = client
        self.pending: list[dict[str, Any]] = []
        self.applied: list[dict[str, Any]] = []
        self.duplicates: list[dict[str, Any]] = []
        self.conflicts: list[dict[str, Any]] = []

    def enqueue(self, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("operation_id", "op-" + uuid.uuid4().hex)
        rec = dict(kwargs)
        self.pending.append(rec)
        self.flush()
        return rec

    def flush(self) -> dict[str, Any]:
        sent = dup = 0
        remaining: list[dict[str, Any]] = []
        for rec in list(self.pending):
            try:
                res = self.client.put(**rec)
            except ConnectionError:
                remaining.append(rec)
                continue
            if res.get("duplicate"):
                dup += 1
                self.duplicates.append(res)
            elif res.get("applied"):
                sent += 1
                self.applied.append(res)
            elif res.get("conflict"):
                self.conflicts.append(res)
            if rec in self.pending:
                self.pending.remove(rec)
        # 남은 항목은 original order 유지
        if remaining:
            self.pending = remaining + [p for p in self.pending if p not in remaining]
        return {"applied": sent, "duplicate": dup, "conflict": len(self.conflicts),
                "pending": len(self.pending)}


# ───────────────────────── 자체시험 ─────────────────────────
def run_selftest() -> tuple[bool, int, list[str]]:
    """계약·충돌·중복·우선순위·보관·동시성·HTTP·오프라인·파일 어댑터·롤백 전부."""
    checks = 0
    msgs: list[str] = []

    def ok(name: str, cond: bool, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        if not cond:
            msgs.append(f"FAIL {name} {detail}")

    # 1) 계약 10필드
    ok("contract_10_fields", contract_fields() == [
        "profile_id", "app_id", "state_type", "state_key", "value", "revision",
        "updated_at", "device_id", "operation_id", "archived_at"], str(contract_fields()))
    ok("state_types", STATE_TYPES == ("settings", "resume", "bookmark", "check"))

    with tempfile.TemporaryDirectory(prefix="sas_") as td:
        db = Path(td) / "app_state.db"
        store = SQLiteStateStore(db)

        # 2) 생성·조회·우선순위(기기 → 사용자 공통 → 기본값)
        r1 = store.put("p1", "study", "settings", "theme", {"v": "light"}, device_id="user",
                       operation_id="op-1", expected_revision=0)
        ok("put_insert_rev1", r1.get("ok") and r1.get("applied") and r1.get("revision") == 1, str(r1))
        g1 = store.get("p1", "study", "settings", "theme", "user")
        ok("get_roundtrip", g1.get("found") and g1["item"]["value"] == {"v": "light"})
        chk = store.resolve("p1", "study", "settings", "theme", "dev-A", defaults={"v": "app"})
        ok("resolve_falls_to_user", chk["source"] == "user" and chk["value"] == {"v": "light"}, str(chk))
        # 기기별 재정의
        r2 = store.put("p1", "study", "settings", "font_size", 18, device_id="dev-A",
                       operation_id="op-2", expected_revision=0)
        ok("device_override_put", r2.get("ok") and r2.get("revision") == 1)
        ra = store.resolve("p1", "study", "settings", "font_size", "dev-A", defaults=14)
        rb = store.resolve("p1", "study", "settings", "font_size", "dev-B", defaults=14)
        ok("priority_device_first", ra["source"] == "device" and ra["value"] == 18, str(ra))
        ok("priority_other_device_default", rb["source"] == "default" and rb["value"] == 14, str(rb))
        # 사용자 공통이 있으면 다른 기기도 사용자 값을 본다
        store.put("p1", "study", "settings", "font_size", 16, device_id="user", operation_id="op-3",
                  expected_revision=0)
        rb2 = store.resolve("p1", "study", "settings", "font_size", "dev-B", defaults=14)
        ok("priority_other_device_user", rb2["source"] == "user" and rb2["value"] == 16, str(rb2))
        ok("priority_device_still_wins", store.resolve("p1", "study", "settings", "font_size", "dev-A")["value"] == 18)
        ok("resolve_none", store.resolve("p1", "study", "settings", "missing", "dev-X")["source"] == "none")

        # 3) revision 충돌 — LWW 금지, 명시 선택 문구
        # 읽기 이어보기 예시: 8장까지 읽은 기록
        store.put("p1", "reading", "resume", "book-1", {"chapter": 8, "title": "돈의 심리학"},
                  device_id="dev-A", operation_id="op-r1", expected_revision=0)
        cf = store.put("p1", "reading", "resume", "book-1", {"chapter": 3},
                       device_id="dev-A", expected_revision=0)
        ok("conflict_detected", cf.get("conflict") is True and cf.get("applied") is False
           and cf.get("current_revision") == 1 and cf.get("expected_revision") == 0, str(cf))
        ok("conflict_message_exact", cf.get("message") == "다른 기기에서 8장까지 읽었어요. [이어보기] [유지]",
           str(cf.get("message")))
        ok("conflict_choices", cf.get("choices") == ["이어보기", "유지"])
        ok("conflict_no_write", store.get("p1", "reading", "resume", "book-1", "dev-A")["item"]["value"] == {"chapter": 8, "title": "돈의 심리학"})
        # 현재 revision으로 다시 보내면 성공
        res_ok = store.put("p1", "reading", "resume", "book-1", {"chapter": 9},
                           device_id="dev-A", expected_revision=1, operation_id="op-r2")
        ok("conflict_resolved_by_cas", res_ok.get("applied") and res_ok.get("revision") == 2)

        # 4) operation_id 중복 방지
        dup = store.put("p1", "study", "settings", "theme", {"v": "dark"}, device_id="user",
                        operation_id="op-1", expected_revision=0)
        ok("operation_id_duplicate", dup.get("duplicate") is True and dup.get("applied") is False
           and dup.get("revision") == 1, str(dup))
        ok("duplicate_did_not_change", store.get("p1", "study", "settings", "theme", "user")["item"]["value"] == {"v": "light"})
        # 새 op로 revision 맞춰 갱신
        upd = store.put("p1", "study", "settings", "theme", {"v": "dark"}, device_id="user",
                        operation_id="op-4", expected_revision=1)
        ok("update_rev2", upd.get("applied") and upd.get("revision") == 2)

        # 5) archive = 소프트 보관(삭제 0) — archived_at 채우고 resolve는 아래 계층으로
        con = sqlite3.connect(str(db))
        n_before_arch = con.execute("SELECT COUNT(*) FROM app_state").fetchone()[0]
        con.close()
        ar = store.archive("p1", "study", "settings", "font_size", "dev-A", expected_revision=1,
                           operation_id="op-arch-1")
        ok("archive_soft", ar.get("ok") and ar.get("archived_at") and ar.get("revision") == 2, str(ar))
        g_arch = store.get("p1", "study", "settings", "font_size", "dev-A")
        ok("archived_hidden_from_get", g_arch.get("found") is False)
        g_arch_in = store.get("p1", "study", "settings", "font_size", "dev-A", include_archived=True)
        ok("archived_row_still_exists", g_arch_in.get("found") is True and g_arch_in["item"]["archived_at"])
        res_after_arch = store.resolve("p1", "study", "settings", "font_size", "dev-A")
        ok("archive_falls_back_to_user", res_after_arch["source"] == "user" and res_after_arch["value"] == 16)
        # DB에 DELETE는 없다 — 행 수가 보관 전후로 같다(archived_at만 채움)
        con = sqlite3.connect(str(db))
        n_rows = con.execute("SELECT COUNT(*) FROM app_state").fetchone()[0]
        con.close()
        ok("rows_kept_no_delete", n_rows == n_before_arch and n_rows >= 4, f"{n_before_arch}->{n_rows}")

        # 6) 동시 충돌 — 두 스레드가 같은 expected_revision으로 동시에 put → 정확히 1개 성공
        store.put("p1", "memo", "check", "c1", {"done": False}, device_id="user",
                  operation_id="op-c-init", expected_revision=0)
        barrier = threading.Barrier(2)
        results: list[dict[str, Any]] = []
        lock = threading.Lock()

        def racer(val: str, op: str) -> None:
            try:
                barrier.wait(timeout=5)
            except threading.BrokenBarrierError:
                pass
            res = store.put("p1", "memo", "check", "c1", {"done": True, "who": val},
                            device_id="user", operation_id=op, expected_revision=1)
            with lock:
                results.append(res)

        t1 = threading.Thread(target=racer, args=("A", "op-race-A"))
        t2 = threading.Thread(target=racer, args=("B", "op-race-B"))
        t1.start(); t2.start(); t1.join(10); t2.join(10)
        applied = [r for r in results if r.get("applied")]
        conflicts = [r for r in results if r.get("conflict")]
        ok("concurrent_one_wins", len(applied) == 1 and len(conflicts) == 1, str(results))
        ok("concurrent_rev2", store.get("p1", "memo", "check", "c1", "user")["item"]["revision"] == 2)

        # 7) HTTP 어댑터 E2E — 클라이언트로 put/get/resolve/conflict/archive
        srv, th = serve_http(store, "127.0.0.1", 0)
        port = srv.server_address[1]
        base = f"http://127.0.0.1:{port}"
        try:
            cli = HttpStateClient(base)
            ok("http_health", cli.health().get("fields") == list(FIELDS))
            hp = cli.put("p1", "music", "settings", "volume", 0.6, device_id="user",
                         operation_id="http-op-1", expected_revision=0)
            ok("http_put", hp.get("ok") and hp.get("revision") == 1)
            hg = cli.get("p1", "music", "settings", "volume", "user")
            ok("http_get", hg.get("found") and hg["item"]["value"] == 0.6)
            hr = cli.resolve("p1", "music", "settings", "volume", "dev-phone", defaults=0.5)
            ok("http_resolve", hr.get("source") == "user" and hr.get("value") == 0.6)
            hc = cli.put("p1", "music", "settings", "volume", 0.9, device_id="user",
                         operation_id="http-op-2", expected_revision=0)
            ok("http_conflict", hc.get("conflict") is True and hc.get("current_revision") == 1)
            hd = cli.put("p1", "music", "settings", "volume", 0.9, device_id="user",
                         operation_id="http-op-1", expected_revision=0)
            ok("http_duplicate_op", hd.get("duplicate") is True)
            ha = cli.archive("p1", "music", "settings", "volume", "user", expected_revision=1,
                             operation_id="http-op-arch")
            ok("http_archive", ha.get("ok") and ha.get("archived_at"))

            # 8) 오프라인 재전송 — 죽은 포트에 enqueue → pending 유지 → 살아난 뒤 flush → 1회만 반영
            dead = HttpStateClient("http://127.0.0.1:1", timeout=0.5)
            oq = OfflineQueue(dead)
            rec = oq.enqueue(profile_id="p1", app_id="study", state_type="bookmark", state_key="unit-1",
                             value={"unit": "v1-u1"}, device_id="user", expected_revision=0)
            ok("offline_pending", len(oq.pending) == 1 and len(oq.applied) == 0)
            oq.client = cli  # 네트워크 복구
            f1 = oq.flush()
            ok("offline_flush_applied", f1["applied"] == 1 and f1["duplicate"] == 0 and f1["pending"] == 0, str(f1))
            ok("offline_op_stable", rec["operation_id"] in str(rec) and len(rec["operation_id"]) > 4)
            # 이미 서버에 적용된 같은 op를 큐에 다시 넣어 재전송해도 중복 반영 0
            oq2 = OfflineQueue(cli)
            oq2.pending.append(dict(rec))
            f2 = oq2.flush()
            ok("offline_replay_dedupe", f2["applied"] == 0 and f2["duplicate"] == 1, str(f2))
            bk = cli.get("p1", "study", "bookmark", "unit-1", "user")
            ok("offline_value_once_rev1", bk.get("found") and bk["item"]["revision"] == 1
               and bk["item"]["value"] == {"unit": "v1-u1"})
            lst = cli.list_states(profile_id="p1", app_id="study")
            ok("http_list", lst.get("ok") and lst.get("count", 0) >= 2)
        finally:
            srv.shutdown()
            srv.server_close()
            th.join(2)

        # 9) 파일 어댑터 E2E — 같은 계약
        fstore = FileStateStore(Path(td) / "file_store")
        fp = fstore.put("p1", "reading", "resume", "book-2", {"chapter": 4}, device_id="user",
                        operation_id="file-op-1", expected_revision=0)
        ok("file_put", fp.get("ok") and fp.get("revision") == 1)
        fdup = fstore.put("p1", "reading", "resume", "book-2", {"chapter": 5}, device_id="user",
                          operation_id="file-op-1", expected_revision=0)
        ok("file_op_dup", fdup.get("duplicate") is True)
        fcf = fstore.put("p1", "reading", "resume", "book-2", {"chapter": 5}, device_id="user",
                         operation_id="file-op-2", expected_revision=0)
        ok("file_conflict", fcf.get("conflict") is True
           and fcf.get("message") == "다른 기기에서 4장까지 읽었어요. [이어보기] [유지]", str(fcf))
        fup = fstore.put("p1", "reading", "resume", "book-2", {"chapter": 5}, device_id="user",
                         operation_id="file-op-3", expected_revision=1)
        ok("file_update", fup.get("applied") and fup.get("revision") == 2)
        fdev = fstore.put("p1", "reading", "settings", "font", 20, device_id="dev-A",
                          operation_id="file-op-4", expected_revision=0)
        ok("file_priority_device", fstore.resolve("p1", "reading", "settings", "font", "dev-A")["source"] == "device"
           and fstore.resolve("p1", "reading", "settings", "font", "dev-B")["source"] == "none")
        far = fstore.archive("p1", "reading", "resume", "book-2", "user", expected_revision=2)
        ok("file_archive", far.get("ok") and far.get("archived_at"))

        # 10) 롤백
        prev = os.environ.get(ENV_FLAG)
        try:
            os.environ[ENV_FLAG] = "0"
            rb_put = store.put("p1", "study", "settings", "theme", {"v": "x"}, device_id="user",
                               operation_id="op-rb", expected_revision=2)
            rb_get = store.resolve("p1", "study", "settings", "theme", "dev-A")
            ok("rollback_disabled", rb_put.get("ok") is False and rb_put.get("disabled") is True
               and rb_get.get("disabled") is True)
        finally:
            if prev is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = prev
        ok("rollback_no_change", store.get("p1", "study", "settings", "theme", "user")["item"]["value"] == {"v": "dark"})

        # 11) 잘못된 state_type 거부
        bad = False
        try:
            store.put("p1", "study", "invalid", "k", 1, device_id="user", expected_revision=0)
        except ValueError:
            bad = True
        ok("reject_bad_state_type", bad)

    return (len(msgs) == 0), checks, msgs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="전 앱 공통 개인 상태 10필드 계약(경량 SQLite/파일/HTTP)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--db", default=None, help="SQLite 경로(기본 ~/.hermes/data/shared_app_state.db)")
    ap.add_argument("--file-dir", default=None, help="파일 어댑터 디렉터리 사용")
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd")

    for name in ("put", "get", "resolve", "archive"):
        p = sub.add_parser(name)
        p.add_argument("--profile", required=True)
        p.add_argument("--app", required=True)
        p.add_argument("--type", required=True, dest="state_type")
        p.add_argument("--key", required=True)
        p.add_argument("--device", default=USER_DEVICE)
        if name in ("put", "resolve"):
            p.add_argument("--value", default=None, help="JSON 값(put)")
            p.add_argument("--defaults", default=None, help="앱 기본값 JSON(resolve)")
        if name in ("put", "archive"):
            p.add_argument("--expected", type=int, default=None)
            p.add_argument("--op", default="")
        p.add_argument("--db", default=argparse.SUPPRESS)

    pl = sub.add_parser("list")
    pl.add_argument("--profile", default=None)
    pl.add_argument("--app", default=None)
    pl.add_argument("--type", default=None, dest="state_type")
    pl.add_argument("--db", default=argparse.SUPPRESS)

    a = ap.parse_args(argv)
    if a.selftest:
        ok, n, msgs = run_selftest()
        print(json.dumps({"module": "shared_app_state", "ok": ok, "tests": n,
                          "fail": msgs[:10], "version": VERSION}, ensure_ascii=False))
        return 0 if ok else 1

    if not a.cmd:
        ap.print_help()
        return 0

    store: Any = FileStateStore(a.file_dir) if a.file_dir else SQLiteStateStore(getattr(a, "db", None) or a.db)
    if a.cmd == "put":
        val = json.loads(a.value) if a.value is not None else None
        res = store.put(a.profile, a.app, a.state_type, a.key, val, device_id=a.device,
                        operation_id=a.op, expected_revision=a.expected)
    elif a.cmd == "get":
        res = store.get(a.profile, a.app, a.state_type, a.key, device_id=a.device)
    elif a.cmd == "resolve":
        defaults = json.loads(a.defaults) if a.defaults else None
        res = store.resolve(a.profile, a.app, a.state_type, a.key, a.device, defaults=defaults)
    elif a.cmd == "archive":
        res = store.archive(a.profile, a.app, a.state_type, a.key, device_id=a.device,
                            expected_revision=a.expected, operation_id=a.op)
    else:
        res = store.list_states(getattr(a, "profile", None), getattr(a, "app", None),
                                getattr(a, "state_type", None))
    print(json.dumps(res, ensure_ascii=False, indent=1 if a.json else None))
    if res.get("disabled"):
        return 0
    return 0 if res.get("ok", False) else 1


if __name__ == "__main__":
    sys.exit(main())
