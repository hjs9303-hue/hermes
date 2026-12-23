def _update_morning_briefing_schedule(briefing_time: str) -> dict:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", briefing_time):
        raise ValueError("브리핑 시간은 00:00부터 23:59 사이여야 합니다.")
    hour, minute = briefing_time.split(":")
    expression = f"{int(minute)} {int(hour)} * * *"
    worker = HERMES_HOME / "hermes-agent" / ".venv" / "bin" / "python"
    if not worker.exists():
        raise RuntimeError("정기 작업 설정 도구를 찾을 수 없습니다.")
    script = """
import json
import sys
from cron.jobs import update_job, use_cron_store
profile_home, job_id, expression = sys.argv[1:]
schedule = {"kind": "cron", "expr": expression, "display": expression}
with use_cron_store(profile_home):
    job = update_job(job_id, {"schedule": schedule, "schedule_display": expression})
if not job:
    raise SystemExit("morning briefing job not found")
print(json.dumps({"schedule": job["schedule"], "next_run_at": job.get("next_run_at")}))
"""
    completed = subprocess.run(
        [str(worker), "-c", script, str(_INVESTING_PROFILE_HOME), _MORNING_BRIEFING_JOB_ID, expression],
        cwd=HERMES_HOME / "hermes-agent",
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "정기 작업 설정 갱신 실패").strip()
        raise RuntimeError(detail[:300])
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("정기 작업 설정 결과를 확인하지 못했습니다.") from exc
    if result.get("schedule", {}).get("expr") != expression or not result.get("next_run_at"):
        raise RuntimeError("정기 작업 다음 실행 시각을 확인하지 못했습니다.")
    return result


