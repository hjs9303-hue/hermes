#!/usr/bin/env python3
"""agent_teach.py — 에이전트 간 자동 배움 공유 (261212-211).

- 저장소: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/배움노트/
  - lessons.jsonl : 구조화된 배움 기록 (중복 방지)
  - LESSONS.md    : 사람/에이전트 공용 요약 문서
- 원칙:
  1) 사실만 공유: 출처/검증 근거가 없거나 --unverified 면 [미확인] 표기
  2) 비밀 정보 차단: 토큰·비밀번호·키 경로·금지 경로(/mnt/nas_10tb/인우/) 자동 마스킹/차단
  3) 뮤즈 중계 없이 /events(status=teach, to=all) + harness boot 로 자동 전파
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_DIR = Path(os.environ.get(
    "AGENT_TEACH_DIR",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/배움노트",
))
EVENTS_URL = os.environ.get("AGENT_TEACH_EVENTS_URL", "http://127.0.0.1:8090/events")

SECRET_PATTERNS = [
    (re.compile(r"pk_[0-9a-fA-F]{12,}"), "[REDACTED_TOKEN]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9_]{12,}"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{12,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._-]{8,}", re.I), r"\1[REDACTED]"),
    (re.compile(r"((?:password|passwd|secret|api_key|token)\s*[:=]\s*)\S+", re.I), r"\1[REDACTED]"),
    (re.compile(r"/mnt/nas_10tb/인우[^\s]*"), "[FORBIDDEN_PATH]"),
    (re.compile(r"bridge_keys/[A-Za-z0-9_.-]+\.key"), "[REDACTED_KEY_PATH]"),
]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def scrub_text(text: str) -> tuple[str, bool]:
    """비밀 패턴을 마스킹하고, 마스킹 발생 여부를 반환한다."""
    s = str(text or "").strip()
    changed = False
    for pat, repl in SECRET_PATTERNS:
        ns, n = pat.subn(repl, s)
        if n > 0:
            changed = True
            s = ns
    return s, changed


def _norm_key(topic: str, fact: str) -> str:
    base = re.sub(r"\s+", " ", f"{topic.strip().lower()}::{fact.strip().lower()}")
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def _load_lessons(store_dir: Path) -> list[dict]:
    p = store_dir / "lessons.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _render_md(store_dir: Path, rows: list[dict]) -> None:
    lines = [
        "# 에이전트 공용 배움노트 (자동 전파)",
        "",
        f"- 갱신 시각: {now_iso()}",
        f"- 누적 배움: {len(rows)}건",
        "- 규칙: 사실+근거만 기록(근거 없으면 `미확인`), 비밀값 자동 차단, `harness boot` 및 `/events` 자동 노출",
        "",
        "| 시각 | 작성자 | 주제 | 검증 | 내용 | 근거 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in reversed(rows[-50:]):
        ts = str(r.get("ts", ""))[:16].replace("T", " ")
        v = "확인" if r.get("verified") else "미확인"
        fact = str(r.get("fact", "")).replace("|", "/").replace("\n", " ")[:120]
        src = str(r.get("source", "") or "미확인").replace("|", "/").replace("\n", " ")[:60]
        lines.append(f"| {ts} | {r.get('author','?')} | {r.get('topic','?')} | {v} | {fact} | {src} |")
    (store_dir / "LESSONS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _bridge_token() -> str:
    t = os.environ.get("PICKLE_BRIDGE_TOKEN") or os.environ.get("BRIDGE_TOKEN")
    if t:
        return t
    for kp in [
        Path.home() / ".hermes/bridge_keys/hermes.key",
        Path.home() / ".hermes/bridge_keys/pickle.key",
    ]:
        if kp.exists():
            try:
                return kp.read_text(encoding="utf-8").strip()
            except Exception:
                pass
    try:
        sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
        import queue_board  # type: ignore
        return getattr(queue_board, "TOKEN", "")
    except Exception:
        return ""


def _post_teach_event(author: str, topic: str, fact: str, source: str, verified: bool) -> bool:
    tok = _bridge_token()
    if not tok:
        return False
    tag = "" if verified else "[미확인] "
    payload = {
        "source": author,
        "to": "all",
        "task": f"[배움:{topic}] {tag}{fact[:70]}",
        "status": "teach",
        "summary": f"{tag}{fact} (근거: {source or '미확인'})",
    }
    try:
        req = urllib.request.Request(
            EVENTS_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def record_lesson(
    author: str,
    topic: str,
    fact: str,
    source: str = "",
    verified: bool = True,
    store_dir: Path = DEFAULT_DIR,
    emit_event: bool = True,
) -> tuple[bool, dict]:
    store_dir.mkdir(parents=True, exist_ok=True)
    clean_fact, f_scrub = scrub_text(fact)
    clean_src, s_scrub = scrub_text(source)
    if not clean_fact:
        return False, {"error": "empty_fact"}
    is_verified = bool(verified and clean_src and clean_src != "미확인")
    if not is_verified and not clean_fact.startswith("[미확인]"):
        clean_fact = "[미확인] " + clean_fact
    if not clean_src:
        clean_src = "미확인"

    key = _norm_key(topic, clean_fact)
    rows = _load_lessons(store_dir)
    if any(r.get("id") == key for r in rows):
        return False, {"duplicate": True, "id": key}

    entry = {
        "id": key,
        "ts": now_iso(),
        "author": (author or "unknown").strip().lower(),
        "topic": (topic or "general").strip(),
        "fact": clean_fact,
        "source": clean_src,
        "verified": is_verified,
        "scrubbed": bool(f_scrub or s_scrub),
    }
    with open(store_dir / "lessons.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    rows.append(entry)
    _render_md(store_dir, rows)
    if emit_event:
        _post_teach_event(entry["author"], entry["topic"], entry["fact"], entry["source"], entry["verified"])
    return True, entry


def extract_from_done(
    ticket_id: str,
    who: str,
    summary: str,
    files: list[str] | None = None,
    store_dir: Path = DEFAULT_DIR,
) -> tuple[bool, dict]:
    s = re.sub(r"\s+", " ", str(summary or "")).strip()
    if len(s) < 12:
        return False, {"skipped": "too_short"}
    src = f"티켓 {ticket_id}"
    if files:
        src += f" ({', '.join(files[:2])})"
    topic = "완료학습"
    if any(k in s for k in ("study", "공부", "문제", "법령")):
        topic = "공부앱"
    elif any(k in s for k in ("music", "음악", "가사", "재생")):
        topic = "음악앱"
    elif any(k in s for k in ("bridge", "브리지", "queue", "큐", "워커", "라우팅")):
        topic = "협업구조"
    elif any(k in s for k in ("투자", "종목", "브리핑", "실적")):
        topic = "투자"
    return record_lesson(
        author=who,
        topic=topic,
        fact=s[:240],
        source=src,
        verified=True,
        store_dir=store_dir,
        # 완료 알림은 작업판이 이미 한 번 올린다. 배움은 노트에만 남기고
        # 같은 내용을 대화에 또 올리지 않는다 (2026-12-14 중복 알림 정리).
        emit_event=False,
    )


def get_feed(
    who: str = "",
    limit: int = 8,
    include_self: bool = False,
    mark_read: bool = False,
    store_dir: Path = DEFAULT_DIR,
) -> list[dict]:
    rows = _load_lessons(store_dir)
    if not rows:
        return []
    me = (who or "").strip().lower()
    cursors_path = store_dir / "read_cursors.json"
    cursors = {}
    if cursors_path.exists():
        try:
            cursors = json.loads(cursors_path.read_text(encoding="utf-8"))
        except Exception:
            cursors = {}
    last_ts = cursors.get(me, "") if me else ""
    out = []
    for r in rows:
        if not include_self and me and r.get("author") == me:
            continue
        if last_ts and str(r.get("ts", "")) <= last_ts:
            continue
        out.append(r)
    out = out[-limit:]
    if mark_read and me and rows:
        cursors[me] = rows[-1].get("ts", now_iso())
        store_dir.mkdir(parents=True, exist_ok=True)
        cursors_path.write_text(json.dumps(cursors, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def recent_lines(limit: int = 5, store_dir: Path = DEFAULT_DIR) -> list[str]:
    rows = _load_lessons(store_dir)[-limit:]
    out = []
    for r in rows:
        ts = str(r.get("ts", ""))[11:16]
        v = "" if r.get("verified") else "[미확인]"
        out.append(f"{ts} {r.get('author','?')}[{r.get('topic','')}] {v}{str(r.get('fact',''))[:55]}")
    return out


def selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        ok1, e1 = record_lesson(
            "keyring_2", "브리지",
            "토큰은 <공용토큰> 대신 bridge_keys/hermes.key 에서 읽는다.",
            source="티켓 261212-261", verified=True, store_dir=d, emit_event=False,
        )
        assert ok1 and "[REDACTED_TOKEN]" in e1["fact"] and "[REDACTED_KEY_PATH]" in e1["fact"], e1
        assert e1["verified"] is True, e1

        ok2, e2 = record_lesson(
            "pickle_3", "추정",
            "아마 캐시 문제일 듯",
            source="", verified=False, store_dir=d, emit_event=False,
        )
        assert ok2 and e2["verified"] is False and e2["fact"].startswith("[미확인]"), e2

        ok_dup, _ = record_lesson(
            "keyring_2", "브리지",
            "토큰은 <공용토큰> 대신 bridge_keys/hermes.key 에서 읽는다.",
            source="티켓 261212-261", verified=True, store_dir=d, emit_event=False,
        )
        assert ok_dup is False, "duplicate should be skipped"

        feed_p3 = get_feed(who="pickle_3", store_dir=d)
        assert len(feed_p3) == 1 and feed_p3[0]["author"] == "keyring_2", feed_p3
        assert (d / "LESSONS.md").exists()
        print("SELFTEST_OK: 4/4 assertions passed")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="에이전트 공용 배움노트 (261212-211)")
    sub = ap.add_subparsers(dest="cmd")

    p_t = sub.add_parser("teach", help="배움 등록 및 전체 전파")
    p_t.add_argument("--who", required=True)
    p_t.add_argument("--topic", required=True)
    p_t.add_argument("--fact", required=True)
    p_t.add_argument("--source", default="")
    p_t.add_argument("--unverified", action="store_true")
    p_t.add_argument("--no-event", action="store_true")

    p_f = sub.add_parser("feed", help="다른 에이전트의 배움 읽기")
    p_f.add_argument("--who", default="")
    p_f.add_argument("--limit", type=int, default=8)
    p_f.add_argument("--all", action="store_true")
    p_f.add_argument("--mark-read", action="store_true")

    sub.add_parser("selftest", help="격리 자체 검증")

    args = ap.parse_args()
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "teach":
        ok, res = record_lesson(
            author=args.who, topic=args.topic, fact=args.fact,
            source=args.source, verified=not args.unverified,
            emit_event=not args.no_event,
        )
        print(json.dumps({"ok": ok, "entry": res}, ensure_ascii=False))
        return 0 if ok else 1
    if args.cmd == "feed":
        items = get_feed(who=args.who, limit=args.limit, include_self=args.all, mark_read=args.mark_read)
        for r in items:
            print(f"[{r['ts'][:16]}] {r['author']} ({r['topic']}): {r['fact']} [근거: {r['source']}]")
        if not items:
            print("(새 배움 없음)")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
