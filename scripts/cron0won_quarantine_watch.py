#!/usr/bin/env python3
"""0원 크론 래퍼: quarantine lifecycle watch (원 잡 jiwoo_quarantine_lifecycle_20260806, 매일 04:30).

목적
- Hermes 크론을 no_agent(스크립트만 실행)로 돌려 하루 1회 LLM 호출을 0원으로 만든다.
- 삭제·이동은 하지 않는다(dry-run 읽기 전용). 승인이 필요한 상태(approval_required)만 알린다.

실측(2026-12-26)
- 원 스크립트 `quarantine_delete_watch.py` 는 manifest.json 에서 `timestamp` 키를 찾지만
  실제 매니페스트 키는 `quarantined_at`(ISO, 2026-08-26) → 항상 `timestamp_missing` 을 출력한다.
- 래퍼는 원 스크립트를 그대로 돌려 출력을 보존하고, timestamp 가 없으면 manifest 의
  quarantined_at 으로 나이를 다시 계산해 pending_observation / approval_required 를 판정한다.
- pending_observation(30일 미만, 정상 관찰)이면 stdout 을 비워 조용히 성공한다.
- approval_required 또는 스크립트 오류/매니페스트 이상이면 한글 요약을 stdout 으로 내고,
  승인이 필요한 상태는 exit 0(경고 아님, '조치 필요' 보고), 스크립트 실패는 exit 1.

롤백: jobs.json.bak_noagent4_261226 복원(또는 `hermes -p default cron edit jiwoo_quarantine_lifecycle_20260806 --agent`)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS = HERMES / "scripts"
MANIFEST = HERMES / "runtime" / "quarantine" / "manifest.json"
LOG = HERMES / "logs" / "cron0won_quarantine_watch.log"
SCRIPT = SCRIPTS / "quarantine_delete_watch.py"
TTL_DAYS = 30.0


def _log(text: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {text}\n")
        tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
        LOG.write_text("\n".join(tail) + "\n", encoding="utf-8")
    except Exception:
        pass


def _age_days_from_manifest() -> tuple[float | None, str]:
    """manifest.json 의 quarantined_at(또는 timestamp)으로 격리 경과일을 계산한다."""
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, f"manifest 읽기 실패: {exc}"
    raw = data.get("quarantined_at") or data.get("timestamp")
    if not raw:
        return None, "quarantined_at/timestamp 키 없음"
    try:
        if "T" in str(raw):
            dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.strptime(str(raw), "%Y%m%d_%H%M%S").astimezone()
        now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
        return (now - dt).total_seconds() / 86400.0, str(raw)
    except Exception as exc:  # noqa: BLE001
        return None, f"시각 파싱 실패({raw!r}): {exc}"


def main() -> int:
    try:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)],
            capture_output=True,
            text=True,
            timeout=60,
            env={**os.environ, "HERMES_HOME": str(HERMES)},
        )
    except Exception as exc:  # noqa: BLE001
        _log(f"script_error={exc}")
        print(f"quarantine_watch 실패: 원 스크립트 실행 오류 {exc}")
        return 1

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        _log(f"script_rc={proc.returncode} out={out!r} err={err!r}")
        print(f"quarantine_watch 실패: quarantine_delete_watch.py rc={proc.returncode} {out or err}")
        return 1

    status = "unknown"
    age_line = ""
    for line in out.splitlines():
        if line.startswith("quarantine_delete="):
            status = line.split("=", 1)[1].strip()
        if line.startswith("quarantine_age_days="):
            age_line = line

    drift = ""
    if status == "timestamp_missing":
        age, raw = _age_days_from_manifest()
        if age is None:
            _log(f"timestamp_missing; {raw}")
            print(f"quarantine lifecycle watch: 매니페스트 시각 이상 — {raw}")
            return 1
        status = "approval_required" if age >= TTL_DAYS else "pending_observation"
        age_line = f"quarantine_age_days={age:.2f}"
        drift = " (원 스크립트 timestamp 키 없음 → 래퍼가 manifest.quarantined_at 로 계산)"

    if status == "pending_observation":
        _log(f"OK {status} {age_line}{drift}")
        return 0  # 정상 관찰 → 조용히 성공

    if status == "approval_required":
        msg = [
            f"quarantine_delete= approval_required",
            age_line or "quarantine_age_days=?",
            f"기준 {TTL_DAYS:.0f}일 경과 — 격리 삭제는 지우 님 승인 후에만 진행(이 잡은 삭제하지 않음){drift}".strip(),
        ]
        _log("ALERT " + " | ".join(msg))
        print("\n".join(msg))
        return 0

    _log(f"unexpected status={status!r} out={out!r}")
    print(f"quarantine lifecycle watch: 예상 밖 출력 — {out or '(빈 출력)'}")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"quarantine_watch 실패: 예기치 않은 오류 {exc}")
        sys.exit(1)
