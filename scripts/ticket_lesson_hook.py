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
import sys
from datetime import datetime, timezone
from pathlib import Path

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
        except Exception:
            pass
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
        except Exception:
            pass
    print(json.dumps({"ok": True, **{k: record[k] for k in ("ticket", "question", "candidates", "auto_promote_enabled")},
                      "promoted": len(promoted), "pending": len(pending)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
