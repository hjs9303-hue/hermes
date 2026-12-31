#!/usr/bin/env python3
"""R-12 래칫 기준선 상향 APPROVAL_ID 발급기 (제안 1005 · 티켓 261231-82).

배경: zr_modules/zr_queue_pulse_boost_a.py 의 ratchet_apply_guarded(R-12) 는
state/complexity_ratchet_accept.json 에
  {"<키>": {"value": N, "approval_id": "APPROVAL_ID=<ID>", "reason": "...", "expires_at": "..."}}
형식의 승인만 받는데, APPROVAL_ID 를 발급하는 곳이 없어 기준선 상향이 영원히 거부됐다.

원칙(총괄팀 승인 조건 · 제안 1005):
- 새 저장소를 만들지 않는다. 기존 결정 기록(제안함/_결재검토상태.json 의 approve/caution 판정)의
  키를 APPROVAL_ID 로 재사용한다.
- 자동 스캔과 기안자 본인은 자기 승인할 수 없다(drafter == 승인자 거부).
- 승인자는 총괄팀/사용자 계열만(또는 그 결정 기록의 reviewer).
- 사유(reason) 필수.
- 발급 내역은 state/ratchet_approvals.jsonl 에 append(감사용).

사용:
  python3 ratchet_approve.py issue --key scripts_py --value 637 \
      --reason "5년 구조 계층화로 scripts/*.py 가 늘어 기준선 상향 승인" \
      --decision-id 2026-12-30_keyring_3_2_ratchet_APPROVAL_ID_발급경로_없음_scripts_py_증가_막힘.md
  python3 ratchet_approve.py list
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get("HERMES_STATE_DIR") or (HOME / ".hermes/state"))
QUEUE = Path(os.environ.get("HERMES_QUEUE_DIR") or (HOME / ".hermes/local_queue/백로그_큐"))
ACCEPT_P = STATE / "complexity_ratchet_accept.json"
DECISIONS_P = QUEUE / "제안함/_결재검토상태.json"
AUDIT_P = STATE / "ratchet_approvals.jsonl"

# 승인 가능한 이름(총괄팀·사용자 계열). 결정 기록의 reviewer 가 이 목록에 있으면 통과.
APPROVER_ALLOW = ("총괄팀", "총괄", "지우", "사용자", "user", "muse_2", "뮤즈2", "muse")
# 자기 승인 금지: 자동 스캔·기안 계열 이름은 승인자로 못 쓴다.
SELF_APPROVE_DENY = ("auto", "scan", "자동", "keyring", "keyring_3", "keyring_3_1", "keyring_3_2",
                     "pickle", "gemini", "codex")


def _load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _is_self(name: str) -> bool:
    n = (name or "").strip().lower()
    if not n:
        return True
    return any(n == d or n.startswith(d + "_") or n == d for d in SELF_APPROVE_DENY) and not any(
        a.lower() in n for a in ("총괄", "지우", "사용자", "muse", "뮤즈"))


def _decision_record(decision_id: str):
    """기존 결정 기록에서 decision_id 항목을 찾는다. (entry, err)"""
    d = _load(DECISIONS_P, None)
    if not isinstance(d, dict):
        return None, "결정 기록 파일을 읽지 못했습니다: %s" % DECISIONS_P
    ent = d.get(decision_id)
    if ent is None:
        # 파일명 stem 으로도 찾아 본다
        for k, v in d.items():
            if k == decision_id or k.startswith(decision_id):
                ent, decision_id = v, k
                break
    if ent is None:
        return None, "결정 기록에 없는 decision-id 입니다: %s" % decision_id
    verdict = ""
    reviewer = ""
    if isinstance(ent, dict):
        verdict = str((ent.get("coord") or {}).get("verdict") or ent.get("verdict") or "")
        reviewer = str((ent.get("coord") or {}).get("reviewer") or ent.get("reviewer") or "")
    if verdict not in ("approve", "caution"):
        return None, "결정 기록의 판정이 approve/caution 이 아닙니다(verdict=%r)" % verdict
    return {"id": decision_id, "entry": ent, "verdict": verdict, "reviewer": reviewer}, ""


def issue(key: str, value: int, reason: str, decision_id: str, decided_by: str = "",
          expires_at: str = "", dry_run: bool = False):
    if not key or value is None or int(value) < 0:
        return 1, {"ok": False, "error": "key/value 필수"}
    reason = (reason or "").strip()
    if not reason:
        return 1, {"ok": False, "error": "reason(사유) 필수"}
    rec, err = _decision_record(decision_id)
    if err:
        return 1, {"ok": False, "error": err}
    drafter = ""
    if isinstance(rec["entry"], dict):
        drafter = str(rec["entry"].get("drafter") or "")
    who = (decided_by or rec["reviewer"] or "").strip()
    if not who:
        return 1, {"ok": False, "error": "승인자(decided_by)를 알 수 없습니다"}
    if _is_self(who):
        return 1, {"ok": False, "error": "자기 승인 금지: 승인자 %r 는 자동 스캔·기안 계열입니다" % who}
    if drafter and who == drafter:
        return 1, {"ok": False, "error": "자기 승인 금지: 기안자 %r == 승인자" % drafter}
    if not any(a.lower() in who.lower() for a in APPROVER_ALLOW):
        return 1, {"ok": False, "error": "승인 권한 없음: %r (총괄팀/사용자 결정만)" % who}

    aid = "APPROVAL_ID=%s" % rec["id"]
    ent = {
        "value": int(value),
        "approval_id": aid,
        "reason": reason,
        "issued_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "issued_by": who,
        "decision_ref": rec["id"],
        "decision_verdict": rec["verdict"],
    }
    if expires_at:
        ent["expires_at"] = expires_at
    if dry_run:
        return 0, {"ok": True, "dry_run": True, "key": key, "entry": ent}
    acc = _load(ACCEPT_P, {})
    if not isinstance(acc, dict):
        acc = {}
    acc[key] = ent
    ACCEPT_P.write_text(json.dumps(acc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        with open(AUDIT_P, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "key": key, **ent}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return 0, {"ok": True, "key": key, "approval_id": aid, "entry": ent}


def main(argv=None):
    ap = argparse.ArgumentParser(description="R-12 ratchet APPROVAL_ID 발급기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("issue")
    p.add_argument("--key", required=True)
    p.add_argument("--value", required=True, type=int)
    p.add_argument("--reason", required=True)
    p.add_argument("--decision-id", required=True)
    p.add_argument("--decided-by", default="")
    p.add_argument("--expires-at", default="")
    p.add_argument("--dry-run", action="store_true")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "issue":
        rc, out = issue(a.key, a.value, a.reason, a.decision_id, a.decided_by, a.expires_at, a.dry_run)
        print(json.dumps(out, ensure_ascii=False))
        return rc
    print(json.dumps(_load(ACCEPT_P, {}), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
