#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261228 BUNDLE3 #4 — 완료 출구 현재 파일 SHA 재검증(fail-closed, 순수 stdlib).

왜 필요한가
  zr_queue._completion_exit_scan 은 영수증의 input_rev 를 '형식'만 보고, 현재 파일 sha 를
  다시 계산하지 않는다. 그래서 검증(05:29) 뒤 대상 파일이 바뀐(05:56) 261227-363 같은 티켓을
  '닫을 수 있음'으로 잡아 실제로 완료 폴더로 닫았다(무증거 완료). 이 가드는 완료 이동 직전에
  영수증이 약속한 파일 sha 와 '지금' 파일 sha 를 다시 맞춘다.

증거 우선순위(영수증에서)
  1) verify.target_hashes  — 검증 시점에 실제로 해시한 대상 파일(가장 정확)
  2) files_sha256          — 261228 stable_input_rev 배선 이후 영수증이 남기는 파일 sha
  3) 둘 다 없음            — '증거 없음' → 보류(no_file_sha_evidence), 닫지 않는다

롤백: COMPLETION_EXIT_SHA_V1=0 → 항상 통과(옛 동작 그대로).
delete 0 · 새 데몬/DB 0 · 네트워크 0.

CLI: python3 exit_sha_guard.py --selftest
     python3 exit_sha_guard.py --receipt <run_*.json> [--json]
"""
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Tuple

FLAG = "COMPLETION_EXIT_SHA_V1"
MAX_SHA_BYTES = 50 * 1024 * 1024


def flag_on(name: str = FLAG) -> bool:
    """기본 1(켬). 0/false/off/no/빈값 → 롤백(항상 통과).
    코드팩 ② 이름(EXIT_SHA_RECHECK_V1)도 같은 롤백 스위치로 받는다."""
    for key in (name, "EXIT_SHA_RECHECK_V1"):
        if str(os.environ.get(key, "1")).strip().lower() in ("0", "false", "off", "no", ""):
            return False
    return True


def sha256_file(path) -> str:
    ep = os.path.expanduser(str(path).strip())
    try:
        if not ep or not os.path.isfile(ep):
            return "missing"
        if os.path.getsize(ep) > MAX_SHA_BYTES:
            return "too_large"
        h = hashlib.sha256()
        with open(ep, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception as exc:  # noqa: BLE001
        return "error:" + type(exc).__name__


def _norm_sha(v: Any) -> str:
    s = str(v or "").strip().lower()
    return s.split(":", 1)[1] if s.startswith("sha256:") else s


def receipt_file_sha_evidence(receipt: Dict[str, Any]) -> Tuple[Dict[str, str], str]:
    """영수증에서 (경로→기대 sha) 와 출처를 꺼낸다. 없으면 ({}, '')."""
    if not isinstance(receipt, dict):
        return {}, ""
    v = receipt.get("verify") if isinstance(receipt.get("verify"), dict) else {}
    th = v.get("target_hashes")
    if isinstance(th, dict) and th:
        return {str(k): _norm_sha(x) for k, x in th.items() if str(k).strip()}, "verify.target_hashes"
    fs = receipt.get("files_sha256")
    if isinstance(fs, dict) and fs:
        return {str(k): _norm_sha(x) for k, x in fs.items() if str(k).strip()}, "files_sha256"
    return {}, ""


def verify_receipt_file_shas(receipt: Dict[str, Any], max_bytes: int = MAX_SHA_BYTES) -> Dict[str, Any]:
    """완료 이동 전 현재 파일 sha 재검증.

    반환 {"ok": bool, "reason": str, "mismatches": [...], "checked": int, "source": str}
      ok=True  : 모든 기대 sha 가 지금 파일과 일치
      ok=False : 증거 없음 / 파일 없음 / 내용 바뀜 / 너무 큼(재검증 불가) / 롤백 플래그
    """
    if not flag_on():
        return {"ok": True, "reason": "flag_off_rollback", "mismatches": [], "checked": 0, "source": "flag_off"}
    expect, source = receipt_file_sha_evidence(receipt)
    if not expect:
        return {"ok": False, "reason": "no_file_sha_evidence", "mismatches": ["<none>"], "checked": 0, "source": ""}
    mismatches = []
    for raw_path, want in sorted(expect.items()):
        p = Path(os.path.expanduser(raw_path))
        if not p.is_absolute():
            mismatches.append("RELATIVE:" + raw_path)
            continue
        if not p.exists() or not p.is_file():
            mismatches.append("MISSING:" + raw_path)
            continue
        try:
            if p.stat().st_size > max_bytes:
                mismatches.append("TOO_LARGE:" + raw_path)
                continue
        except OSError:
            mismatches.append("STAT_ERROR:" + raw_path)
            continue
        actual = sha256_file(p)
        if actual != want:
            mismatches.append("CHANGED:%s:%s->%s" % (raw_path, want[:8], str(actual)[:8]))
    return {"ok": len(mismatches) == 0,
            "reason": "ok" if not mismatches else "sha_mismatch_after_verify",
            "mismatches": mismatches, "checked": len(expect), "source": source}


def _selftest() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "t.py"
        f.write_text("ok = True\n", encoding="utf-8")
        sha = sha256_file(f)
        r = verify_receipt_file_shas({"verify": {"target_hashes": {str(f): sha}}})
        assert r["ok"] is True and r["source"] == "verify.target_hashes" and r["checked"] == 1
        f.write_text("ok = False\n", encoding="utf-8")
        r = verify_receipt_file_shas({"verify": {"target_hashes": {str(f): sha}}})
        assert r["ok"] is False and r["reason"] == "sha_mismatch_after_verify" and r["mismatches"][0].startswith("CHANGED:")
        # files_sha256 출처(두 번째 우선순위)
        sha2 = sha256_file(f)
        r = verify_receipt_file_shas({"files_sha256": {str(f): "sha256:" + sha2}})
        assert r["ok"] is True and r["source"] == "files_sha256"
        # 증거 없음 → 보류
        assert verify_receipt_file_shas({})["reason"] == "no_file_sha_evidence"
        assert verify_receipt_file_shas({"input_rev": "sha256:" + "0" * 64})["ok"] is False
        # 파일 없음 / 상대경로
        assert verify_receipt_file_shas({"files_sha256": {str(Path(td) / "none.py"): "0" * 64}})["mismatches"][0].startswith("MISSING:")
        assert verify_receipt_file_shas({"files_sha256": {"rel.py": "0" * 64}})["mismatches"][0].startswith("RELATIVE:")
    # 롤백
    os.environ[FLAG] = "0"
    try:
        assert verify_receipt_file_shas({})["ok"] is True
    finally:
        os.environ.pop(FLAG, None)
    print("SELFTEST_OK exit_sha_guard")
    return 0


def _main(argv) -> int:
    if "--selftest" in argv:
        return _selftest()
    if "--receipt" in argv:
        p = os.path.expanduser(argv[argv.index("--receipt") + 1])
        with open(p, encoding="utf-8") as fh:
            rec = json.load(fh)
        res = verify_receipt_file_shas(rec)
        print(json.dumps(res, ensure_ascii=False, indent=1) if "--json" in argv
              else "[exit-sha %s] %s · %s · 확인 %d개 %s" % ("PASS" if res["ok"] else "HOLD", rec.get("ticket"),
                                                           res["reason"], res["checked"], res["source"]))
        return 0 if res["ok"] else 1
    print("Usage: exit_sha_guard.py --selftest | --receipt <run_*.json> [--json]")
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
