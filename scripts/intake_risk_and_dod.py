#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""17+31+35번 흡수 — 입력 자동 보정 · 완료 조건 선제 확정 · 위험도별 검수 차등화
(0원 · 읽기 전용 · 순수 Python stdlib · 네트워크 0 · LLM 0)

[17번 입력 자동 보정]  autofill_and_validate(ticket_meta)
  티켓 주문서(ticket_meta)의 빠진 경로·파일명·형식을 정본(library_catalog_v1.json)과
  실물 파일(hermes 루트 · state · 작업공간)에서 보충한다.
    · `queue_board.py`            → `scripts/queue_board.py` (카탈로그 basename 유일)
    · `queue_board`               → `scripts/queue_board.py` (확장자 보충)
    · `zr_modules/foo.py`         → `scripts/zr_modules/foo.py` (경로 꼬리 일치)
    · `~/.hermes/scripts/x.py`    → `scripts/x.py`              (루트 벗기기)
    · `library_map_5shelves.md`   → `state/library_map_5shelves.md` (실물 basename)
  확인할 수 없는 것(없음·후보 2개 이상·누락 필드·자리표시자)만 `MISSING`으로 남겨
  질문(question)과 제안(suggest)을 만든다.
  기존 intake_5fields_guard.py(qb_add.py)의 5칸 규칙(target_files·intent·depends_on·
  verify_cmd·rollback_key)과 자리표시자/검증금지 규칙을 그대로 따른다.

[31번 완료 조건 선제 확정]  build_dod(ticket_meta, risk)
  작업 시작 전에 "무엇이 실제로 달라져야 완료인지" 체크리스트를 확정한다.
  전/후 SHA-256, verify_cmd rc=0, 증거 경로, 롤백 확인이 없으면 '가짜 완료'로 반려한다.
  위험도(LOW/MEDIUM/CRITICAL)에 따라 필요한 항목이 늘어난다.

[35번 위험도별 검수 차등화]  classify_risk(target_files, ticket_meta)
  protected_core_hashes.json(기준선)과 core_lock 규칙으로
    LOW       문서(.md/.txt/.rst)
    MEDIUM    일반 모듈·코드·데이터(보호파일 아님)
    CRITICAL  보호파일(기준선) · 큐(백로그 큐·queue_board·qb_*) · 결제/금고(vault·secret) · 삭제
  등급과 등급별 요구 검수 목록(required_reviews)을 반환한다.

읽기 전용: 기본은 파일 쓰기 0(표준출력 JSON만). `--out PATH`를 명시했을 때만 그 파일 1개를
  mkstemp→fsync→chmod 644→os.replace 로 원자적으로 쓴다(심볼릭 링크 거부).
롤백: `INTAKE_RISK_DOD_V1=0` → 아무것도 읽지 않고 rc=0으로 즉시 종료(disabled).
새 DB/데몬/타이머 없음.

사용:
  python3 scripts/intake_risk_and_dod.py                  # 대표 티켓 3종 실측(JSON)
  python3 scripts/intake_risk_and_dod.py --quiet          # 핵심 요약만
  python3 scripts/intake_risk_and_dod.py --selftest       # 격리 자체시험
  python3 scripts/intake_risk_and_dod.py --ticket t.json  # 티켓 JSON 1장 평가
  python3 scripts/intake_risk_and_dod.py --out result.json
  INTAKE_RISK_DOD_V1=0 python3 scripts/intake_risk_and_dod.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOOL_VERSION = "1.0.0"
SCHEMA = "INTAKE_RISK_DOD_V1"
DOD_SCHEMA = "INTAKE_DOD_V1"
ROLLBACK_ENV = "INTAKE_RISK_DOD_V1"
KST = timezone(timedelta(hours=9))

DOC_EXTS = {".md", ".txt", ".rst", ".adoc"}
EXT_FILL_ORDER = (".py", ".sh", ".md", ".txt", ".json")
CATALOG_NAME = "library_catalog_v1.json"
PROTECTED_NAME = "protected_core_hashes.json"
MAX_JSON_BYTES = 8_000_000
MAX_HASH_BYTES = 8_000_000

# ── intake_5fields_guard.py(qb_add.py)와 같은 5칸 규칙 (기존 부품 흡수) ──────────────
FIELD_ALIASES = {
    "target_files": ("target_files", "target_file", "files", "targets", "file"),
    "intent": ("intent", "why"),
    "depends_on": ("depends_on", "depends"),
    "verify_cmd": ("verify_cmd", "verify"),
    "rollback_key": ("rollback_key", "rollback", "rollback_flag"),
}
FIVE_FIELDS = ("target_files", "intent", "depends_on", "verify_cmd", "rollback_key")
PLACEHOLDERS = ("", "-", "—", "없음", "미정", "tbd", "todo", "n/a", "na", "none", "null", "...")
ROLLBACK_DEFAULT = "bak_2026-12 백업 복구"
WORKER_ID_RE = re.compile(r"^(keyring|pickle|muse|hermes|gemini|queing|queuing|nvidia|codex)", re.I)
VERIFY_TRIVIAL_HEADS = {
    "echo", "printf", "true", ":", "grep", "egrep", "fgrep", "rg", "cat", "ls", "test",
}
VERIFY_UNSAFE = (
    "rm -", "rm -rf", "systemctl restart", "systemctl stop", "shutdown", "reboot", "mkfs", "dd if=",
)

# ── 35번 위험도 패턴 ──────────────────────────────────────────────────────────
QUEUE_FILE_NAMES = {
    "queue.db", "queue_db", "queue.sqlite", "queue.sqlite3",
    "intake_5fields_guard.py", "ticket_dedup_merge.py", "ticket_wake_core.py",
    "queue_lock_safety.py", "remote_ticket_intake.py", "intake_contract.py",
}
PAYMENT_TOKENS = (
    "payment", "결제", "checkout", "billing", "invoice", "purchase", "구매",
    "vault", "금고", "secret", "credential", "api_key", "apikey", "wallet",
    "auth.json", "pay_", "_pay", "/pay",
)
PAYMENT_WORD_RE = re.compile(r"(^|[^a-z])pay([^a-z]|$)")
DELETE_META_RE = re.compile(r"(삭제|제거|delete|purge|unlink|rm\s+-|drop\s+table)", re.I)
DELETE_ACTIONS = {"delete", "remove", "rm", "purge", "drop"}

# 등급별 요구 검수 목록(문자열). CRITICAL은 MEDIUM의 상위 집합.
REVIEW_TIERS = {
    "LOW": [
        "diff 셀프 확인(바뀐 문단 인용)",
        "전/후 SHA-256 기록",
    ],
    "MEDIUM": [
        "py_compile PASS",
        "verify_cmd rc=0 실측",
        "단위/셀프테스트 PASS",
        "diff 검수(선언 외 수정 0)",
        "gitleaks 0 findings",
        "롤백 키·백업 확인",
    ],
    "CRITICAL": [
        "core_lock unlock 기록(who/why/minutes)",
        "작업 전 백업 + SHA 기록",
        "py_compile PASS",
        "회귀 테스트 PASS",
        "verify_cmd rc=0 실측",
        "gitleaks 0 findings",
        "diff 검수(선언 외 수정 0)",
        "격리 롤백 리허설 1회",
        "전/후 SHA-256 전수 + 기준선 해시 대조",
        "교차 검수 1명(독립 대조)",
        "지우님 승인(되돌리기 어려운 변경)",
        "core_lock relock(444) + 기준선 해시 확인",
    ],
}
LEVEL_RANK = {"LOW": 0, "MEDIUM": 1, "CRITICAL": 2}

# N100 protected_core_hashes.json 스냅샷(2026-12-28 12:21 KST) — 파일이 없을 때만 쓰는 마지막 안전망.
# 경로만 내장한다(해시는 실제 기준선 파일이 있을 때만 대조 — 비밀값·해시 문자열을 코드에 박지 않기 위함).
BUILTIN_PROTECTED = {
    "/home/fred9303/pickle_bridge_asgi.py": "",
    "/home/fred9303/.hermes/scripts/factory_supervisor.py": "",
    "/home/fred9303/.hermes/scripts/queue_board.py": "",
    "/home/fred9303/.hermes/scripts/hq_check_all.py": "",
    "/home/fred9303/.hermes/scripts/work_core.py": "",
    "/home/fred9303/.hermes/scripts/external_ingest_pipeline.py": "",
    "/home/fred9303/.hermes/scripts/drive_box_0token_sync.sh": "",
}
BUILTIN_PROTECTED_SNAPSHOT = "2026-12-28T12:21:00+09:00"


# ────────────────────────────────────────────────────────────── 기본 도우미
def is_enabled() -> bool:
    """롤백 스위치: INTAKE_RISK_DOD_V1=0 이면 꺼짐."""
    try:
        v = str(os.environ.get(ROLLBACK_ENV, "1")).strip().lower()
        return v not in ("0", "false", "off", "no")
    except Exception:
        return False


def _now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _now_iso_at(now: str | None = None) -> str:
    if not now:
        return _now_iso()
    s = str(now).strip().replace(" ", "T")
    if not s.endswith("+09:00") and not s.endswith("Z") and "+" not in s[10:]:
        s += "+09:00"
    return s


def _norm_text(v) -> str:
    return " ".join(str(v or "").strip().lower().split()).strip(" .。·")


def _hermes_root() -> Path:
    env = os.environ.get("HERMES_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".hermes"


def _script_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _search_roots(roots=None) -> list[Path]:
    if roots:
        out = []
        for r in roots:
            p = Path(r).expanduser()
            if p not in out:
                out.append(p)
        return out
    cands = [_hermes_root(), _script_root()]
    try:
        cands.append(Path.cwd())
    except Exception:
        pass
    out = []
    for p in cands:
        try:
            rp = p.resolve()
        except Exception:
            rp = p
        if rp not in out:
            out.append(rp)
    return out


def _read_json(path: Path):
    """작은 JSON 하나 읽기(심볼릭 링크·거대 파일은 거부). 실패 시 (None, 이유)."""
    try:
        if path.is_symlink():
            return None, "symlink"
        if not path.is_file():
            return None, "not_found"
        if path.stat().st_size > MAX_JSON_BYTES:
            return None, "too_large"
        return json.loads(path.read_text(encoding="utf-8")), None
    except Exception as e:  # noqa: BLE001
        return None, "read_error:%s" % type(e).__name__


def _sha256_file(path: Path):
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > MAX_HASH_BYTES:
            return None
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:  # noqa: BLE001
        return None


def _clean_raw(raw) -> str:
    s = str(raw if raw is not None else "").strip()
    while len(s) >= 2 and s[0] == s[-1] and s[0] in "`\"'":
        s = s[1:-1].strip()
    s = s.replace("\\", "/")
    s = re.sub(r"/{2,}", "/", s)
    return s


def _relativize(raw, roots=None) -> str:
    """입력 경로에서 hermes/작업공간 루트 접두사를 벗겨 정본 상대경로로."""
    s = _clean_raw(raw)
    if s.startswith("~"):
        try:
            s = os.path.expanduser(s).replace("\\", "/")
        except Exception:  # noqa: BLE001
            pass
    if not s:
        return s
    for r in _search_roots(roots):
        rs = str(r).rstrip("/")
        if not rs:
            continue
        if s == rs:
            return "."
        if s.startswith(rs + "/"):
            s = s[len(rs) + 1:]
            break
    else:
        m = re.search(r"/\.hermes/(.+)$", s)
        if m:
            s = m.group(1)
    s = re.sub(r"^\./+", "", s)
    s = re.sub(r"/{2,}", "/", s)
    if s != "/":
        s = s.strip("/")
    return s


def _fs_index(roots: list[Path]):
    """루트의 최상위 파일 + state/ 파일을 basename → [상대경로] 로."""
    names = defaultdict(list)
    for r in roots:
        try:
            if r.is_dir():
                for p in r.iterdir():
                    if p.is_file() and not p.name.startswith(".") and not p.is_symlink():
                        if p.name not in names[p.name.lower()]:
                            names[p.name.lower()].append(p.name)
        except Exception:  # noqa: BLE001
            pass
        try:
            sd = r / "state"
            if sd.is_dir():
                for p in sd.iterdir():
                    if p.is_file() and not p.name.startswith(".") and not p.is_symlink():
                        rel = "state/" + p.name
                        if rel not in names[p.name.lower()]:
                            names[p.name.lower()].append(rel)
        except Exception:  # noqa: BLE001
            pass
    return names


def _claim_ticket_id(meta: dict) -> str:
    for k in ("ticket_id", "id", "tid"):
        v = meta.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


# ────────────────────────────────────────────────────────────── 정본 카탈로그(17번)
class Catalog:
    """library_catalog_v1.json 읽기 전용 색인."""

    def __init__(self, entries: dict, path: str, generated_at: str, snapshot_at: str):
        self.entries = entries if isinstance(entries, dict) else {}
        self.path = path
        self.generated_at = generated_at
        self.snapshot_at = snapshot_at
        self.by_key = {str(k).lower(): str(k) for k in self.entries}
        self.by_base = defaultdict(list)
        self.by_stem = defaultdict(list)
        self.by_suffix = defaultdict(list)
        for k in self.entries:
            k = str(k)
            low = k.lower()
            base = low.rsplit("/", 1)[-1]
            self.by_base[base].append(k)
            stem = base.rsplit(".", 1)[0] if "." in base else base
            self.by_stem[stem].append(k)
            parts = low.split("/")
            for i in range(1, len(parts)):
                self.by_suffix["/".join(parts[i:])].append(k)

    def __len__(self):
        return len(self.entries)


class _NoCatalog:
    """카탈로그가 없을 때의 빈 색인(실물 파일만으로 보정)."""

    entries = {}
    path = ""
    generated_at = ""
    snapshot_at = ""
    by_key = {}
    by_base = {}
    by_stem = {}
    by_suffix = {}

    def __len__(self):
        return 0


def resolve_catalog_path(explicit=None):
    # 명시 경로가 주어지면 그 경로만 본다(없으면 카탈로그 없음 — 다른 곳으로 슬쩍 넘어가지 않음).
    if explicit:
        p = Path(str(explicit)).expanduser()
        try:
            if p.is_file() and not p.is_symlink():
                return p
        except Exception:  # noqa: BLE001
            pass
        return None
    cands = []
    envp = os.environ.get("LIBRARY_CATALOG_PATH")
    if envp:
        cands.append(Path(envp).expanduser())
    cands.append(_hermes_root() / "state" / CATALOG_NAME)
    cands.append(_script_root() / "state" / CATALOG_NAME)
    try:
        cands.append(Path.cwd() / "state" / CATALOG_NAME)
    except Exception:  # noqa: BLE001
        pass
    for p in cands:
        try:
            if p.is_file() and not p.is_symlink():
                return p
        except Exception:  # noqa: BLE001
            continue
    return None


def load_catalog(explicit=None):
    """(Catalog 또는 _NoCatalog, meta dict)."""
    p = resolve_catalog_path(explicit)
    if p is None:
        return _NoCatalog(), {"found": False, "path": None, "entries": 0, "error": "not_found"}
    data, err = _read_json(p)
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        return _NoCatalog(), {"found": False, "path": str(p), "entries": 0, "error": err or "bad_schema"}
    cat = Catalog(
        data["entries"], str(p),
        str(data.get("generated_at") or ""), str(data.get("snapshot_at") or ""),
    )
    return cat, {
        "found": True, "path": str(p), "entries": len(cat), "error": None,
        "generated_at": cat.generated_at, "snapshot_at": cat.snapshot_at,
        "schema": data.get("schema"),
    }


def _coerce_catalog(catalog):
    if isinstance(catalog, Catalog) or isinstance(catalog, _NoCatalog):
        meta = {
            "found": isinstance(catalog, Catalog), "path": catalog.path,
            "entries": len(catalog), "error": None if isinstance(catalog, Catalog) else "not_found",
            "generated_at": catalog.generated_at, "snapshot_at": catalog.snapshot_at,
        }
        return catalog, meta
    if isinstance(catalog, dict) and isinstance(catalog.get("entries"), dict):
        cat = Catalog(catalog["entries"], "<inline>", str(catalog.get("generated_at") or ""), str(catalog.get("snapshot_at") or ""))
        return cat, {"found": True, "path": "<inline>", "entries": len(cat), "error": None,
                     "generated_at": cat.generated_at, "snapshot_at": cat.snapshot_at}
    return load_catalog(catalog)


def _cat_note(cat, key: str) -> str:
    try:
        e = cat.entries.get(key) or {}
        bits = []
        for b in ("domain", "map_shelf", "role", "status"):
            if e.get(b):
                bits.append(f"{b}={e[b]}")
        if e.get("lines") is not None:
            bits.append(f"lines={e['lines']}")
        return "카탈로그 " + key + (" · " + " · ".join(bits) if bits else "")
    except Exception:  # noqa: BLE001
        return "카탈로그 " + key


def _resolve_one_target(raw, cat, fs_names, roots):
    """대상 1개 → dict(ok, canonical, basis, note, candidates)."""
    s = _clean_raw(raw)
    if not s:
        return {"ok": False, "code": "empty", "raw": s}
    rel = _relativize(s, roots)
    low = rel.lower()
    base = low.rsplit("/", 1)[-1]
    is_dir_hint = s.endswith("/")

    # 1) 카탈로그 exact / 꼬리 / basename / stem
    if len(cat):
        if low in cat.by_key:
            key = cat.by_key[low]
            basis = "catalog_exact" if key == s else "catalog_normalized"
            return {"ok": True, "canonical": key, "basis": basis, "note": _cat_note(cat, key)}
        if not is_dir_hint:
            suf = cat.by_suffix.get(low) or []
            if len(suf) == 1:
                key = suf[0]
                basis = "catalog_suffix" if "/" in low else "catalog_basename"
                return {"ok": True, "canonical": key, "basis": basis,
                        "note": _cat_note(cat, key)}
            if len(suf) > 1:
                return {"ok": False, "code": "ambiguous_path", "raw": s, "candidates": sorted(set(suf))}
            if "." not in base:
                cands = cat.by_stem.get(base) or []
                if len(cands) == 1:
                    key = cands[0]
                    return {"ok": True, "canonical": key, "basis": "catalog_stem_ext_fill",
                            "note": "확장자 보충 · " + _cat_note(cat, key)}
                if len(cands) > 1:
                    return {"ok": False, "code": "ambiguous_path", "raw": s, "candidates": sorted(set(cands))}
            cands = cat.by_base.get(base) or []
            if len(cands) == 1:
                key = cands[0]
                return {"ok": True, "canonical": key, "basis": "catalog_basename",
                        "note": _cat_note(cat, key)}
            if len(cands) > 1:
                return {"ok": False, "code": "ambiguous_path", "raw": s, "candidates": sorted(set(cands))}

    # 2) 실물 파일 존재(직접 상대경로)
    for r in roots:
        try:
            p = r / rel
            if (p.is_file() or p.is_dir()) and not p.is_symlink():
                return {"ok": True, "canonical": rel, "basis": "filesystem_exists",
                        "note": f"실물 확인: {r}/{rel}" + (" (신규 파일은 카탈로그 스냅샷 이후일 수 있음)" if len(cat) else "")}
        except Exception:  # noqa: BLE001
            continue

    # 3) 실물 basename (state/ · 최상위 문서 · 확장자 보충)
    if not is_dir_hint:
        cands = fs_names.get(base) or []
        if not cands and "." not in base:
            for ext in EXT_FILL_ORDER:
                c = fs_names.get(base + ext) or []
                if c:
                    cands = list(c)
                    break
        if len(cands) == 1:
            rel2 = cands[0]
            basis = "filesystem_basename"
            note = "실물 basename 유일 일치"
            if "." not in base:
                basis = "filesystem_ext_fill"
                note = "실물 확장자 보충"
            return {"ok": True, "canonical": rel2, "basis": basis, "note": note}
        if len(cands) > 1:
            return {"ok": False, "code": "ambiguous_path", "raw": s, "candidates": sorted(set(cands))}

    return {"ok": False, "code": "unknown_path", "raw": s, "candidates": []}


def _verify_trivial(v) -> bool:
    """qb_add._i4_verify_trivial 과 같은 규칙: echo/grep 한 줄은 완료 근거가 아님."""
    s = " ".join(str(v or "").strip().split())
    if not s:
        return True
    if s in (":", "true", "false", "exit 0", "echo", "echo 0"):
        return True
    parts = [p.strip() for p in re.split(r"\s*(?:&&|\|\||;|\|)\s*", s) if p.strip()]
    if len(parts) == 1:
        head = parts[0].split()[0] if parts[0].split() else ""
        if head in VERIFY_TRIVIAL_HEADS:
            return True
    return False


def _verify_unsafe(v) -> bool:
    s = str(v or "")
    return any(b in s for b in VERIFY_UNSAFE)


def _get_field(meta: dict, name: str):
    """별칭 포함 필드 조회 → (found: bool, value)."""
    for k in FIELD_ALIASES[name]:
        if k in meta and meta[k] is not None:
            return True, meta[k]
    return False, None


def autofill_and_validate(ticket_meta, catalog=None, roots=None):
    """17번: 티켓 주문서의 빠진 경로·파일·형식을 정본에서 보충하고 확인 불가만 MISSING으로.

    반환 dict:
      ok(bool) · MISSING[list] · missing_fields[list] · autofilled[list] ·
      fields(dict · 5칸 정규화본) · target_actions(dict) · warnings[list] · catalog(dict)
    """
    if not isinstance(ticket_meta, dict):
        raise TypeError("ticket_meta must be a dict")
    cat, cat_meta = _coerce_catalog(catalog)
    roots_l = _search_roots(roots)
    fs_names = _fs_index(roots_l)

    autofilled = []
    MISSING = []
    warnings = []
    fields = {
        "ticket_id": _claim_ticket_id(ticket_meta),
        "title": str(ticket_meta.get("title") or "").strip(),
        "target_files": [],
        "intent": "",
        "depends_on": [],
        "verify_cmd": "",
        "rollback_key": "",
        "dod": str(ticket_meta.get("dod") or "").strip(),
    }
    target_actions = {}

    # ── ① target_files: 경로 보정 ─────────────────────────────
    found_t, raw_t = _get_field(ticket_meta, "target_files")
    raw_items = []
    if found_t:
        if isinstance(raw_t, (list, tuple)):
            raw_items = list(raw_t)
        elif isinstance(raw_t, str):
            raw_items = [x.strip() for x in re.split(r"[,;\n]+", raw_t) if x.strip()]
        elif raw_t:
            raw_items = [raw_t]
    if not raw_items:
        MISSING.append({
            "field": "target_files", "code": "missing_field",
            "reason": "대상 파일이 없습니다.",
            "question": "수정·확인 대상 파일 경로를 알려주세요(예: scripts/queue_board.py).",
            "suggest": "",
        })
    for item in raw_items:
        action = None
        if isinstance(item, dict):
            action = item.get("action")
            raw_val = item.get("path") or item.get("file") or item.get("target") or ""
        else:
            raw_val = item
        raw_s = _clean_raw(raw_val)
        if not raw_s:
            continue
        res = _resolve_one_target(raw_val, cat, fs_names, roots_l)
        if res.get("ok"):
            can = res["canonical"]
            if can not in fields["target_files"]:
                fields["target_files"].append(can)
            changed = can != raw_s
            if changed or res["basis"] != "catalog_exact":
                autofilled.append({
                    "field": "target_files", "input": raw_s, "output": can,
                    "basis": res["basis"], "note": res.get("note", ""),
                })
            if action:
                target_actions[can] = str(action).strip().lower()
        else:
            code = res.get("code", "unknown_path")
            cands = res.get("candidates") or []
            if code == "ambiguous_path":
                q = ("`%s` 후보가 %d개입니다: %s — 어느 파일인가요?"
                     % (raw_s, len(cands), " · ".join(cands[:8])))
                reason = "동명 파일이 여러 개라 하나로 확정할 수 없습니다."
            else:
                q = ("`%s` 가 정본 카탈로그(%d개)와 실물 파일에서 확인되지 않습니다. "
                     "실제 경로나 파일명을 알려주세요." % (raw_s, len(cat)))
                reason = "정본·실물 모두에서 찾지 못했습니다."
            MISSING.append({
                "field": "target_files", "code": code, "input": raw_s,
                "candidates": cands, "reason": reason, "question": q, "suggest": "",
            })

    # ── ② intent ───────────────────────────────────────────
    found_i, raw_i = _get_field(ticket_meta, "intent")
    intent = str(raw_i or "").strip()
    if not found_i or _norm_text(intent) in PLACEHOLDERS:
        MISSING.append({
            "field": "intent", "code": "missing_field",
            "reason": "핵심 의도(intent)가 비어 있거나 자리표시자입니다.",
            "question": "이 작업으로 무엇이 달라져야 하는지 한 문장(6자 이상)으로 알려주세요.",
            "suggest": "",
        })
    elif len(_norm_text(intent)) < 6:
        MISSING.append({
            "field": "intent", "code": "too_short",
            "reason": "핵심 의도가 6자 미만으로 모호합니다.",
            "question": "핵심 의도를 조금 더 구체적으로 한 문장으로 알려주세요.",
            "suggest": "",
        })
    else:
        fields["intent"] = intent

    # ── ③ depends_on ───────────────────────────────────────
    found_d, raw_d = _get_field(ticket_meta, "depends_on")
    if not found_d or raw_d is None or (isinstance(raw_d, str) and not raw_d.strip()):
        MISSING.append({
            "field": "depends_on", "code": "missing_field",
            "reason": "선행 티켓(depends_on)이 빠졌습니다. '선행 없음'과 '누락'을 구분합니다.",
            "question": "선행 티켓이 없으면 `[]`로 명시해 주세요. 있으면 티켓 ID를 적어 주세요.",
            "suggest": "[]",
        })
    else:
        ids = []
        if isinstance(raw_d, (list, tuple)):
            ids = [str(x).strip() for x in raw_d if str(x).strip()]
        elif isinstance(raw_d, str):
            s = raw_d.strip()
            if s.replace(" ", "") == "[]":
                ids = []
                autofilled.append({
                    "field": "depends_on", "input": raw_d, "output": [],
                    "basis": "format_normalized", "note": "문자열 '[]' → 빈 배열(명시적 선행 없음)",
                })
            else:
                parts = [x.strip() for x in re.split(r"[,;\n\[\]]+", s) if x.strip()]
                ids = parts
                autofilled.append({
                    "field": "depends_on", "input": raw_d, "output": parts,
                    "basis": "format_normalized", "note": "문자열 → 티켓 ID 배열",
                })
        bad = [d for d in ids if WORKER_ID_RE.match(d)]
        if bad:
            MISSING.append({
                "field": "depends_on", "code": "invalid_worker_name",
                "input": bad,
                "reason": "depends_on에 일꾼 이름이 들어 있습니다: " + ", ".join(bad[:5]),
                "question": "선행 티켓 ID만 적어 주세요(일꾼 이름은 선행이 아닙니다).",
                "suggest": "[]",
            })
        else:
            fields["depends_on"] = list(dict.fromkeys(ids))

    # ── ④ verify_cmd ───────────────────────────────────────
    found_v, raw_v = _get_field(ticket_meta, "verify_cmd")
    vcmd = " ".join(str(raw_v or "").strip().split())
    if not found_v or not vcmd or _norm_text(vcmd) in PLACEHOLDERS:
        py_targets = [t for t in fields["target_files"] if t.lower().endswith(".py")]
        sug = ("python3 -m py_compile " + " ".join(py_targets)) if py_targets else ""
        MISSING.append({
            "field": "verify_cmd", "code": "missing_field",
            "reason": "검증 명령(verify_cmd)이 없습니다.",
            "question": "작업 뒤 통과·실패를 가르는 검증 명령을 적어 주세요(rc=0 기준).",
            "suggest": sug,
        })
    elif _verify_trivial(vcmd):
        MISSING.append({
            "field": "verify_cmd", "code": "invalid_trivial",
            "input": vcmd,
            "reason": "echo/grep/true 같은 한 줄은 완료 근거가 아닙니다.",
            "question": "실제 결과를 검증하는 명령(예: py_compile + --selftest, grep -c와 exit code)을 적어 주세요.",
            "suggest": "",
        })
    elif _verify_unsafe(vcmd):
        MISSING.append({
            "field": "verify_cmd", "code": "invalid_unsafe",
            "input": vcmd,
            "reason": "검증 명령에 위험한 명령(rm -rf·systemctl restart 등)이 들어 있습니다.",
            "question": "읽기 전용/안전한 검증 명령으로 바꿔 주세요.",
            "suggest": "",
        })
    else:
        fields["verify_cmd"] = vcmd

    # ── ⑤ rollback_key ─────────────────────────────────────
    found_r, raw_r = _get_field(ticket_meta, "rollback_key")
    rb = str(raw_r or "").strip()
    read_only_flag = bool(ticket_meta.get("read_only") is True)
    if not found_r or not rb or rb == ROLLBACK_DEFAULT or _norm_text(rb) in PLACEHOLDERS:
        if read_only_flag:
            fields["rollback_key"] = "READ_ONLY_NO_CHANGE"
            autofilled.append({
                "field": "rollback_key", "input": rb, "output": "READ_ONLY_NO_CHANGE",
                "basis": "read_only_flag", "note": "read_only=true → 변경 없음 롤백 키로 보충",
            })
        else:
            exts = {Path(t).suffix.lower() for t in fields["target_files"]}
            sug = "파일 백업 복원(수정 전 사본)" if exts & DOC_EXTS else "<기능>_V1=0 또는 백업 복원"
            MISSING.append({
                "field": "rollback_key", "code": "missing_field",
                "reason": "롤백 키(rollback_key)가 없거나 자리표시자입니다.",
                "question": "되돌리는 방법을 한 줄로 알려 주세요(예: ENV=0, 백업 복원, READ_ONLY_NO_CHANGE).",
                "suggest": sug,
            })
    else:
        fields["rollback_key"] = rb

    if not fields["ticket_id"]:
        warnings.append("ticket_id 없음 — 사후 추적용 ID를 붙이는 것이 좋습니다.")
    if not fields["title"]:
        warnings.append("title 없음 — 보고서용 제목이 비어 있습니다.")
    if not fields["dod"]:
        warnings.append("dod 없음 — build_dod()로 시작 전 완료 조건을 만듭니다.")

    ok = len(MISSING) == 0
    return {
        "ok": ok,
        "MISSING": MISSING,
        "missing_fields": sorted({m["field"] for m in MISSING}),
        "autofilled": autofilled,
        "fields": fields,
        "target_actions": target_actions,
        "warnings": warnings,
        "catalog": cat_meta,
    }


# ────────────────────────────────────────────────────────────── 위험도(35번)
def load_baseline(explicit=None):
    """protected_core_hashes.json 기준선 → dict(entries, path, source, builtin_fallback).

    명시 경로가 주어지면 그 파일만 본다(없으면 내장 스냅샷 fallback).
    """
    if explicit:
        p = Path(str(explicit)).expanduser()
        try:
            if p.is_file() and not p.is_symlink():
                data, _err = _read_json(p)
                if isinstance(data, dict) and data and all(isinstance(v, str) for v in data.values()):
                    return {"entries": dict(data), "path": str(p), "source": "file",
                            "builtin_fallback": False, "error": None}
        except Exception:  # noqa: BLE001
            pass
        return {
            "entries": dict(BUILTIN_PROTECTED), "path": None, "source": "builtin_fallback",
            "builtin_fallback": True, "snapshot_at": BUILTIN_PROTECTED_SNAPSHOT,
            "error": "명시 기준선 파일을 읽을 수 없음 — 내장 스냅샷으로 대체",
        }
    cands = []
    envp = os.environ.get("PROTECTED_CORE_HASHES_PATH")
    if envp:
        cands.append(Path(envp).expanduser())
    cands.append(_hermes_root() / PROTECTED_NAME)
    cands.append(_script_root() / "state" / PROTECTED_NAME)
    try:
        cands.append(Path.cwd() / "state" / PROTECTED_NAME)
    except Exception:  # noqa: BLE001
        pass
    for p in cands:
        try:
            if p.is_file() and not p.is_symlink():
                data, err = _read_json(p)
                if isinstance(data, dict) and data and all(isinstance(v, str) for v in data.values()):
                    return {
                        "entries": dict(data), "path": str(p), "source": "file",
                        "builtin_fallback": False, "error": None,
                    }
        except Exception:  # noqa: BLE001
            continue
    return {
        "entries": dict(BUILTIN_PROTECTED), "path": None, "source": "builtin_fallback",
        "builtin_fallback": True, "snapshot_at": BUILTIN_PROTECTED_SNAPSHOT,
        "error": "protected_core_hashes.json 없음 — 내장 스냅샷으로 대체",
    }


def _coerce_baseline(baseline):
    if isinstance(baseline, dict) and "entries" in baseline and "source" in baseline:
        return baseline
    if isinstance(baseline, dict):
        return {"entries": dict(baseline), "path": "<inline>", "source": "inline",
                "builtin_fallback": False, "error": None}
    return load_baseline(baseline)


def _protected_aliases(entries: dict):
    """기준선 절대경로 → {별칭: 원본 절대경로} (절대·상대·basename)."""
    alias = {}
    for abs_p in entries:
        s = str(abs_p).replace("\\", "/")
        alias[s.lower()] = s
        m = re.search(r"/\.hermes/(.+)$", s)
        if m:
            alias[m.group(1).lower()] = s
        base = s.rsplit("/", 1)[-1].lower()
        if base:
            alias.setdefault(base, s)
    return alias


def _is_queue_path(low_path: str, base: str) -> bool:
    if base.startswith("queue_board") or base.startswith("qb_") or base.startswith("queue_"):
        return True
    if base in QUEUE_FILE_NAMES:
        return True
    if ("백로그_큐" in low_path or "/projects/대기" in low_path or "/projects/진행중" in low_path
            or "local_queue" in low_path or "/queue/" in low_path):
        return True
    return False


def _is_payment_path(low_path: str, base: str) -> bool:
    if any(tok in low_path for tok in PAYMENT_TOKENS):
        return True
    if PAYMENT_WORD_RE.search(base):
        return True
    if base.startswith("auth.") or base in {"auth.json", "vault.json"}:
        return True
    return False


def classify_risk(target_files, ticket_meta=None, baseline=None, roots=None):
    """35번: 대상 파일을 LOW / MEDIUM / CRITICAL 로 나누고 등급별 요구 검수를 돌려준다.

    · LOW       문서(.md/.txt/.rst)
    · MEDIUM    일반 모듈·코드·데이터(보호파일 아님)
    · CRITICAL  protected_core_hashes.json 보호파일 · 큐 · 결제/금고 · 삭제
    """
    targets = []
    dict_actions = {}
    if isinstance(target_files, str):
        targets = [target_files]
    elif isinstance(target_files, (list, tuple)):
        for x in target_files:
            if isinstance(x, dict):
                act = str(x.get("action") or "").strip().lower()
                x = x.get("path") or x.get("file") or ""
                if act and str(x).strip():
                    dict_actions[str(x).strip()] = act
            if str(x).strip():
                targets.append(str(x).strip())
    else:
        targets = []

    base_info = _coerce_baseline(baseline)
    entries = base_info["entries"]
    p_alias = _protected_aliases(entries)
    roots_l = _search_roots(roots)

    meta = ticket_meta if isinstance(ticket_meta, dict) else {}
    acts_map = dict(dict_actions)
    if isinstance(meta.get("target_actions"), dict):
        acts_map.update({str(k): str(v).lower() for k, v in meta["target_actions"].items()})
    meta_actions = []
    if meta.get("action"):
        meta_actions.append(str(meta["action"]).lower())
    if meta.get("delete") is True:
        meta_actions.append("delete")
    meta_text = " ".join(str(meta.get(k) or "") for k in ("title", "intent", "verify_cmd"))
    meta_delete = bool(DELETE_META_RE.search(meta_text)) or any(a in DELETE_ACTIONS for a in meta_actions)

    rows = []
    all_cats = set()
    for t in targets:
        low = str(t).lower().strip().rstrip("/")
        base = low.rsplit("/", 1)[-1]
        cats = []
        notes = []
        prot_abs = p_alias.get(low) or p_alias.get(base)
        if prot_abs is None:
            # 상대경로 끝이 기준선 상대경로와 같은 경우
            for a, orig in p_alias.items():
                if a.endswith("/" + low) or low.endswith("/" + a):
                    prot_abs = orig
                    break
        if prot_abs is not None:
            cats.append("protected_file")
            notes.append("protected_core_hashes.json 기준선(" + prot_abs + ")")
        if _is_queue_path(low, base):
            cats.append("queue")
            notes.append("핵심 큐/티켓 입구")
        if _is_payment_path(low, base):
            cats.append("payment_or_vault")
            notes.append("결제·금고·비밀값 경로")
        act = acts_map.get(t) or acts_map.get(str(t).lower())
        if act and act in DELETE_ACTIONS:
            cats.append("delete")
            notes.append("대상 작업이 삭제(delete)")

        ext = Path(base).suffix.lower()
        if cats:
            lvl = "CRITICAL"
        elif ext in DOC_EXTS:
            lvl = "LOW"
        else:
            lvl = "MEDIUM"

        row = {"path": t, "level": lvl, "categories": cats, "notes": notes, "is_doc": ext in DOC_EXTS}
        if prot_abs is not None:
            exp = str(entries.get(prot_abs) or "")
            row["protected_expected_sha_prefix"] = exp[:12] if exp else None
            # 실물이 있으면 해시 대조(읽기만). 내장 스냅샷처럼 해시가 비면 대조하지 않는다(None).
            rel = _relativize(prot_abs, roots_l)
            live = None
            for r in roots_l:
                p = r / rel
                if p.is_file() and not p.is_symlink():
                    live = _sha256_file(p)
                    break
            row["live_sha_prefix"] = live[:12] if live else None
            row["sha_match"] = (live == exp) if (live and exp) else None
        rows.append(row)
        all_cats.update(cats)

    if meta_delete:
        all_cats.add("delete")

    level = "MEDIUM" if not rows else max((r["level"] for r in rows), key=lambda x: LEVEL_RANK[x])
    if meta_delete:
        level = "CRITICAL"
    # 삭제가 메타에서 잡혔는데 대상 행이 있으면 행에도 표시
    if meta_delete:
        for r in rows:
            if "delete" not in r["categories"]:
                r["categories"].append("delete")
                r["notes"].append("티켓 의도/제목/검증에 삭제 표현")
            r["level"] = "CRITICAL"

    reasons = []
    if not rows:
        reasons.append("targets_empty: 대상이 비어 있어 보수적으로 MEDIUM")
    for r in rows:
        if r["categories"]:
            reasons.append(f"{r['path']} → {'/'.join(r['categories'])} ({r['level']})")
        elif r["level"] == "LOW":
            reasons.append(f"{r['path']} → 문서({Path(r['path']).suffix}) ({r['level']})")
        else:
            reasons.append(f"{r['path']} → 일반 모듈/데이터 ({r['level']})")

    reviews = list(REVIEW_TIERS[level])
    if level == "CRITICAL" and "delete" in all_cats and "지우님 승인(되돌리기 어려운 변경)" not in reviews:
        reviews.append("지우님 승인(되돌리기 어려운 변경)")

    out = {
        "level": level,
        "categories": sorted(all_cats),
        "targets": rows,
        "reasons": reasons,
        "required_reviews": reviews,
        "review_count": len(reviews),
        "human_approval_required": level == "CRITICAL",
        "baseline": {
            "path": base_info.get("path"), "source": base_info.get("source"),
            "count": len(entries), "builtin_fallback": base_info.get("builtin_fallback", False),
            "snapshot_at": base_info.get("snapshot_at"), "note": base_info.get("error"),
        },
        "core_lock": {
            "applies": any("protected_file" in r["categories"] for r in rows),
            "rule": "기준선 파일은 chmod 444 잠금 — core_lock.py unlock --who <이름> --why <사유> --minutes 30 기록 후 작업, 끝나면 relock",
        },
    }
    return out


# ────────────────────────────────────────────────────────────── 완료 조건(31번)
def build_dod(ticket_meta, risk, validation=None):
    """31번: 작업 시작 전 완료 조건(DoD) 체크리스트를 확정한다(가짜 완료 차단)."""
    meta = ticket_meta if isinstance(ticket_meta, dict) else {}
    risk = risk if isinstance(risk, dict) else {}
    level = str(risk.get("level") or "MEDIUM")
    if level not in REVIEW_TIERS:
        level = "MEDIUM"
    targets = meta.get("target_files")
    if isinstance(targets, str):
        targets = [targets]
    if not isinstance(targets, list):
        targets = []
    verify = str(meta.get("verify_cmd") or "")
    rollback = str(meta.get("rollback_key") or "")
    intent = str(meta.get("intent") or "")
    title = str(meta.get("title") or "")

    items = []

    def add(item_id: str, text: str, check: str):
        items.append({"id": item_id, "text": text, "check": check, "required": True})

    tlist = ", ".join(f"`{t}`" for t in targets[:6]) if targets else "(대상 미확정)"
    add("DOD-CHANGE",
        f"실제로 달라진 것이 확인돼야 완료: {tlist} 각각 작업 전 SHA-256 → 작업 후 SHA-256(수정) "
        f"또는 새 파일 존재(신규)를 기록한다.",
        "before_sha != after_sha 이거나 신규 파일 존재 — 변경 0이면 완료 아님")
    add("DOD-SCOPE",
        "선언한 target_files 밖의 파일이 바뀌지 않았고, diff가 핵심 의도와 일치한다."
        + (f" (의도: {intent[:80]})" if intent else ""),
        "선언 외 수정 0 (`git status --short` 또는 mtime·해시 비교)")
    add("DOD-VERIFY",
        f"`verify_cmd` 를 실제 실행해 rc=0 을 확인하고 출력의 앞·뒤 1줄을 증거로 인용한다."
        + (f" 명령: `{verify[:160]}`" if verify else " (verify_cmd 미확정 — MISSING 해결 필요)"),
        "rc == 0 + 출력 인용")
    add("DOD-ROLLBACK",
        f"롤백 키 `{rollback or '(미확정)'}` 로 되돌리는 방법 1줄과 확인 결과를 기록한다.",
        "롤백 명령/백업 경로가 보고서에 있고, 가능하면 1회 실행 확인")
    add("DOD-EVIDENCE",
        "증거 경로(파일/JSON/스크린샷) ≥1개와 실측 시각(KST)을 보고에 적는다.",
        "증거 경로 없는 '완료' 문장만 있으면 반려")

    if level == "LOW":
        add("DOD-LOW-DOC",
            "문서 대상: py_compile 불필요 — 대신 바뀐 문단 원문 1개를 인용하고 파일 존재·줄수 전후를 기록한다.",
            "인용 문단 1개 + 전/후 줄수·bytes")
    elif level == "MEDIUM":
        add("DOD-MED-PYCOMPILE",
            "`.py` 대상 전부 `python3 -m py_compile` PASS.", "rc == 0")
        add("DOD-MED-TEST",
            "단위/셀프테스트 1회 PASS(대상 모듈 격리 시험 또는 `--selftest`).", "테스트 PASS 개수·시간 기록")
        add("DOD-MED-GITLEAKS",
            "변경 파일 대상 gitleaks 0 findings.", "리포트 rc == 0 · findings 0")
    elif level == "CRITICAL":
        add("DOD-CRIT-UNLOCK",
            "core_lock.py unlock 기록(who/why/minutes)을 남긴 뒤 작업한다 — 잠금 무단 해제 금지.",
            "core_lock_log.jsonl 에 unlock 기록 존재")
        add("DOD-CRIT-BACKUP",
            "작업 전 백업 파일 경로와 SHA-256을 기록한다.", "백업 파일 존재 + 해시 기록")
        add("DOD-CRIT-PYCOMPILE",
            "대상 `.py`/`.sh` 전부 `python3 -m py_compile`(또는 `bash -n`) PASS.", "rc == 0")
        add("DOD-CRIT-REGRESS",
            "관련 회귀 테스트를 실행해 PASS(가능하면 기존 시험 + 신규 경계 1건).", "회귀 테스트 PASS")
        add("DOD-CRIT-GITLEAKS",
            "변경 파일 대상 gitleaks 0 findings.", "리포트 rc == 0 · findings 0")
        add("DOD-CRIT-ROLLBACK-DRILL",
            "격리 환경에서 롤백 리허설을 1회 실측한다(롤백 키=0/복원 후 원상 확인).",
            "리허설 로그 1건 · 원상 복구 확인")
        add("DOD-CRIT-ALLSHA",
            "대상 전수 before/after SHA-256 + protected_core_hashes.json 기준선 대조"
            "(불일치 0 또는 기준선 갱신 기록).", "SHA 표 + 기준선 대조 결과")
        add("DOD-CRIT-CROSSREVIEW",
            "다른 에이전트/팀 1명의 독립 교차 검수로 결과를 대조한다.", "교차 검수 의견 또는 반증 0")
        add("DOD-CRIT-APPROVAL",
            "지우님 승인을 확인한다(되돌리기 어려운 변경).", "승인 기록(카드/텍스트)")
        add("DOD-CRIT-RELOCK",
            "작업 후 core_lock.py relock(444) 으로 다시 잠그고 기준선 해시를 확인한다.",
            "chmod 444 + 해시 기준선 일치")

    blockers = []
    missing = []
    if isinstance(validation, dict):
        missing = validation.get("MISSING") or []
        for m in missing:
            blockers.append("MISSING %s: %s" % (m.get("field"), m.get("reason") or m.get("code")))
    can_start = len(blockers) == 0

    return {
        "schema": DOD_SCHEMA,
        "ticket_id": meta.get("ticket_id") or _claim_ticket_id(meta),
        "title": title,
        "risk_level": level,
        "intent": intent,
        "target_files": targets,
        "can_start": can_start,
        "blockers": blockers,
        "requires_approval": level == "CRITICAL",
        "items": items,
        "item_count": len(items),
        "fake_completion_guard": (
            "가짜 완료 차단: 전/후 SHA-256·verify_cmd rc·증거 경로 중 하나라도 빠진 '완료' 보고는 "
            "반려한다 — 위 required 항목이 전부 증거로 채워져야 완료다."
        ),
    }


def evaluate_ticket(ticket_meta, catalog=None, baseline=None, roots=None, now=None):
    """세 부품을 한 번에: 입력 보정(17) → 위험도(35) → 완료 조건(31)."""
    val = autofill_and_validate(ticket_meta, catalog=catalog, roots=roots)
    filled = dict(val["fields"])
    risk_meta = dict(ticket_meta) if isinstance(ticket_meta, dict) else {}
    risk_meta.update({k: filled.get(k) for k in ("title", "intent", "verify_cmd", "target_files") if k in filled})
    risk_meta["target_actions"] = val.get("target_actions") or {}
    risk = classify_risk(filled["target_files"], ticket_meta=risk_meta, baseline=baseline, roots=roots)
    dod = build_dod(filled, risk, validation=val)
    return {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "evaluated_at": _now_iso_at(now),
        "ticket_id": filled.get("ticket_id"),
        "title": filled.get("title"),
        "validation": val,
        "risk": risk,
        "dod": dod,
        "summary": {
            "level": risk["level"],
            "categories": risk["categories"],
            "can_start": dod["can_start"],
            "missing_count": len(val["MISSING"]),
            "autofilled_count": len(val["autofilled"]),
            "dod_item_count": len(dod["items"]),
            "required_review_count": len(risk["required_reviews"]),
            "requires_approval": risk["human_approval_required"],
        },
    }


# ────────────────────────────────────────────────────────────── 대표 티켓 3종
def demo_tickets():
    """대표 티켓 3종: ① 문서 수정 ② 일반 모듈 ③ queue_board.py 보호파일."""
    return [
        {
            "ticket_id": "DEMO-DOC-173135",
            "title": "[DEMO] 문서 수정 — 지도 문구 한 줄",
            "target_files": ["library_map_5shelves.md"],
            "intent": "library_map_5shelves.md 의 조사지도 파일 수 문구를 오늘 실측값으로 고친다",
            "depends_on": "[]",
            "verify_cmd": "grep -c library_catalog state/library_map_5shelves.md && python3 -c \"import pathlib;print(len(pathlib.Path('state/library_map_5shelves.md').read_text(encoding='utf-8')))\"",
            "rollback_key": "state/library_map_5shelves.md.bak 복원",
        },
        {
            "ticket_id": "DEMO-MOD-173135",
            "title": "[DEMO] 일반 모듈 — account_health.py 출력 보강",
            "target_files": ["~/.hermes/scripts/account_health.py"],
            "intent": "account_health.py 점검 출력에 마지막 실행 시각 한 줄을 덧붙인다",
            "depends_on": [],
            "verify_cmd": "python3 -m py_compile ~/.hermes/scripts/account_health.py && python3 ~/.hermes/scripts/account_health.py --help",
            "rollback_key": "ACCOUNT_HEALTH_V1=0",
        },
        {
            "ticket_id": "DEMO-CRIT-173135",
            "title": "[DEMO] 보호파일 — queue_board.py 입구 안내 한 줄",
            "target_files": ["queue_board.py"],
            "intent": "queue_board.py 접수 안내에 intake_risk_and_dod 위험도 안내 한 줄을 연결한다",
            "depends_on": [],
            "verify_cmd": "python3 -m py_compile ~/.hermes/scripts/queue_board.py && python3 ~/.hermes/scripts/intake_risk_and_dod.py --selftest",
            "rollback_key": "queue_board.py.bak 복원", 
        },
    ]


# ────────────────────────────────────────────────────────────── 격리 자체시험
def _selftest():
    checks = []

    def ck(cond, name):
        checks.append((bool(cond), name))
        return bool(cond)

    with tempfile.TemporaryDirectory(prefix="intake_risk_dod_selftest_") as td:
        root = Path(td)
        cat_entries = {
            "scripts/__init__.py": {"name": "__init__.py", "domain": "tools", "role": "index_card", "lines": 0},
            "scripts/zr_modules/__init__.py": {"name": "__init__.py", "domain": "tools", "role": "index_card", "lines": 0},
            "scripts/queue_board.py": {"name": "queue_board.py", "domain": "work", "role": "monolith", "lines": 1500},
            "scripts/qb_add.py": {"name": "qb_add.py", "domain": "work", "role": "monolith", "lines": 1200},
            "scripts/account_health.py": {"name": "account_health.py", "domain": "inspection", "role": "monolith", "lines": 353},
            "scripts/zr_modules/foo_mod.py": {"name": "foo_mod.py", "domain": "work", "role": "satellite", "lines": 100},
            "scripts/stable_input_rev.py": {"name": "stable_input_rev.py", "domain": "work", "role": "satellite", "lines": 80},
            "scripts/zr_modules/stable_input_rev.py": {"name": "stable_input_rev.py", "domain": "work", "role": "satellite", "lines": 60},
            "scripts/payment_gate.py": {"name": "payment_gate.py", "domain": "tools", "role": "satellite", "lines": 50},
            "scripts/work_core.py": {"name": "work_core.py", "domain": "work", "role": "monolith", "lines": 900},
        }
        cat_path = root / "state" / CATALOG_NAME
        cat_path.parent.mkdir(parents=True, exist_ok=True)
        cat_path.write_text(json.dumps({
            "schema": "CENTRAL_LIBRARY_CATALOG_V1",
            "generated_at": "2026-12-28T10:54:41+09:00",
            "snapshot_at": "2026-12-28T10:54:41+09:00",
            "entries": cat_entries,
        }, ensure_ascii=False), encoding="utf-8")
        (root / "state" / "library_map_5shelves.md").write_text("# 지도\n둘째 줄\n", encoding="utf-8")
        (root / "REPORT_demo.md").write_text("# 보고서\n", encoding="utf-8")

        baseline = {
            "/home/fred9303/.hermes/scripts/queue_board.py": "a" * 64,
            "/home/fred9303/.hermes/scripts/work_core.py": "b" * 64,
        }
        base_path = root / "protected_core_hashes.json"
        base_path.write_text(json.dumps(baseline), encoding="utf-8")

        cat, cat_meta = load_catalog(str(cat_path))
        ck(cat_meta.get("found") and len(cat) == len(cat_entries), "catalog load 10 entries")

        # ① 누락 경로 보정
        r = autofill_and_validate({"target_files": ["queue_board.py"]}, catalog=cat, roots=[root])
        ck(r["fields"]["target_files"] == ["scripts/queue_board.py"]
           and any(a["basis"] == "catalog_basename" for a in r["autofilled"]), "autofill bare basename → scripts/queue_board.py")
        r = autofill_and_validate({"target_files": ["queue_board"]}, catalog=cat, roots=[root])
        ck(r["fields"]["target_files"] == ["scripts/queue_board.py"]
           and any(a["basis"] == "catalog_stem_ext_fill" for a in r["autofilled"]), "autofill stem extension → .py")
        r = autofill_and_validate({"target_files": ["zr_modules/foo_mod.py"]}, catalog=cat, roots=[root])
        ck(r["fields"]["target_files"] == ["scripts/zr_modules/foo_mod.py"], "autofill suffix path → scripts/zr_modules/foo_mod.py")
        r = autofill_and_validate({"target_files": ["/home/fred9303/.hermes/scripts/account_health.py"]}, catalog=cat, roots=[root])
        ck(r["fields"]["target_files"] == ["scripts/account_health.py"], "autofill absolute .hermes → relative catalog key")
        r = autofill_and_validate({"target_files": ["library_map_5shelves.md"]}, catalog=cat, roots=[root])
        ck(r["fields"]["target_files"] == ["state/library_map_5shelves.md"], "autofill doc basename → state/library_map_5shelves.md")

        # ② 확인 불가 MISSING
        r = autofill_and_validate({"target_files": ["no_such_file_xyz.py"]}, catalog=cat, roots=[root])
        ck(any(m["code"] == "unknown_path" for m in r["MISSING"]) and not r["ok"], "unknown path → MISSING unknown_path")
        r = autofill_and_validate({"target_files": ["__init__.py"]}, catalog=cat, roots=[root])
        m = [x for x in r["MISSING"] if x["code"] == "ambiguous_path"]
        ck(bool(m) and len(m[0]["candidates"]) == 2, "ambiguous __init__.py → MISSING ambiguous_path candidates 2")
        r = autofill_and_validate({"target_files": ["stable_input_rev.py"]}, catalog=cat, roots=[root])
        ck(any(x["code"] == "ambiguous_path" for x in r["MISSING"]), "ambiguous stable_input_rev.py → MISSING")

        # ③ 5칸 누락/자리표시자/형식
        r = autofill_and_validate({}, catalog=cat, roots=[root])
        ck(set(r["missing_fields"]) == set(FIVE_FIELDS), "empty ticket → MISSING all 5 fields")
        good = {
            "target_files": ["scripts/account_health.py"],
            "intent": "account_health.py 점검 출력에 시각 한 줄을 추가한다",
            "depends_on": "[]",
            "verify_cmd": "python3 -m py_compile scripts/account_health.py",
            "rollback_key": "ACCOUNT_HEALTH_V1=0",
        }
        r = autofill_and_validate(good, catalog=cat, roots=[root])
        ck(r["ok"] and r["fields"]["depends_on"] == []
           and any(a["field"] == "depends_on" and a["basis"] == "format_normalized" for a in r["autofilled"]),
           "valid ticket passes · depends_on '[]' → [] format autofill")
        r = autofill_and_validate(dict(good, intent="todo"), catalog=cat, roots=[root])
        ck(any(m["field"] == "intent" for m in r["MISSING"]), "placeholder intent → MISSING")
        r = autofill_and_validate(dict(good, depends_on="261227-A, 261227-B"), catalog=cat, roots=[root])
        ck(r["fields"]["depends_on"] == ["261227-A", "261227-B"], "depends_on string → list format autofill")
        r = autofill_and_validate(dict(good, depends_on=["pickle_2"]), catalog=cat, roots=[root])
        ck(any(m["code"] == "invalid_worker_name" for m in r["MISSING"]), "worker name in depends_on → MISSING")
        r = autofill_and_validate(dict(good, verify_cmd="echo ok"), catalog=cat, roots=[root])
        ck(any(m["code"] == "invalid_trivial" for m in r["MISSING"]), "trivial verify_cmd → MISSING invalid_trivial")
        r = autofill_and_validate(dict(good, verify_cmd="rm -rf /tmp/x"), catalog=cat, roots=[root])
        ck(any(m["code"] == "invalid_unsafe" for m in r["MISSING"]), "unsafe verify_cmd → MISSING invalid_unsafe")
        ro = dict(good)
        ro.pop("rollback_key")
        ro["read_only"] = True
        r = autofill_and_validate(ro, catalog=cat, roots=[root])
        ck(r["ok"] and r["fields"]["rollback_key"] == "READ_ONLY_NO_CHANGE"
           and any(a["basis"] == "read_only_flag" for a in r["autofilled"]), "read_only → rollback READ_ONLY_NO_CHANGE autofill")

        # ④ 위험도 3등급 + 세부 범주
        rk = classify_risk(["state/library_map_5shelves.md"], baseline=str(base_path), roots=[root])
        ck(rk["level"] == "LOW" and rk["required_reviews"] == REVIEW_TIERS["LOW"], "risk doc → LOW + LOW reviews")
        rk = classify_risk(["scripts/account_health.py"], baseline=str(base_path), roots=[root])
        ck(rk["level"] == "MEDIUM" and "py_compile PASS" in rk["required_reviews"], "risk normal module → MEDIUM + py_compile review")
        rk = classify_risk(["scripts/queue_board.py"], baseline=str(base_path), roots=[root])
        ck(rk["level"] == "CRITICAL" and "protected_file" in rk["categories"] and "queue" in rk["categories"]
           and rk["core_lock"]["applies"], "risk queue_board.py → CRITICAL protected+queue + core_lock")
        rk = classify_risk(["scripts/qb_add.py"], baseline=str(base_path), roots=[root])
        ck(rk["level"] == "CRITICAL" and "queue" in rk["categories"], "risk qb_add.py → CRITICAL queue")
        rk = classify_risk(["scripts/payment_gate.py"], baseline=str(base_path), roots=[root])
        ck(rk["level"] == "CRITICAL" and "payment_or_vault" in rk["categories"], "risk payment_gate.py → CRITICAL payment_or_vault")
        rk = classify_risk(["state/library_map_5shelves.md"],
                           ticket_meta={"title": "옛 문서 삭제", "intent": "오래된 문서를 삭제한다"},
                           baseline=str(base_path), roots=[root])
        ck(rk["level"] == "CRITICAL" and "delete" in rk["categories"], "risk delete intent → CRITICAL delete")
        rk = classify_risk([{"path": "state/library_map_5shelves.md", "action": "delete"}],
                           baseline=str(base_path), roots=[root])
        ck(rk["level"] == "CRITICAL" and "delete" in rk["categories"], "risk dict action=delete → CRITICAL delete")
        rk_low = classify_risk(["state/library_map_5shelves.md"], baseline=str(base_path), roots=[root])
        rk_med = classify_risk(["scripts/account_health.py"], baseline=str(base_path), roots=[root])
        ck(len(rk_low["required_reviews"]) < len(rk_med["required_reviews"]) < len(rk["required_reviews"]),
           "review tiers strictly increase LOW < MEDIUM < CRITICAL")
        ck(any("지우님 승인" in x for x in rk["required_reviews"])
           and not any("지우님 승인" in x for x in rk_med["required_reviews"]),
           "CRITICAL requires 지우님 승인 · MEDIUM does not")

        # ⑤ DoD 생성
        d_low = build_dod({"target_files": ["state/library_map_5shelves.md"], "verify_cmd": "x && y",
                           "rollback_key": "백업 복원", "intent": "문서 문구 수정"},
                          {"level": "LOW"}, validation={"MISSING": []})
        d_med = build_dod({"target_files": ["scripts/account_health.py"], "verify_cmd": "x && y",
                           "rollback_key": "A=0", "intent": "모듈 수정"},
                          {"level": "MEDIUM"}, validation={"MISSING": []})
        d_crit = build_dod({"target_files": ["scripts/queue_board.py"], "verify_cmd": "x && y",
                            "rollback_key": "B=0", "intent": "보호파일 수정"},
                           {"level": "CRITICAL"}, validation={"MISSING": []})
        ck(d_low["item_count"] < d_med["item_count"] < d_crit["item_count"], "DoD item count increases by level")
        ids_c = {i["id"] for i in d_crit["items"]}
        ck({"DOD-CRIT-UNLOCK", "DOD-CRIT-APPROVAL", "DOD-CRIT-ROLLBACK-DRILL", "DOD-CRIT-RELOCK"} <= ids_c,
           "CRITICAL DoD has unlock/approval/rollback-drill/relock")
        ck(all({"id", "text", "check", "required"} <= set(i) for i in d_crit["items"])
           and "가짜 완료" in d_crit["fake_completion_guard"], "DoD items carry id/text/check/required + fake guard")
        ck(d_low["can_start"] and d_crit["requires_approval"], "DoD can_start true when no MISSING · CRITICAL requires approval")
        d_block = build_dod({"target_files": ["x.py"]}, {"level": "MEDIUM"},
                            validation={"MISSING": [{"field": "rollback_key", "reason": "없음"}]})
        ck(not d_block["can_start"] and len(d_block["blockers"]) == 1, "DoD missing → can_start false + blocker")

        # ⑥ 엔드투엔드 + 읽기 전용
        before = sorted((str(p.relative_to(root)), _sha256_file(p)) for p in root.rglob("*") if p.is_file())
        ev = evaluate_ticket(dict(good), catalog=str(cat_path), baseline=str(base_path), roots=[root],
                             now="2026-12-28 12:40:00")
        after = sorted((str(p.relative_to(root)), _sha256_file(p)) for p in root.rglob("*") if p.is_file())
        ck(before == after, "evaluate_ticket read-only: fixture root unchanged · no new files")
        ck(ev["summary"]["level"] == "MEDIUM" and ev["summary"]["can_start"] and ev["summary"]["missing_count"] == 0,
           "evaluate_ticket end-to-end MEDIUM ok")
        ev3 = [evaluate_ticket(t, catalog=str(cat_path), baseline=str(base_path), roots=[root]) for t in demo_tickets()]
        ck([e["summary"]["level"] for e in ev3] == ["LOW", "MEDIUM", "CRITICAL"],
           "demo 3 tickets → LOW / MEDIUM / CRITICAL")
        ck(ev3[0]["validation"]["fields"]["target_files"] == ["state/library_map_5shelves.md"]
           and ev3[2]["validation"]["fields"]["target_files"] == ["scripts/queue_board.py"],
           "demo tickets autofilled to canonical paths")
        ck(all(e["validation"]["ok"] for e in ev3), "demo 3 tickets validation ok")

        # ⑦ 카탈로그 없음: 실물 파일만으로 보정
        r = autofill_and_validate({"target_files": ["library_map_5shelves.md"]},
                                  catalog=str(root / "no_catalog.json"), roots=[root])
        ck(r["fields"]["target_files"] == ["state/library_map_5shelves.md"] and not r["catalog"]["found"],
           "missing catalog → filesystem fallback autofill")

        # ⑧ 기준선 파일 없음(명시 경로) → 내장 스냅샷 fallback (다른 곳을 뒤지지 않음)
        bl = load_baseline(str(root / "no_baseline.json"))
        ck(bl.get("source") == "builtin_fallback" and bl.get("builtin_fallback") is True
           and len(bl.get("entries") or {}) == 7
           and "/home/fred9303/.hermes/scripts/queue_board.py" in bl["entries"]
           and all(v == "" for v in bl["entries"].values()),
           "missing baseline file → builtin fallback 7 paths (no hash strings)")
        rk_fb = classify_risk(["queue_board.py"], baseline=str(root / "no_baseline.json"), roots=[root])
        ck(rk_fb["level"] == "CRITICAL" and rk_fb["baseline"]["builtin_fallback"] is True,
           "builtin fallback still classifies queue_board.py CRITICAL")

        # ⑨ 롤백: INTAKE_RISK_DOD_V1=0 → 아무것도 읽지 않고 rc=0, --out 미생성
        out_p = root / "should_not_exist.json"
        env = dict(os.environ)
        env[ROLLBACK_ENV] = "0"
        cp = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--quiet",
             "--catalog", str(root / "no_catalog.json"),
             "--baseline", str(root / "no_baseline.json"),
             "--out", str(out_p)],
            capture_output=True, text=True, env=env, timeout=30,
        )
        try:
            payload = json.loads(cp.stdout.strip() or "{}")
        except Exception:  # noqa: BLE001
            payload = {}
        ck(cp.returncode == 0 and payload.get("disabled") is True and payload.get("written") is False
           and not out_p.exists(), "rollback env=0 → rc=0 disabled·written false · --out not created")

    passed = sum(1 for ok, _ in checks if ok)
    total = len(checks)
    return {
        "schema": SCHEMA + "_SELFTEST",
        "tool_version": TOOL_VERSION,
        "passed": passed,
        "total": total,
        "ok": passed == total,
        "checks": [{"name": n, "ok": ok} for ok, n in checks],
    }


# ────────────────────────────────────────────────────────────── 출력
def _summary_view(results: list[dict]) -> dict:
    out = []
    for r in results:
        v, rk, dod = r["validation"], r["risk"], r["dod"]
        out.append({
            "ticket_id": r["ticket_id"],
            "title": r["title"],
            "level": rk["level"],
            "categories": rk["categories"],
            "can_start": dod["can_start"],
            "missing": [m["field"] + ":" + m["code"] for m in v["MISSING"]],
            "autofilled": [f"{a['input']} → {a['output']} ({a['basis']})" for a in v["autofilled"]],
            "targets": v["fields"]["target_files"],
            "required_reviews": rk["required_reviews"],
            "dod_items": len(dod["items"]),
            "requires_approval": rk["human_approval_required"],
        })
    return {"schema": SCHEMA, "tool_version": TOOL_VERSION, "evaluated_at": _now_iso(),
            "tickets": out}


def _atomic_write_json(path_str: str, obj) -> bool:
    p = Path(path_str).expanduser()
    if p.is_symlink():
        raise ValueError("refusing to write to symlink: %s" % p)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:  # noqa: BLE001
            pass
        raise


def _print_disabled(quiet: bool):
    payload = {
        "schema": SCHEMA, "tool_version": TOOL_VERSION,
        "disabled": True, "reason": f"{ROLLBACK_ENV}=0", "written": False,
    }
    print(json.dumps(payload, ensure_ascii=False) if quiet else json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="17+31+35번 입력 자동 보정 · 완료 조건 · 위험도 차등 검수")
    ap.add_argument("--ticket", default="", help="티켓 JSON 파일 경로(없으면 대표 티켓 3종)")
    ap.add_argument("--catalog", default="", help="library_catalog_v1.json 경로")
    ap.add_argument("--baseline", default="", help="protected_core_hashes.json 경로")
    ap.add_argument("--root", action="append", default=[], help="실물 파일 검색 루트(반복 가능)")
    ap.add_argument("--now", default="", help="평가 시각 고정(YYYY-MM-DD HH:MM)")
    ap.add_argument("--out", default="", help="결과 JSON을 이 파일 1개에만 원자적으로 저장")
    ap.add_argument("--quiet", action="store_true", help="핵심 요약만 출력")
    ap.add_argument("--selftest", action="store_true", help="격리 자체시험")
    args = ap.parse_args(argv)

    # 롤백: 아무것도 읽지 않고 rc=0
    if not is_enabled():
        _print_disabled(args.quiet)
        return 0

    if args.selftest:
        res = _selftest()
        if args.out:
            _atomic_write_json(args.out, res)
        if args.quiet:
            print(json.dumps({"schema": res["schema"], "passed": res["passed"], "total": res["total"], "ok": res["ok"]},
                             ensure_ascii=False))
        else:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    roots = args.root if args.root else None
    if args.ticket:
        raw = Path(args.ticket).expanduser().read_text(encoding="utf-8")
        ticket_meta = json.loads(raw)
        res = evaluate_ticket(ticket_meta, catalog=args.catalog or None, baseline=args.baseline or None,
                              roots=roots, now=args.now or None)
        full_output = res
        view = _summary_view([res])
    else:
        results = [evaluate_ticket(t, catalog=args.catalog or None, baseline=args.baseline or None,
                                   roots=roots, now=args.now or None)
                   for t in demo_tickets()]
        full_output = results
        view = _summary_view(results)

    written = False
    if args.out:
        # --out 은 항상 전체 결과를 저장한다(--quiet 여부와 무관).
        _atomic_write_json(args.out, full_output)
        written = True
    if args.quiet:
        out_print = dict(view)
        if written:
            out_print["written"] = True
            out_print["out"] = str(Path(args.out).expanduser())
        print(json.dumps(out_print, ensure_ascii=False))
    else:
        print(json.dumps(full_output, ensure_ascii=False, indent=2))
        if written:
            print(f"# written: {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
