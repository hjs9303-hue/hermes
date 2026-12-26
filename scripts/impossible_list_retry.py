#!/usr/bin/env python3
"""impossible_list_retry.py — 보류/ 능력부족·외부차단 티켓 자동 분류 및 재도전 큐 루틴 (0원)

Addy Osmani Impossible List 원칙:
- 보류/ 티켓 중 외부 차단(external_block)·도구 부재(missing_tool)·모델 한계(model_limit)로
  멈춘 건에 `impossible_list: true`, `fail_condition`, `retry_trigger` 메타를 기록한다.
- 0원 주기 점검(structure_xray.py 등)에서 스킬/모델/도구 지문 변화 또는 특정 트리거 해제를
  감지하면, 해당 티켓을 `대기/`로 자동 재투입한다.
- `wait_human: yes` 또는 `decision_owner: 지우님` 건은 절대 재도전 대상에 넣지 않는다.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
STATE_FILE = HERMES / "state" / "impossible_list_state.json"
SKILLS_DIR = HERMES / "skills"
SCRIPTS_DIR = HERMES / "scripts"
MODEL_CIRCUIT = HERMES / "runtime" / "model_circuit.json"
QUOTA_REPORT = HERMES / "state" / "gemini_quota_report.json"
CONTRACT_YAML = HERMES / "governance" / "architecture" / "hermes_5y_contract.yaml"

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
HOLD_DIR = QUEUE / "보류"
WAIT_DIR = QUEUE / "대기"

MAX_RETRY_COUNT = 3
MAX_RELEASE_PER_RUN = 3
WAIT_CAP = 40

HUMAN_KEYWORDS = (
    "지우님 결정",
    "지우님 승인",
    "지우님 보안 결정",
    "지우님이 N100 비밀",
    "지우님 투자 보류",
    "계정 필요",
    "결제",
    "수동 로그인",
)

SKIP_HOLD_REASONS = (
    "지우님 투자 보류",
    "보류 세 칸 자동 채움",
    "파일 점유",
    "부모 총괄",
    "총괄 티켓",
    "선행 완료",
    "통합 우산",
)


def _fm_split(text):
    if text.startswith("---\n"):
        idx = text.find("\n---\n", 4)
        if idx != -1:
            return text[4:idx], text[idx + 5 :]
    return "", text


def _fm_get(head, key):
    m = re.search(r"(?m)^%s:\s*(.*)$" % re.escape(key), head)
    return m.group(1).strip().strip('"').strip("'") if m else ""


def _fm_set(text, key, val):
    if isinstance(val, bool):
        line = "%s: %s" % (key, "true" if val else "false")
    elif isinstance(val, int):
        line = "%s: %d" % (key, val)
    else:
        safe = str(val).replace('"', "'")
        line = '%s: "%s"' % (key, safe)
    if re.search(r"(?m)^%s:.*$" % re.escape(key), text):
        return re.sub(r"(?m)^%s:.*$" % re.escape(key), line, text, count=1)
    if text.startswith("---\n"):
        idx = text.find("\n---\n", 4)
        if idx != -1:
            return text[:idx] + "\n" + line + text[idx:]
    return "---\n" + line + "\n---\n" + text


def _hash_items(items):
    h = hashlib.sha256()
    for item in sorted(items):
        h.update(item.encode("utf-8", errors="ignore"))
        h.update(b"\n")
    return h.hexdigest()[:12]


def collect_capability_snapshot():
    """0원 로컬 상태만으로 스킬·도구·모델 지문을 계산한다."""
    skills = set()
    if SKILLS_DIR.exists():
        for p in SKILLS_DIR.rglob("SKILL.md"):
            rel = str(p.parent.relative_to(SKILLS_DIR))
            skills.add(rel)
        for p in SKILLS_DIR.iterdir():
            if p.is_dir() and not p.name.startswith("."):
                skills.add(p.name)

    tools = set()
    if SCRIPTS_DIR.exists():
        for p in SCRIPTS_DIR.iterdir():
            if p.is_file() and p.suffix in (".py", ".sh") and ".bak" not in p.name:
                tools.add(p.name)

    model_parts = []
    for p in (MODEL_CIRCUIT, QUOTA_REPORT, CONTRACT_YAML):
        if p.exists():
            try:
                st = p.stat()
                model_parts.append(f"{p.name}:{int(st.st_mtime)}:{st.st_size}")
            except OSError:
                pass
    # 쿼터가 모두 '넉넉'이거나 회복된 경우를 감지하기 위해 상태 요약 포함
    quota_ok = True
    if QUOTA_REPORT.exists():
        try:
            qdata = json.loads(QUOTA_REPORT.read_text(encoding="utf-8"))
            workers = qdata.get("workers") or {}
            quota_ok = any(
                (w or {}).get("state") == "넉넉" and not (w or {}).get("recent_quota_error")
                for w in workers.values()
            )
        except Exception:
            pass

    skills_fp = _hash_items(skills)
    tools_fp = _hash_items(tools)
    models_fp = _hash_items(model_parts)
    combined_fp = _hash_items([skills_fp, tools_fp, models_fp])

    return {
        "skills_count": len(skills),
        "skills": sorted(skills),
        "skills_fp": skills_fp,
        "tools_count": len(tools),
        "tools": sorted(tools),
        "tools_fp": tools_fp,
        "models_fp": models_fp,
        "quota_ok": quota_ok,
        "combined_fp": combined_fp,
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def is_human_wait(head, reason):
    wh = _fm_get(head, "wait_human").lower()
    if wh in ("yes", "true", "1"):
        return True
    do = _fm_get(head, "decision_owner")
    if do.startswith("지우"):
        return True
    if any(k in reason for k in HUMAN_KEYWORDS):
        return True
    return False


def classify_impossible_candidate(fname, head, body):
    """보류 티켓이 Impossible List 대상인지 판별하고 (category, fail_condition, retry_trigger) 반환."""
    tid = _fm_get(head, "id") or fname
    if "PJ" in tid:
        return None
    reason = _fm_get(head, "blocked_reason") or _fm_get(head, "hold_reason")
    if not reason:
        return None
    if is_human_wait(head, reason):
        return None
    if any(s in reason for s in SKIP_HOLD_REASONS):
        return None

    rc_str = _fm_get(head, "return_count")
    rc = int(rc_str) if rc_str.isdigit() else 0
    rrc = _fm_get(head, "return_reason_code")

    # 1) 외부 차단 (토큰/네트워크/외부 API)
    if "스마트싱스" in fname or "스마트싱스" in body[:1500]:
        return (
            "external_block",
            "스마트싱스 외부 연결 확인 게이트 실패 및 3회 반납 초과",
            "tool_or_skill:smartthings",
        )
    if any(k in reason for k in ("외부 차단", "401", "403", "연결 불가")):
        return ("external_block", reason[:120], "capability_upgrade")

    # 2) 도구·스킬 부재
    if any(k in reason for k in ("도구 부재", "스킬 없음", "미설치", "missing_tool")):
        return ("missing_tool", reason[:120], "skill_or_tool_change")

    # 3) 모델 한계 / 반복 실패·반납 자동 격리
    if (
        "자동 격리" in reason
        or "3회 반납 초과" in reason
        or "quota" in reason.lower()
        or rrc in ("VERIFY_FAIL", "NO_PROGRESS")
        or rc >= 2
    ):
        fail_cond = f"{reason[:100]}" + (f" ({rrc})" if rrc else "")
        return ("model_limit", fail_cond, "model_or_skill_change")

    return None


def tag_hold_tickets(hold_dir, apply=False, cap_fp=""):
    """보류/ 티켓 중 대상 건에 impossible_list 메타를 부여한다."""
    tagged = []
    skipped_human = []
    already = 0
    for f in sorted(hold_dir.glob("*.md")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        head, body = _fm_split(text)
        reason = _fm_get(head, "blocked_reason") or _fm_get(head, "hold_reason")
        if is_human_wait(head, reason):
            skipped_human.append(f.name)
            continue
        if _fm_get(head, "impossible_list").lower() in ("true", "yes", "1"):
            already += 1
            continue
        cand = classify_impossible_candidate(f.name, head, body)
        if not cand:
            continue
        cat, fail_cond, trigger = cand
        tagged.append({"file": f.name, "category": cat, "trigger": trigger})
        if apply:
            new_t = _fm_set(text, "impossible_list", True)
            new_t = _fm_set(new_t, "impossible_category", cat)
            new_t = _fm_set(new_t, "fail_condition", fail_cond)
            new_t = _fm_set(new_t, "retry_trigger", trigger)
            if not _fm_get(head, "retry_count"):
                new_t = _fm_set(new_t, "retry_count", 0)
            if cap_fp and not _fm_get(head, "impossible_fp"):
                new_t = _fm_set(new_t, "impossible_fp", cap_fp)
            # meta_loop_queue_sweep 가 ready=true 로 조기 방출하지 않도록 false 유지
            new_t = _fm_set(new_t, "ready", "false")
            f.write_text(new_t, encoding="utf-8")
    return {"tagged": tagged, "already_tagged": already, "skipped_human": len(skipped_human)}


def trigger_unlocked(trigger, head, snap, prev_state):
    """트리거 조건이 풀렸는지 0원으로 판정한다."""
    if not trigger:
        return False, ""
    if trigger.startswith("skill_added:"):
        kw = trigger.split(":", 1)[1].strip().lower()
        if any(kw in s.lower() for s in snap["skills"]):
            return True, f"스킬 추가 감지({kw})"
        return False, ""
    if trigger.startswith("tool_added:"):
        kw = trigger.split(":", 1)[1].strip().lower()
        if any(kw in t.lower() for t in snap["tools"]) or shutil.which(kw):
            return True, f"도구 추가 감지({kw})"
        return False, ""
    if trigger.startswith("tool_or_skill:"):
        kw = trigger.split(":", 1)[1].strip().lower()
        if any(kw in s.lower() for s in snap["skills"]) or any(kw in t.lower() for t in snap["tools"]):
            return True, f"전용 도구/스킬 감지({kw})"
        return False, ""

    ticket_fp = _fm_get(head, "impossible_fp")
    prev_fp = prev_state.get("combined_fp", "")
    prev_skills = prev_state.get("skills_fp", "")
    prev_tools = prev_state.get("tools_fp", "")
    prev_models = prev_state.get("models_fp", "")

    if trigger == "skill_or_tool_change":
        if (prev_skills and prev_skills != snap["skills_fp"]) or (prev_tools and prev_tools != snap["tools_fp"]):
            return True, "스킬/도구 목록 변경 감지"
        return False, ""

    if trigger == "model_or_skill_change":
        if (prev_skills and prev_skills != snap["skills_fp"]) or (
            prev_models and prev_models != snap["models_fp"] and snap["quota_ok"]
        ):
            return True, "모델/스킬 환경 갱신 감지"
        if ticket_fp and prev_fp and ticket_fp != snap["combined_fp"] and snap["quota_ok"]:
            return True, "역량 지문 변경 감지"
        return False, ""

    if trigger == "capability_upgrade":
        if prev_fp and prev_fp != snap["combined_fp"]:
            return True, "시스템 역량 지문 변경 감지"
        return False, ""

    return False, ""


def check_and_retry(hold_dir, wait_dir, snap, prev_state, apply=False):
    """impossible_list 티켓 중 트리거가 풀린 건을 대기/로 재투입한다."""
    today = datetime.date.today().isoformat()
    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    wait_count = len(list(wait_dir.glob("*.md"))) if wait_dir.exists() else 0

    retried = []
    kept = []
    skipped_human = 0

    for f in sorted(hold_dir.glob("*.md")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        head, _ = _fm_split(text)
        if _fm_get(head, "impossible_list").lower() not in ("true", "yes", "1"):
            continue
        reason = _fm_get(head, "blocked_reason") or _fm_get(head, "hold_reason")
        if is_human_wait(head, reason):
            skipped_human += 1
            continue
        from ticket_bug_scan import resume_due_now
        raw_resume = _fm_get(head, "resume_after")
        if str(raw_resume or "").strip() and not resume_due_now(raw_resume, datetime.datetime.now()):
            kept.append({"file": f.name, "why": f"resume_after({raw_resume}) 미래"})
            continue
        rc_str = _fm_get(head, "retry_count")
        rc = int(rc_str) if rc_str.isdigit() else 0
        if rc >= MAX_RETRY_COUNT:
            kept.append({"file": f.name, "why": f"최대 재도전({MAX_RETRY_COUNT}회) 도달"})
            continue

        trigger = _fm_get(head, "retry_trigger")
        ok, why = trigger_unlocked(trigger, head, snap, prev_state)
        if not ok:
            kept.append({"file": f.name, "why": f"트리거 대기({trigger})"})
            continue

        if wait_count >= WAIT_CAP or len(retried) >= MAX_RELEASE_PER_RUN:
            kept.append({"file": f.name, "why": "대기 상한 도달"})
            continue

        retried.append({"file": f.name, "trigger": trigger, "why": why})
        if apply:
            dest = wait_dir / f.name
            if dest.exists():
                continue
            new_t = _fm_set(text, "status", "대기")
            new_t = _fm_set(new_t, "ready", "true")
            new_t = _fm_set(new_t, "retry_count", rc + 1)
            new_t = _fm_set(new_t, "last_retry_at", now_iso)
            new_t = _fm_set(new_t, "impossible_fp", snap["combined_fp"])
            for k in ("blocked_reason", "hold_reason", "lease_until", "claimed_by"):
                new_t = _fm_set(new_t, k, "")
            new_t = _fm_set(new_t, "owner", "any")
            new_t += (
                f"\n\n## Impossible List 자동 재도전 ({now_iso})\n"
                f"- 트리거 해제: {why} (`{trigger}`, 재도전 {rc + 1}/{MAX_RETRY_COUNT}회)\n"
            )
            shutil.move(str(f), str(dest))
            dest.write_text(new_t, encoding="utf-8")
            wait_count += 1

    return {
        "retried": retried,
        "kept_count": len(kept),
        "kept": kept[:20],
        "skipped_human": skipped_human,
    }


def load_state(path=STATE_FILE):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(snap, tag_res, retry_res, path=STATE_FILE):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "combined_fp": snap["combined_fp"],
        "skills_fp": snap["skills_fp"],
        "tools_fp": snap["tools_fp"],
        "models_fp": snap["models_fp"],
        "skills_count": snap["skills_count"],
        "tools_count": snap["tools_count"],
        "quota_ok": snap["quota_ok"],
        "checked_at": snap["checked_at"],
        "last_tagged": len(tag_res.get("tagged", [])),
        "already_tagged": tag_res.get("already_tagged", 0),
        "last_retried": [r["file"] for r in retry_res.get("retried", [])],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Impossible List 보류 티켓 자동 분류 및 재도전")
    ap.add_argument("--tag", action="store_true", help="보류/ 대상 티켓에 impossible_list 메타 기록")
    ap.add_argument("--check", action="store_true", help="트리거 해제 여부 점검 및 대기/ 재투입")
    ap.add_argument("--apply", action="store_true", help="실제 파일 수정·이동 실행 (없으면 dry-run)")
    ap.add_argument("--json", action="store_true", help="JSON 결과 출력")
    args = ap.parse_args(argv)

    if not args.tag and not args.check:
        args.tag = True
        args.check = True

    snap = collect_capability_snapshot()
    prev = load_state()

    tag_res = {"tagged": [], "already_tagged": 0, "skipped_human": 0}
    if args.tag and HOLD_DIR.exists():
        tag_res = tag_hold_tickets(HOLD_DIR, apply=args.apply, cap_fp=snap["combined_fp"])

    retry_res = {"retried": [], "kept_count": 0, "kept": [], "skipped_human": 0}
    if args.check and HOLD_DIR.exists():
        retry_res = check_and_retry(HOLD_DIR, WAIT_DIR, snap, prev, apply=args.apply)

    if args.apply:
        save_state(snap, tag_res, retry_res)

    out = {
        "apply": args.apply,
        "capability": {
            "combined_fp": snap["combined_fp"],
            "skills_count": snap["skills_count"],
            "tools_count": snap["tools_count"],
            "quota_ok": snap["quota_ok"],
        },
        "tag": tag_res,
        "retry": retry_res,
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        mode = "APPLY" if args.apply else "DRY-RUN"
        print(
            f"IMPOSSIBLE_LIST [{mode}] fp={snap['combined_fp']} "
            f"tagged={len(tag_res['tagged'])} already={tag_res['already_tagged']} "
            f"retried={len(retry_res['retried'])} kept={retry_res['kept_count']} "
            f"human_excluded={tag_res['skipped_human']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
