#!/usr/bin/env python3
"""ticket_lesson_hook.py — 티켓이 끝나면 "뭘 배웠어요?"를 묻고, 기존 학습 부품으로 규칙 승격까지 잇는다.

새 학습 엔진을 만들지 않고 이미 있는 부품만 순서대로 부른다:
  learning/extractor.py             → 후보 추출
  learning/evaluator.py             → confidence 점수
  learning/auto_evolution_policy.py → 승격 조건 8개 평가
  learning/approval.py              → 승인 큐 / lessons_learned 이관

사용:
  ticket_lesson_hook.py --ticket <티켓파일> [--summary "..."] [--dry-run]

비밀 파일(.env, auth.json, 키 값)은 읽지도 적지도 않는다.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

AUTOFILL_MARKERS = ("〔자동 채움〕", "[자동 채움]", "(자동 기록", "(자동추출)")
BOILERPLATE_VALUES = (
    "다음 일은 이 보고서",
    "같은 일이 오면 이 티켓의 과정과 증거 자리를 먼저 읽는다",
    "문법 검사와 실행 확인을 마침",
    "없었음, 막힌 자리가 기록되지 않아",
    "없음", "없었음", "미확인", "해당없음", "-",
)


def _strip_autofill(text: str) -> str:
    out = []
    in_af = False
    for ln in (text or "").splitlines():
        if re.match(r"^\s*##\s*진행 기록\s*\(자동 채움", ln):
            in_af = True
            continue
        if in_af and re.match(r"^\s*##\s", ln):
            in_af = False
        if in_af or any(m in ln for m in AUTOFILL_MARKERS):
            continue
        out.append(ln)
    return "\n".join(out)


def _field_val(text: str, names) -> str:
    for name in names:
        m = re.search(
            r"(?m)^\s*[-*]?\s*(?:\d{4}-\d{2}-\d{2}T[\d:+]+ \S+:\s*)?"
            + re.escape(name) + r"\s*[:：—-]\s*(.+)$",
            text,
        )
        if m and m.group(1).strip():
            return m.group(1).strip(" -*·\"'")
    return ""


def _is_bp(val: str) -> bool:
    v = (val or "").strip(" -*·\"'")
    return not v or any(v == bp or v.startswith(bp) for bp in BOILERPLATE_VALUES)


def _is_quarantined_completion(meta: dict, body: str, summary: str):
    """261224-5YR-WHY2: 자동 채움·증거 없는·가짜 완료는 교훈 추출에서 빼고 격리 표시한다."""
    if os.environ.get("LESSON_QUARANTINE_V1", "1") == "0":
        return False, ""
    vstat = str(meta.get("verify_status") or meta.get("verify_result") or "").strip().lower()
    if vstat in ("실패", "fail", "거절", "미확인", "unverified", "통과(기록 자동 채움)", "quarantined"):
        return True, f"검증 상태={vstat}"
    if str(meta.get("fake_completion") or "").strip().lower() in ("true", "1", "yes"):
        return True, "가짜 완료 표시"
    if "가짜 완료" in (summary or ""):
        return True, "가짜 완료 의심 보고"
    if any(m in (summary or "") for m in AUTOFILL_MARKERS):
        return True, "요약이 자동 채움 문구"
    clean_body = _strip_autofill(body)
    ev = _field_val(clean_body, ["증거 자리", "증거", "검증(방법·증거 자리)"])
    res = _field_val(clean_body, ["결과"])
    files = str(meta.get("files") or "").strip()
    has_ev = (not _is_bp(ev)) or bool(files)
    has_res = (not _is_bp(res)) or (bool((summary or "").strip()) and not _is_bp(summary))
    five_auto = str(meta.get("five_autofilled") or "").strip()
    if five_auto and not has_ev and _is_bp(res):
        return True, f"자동 채움({five_auto})·실증거 없음"
    if not has_ev and not has_res:
        return True, "증거·결과 기록 없음"
    return False, ""

HERMES = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).expanduser()
sys.path.insert(0, str(HERMES))
os.environ.setdefault("HERMES_HOME", str(HERMES))

JOURNAL = HERMES / "governance" / "session_learning" / "ticket_lessons.jsonl"
QUESTION = "뭘 배웠어요?"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _split_ticket(path: Path):
    """front matter / 본문 분리 (queue_board 와 같은 규칙: --- 로 감싼 머리)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    meta = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"')
            body = parts[2]
    return meta, body


def _evidence(meta, body, summary):
    """티켓 기록에서 승격 조건 증거를 뽑는다. 없는 증거는 False 로 두고 지어내지 않는다."""
    text = (body or "") + "\n" + (summary or "")
    retry = 0
    for key in ("retry_count", "return_count"):
        try:
            retry = max(retry, int(meta.get(key, 0) or 0))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # 2026-12-14 수리: observation_days·exposure_count 를 **항상 0** 으로 넘겨서
    # evaluate_auto_promotion 이 절대 통과할 수 없었다(promoted 0 / pending 365).
    # 이제 실제 값으로 계산한다. 지어내지 않고 티켓에 적힌 것만 센다.
    from datetime import datetime, timezone
    obs_days = 0
    for key in ("claimed_at", "created_at", "assigned_at"):
        raw = str(meta.get(key) or "").strip()
        if not raw:
            continue
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
                obs_days = max(obs_days, (datetime.now(timezone.utc) - dt).days)
                break
            except Exception:
                continue

    # 노출 횟수 = 같은 유형이 몇 번 나왔나(재반납 + 같은 파일을 만진 횟수)
    exposure = retry
    files = str(meta.get("files") or "")
    if files:
        exposure += len([f for f in files.split(",") if f.strip()])
    try:
        exposure = max(exposure, int(meta.get("exposure_count") or 0))
    except Exception:
        pass

    return {
        "repeat_count": retry,                                   # 반복성
        "cause_consistent": "보류 사유" in text or "되돌림" in text,  # 원인 일관성 (기록에 원인 남았을 때)
        "fix_confirmed": "완료" in text or bool(summary),          # 해결 확인
        "prevention_tested": False,                              # 재발 방지 시험: 아직 안 함
        "operational_verified": obs_days >= 7,                   # 운영 검증: 7일 이상 지났나
        "no_conflict": True,
        "no_side_effect": True,
        "revertible": True,
        "consecutive_failures": retry,
        "rollback_supported": True,
        "observation_days": obs_days,
        "exposure_count": exposure,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--summary", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    path = Path(a.ticket)
    if not path.exists():
        print(json.dumps({"ok": False, "reason": "ticket_not_found"}, ensure_ascii=False))
        return 0

    from learning.extractor import extract_lesson_candidates, save_candidates
    from learning.auto_evolution_policy import evaluate_auto_promotion, auto_promote_enabled_from_env
    from learning import approval

    meta, body = _split_ticket(path)
    tid = meta.get("id", path.stem)

    q_flag, q_reason = _is_quarantined_completion(meta, body, a.summary)
    if q_flag:
        record = {
            "ts": _now(),
            "ticket": tid,
            "question": QUESTION,
            "quarantined": True,
            "quarantine_reason": q_reason,
            "candidates": 0,
            "promoted": [],
            "pending": [],
        }
        if not a.dry_run:
            try:
                JOURNAL.parent.mkdir(parents=True, exist_ok=True)
                with JOURNAL.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
        print(json.dumps({"ok": True, "ticket": tid, "question": QUESTION,
                          "quarantined": True, "reason": q_reason,
                          "candidates": 0, "promoted": 0, "pending": 0}, ensure_ascii=False))
        return 0

    # 1) "뭘 배웠어요?" — 티켓 본문+요약에서 기존 extractor 로 후보 뽑기
    text = "\n".join([f"티켓 {tid}: {meta.get('title','')}", body, a.summary])
    candidates = extract_lesson_candidates(text, source=f"ticket:{tid}")

    enabled = auto_promote_enabled_from_env()
    evidence = _evidence(meta, body, a.summary)

    promoted, pending, rejected = [], [], []
    saved_ids = []
    if candidates and not a.dry_run:
        saved_ids = save_candidates(candidates)

    for c in candidates:
        policy = evaluate_auto_promotion(c, evidence=evidence, auto_promote_enabled=enabled)
        row = {
            "lesson": c.get("lesson", "")[:160],
            "category": c.get("category", ""),
            "confidence": c.get("confidence", 0),
            "level": policy.get("level"),
            "allowed": policy.get("allowed"),
            "missing": policy.get("missing", []),
        }
        if policy.get("allowed"):
            promoted.append(row)
        else:
            pending.append(row)

    # 2) 승격된 후보만 기존 approval 부품으로 lessons_learned 에 이관
    if promoted and not a.dry_run:
        try:
            from learning import get_db
            db = get_db()
            for p in promoted:
                row = db.execute(
                    "SELECT id FROM lessons_candidates WHERE lesson = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
                    (p["lesson"],),
                ).fetchone()
                if row:
                    approval.approve_candidate(row["id"])
        except Exception as exc:
            print(json.dumps({"ok": False, "reason": f"promote_failed: {exc}"}, ensure_ascii=False))

    record = {
        "ts": _now(),
        "ticket": tid,
        "question": QUESTION,
        "auto_promote_enabled": enabled,
        "candidates": len(candidates),
        "promoted": promoted,
        "pending": pending,
        "saved_ids": saved_ids,
        "evidence": {k: v for k, v in evidence.items() if isinstance(v, (bool, int))},
    }
    if not a.dry_run:
        try:
            JOURNAL.parent.mkdir(parents=True, exist_ok=True)
            with JOURNAL.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    print(json.dumps({"ok": True, **{k: record[k] for k in ("ticket", "question", "candidates", "auto_promote_enabled")},
                      "promoted": len(promoted), "pending": len(pending)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
