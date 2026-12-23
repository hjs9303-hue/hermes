"""`/status` / `/상태` command handler — read-only Hermes status summary.

Design:
- Read-only. No queue, worker, scheduler, retry, recovery, state mutation.
- Uses existing canonical sources only:
  - systemd service status
  - canonical news_queue database counts
  - runtime/jobs/BATCH-ITEMS-*.json summaries (fallback only)
  - dashboard latest.json / telegram health check result
  - incident evidence and existing handoff manifest
- Returns immediately. No heavy scans. No locks.
- Failures/unknowns are reported as "확인 불가", never as operational failures.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from services.runtime.experience_layer import estimate_queue, operational_verdict


HOME = Path.home() / ".hermes"
JOBS_DIR = HOME / "runtime" / "jobs"
DASHBOARD_LATEST = HOME / "services" / "runtime" / "dashboard" / "data" / "latest.json"
HEALTH_STATUS = HOME / "profiles" / "supervisor_bot" / "telegram_health_status.json"
SERVICES = [
    ("hermes-gateway", "hermes-gateway.service"),
    ("dashboard", "hermes-dashboard-web.service"),
    ("llm-proxy", "hermes-llm-proxy.service"),
    ("news-collector", "hermes-news-collector.service"),
    ("news-consumer", "hermes-news-consumer.service"),
    ("pipeline-meta-loop", "hermes-pipeline-meta-loop.service"),
    ("postgres", "hermes-postgres.service"),
]
GATEWAY_PROFILES = {
    "jiwoo_hermes_bot",
    "jiwoo_investing_bot",
    "hermes_gpt3_bot",
    "hermes_gpt4_bot",
    "hermes_gpt12_bot",
    "supervisor_bot",
    "dispatch_bot",
}


def _proxy_health_text() -> str:
    """Expose live proxy capacity without exposing API keys."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=2) as response:
            data = json.load(response)
        nvidia = data.get("nvidia", {})
        if not nvidia.get("healthy"):
            return "LLM 프록시: WARNING · NVIDIA 사용 불가"
        return (
            "LLM 키: "
            f"등록 {int(nvidia.get('keys', 0) or 0)}개 · "
            f"사용 중 {int(nvidia.get('in_flight', 0) or 0)}개 · "
            f"쿨다운 {int(nvidia.get('keys_in_cooldown', 0) or 0)}개"
        )
    except Exception:
        return "LLM 프록시: 확인 불가"


def _svc_status(name: str, unit: str) -> tuple[str, str]:
    try:
        p = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True, text=True, timeout=5,
        )
        out = (p.stdout or "").strip()
        if p.returncode == 0 and out == "active":
            return "🟢", name
        return "🔴", name
    except Exception:
        return "⚪", name


def _service_block() -> tuple[str, int]:
    lines = []
    active_count = 0
    for label, unit in SERVICES:
        icon, _ = _svc_status(label, unit)
        if "🟢" in icon:
            active_count += 1
        lines.append(f"{icon} {label}")
    return "\n".join(lines), active_count


def _gateway_runtime_block() -> tuple[str, bool]:
    """Measure the canonical multiplex Gateway, not documentation or old units."""
    try:
        active = subprocess.run(
            ["systemctl", "--user", "is-active", "hermes-gateway.service"],
            capture_output=True, text=True, timeout=3,
        ).returncode == 0
        main_pid = subprocess.run(
            ["systemctl", "--user", "show", "hermes-gateway.service", "-p", "MainPID", "--value"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
        if not active or not main_pid.isdigit() or main_pid == "0":
            return "🔴 Gateway: 중지 또는 PID 확인 불가\n워커: 0/7", False

        proc = subprocess.run(
            ["ps", "--ppid", main_pid, "-o", "args="],
            capture_output=True, text=True, timeout=3,
        )
        found = set()
        for line in proc.stdout.splitlines():
            match = re.search(r"--profile\s+(\S+)\s+gateway\s+run", line)
            if match:
                found.add(match.group(1))
        missing = sorted(GATEWAY_PROFILES - found)
        extra = sorted(found - GATEWAY_PROFILES)
        runtime_ok = active and found == GATEWAY_PROFILES
        started = subprocess.run(
            ["systemctl", "--user", "show", "hermes-gateway.service", "-p", "ActiveEnterTimestamp", "--value"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
        lines = [
            f"{'🟢' if active else '🔴'} Gateway: {'active' if active else 'inactive'}",
            f"워커: {len(found)}/7 {'정상' if runtime_ok else '불일치'}",
        ]
        if started:
            lines.append(f"Gateway 시작: {started}")
        if missing:
            lines.append("누락: " + ", ".join(missing))
        if extra:
            lines.append("예상 외: " + ", ".join(extra))

        log_paths = [HOME / "runtime" / "logs" / profile / "worker_stdout.log" for profile in found]
        existing = [path for path in log_paths if path.exists()]
        if existing:
            latest = max(existing, key=lambda path: path.stat().st_mtime)
            stamp = datetime.fromtimestamp(latest.stat().st_mtime).astimezone().strftime("%m-%d %H:%M:%S")
            lines.append(f"최근 워커 로그: {stamp}")
        lines.append("실제 Telegram 응답: 별도 검증 필요")
        return "\n".join(lines), runtime_ok
    except (OSError, subprocess.SubprocessError):
        return "🔴 Gateway 운영 상태: 확인 불가\n워커: 확인 불가/7", False


def _load_json(path: Path) -> Optional[dict]:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def _batch_summary() -> tuple[str, int, int, int]:
    """Light summary: count by status from BATCH-ITEMS files.
    Avoids full scan by reading only what is needed.
    """
    if not JOBS_DIR.exists():
        return "정보 없음", 0, 0, 0
    files = sorted(JOBS_DIR.glob("BATCH-ITEMS-*.json"))
    total_pending = total_done = total_failed = 0
    # Cap read count to keep this light; summary is approximate.
    for f in files[-20:]:
        data = _load_json(f)
        if not data:
            continue
        items = data.get("items", [])
        counts: dict[str, int] = {}
        for it in items:
            st = it.get("status", "?")
            counts[st] = counts.get(st, 0) + 1
        total_pending += counts.get("대기", 0) + counts.get("처리중", 0)
        total_done += counts.get("완료", 0)
        total_failed += counts.get("실패", 0)
    if not files:
        return "정보 없음", 0, 0, 0
    label = "있음" if total_pending + total_failed > 0 else "없음"
    return label, total_pending, total_done, total_failed


def _health_block() -> str:
    data = _load_json(DASHBOARD_LATEST)
    if not data:
        return "상태점수: 확인 불가"
    health = data.get("health", {})
    score = health.get("score")
    status = health.get("status", "UNKNOWN")
    if score is None or status == "UNKNOWN":
        return "상태점수: 확인 불가"
    return f"상태점수: {score} ({status})"


def _telegram_evidence_block() -> str:
    """Report freshness of Telegram health evidence without calling Telegram."""
    data = _load_json(HEALTH_STATUS)
    if not data:
        return "Telegram API 근거: 확인 불가"
    checks = data.get("checks", {})
    api_ok = checks.get("bot_apis", {}).get("status") == "PASS"
    raw_ts = data.get("ts")
    if not raw_ts:
        return "Telegram API 근거: 시각 없음"
    try:
        stamp = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        age = max(0, int((datetime.now(timezone.utc) - stamp).total_seconds()))
    except ValueError:
        return "Telegram API 근거: 시각 형식 오류"
    if api_ok and age <= 900:
        return f"Telegram API 근거: 🟢 정상 · {age}초 전"
    if api_ok:
        return f"Telegram API 근거: 🟡 만료 · {age // 3600}시간 전"
    return f"Telegram API 근거: 🔴 실패 · {age}초 전"


def _latest_incident() -> tuple[Path, dict] | None:
    incident_dir = HOME / "runtime" / "incidents"
    if not incident_dir.exists():
        return None
    candidates = sorted(
        incident_dir.glob("first-failure-*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in candidates[:5]:
        data = _load_json(path)
        if data:
            return path, data
    return None


def _recent_anomaly() -> str:
    data = _load_json(HEALTH_STATUS)
    if not data:
        return "확인 불가"
    checks = data.get("checks", {})
    failed = [k for k, v in checks.items() if v.get("status") == "FAIL"]
    if failed:
        return f"텔레그램 건강체크 실패: {', '.join(failed)}"
    if _latest_incident() is not None:
        return "incident evidence 있음"
    return "없음"


def _db_env() -> dict[str, str]:
    path = HOME / "runtime" / "config" / "db5434.env"
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _news_queue_counts() -> dict[str, int] | None:
    """Read the canonical news queue without mutating it."""
    if not shutil.which("psql"):
        return None
    env = _db_env()
    required = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    if any(not env.get(key) for key in required):
        return None
    try:
        result = subprocess.run(
            ["psql", "-h", env["DB_HOST"], "-p", env["DB_PORT"],
             "-U", env["DB_USER"], "-d", env["DB_NAME"], "-At", "-c",
             "SELECT status, count(*) FROM news_queue GROUP BY status ORDER BY status"],
            env={**os.environ, "PGPASSWORD": env["DB_PASSWORD"]},
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0:
            return None
        counts: dict[str, int] = {}
        for line in result.stdout.splitlines():
            if "|" in line:
                status, count = line.split("|", 1)
                counts[status] = int(count)
        return counts
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _news_queue_throughput_per_hour() -> int:
    """Read recent completion throughput without mutating the queue."""
    if not shutil.which("psql"):
        return 0
    env = _db_env()
    required = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    if any(not env.get(key) for key in required):
        return 0
    try:
        result = subprocess.run(
            ["psql", "-h", env["DB_HOST"], "-p", env["DB_PORT"], "-U", env["DB_USER"],
             "-d", env["DB_NAME"], "-At", "-c",
             "SELECT count(*) FROM news_queue WHERE status='COMPLETED' AND completed_at >= now() - interval '1 hour'"],
            env={**os.environ, "PGPASSWORD": env["DB_PASSWORD"]},
            capture_output=True, text=True, timeout=5,
        )
        return max(0, int((result.stdout or "0").strip() or 0)) if result.returncode == 0 else 0
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0


def _news_queue_failure_rate() -> str:
    """Return the recent terminal failure ratio for the ETA warning."""
    if not shutil.which("psql"):
        return "확인 불가"
    env = _db_env()
    required = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    if any(not env.get(key) for key in required):
        return "확인 불가"
    try:
        result = subprocess.run(
            ["psql", "-h", env["DB_HOST"], "-p", env["DB_PORT"], "-U", env["DB_USER"],
             "-d", env["DB_NAME"], "-At", "-c",
             "SELECT count(*) FILTER (WHERE status='COMPLETED'), count(*) FILTER (WHERE status='FAILED') FROM news_queue WHERE processed_at >= now() - interval '1 hour'"],
            env={**os.environ, "PGPASSWORD": env["DB_PASSWORD"]},
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0:
            return "확인 불가"
        completed, failed = (int(value) for value in result.stdout.strip().split("|", 1))
        total = completed + failed
        return f"{failed / total * 100:.1f}%" if total else "0.0%"
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "확인 불가"


def build_queue_status_text(counts: dict[str, int] | None = None) -> str:
    if counts is None:
        counts = _news_queue_counts()
    if counts is None:
        return "📰 뉴스 queue: 확인 불가"
    pending = counts.get("PENDING", 0)
    retry = counts.get("RETRY", 0)
    processing = counts.get("PROCESSING", 0)
    completed = counts.get("COMPLETED", 0)
    failed = counts.get("FAILED", 0)
    failed_final = counts.get("FAILED_FINAL", 0)
    state = "정상 처리 중" if pending < 1000 and retry < 100 else "처리 지연"
    throughput = _news_queue_throughput_per_hour()
    estimate = estimate_queue(counts, throughput)
    failure_rate = _news_queue_failure_rate()
    return (
        f"📰 뉴스 queue: {state}\n"
        f"대기 {pending:,} · 재시도 {retry:,} · 처리중 {processing:,}\n"
        f"완료 {completed:,} · 실패 {failed:,} · 종결 {failed_final:,}\n"
        f"예상 대기시간: {estimate.label} · 최근 처리량: {throughput:,}/시간 · 최근 실패율: {failure_rate}"
    )


def build_handoff_text(profile: str = "jiwoo_hermes_bot") -> str:
    path = HOME / "runtime" / "continuity" / profile / "handoff.json"
    data = _load_json(path)
    if not data:
        return "🔁 세션 인계: 아직 생성된 handoff가 없습니다."
    blocked = data.get("blocked_items") or []
    actions = data.get("next_actions") or []
    lines = [
        "🔁 다음 세션 인계 요약",
        f"생성 시각: {data.get('generated_at', '확인 불가')}",
        f"상태: {'주의 필요' if blocked else '정상'}",
    ]
    if blocked:
        lines.append("차단 항목: " + "; ".join(str(item) for item in blocked[:3]))
    if actions:
        lines.append("다음 작업: " + str(actions[0]))
    return "\n".join(lines)


def build_incident_text() -> str:
    incident = _latest_incident()
    if incident is not None:
        path, data = incident
        first = data.get("first_failure")
        if isinstance(first, dict) and not first.get("found"):
            raw = "first-failure 원문 미포착 (증거 공백)"
        else:
            raw = str(first or data.get("error", data.get("classification", data.get("signature", "알 수 없음"))))
        return (
            "🚨 최근 장애 원인\n"
            f"서비스: {data.get('unit', path.stem)}\n"
            f"원인: {raw[:500]}\n"
            f"분류: {data.get('classification', '미분류')}\n"
            f"증거: {path.relative_to(HOME)}"
        )
    return "🚨 최근 장애 원인: 확인된 first-failure 증거 없음"


def build_investment_meta(source: str, status: str = "실시간") -> str:
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M KST")
    return f"\n\n📌 데이터 메타: {status} · 출처 {source} · 기준시각 {now}"


def build_status_text() -> str:
    svc_text, active_count = _service_block()
    gateway_text, gateway_ok = _gateway_runtime_block()
    queue_counts = _news_queue_counts()
    queue_delayed = False
    if queue_counts is not None:
        pending = queue_counts.get("PENDING", 0) + queue_counts.get("RETRY", 0) + queue_counts.get("PROCESSING", 0)
        done = queue_counts.get("COMPLETED", 0)
        failed = queue_counts.get("FAILED", 0)
        queue_delayed = queue_counts.get("PENDING", 0) >= 1000 or queue_counts.get("RETRY", 0) >= 100
    else:
        _job_label, pending, done, failed = _batch_summary()
    health_text = _health_block()
    proxy_text = _proxy_health_text()
    anomaly = _recent_anomaly()

    total_svc = len(SERVICES)
    reasons = []
    if queue_delayed:
        reasons.append("뉴스 큐 지연")
    if failed:
        reasons.append(f"실패 {failed}건")
    if active_count < total_svc:
        reasons.append(f"부가 서비스 {total_svc - active_count}개 비활성")
    if gateway_ok and not reasons:
        overall = "🟢 Hermes 런타임 정상"
    elif gateway_ok:
        overall = "🟡 Gateway 정상 · " + " · ".join(reasons)
    elif active_count >= total_svc:
        overall = "🟡 Hermes 주의"
    else:
        overall = "🔴 Hermes 이상"

    telegram_ok = "PASS" in health_text and "확인 불가" not in health_text
    verdict, verdict_label = operational_verdict(
        gateway_ok=gateway_ok,
        services_ok=active_count >= total_svc,
        telegram_ok=telegram_ok,
        queue_delayed=queue_delayed,
    )

    lines = [
        overall,
        f"실제 운영 판정: {verdict} · {verdict_label}",
        f"서비스 {active_count}/{total_svc} 실행 중",
        f"작업 {pending}건 대기/처리",
        f"실패 {failed}건",
        ("주의 원인: " + " · ".join(reasons)) if reasons else "주의 원인: 없음",
        "복구 정보는 incident evidence에서 확인",
        f"최근 이상: {anomaly}",
        health_text,
        proxy_text,
        "",
        "🧭 실제 운영 상태",
        gateway_text,
        _telegram_evidence_block(),
        build_queue_status_text(queue_counts),
        "",
        svc_text,
        "",
    ]
    return "\n".join(lines)


def handle_status(command: str = "/status") -> str:
    if command not in ("/status", "/상태"):
        return "지원되지 않는 명령입니다."
    return build_status_text()


if __name__ == "__main__":
    print(handle_status())
