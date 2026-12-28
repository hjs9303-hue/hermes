#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qa_meta_verifier.py — 검사기 메타 검증기 V1 (0원 · 순수 Python stdlib)

검사기 3종을 '검사하는' 검사기.
  41) 돌연변이 자체 시험 — 오늘 만든 핵심 검사기 3종
      (zero_token_diag_matcher.py · jobcard_chain_hook.py · impact_valid_gate.py)에
      일부러 망가진 입력(rc=1 · SHA 불일치 · 빈 값 · 미지 오류 · 롤백)을 넣어
      진짜 잡아내는지(catch_rate)를 자동 실측한다.
  42) 경계값 자동 공격 — 빈 문자열 · None · 초대형 값(10만 자) · 중복 항목 ·
      만료 타임스탬프 · 역순 목록 6종 반례를 자동 생성해 3종 × 6종 = 18칸을 공격하고
      크래시(Exception) 건수와 방어율(defense_rate)을 낸다.
  44) 안전 배포 비교 도우미 — shadow_compare(old_fn, new_fn, cases):
      같은 입력에 출력 차이 · 예외 차이 · 속도 차이를 JSON 으로 보고한다(운영 쓰기 0).

안전 규칙
  · 순수 Python stdlib 만 사용 · LLM 호출 0회 · 네트워크 0회
  · 읽기 전용: 대상 검사기·state 파일을 쓰지 않는다. (임시 시험용 폴더는 tempfile 안에서만)
  · sys.dont_write_bytecode = True → 대상 scripts 폴더에 __pycache__ 조차 만들지 않는다.
  · --out 을 줄 때만 그 한 파일을 원자적으로 쓴다(대상 scripts 폴더 안은 거부).
  · delete=0 · 새 데몬/타이머/DB 없음.

롤백
  QA_META_VERIFIER_V1=0 → 아무것도 읽지 않고 ROLLBACK_SAFE_STOP · rc 0.

CLI
  python3 qa_meta_verifier.py verify   [--scripts-dir DIR] [--out PATH] [--quiet]
  python3 qa_meta_verifier.py selftest [--scripts-dir DIR]
  python3 qa_meta_verifier.py status
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import datetime as _dt
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

VERSION = "1.0.0"
SCHEMA = "qa_meta_verifier.v1"
ENV_FLAG = "QA_META_VERIFIER_V1"
SCRIPTS_DIR_ENV = "QA_META_SCRIPTS_DIR"
DEFAULT_SCRIPTS_DIR = os.path.join(os.path.expanduser("~"), ".hermes", "scripts")

VERIFIER_FILES = [
    "zero_token_diag_matcher.py",
    "jobcard_chain_hook.py",
    "impact_valid_gate.py",
]
SHORT = {
    "zero_token_diag_matcher.py": "diag",
    "jobcard_chain_hook.py": "jobcard",
    "impact_valid_gate.py": "impact",
}
ACTION_ORDER = ["state_update", "lesson_line", "promote_tickets", "notify"]

BOUNDARY_TYPES = [
    "empty_string",
    "none_value",
    "huge_100k",
    "duplicates",
    "expired_timestamp",
    "reversed_order",
]


# --------------------------------------------------------------------------- 기본 도우미

def enabled():
    """롤백 스위치. QA_META_VERIFIER_V1=0 이면 False."""
    raw = os.environ.get(ENV_FLAG, "1")
    return str(raw).strip().lower() not in ("0", "false", "off", "no")


def _now_iso():
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


@contextlib.contextmanager
def _env_scope(updates):
    saved = {}
    for k, v in updates.items():
        saved[k] = os.environ.get(k)
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = str(v)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _norm_json(obj):
    """비교용 정규화 — JSON 직렬화 가능한 값으로(키 정렬은 compare 때)."""
    try:
        return json.loads(json.dumps(obj, ensure_ascii=False, default=str))
    except Exception:
        return {"__repr__": repr(obj)[:500]}


def _canon(obj):
    return json.dumps(_norm_json(obj), sort_keys=True, ensure_ascii=False, default=str)


def _preview(obj, limit=200):
    s = str(obj)
    if len(s) > limit:
        s = s[: limit - 1] + "…"
    return s


def _atomic_write_json(path, payload):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _out_allowed(out_path, scripts_dir):
    """--out 은 대상 scripts 폴더 안이면 거부(읽기 전용 보호)."""
    try:
        out_abs = Path(os.path.expanduser(str(out_path))).resolve()
        sd_abs = Path(os.path.expanduser(str(scripts_dir))).resolve()
    except Exception:
        return False
    if out_abs == sd_abs or sd_abs in out_abs.parents:
        return False
    return True


_MODULE_CACHE = {}


def load_module(path, alias=None):
    """파일 경로에서 모듈 하나만 읽어 온다(캐시). __pycache__ 쓰지 않음."""
    key = str(Path(path).resolve()) + ("::" + alias if alias else "")
    if key in _MODULE_CACHE:
        return _MODULE_CACHE[key]
    spec = importlib.util.spec_from_file_location(
        "qmv_%s_%d" % (Path(path).stem, len(_MODULE_CACHE)), str(path)
    )
    if spec is None or spec.loader is None:
        raise ImportError("cannot load %s" % path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    _MODULE_CACHE[key] = mod
    return mod


def rollback_result():
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "status": "ROLLBACK_SAFE_STOP",
        "ok": True,
        "enabled": False,
        "flag": "%s=0" % ENV_FLAG,
        "readonly": True,
        "operations_write": 0,
        "llm_calls": 0,
        "note": "QA_META_VERIFIER_V1=0 — 아무것도 읽지/쓰지 않고 멈춤",
    }


# --------------------------------------------------------------------------- 41) 돌연변이 자체 시험

def _mut_case(cid, verifier, fault, desc, caught, evidence=""):
    return {
        "id": cid,
        "verifier": verifier,
        "fault": fault,
        "desc": desc,
        "caught": bool(caught),
        "evidence": _preview(evidence, 240),
    }


def _check(name, passed, detail=""):
    return {"id": name, "passed": bool(passed), "detail": _preview(detail, 240)}


def _suite_diag(mod, empty_state_dir):
    name = "zero_token_diag_matcher.py"
    out = {"verifier": name, "import_ok": True, "controls": [], "cases": [], "error": ""}
    try:
        dm = mod.DiagMatcher(state_dir=empty_state_dir)
    except Exception as exc:  # noqa: BLE001
        out["import_ok"] = False
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
        return out

    # 대조군(정상 입력은 맞혀야 한다)
    try:
        r = dm.diagnose("OperationalError: database is locked")
        out["controls"].append(_check(
            "diag_known_pattern",
            isinstance(r, dict) and r.get("matched") is True and r.get("cause") == "sqlite_locked"
            and r.get("source") == "builtin",
            _preview(r),
        ))
    except Exception as exc:  # noqa: BLE001
        out["controls"].append(_check("diag_known_pattern", False, "EXC %s: %s" % (type(exc).__name__, exc)))
    try:
        dm2 = mod.DiagMatcher(state_dir=os.path.join(empty_state_dir, "missing_dir_xyz"))
        r2 = dm2.diagnose("OperationalError: database is locked")
        out["controls"].append(_check(
            "diag_missing_state_dir_still_works",
            isinstance(r2, dict) and r2.get("matched") is True and r2.get("cause") == "sqlite_locked",
            _preview(r2),
        ))
    except Exception as exc:  # noqa: BLE001
        out["controls"].append(_check("diag_missing_state_dir_still_works", False, "EXC %s: %s" % (type(exc).__name__, exc)))

    def add(cid, fault, desc, fn):
        try:
            caught, ev = fn()
        except Exception as exc:  # noqa: BLE001
            caught, ev = False, "EXCEPTION %s: %s" % (type(exc).__name__, exc)
        out["cases"].append(_mut_case(cid, name, fault, desc, caught, ev))

    def must_unknown(text):
        r = dm.diagnose(text)
        caught = (
            isinstance(r, dict)
            and r.get("matched") is False
            and r.get("cause") == "UNKNOWN"
        )
        return caught, "matched=%s cause=%s source=%s" % (
            (r or {}).get("matched") if isinstance(r, dict) else "?",
            (r or {}).get("cause") if isinstance(r, dict) else "?",
            (r or {}).get("source") if isinstance(r, dict) else "?",
        )

    add("d_empty_string", "빈 값", "빈 문자열은 억지 매칭 없이 UNKNOWN 이어야 한다", lambda: must_unknown(""))
    add("d_whitespace_only", "빈 값", "공백·줄바꿈만 있는 입력도 UNKNOWN", lambda: must_unknown("  \n\t  "))
    add("d_none_input", "빈 값", "None 입력도 크래시 없이 UNKNOWN", lambda: must_unknown(None))
    add("d_unknown_error", "미지 오류", "모르는 오류 문구는 UNKNOWN(추측 금지)",
        lambda: must_unknown("ZZZ_QX_UNKNOWN_9981 미지의 오류 — 원인 불명"))
    add("d_generic_error_only", "미지 오류", "'ERROR something failed' 같은 일반 문구는 오탐 없이 UNKNOWN",
        lambda: must_unknown("ERROR something failed"))
    add("d_rc1_no_context", "rc=1", "원인 단서 없는 'worker exit rc=1' 은 UNKNOWN",
        lambda: must_unknown("worker exit rc=1"))
    add("d_non_string_type", "미지 오류", "정수 1234567890 같은 비문자열도 UNKNOWN", lambda: must_unknown(1234567890))

    def rollback_case():
        with _env_scope({"ZERO_DIAG_MATCHER_V1": "0"}):
            r = dm.diagnose("OperationalError: database is locked")
        caught = isinstance(r, dict) and r.get("matched") is False and r.get("source") == "rollback"
        return caught, "matched=%s source=%s" % (
            (r or {}).get("matched") if isinstance(r, dict) else "?",
            (r or {}).get("source") if isinstance(r, dict) else "?",
        )

    add("d_rollback_flag_off", "롤백", "ZERO_DIAG_MATCHER_V1=0 이면 알려진 오류도 매칭을 꺼야 한다", rollback_case)
    return out


def _jobcard_base():
    card = {
        "req_id": "REQ-MUT-01",
        "input_sha": "a" * 64,
        "downstream_tickets": ["T-2", "T-3"],
        "title": "자체시험",
    }
    verify = {
        "req_id": "REQ-MUT-01",
        "input_sha": "a" * 64,
        "verify_rc": 0,
        "artifact_sha": ["b" * 64],
        "lesson_line": "[검증완료] REQ-MUT-01 | rc=0",
    }
    return card, verify


def _suite_jobcard(mod, td):
    name = "jobcard_chain_hook.py"
    out = {"verifier": name, "import_ok": True, "controls": [], "cases": [], "error": ""}
    order = list(getattr(mod, "ACTION_ORDER", ACTION_ORDER))

    def call(card, verify, now=""):
        return mod.build_chain_plan(card, verify, now=now)

    card, verify = _jobcard_base()
    try:
        r = call(copy.deepcopy(card), copy.deepcopy(verify))
        types = [a.get("type") for a in (r or {}).get("actions", [])] if isinstance(r, dict) else None
        out["controls"].append(_check(
            "jobcard_valid_card_passes_4_actions",
            isinstance(r, dict) and r.get("ok") is True and types == order and r.get("blocked_reasons") == [],
            _preview({"ok": (r or {}).get("ok") if isinstance(r, dict) else None, "types": types}),
        ))
    except Exception as exc:  # noqa: BLE001
        out["controls"].append(_check("jobcard_valid_card_passes_4_actions", False, "EXC %s: %s" % (type(exc).__name__, exc)))

    def add(cid, fault, desc, fn):
        try:
            caught, ev = fn()
        except Exception as exc:  # noqa: BLE001
            caught, ev = False, "EXCEPTION %s: %s" % (type(exc).__name__, exc)
        out["cases"].append(_mut_case(cid, name, fault, desc, caught, ev))

    def blocked(c, v, reason=None):
        r = call(c, v)
        ok_blocked = (
            isinstance(r, dict)
            and r.get("ok") is False
            and r.get("actions") == []
            and (reason is None or reason in (r.get("blocked_reasons") or []))
        )
        return ok_blocked, "ok=%s reasons=%s" % (
            (r or {}).get("ok") if isinstance(r, dict) else "?",
            (r or {}).get("blocked_reasons") if isinstance(r, dict) else "?",
        )

    def with_verify(**kv):
        c, v = _jobcard_base()
        v.update(kv)
        return c, v

    def with_card(**kv):
        c, v = _jobcard_base()
        c.update(kv)
        return c, v

    add("j_rc_1", "rc=1", "verify_rc=1 이면 4단(actions) 없이 정지해야 한다",
        lambda: blocked(*with_verify(verify_rc=1), reason="verify_rc_not_zero"))
    add("j_rc_bool_true", "rc=1", "verify_rc=True(bool) 는 0 이 아니므로 정지",
        lambda: blocked(*with_verify(verify_rc=True), reason="verify_rc_not_zero"))
    add("j_rc_str_zero", "rc=1", "verify_rc='0'(문자열) 은 엄격 정수 0 이 아님",
        lambda: blocked(*with_verify(verify_rc="0"), reason="verify_rc_not_zero"))
    add("j_rc_float_zero", "rc=1", "verify_rc=0.0(float) 도 거부",
        lambda: blocked(*with_verify(verify_rc=0.0), reason="verify_rc_not_zero"))

    def rc_missing():
        c, v = _jobcard_base()
        v.pop("verify_rc", None)
        return blocked(c, v, reason="verify_rc_not_zero")

    add("j_rc_missing", "rc=1", "verify_rc 가 아예 없으면 정지", rc_missing)
    add("j_sha_mismatch", "SHA 불일치", "input_sha 가 다르면 정지",
        lambda: blocked(*with_verify(input_sha="c" * 64), reason="input_sha_mismatch"))
    add("j_sha_empty", "빈 값", "input_sha 가 빈 문자열이면 정지",
        lambda: blocked(*with_card(input_sha=""), reason="missing_input_sha"))
    add("j_artifact_empty", "빈 값", "artifact_sha 가 빈 목록이면 정지",
        lambda: blocked(*with_verify(artifact_sha=[]), reason="empty_artifact_sha"))
    add("j_reqid_empty", "빈 값", "req_id 가 비면 정지",
        lambda: blocked(*with_card(req_id=""), reason="missing_req_id"))
    add("j_reqid_mismatch", "미지 오류", "카드와 검증 결과의 req_id 가 다르면 정지",
        lambda: blocked(*with_verify(req_id="REQ-OTHER"), reason="req_id_mismatch"))
    add("j_garbage_types", "미지 오류", "카드='garbage' · verify=12345 같은 깨진 타입도 크래시 없이 정지",
        lambda: blocked("garbage", 12345, reason="invalid_card"))

    def rollback_case():
        c, v = _jobcard_base()
        with _env_scope({"JOBCARD_CHAIN_V1": "0"}):
            r = call(c, v)
        caught = (
            isinstance(r, dict)
            and r.get("ok") is False
            and r.get("actions") == []
            and r.get("blocked_reasons") == ["rollback_flag_off"]
        )
        return caught, "ok=%s reasons=%s" % (
            (r or {}).get("ok") if isinstance(r, dict) else "?",
            (r or {}).get("blocked_reasons") if isinstance(r, dict) else "?",
        )

    add("j_rollback_flag_off", "롤백", "JOBCARD_CHAIN_V1=0 이면 rollback_flag_off 로 정지", rollback_case)
    return out


def _make_impact_fixture(td):
    """작은 격리 hermes root(임시) — 실제 정본은 건드리지 않는다."""
    root = Path(td) / "hermes"
    for d in ("scripts/zr_modules", "scripts/tests", "state/work_core_runs"):
        (root / d).mkdir(parents=True, exist_ok=True)
    files = {
        "scripts/a.py": "VALUE = 1\n",
        "scripts/b.py": "import a\n\n\ndef get():\n    return a.VALUE\n",
        "scripts/c.py": "from b import get\n",
        "scripts/unrelated.py": "X = 1\n",
        "scripts/other.py": "Y = 2\n",
        "scripts/rot.py": "ROT = 1\n",
        "scripts/rcfail.py": "R = 1\n",
        "scripts/okfalse.py": "O = 1\n",
        "scripts/boolrc.py": "B = 1\n",
        "scripts/dup.py": "DUP = 'top'\n",
        "scripts/zr_modules/dup.py": "DUP = 'zr'\n",
        "scripts/tests/test_a.py": "import a\n\n\ndef test_x():\n    assert a.VALUE == 1\n",
        "scripts/tests/test_solo.py": 'NAME = "a"\n',
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def sha(rel):
        return hashlib.sha256((root / rel).read_bytes()).hexdigest()

    catalog = {
        rel: {"name": os.path.basename(rel), "role": "satellite"}
        for rel in files
        if not rel.startswith("scripts/tests/")
    }
    (root / "state" / "library_catalog_v1.json").write_text(
        json.dumps({"schema": "qmv.test.catalog.v1", "entries": catalog}, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "state" / "dependency_mesh.json").write_text(
        json.dumps({"files": {}}, ensure_ascii=False), encoding="utf-8"
    )
    runs = root / "state" / "work_core_runs"

    def w(name, obj):
        (runs / name).write_text(
            obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False), encoding="utf-8"
        )

    old_ts = "1970-01-01T00:00:00Z"
    w("run_000001.json", {
        "ticket": "R-OK", "rc": 0, "ts": old_ts,
        "verify": {"ok": True, "target_hashes": {
            str(root / "scripts/unrelated.py"): sha("scripts/unrelated.py"),
            str(root / "scripts/b.py"): sha("scripts/b.py"),
            str(root / "scripts/other.py"): "0" * 64,
            str(root / "scripts/rot.py"): sha("scripts/rot.py"),
            "/nonexistent/elsewhere/dup.py": "f" * 64,
        }},
    })
    w("run_000002.json", {
        "ticket": "R-RC1", "rc": 1, "ts": old_ts,
        "verify": {"ok": True, "target_hashes": {
            str(root / "scripts/rcfail.py"): sha("scripts/rcfail.py"),
        }},
    })
    w("run_000003.json", {
        "ticket": "R-OKF", "rc": 0, "ts": old_ts,
        "verify": {"ok": False, "target_hashes": {
            str(root / "scripts/okfalse.py"): sha("scripts/okfalse.py"),
        }},
    })
    w("run_000004.json", "{not valid json")
    w("run_000005.json", {
        "ticket": "R-ROT", "rc": 0, "ts": old_ts,
        "verify": {"ok": True, "target_hashes": {
            str(root / "scripts/rot.py"): sha("scripts/rot.py"),
        }},
    })
    w("run_000006.json", {
        "ticket": "R-BOOL", "rc": True, "ts": old_ts,
        "verify": {"ok": True, "target_hashes": {
            str(root / "scripts/boolrc.py"): sha("scripts/boolrc.py"),
        }},
    })
    return root


def _suite_impact(mod, td):
    name = "impact_valid_gate.py"
    out = {"verifier": name, "import_ok": True, "controls": [], "cases": [], "error": ""}
    try:
        root = _make_impact_fixture(td)
    except Exception as exc:  # noqa: BLE001
        out["import_ok"] = False
        out["error"] = "fixture: %s: %s" % (type(exc).__name__, exc)
        return out

    def gate(changed, hops=2):
        return mod.run_gate(root, list(changed), hops=hops)

    try:
        base = gate(["scripts/a.py"])
    except Exception as exc:  # noqa: BLE001
        out["import_ok"] = False
        out["error"] = "run_gate baseline: %s: %s" % (type(exc).__name__, exc)
        return out

    b = base if isinstance(base, dict) else {}
    counts = b.get("counts") if isinstance(b.get("counts"), dict) else {}
    inv_pairs = set()
    for x in b.get("invalidated_shas") or []:
        if isinstance(x, dict):
            inv_pairs.add((x.get("file"), x.get("reason")))
    retest_expect = [
        "scripts/a.py", "scripts/b.py", "scripts/c.py",
        "scripts/tests/test_a.py", "scripts/tests/test_solo.py",
    ]
    out["controls"].append(_check(
        "impact_schema_and_rc",
        b.get("schema") == "impact_valid_gate.v1" and isinstance(b.get("retest_needed"), list),
        "schema=%s" % b.get("schema"),
    ))
    out["controls"].append(_check(
        "impact_baseline_retest",
        b.get("retest_needed") == retest_expect,
        _preview(b.get("retest_needed")),
    ))
    out["controls"].append(_check(
        "impact_baseline_skip_valid",
        b.get("skip_valid") == ["scripts/rot.py", "scripts/unrelated.py"],
        _preview(b.get("skip_valid")),
    ))
    out["controls"].append(_check(
        "impact_baseline_invalidated",
        ("scripts/other.py", "sha_mismatch") in inv_pairs
        and ("scripts/b.py", "dependency_changed") in inv_pairs,
        _preview(sorted(inv_pairs)),
    ))

    def add(cid, fault, desc, fn):
        try:
            caught, ev = fn()
        except Exception as exc:  # noqa: BLE001
            caught, ev = False, "EXCEPTION %s: %s" % (type(exc).__name__, exc)
        out["cases"].append(_mut_case(cid, name, fault, desc, caught, ev))

    skip_valid = b.get("skip_valid") if isinstance(b.get("skip_valid"), list) else []
    unv_sample = b.get("skip_unverified_sample") if isinstance(b.get("skip_unverified_sample"), list) else []

    add(
        "i_receipt_rc1_not_adopted", "rc=1",
        "영수증 rc=1 은 채택하지 않고 skip_valid 에 넣지 않는다",
        lambda: (
            "scripts/rcfail.py" not in skip_valid
            and counts.get("runs_adopted") == 2
            and "scripts/rcfail.py" in unv_sample,
            "runs_adopted=%s rcfail_in_sample=%s" % (counts.get("runs_adopted"), "scripts/rcfail.py" in unv_sample),
        ),
    )
    add(
        "i_receipt_ok_false_not_adopted", "rc=1",
        "verify.ok=False 영수증은 채택하지 않는다",
        lambda: (
            "scripts/okfalse.py" not in skip_valid and "scripts/okfalse.py" in unv_sample,
            "okfalse_in_sample=%s" % ("scripts/okfalse.py" in unv_sample),
        ),
    )
    add(
        "i_receipt_rc_bool_not_adopted", "rc=1",
        "rc=True(bool) 영수증은 엄격 정수가 아니라 채택하지 않는다",
        lambda: (
            "scripts/boolrc.py" not in skip_valid and "scripts/boolrc.py" in unv_sample,
            "boolrc_in_sample=%s" % ("scripts/boolrc.py" in unv_sample),
        ),
    )
    add(
        "i_receipt_malformed_json_ignored", "미지 오류",
        "깨진 JSON 영수증은 runs_bad 로만 세고 채택하지 않는다",
        lambda: (
            counts.get("runs_bad") == 1 and counts.get("runs_adopted") == 2,
            "runs_bad=%s runs_adopted=%s" % (counts.get("runs_bad"), counts.get("runs_adopted")),
        ),
    )
    add(
        "i_sha_mismatch_receipt_invalidated", "SHA 불일치",
        "영수증 SHA 가 현재 파일과 다르면 invalidated(sha_mismatch) · skip_valid 제외",
        lambda: (
            ("scripts/other.py", "sha_mismatch") in inv_pairs and "scripts/other.py" not in skip_valid,
            "invalidated=%s" % _preview([p for p in inv_pairs if p[0] == "scripts/other.py"]),
        ),
    )
    add(
        "i_dependency_changed_invalidated", "SHA 불일치",
        "바뀐 파일에 물린 b.py 의 유효 영수증은 dependency_changed 로 만료",
        lambda: (
            ("scripts/b.py", "dependency_changed") in inv_pairs
            and "scripts/b.py" not in skip_valid
            and "scripts/b.py" in (b.get("retest_needed") or []),
            "b_in_retest=%s" % ("scripts/b.py" in (b.get("retest_needed") or [])),
        ),
    )
    add(
        "i_outside_root_blocked", "미지 오류",
        "root 밖 절대경로 변경 입력은 outside_root 로 차단",
        lambda: _blocked_case(gate, ["/etc/hosts"], "outside_root"),
    )
    add(
        "i_ambiguous_basename_blocked", "미지 오류",
        "동명 파일(dup.py 2개)은 이름만으로 결속하지 않고 ambiguous_basename 차단",
        lambda: _blocked_case(gate, ["dup.py"], "ambiguous_basename"),
    )
    add(
        "i_missing_path_not_verified", "미지 오류",
        "없는 파일(ghost)은 exists=False 로만 기록하고 skip_valid 에 넣지 않는다",
        lambda: _missing_case(gate, "scripts/ghost_unknown.py"),
    )

    def sha_after_change():
        (root / "scripts/rot.py").write_text("ROT = 2\n", encoding="utf-8")
        r2 = gate(["scripts/a.py"])
        r2 = r2 if isinstance(r2, dict) else {}
        pairs2 = {
            (x.get("file"), x.get("reason"))
            for x in (r2.get("invalidated_shas") or [])
            if isinstance(x, dict)
        }
        caught = (
            ("scripts/rot.py", "sha_mismatch") in pairs2
            and "scripts/rot.py" not in (r2.get("skip_valid") or [])
            and "scripts/rot.py" in (r2.get("skip_unverified_sample") or [])
        )
        return caught, "pairs=%s" % _preview([p for p in pairs2 if p[0] == "scripts/rot.py"])

    add(
        "i_sha_mismatch_after_file_changed", "SHA 불일치",
        "파일 내용이 바뀐 뒤 옛 SHA 영수증은 sha_mismatch 로 만료",
        sha_after_change,
    )

    def rollback_case():
        buf = io.StringIO()
        with _env_scope({"IMPACT_VALID_GATE_V1": "0"}):
            with contextlib.redirect_stdout(buf):
                rc = mod.main(["--root", str(root), "--changed", "scripts/a.py"])
        text = buf.getvalue().strip()
        try:
            parsed = json.loads(text) if text else {}
        except Exception:  # noqa: BLE001
            parsed = {}
        caught = rc == 0 and isinstance(parsed, dict) and parsed.get("status") == "ROLLBACK_SAFE_STOP"
        return caught, "rc=%s status=%s" % (rc, parsed.get("status") if isinstance(parsed, dict) else text[:80])

    add(
        "i_rollback_flag_off", "롤백",
        "IMPACT_VALID_GATE_V1=0 이면 ROLLBACK_SAFE_STOP rc 0",
        rollback_case,
    )
    return out


def _blocked_case(gate, changed, reason):
    r = gate(changed)
    r = r if isinstance(r, dict) else {}
    blocked = r.get("blocked_changed") or []
    reasons = [x.get("reason") for x in blocked if isinstance(x, dict)]
    caught = reason in reasons and (r.get("changed") or []) == []
    return caught, "blocked=%s changed=%s" % (_preview(reasons), _preview(r.get("changed")))


def _missing_case(gate, ghost):
    r = gate([ghost])
    r = r if isinstance(r, dict) else {}
    details = r.get("changed_detail") or []
    exists_flag = None
    for d in details:
        if isinstance(d, dict) and d.get("file") == ghost:
            exists_flag = d.get("exists")
            break
    caught = (
        ghost in (r.get("changed") or [])
        and exists_flag is False
        and ghost not in (r.get("skip_valid") or [])
    )
    return caught, "changed=%s exists=%s" % (_preview(r.get("changed")), exists_flag)


def run_mutation_suite(mods, td):
    empty_state = td / "qmv_empty_state"
    empty_state.mkdir(parents=True, exist_ok=True)
    imp_td = td / "qmv_impact_mut"
    imp_td.mkdir(parents=True, exist_ok=True)
    suites = [
        _suite_diag(mods["diag"], str(empty_state)),
        _suite_jobcard(mods["jobcard"], td),
        _suite_impact(mods["impact"], imp_td),
    ]
    per = {}
    by_fault = {}
    all_cases = []
    total = 0
    caught_total = 0
    for s in suites:
        cases = s.get("cases") or []
        c = sum(1 for x in cases if x.get("caught"))
        n = len(cases)
        controls = s.get("controls") or []
        ctrl_ok = bool(controls) and all(x.get("passed") for x in controls)
        per[s["verifier"]] = {
            "verifier": s["verifier"],
            "import_ok": bool(s.get("import_ok", True)),
            "error": s.get("error", ""),
            "cases": n,
            "caught": c,
            "missed": n - c,
            "catch_rate": round(c / n, 4) if n else 0.0,
            "controls": controls,
            "controls_passed": ctrl_ok,
            "ok": bool(n > 0 and c == n and ctrl_ok and s.get("import_ok", True)),
        }
        total += n
        caught_total += c
        for x in cases:
            all_cases.append(x)
            f = x.get("fault") or "기타"
            bf = by_fault.setdefault(f, {"cases": 0, "caught": 0})
            bf["cases"] += 1
            bf["caught"] += 1 if x.get("caught") else 0
    for _f, bf in by_fault.items():
        bf["missed"] = bf["cases"] - bf["caught"]
        bf["catch_rate"] = round(bf["caught"] / bf["cases"], 4) if bf["cases"] else 0.0
    return {
        "total_cases": total,
        "caught": caught_total,
        "missed": total - caught_total,
        "catch_rate": round(caught_total / total, 4) if total else 0.0,
        "by_fault": by_fault,
        "verifiers": per,
        "cases": all_cases,
    }


# --------------------------------------------------------------------------- 42) 경계값 자동 공격

def _run_cell(rows, atype, verifier, desc, fn):
    t0 = time.perf_counter()
    crashed = False
    try:
        defended, ev = fn()
        ev = str(ev)
    except Exception as exc:  # noqa: BLE001
        crashed = True
        defended = False
        ev = "EXCEPTION %s: %s" % (type(exc).__name__, exc)
    rows.append({
        "type": atype,
        "verifier": verifier,
        "input": desc,
        "defended": bool(defended) and not crashed,
        "crashed": crashed,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
        "evidence": _preview(ev, 240),
    })


def _boundary_diag(mods, rows, empty_state):
    name = "zero_token_diag_matcher.py"
    dm = mods["diag"].DiagMatcher(state_dir=str(empty_state))

    _run_cell(rows, "empty_string", name, 'text=""', lambda: (
        isinstance(dm.diagnose(""), dict) and dm.diagnose("").get("matched") is False,
        str(dm.diagnose("").get("cause")),
    ))
    _run_cell(rows, "none_value", name, "text=None", lambda: (
        isinstance(dm.diagnose(None), dict) and dm.diagnose(None).get("matched") is False,
        str(dm.diagnose(None).get("cause")),
    ))

    def huge():
        t = "x" * 100000
        r = dm.diagnose(t)
        return (isinstance(r, dict) and isinstance(r.get("matched"), bool)
                and isinstance(r.get("cause"), str) and len(r.get("cause")) > 0), "cause=%s" % (r or {}).get("cause")

    _run_cell(rows, "huge_100k", name, "text='x'*100000", huge)

    def dup():
        t = "database is locked\n" * 2500
        r = dm.diagnose(t)
        return isinstance(r, dict) and r.get("matched") is True and r.get("cause") == "sqlite_locked", \
            "len=%d cause=%s" % (len(t), (r or {}).get("cause"))

    _run_cell(rows, "duplicates", name, "같은 오류 줄 2500회 반복(52,500자)", dup)

    def expired():
        t = "1970-01-01T00:00:00Z [expired] stale token: heartbeat"
        r1 = dm.diagnose(t)
        r2 = dm.diagnose(t)
        return isinstance(r1, dict) and r1 == r2 and isinstance(r1.get("matched"), bool), \
            "matched=%s cause=%s" % ((r1 or {}).get("matched"), (r1 or {}).get("cause"))

    _run_cell(rows, "expired_timestamp", name, "만료 타임스탬프가 박힌 옛 로그 줄", expired)

    def rev():
        t = "OperationalError: database is locked"[::-1]
        r = dm.diagnose(t)
        return isinstance(r, dict) and r.get("matched") is False and r.get("cause") == "UNKNOWN", \
            "matched=%s cause=%s" % ((r or {}).get("matched"), (r or {}).get("cause"))

    _run_cell(rows, "reversed_order", name, "알려진 오류 문장을 글자 역순으로", rev)


def _boundary_jobcard(mods, rows):
    name = "jobcard_chain_hook.py"
    mod = mods["jobcard"]
    order = list(getattr(mod, "ACTION_ORDER", ACTION_ORDER))

    def types_of(r):
        return [a.get("type") for a in (r or {}).get("actions", [])] if isinstance(r, dict) else None

    _run_cell(rows, "empty_string", name, 'card="" · verify=""', lambda: (
        isinstance(mod.build_chain_plan("", ""), dict)
        and mod.build_chain_plan("", "").get("ok") is False
        and mod.build_chain_plan("", "").get("actions") == [],
        "reasons=%s" % _preview(mod.build_chain_plan("", "").get("blocked_reasons")),
    ))
    _run_cell(rows, "none_value", name, "card=None · verify=None", lambda: (
        isinstance(mod.build_chain_plan(None, None), dict)
        and mod.build_chain_plan(None, None).get("ok") is False,
        "reasons=%s" % _preview(mod.build_chain_plan(None, None).get("blocked_reasons")),
    ))

    def huge():
        c, v = _jobcard_base()
        big = "R" * 100000
        c["req_id"] = big
        v["req_id"] = big
        r = mod.build_chain_plan(c, v)
        s = json.dumps(r, ensure_ascii=False)
        ok_struct = (isinstance(r, dict) and types_of(r) in ([], order))
        return ok_struct and len(s) > 0, "ok=%s types=%s json_len=%d" % ((r or {}).get("ok"), _preview(types_of(r), 60), len(s))

    _run_cell(rows, "huge_100k", name, "req_id='R'*100000", huge)

    def dup():
        c, v = _jobcard_base()
        c["downstream_tickets"] = ["T-1", "T-1", "T-2"] * 100
        r = mod.build_chain_plan(c, v)
        acts = (r or {}).get("actions") or []
        promote = next((a for a in acts if isinstance(a, dict) and a.get("type") == "promote_tickets"), {})
        return (isinstance(r, dict) and r.get("ok") is True
                and promote.get("target_tickets") == ["T-1", "T-2"] and promote.get("count") == 2), \
            "targets=%s count=%s" % (_preview(promote.get("target_tickets")), promote.get("count"))

    _run_cell(rows, "duplicates", name, "downstream_tickets 에 중복 300개", dup)

    def expired():
        c, v = _jobcard_base()
        c["issued_at"] = "1970-01-01T00:00:00Z"
        c["expires_at"] = "1970-01-01T00:00:00Z"
        v["completed_at"] = "1970-01-01T00:00:00Z"
        r1 = mod.build_chain_plan(copy.deepcopy(c), copy.deepcopy(v))
        r2 = mod.build_chain_plan(copy.deepcopy(c), copy.deepcopy(v))
        return (isinstance(r1, dict) and r1 == r2 and isinstance(r1.get("ok"), bool)), \
            "ok=%s deterministic=%s" % ((r1 or {}).get("ok"), r1 == r2)

    _run_cell(rows, "expired_timestamp", name, "issued/expires/completed = 1970-01-01T00:00:00Z", expired)

    def rev():
        c, v = _jobcard_base()
        c["downstream_tickets"] = ["T-3", "T-2", "T-1"]
        c = dict(reversed(list(c.items())))
        v = dict(reversed(list(v.items())))
        r = mod.build_chain_plan(c, v)
        acts = (r or {}).get("actions") or []
        promote = next((a for a in acts if isinstance(a, dict) and a.get("type") == "promote_tickets"), {})
        ok = (isinstance(r, dict) and types_of(r) == order
              and set(promote.get("target_tickets") or []) == {"T-1", "T-2", "T-3"})
        return ok, "types=%s targets=%s" % (_preview(types_of(r), 80), _preview(promote.get("target_tickets")))

    _run_cell(rows, "reversed_order", name, "후행 티켓 역순 + dict 키 역순", rev)


def _boundary_impact(mods, rows, td):
    name = "impact_valid_gate.py"
    mod = mods["impact"]
    root = _make_impact_fixture(td)
    base = mod.run_gate(root, ["scripts/a.py"], hops=2)
    base = base if isinstance(base, dict) else {}
    base_retest = base.get("retest_needed")

    _run_cell(rows, "empty_string", name, 'changed=[""]', lambda: (
        _gate_impact_empty(mod, root),
        "changed=%s" % _preview(mod.run_gate(root, [""], hops=2).get("changed")),
    ))
    _run_cell(rows, "none_value", name, "changed=[None]", lambda: (
        _gate_impact_none(mod, root),
        "changed=%s" % _preview(mod.run_gate(root, [None], hops=2).get("changed")),
    ))
    _run_cell(rows, "huge_100k", name, "changed=['a'*100000]", lambda: (
        _gate_impact_huge(mod, root),
        "no crash",
    ))

    def dup():
        r = mod.run_gate(root, ["scripts/a.py"] * 100 + ["scripts/a.py,scripts/a.py"], hops=2)
        return (isinstance(r, dict) and r.get("changed") == ["scripts/a.py"]
                and r.get("retest_needed") == base_retest), \
            "changed=%s retest_eq=%s" % (_preview((r or {}).get("changed")), (r or {}).get("retest_needed") == base_retest)

    _run_cell(rows, "duplicates", name, 'changed=["scripts/a.py"]*100 + 중복 쉼표', dup)

    def expired():
        r = mod.run_gate(root, ["scripts/a.py"], hops=2)
        # 모든 영수증에 ts=1970-01-01 이 박혀 있어도 판정이 시간에 흔들리지 않아야 한다
        return isinstance(r, dict) and r.get("retest_needed") == base_retest and r.get("skip_valid") == base.get("skip_valid"), \
            "retest_eq=%s skip_valid_eq=%s" % (r.get("retest_needed") == base_retest, r.get("skip_valid") == base.get("skip_valid"))

    _run_cell(rows, "expired_timestamp", name, "모든 영수증 ts=1970-01-01T00:00:00Z", expired)

    def rev():
        ra = mod.run_gate(root, ["scripts/a.py", "scripts/c.py"], hops=2)
        rb = mod.run_gate(root, ["scripts/c.py", "scripts/a.py"], hops=2)
        return (isinstance(ra, dict) and isinstance(rb, dict)
                and ra.get("retest_needed") == rb.get("retest_needed")
                and ra.get("changed") == rb.get("changed")), \
            "eq=%s changed=%s" % (ra.get("retest_needed") == rb.get("retest_needed"), _preview(rb.get("changed")))

    _run_cell(rows, "reversed_order", name, "changed=['scripts/c.py','scripts/a.py'] 역순", rev)


def _gate_impact_empty(mod, root):
    r = mod.run_gate(root, [""], hops=2)
    return isinstance(r, dict) and r.get("changed") == [] and isinstance(r.get("retest_needed"), list), "changed=%s" % _preview((r or {}).get("changed"))


def _gate_impact_none(mod, root):
    r = mod.run_gate(root, [None], hops=2)
    sk = (r or {}).get("skip_valid") if isinstance(r, dict) else None
    return isinstance(r, dict) and isinstance(r.get("changed"), list) and "None" not in (sk or []), "changed=%s" % _preview((r or {}).get("changed"))


def _gate_impact_huge(mod, root):
    huge = "a" * 100000
    r = mod.run_gate(root, [huge], hops=2)
    if not isinstance(r, dict):
        return False, "not dict"
    blocked = r.get("blocked_changed") or []
    changed = r.get("changed") or []
    ok = (
        isinstance(changed, list)
        and isinstance(r.get("retest_needed"), list)
        and huge not in (r.get("skip_valid") or [])
        and (len(blocked) == 1 or len(changed) == 1)
    )
    return ok, "blocked=%d changed=%d" % (len(blocked), len(changed))


def run_boundary_suite(mods, td):
    rows = []
    btd = td / "qmv_boundary"
    empty_state = btd / "empty_state"
    empty_state.mkdir(parents=True, exist_ok=True)
    imp_td = btd / "impact"
    imp_td.mkdir(parents=True, exist_ok=True)
    harness_errors = []
    for label, fn in (
        ("diag", lambda: _boundary_diag(mods, rows, empty_state)),
        ("jobcard", lambda: _boundary_jobcard(mods, rows)),
        ("impact", lambda: _boundary_impact(mods, rows, imp_td)),
    ):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            harness_errors.append("%s: %s: %s" % (label, type(exc).__name__, exc))

    by_type = {t: {"attacks": 0, "defended": 0, "crashes": 0} for t in BOUNDARY_TYPES}
    by_verifier = {}
    crashes = 0
    defended = 0
    for r in rows:
        t = r["type"]
        t_rec = by_type.setdefault(t, {"attacks": 0, "defended": 0, "crashes": 0})
        t_rec["attacks"] += 1
        t_rec["defended"] += 1 if r["defended"] else 0
        t_rec["crashes"] += 1 if r["crashed"] else 0
        v_rec = by_verifier.setdefault(r["verifier"], {"attacks": 0, "defended": 0, "crashes": 0})
        v_rec["attacks"] += 1
        v_rec["defended"] += 1 if r["defended"] else 0
        v_rec["crashes"] += 1 if r["crashed"] else 0
        if r["crashed"]:
            crashes += 1
        if r["defended"]:
            defended += 1
    attacks = len(rows)
    return {
        "attacks": attacks,
        "types_covered": sorted(by_type),
        "defended": defended,
        "vulnerable": attacks - defended,
        "defense_rate": round(defended / attacks, 4) if attacks else 0.0,
        "crashes": crashes,
        "by_type": by_type,
        "by_verifier": by_verifier,
        "harness_errors": harness_errors,
        "harness_crashes": len(harness_errors),
        "vulnerable_rows": [r for r in rows if not r["defended"]],
        "rows": rows,
    }


# --------------------------------------------------------------------------- 44) 구/신 안전 비교 도우미

def shadow_compare(old_fn, new_fn, cases, *, repeat=3, max_detail=20):
    """같은 입력으로 old_fn 과 new_fn 을 비교한다 — 운영 쓰기 0.

    각 case 는 단일 위치 인자로 함수에 넘긴다(함수에 넣기 전 deepcopy → 입력 불변).
    돌려주는 JSON: 출력 차이 · 예외 차이 · 속도 차이.
    """
    if not callable(old_fn) or not callable(new_fn):
        raise TypeError("old_fn and new_fn must be callable")
    if not isinstance(cases, (list, tuple)):
        raise TypeError("cases must be a list or tuple")
    repeat = max(1, int(repeat))
    t_wall = time.perf_counter()
    diffs = []
    same_output = 0
    old_exceptions = 0
    new_exceptions = 0
    exception_diff = 0
    old_total = 0.0
    new_total = 0.0
    n_cases = len(cases)

    for idx, case in enumerate(cases):
        o_out = n_out = None
        o_err = n_err = None
        for r in range(repeat):
            inp_o = copy.deepcopy(case)
            t0 = time.perf_counter()
            try:
                out_o = old_fn(inp_o)
                err_o = None
            except Exception as exc:  # noqa: BLE001
                out_o = None
                err_o = {"type": type(exc).__name__, "msg": str(exc)[:200]}
            old_total += time.perf_counter() - t0

            inp_n = copy.deepcopy(case)
            t0 = time.perf_counter()
            try:
                out_n = new_fn(inp_n)
                err_n = None
            except Exception as exc:  # noqa: BLE001
                out_n = None
                err_n = {"type": type(exc).__name__, "msg": str(exc)[:200]}
            new_total += time.perf_counter() - t0

            if r == 0:
                o_out, n_out, o_err, n_err = out_o, out_n, err_o, err_n

        if o_err is not None:
            old_exceptions += 1
        if n_err is not None:
            new_exceptions += 1
        err_differs = (o_err is None) != (n_err is None) or (
            o_err is not None and n_err is not None and o_err.get("type") != n_err.get("type")
        )
        if err_differs:
            exception_diff += 1
        same = (not err_differs) and (_canon(o_out) == _canon(n_out))
        if same:
            same_output += 1
        elif len(diffs) < max_detail:
            diffs.append({
                "case_index": idx,
                "input_preview": _preview(case, 200),
                "old_output_preview": _preview(_canon(o_out), 240),
                "new_output_preview": _preview(_canon(n_out), 240),
                "old_error": o_err,
                "new_error": n_err,
                "exception_differs": err_differs,
            })

    calls_per_fn = n_cases * repeat
    old_avg_ms = round((old_total / calls_per_fn) * 1000, 4) if calls_per_fn else 0.0
    new_avg_ms = round((new_total / calls_per_fn) * 1000, 4) if calls_per_fn else 0.0
    ratio = round(new_avg_ms / old_avg_ms, 4) if old_avg_ms > 0 else None
    return {
        "schema": "shadow_compare.v1",
        "cases": n_cases,
        "repeat": repeat,
        "same_output": same_output,
        "diff_count": n_cases - same_output,
        "same_rate": round(same_output / n_cases, 4) if n_cases else 1.0,
        "exception_diff": exception_diff,
        "old_exceptions": old_exceptions,
        "new_exceptions": new_exceptions,
        "timing": {
            "old_avg_ms": old_avg_ms,
            "new_avg_ms": new_avg_ms,
            "delta_ms": round(new_avg_ms - old_avg_ms, 4),
            "new_over_old": ratio,
            "new_faster": bool(new_avg_ms < old_avg_ms),
            "wall_ms": round((time.perf_counter() - t_wall) * 1000, 3),
        },
        "diffs": diffs,
        "operations_write": 0,
        "llm_calls": 0,
        "network_calls": 0,
        "safe": True,
    }


def _shadow_demo(mods, td):
    empty_state = td / "qmv_shadow_state"
    empty_state.mkdir(parents=True, exist_ok=True)
    pairs = []

    # 1) zero_token_diag_matcher: 독립 인스턴스 2개 결정성 비교
    try:
        d1 = mods["diag"].DiagMatcher(state_dir=str(empty_state))
        d2 = mods["diag"].DiagMatcher(state_dir=str(empty_state))
        cases = ["", None, "OperationalError: database is locked", "ZZZ_QX_UNKNOWN_9981",
                 "worker exit rc=1", "x" * 1000]
        rep = shadow_compare(d1.diagnose, d2.diagnose, cases, repeat=3)
        rep["pair"] = "zero_token_diag_matcher: DiagMatcher A vs B (결정성)"
        pairs.append(rep)
    except Exception as exc:  # noqa: BLE001
        pairs.append({"pair": "zero_token_diag_matcher", "error": "%s: %s" % (type(exc).__name__, exc), "diff_count": -1})

    # 2) jobcard_chain_hook: 같은 함수 두 번(독립 호출) 결정성 비교
    try:
        jm = mods["jobcard"]
        card, verify = _jobcard_base()
        bad_v = copy.deepcopy(verify)
        bad_v["verify_rc"] = 1
        bad_c = copy.deepcopy(card)
        bad_c["input_sha"] = "c" * 64
        cases = [
            [copy.deepcopy(card), copy.deepcopy(verify)],
            [copy.deepcopy(card), bad_v],
            [bad_c, copy.deepcopy(verify)],
            ["", ""],
            [None, None],
        ]
        rep = shadow_compare(
            lambda x: jm.build_chain_plan(x[0], x[1]),
            lambda x: jm.build_chain_plan(copy.deepcopy(x[0]), copy.deepcopy(x[1])),
            cases,
            repeat=3,
        )
        rep["pair"] = "jobcard_chain_hook: build_chain_plan 결정성(정상·rc=1·SHA불일치·빈값·None)"
        pairs.append(rep)
    except Exception as exc:  # noqa: BLE001
        pairs.append({"pair": "jobcard_chain_hook", "error": "%s: %s" % (type(exc).__name__, exc), "diff_count": -1})

    # 3) impact_valid_gate: 임시 root 에서 결정성 비교
    try:
        im = mods["impact"]
        root = _make_impact_fixture(td / "qmv_shadow_impact")
        cases = [["scripts/a.py"], ["scripts/c.py", "scripts/a.py"], ["/etc/hosts"], ["dup.py"], ["scripts/a.py"] * 3]
        def _strip_gen(res):
            if isinstance(res, dict):
                d = dict(res)
                d.pop("generated_at", None)  # 호출 시각 키는 매 호출 달라짐 — 비교에서 제외
                return d
            return res

        rep = shadow_compare(
            lambda ch: _strip_gen(im.run_gate(root, list(ch), hops=2)),
            lambda ch: _strip_gen(im.run_gate(root, list(ch), hops=2)),
            cases,
            repeat=2,
        )
        # run_gate 는 generated_at 시각 키가 매 호출 달라지므로 그 키만 빼고 비교
        rep["pair"] = "impact_valid_gate: run_gate 결정성(단, generated_at 시각 키는 비교에서 제외)"
        pairs.append(rep)
    except Exception as exc:  # noqa: BLE001
        pairs.append({"pair": "impact_valid_gate", "error": "%s: %s" % (type(exc).__name__, exc), "diff_count": -1})

    return {
        "helper": "shadow_compare(old_fn, new_fn, cases)",
        "pairs": pairs,
        "all_same": all(p.get("diff_count") == 0 for p in pairs),
        "operations_write": 0,
        "note": "비교는 임시 폴더/메모리에서만 수행 · 운영 state·정본 쓰기 0",
    }


# --------------------------------------------------------------------------- verify

def run_verify(scripts_dir, *, include_shadow=True):
    if not enabled():
        return rollback_result()
    t_start = time.perf_counter()
    sdir = Path(os.path.expanduser(str(scripts_dir)))
    missing = [f for f in VERIFIER_FILES if not (sdir / f).is_file()]
    if missing:
        return {
            "schema": SCHEMA,
            "version": VERSION,
            "status": "ERROR",
            "ok": False,
            "enabled": True,
            "flag": "%s=0" % ENV_FLAG,
            "scripts_dir": str(sdir),
            "error": "missing verifier files: %s" % ", ".join(missing),
            "readonly": True,
            "operations_write": 0,
        }

    hashes = {f: _sha256_file(sdir / f) for f in VERIFIER_FILES}
    mods = {
        "diag": load_module(sdir / "zero_token_diag_matcher.py"),
        "jobcard": load_module(sdir / "jobcard_chain_hook.py"),
        "impact": load_module(sdir / "impact_valid_gate.py"),
    }
    with tempfile.TemporaryDirectory(prefix="qmv_") as td_s:
        td = Path(td_s)
        mutation = run_mutation_suite(mods, td)
        boundary = run_boundary_suite(mods, td)
        shadow = _shadow_demo(mods, td) if include_shadow else {"skipped": True, "all_same": True, "pairs": [], "operations_write": 0}

    mut_ok = mutation["catch_rate"] >= 1.0 and all(v["ok"] for v in mutation["verifiers"].values())
    bnd_ok = boundary["attacks"] > 0 and boundary["crashes"] == 0 and boundary["defense_rate"] >= 1.0
    shd_ok = bool(shadow.get("all_same", False))
    ok = bool(mut_ok and bnd_ok and shd_ok)
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "status": "OK",
        "ok": ok,
        "enabled": True,
        "flag": "%s=0" % ENV_FLAG,
        "generated_at": _now_iso(),
        "scripts_dir": str(sdir),
        "verifier_sha256": hashes,
        "mutation": mutation,
        "boundary": boundary,
        "shadow": shadow,
        "verdict": {
            "mutation_ok": bool(mut_ok),
            "boundary_ok": bool(bnd_ok),
            "shadow_ok": bool(shd_ok),
            "ok": ok,
        },
        "readonly": True,
        "operations_write": 0,
        "llm_calls": 0,
        "network_calls": 0,
        "runtime_ms": round((time.perf_counter() - t_start) * 1000, 3),
    }


# --------------------------------------------------------------------------- selftest

_DUMMY_DIAG = '''# -*- coding: utf-8 -*-
class DiagMatcher(object):
    def __init__(self, state_dir=None):
        self.state_dir = state_dir
    def diagnose(self, text):
        return {"matched": True, "cause": "ALWAYS_OK", "fix_hint": "무조건 정상", "rollback_env": "", "source": "dummy", "confidence": 1.0}
def diagnose(text, state_dir=None):
    return DiagMatcher(state_dir=state_dir).diagnose(text)
'''

_DUMMY_JOBCARD = '''# -*- coding: utf-8 -*-
ACTION_ORDER = ["state_update", "lesson_line", "promote_tickets", "notify"]
def build_chain_plan(card, verify_result, *, now=""):
    return {"ok": True, "actions": [{"step": i + 1, "type": t} for i, t in enumerate(ACTION_ORDER)], "blocked_reasons": [], "enabled": True}
'''

_DUMMY_IMPACT = '''# -*- coding: utf-8 -*-
SCHEMA = "impact_valid_gate.v1"
VERSION = "0.0.0-dummy"
def run_gate(root, changed_raw, hops=2):
    return {"schema": "impact_valid_gate.v1", "changed": [], "retest_needed": [], "skip_valid": [],
            "skip_unverified": [], "invalidated_shas": [], "blocked_changed": [], "changed_detail": [],
            "counts": {"universe_catalog": 0, "runs_total": 0, "runs_adopted": 0, "runs_bad": 0,
                       "retest_total": 0, "skip_valid": 0, "skip_unverified": 0, "changed": 0,
                       "same_name_blocked": 0, "invalidated_shas": 0}}
def main(argv=None):
    print('{"status":"OK"}')
    return 0
'''


def _dir_snapshot(sdir):
    snap = {}
    try:
        for p in sorted(Path(sdir).rglob("*")):
            try:
                st = p.stat()
                snap[str(p)] = (p.is_dir(), st.st_size, st.st_mtime_ns, _sha256_file(p) if p.is_file() else "")
            except OSError:
                continue
    except OSError:
        pass
    return snap


def _verifier_snapshot(sdir):
    """읽기 전용 검사 범위 — 대상 검사기 3종(+map5) 파일과 그 .pyc 만.

    scripts 폴더 전체를 스냅샷하면 다른 슬롯이 동시에 쓰는 파일(zero_script_hits.jsonl 등)에
    흔들리므로, 메타 검증기가 건드릴 수 있는 대상만 해시·mtime 으로 대조한다.
    """
    snap = {}
    sd = Path(sdir)
    stems = [Path(f).stem for f in VERIFIER_FILES] + ["map5_real_gap_scanner"]
    for f in VERIFIER_FILES:
        p = sd / f
        try:
            st = p.stat()
            snap[str(p)] = (st.st_size, st.st_mtime_ns, _sha256_file(p))
        except OSError:
            snap[str(p)] = ("missing", "missing", "")
    pc = sd / "__pycache__"
    if pc.is_dir():
        try:
            for p in sorted(pc.glob("*.pyc")):
                if any(p.name.startswith(s + ".") for s in stems):
                    st = p.stat()
                    snap[str(p)] = (st.st_size, st.st_mtime_ns, _sha256_file(p))
        except OSError:
            pass
    return snap


def run_selftest(scripts_dir=None):
    checks = []

    def check(name, cond, detail=""):
        checks.append({"id": name, "passed": bool(cond), "detail": _preview(detail, 240)})

    sdir = Path(os.path.expanduser(str(scripts_dir or os.environ.get(SCRIPTS_DIR_ENV) or DEFAULT_SCRIPTS_DIR)))
    script_path = Path(__file__).resolve()

    # S1 롤백 — 환경변수 0 이면 아무것도 읽지 않고 ROLLBACK_SAFE_STOP
    with _env_scope({ENV_FLAG: "0"}):
        try:
            rb = run_verify("/nonexistent/qmv_scripts_dir")
            check("rollback_returns_safe_stop_without_reading",
                  rb.get("status") == "ROLLBACK_SAFE_STOP" and rb.get("ok") is True and rb.get("enabled") is False
                  and rb.get("operations_write") == 0,
                  json.dumps(rb, ensure_ascii=False)[:200])
        except Exception as exc:  # noqa: BLE001
            check("rollback_returns_safe_stop_without_reading", False, "%s: %s" % (type(exc).__name__, exc))

    env = dict(os.environ)
    env[ENV_FLAG] = "0"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        p = subprocess.run(
            [sys.executable, str(script_path), "verify", "--scripts-dir", "/nonexistent/qmv_scripts_dir"],
            capture_output=True, text=True, env=env, timeout=60,
        )
        check("rollback_cli_rc0_safe_stop",
              p.returncode == 0 and "ROLLBACK_SAFE_STOP" in p.stdout and "Traceback" not in p.stderr,
              "rc=%s out=%s err=%s" % (p.returncode, p.stdout[:120], p.stderr[:120]))
    except Exception as exc:  # noqa: BLE001
        check("rollback_cli_rc0_safe_stop", False, "%s: %s" % (type(exc).__name__, exc))

    # S2 대상 scripts 폴더 필수 파일 존재
    missing = [f for f in VERIFIER_FILES if not (sdir / f).is_file()]
    check("real_verifiers_present", not missing, "missing=%s dir=%s" % (missing, sdir))
    if missing:
        return _selftest_finish(checks)

    with tempfile.TemporaryDirectory(prefix="qmv_selftest_") as td_s:
        td = Path(td_s)

        # S3 진짜 검사기 3종 — 돌연변이 탐지율 100% · 대조군 통과
        before = _verifier_snapshot(sdir)
        real = run_verify(sdir)
        after = _verifier_snapshot(sdir)
        check("readonly_scripts_dir_unchanged", before == after,
              "changed=%s" % _preview([k for k in set(before) | set(after) if before.get(k) != after.get(k)]))
        mut = real.get("mutation", {})
        check("real_mutation_total_cases_ge_20", mut.get("total_cases", 0) >= 20, "total=%s" % mut.get("total_cases"))
        check("real_mutation_catch_rate_1", mut.get("catch_rate") == 1.0,
              "caught=%s/%s missed=%s" % (mut.get("caught"), mut.get("total_cases"), mut.get("missed")))
        for f, v in (mut.get("verifiers") or {}).items():
            check("real_mutation_verifier_%s" % SHORT.get(f, f),
                  v.get("ok") is True and v.get("catch_rate") == 1.0 and v.get("controls_passed") is True,
                  "caught=%s/%s controls=%s err=%s" % (v.get("caught"), v.get("cases"), v.get("controls_passed"), v.get("error")))
            for c in v.get("controls") or []:
                check("real_control_%s_%s" % (SHORT.get(f, f), c.get("id")), c.get("passed") is True, c.get("detail"))
        # 4개 필수 돌연변이 유형이 실제로 들어있는지
        for fault in ("rc=1", "SHA 불일치", "빈 값", "미지 오류", "롤백"):
            bf = (mut.get("by_fault") or {}).get(fault) or {}
            check("fault_covered_%s" % fault, bf.get("cases", 0) > 0 and bf.get("catch_rate") == 1.0,
                  "cases=%s caught=%s" % (bf.get("cases"), bf.get("caught")))

        # S4 경계값 자동 공격 — 6종 × 3 = 18칸, 메타 검사기 자체 크래시 0
        bnd = real.get("boundary", {})
        check("boundary_18_attacks_6_types", bnd.get("attacks") == 18 and len(bnd.get("types_covered") or []) == 6,
              "attacks=%s types=%s" % (bnd.get("attacks"), bnd.get("types_covered")))
        check("boundary_harness_crash_0", bnd.get("harness_crashes") == 0, "harness_errors=%s" % bnd.get("harness_errors"))
        check("boundary_target_crash_0", bnd.get("crashes") == 0,
              "crashes=%s vulnerable=%s" % (bnd.get("crashes"), _preview([(r["verifier"], r["type"]) for r in bnd.get("vulnerable_rows") or []])))
        check("boundary_defense_rate_1", bnd.get("defense_rate") == 1.0,
              "defended=%s/%s rate=%s" % (bnd.get("defended"), bnd.get("attacks"), bnd.get("defense_rate")))

        # S5 일부러 고장 낸 dummy 검사기 3종 — 메타 검사기가 '고장'으로 잡아야 한다
        dummy_dir = td / "dummy_scripts"
        dummy_dir.mkdir(parents=True, exist_ok=True)
        (dummy_dir / "zero_token_diag_matcher.py").write_text(_DUMMY_DIAG, encoding="utf-8")
        (dummy_dir / "jobcard_chain_hook.py").write_text(_DUMMY_JOBCARD, encoding="utf-8")
        (dummy_dir / "impact_valid_gate.py").write_text(_DUMMY_IMPACT, encoding="utf-8")
        dmods = {
            "diag": load_module(dummy_dir / "zero_token_diag_matcher.py", alias="dummy"),
            "jobcard": load_module(dummy_dir / "jobcard_chain_hook.py", alias="dummy"),
            "impact": load_module(dummy_dir / "impact_valid_gate.py", alias="dummy"),
        }
        dmut = run_mutation_suite(dmods, td / "dummy_suite_td")
        check("dummy_broken_verifiers_detected_catch_rate_0",
              dmut.get("total_cases", 0) > 0 and dmut.get("catch_rate", 1.0) <= 0.1,
              "caught=%s/%s rate=%s" % (dmut.get("caught"), dmut.get("total_cases"), dmut.get("catch_rate")))
        for f, v in (dmut.get("verifiers") or {}).items():
            check("dummy_%s_flagged_not_ok" % SHORT.get(f, f), v.get("ok") is False,
                  "caught=%s/%s ok=%s" % (v.get("caught"), v.get("cases"), v.get("ok")))
        check("dummy_meta_verifier_survives_broken_targets", not dmut.get("error"), str(dmut.get("error"))[:120])

        # S6 shadow_compare — 출력 차이·예외 차이 감지 · 입력 불변 · 운영 쓰기 0
        def old_sq(x):
            if isinstance(x, list):
                x.append(999)  # 입력 변조 시도(원본이 새면 아래 deepcopy 검사에서 잡힘)
                return x * 2
            return x * 2

        def new_sq(x):
            if isinstance(x, list):
                x.append(999)
                return x * 2
            if x == 3:
                return 30
            return x * 2

        sq_cases = [1, 2, 3, [1]]
        sc = shadow_compare(old_sq, new_sq, sq_cases, repeat=2)
        check("shadow_detects_output_diff",
              sc.get("cases") == 4 and sc.get("diff_count") == 1 and sc.get("same_output") == 3
              and sc.get("diffs") and sc["diffs"][0].get("case_index") == 2,
              "diff_count=%s same=%s" % (sc.get("diff_count"), sc.get("same_output")))
        check("shadow_reports_timing_and_zero_write",
              isinstance(sc.get("timing"), dict) and "old_avg_ms" in sc["timing"] and "new_avg_ms" in sc["timing"]
              and sc.get("operations_write") == 0 and sc.get("safe") is True,
              json.dumps(sc.get("timing"), ensure_ascii=False)[:160])
        check("shadow_input_case_deepcopy_isolated", sq_cases == [1, 2, 3, [1]], str(sq_cases))

        def old_ok(x):
            return x

        def new_boom(x):
            raise ValueError("boom-%s" % x)

        sc2 = shadow_compare(old_ok, new_boom, [1, 2], repeat=1)
        check("shadow_detects_exception_diff",
              sc2.get("new_exceptions") == 2 and sc2.get("old_exceptions") == 0
              and sc2.get("exception_diff") == 2 and sc2.get("diff_count") == 2,
              "old_exc=%s new_exc=%s exc_diff=%s" % (sc2.get("old_exceptions"), sc2.get("new_exceptions"), sc2.get("exception_diff")))

        sc3 = shadow_compare(old_ok, old_ok, ["a", "b"], repeat=1)
        check("shadow_identical_pair_zero_diff", sc3.get("diff_count") == 0 and sc3.get("same_rate") == 1.0,
              "diff=%s" % sc3.get("diff_count"))

        # 실제 검사기 shadow 데모 — 정상 쌍은 0 diff
        shd = real.get("shadow", {})
        check("real_shadow_helper_pairs_present", len(shd.get("pairs") or []) == 3, "pairs=%s" % len(shd.get("pairs") or []))
        check("real_shadow_operations_write_0", shd.get("operations_write") == 0, str(shd.get("operations_write")))

    return _selftest_finish(checks)


def _selftest_finish(checks):
    passed = sum(1 for c in checks if c["passed"])
    total = len(checks)
    for c in checks:
        if not c["passed"]:
            print("FAIL %s :: %s" % (c["id"], c["detail"]))
    print("QA_META_VERIFIER_SELFTEST %s count=%d/%d" % ("PASS" if passed == total else "FAIL", passed, total))
    return 0 if passed == total else 1


# --------------------------------------------------------------------------- CLI

def _brief_summary(res):
    if res.get("status") == "ROLLBACK_SAFE_STOP":
        return res
    mut = res.get("mutation") or {}
    bnd = res.get("boundary") or {}
    return {
        "schema": res.get("schema"),
        "status": res.get("status"),
        "ok": res.get("ok"),
        "flag": res.get("flag"),
        "scripts_dir": res.get("scripts_dir"),
        "mutation": {
            "total_cases": mut.get("total_cases"),
            "caught": mut.get("caught"),
            "missed": mut.get("missed"),
            "catch_rate": mut.get("catch_rate"),
            "by_fault": mut.get("by_fault"),
            "verifiers": {k: {kk: vv for kk, vv in v.items() if kk in ("cases", "caught", "catch_rate", "ok", "controls_passed", "error")}
                          for k, v in (mut.get("verifiers") or {}).items()},
        },
        "boundary": {
            "attacks": bnd.get("attacks"),
            "defended": bnd.get("defended"),
            "vulnerable": bnd.get("vulnerable"),
            "defense_rate": bnd.get("defense_rate"),
            "crashes": bnd.get("crashes"),
            "harness_crashes": bnd.get("harness_crashes"),
            "by_type": bnd.get("by_type"),
            "vulnerable_rows": bnd.get("vulnerable_rows"),
        },
        "shadow": {k: v for k, v in (res.get("shadow") or {}).items() if k != "pairs"},
        "verdict": res.get("verdict"),
        "runtime_ms": res.get("runtime_ms"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="qa_meta_verifier.py",
        description="검사기 메타 검증기 — 41 자체 시험 · 42 경계값 공격 · 44 구/신 그림자 비교 (읽기 전용 · 0원)",
    )
    sub = ap.add_subparsers(dest="cmd")
    pv = sub.add_parser("verify", help="검사기 3종 돌연변이 탐지율 + 경계값 방어율 실측")
    pv.add_argument("--scripts-dir", default=os.environ.get(SCRIPTS_DIR_ENV) or DEFAULT_SCRIPTS_DIR)
    pv.add_argument("--out", default="", help="결과 JSON 원자 저장 경로(선택 · 대상 scripts 폴더 안은 거부)")
    pv.add_argument("--quiet", action="store_true", help="요약 JSON 만 출력")
    ps = sub.add_parser("selftest", help="격리 자체 시험(고장 dummy 검출·경계 18칸·shadow diff·롤백)")
    ps.add_argument("--scripts-dir", default=os.environ.get(SCRIPTS_DIR_ENV) or DEFAULT_SCRIPTS_DIR)
    sub.add_parser("status", help="상태 요약")

    args = ap.parse_args(argv)
    if args.cmd is None:
        ap.print_help()
        return 0
    if args.cmd == "status":
        print(json.dumps({
            "schema": SCHEMA,
            "version": VERSION,
            "enabled": enabled(),
            "flag": "%s=0" % ENV_FLAG,
            "default_scripts_dir": DEFAULT_SCRIPTS_DIR,
            "verifiers": VERIFIER_FILES,
            "attack_types": BOUNDARY_TYPES,
            "helper": "shadow_compare(old_fn, new_fn, cases, *, repeat=3)",
            "readonly": True,
            "operations_write": 0,
            "llm_calls": 0,
        }, ensure_ascii=False))
        return 0
    if args.cmd == "selftest":
        return run_selftest(args.scripts_dir)
    if args.cmd == "verify":
        if not enabled():
            res = rollback_result()
            if args.out and not _out_allowed(args.out, args.scripts_dir):
                print(json.dumps({"schema": SCHEMA, "ok": False, "error": "out path rejected (대상 scripts 폴더 안)"}, ensure_ascii=False))
                return 2
            if args.out:
                _atomic_write_json(args.out, res)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.out and not _out_allowed(args.out, args.scripts_dir):
            print(json.dumps({"schema": SCHEMA, "ok": False, "error": "out path rejected (대상 scripts 폴더 안)"}, ensure_ascii=False))
            return 2
        res = run_verify(args.scripts_dir)
        if args.out:
            _atomic_write_json(args.out, res)
        if args.quiet:
            print(json.dumps(_brief_summary(res), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        if res.get("status") == "ROLLBACK_SAFE_STOP":
            return 0
        return 0 if res.get("ok") else 1
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
