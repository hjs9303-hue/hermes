#!/usr/bin/env python3
"""session_harvest.py — profile-local session_worklog.md에서 경험 자산화.
구조 기반: Decision/Incident/Lesson/Task 섹션에서 후보 추출.
추가: 발견사항을 조사지도에 자동 반영한다. 상태는 기본 `발견됨`으로 등록/갱신.
"""
import json, os, sys, re, subprocess, hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

session = Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else None
out = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
ts = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
if not ts or ts == "N/A":
    ts = datetime.now(timezone.utc).isoformat()
events_dir = Path(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] else None
promotion_queue = Path(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] else None

HERMES_HOME = Path(__file__).resolve().parent.parent
LOOKUP_SCRIPT = HERMES_HOME / "scripts" / "investigation_lookup.py"
CAP_RELAX_ENV = "CAP_RELAX_V1"
CAP_LEGACY_DAILY = 5
CAP_DAILY_NORMAL = 50
CAP_BATCH_MAX = 20
CAP_DAILY_BRAKE = 150
KST = timezone(timedelta(hours=9))


def _cap_relax_enabled():
    return os.environ.get(CAP_RELAX_ENV, "1").strip().lower() not in ("0", "false", "no", "off")


def _resolve_caps():
    if not _cap_relax_enabled():
        return CAP_LEGACY_DAILY, CAP_LEGACY_DAILY, CAP_DAILY_BRAKE, False
    return min(CAP_DAILY_NORMAL, CAP_DAILY_BRAKE), CAP_BATCH_MAX, CAP_DAILY_BRAKE, True


AUTO_PROMOTION_ENABLED = os.environ.get("AUTO_PROMOTION_ENABLED", "").lower() in ("1", "true", "yes")
AUTO_PROMOTION_TYPES = {"decision", "lesson"}
AUTO_PROMOTION_MIN_QUALITY = 70
AUTO_PROMOTION_DAILY_LIMIT = CAP_DAILY_NORMAL if _cap_relax_enabled() else CAP_LEGACY_DAILY
KNOWLEDGE_ROOT = HERMES_HOME / "governance" / "knowledge"

if session is None or out is None or not session.exists():
    payload = {"version": 2, "source": "session_harvest", "created_at": ts, "findings": []}
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"harvest_findings: 0 items -> {out}")
    sys.exit(0)

# Content-hash gating: skip execution if the profile worklog hasn't changed
raw_content = session.read_bytes()
content_hash = hashlib.sha256(raw_content).hexdigest()
hash_file = out.parent / f"{out.stem}.hash"
if hash_file.exists() and out.exists():
    try:
        prev_hash = hash_file.read_text().strip()
        if prev_hash == content_hash:
            print(f"harvest_findings: skip (content unchanged, hash={content_hash[:10]}) -> {out}")
            sys.exit(0)
    except Exception:
        pass

# 정책-실행 정합: 출력 경로의 상위 디렉터리를 사전 생성한다.
if out:
    out.parent.mkdir(parents=True, exist_ok=True)
if events_dir:
    events_dir.mkdir(parents=True, exist_ok=True)

lines = raw_content.decode("utf-8", errors="ignore").splitlines()
findings = []
current_section = "TASK"
sections = {
    "결정": "DECISION",
    "결정사항": "DECISION",
    "문제": "INCIDENT",
    "장애": "INCIDENT",
    "교훈": "LESSON",
    "교훈/개선": "LESSON",
    "백로그": "TASK",
    "미완료": "TASK",
    "TODO": "TASK",
}

for line in lines:
    s = line.strip()
    if s.startswith("## "):
        title = s[3:].strip()
        current_section = "TASK"
        for key, val in sections.items():
            if key in title:
                current_section = val
                break
    elif s.startswith("- "):
        item = s[2:].strip()
        if not item:
            continue
        if item.startswith("[x]"):
            continue
        if any(item.startswith(prefix) for prefix in ["프로필:", "동기화 시각:", "항목수:", "<!--"]):
            continue
        severity = "P1"
        if any(k in item for k in ["긴급", "P0", "block", "장애"]):
            severity = "P0"
        elif any(k in item for k in ["낮음", "P2", "참고"]):
            severity = "P2"
        quality = 50
        if len(item) > 20:
            quality += 20
        if current_section in ("DECISION", "INCIDENT", "LESSON"):
            quality += 20
        # Strict quality gate for auto-promotion: only durable knowledge
        # candidates pass. Routine task status lines are filtered out.
        if len(item) < 40:
            quality -= 20
        if current_section == "TASK":
            quality -= 10
        if quality < 30:
            continue
        findings.append({
            "type": current_section.lower(),
            "source": str(session.relative_to(HERMES_HOME)) if session.is_relative_to(HERMES_HOME) else str(session),
            "source_section": current_section,
            "message": item,
            "severity": severity,
            "quality_score": quality,
        })

payload = {"version": 2, "source": "session_harvest", "created_at": ts, "findings": findings}
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
try:
    hash_file.write_text(content_hash)
except Exception:
    pass
print(f"하베스트 결과: {len(findings)}건 → {out}")

# 조사지도 자동 반영: 세션 종료 발견사항을 색인에 등록한다.
# 상태는 기본 `발견됨`으로 등록하고, 검증/정본 승격은
# hermes-investigation-maintenance.service 의 investigation_session_finalizer.py 에서 처리한다.
try:
    if LOOKUP_SCRIPT.exists() and out:
        cmd = [
            sys.executable, str(LOOKUP_SCRIPT), "register",
            "session-harvest-findings", "세션 종료 하베스트 결과", str(out.resolve()),
            "발견됨", ts,
            "session", "harvest", "findings", "SESSION_RESUME",
            f"source_session={ts}",
            f"source_file={session if session else ''}",
            f"source_line={session.name}:" + ",".join(sorted({f.get("source_section", "") for f in findings if f.get("source_section")})),
            "related_skills=session-close-protocol",
        ]
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            print(f"harvest_register_failed: rc={proc.returncode} err={proc.stderr.strip()}", file=sys.stderr)
except Exception as e:
    print(f"harvest_register_failed: {e}", file=sys.stderr)

if events_dir:
    events_dir.mkdir(parents=True, exist_ok=True)
    event_file = events_dir / f"{ts[:10]}.jsonl"
    event = {"ts": ts, "event": "하베스트 완료", "status": "완료", "findings": len(findings)}
    with event_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(f"이벤트 기록={event_file}")

if promotion_queue:
    if not AUTO_PROMOTION_ENABLED:
        print("[AUTO_PROMOTION] disabled: findings only")
    else:
        # Strict allowlist: only durable knowledge candidates.
        candidates = [
            f for f in findings
            if f.get("quality_score", 0) >= AUTO_PROMOTION_MIN_QUALITY
            and f.get("type") in AUTO_PROMOTION_TYPES
        ]
        # Exact-duplicate guard by section+message.
        seen = set()
        deduped = []
        for f in candidates:
            key = (f.get("source_section"), f.get("message"))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(f)
        candidates = deduped

        daily_cap, batch_cap, daily_brake, cap_relax = _resolve_caps()
        today = datetime.now(KST).strftime("%Y-%m-%d")
        cap_state_path = promotion_queue / ".cap_state_session_harvest.json"
        try:
            cap_state = json.loads(cap_state_path.read_text(encoding="utf-8"))
        except Exception:
            cap_state = {}
        if cap_state.get("date") != today:
            cap_state = {"date": today, "count": 0}
        daily_count = int(cap_state.get("count", 0) or 0)

        if daily_count >= daily_brake:
            allowed = 0
            overflow_reason = "daily_brake"
        elif daily_count >= daily_cap:
            allowed = 0
            overflow_reason = "daily_cap"
        else:
            allowed = min(batch_cap, daily_cap - daily_count, daily_brake - daily_count)
            overflow_reason = "batch_or_daily_cap"

        overflow = candidates[allowed:]
        # Daily cap: newest first by source timestamp, limit per day.
        candidates = candidates[:allowed]

        review_root = promotion_queue / "review"
        review_root.mkdir(parents=True, exist_ok=True)
        proposal_root = promotion_queue / "proposals"
        proposal_root.mkdir(parents=True, exist_ok=True)
        approved = 0
        reviewed = 0
        deferred = 0
        for f in candidates:
            reviewed += 1
            asset_id = f"AUTO-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{reviewed:02d}"
            target_section = f.get("type", "task").upper()
            # Semiautomatic: write to review queue; do not write to knowledge directly.
            target_path = review_root / f"{asset_id}.md"
            body = "\n".join([
                f"---",
                f"id: {asset_id}",
                f"type: {target_section}",
                f"status: review",
                f"created: {today}",
                f"source: session_harvest",
                f"quality_score: {f.get('quality_score', 0)}",
                f"review_date: {today}",
                f"threshold: {AUTO_PROMOTION_MIN_QUALITY}",
                f"---",
                "",
                f"# {asset_id}",
                "",
                f"{f.get('message', '')}",
                "",
            ])
            try:
                target_path.write_text(body, encoding="utf-8")
                approved += 1
                daily_count += 1
            except Exception as e:
                print(f"auto_promotion_failed: {e}", file=sys.stderr)

        for idx, f in enumerate(overflow, 1):
            asset_id = f"OVERFLOW-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{idx:03d}"
            target_section = f.get("type", "task").upper()
            target_path = proposal_root / f"{asset_id}.md"
            body = "\n".join([
                f"---",
                f"id: {asset_id}",
                f"type: {target_section}",
                f"status: proposal",
                f"overflow_reason: {overflow_reason}",
                f"created: {today}",
                f"source: session_harvest",
                f"quality_score: {f.get('quality_score', 0)}",
                f"review_date: {today}",
                f"threshold: {AUTO_PROMOTION_MIN_QUALITY}",
                f"---",
                "",
                f"# {asset_id}",
                "",
                f"{f.get('message', '')}",
                "",
            ])
            try:
                target_path.write_text(body, encoding="utf-8")
                deferred += 1
            except Exception as e:
                print(f"auto_promotion_overflow_failed: {e}", file=sys.stderr)

        cap_state = {"date": today, "count": daily_count}
        try:
            cap_state_path.parent.mkdir(parents=True, exist_ok=True)
            cap_state_path.write_text(json.dumps(cap_state, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print(f"cap_state_save_failed: {e}", file=sys.stderr)

        print(
            f"[AUTO_PROMOTION] reviewed={reviewed} queued={approved} deferred={deferred} "
            f"threshold={AUTO_PROMOTION_MIN_QUALITY} types={sorted(AUTO_PROMOTION_TYPES)} "
            f"daily_limit={daily_cap} batch_limit={batch_cap} daily_brake={daily_brake} "
            f"daily_count={daily_count} cap_relax_v1={int(cap_relax)}"
        )
