#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ride_share_and_assembly.py — 기가팩토리 50선 #5 작업 합승 + #16 다중 부품 조립기 (0원 · 읽기 전용 · 순수 stdlib).

#5 작업 합승 — coalesce_requests(...)
  (작업종류 kind, 대상파일 target, 입력해시 input_hash) 기준으로 같은·비슷한 중복 요청을 묶어
  1회 실행 결과를 공유하는 순수 판정/캐시 함수. 파일을 쓰지 않는다.
    · 같은 키 · TTL 창 안의 요청 3건 → 대표 1건만 실행(execute), 나머지는 join.
    · 입력해시가 다르면 → 별도 그룹으로 분리(split_keys, reason INPUT_HASH_DIFF).
    · TTL 만료 → 캐시 만료(age > ttl_sec) 또는 요청 창 만료 → 다시 실행(reexecuted, TTL_EXPIRED).
    · 캐시가 신선하고 해시가 같으면 → 실행 0건, 결과 참조(result_ref) 재사용(reuse).
    · 경로·한글(NFC)·대소문자(공백) 정규화로 '비슷한 요청'을 같은 키로 합친다.
    · 롤백 RIDE_SHARE_ASSEMBLY_V1=0 → 합승 없음(passthrough, 요청마다 그대로 실행).

#16 다중 부품 조립기 — plan_assembly(...)
  기존 레시피 목록/MANIFEST(실물은 support_recipes/recipes/MANIFEST.jsonl + support_recipes 레시피 JSON)을
  재사용해, 여러 레시피(부품)를 이어 붙일 때의 실행 계획만 정적으로 검증한다(실제 실행 0).
    · 순서: depends_on + 입출력 계약에서 유도한 생산자→소비자 간선으로 위상 정렬.
    · 입력/출력 계약: 각 단계가 요구하는 입력이 사슬 입구(chain_inputs)나 앞 단계의 출력에 있는지.
    · 순환 의존: 위상 정렬 잔여 → CYCLE 차단(cycle 경로 기록).
    · 누락 부품: 카탈로그에 없거나(MISSING_PART), 의존 부품이 조립 단계에서 빠진 경우 차단.
    · 부가 정보: 보관(archived) 레시피·핸들러 없음은 차단 대신 warnings로만 알린다.
    · 롤백 RIDE_SHARE_ASSEMBLY_V1=0 → skipped(읽지 않음).

재사용(무수정 읽기 전용)
  · core_kit.sha256_digest  ← 입력해시·정규화 해시 정본(없으면 hashlib 폴백)
  · recipe_exec_engine.load_all_recipes() ← 실물 레시피 200개 카탈로그 로더(없으면 JSON 직접 읽기 폴백)
  · support_recipes/recipes/MANIFEST.jsonl ← 상태·핸들러·제목 정본

안전 규칙
  · 순수 Python 표준 라이브러리만 사용. 네트워크 0 · LLM 0 · 서브프로세스 0.
  · 읽기 전용: 라이브 파일 쓰기 0 · 삭제 0 · 새 데몬/타이머/DB 0. 실행(execute) 0.
  · 롤백(1초): RIDE_SHARE_ASSEMBLY_V1=0 → 두 기능 모두 즉시 꺼짐(rc 0).

CLI
  python3 ride_share_and_assembly.py --selftest
  python3 ride_share_and_assembly.py --version
  python3 ride_share_and_assembly.py --plan spec.json          # {"steps":[...], "chain_inputs":[...]}
  python3 ride_share_and_assembly.py --plan - --no-catalog     # 표준입력 · 실물 카탈로그 미조회
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
SCHEMA = "ride_share_and_assembly_v1"
ROLLBACK_ENV = "RIDE_SHARE_ASSEMBLY_V1"
ROLLBACK_SPEC = "RIDE_SHARE_ASSEMBLY_V1=0"
ROOT_ENV = "RIDE_SHARE_ASSEMBLY_SCRIPTS_ROOT"
_FLAG_OFF = ("0", "false", "off", "no", "disabled")
_HEX = set("0123456789abcdefABCDEF")
_DEFAULT_SCRIPTS_ROOT = Path(__file__).resolve().parent
_CK_CACHE: Dict[str, Any] = {}
_ENGINE_CACHE: Dict[str, Any] = {}


# ---------------------------------------------------------------------------
# 스위치 · 경로 · 재사용 헬퍼
# ---------------------------------------------------------------------------

def is_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """RIDE_SHARE_ASSEMBLY_V1=0(또는 false/off/no/disabled)이면 즉시 비활성."""
    e = os.environ if env is None else env
    raw = str(e.get(ROLLBACK_ENV, "1")).strip().lower()
    return raw not in _FLAG_OFF


def scripts_root(env: Optional[Dict[str, str]] = None) -> Path:
    e = os.environ if env is None else env
    v = (e.get(ROOT_ENV) or "").strip()
    return Path(v) if v else _DEFAULT_SCRIPTS_ROOT


def _core_kit_module(root: Path):
    """zr_modules/core_kit.py 를 읽기 전용으로 한 번만 불러 sha256 정본을 재사용한다."""
    key = str(root)
    if key in _CK_CACHE:
        return _CK_CACHE[key]
    mod = None
    path = Path(root) / "zr_modules" / "core_kit.py"
    try:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("_ride_share_core_kit", str(path))
            if spec is not None and spec.loader is not None:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
    except Exception:
        mod = None
    _CK_CACHE[key] = mod
    return mod


def _sha256_hex(raw: bytes, root: Optional[Path] = None) -> Tuple[str, str]:
    rt = root or scripts_root()
    ck = _core_kit_module(rt)
    if ck is not None:
        try:
            v = ck.sha256_digest(raw)
            if isinstance(v, str) and len(v) == 64:
                return v.lower(), "core_kit.sha256_digest"
        except Exception:
            pass
    return hashlib.sha256(raw).hexdigest(), "hashlib"


def _norm_text(value: Any) -> str:
    return unicodedata.normalize("NFC", str(value if value is not None else "")).strip()


def normalize_kind(kind: Any) -> str:
    return _norm_text(kind).lower()


def normalize_target(target: Any) -> str:
    s = _norm_text(target).replace("\\", "/")
    if not s:
        return ""
    s = posixpath.normpath(s)
    return "" if s == "." else s


def canonical_input_hash(value: Any) -> str:
    """입력해시 정규화. 64자리 hex는 소문자 그대로, dict/list는 정렬 JSON 해시, 빈 값은 ''."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    elif isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        if not raw:
            return ""
    else:
        s = str(value).strip()
        if not s:
            return ""
        if len(s) == 64 and all(c in _HEX for c in s):
            return s.lower()
        raw = s.encode("utf-8")
    hexd, _src = _sha256_hex(raw)
    return hexd


# ---------------------------------------------------------------------------
# #5 작업 합승 (coalesce_requests)
# ---------------------------------------------------------------------------

def _cache_entries(cache: Any) -> Dict[str, Any]:
    if not isinstance(cache, dict):
        return {}
    ent = cache.get("entries")
    if isinstance(ent, dict):
        return dict(ent)
    return dict(cache)


def _cache_get(cache: Any, kind: str, target: str) -> Optional[Dict[str, Any]]:
    entries = _cache_entries(cache)
    e = entries.get("%s|%s" % (kind, target))
    return e if isinstance(e, dict) else None


def record_result(cache: Any = None, *, kind: str, target: str, input_hash: Any,
                  result_ref: str, now: Optional[float] = None,
                  ttl_sec: float = 600.0) -> Dict[str, Any]:
    """완료된 1회 실행 결과 참조를 합승 캐시(순수 dict)에 기록한 새 캐시를 돌려준다(디스크 쓰기 0)."""
    entries = _cache_entries(cache)
    k = normalize_kind(kind)
    t = normalize_target(target)
    cid = "%s|%s" % (k, t)
    entries[cid] = {
        "kind": k, "target": t,
        "input_hash": canonical_input_hash(input_hash),
        "result_ref": str(result_ref),
        "completed_at": float(now if now is not None else time.time()),
        "ttl_sec": max(0.0, float(ttl_sec)),
    }
    return {"entries": entries}


def _normalize_request(raw: Any, idx: int, now_f: float) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    rid = raw.get("request_id")
    if rid is None:
        rid = raw.get("id")
    if rid is None:
        rid = raw.get("rid")
    rid = _norm_text(rid)
    if not rid:
        return None
    kind = raw.get("kind")
    if kind is None:
        kind = raw.get("work_type")
    if kind is None:
        kind = raw.get("task_type")
    target = raw.get("target")
    if target is None:
        target = raw.get("target_file")
    if target is None:
        target = raw.get("file")
    if target is None:
        target = raw.get("path")
    ih = raw.get("input_hash")
    if ih is None:
        ih = raw.get("input_rev")
    if ih is None:
        ih = raw.get("input_sha")
    if ih is None and "input" in raw:
        ih = raw.get("input")
    ihash = canonical_input_hash(ih) if ih is not None else ""
    at = raw.get("requested_at")
    if at is None:
        at = raw.get("arrived_at")
    if at is None:
        at = raw.get("at")
    try:
        arrived = float(at) if at is not None else now_f
    except Exception:
        arrived = now_f
    return {
        "request_id": rid, "index": idx,
        "kind": normalize_kind(kind),
        "target": normalize_target(target),
        "input_hash": ihash, "arrived_at": arrived,
    }


def _share_summary(total: int, valid_n: int, out: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "requests": total, "valid": valid_n, "invalid": len(out["invalid"]),
        "groups": len(out["groups"]), "executed": len(out["execute"]),
        "joined": len(out["joined"]), "reused": len(out["reused"]),
        "split": len(out["split_keys"]), "reexecuted": len(out["reexecuted"]),
        "saved_executions": max(0, valid_n - len(out["execute"])),
    }


def coalesce_requests(requests: Any, *, now: Optional[float] = None, ttl_sec: float = 60.0,
                      cache: Any = None, env: Optional[Dict[str, str]] = None,
                      enabled: Optional[bool] = None) -> Dict[str, Any]:
    """#5 작업 합승 순수 판정 — 같은 (종류, 대상파일, 입력해시) 요청을 1회 실행으로 묶는다.

    반환의 'execute' 목록에 있는 요청만 실제로 실행하면 되고, 'joined'는 대표에게 합승,
    'reused'는 캐시 결과 참조(group_id) 재사용이다. 'executed'는 항상 0(이 함수는 판정만).
    """
    now_f = float(now if now is not None else time.time())
    ttl = max(0.0, float(ttl_sec))
    on = is_enabled(env) if enabled is None else bool(enabled)

    valid: List[Dict[str, Any]] = []
    invalid: List[Dict[str, Any]] = []
    seen_ids = set()
    total = 0
    for i, raw in enumerate(requests or []):
        total += 1
        req = _normalize_request(raw, i, now_f)
        if req is None:
            invalid.append({"index": i, "reason": "INVALID_REQUEST"})
            continue
        rid = req["request_id"]
        if rid in seen_ids:
            invalid.append({"index": i, "request_id": rid, "reason": "DUPLICATE_REQUEST_ID"})
            continue
        seen_ids.add(rid)
        valid.append(req)

    out: Dict[str, Any] = {
        "ok": True, "schema": SCHEMA, "feature": "#5_coalesce_requests",
        "version": VERSION, "enabled": on, "rollback_env": ROLLBACK_SPEC,
        "now": now_f, "ttl_sec": ttl, "executed": 0,
        "groups": [], "decisions": [], "execute": [], "joined": {},
        "reused": [], "split_keys": [], "reexecuted": [], "invalid": invalid,
    }

    if not on:
        for req in valid:
            rid = req["request_id"]
            gid = "passthrough:" + rid
            out["groups"].append({
                "group_id": gid, "leader": rid, "members": [rid], "execute": True,
                "source": "rollback_off", "kind": req["kind"], "target": req["target"],
                "input_hash": req["input_hash"], "started_at": req["arrived_at"],
                "reason": "ROLLBACK_OFF",
            })
            out["decisions"].append({
                "request_id": rid, "action": "passthrough", "group_id": gid,
                "leader": rid, "reason": "ROLLBACK_OFF",
            })
            out["execute"].append(rid)
        out["summary"] = _share_summary(total, len(valid), out)
        out["summary"]["mode"] = "rollback_off"
        return out

    active_by_key: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    groups: List[Dict[str, Any]] = out["groups"]

    for req in valid:
        rid = req["request_id"]
        kind, target = req["kind"], req["target"]
        ihash, arrived = req["input_hash"], req["arrived_at"]
        gkey = (kind, target, ihash)
        active = active_by_key.get(gkey)
        within = active is not None and (arrived - float(active["started_at"])) <= ttl

        if within and active.get("execute"):
            active["members"].append(rid)
            out["joined"][rid] = active["leader"]
            out["decisions"].append({
                "request_id": rid, "action": "join", "group_id": active["group_id"],
                "leader": active["leader"], "reason": "SAME_KEY_WITHIN_TTL",
            })
            continue

        if within and not active.get("execute"):
            active["members"].append(rid)
            out["reused"].append(rid)
            out["decisions"].append({
                "request_id": rid, "action": "reuse", "group_id": active["group_id"],
                "leader": None, "reason": "CACHE_FRESH_HIT",
            })
            continue

        reason = "NEW_REQUEST"
        source = "new"
        if active is not None and not within:
            active["closed_reason"] = "TTL_EXPIRED"
            reason = "TTL_EXPIRED"
            source = "reexecuted"
        else:
            entry = _cache_get(cache, kind, target)
            if isinstance(entry, dict):
                e_hash = str(entry.get("input_hash") or "")
                try:
                    completed = float(entry.get("completed_at"))
                except Exception:
                    completed = None
                try:
                    e_ttl = float(entry.get("ttl_sec", ttl))
                except Exception:
                    e_ttl = ttl
                if completed is not None:
                    age = now_f - completed
                    if e_hash != ihash:
                        reason = "INPUT_HASH_DIFF"
                        source = "split"
                    elif age <= e_ttl:
                        ref = str(entry.get("result_ref") or ("cache:%s|%s" % (kind, target)))
                        grp = {
                            "group_id": ref, "leader": None, "members": [rid], "execute": False,
                            "source": "cache", "kind": kind, "target": target,
                            "input_hash": ihash, "started_at": arrived,
                            "reason": "CACHE_FRESH_HIT", "result_ref": ref,
                        }
                        groups.append(grp)
                        active_by_key[gkey] = grp
                        out["reused"].append(rid)
                        out["decisions"].append({
                            "request_id": rid, "action": "reuse", "group_id": ref,
                            "leader": None, "reason": "CACHE_FRESH_HIT",
                        })
                        continue
                    else:
                        reason = "TTL_EXPIRED"
                        source = "reexecuted"

        gid = "grp:" + rid
        grp = {
            "group_id": gid, "leader": rid, "members": [rid], "execute": True,
            "source": source, "kind": kind, "target": target, "input_hash": ihash,
            "started_at": arrived, "reason": reason,
        }
        groups.append(grp)
        active_by_key[gkey] = grp
        out["execute"].append(rid)
        if reason == "TTL_EXPIRED":
            out["reexecuted"].append(rid)
        out["decisions"].append({
            "request_id": rid, "action": "execute", "group_id": gid,
            "leader": rid, "reason": reason,
        })

    by_kt: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for g in groups:
        kt = (g["kind"], g["target"])
        info = by_kt.setdefault(kt, {"hashes": [], "groups": []})
        if g["input_hash"] not in info["hashes"]:
            info["hashes"].append(g["input_hash"])
        if g["group_id"] not in info["groups"]:
            info["groups"].append(g["group_id"])
    for (kind, target), info in by_kt.items():
        if len(info["hashes"]) > 1:
            out["split_keys"].append({
                "kind": kind, "target": target, "input_hashes": info["hashes"],
                "groups": info["groups"], "reason": "INPUT_HASH_DIFF",
            })

    out["summary"] = _share_summary(total, len(valid), out)
    out["summary"]["mode"] = "coalesce"
    return out


# ---------------------------------------------------------------------------
# #16 다중 부품 조립기 (plan_assembly)
# ---------------------------------------------------------------------------

def _input_list(v: Any) -> List[str]:
    if v is None:
        return []
    if isinstance(v, str):
        s = _norm_text(v)
        return [s] if s else []
    if isinstance(v, (list, tuple)):
        out: List[str] = []
        for x in v:
            s = _norm_text(x)
            if s and s not in out:
                out.append(s)
        return out
    s = _norm_text(v)
    return [s] if s else []


def default_manifest_path(root: Optional[Path] = None) -> Path:
    rt = Path(root) if root else scripts_root()
    return rt / "support_recipes" / "recipes" / "MANIFEST.jsonl"


def load_manifest(path: Optional[Any] = None) -> List[Dict[str, Any]]:
    """MANIFEST.jsonl(또는 .json 목록/사전)을 읽는다. 없으면 빈 목록."""
    p = Path(path) if path else default_manifest_path()
    rows: List[Dict[str, Any]] = []
    try:
        if not p.is_file():
            return rows
        text = p.read_text(encoding="utf-8")
    except Exception:
        return rows
    if p.suffix.lower() == ".jsonl":
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
        return rows
    try:
        obj = json.loads(text)
    except Exception:
        return rows
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        if isinstance(obj.get("recipes"), list):
            return [x for x in obj["recipes"] if isinstance(x, dict)]
        for k, v in obj.items():
            if isinstance(v, dict):
                v = dict(v)
                v.setdefault("recipe_id", k)
                rows.append(v)
    return rows


def _engine_catalog(root: Path) -> Optional[Dict[str, Dict[str, Any]]]:
    """recipe_exec_engine.load_all_recipes() 재사용(실패 시 None → 직접 읽기 폴백)."""
    key = str(root)
    if key in _ENGINE_CACHE:
        return _ENGINE_CACHE[key]
    result: Optional[Dict[str, Dict[str, Any]]] = None
    p = Path(root) / "support_recipes" / "recipe_exec_engine.py"
    try:
        if p.is_file():
            spec = importlib.util.spec_from_file_location("_ride_share_recipe_engine", str(p))
            if spec is not None and spec.loader is not None:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                raw = mod.load_all_recipes()
                if isinstance(raw, dict) and raw:
                    result = raw
    except Exception:
        result = None
    _ENGINE_CACHE[key] = result
    return result


def _direct_catalog(root: Path) -> Dict[str, Dict[str, Any]]:
    sup = Path(root) / "support_recipes"
    files: List[Path] = []
    try:
        files.extend(sorted(sup.glob("SUPPORT_RECIPES_*.json")))
        files.extend(sorted((sup / "hq_exec").glob("EXEC_RECIPES_*.json")))
        files.extend(sorted((sup / "hq_exec").glob("HQ_RECIPES_*.json")))
    except Exception:
        pass
    out: Dict[str, Dict[str, Any]] = {}
    for p in files:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        items = data if isinstance(data, list) else (data.get("recipes") if isinstance(data, dict) else None)
        if not isinstance(items, list):
            continue
        for r in items:
            if isinstance(r, dict) and r.get("recipe_id"):
                out[str(r["recipe_id"])] = r
    return out


def load_catalog(root: Optional[Any] = None, manifest_path: Optional[Any] = None,
                 use_engine: bool = True, env: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """실물 레시피 200종 카탈로그(읽기 전용). recipe_exec_engine → 직접 JSON 순으로 재사용."""
    rt = Path(root) if root else scripts_root(env)
    rows = load_manifest(manifest_path or (rt / "support_recipes" / "recipes" / "MANIFEST.jsonl"))
    raw = _engine_catalog(rt) if use_engine else None
    source = "recipe_exec_engine.load_all_recipes"
    if not raw:
        raw = _direct_catalog(rt)
        source = "direct_json"
    manifest_by: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        rid = row.get("recipe_id")
        if rid:
            manifest_by[str(rid)] = row

    catalog: Dict[str, Dict[str, Any]] = {}
    for rid, r in raw.items():
        r = r if isinstance(r, dict) else {}
        mrow = manifest_by.get(str(rid), {})
        schema = r.get("output_schema")
        outputs = list(schema.keys()) if isinstance(schema, dict) else []
        title = mrow.get("title_ko")
        if not title:
            title = r.get("title_ko")
        status = mrow.get("status")
        if status is None:
            status = r.get("status")
        handler = mrow.get("handler")
        if handler is None:
            handler = r.get("handler")
        golden = mrow.get("golden_example_ref")
        if golden is None:
            golden = r.get("golden_example_ref")
        catalog[str(rid)] = {
            "part_id": str(rid), "recipe_id": str(rid),
            "title_ko": _norm_text(title or ""),
            "status": status, "handler": handler,
            "golden_example_ref": golden,
            "outputs": outputs,
            "required_args": r.get("required_args"),
            "source": source,
        }
    for rid, mrow in manifest_by.items():
        if rid not in catalog:
            catalog[rid] = {
                "part_id": rid, "recipe_id": rid,
                "title_ko": _norm_text(mrow.get("title_ko") or ""),
                "status": mrow.get("status"), "handler": mrow.get("handler"),
                "golden_example_ref": mrow.get("golden_example_ref"),
                "outputs": [], "required_args": None, "source": "manifest_only",
            }
    return catalog


def steps_from_catalog(recipe_ids: List[str], catalog: Dict[str, Dict[str, Any]], *,
                       depends_on: Optional[Dict[str, List[str]]] = None,
                       inputs: Optional[Dict[str, List[str]]] = None) -> List[Dict[str, Any]]:
    """실물 카탈로그의 레시피 ID들로 조립 단계 목록을 만든다(기본은 순서대로 쇠사슬 의존)."""
    deps_map = depends_on or {}
    ins_map = inputs or {}
    out: List[Dict[str, Any]] = []
    prev: Optional[str] = None
    for rid in recipe_ids:
        if rid in deps_map:
            deps = list(deps_map[rid])
        elif prev is not None:
            deps = [prev]
        else:
            deps = []
        step: Dict[str, Any] = {
            "part_id": rid, "depends_on": deps,
            "inputs": list(ins_map.get(rid, [])),
        }
        meta = catalog.get(rid) if isinstance(catalog, dict) else None
        if isinstance(meta, dict):
            step["outputs"] = list(meta.get("outputs") or [])
            step["title_ko"] = meta.get("title_ko") or ""
        out.append(step)
        prev = rid
    return out


def _find_cycle(order: List[str], ids: List[str], adj: Dict[str, set],
                idx: Dict[str, int]) -> List[str]:
    done = set(order)
    rem = [pid for pid in ids if pid not in done]
    rem_set = set(rem)
    color: Dict[str, int] = {}
    stack: List[str] = []

    def dfs(node: str) -> Optional[List[str]]:
        color[node] = 1
        stack.append(node)
        for nxt in sorted(adj.get(node, ()), key=lambda x: idx.get(x, 0)):
            if nxt not in rem_set:
                continue
            c = color.get(nxt, 0)
            if c == 1:
                i = stack.index(nxt)
                return stack[i:] + [nxt]
            if c == 0:
                r = dfs(nxt)
                if r:
                    return r
        stack.pop()
        color[node] = 2
        return None

    for node in rem:
        if color.get(node, 0) == 0:
            r = dfs(node)
            if r:
                return r
    return rem


def _plan_verdict(ok: bool, *, enabled: bool, skipped: bool, order: List[str],
                  steps: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                  errors: List[Dict[str, Any]], warnings: List[Dict[str, Any]],
                  catalog_checked: bool, cycle: Optional[List[str]] = None) -> Dict[str, Any]:
    codes: List[str] = []
    for e in errors:
        c = e.get("code")
        if c and c not in codes:
            codes.append(c)
    rep: Dict[str, Any] = {
        "ok": ok, "enabled": enabled, "skipped": skipped,
        "executed": False, "mode": "plan_only",
        "schema": SCHEMA, "version": VERSION, "rollback_env": ROLLBACK_SPEC,
        "verdict": "SKIPPED" if skipped else ("PLAN_OK" if ok else "BLOCKED"),
        "catalog_checked": bool(catalog_checked),
        "order": order, "steps": steps, "edges": edges,
        "errors": errors, "warnings": warnings, "reason_codes": codes,
    }
    if cycle:
        rep["cycle"] = cycle
    rep["summary"] = {
        "steps": len(steps), "ordered": len(order), "errors": len(errors),
        "warnings": len(warnings), "executed": 0,
    }
    return rep


def plan_assembly(steps: Any, *, catalog: Optional[Dict[str, Dict[str, Any]]] = None,
                  chain_inputs: Any = None, env: Optional[Dict[str, str]] = None,
                  enabled: Optional[bool] = None) -> Dict[str, Any]:
    """#16 다중 부품 조립기 정적 검증 — 실제 실행 없이 순서·계약·순환·누락만 판정한다."""
    on = is_enabled(env) if enabled is None else bool(enabled)
    if not on:
        return _plan_verdict(True, enabled=False, skipped=True, order=[], steps=[],
                             edges=[], errors=[], warnings=[], catalog_checked=False)

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    step_list: List[Dict[str, Any]] = []
    cat = catalog if isinstance(catalog, dict) else None

    for i, raw in enumerate(steps or []):
        if not isinstance(raw, dict):
            errors.append({"code": "INVALID_STEP", "index": i, "detail": "단계는 JSON 객체여야 함"})
            continue
        pid_raw = raw.get("part_id")
        if pid_raw is None:
            pid_raw = raw.get("recipe_id")
        if pid_raw is None:
            pid_raw = raw.get("id")
        pid = _norm_text(pid_raw)
        if not pid:
            errors.append({"code": "INVALID_STEP", "index": i, "detail": "part_id 없음"})
            continue
        meta = cat.get(pid) if cat is not None else None
        deps_raw = raw.get("depends_on")
        if deps_raw is None:
            deps_raw = raw.get("deps")
        ins_raw = raw.get("inputs")
        if ins_raw is None:
            ins_raw = raw.get("consumes")
        outs_raw = raw.get("outputs")
        if outs_raw is None:
            outs_raw = raw.get("produces")
        if outs_raw is None and isinstance(meta, dict):
            outs_raw = meta.get("outputs")
        title = raw.get("title_ko")
        if not title and isinstance(meta, dict):
            title = meta.get("title_ko")
        status = raw.get("status")
        if status is None and isinstance(meta, dict):
            status = meta.get("status")
        handler = raw.get("handler")
        if handler is None and isinstance(meta, dict):
            handler = meta.get("handler")
        step_list.append({
            "part_id": pid, "index": i,
            "depends_on": _input_list(deps_raw),
            "inputs": _input_list(ins_raw),
            "optional_inputs": _input_list(raw.get("optional_inputs")),
            "outputs": _input_list(outs_raw),
            "title_ko": _norm_text(title or ""),
            "status": status, "handler": handler,
        })

    if not step_list and not errors:
        errors.append({"code": "EMPTY_ASSEMBLY", "detail": "조립할 단계가 없음"})

    counts: Dict[str, int] = {}
    for st in step_list:
        counts[st["part_id"]] = counts.get(st["part_id"], 0) + 1
    for pid, c in counts.items():
        if c > 1:
            errors.append({"code": "DUPLICATE_PART", "part_id": pid, "detail": "같은 부품이 %d번 중복" % c})
    if errors:
        return _plan_verdict(False, enabled=True, skipped=False, order=[], steps=[],
                             edges=[], errors=errors, warnings=warnings,
                             catalog_checked=cat is not None)

    ids = [st["part_id"] for st in step_list]
    id_set = set(ids)
    by_id = {st["part_id"]: st for st in step_list}

    if cat is not None:
        for st in step_list:
            pid = st["part_id"]
            if pid not in cat:
                errors.append({"code": "MISSING_PART", "part_id": pid,
                               "detail": "카탈로그(MANIFEST·레시피)에 없는 부품"})
            else:
                meta = cat[pid]
                if isinstance(meta, dict):
                    if meta.get("status") == "archived":
                        warnings.append({"code": "ARCHIVED_RECIPE", "part_id": pid,
                                         "detail": "보관(archived) 상태 레시피"})
                    if not meta.get("handler"):
                        warnings.append({"code": "NO_HANDLER", "part_id": pid,
                                         "detail": "검증 핸들러 없음(precheck 전용일 수 있음)"})

    for st in step_list:
        for dep in st["depends_on"]:
            if dep in id_set:
                continue
            if cat is not None and dep in cat:
                errors.append({"code": "MISSING_PART", "part_id": dep, "step": st["part_id"],
                               "detail": "의존 부품이 조립 단계에 빠짐(카탈로그에는 있음)"})
            else:
                errors.append({"code": "MISSING_PART", "part_id": dep, "step": st["part_id"],
                               "detail": "정의되지 않은 의존 부품"})

    idx = {pid: i for i, pid in enumerate(ids)}
    adj: Dict[str, set] = {pid: set() for pid in ids}
    indeg: Dict[str, int] = {pid: 0 for pid in ids}
    edge_map: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def add_edge(a: str, b: str, kind: str, via: Optional[List[str]] = None) -> None:
        if a not in adj or b not in adj:
            return
        k = (a, b)
        em = edge_map.get(k)
        if em is None:
            em = {"from": a, "to": b, "kinds": [], "via": []}
            edge_map[k] = em
        if kind not in em["kinds"]:
            em["kinds"].append(kind)
        for v in (via or []):
            if v not in em["via"]:
                em["via"].append(v)
        if b not in adj[a]:
            adj[a].add(b)
            indeg[b] += 1

    for st in step_list:
        for dep in st["depends_on"]:
            if dep in adj:
                add_edge(dep, st["part_id"], "depends_on")

    producers: Dict[str, str] = {}
    for st in step_list:
        for out in st["outputs"]:
            if out in producers and producers[out] != st["part_id"]:
                warnings.append({"code": "DUPLICATE_OUTPUT", "key": out,
                                 "producers": [producers[out], st["part_id"]],
                                 "detail": "같은 출력 키를 두 부품이 생산"})
            elif out not in producers:
                producers[out] = st["part_id"]
    for st in step_list:
        for key in st["inputs"]:
            prod = producers.get(key)
            if prod and prod != st["part_id"]:
                add_edge(prod, st["part_id"], "io", [key])

    ready = sorted([pid for pid in ids if indeg[pid] == 0], key=idx.get)
    order: List[str] = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        for nxt in sorted(adj[cur], key=idx.get):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=idx.get)

    edges_list = [
        {"from": e["from"], "to": e["to"],
         "kind": "depends_on" if "depends_on" in e["kinds"] else e["kinds"][0],
         "kinds": list(e["kinds"]), "via": list(e["via"])}
        for e in edge_map.values()
    ]
    edges_list.sort(key=lambda e: (idx.get(e["from"], 0), idx.get(e["to"], 0)))

    if len(order) < len(ids):
        cycle = _find_cycle(order, ids, adj, idx)
        errors.append({"code": "CYCLE", "cycle": cycle,
                       "detail": "순환 의존: " + " → ".join(cycle)})
        return _plan_verdict(False, enabled=True, skipped=False, order=[], steps=[],
                             edges=edges_list, errors=errors, warnings=warnings,
                             catalog_checked=cat is not None, cycle=cycle)

    available = set(_input_list(chain_inputs))
    planned_steps: List[Dict[str, Any]] = []
    for pos, pid in enumerate(order):
        st = by_id[pid]
        before = set(available)
        missing: List[str] = []
        for key in st["inputs"]:
            if key not in before:
                missing.append(key)
                prod = producers.get(key)
                if prod:
                    errors.append({"code": "CONTRACT_ORDER", "part_id": pid, "key": key,
                                   "producer": prod,
                                   "detail": "입력 '%s' 생산자 %s보다 소비자 %s가 먼저 실행됨" % (key, prod, pid)})
                else:
                    errors.append({"code": "MISSING_INPUT", "part_id": pid, "key": key,
                                   "detail": "입력 계약 '%s'을(를) 생산하는 부품이 없음" % key})
        available.update(st["outputs"])
        planned_steps.append({
            "position": pos, "part_id": pid, "title_ko": st["title_ko"],
            "status": st["status"], "handler": st["handler"],
            "depends_on": st["depends_on"],
            "inputs": st["inputs"],
            "resolved_inputs": [k for k in st["inputs"] if k in before],
            "missing_inputs": missing,
            "optional_inputs": st["optional_inputs"],
            "outputs": st["outputs"],
            "consumes_from": dict((k, producers[k]) for k in st["inputs"] if k in producers),
        })

    ok = len(errors) == 0
    rep = _plan_verdict(ok, enabled=True, skipped=False, order=order,
                        steps=planned_steps, edges=edges_list, errors=errors,
                        warnings=warnings, catalog_checked=cat is not None)
    rep["chain_inputs"] = sorted(_input_list(chain_inputs))
    return rep


# ---------------------------------------------------------------------------
# 자체 시험
# ---------------------------------------------------------------------------

def _selftest() -> int:
    def _req(rid: str, kind: str = "analyze", target: str = "a.py",
             ihash: str = "h1", at: Optional[float] = None) -> Dict[str, Any]:
        d: Dict[str, Any] = {"request_id": rid, "kind": kind, "target": target, "input_hash": ihash}
        if at is not None:
            d["requested_at"] = at
        return d

    def share_same3_to_1():
        rep = coalesce_requests([_req("r1"), _req("r2"), _req("r3")], now=1000.0, ttl_sec=60)
        ok = (rep["enabled"] and rep["execute"] == ["r1"]
              and rep["joined"] == {"r2": "r1", "r3": "r1"}
              and len(rep["groups"]) == 1
              and rep["summary"]["saved_executions"] == 2
              and rep["executed"] == 0)
        return ok, "execute=%r joined=%r groups=%d" % (rep["execute"], rep["joined"], len(rep["groups"]))

    def share_similar_normalized():
        nfd_target = unicodedata.normalize("NFD", "data/a.py")
        rep = coalesce_requests([
            _req("r1", kind="분석", target="./data//a.py", ihash="h1"),
            _req("r2", kind=" 분석 ", target="data/./a.py", ihash=" h1 "),
            _req("r3", kind="분석", target=nfd_target, ihash="h1"),
        ], now=100.0, ttl_sec=60)
        ok = (len(rep["groups"]) == 1 and rep["execute"] == ["r1"]
              and rep["joined"] == {"r2": "r1", "r3": "r1"})
        return ok, "groups=%d execute=%r target=%r" % (len(rep["groups"]), rep["execute"],
                                                       rep["groups"][0]["target"] if rep["groups"] else None)

    def share_diff_input_split():
        rep = coalesce_requests([_req("r1", ihash="h1"), _req("r2", ihash="h2"),
                                 _req("r3", ihash="h1")], now=10.0, ttl_sec=60)
        ok = (rep["execute"] == ["r1", "r2"] and rep["joined"].get("r3") == "r1"
              and len(rep["groups"]) == 2 and len(rep["split_keys"]) == 1
              and rep["split_keys"][0]["reason"] == "INPUT_HASH_DIFF")
        return ok, "execute=%r joined=%r split=%d" % (rep["execute"], rep["joined"], len(rep["split_keys"]))

    def share_cache_fresh_reuse():
        cache = record_result(None, kind="analyze", target="a.py", input_hash="h1",
                              result_ref="res:001", now=90.0, ttl_sec=60.0)
        rep = coalesce_requests([_req("r1", ihash="h1"), _req("r2", ihash="h1")],
                                now=100.0, ttl_sec=60.0, cache=cache)
        ok = (rep["execute"] == [] and rep["reused"] == ["r1", "r2"]
              and all(d["action"] == "reuse" for d in rep["decisions"])
              and len(rep["groups"]) == 1 and rep["groups"][0]["group_id"] == "res:001")
        return ok, "execute=%r reused=%r gid=%r" % (rep["execute"], rep["reused"],
                                                    rep["groups"][0]["group_id"] if rep["groups"] else None)

    def share_ttl_expired_reexecute():
        cache = record_result(None, kind="analyze", target="a.py", input_hash="h1",
                              result_ref="res:001", now=0.0, ttl_sec=60.0)
        rep1 = coalesce_requests([_req("r1", ihash="h1")], now=100.0, ttl_sec=60.0, cache=cache)
        ok1 = (rep1["execute"] == ["r1"] and rep1["reused"] == []
               and rep1["decisions"][0]["reason"] == "TTL_EXPIRED")
        rep2 = coalesce_requests([_req("a", ihash="h1", at=0.0), _req("b", ihash="h1", at=100.0)],
                                 now=100.0, ttl_sec=60.0)
        ok2 = (rep2["execute"] == ["a", "b"] and "b" in rep2["reexecuted"]
               and len(rep2["groups"]) == 2)
        return (ok1 and ok2), "cache_reason=%r window_reexec=%r" % (
            rep1["decisions"][0]["reason"], rep2["reexecuted"])

    def share_cache_hash_mismatch_split():
        cache = record_result(None, kind="analyze", target="a.py", input_hash="h1",
                              result_ref="res:001", now=95.0, ttl_sec=60.0)
        rep = coalesce_requests([_req("r1", ihash="h2")], now=100.0, ttl_sec=60.0, cache=cache)
        ok = (rep["reused"] == [] and rep["execute"] == ["r1"]
              and rep["decisions"][0]["reason"] == "INPUT_HASH_DIFF")
        return ok, "reason=%r" % rep["decisions"][0]["reason"]

    def share_rollback_off_no_merge():
        rep = coalesce_requests([_req("r1"), _req("r2"), _req("r3")], now=1.0, ttl_sec=60,
                                env={ROLLBACK_ENV: "0"})
        ok = (rep["enabled"] is False and rep["execute"] == ["r1", "r2", "r3"]
              and rep["joined"] == {} and len(rep["groups"]) == 3
              and all(d["action"] == "passthrough" and d["reason"] == "ROLLBACK_OFF"
                      for d in rep["decisions"])
              and rep["summary"]["mode"] == "rollback_off")
        return ok, "enabled=%r execute=%r" % (rep["enabled"], rep["execute"])

    def share_invalid_request():
        rep = coalesce_requests([{"kind": "x"}, _req("r1"), _req("r1")], now=1.0)
        ok = (len(rep["invalid"]) == 2
              and rep["invalid"][0]["reason"] == "INVALID_REQUEST"
              and rep["invalid"][1]["reason"] == "DUPLICATE_REQUEST_ID"
              and rep["execute"] == ["r1"])
        return ok, "invalid=%r" % rep["invalid"]

    def assembly_chain3_ok():
        steps = [
            {"part_id": "A", "inputs": ["raw"], "outputs": ["a"]},
            {"part_id": "B", "depends_on": ["A"], "inputs": ["a"], "outputs": ["b"]},
            {"part_id": "C", "depends_on": ["B"], "inputs": ["b"], "outputs": ["done"]},
        ]
        rep = plan_assembly(steps, chain_inputs=["raw"])
        ok = (rep["ok"] is True and rep["order"] == ["A", "B", "C"]
              and rep["executed"] is False and rep["mode"] == "plan_only"
              and rep["steps"][2]["resolved_inputs"] == ["b"]
              and rep["steps"][1]["consumes_from"] == {"a": "A"}
              and rep["summary"]["errors"] == 0)
        return ok, "order=%r verdict=%r" % (rep["order"], rep["verdict"])

    def assembly_io_auto_order():
        steps = [
            {"part_id": "B", "inputs": ["a"], "outputs": ["b"]},
            {"part_id": "A", "inputs": ["raw"], "outputs": ["a"]},
        ]
        rep = plan_assembly(steps, chain_inputs=["raw"])
        ok = (rep["ok"] is True and rep["order"] == ["A", "B"]
              and any(e["kind"] == "io" and e["from"] == "A" and e["to"] == "B"
                      and e["via"] == ["a"] for e in rep["edges"]))
        return ok, "order=%r edges=%d" % (rep["order"], len(rep["edges"]))

    def assembly_cycle_blocked():
        steps = [
            {"part_id": "A", "depends_on": ["B"], "outputs": ["a"]},
            {"part_id": "B", "depends_on": ["A"], "outputs": ["b"]},
        ]
        rep = plan_assembly(steps)
        cyc = [e for e in rep["errors"] if e.get("code") == "CYCLE"]
        ok = (rep["ok"] is False and "CYCLE" in rep["reason_codes"] and rep["order"] == []
              and len(cyc) == 1 and len(cyc[0].get("cycle") or []) >= 2)
        return ok, "codes=%r cycle=%r" % (rep["reason_codes"], cyc[0].get("cycle") if cyc else None)

    def assembly_io_cycle_blocked():
        steps = [
            {"part_id": "A", "inputs": ["y"], "outputs": ["x"]},
            {"part_id": "B", "inputs": ["x"], "outputs": ["y"]},
        ]
        rep = plan_assembly(steps)
        ok = rep["ok"] is False and "CYCLE" in rep["reason_codes"] and rep["order"] == []
        return ok, "codes=%r order=%r" % (rep["reason_codes"], rep["order"])

    def assembly_missing_part_blocked():
        rep1 = plan_assembly([{"part_id": "A", "depends_on": ["ghost"], "outputs": ["a"]}])
        cat = {"A": {"part_id": "A", "title_ko": "에이", "status": "active",
                     "handler": "h.py:f", "outputs": ["a"]}}
        rep2 = plan_assembly([{"part_id": "ZZ", "inputs": []}], catalog=cat)
        rep3 = plan_assembly([{"part_id": "A", "depends_on": ["B"], "outputs": ["a"]}], catalog=cat)
        ok = (rep1["ok"] is False and "MISSING_PART" in rep1["reason_codes"]
              and rep2["ok"] is False and "MISSING_PART" in rep2["reason_codes"]
              and rep3["ok"] is False and "MISSING_PART" in rep3["reason_codes"])
        return ok, "codes=%r/%r/%r" % (rep1["reason_codes"], rep2["reason_codes"], rep3["reason_codes"])

    def assembly_missing_input_blocked():
        rep = plan_assembly([{"part_id": "A", "inputs": ["needed"], "outputs": ["a"]}])
        ok = (rep["ok"] is False and "MISSING_INPUT" in rep["reason_codes"]
              and rep["errors"][0].get("key") == "needed")
        return ok, "codes=%r key=%r" % (rep["reason_codes"],
                                        rep["errors"][0].get("key") if rep["errors"] else None)

    def assembly_rollback_off():
        rep = plan_assembly([{"part_id": "A", "inputs": [], "outputs": ["a"]}],
                            env={ROLLBACK_ENV: "0"})
        ok = (rep["enabled"] is False and rep["skipped"] is True and rep["ok"] is True
              and rep["verdict"] == "SKIPPED" and rep["order"] == []
              and rep["executed"] is False)
        return ok, "verdict=%r enabled=%r" % (rep["verdict"], rep["enabled"])

    def assembly_catalog_metadata():
        cat = {"R001": {"part_id": "R001", "title_ko": "중복 티켓 후보 자동 탐지",
                        "status": "archived", "handler": None, "outputs": ["status", "verdict"]}}
        rep = plan_assembly([{"part_id": "R001", "inputs": ["raw"], "outputs": ["verdict"]}],
                            catalog=cat, chain_inputs=["raw"])
        codes = [w["code"] for w in rep["warnings"]]
        ok = (rep["ok"] is True and rep["catalog_checked"] is True
              and rep["steps"][0]["title_ko"] == "중복 티켓 후보 자동 탐지"
              and "ARCHIVED_RECIPE" in codes and "NO_HANDLER" in codes)
        return ok, "warnings=%r" % codes

    def assembly_real_manifest_catalog():
        root = scripts_root()
        manifest = load_manifest(root / "support_recipes" / "recipes" / "MANIFEST.jsonl")
        catalog = load_catalog(root=root, use_engine=True)
        if len(manifest) != 200 or len(catalog) != 200:
            return False, "manifest=%d catalog=%d" % (len(manifest), len(catalog))
        for rid in ("R001", "H001", "E001"):
            if rid not in catalog or not catalog[rid].get("title_ko"):
                return False, "missing real recipe %s" % rid
        steps = steps_from_catalog(
            ["R001", "H001", "E001"], catalog,
            inputs={"H001": ["verdict"], "E001": ["action_or_verdict"]},
        )
        rep = plan_assembly(steps, catalog=catalog, chain_inputs=[])
        ok_chain = (rep["ok"] is True and rep["order"] == ["R001", "H001", "E001"]
                    and rep["executed"] is False
                    and rep["steps"][0]["title_ko"] == catalog["R001"]["title_ko"])
        bad = plan_assembly([{"part_id": "Z999"}], catalog=catalog)
        ok_bad = bad["ok"] is False and "MISSING_PART" in bad["reason_codes"]
        ok = ok_chain and ok_bad
        return ok, "manifest=%d catalog=%d order=%r src=%s" % (
            len(manifest), len(catalog), rep.get("order"),
            (catalog.get("R001") or {}).get("source"))

    def source_stdlib_readonly_only():
        src = Path(__file__).resolve().read_text(encoding="utf-8")
        mods = set()
        for line in src.splitlines():
            m = re.match(r"^(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
            if m:
                mods.add(m.group(1))
        allowed = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}
        bad = sorted(m for m in mods if m not in allowed)
        risky = sorted(m for m in mods
                       if m in {"subprocess", "socket", "urllib", "http", "shutil", "requests"})
        return (not bad and not risky), "non_stdlib=%r risky=%r" % (bad, risky)

    cases = [
        ("share_same3_to_1", share_same3_to_1),
        ("share_similar_normalized", share_similar_normalized),
        ("share_diff_input_split", share_diff_input_split),
        ("share_cache_fresh_reuse", share_cache_fresh_reuse),
        ("share_ttl_expired_reexecute", share_ttl_expired_reexecute),
        ("share_cache_hash_mismatch_split", share_cache_hash_mismatch_split),
        ("share_rollback_off_no_merge", share_rollback_off_no_merge),
        ("share_invalid_request", share_invalid_request),
        ("assembly_chain3_ok", assembly_chain3_ok),
        ("assembly_io_auto_order", assembly_io_auto_order),
        ("assembly_cycle_blocked", assembly_cycle_blocked),
        ("assembly_io_cycle_blocked", assembly_io_cycle_blocked),
        ("assembly_missing_part_blocked", assembly_missing_part_blocked),
        ("assembly_missing_input_blocked", assembly_missing_input_blocked),
        ("assembly_rollback_off", assembly_rollback_off),
        ("assembly_catalog_metadata", assembly_catalog_metadata),
        ("assembly_real_manifest_catalog", assembly_real_manifest_catalog),
        ("source_stdlib_readonly_only", source_stdlib_readonly_only),
    ]

    passed = 0
    failed: List[str] = []
    for name, fn in cases:
        try:
            ok, detail = fn()
        except Exception as exc:  # pragma: no cover - 시험 실패도 보고
            ok, detail = False, "exception:%s:%s" % (type(exc).__name__, exc)
        if ok:
            passed += 1
            print("PASS %s :: %s" % (name, detail))
        else:
            failed.append("%s :: %s" % (name, detail))
            print("FAIL %s :: %s" % (name, detail))
    print("SELFTEST_SUMMARY pass=%d fail=%d total=%d" % (passed, len(failed), len(cases)))
    return 0 if not failed else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="50선 #5 작업 합승 + #16 다중 부품 조립기 (읽기 전용 · 롤백 %s)" % ROLLBACK_SPEC)
    ap.add_argument("--selftest", action="store_true", help="자체 시험 실행")
    ap.add_argument("--version", action="store_true", help="버전 출력")
    ap.add_argument("--plan", metavar="SPEC_JSON",
                    help="조립 명세 JSON 경로(- 이면 표준입력). 실제 실행 없이 계획만 검증")
    ap.add_argument("--no-catalog", action="store_true", help="--plan 에서 실물 카탈로그를 읽지 않음")
    args = ap.parse_args(argv)

    if args.version:
        print("%s %s" % (SCHEMA, VERSION))
        return 0
    if args.selftest:
        return _selftest()
    if args.plan:
        try:
            if args.plan == "-":
                spec = json.loads(sys.stdin.read())
            else:
                spec = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        except Exception as exc:
            print(json.dumps({"ok": False, "error": "SPEC_READ_FAIL", "detail": str(exc)},
                             ensure_ascii=False))
            return 2
        if not isinstance(spec, dict):
            print(json.dumps({"ok": False, "error": "SPEC_INVALID", "detail": "최상위는 JSON 객체"},
                             ensure_ascii=False))
            return 2
        catalog = None if args.no_catalog else load_catalog()
        steps = spec.get("steps") if spec.get("steps") is not None else (spec.get("parts") or [])
        chain_inputs = spec.get("chain_inputs")
        if chain_inputs is None:
            chain_inputs = spec.get("inputs") or []
        rep = plan_assembly(steps, catalog=catalog, chain_inputs=chain_inputs)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0 if rep.get("ok") else 1
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
