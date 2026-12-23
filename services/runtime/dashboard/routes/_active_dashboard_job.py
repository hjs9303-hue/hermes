def _active_dashboard_job(action: str, params: dict) -> dict | None:
    with _JOBS_LOCK:
        for job in _ACTIVE_JOBS.values():
            if (job.get("status") == "running" and job.get("action") == action
                    and job.get("params") == params):
                return dict(job)
    return None


