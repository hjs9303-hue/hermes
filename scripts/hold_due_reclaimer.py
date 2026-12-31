#!/usr/bin/env python3
"""보류 resume_after 복귀 및 차단(owner+due) 강제·만료 시 결정대기 자동 이관 (0원). 기본 미리보기."""
import os
import re
import sys
from datetime import date, datetime, timedelta

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
DEFAULT_HOLD_DUE_HOURS = 24
PLACEHOLDERS = {"", "-", "미정", "없음", "모름", "any", "tbd", "?", "나중에", "추후"}
SENS = (
    "비밀번호", "삭제", "구매", "결제", "키 발급", "키발급",
    "지우님 결정", "지우님 승인", "locked: true", "decision_owner:",
)


def _clean_val(val):
    s = str(val or "").strip().strip('"').strip("'").strip()
    return "" if s.lower() in PLACEHOLDERS or s in PLACEHOLDERS else s


def _split_fm(text):
    """YAML frontmatter 머리말과 본문을 분리한다."""
    if not text.startswith("---"):
        return None, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None, text
    return parts[1], parts[2]


def _fm_get(head, key):
    if not head:
        return ""
    m = re.search(rf'(?m)^{re.escape(key)}:\s*"?(.*?)"?\s*$', head)
    return m.group(1).strip().strip('"').strip("'") if m else ""


def _fm_set(text, updates):
    """frontmatter 키를 갱신하거나 닫는 --- 앞에 추가한다."""
    head, body = _split_fm(text)
    if head is None:
        lines = [f'{k}: "{v}"' for k, v in updates.items()]
        return "---\n" + "\n".join(lines) + "\n---\n" + text
    for k, v in updates.items():
        pat = rf'(?m)^{re.escape(k)}:.*$'
        repl = f'{k}: "{v}"'
        if re.search(pat, head):
            head = re.sub(pat, repl, head, count=1)
        else:
            head = head.rstrip("\n") + f"\n{repl}\n"
    return "---" + head + "---" + body


def _parse_due(raw):
    """ISO 날짜/시각 문자열을 로컬 naive datetime으로 파싱한다."""
    s = str(raw or "").strip().strip('"').strip("'").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def validate_hold_entry(meta):
    """차단 등록 시 owner와 due가 모두 유효한지 검증한다. 누락 시 거부(False, 사유)."""
    if not isinstance(meta, dict):
        return False, "invalid_meta"
    owner = _clean_val(meta.get("owner"))
    if not owner:
        return False, "owner_missing"
    due_raw = meta.get("due") or meta.get("hold_due") or ""
    if _parse_due(due_raw) is None:
        return False, "due_missing_or_invalid"
    return True, "ok"


def _is_blocked_ticket(head):
    if not head:
        return False
    if _fm_get(head, "ready").lower() == "false":
        return True
    for k in ("blocked_reason", "not_ready_reason", "hold_reason", "gate_reason", "decision_owner"):
        v = _fm_get(head, k)
        if v and v.lower() not in ("0", "false", "no", "none", "null"):
            return True
    return False


def _resolve_block_owner(head):
    for k in ("owner", "decision_owner", "escalated_to"):
        v = _clean_val(_fm_get(head, k))
        if v:
            return v
    return "총괄팀"


def _resolve_block_due(head, path, now):
    raw_due = _fm_get(head, "due") or _fm_get(head, "hold_due")
    parsed = _parse_due(raw_due)
    if parsed is not None:
        return parsed, False
    base_dt = None
    for k in ("blocked_at", "updated_at", "created_at"):
        base_dt = _parse_due(_fm_get(head, k))
        if base_dt is not None:
            break
    if base_dt is None:
        base_dt = datetime.fromtimestamp(os.path.getmtime(path))
    return base_dt + timedelta(hours=DEFAULT_HOLD_DUE_HOURS), True


def _reclaim_hold_dir(root, now, today, apply):
    moved = skipped = 0
    hold = os.path.join(root, "보류")
    wait = os.path.join(root, "대기")
    if not os.path.isdir(hold):
        return moved, skipped
    from ticket_bug_scan import parse_resume, resume_due_now
    for fn in sorted(os.listdir(hold)):
        if not fn.endswith(".md"):
            continue
        p = os.path.join(hold, fn)
        try:
            t = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        m = re.search(r'(?m)^resume_after:\s*"?([^"\n]+?)"?\s*$', t)
        if not m:
            continue
        raw = m.group(1).strip().strip('"').strip("'")
        if parse_resume(raw) is None or not resume_due_now(raw, now):
            continue
        if any(s in t[:2000] for s in SENS) or os.path.exists(os.path.join(wait, fn)):
            skipped += 1
            continue
        moved += 1
        if apply:
            t = re.sub(r'^status:.*$', 'status: "대기"', t, count=1, flags=re.M)
            t = re.sub(r'^ready:.*$', 'ready: "true"', t, count=1, flags=re.M)
            for k in ("claimed_by", "claimed_at", "lease_until"):
                if re.search(rf'^{k}:', t, re.M):
                    t = re.sub(rf'^{k}:.*$', f'{k}: ""', t, count=1, flags=re.M)
            t += f"\n- {today} hold_due_reclaimer: resume_after 도래로 대기 복귀\n"
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(t)
            os.rename(p, os.path.join(wait, fn))
    return moved, skipped


def _process_blocked_wait(root, now, today, apply):
    """대기 폴더 내 차단 티켓에 owner+due를 강제하고, due 만료 건은 결정대기로 이관한다."""
    wait = os.path.join(root, "대기")
    decision_dir = os.path.join(root, "결정대기")
    missing = backfilled = escalated = skipped = 0
    if not os.path.isdir(wait):
        return missing, backfilled, escalated, skipped
    if apply:
        os.makedirs(decision_dir, exist_ok=True)
    for fn in sorted(os.listdir(wait)):
        if not fn.endswith(".md") or ".bak" in fn:
            continue
        p = os.path.join(wait, fn)
        try:
            t = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        head, _ = _split_fm(t)
        if not _is_blocked_ticket(head):
            continue
        raw_owner = _clean_val(_fm_get(head, "owner"))
        raw_due = _fm_get(head, "due") or _fm_get(head, "hold_due")
        due_dt = _parse_due(raw_due)
        if not raw_owner or due_dt is None:
            missing += 1
        eff_owner = raw_owner or _resolve_block_owner(head)
        if due_dt is None:
            due_dt, _ = _resolve_block_due(head, p, now)
        due_str = due_dt.isoformat(timespec="seconds")
        if due_dt <= now:
            dst = os.path.join(decision_dir, fn)
            if os.path.exists(dst):
                skipped += 1
                continue
            escalated += 1
            if apply:
                upd = {"owner": eff_owner, "due": due_str, "status": "결정대기", "ready": "false"}
                if not _clean_val(_fm_get(head, "decision_owner")):
                    upd["decision_owner"] = eff_owner
                t2 = _fm_set(t, upd).rstrip()
                t2 += f"\n- {today} hold_due_reclaimer: 차단 기한 만료({due_str})로 결정대기 자동 이관 (owner={eff_owner})\n"
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(t2)
                os.rename(p, dst)
        elif not raw_owner or _parse_due(raw_due) is None:
            backfilled += 1
            if apply:
                t2 = _fm_set(t, {"owner": eff_owner, "due": due_str}).rstrip()
                t2 += f"\n- {today} hold_due_reclaimer: 차단 owner+due 강제 보완 (owner={eff_owner}, due={due_str})\n"
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(t2)
    return missing, backfilled, escalated, skipped


def main():
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print("사용법: hold_due_reclaimer.py [--apply]  (무인자=미리보기, --apply 단독=적용)")
        return 0
    if _args not in ([], ["--apply"]):
        print("사용법: hold_due_reclaimer.py [--apply]  (무인자=미리보기, --apply 단독=적용)")
        return 2
    apply = _args == ["--apply"]
    now = datetime.now()
    today = date.today().isoformat()
    moved, skipped_hold = _reclaim_hold_dir(ROOT, now, today, apply)
    missing, backfilled, escalated, skipped_blk = _process_blocked_wait(ROOT, now, today, apply)
    skipped = skipped_hold + skipped_blk
    print(
        "OK hold_due_reclaimer due=%d skipped=%d blocked_missing=%d backfilled=%d escalated=%d apply=%s"
        % (moved, skipped, missing, backfilled, escalated, apply)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
