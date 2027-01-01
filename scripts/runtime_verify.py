#!/usr/bin/env python3
"""
HERMES_RUNTIME_VERIFY v4
- validation/ 모듈 기반 검증 오케스트레이터
- verification_policy.yaml로 항목 on/off·임계값·알림 관리
- 항목 추가/삭제는 validation/ 새 파일 1개 + yaml 1줄
"""
import hashlib, json, os, sys, subprocess
from pathlib import Path
from datetime import datetime, timezone

from hermes_home import HERMES_HOME as _HERMES_HOME_IMPORT

HERMES_HOME_ENV = os.environ.get("HERMES_HOME")
if HERMES_HOME_ENV:
    HERMES = Path(HERMES_HOME_ENV).resolve()
else:
    HERMES = Path(_HERMES_HOME_IMPORT).resolve()
os.environ["HERMES_HOME"] = str(HERMES)

_SCRIPTS = HERMES / "scripts"
_LIBS = HERMES / "libs"
for _extra in (HERMES, _SCRIPTS, _LIBS):
    _p = str(_extra)
    if _p not in sys.path:
        sys.path.insert(0, _p)
    if _p not in os.environ.get("PYTHONPATH", ""):
        os.environ["PYTHONPATH"] = _p + os.pathsep + os.environ.get("PYTHONPATH", "")

# 2027-01-01 키링1 공장점검 #179: 12-31 프로필 대정리로 은퇴한 jiwoo_hermes_bot·jiwoo_investing_bot 제거.
# 현역 프로필은 supervisor_bot 하나(SOUL.md·MEMORY.md 보유). 롤백: /home/fred9303/.hermes/backups/k179_verify_profiles_20270101/runtime_verify.py
PROFILES = [
    "supervisor_bot",
]
ACTIVE_PROFILE = os.environ.get("HERMES_PROFILE") or "supervisor_bot"
AUTO_REPAIR = os.environ.get("HERMES_VERIFY_AUTO_REPAIR", "0") == "1"


def _load_policy():
    policy_path = HERMES / "governance" / "verification" / "verification_policy.yaml"
    if not policy_path.exists():
        # 기본 정책 반환
        return {
            "modules": {
                "phase0": {"enabled": True, "threshold": 0, "alert_on_fail": True},
                "autorun": {"enabled": True, "threshold": 0, "alert_on_fail": True},
                "broken_symlink": {"enabled": True, "threshold": 0, "auto_repair": True, "alert_on_fail": True},
            "structure_5y": {"enabled": True, "threshold": 0, "alert_on_fail": True},
                "code_guard": {"enabled": True, "threshold": 0, "alert_on_fail": True},
                "lesson_append": {"enabled": True, "threshold": 0, "alert_on_fail": False},
                "state_db_retention": {"enabled": True, "threshold": 0, "alert_on_fail": True},
                "cross_profile_edit_guard": {"enabled": True, "threshold": 0, "alert_on_fail": True},
                "verification_gate": {"enabled": True, "threshold": 0, "alert_on_fail": True},
            }
        }
    import yaml as _yaml
    return _yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {"modules": {}}


def _load_module_contract():
    contract_path = HERMES / "runtime" / "module_contract.yaml"
    if not contract_path.exists():
        return {}
    import yaml as _yaml
    data = _yaml.safe_load(contract_path.read_text(encoding="utf-8")) or {}
    modules = {}
    for m in data.get("runtime", {}).get("modules", []):
        modules[m["id"]] = m
    for m in modules.values():
        for k, v in list(m.items()):
            if hasattr(v, "isoformat"):
                m[k] = v.isoformat()
    return modules


def _run_module(name, policy, hermess_root, profiles, auto_repair, module_contract):
    """단일 검증 모듈을 실행한다. module_contract 상태 기반으로 판정."""
    try:
        mod = __import__(f"scripts.validation.{name}", fromlist=["run"])
        return mod.run(policy, hermess_root, profiles, auto_repair)
    except ImportError:
        import traceback
        traceback.print_exc()
        return ([f"모듈 누락: scripts/validation/{name}.py"], [])
    except Exception as e:
        import traceback
        traceback.print_exc()
        return ([f"모듈 오류 {name}: {e}"], [])


def main():
    ts = datetime.now(timezone.utc).isoformat()
    policy = _load_policy()
    modules_cfg = policy.get("modules", {})
    module_contract = _load_module_contract()

    results = {
        "timestamp": ts,
        "policy_version": policy.get("version", "1.0"),
        "modules": {},
        "total_errors": 0,
        "contract_summary": {
            "active_missing": [],
            "pending_review": [],
            "deprecated_missing": [],
            "planned": [],
        },
        "consistency_map_path": None,
        "consistency_trend_path": None,
    }

    # 계약 상태 기반 판정
    for mod_name, cfg in modules_cfg.items():
        contract = module_contract.get(mod_name, {})
        status = contract.get("status")
        expected_path = contract.get("expected_path")
        actual_path = HERMES / expected_path if expected_path else None
        exists = actual_path.exists() if actual_path else False

        entry = {
            "contract_status": status or "unknown",
            "expected_path": expected_path,
            "exists": exists,
            "decision": contract.get("decision"),
            "review_deadline": contract.get("review_deadline"),
        }

        if status == "planned":
            results["modules"][mod_name] = {
                "status": "ignored",
                "findings": [f"[IGNORE] planned: {mod_name}"],
                "syncs": [],
                "contract": entry,
            }
        elif status == "active_missing" and not exists:
            results["modules"][mod_name] = {
                "status": "failed",
                "findings": [f"ACTIVE_MISSING: {mod_name} ({expected_path})"],
                "syncs": [],
                "contract": entry,
            }
        elif status == "deprecated_missing" and not exists:
            results["modules"][mod_name] = {
                "status": "passed",
                "findings": [f"[WARNING] deprecated_missing: {mod_name}"],
                "syncs": [],
                "contract": entry,
            }
        elif status == "pending_review" and not exists:
            results["modules"][mod_name] = {
                "status": "warning",
                "findings": [f"[PENDING_REVIEW] {mod_name} (review_deadline: {contract.get('review_deadline')})"],
                "syncs": [],
                "contract": entry,
            }
        else:
            # 존재하면 실제 실행, 없으면 기존 모듈 누락 메시지
            if not cfg.get("enabled", False):
                results["modules"][mod_name] = {"status": "skipped", "findings": [], "syncs": [], "contract": entry}
            else:
                findings, syncs = _run_module(mod_name, policy, HERMES, PROFILES, AUTO_REPAIR, module_contract)
                results["modules"][mod_name] = {"status": "ran", "findings": findings, "syncs": syncs, "contract": entry}

        # 요약 집계
        cstatus = entry.get("contract_status")
        if not exists and cstatus == "active_missing":
            results["contract_summary"]["active_missing"].append(mod_name)
        elif not exists and cstatus == "pending_review":
            results["contract_summary"]["pending_review"].append(mod_name)
        elif not exists and cstatus == "deprecated_missing":
            results["contract_summary"]["deprecated_missing"].append(mod_name)
        elif cstatus == "planned":
            results["contract_summary"]["planned"].append(mod_name)

    # 하위 호환: flat 키도 유지
    for mod_name in modules_cfg:
        data = results["modules"].get(mod_name, {})
        if data.get("status") == "skipped":
            continue
        results[f"{mod_name}_findings"] = data.get("findings", [])
        results[f"{mod_name}_syncs"] = data.get("syncs", [])

    # 심각도 카운트
    def _severity(item):
        if isinstance(item, tuple) and len(item) >= 2:
            return item[0]
        return "ERROR"

    # 계약 상태 기반 심각도 계산
    def _contract_severity(mod_data):
        if mod_data.get("status") == "failed":
            return "ERROR"
        if mod_data.get("status") == "warning":
            return "WARNING"
        if mod_data.get("status") == "ignored":
            return "INFO"
        findings = mod_data.get("findings", [])
        for item in findings:
            sev = _severity(item)
            if sev == "ERROR":
                return "ERROR"
            if sev == "WARNING":
                return "WARNING"
        return "INFO"

    count = sum(
        1
        for mod_data in results["modules"].values()
        if mod_data.get("status") != "skipped"
        if _contract_severity(mod_data) == "ERROR"
    )
    warning_count = sum(
        1
        for mod_data in results["modules"].values()
        if mod_data.get("status") != "skipped"
        if _contract_severity(mod_data) == "WARNING"
    )
    results["total_errors"] = count
    results["total_warnings"] = warning_count

    # 일관성 지도 생성
    consistency_map_path = None
    try:
        out_dir = HERMES / "governance" / "verification"
        out_dir.mkdir(parents=True, exist_ok=True)
        consistency_map_path = str(out_dir / f"consistency_map_{ts[:10]}.json")
        subprocess.run(
            ["python3", str(HERMES / "scripts" / "consistency_map.py"),
             "--profile", "all", "--format", "json", "--output", consistency_map_path],
            check=False, capture_output=True, text=True
        , timeout=60)
        results["consistency_map_path"] = consistency_map_path
    except Exception as e:
        results["consistency_map_path"] = f"ERROR:{e}"

    # 결과 저장
    out = HERMES / "governance" / "verification" / f"runtime_verify_{ts[:10]}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2))

    if count > 0:
        status = f"FAIL({count})"
    elif warning_count > 0:
        status = f"WARNING({warning_count})"
    else:
        status = "PASS"
    print(f"[verify] {status}")
    # 계약 요약 출력
    summary = results.get("contract_summary", {})
    if summary.get("active_missing"):
        print(f"  [ACTIVE_MISSING] {len(summary['active_missing'])}: {', '.join(summary['active_missing'])}")
    if summary.get("pending_review"):
        print(f"  [PENDING_REVIEW] {len(summary['pending_review'])}: {', '.join(summary['pending_review'])}")
    if summary.get("deprecated_missing"):
        print(f"  [DEPRECATED_MISSING] {len(summary['deprecated_missing'])}: {', '.join(summary['deprecated_missing'])}")
    if summary.get("planned"):
        print(f"  [PLANNED] {len(summary['planned'])}: {', '.join(summary['planned'])}")

    for mod_name, data in results["modules"].items():
        if data.get("status") == "skipped":
            continue
        for item in data.get("findings", []):
            print(f"  - {item}")
        for item in data.get("syncs", []):
            print(f"  + {item}")
    if consistency_map_path and "ERROR" not in str(consistency_map_path):
        print(f"[consistency_map] {consistency_map_path}")
    return results


if __name__ == "__main__":
    result = main()
    sys.exit(0 if isinstance(result, dict) and result.get("total_errors", 0) == 0 else 1)
