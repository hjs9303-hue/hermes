#!/usr/bin/env python3
"""knowledge_router.py — harvest findings를 Knowledge Core로 라우팅.

입력: runtime/harvest_findings.json [runtime/session_changes_*.json]
출력: governance/knowledge/{DECISION,INCIDENT,LESSON,P2_BACKLOG/items}
"""
import json, os, sys, re, hashlib
from pathlib import Path
from datetime import datetime, timedelta, timezone

HERMES_HOME = Path.home() / '.hermes'
PROFILE = os.environ.get('HERMES_PROFILE', 'jiwoo_hermes_bot')
SESSION_ID = datetime.now(timezone.utc).strftime('SESSION-%Y%m%d') + '-' + str(abs(hash(datetime.now().isoformat())) % 1000).zfill(3)

findings_path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERMES_HOME / 'profiles' / PROFILE / 'runtime' / 'harvest_findings.json'
change_log_path = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
knowledge_root = HERMES_HOME / 'governance' / 'knowledge'
_promotion_queue_profile = HERMES_HOME / 'profiles' / PROFILE / 'governance' / 'PROMOTION_QUEUE'
promotion_queue = _promotion_queue_profile if _promotion_queue_profile.exists() else HERMES_HOME / 'governance' / 'PROMOTION_QUEUE'

findings = json.loads(findings_path.read_text(encoding='utf-8')).get('findings', []) if findings_path.exists() else []
changed_paths = []
if change_log_path and change_log_path.exists():
    try:
        cdata = json.loads(change_log_path.read_text(encoding='utf-8')).get('changes', [])
        changed_paths = [c.get('path') for c in cdata if c.get('type') in ('git_status','git_diff','fs_mtime') and c.get('path')][:50]
    except Exception:
        changed_paths = []

SECTION_KEYWORDS = {
    'DECISION': ['결정', '결정사항', '결정:', 'approved', 'approve', '승인'],
    'INCIDENT': ['문제', '장애', '오류', '실패', 'incident', 'block', '장애:', '문제:'],
    'LESSON': ['교훈', '개선', 'lessons', 'retro', '교훈:', '개선:'],
}

def classify_section(source_section: str, message: str) -> str:
    sec = (source_section or '').upper()
    if sec in SECTION_KEYWORDS:
        return sec
    low = message.lower()
    for section, keywords in SECTION_KEYWORDS.items():
        if any(k in low for k in keywords):
            return section
    return 'TASK'

CAP_RELAX_ENV = 'CAP_RELAX_V1'
CAP_LEGACY_DAILY = 5
CAP_DAILY_NORMAL = 50
CAP_BATCH_MAX = 20
CAP_DAILY_BRAKE = 150
KST = timezone(timedelta(hours=9))


def _cap_relax_enabled():
    return os.environ.get(CAP_RELAX_ENV, '1').strip().lower() not in ('0', 'false', 'no', 'off')


def _resolve_caps():
    if not _cap_relax_enabled():
        return CAP_LEGACY_DAILY, CAP_LEGACY_DAILY, CAP_DAILY_BRAKE, False
    return min(CAP_DAILY_NORMAL, CAP_DAILY_BRAKE), CAP_BATCH_MAX, CAP_DAILY_BRAKE, True


AUTO_PROMOTION_ENABLED = os.environ.get('AUTO_PROMOTION_ENABLED', '').lower() in ('1', 'true', 'yes')
AUTO_PROMOTION_TYPES = {'decision', 'lesson'}
AUTO_PROMOTION_MIN_QUALITY = 70
AUTO_PROMOTION_DAILY_LIMIT = CAP_DAILY_NORMAL if _cap_relax_enabled() else CAP_LEGACY_DAILY

quality_threshold = 30
routed = 0
skipped = 0
for item in findings:
    score = item.get('quality_score', 0)
    if score < quality_threshold:
        skipped += 1
        continue
    ftype = classify_section(item.get('source_section'), item.get('message', ''))
    # 주어진 findings에 대한 분류 결과만 계산. 실제 라우팅은 아래에서 정책에 따라 수행한다.
    routed += 1

print(f"knowledge_router: findings={len(findings)} routed={routed} skipped={skipped} threshold={quality_threshold}")

if not AUTO_PROMOTION_ENABLED:
    print("[AUTO_PROMOTION] disabled: manual review queue only")
    sys.exit(0 if routed > 0 else 2)

candidates = [
    f for f in findings
    if f.get('quality_score', 0) >= AUTO_PROMOTION_MIN_QUALITY
    and f.get('type') in AUTO_PROMOTION_TYPES
]
seen = set()
deduped = []
for f in candidates:
    key = (f.get('source_section'), f.get('message'))
    if key in seen:
        continue
    seen.add(key)
    deduped.append(f)
daily_cap, batch_cap, daily_brake, cap_relax = _resolve_caps()
today_kst = datetime.now(KST).date().isoformat()
cap_state_path = promotion_queue / '.cap_state_knowledge_router.json'
try:
    cap_state = json.loads(cap_state_path.read_text(encoding='utf-8'))
except Exception:
    cap_state = {}
if cap_state.get('date') != today_kst:
    cap_state = {'date': today_kst, 'count': 0}
daily_count = int(cap_state.get('count', 0) or 0)

if daily_count >= daily_brake:
    allowed = 0
    overflow_reason = 'daily_brake'
elif daily_count >= daily_cap:
    allowed = 0
    overflow_reason = 'daily_cap'
else:
    allowed = min(batch_cap, daily_cap - daily_count, daily_brake - daily_count)
    overflow_reason = 'batch_or_daily_cap'

candidates = deduped[:allowed]
overflow = deduped[allowed:]

review_root = promotion_queue / 'review'
review_root.mkdir(parents=True, exist_ok=True)
approved = 0
reviewed = 0
deferred = 0
for f in candidates:
    reviewed += 1
    asset_id = f"AUTO-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{reviewed:02d}"
    target_section = f.get('type', 'task').upper()
    target_dir = knowledge_root / target_section
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{asset_id}.md"
    body = "\n".join([
        f"---",
        f"id: {asset_id}",
        f"type: {target_section}",
        f"status: approved",
        f"created: {today_kst}",
        f"source: session_harvest",
        f"quality_score: {f.get('quality_score', 0)}",
        f"review_date: {today_kst}",
        f"---",
        "",
        f"# {asset_id}",
        "",
        f"{f.get('message', '')}",
        "",
    ])
    try:
        target_path.write_text(body, encoding='utf-8')
        approved += 1
        daily_count += 1
    except Exception as e:
        print(f"auto_promotion_failed: {e}", file=sys.stderr)

for idx, f in enumerate(overflow, 1):
    asset_id = f"OVERFLOW-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{idx:03d}"
    target_section = f.get('type', 'task').upper()
    target_path = review_root / f"{asset_id}.md"
    body = "\n".join([
        f"---",
        f"id: {asset_id}",
        f"type: {target_section}",
        f"status: review",
        f"overflow_reason: {overflow_reason}",
        f"created: {today_kst}",
        f"source: session_harvest",
        f"quality_score: {f.get('quality_score', 0)}",
        f"review_date: {today_kst}",
        f"---",
        "",
        f"# {asset_id}",
        "",
        f"{f.get('message', '')}",
        "",
    ])
    try:
        target_path.write_text(body, encoding='utf-8')
        deferred += 1
    except Exception as e:
        print(f"auto_promotion_overflow_failed: {e}", file=sys.stderr)

cap_state = {'date': today_kst, 'count': daily_count}
try:
    cap_state_path.parent.mkdir(parents=True, exist_ok=True)
    cap_state_path.write_text(json.dumps(cap_state, ensure_ascii=False), encoding='utf-8')
except Exception as e:
    print(f"cap_state_save_failed: {e}", file=sys.stderr)

print(
    f"[AUTO_PROMOTION] reviewed={reviewed} approved={approved} deferred={deferred} "
    f"threshold={AUTO_PROMOTION_MIN_QUALITY} types={sorted(AUTO_PROMOTION_TYPES)} "
    f"daily_limit={daily_cap} batch_limit={batch_cap} daily_brake={daily_brake} "
    f"daily_count={daily_count} cap_relax_v1={int(cap_relax)}"
)
sys.exit(0 if approved > 0 else 2)
