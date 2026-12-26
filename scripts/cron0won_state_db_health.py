#!/usr/bin/env python3
"""0원 크론 래퍼: state.db health check (원 잡 ef499e9873ab, 2시간마다).

목적
- Hermes 크론을 no_agent(스크립트만 실행)로 돌려 LLM 호출 12회/일을 0원으로 만든다.
- 원 프롬프트가 돌던 6개 프로필을 그대로 검사한다:
  supervisor_bot, jiwoo_hermes_bot, jiwoo_investing_bot,
  hermes_gpt3_bot, hermes_gpt4_bot, hermes_gpt12_bot.

동작(실측 2026-12-26)
- 활성 프로필 3곳은 state.db 가 있어 `state_db_health_check.py <profile>` 를 실행한다.
- hermes_gpt3/gpt4/gpt12 는 12-25 NAS 아카이브 후 프로필/DB 가 없다 → SKIP(레거시)로 기록.
  단, 한 번 PASS 였던 프로필이 사라지면(기준선에 있음) FAIL 로 잡는다.
- 정상(PASS/SKIP)이면 stdout 을 비워 Hermes 의 'empty stdout = silent' 규칙으로 조용히 성공한다.
  로그 파일에는 "All profiles PASS" 문구를 남긴다.
- FAIL 이 있으면 FAIL 줄만 stdout 으로 내고 exit 1 → Hermes 가 경고한다.

롤백: jobs.json.bak_noagent4_261226 복원(또는 `hermes -p default cron edit ef499e9873ab --agent`)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS = HERMES / "scripts"
STATE = HERMES / "state" / "cron0won_state_db_baseline.json"
LOG = HERMES / "logs" / "cron0won_state_db_health.log"
CHECKER = SCRIPTS / "state_db_health_check.py"

PROFILES = [
    "supervisor_bot",
    "jiwoo_hermes_bot",
    "jiwoo_investing_bot",
    "hermes_gpt3_bot",
    "hermes_gpt4_bot",
    "hermes_gpt12_bot",
]


def _load_baseline() -> set[str]:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return set(data.get("healthy_profiles") or [])
    except Exception:
        return set()


def _save_baseline(healthy: list[str]) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "healthy_profiles": healthy,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        os.replace(tmp, STATE)
    except Exception:
        pass


def _log(lines: list[str]) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] " + " | ".join(lines) + "\n")
        # 로그가 너무 커지지 않게 최근 400줄만 유지
        tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
        LOG.write_text("\n".join(tail) + "\n", encoding="utf-8")
    except Exception:
        pass


def check_profile(profile: str, timeout: int = 40) -> tuple[str, str]:
    """Return (status, detail). status in PASS / FAIL / SKIP."""
    db = HERMES / "profiles" / profile / "state.db"
    if not db.exists():
        return "SKIP", f"state.db 없음({profile} 레거시/비활성)"
    try:
        proc = subprocess.run(
            [sys.executable, str(CHECKER), profile],
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "HERMES_HOME": str(HERMES)},
        )
    except subprocess.TimeoutExpired:
        return "FAIL", f"FAIL|{profile}|state.db|CHECKER_TIMEOUT({timeout}s)"
    except Exception as exc:  # noqa: BLE001
        return "FAIL", f"FAIL|{profile}|state.db|CHECKER_ERROR: {exc}"
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode == 0 and out.startswith("PASS|"):
        return "PASS", out
    first = out.splitlines()[0] if out else (err.splitlines()[0] if err else f"rc={proc.returncode}")
    return "FAIL", first if first.startswith("FAIL|") else f"FAIL|{profile}|state.db|{first}"


def main() -> int:
    baseline = _load_baseline()
    results: list[tuple[str, str, str]] = []
    for profile in PROFILES:
        status, detail = check_profile(profile)
        # 기준선에 있던(전에 PASS 였던) 프로필의 DB 가 사라졌다면 진짜 FAIL
        if status == "SKIP" and profile in baseline:
            status, detail = "FAIL", f"FAIL|{profile}|state.db|MISSING: {HERMES / 'profiles' / profile / 'state.db'} (직전 PASS 프로필)"
        results.append((profile, status, detail))

    fails = [r for r in results if r[1] == "FAIL"]
    passes = [r[0] for r in results if r[1] == "PASS"]
    skips = [r[0] for r in results if r[1] == "SKIP"]
    _save_baseline(passes)

    summary = f"PASS={len(passes)} SKIP={len(skips)} FAIL={len(fails)}"
    if skips:
        summary += f" skip=[{','.join(skips)}]"
    if fails:
        _log([f"FAIL {summary}"] + [d for _, _, d in fails])
        for _, _, detail in fails:
            print(detail)
        return 1

    _log(["All profiles PASS", summary] + [d for _, _, d in results if d.startswith("PASS|")])
    # 정상이면 아무것도 출력하지 않는다 → Hermes no_agent 'silent success'
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL|state_db_wrapper|unexpected: {exc}")
        sys.exit(1)
