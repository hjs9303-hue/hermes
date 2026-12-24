#!/usr/bin/env python3
"""error_immunity_gate.py - PROJECT 02: SELF-IMPROVING CORE 참조 코드.


기존 N100 4대 커널(policy_gate / qa_runner / promote / timer-hub)에 흡수되는
단일 표준 라이브러리 기반 오류 면역·재발 방지·메타 자가검증 모듈입니다.


핵심 기능:
1. state.db (SQLite WAL) `error_immunity` 테이블 관리
2. 오류 지문(fingerprint) 기반 신규(NEW) / 재발(RECURRENCE) 자동 분류
3. 동일 지문 3회 이상 누적 시 구조 개선 자동 승격(STRUCTURAL_UPGRADE_REQUIRED)
4. 5단계 오류 처리(Symptom/Direct/Structural/Process/Gate) 및 위험도(LOW/MEDIUM/HIGH) 게이트
5. 메타 검사기 자가검증(의도적 가짜 결함 뮤테이션 주입 -> 탐지 성공 확인, 미실행 시 PASS 금지)
6. SELF_IMPROVING_V1=0 1초 롤백 스위치


외부 의존성 0개 (Python 표준 라이브러리 전용), 새 데몬/타이머 0개.
"""


from __future__ import annotations


import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple


MAX_MODULE_BYTES = 30 * 1024
STRUCTURAL_UPGRADE_THRESHOLD = 3
DEFAULT_DB_PATH = Path(os.environ.get("STATE_DB_PATH", "state.db"))


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS error_immunity (
    error_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    error_type TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    fix_summary TEXT NOT NULL,
    rule_ref TEXT NOT NULL,
    test_ref TEXT NOT NULL,
    module TEXT NOT NULL,
    recurrence_count INTEGER NOT NULL DEFAULT 1,
    last_verified_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'OPEN',
            'GUARDED',
            'STRUCTURAL_UPGRADE_REQUIRED',
            'VERIFIED',
            'ARCHIVED'
        )
    )
);
CREATE INDEX IF NOT EXISTS idx_error_immunity_module
    ON error_immunity(module);
CREATE INDEX IF NOT EXISTS idx_error_immunity_status
    ON error_immunity(status);
"""


DENY_PATH_FRAGMENTS = (
    "/mnt/nas_10tb/인우/",
    "/.env",
    "id_rsa",
)


SECRET_MARKERS = (
    "BEGIN " + "PRIVATE KEY",
    "AKIA",
    "xoxb-",
)


HIGH_RISK_DOMAINS = frozenset({
    "security",
    "db",
    "database",
    "core",
    "external_api",
    "architecture",
})


MEDIUM_RISK_DOMAINS = frozenset({
    "parser",
    "schema",
    "scheduler",
    "routing",
    "ui_behavior",
})




def is_enabled() -> bool:
    """SELF_IMPROVING_V1=0 1초 롤백 스위치 확인."""
    raw = os.environ.get("SELF_IMPROVING_V1", "1").strip().lower()
    return raw not in ("0", "false", "off", "no")




def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()




def compute_fingerprint(error_type: str, module: str, normalized_signature: str) -> str:
    """오류 유형 + 모듈 + 정규화 시그니처로 결정적 SHA-256 지문 생성."""
    payload = f"{error_type.strip().lower()}|{module.strip()}|{normalized_signature.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]




def _make_error_id(fingerprint: str) -> str:
    return f"ERR-{fingerprint[:12].upper()}"




def connect_wal(db_path: Path) -> sqlite3.Connection:
    """SQLite WAL 모드로 연결하고 error_immunity 테이블을 초기화."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.executescript(SCHEMA_SQL)
    return conn




def classify_risk_gate(domain: str, touches_core: bool = False) -> Dict[str, Any]:
    """LOW/MEDIUM/HIGH 위험도별 자동 수정 권한 게이트."""
    d = domain.strip().lower()
    if touches_core or d in HIGH_RISK_DOMAINS:
        return {
            "risk": "HIGH",
            "auto_fix_allowed": False,
            "human_approval_required": True,
            "core_lock_required": True,
            "action": "WAIT_APPROVAL_AND_CORE_LOCK_UNLOCK_RELOCK",
        }
    if d in MEDIUM_RISK_DOMAINS:
        return {
            "risk": "MEDIUM",
            "auto_fix_allowed": False,
            "human_approval_required": False,
            "core_lock_required": False,
            "action": "PROPOSE_PATCH_AND_RUN_POLICY_QA_GATES",
        }
    return {
        "risk": "LOW",
        "auto_fix_allowed": True,
        "human_approval_required": False,
        "core_lock_required": False,
        "action": "AUTO_FIX_WITH_REGRESSION_TEST",
    }




def validate_five_why(five_why: Dict[str, str]) -> Tuple[bool, List[str]]:
    """5단계 오류 처리 강제 검증 (1회성 땜질 종결 차단)."""
    required_keys = (
        "why1_symptom",
        "why2_direct",
        "why3_structural",
        "why4_process",
        "why5_gate",
    )
    missing = [k for k in required_keys if not str(five_why.get(k, "")).strip()]
    return (len(missing) == 0, missing)




def check_security_invariants(target_path: str, content: str) -> List[str]:
    """05 Security 간이 정책 검사 (비밀값/금지 경로/코레일 혼입 차단)."""
    violations: List[str] = []
    normalized_path = target_path.replace("\\", "/")
    for frag in DENY_PATH_FRAGMENTS:
        if frag in normalized_path:
            violations.append(f"DENY_PATH:{frag}")
    for marker in SECRET_MARKERS:
        if marker in content:
            violations.append(f"SECRET_MARKER:{marker}")
    if "study_wife_core" in content and "korail" in content.lower():
        violations.append("DOMAIN_BLEED:study_wife_core_with_korail")
    if len(content.encode("utf-8")) > MAX_MODULE_BYTES:
        violations.append(f"SIZE_LIMIT_EXCEEDED:{len(content.encode('utf-8'))}>{MAX_MODULE_BYTES}")
    return violations




def record_error(
    conn: sqlite3.Connection,
    *,
    error_type: str,
    module: str,
    normalized_signature: str,
    root_cause: str,
    fix_summary: str,
    rule_ref: str,
    test_ref: str,
    five_why: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """신규 오류 vs 재발 오류 자동 분류 및 3회 누적 시 구조 개선 자동 승격."""
    if not is_enabled():
        return {
            "status": "BYPASSED",
            "reason": "SELF_IMPROVING_V1=0 rollback switch active",
        }


    if five_why is not None:
        ok, missing = validate_five_why(five_why)
        if not ok:
            raise ValueError(f"5-Why incomplete, missing: {missing}")


    fp = compute_fingerprint(error_type, module, normalized_signature)
    now = utc_now_iso()
    row = conn.execute(
        "SELECT * FROM error_immunity WHERE fingerprint = ?",
        (fp,),
    ).fetchone()


    if row is None:
        error_id = _make_error_id(fp)
        conn.execute(
            """
            INSERT INTO error_immunity (
                error_id, fingerprint, error_type, root_cause, fix_summary,
                rule_ref, test_ref, module, recurrence_count, last_verified_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 'GUARDED')
            """,
            (error_id, fp, error_type, root_cause, fix_summary, rule_ref, test_ref, module, now),
        )
        conn.commit()
        return {
            "classification": "NEW",
            "error_id": error_id,
            "fingerprint": fp,
            "recurrence_count": 1,
            "status": "GUARDED",
            "promoted_to_structural": False,
        }


    new_count = int(row["recurrence_count"]) + 1
    promoted = new_count >= STRUCTURAL_UPGRADE_THRESHOLD
    new_status = "STRUCTURAL_UPGRADE_REQUIRED" if promoted else "GUARDED"
    conn.execute(
        """
        UPDATE error_immunity
        SET recurrence_count = ?,
            root_cause = ?,
            fix_summary = ?,
            rule_ref = ?,
            test_ref = ?,
            last_verified_at = ?,
            status = ?
        WHERE fingerprint = ?
        """,
        (new_count, root_cause, fix_summary, rule_ref, test_ref, now, new_status, fp),
    )
    conn.commit()
    return {
        "classification": "RECURRENCE",
        "error_id": row["error_id"],
        "fingerprint": fp,
        "recurrence_count": new_count,
        "status": new_status,
        "promoted_to_structural": promoted,
    }




@dataclass
class CheckResult:
    name: str
    executed: bool
    passed: bool
    detail: str




def evaluate_gate_verdict(results: List[CheckResult]) -> Dict[str, Any]:
    """검사 실패 vs 검사 미실행 엄격 분리. 미실행이 1건이라도 있으면 PASS 금지."""
    if not results:
        return {"verdict": "NOT_RUN", "pass_allowed": False, "failed": [], "not_run": ["<empty>"]}


    not_run = [r.name for r in results if not r.executed]
    failed = [r.name for r in results if r.executed and not r.passed]


    if not_run:
        return {"verdict": "INCOMPLETE_NOT_RUN", "pass_allowed": False, "failed": failed, "not_run": not_run}
    if failed:
        return {"verdict": "FAIL", "pass_allowed": False, "failed": failed, "not_run": []}
    return {"verdict": "PASS", "pass_allowed": True, "failed": [], "not_run": []}




def run_meta_mutation_selftest(
    inspector_fn: Callable[[str, str], List[str]],
) -> Dict[str, Any]:
    """08 Meta-Inspector: 가짜 결함(뮤테이션) 주입 자가검증.


    정상 샘플은 통과해야 하고, 의도적 결함 샘플은 반드시 탐지되어야 PASS.
    검사기 자체가 미실행/오작동(가짜 결함 통과)하면 META_FAIL 반환.
    """
    mutants = [
        ("deny_path_mutant", "/mnt/nas_10tb/인우/secret.txt", "ok", "DENY_PATH"),
        ("secret_marker_mutant", "app/config.py", "key = 'BEGIN " + "PRIVATE KEY'", "SECRET_MARKER"),
        ("domain_bleed_mutant", "study/core.py", "study_wife_core + korail", "DOMAIN_BLEED"),
        ("size_limit_mutant", "core/huge.py", "x" * (MAX_MODULE_BYTES + 1), "SIZE_LIMIT_EXCEEDED"),
    ]


    clean_violations = inspector_fn("core/clean.py", "print('ok')\n")
    clean_ok = len(clean_violations) == 0


    killed: List[str] = []
    survived: List[str] = []
    for name, path, body, expected_tag in mutants:
        hits = inspector_fn(path, body)
        if any(expected_tag in h for h in hits):
            killed.append(name)
        else:
            survived.append(name)


    meta_passed = clean_ok and len(survived) == 0 and len(killed) == len(mutants)
    return {
        "meta_inspector": "PASS" if meta_passed else "META_FAIL",
        "clean_sample_passed": clean_ok,
        "mutants_total": len(mutants),
        "mutants_killed": len(killed),
        "mutants_survived": survived,
    }




def run_self_test() -> Dict[str, Any]:
    """로컬 임시 DB 기반 전체 자가테스트 + 메타 뮤테이션 테스트."""
    with tempfile.TemporaryDirectory(prefix="p02_selftest_") as tmp:
        db_path = Path(tmp) / "state.db"
        conn = connect_wal(db_path)


        # 1. WAL 모드 확인
        wal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(wal_mode).lower() == "wal", f"Expected WAL, got {wal_mode}"


        # 2. 5-Why 필수 항목 검증
        complete_5why = {
            "why1_symptom": "Parser crashed on empty JSON",
            "why2_direct": "Missing dict key check",
            "why3_structural": "Unvalidated external payload",
            "why4_process": "No schema gate before ingestion",
            "why5_gate": "policy_gate.py JSON Schema check added",
        }
        r1 = record_error(
            conn,
            error_type="SchemaError",
            module="ingest_parser.py",
            normalized_signature="KeyError:payload",
            root_cause="Unvalidated payload reached parser",
            fix_summary="Added JSON Schema validation gate",
            rule_ref="policy_gate.py#01",
            test_ref="golden/ingest_empty_payload.json",
            five_why=complete_5why,
        )
        assert r1["classification"] == "NEW" and r1["recurrence_count"] == 1


        r2 = record_error(
            conn,
            error_type="SchemaError",
            module="ingest_parser.py",
            normalized_signature="KeyError:payload",
            root_cause="Unvalidated payload reached parser",
            fix_summary="Tightened optional key handling",
            rule_ref="policy_gate.py#01",
            test_ref="golden/ingest_empty_payload.json",
        )
        assert r2["classification"] == "RECURRENCE" and r2["recurrence_count"] == 2
        assert r2["promoted_to_structural"] is False


        r3 = record_error(
            conn,
            error_type="SchemaError",
            module="ingest_parser.py",
            normalized_signature="KeyError:payload",
            root_cause="Recurring schema drift across producers",
            fix_summary="Escalated to structural contract enforcement",
            rule_ref="policy_gate.py#04",
            test_ref="golden/ingest_contract_v1.json",
        )
        assert r3["classification"] == "RECURRENCE" and r3["recurrence_count"] == 3
        assert r3["status"] == "STRUCTURAL_UPGRADE_REQUIRED"
        assert r3["promoted_to_structural"] is True


        # 3. 5-Why 누락 차단 확인
        five_why_blocked = False
        try:
            record_error(
                conn,
                error_type="DemoError",
                module="demo.py",
                normalized_signature="demo",
                root_cause="demo",
                fix_summary="patch",
                rule_ref="none",
                test_ref="none",
                five_why={"why1_symptom": "only one"},
            )
        except ValueError:
            five_why_blocked = True
        assert five_why_blocked, "Incomplete 5-Why must be rejected"


        # 4. 위험도 게이트 확인
        assert classify_risk_gate("security")["risk"] == "HIGH"
        assert classify_risk_gate("security")["core_lock_required"] is True
        assert classify_risk_gate("parser")["risk"] == "MEDIUM"
        assert classify_risk_gate("formatting")["auto_fix_allowed"] is True


        # 5. 미실행 vs 실패 분리 확인 (미실행 PASS 금지)
        v_not_run = evaluate_gate_verdict([
            CheckResult(name="01_syntax", executed=True, passed=True, detail="ok"),
            CheckResult(name="02_logic", executed=False, passed=False, detail="skipped"),
        ])
        assert v_not_run["verdict"] == "INCOMPLETE_NOT_RUN" and v_not_run["pass_allowed"] is False


        v_fail = evaluate_gate_verdict([
            CheckResult(name="01_syntax", executed=True, passed=False, detail="SyntaxError"),
        ])
        assert v_fail["verdict"] == "FAIL" and v_fail["pass_allowed"] is False


        # 6. 메타 뮤테이션 자가검증
        meta = run_meta_mutation_selftest(check_security_invariants)
        assert meta["meta_inspector"] == "PASS", f"Meta test failed: {meta}"


        # 7. SELF_IMPROVING_V1=0 1초 롤백 스위치 확인
        prev = os.environ.get("SELF_IMPROVING_V1")
        try:
            os.environ["SELF_IMPROVING_V1"] = "0"
            bypassed = record_error(
                conn,
                error_type="RollbackCheck",
                module="demo.py",
                normalized_signature="rb",
                root_cause="n/a",
                fix_summary="n/a",
                rule_ref="n/a",
                test_ref="n/a",
            )
            assert bypassed["status"] == "BYPASSED"
        finally:
            if prev is None:
                os.environ.pop("SELF_IMPROVING_V1", None)
            else:
                os.environ["SELF_IMPROVING_V1"] = prev


        # 8. 모듈 크기 30KB 상한 확인
        self_size = Path(__file__).stat().st_size
        assert self_size <= MAX_MODULE_BYTES, f"File exceeds 30KB: {self_size}"
        rv = run_reverify_selftest()


        conn.close()


    return {
        "self_test": "PASS",
        "wal_mode": str(wal_mode).upper(),
        "new_vs_recurrence": "PASS",
        "structural_upgrade_at_3": "PASS",
        "five_why_block": "PASS",
        "risk_gate": "PASS",
        "not_run_blocks_pass": "PASS",
        "rollback_switch_v1_0": "PASS",
        "module_bytes": self_size,
        "meta_mutation": meta,
        "reverify_gate": rv["reverify_gate"],
    }




def record_json_file(payload_path: str, state_path: str = "") -> Dict[str, Any]:
    """5단계 기록 JSON 하나를 error_immunity.json(면역DB)에 누적한다.

    같은 type+root_cause 가 이미 있으면 recurrence_count 를 올리고 recurred=true.
    """
    p = Path(payload_path)
    payload = json.loads(p.read_text(encoding="utf-8"))
    sp = Path(state_path or os.environ.get("ERROR_IMMUNITY_JSON",
              str(Path.home() / ".hermes" / "state" / "error_immunity.json")))
    fs = payload.get("five_stage") or {}
    missing = [k for k in ("found", "analyzed", "fixed", "proven", "permanent")
               if not str(fs.get(k, "")).strip()]
    if missing:
        raise ValueError(f"five_stage incomplete: {missing}")
    entries = []
    if sp.exists():
        entries = json.loads(sp.read_text(encoding="utf-8"))
        if not isinstance(entries, list):
            entries = []
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    hit = None
    for e in entries:
        if isinstance(e, dict) and e.get("type") == payload.get("type") and \
           e.get("root_cause") == payload.get("root_cause"):
            hit = e
            break
    if hit is not None:
        hit["recurrence_count"] = int(hit.get("recurrence_count") or 0) + 1
        hit["recurred"] = True
        hit["last_verified"] = today
        hit["five_stage"] = fs
        result = {"classification": "RECURRENCE", "id": hit.get("id"),
                  "recurrence_count": hit["recurrence_count"]}
    else:
        n = sum(1 for e in entries if isinstance(e, dict) and str(e.get("id", "")).startswith(f"ERR-{today.replace('-', '')}-"))
        new_id = payload.get("id") or f"ERR-{today.replace('-', '')}-{n + 1:02d}"
        entries.append({
            "id": new_id,
            "type": payload.get("type", "unknown"),
            "severity": payload.get("severity", "medium"),
            "root_cause": payload.get("root_cause", ""),
            "fix": payload.get("fix", ""),
            "gate": payload.get("gate", ""),
            "test": payload.get("test", ""),
            "modules": payload.get("modules", []),
            "recurred": False,
            "recurrence_count": 0,
            "last_verified": today,
            "repro": payload.get("repro", ""),
            "five_stage": fs,
        })
        result = {"classification": "NEW", "id": new_id, "recurrence_count": 0}
    sp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    result["state_path"] = str(sp)
    result["total"] = len(entries)
    return result


def reverify_json_file(entry_id: str, gate_rc: int = 1, evidence: str = "",
                       state_path: str = "") -> Dict[str, Any]:
    """게이트 실측 재검증(rc=0)이 있을 때만 recurred 를 해제한다(숫자 지우기 방지)."""
    sp = Path(state_path or os.environ.get("ERROR_IMMUNITY_JSON",
              str(Path.home() / ".hermes" / "state" / "error_immunity.json")))
    entries = json.loads(sp.read_text(encoding="utf-8"))
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    hit = next((e for e in entries if isinstance(e, dict) and e.get("id") == entry_id), None)
    if hit is None:
        raise SystemExit(f"entry not found: {entry_id}")
    if gate_rc != 0:
        hit["last_verified"] = today
        hit["verify_evidence"] = f"gate_rc={gate_rc} {evidence}".strip()
        sp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"id": entry_id, "recurred": bool(hit.get("recurred")),
                "cleared": False, "gate_rc": gate_rc, "state_path": str(sp)}
    was = bool(hit.get("recurred"))
    hit["recurred"] = False
    hit["last_verified"] = today
    hit["verify_evidence"] = f"reverified {today} gate_rc=0; {evidence}".strip()
    if was:
        hit["recurrence_resolved_at"] = today
    sp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": entry_id, "recurred": False, "cleared": was,
            "gate_rc": 0, "state_path": str(sp)}


def run_reverify_selftest() -> Dict[str, Any]:
    """reverify: 게이트 실패(rc!=0)면 recurred 유지, 통과(rc=0)일 때만 해제."""
    with tempfile.TemporaryDirectory(prefix="p02_reverify_") as tmp:
        sp = Path(tmp) / "error_immunity.json"
        sp.write_text(json.dumps([{"id": "ERR-TEST-01", "type": "x", "severity": "low",
                                   "root_cause": "x", "fix": "x", "gate": "x",
                                   "last_verified": "2026-12-24", "recurred": True,
                                   "recurrence_count": 2}], ensure_ascii=False), encoding="utf-8")
        r1 = reverify_json_file("ERR-TEST-01", 1, "still broken", str(sp))
        assert r1["cleared"] is False and r1["recurred"] is True
        r2 = reverify_json_file("ERR-TEST-01", 0, "gate pass", str(sp))
        assert r2["cleared"] is True and r2["recurred"] is False
        saved = json.loads(sp.read_text(encoding="utf-8"))[0]
        assert saved["recurred"] is False and saved["last_verified"]
    return {"reverify_gate": "PASS"}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="PROJECT 02 error_immunity_gate")
    parser.add_argument("--selftest", action="store_true", help="Run self-test & meta mutation test")
    parser.add_argument("--init-db", type=Path, default=None, help="Initialize error_immunity table")
    parser.add_argument("--meta-test", action="store_true", help="Run meta mutation inspector test")
    parser.add_argument("--record-json", default=None, help="5단계 기록 JSON 을 error_immunity.json 에 누적")
    parser.add_argument("--reverify-json", default=None, help="게이트 재검증으로 recurred 해제(항목 id)")
    parser.add_argument("--gate-rc", type=int, default=1, help="재검증 게이트 종료코드(0일 때만 해제)")
    parser.add_argument("--evidence", default="", help="재검증 근거 한 줄")
    parser.add_argument("--state-path", default="", help="error_immunity.json 대체 경로(시험용)")
    args = parser.parse_args(argv)


    if args.init_db is not None:
        conn = connect_wal(args.init_db)
        conn.close()
        print(json.dumps({"initialized": str(args.init_db), "wal": True}, ensure_ascii=False))
        return 0


    if args.record_json:
        print(json.dumps(record_json_file(args.record_json), ensure_ascii=False))
        return 0

    if args.reverify_json:
        res = reverify_json_file(args.reverify_json, args.gate_rc,
                                 args.evidence, args.state_path)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["gate_rc"] == 0 else 1

    if args.meta_test:
        res = run_meta_mutation_selftest(check_security_invariants)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["meta_inspector"] == "PASS" else 1


    if args.selftest:
        res = run_self_test()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0


    print(json.dumps({"enabled": is_enabled(), "db_default": str(DEFAULT_DB_PATH)}, ensure_ascii=False))
    return 0




if __name__ == "__main__":
    sys.exit(main())
