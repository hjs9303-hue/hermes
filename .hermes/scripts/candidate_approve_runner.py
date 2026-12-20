#!/usr/bin/env python3
"""candidate_approve_runner.py - PROMOTION_QUEUE 후보를 Knowledge Core로 이동."""
import json, os, sys
from pathlib import Path
from datetime import datetime
from scripts.hermes_path import ROOT
from scripts.knowledge_gate_lib import check_file

FROZEN_FIELDS = ["id", "type", "status", "created", "source", "related", "quality_score", "review_date"]

_NEEDS_HUMAN_PATTERNS = [
    "decision", "결정", "policy", "규칙", "rule", "governance",
    "approval", "human", "p0", "p1",
]


def _resolve_queue() -> Path:
    profile = os.environ.get("HERMES_PROFILE", "")
    if profile:
        profile_local = ROOT / "profiles" / profile / "governance" / "PROMOTION_QUEUE"
        if profile_local.exists():
            return profile_local
    return ROOT / "governance" / "PROMOTION_QUEUE"


def _target_dir(title: str, queue_dir: Path) -> Path:
    lowered = title.lower()
    if any(k in lowered for k in ["decision", "결정", "policy", "규칙", "rule"]):
        return queue_dir.parent / "knowledge" / "DECISION"
    return queue_dir.parent / "knowledge" / "LESSON"


def _auto_approve(data: dict) -> bool:
    title = (data.get("title") or "").lower()
    severity = (data.get("severity") or "").upper()
    content_raw = data.get("content") or ""
    content_meta = {}
    try:
        content_meta = json.loads(content_raw)
    except Exception:
        pass
    source = (data.get("source") or content_meta.get("source") or "").lower()
    blob = title + " " + content_raw.lower()

    if any(k in blob for k in _NEEDS_HUMAN_PATTERNS):
        return False
    if severity in ("P0", "P1"):
        return False
    if any(k in source for k in ("session_harvest", "harvest")):
        return False
    if data.get("requires_human_approval") is True:
        return False
    return True


def _write_knowledge(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y-%m-%d")
    fm = {
        "id": data.get("id", data.get("fingerprint", path.stem)),
        "type": data.get("type", "LESSON"),
        "status": "proposed",
        "created": data.get("created", now),
        "source": data.get("source", "PROMOTION_QUEUE"),
        "related": data.get("related", ""),
        "quality_score": 50,
        "review_date": now,
    }
    lines = ["---"]
    for k in FROZEN_FIELDS:
        lines.append(f"{k}: {fm[k]}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {data.get('title', path.stem)}")
    lines.append("")
    lines.append(data.get("content", ""))
    path.write_text("\n".join(lines), encoding="utf-8")


def _try_promote_to_5435(path: Path, data: dict) -> None:
    """Long-term-knowledge promotion: reuse save_to_5435.py without changing
    investigation_map_register or session_harvest."""
    try:
        import importlib.util
        save_mod_path = ROOT / "scripts" / "knowledge_base" / "save_to_5435.py"
        if not save_mod_path.exists():
            return
        spec = importlib.util.spec_from_file_location("save_to_5435", str(save_mod_path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        title = data.get("title") or path.stem
        content = data.get("content") or ""
        concept = {
            "name": title,
            "definition": content[:1000],
            "domain": "general",
            "type": "knowledge_concept",
            "source_type": "v2_pipeline",
            "source_chunks": [
                {
                    "text": content[:2000],
                    "source_type": "v2_pipeline",
                    "source_document": str(path),
                }
            ],
            "evidence": [
                {
                    "claim_id": path.stem,
                    "confidence": 0.7,
                    "source_type": "v2_pipeline",
                    "observed_facts": content[:500],
                    "source_document": str(path),
                }
            ],
            "relations": [],
            "quality": {"promotion_score": data.get("quality_score", 50)},
            "current_status": "운영",
        }
        mod.save_concept(concept)
    except Exception as exc:
        print(f"5435_PROMOTE_WARN: {path} -> {exc}")


def main():
    queue = _resolve_queue()
    if not queue.exists():
        print(f"APPROVE_SKIP: queue missing {queue}")
        return 0
    moved = 0
    skipped = 0
    gate_fail = 0
    auto_decided = 0
    for p in sorted(queue.glob("PROMOTE-*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            skipped += 1
            continue
        explicit = "requires_human_approval" in data
        if explicit and data["requires_human_approval"]:
            skipped += 1
            _log_decision(p, data, "SKIPPED", "requires_human_approval")
            continue
        if not _auto_approve(data):
            skipped += 1
            _log_decision(p, data, "SKIPPED", "auto_approve_blocked")
            continue
        dest_dir = _target_dir(data.get("title", ""), queue)
        dest = dest_dir / (p.stem + ".md")
        if dest.exists():
            skipped += 1
            _log_decision(p, data, "SKIPPED", "already_exists")
            continue
        _write_knowledge(dest, data)
        ok, msg = check_file(str(dest))
        if not ok:
            dest.unlink(missing_ok=True)
            gate_fail += 1
            _log_decision(p, data, "GATE_FAIL", msg)
            print(f"GATE_BLOCK: {dest} -> {msg}")
            continue
        moved += 1
        _log_decision(p, data, "PROMOTED", str(dest))
        _try_promote_to_5435(dest, data)
    print(f"APPROVE_DONE: moved={moved} skipped={skipped} gate_fail={gate_fail} auto_decided={auto_decided}")
    return 0


def _log_decision(candidate_path: Path, data: dict, decision: str, detail: str):
    log_dir = ROOT / "governance" / "knowledge" / "_approve_log"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"
    record = {
        "ts": datetime.now().isoformat(),
        "candidate": candidate_path.name,
        "type": data.get("type"),
        "title": data.get("title"),
        "quality_score": data.get("quality_score"),
        "requires_human_approval": data.get("requires_human_approval"),
        "decision": decision,
        "detail": detail,
    }
    with log_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    sys.exit(main())
