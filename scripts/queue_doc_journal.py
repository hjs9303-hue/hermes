#!/usr/bin/env python3
"""queue_doc_journal.py — 티켓 완료를 '받을곳' 문서에 한 줄씩 자동으로 남긴다 (261212-222).

왜 만들었나:
  끝난 티켓은 270건이 넘는데 받을곳 문서는 25건뿐이었다. 완료 요약이 /events 에만
  한 줄로 남아서, 나중에 비슷한 일을 다시 할 때 근거를 찾기 어려웠다.

하는 일:
  완료/ 폴더에서 아직 기록하지 않은 티켓을 찾아, 그날의 '완료기록' 문서에
  한 줄(완료 시각 · 티켓 · 제목 · 담당 · 한 줄 요약 · 티켓 파일명)로 덧붙인다.
  - queue_board.py done 이 끝나면 자동으로 불린다(실시간).
  - 크론(10분)이 한 번 더 돌면서 놓친 것을 채운다(따라잡기).
  - 같은 티켓은 두 번 적지 않는다(상태 파일로 확인).

남기지 않는 것:
  - 티켓 본문 전문. 근거는 '티켓 파일명'으로 완료/ 폴더에서 바로 찾는다.
  - 비밀값. 토큰·비밀번호처럼 보이는 문자열은 가린다.
  - 비밀 파일(.env, auth.json 등)은 열지 않는다.

사용)
  python3 ~/.hermes/scripts/queue_doc_journal.py                  # 새로 끝난 것만
  python3 ~/.hermes/scripts/queue_doc_journal.py --dry-run        # 미리보기(파일 안 씀)
  python3 ~/.hermes/scripts/queue_doc_journal.py --refill         # '요약 없음' 줄 다시 채우기
  python3 ~/.hermes/scripts/queue_doc_journal.py --doc-dir /tmp/d --state /tmp/s.json
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐"))
DOC_DIR = Path(os.environ.get("QUEUE_DOC_DIR", "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치"))
STATE = Path(os.environ.get("QUEUE_DOC_STATE", os.path.expanduser("~/.hermes/state/queue_doc_journal.json")))
AUTHOR = "피클"                      # harness doc 허용 작성자
SECRET_FILES = {".env", "auth.json", "credentials.json", "id_rsa", "id_ed25519"}
EMPTY_MARK = "_(요약 없음 — 원문 확인)_"

DONE_LINE = re.compile(r"^-\s+(?P<ts>\S+)\s+(?P<who>[^\s:]+)\s*:\s*완료\s*[—–-]?\s*(?P<summary>.*)$")
DONE_MARK = re.compile(r"(^완료|완료\s*[—–:：-])")   # '완료 —·완료:' 처럼 끝맺은 줄만 요약으로 인정
LOG_LINE = re.compile(r"^-\s+(?P<ts>\d{4}-\d{2}-\d{2}T\S+)\s+(?:(?P<who>[^\s:]+)\s*:\s*)?(?P<text>.+)$")
SECRET_PAT = re.compile(
    r"(pk_[0-9a-fA-F]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}|(?i:password|passwd|token|secret|api[_\-]?key)\s*[:=]\s*\S+)"
)


# ---------------------------------------------------------------- 공통
def say(msg: str, quiet: bool) -> None:
    if not quiet:
        print(msg, flush=True)


def mask(text: str) -> str:
    """토큰·비밀번호처럼 보이는 값은 가린다."""
    return SECRET_PAT.sub("[가림]", text or "")


def one_line(text: str, limit: int = 220) -> str:
    text = mask(text or "").replace("|", "¦").replace("\n", " ").strip()
    text = re.sub(r"\s{2,}", " ", text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"recorded": {}, "docs": {}}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    __import__("queue_transition").mirror_path(path)  # 270 관문
# ---------------------------------------------------------------- 티켓 읽기
def best_note(body: str) -> tuple[str, str, str]:
    """티켓 본문 기록에서 (담당, 한 줄 요약, 시각)을 고른다.

    ① '완료 —' 줄이 있으면 그것 ② 없으면 기록 중 가장 늦은 시각의 줄.
    """
    done_hit, log_hits = None, []
    for line in body.splitlines():
        s = line.strip()
        if not s.startswith("-"):
            continue
        m = DONE_LINE.match(s)
        if m:
            done_hit = m
            continue
        m2 = LOG_LINE.match(s)
        if m2:
            log_hits.append(m2)
    if done_hit:
        return done_hit.group("who"), done_hit.group("summary").strip(), done_hit.group("ts")
    if log_hits:
        last = max(log_hits, key=lambda m: m.group("ts"))
        return (last.group("who") or ""), (last.group("text") or "").strip(), last.group("ts")
    return "", "", ""


def read_ticket(path: Path) -> dict:
    """티켓 파일에서 기록에 필요한 것만 뽑는다. (본문 전문은 남기지 않는다)"""
    info = {"file": path.name, "id": path.stem, "title": path.stem,
            "who": "", "summary": "", "completed": "", "status": ""}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return info
    meta, body = {}, text
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    info["id"] = meta.get("id") or path.stem
    info["title"] = meta.get("title") or path.stem
    info["status"] = meta.get("status") or ""
    info["completed"] = meta.get("completed_at") or meta.get("completed") or ""
    who, summary, ts = best_note(body)
    info["who"] = who or meta.get("claimed_by") or meta.get("owner") or "?"
    info["summary"] = summary
    if not info["completed"]:
        info["completed"] = ts
    if not info["completed"]:
        try:
            info["completed"] = datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        except OSError:
            info["completed"] = datetime.now().astimezone().isoformat(timespec="seconds")
    return info


def day_of(info: dict) -> str:
    return (info["completed"] or "")[:10] or datetime.now().strftime("%Y-%m-%d")


# ---------------------------------------------------------------- 문서
def new_doc(day: str, doc_dir: Path) -> Path:
    doc_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%H%M")
    path = doc_dir / f"{day}_{stamp}_{AUTHOR}_완료기록.md"
    n = 2
    while path.exists():
        path = doc_dir / f"{day}_{stamp}_{AUTHOR}_완료기록_{n}.md"
        n += 1
    path.write_text(
        f"""\
# {day} 티켓 완료기록

끝난 백로그 티켓을 한 줄씩 자동으로 적어 둔 문서입니다. (261212-222)
완료될 때마다 `queue_board.py` 가 자동으로 덧붙이고, 10분마다 도는 점검이 놓친 것을 채웁니다.

## 이 문서를 쓰는 법
- 비슷한 일을 다시 할 때: 아래 표에서 제목·요약으로 찾고, 마지막 칸 '티켓 파일'을 `백로그_큐/완료/` 에서 열면 원문과 처리 기록이 그대로 있습니다.
- 요약은 그 티켓의 '완료 —' 줄에서 가져옵니다. 완료 줄이 없으면 기록 중 가장 늦은 줄을 씁니다.
- 요약이 비어 있는 줄은 남은 기록도 없던 티켓입니다. 원문을 열어 확인하세요.
- 비밀값(토큰·비밀번호)은 옮기지 않습니다. 필요하면 원문 파일에서 직접 보세요.

| 완료 시각 | 티켓 | 제목 | 담당 | 한 줄 요약 | 티켓 파일 |
|---|---|---|---|---|---|
""",
        encoding="utf-8",
    )
    return path


def doc_for_day(day: str, doc_dir: Path, state: dict) -> Path:
    known = state.get("docs", {}).get(day)
    if known and Path(known).exists():
        return Path(known)
    path = new_doc(day, doc_dir)
    state.setdefault("docs", {})[day] = str(path)
    return path


def row_for(info: dict) -> str:
    when = (info["completed"] or "")[11:16] or "--:--"
    summary = one_line(info["summary"]) or EMPTY_MARK
    return (f"| {when} | {one_line(info['id'], 40)} | {one_line(info['title'], 90)} | "
            f"{one_line(info['who'], 24)} | {summary} | `{one_line(info['file'], 90)}` |\n")


# ---------------------------------------------------------------- 본체
def collect(root: Path, state: dict) -> list[dict]:
    done_dir = root / "완료"
    if not done_dir.is_dir():
        return []
    items = []
    recorded = state.get("recorded", {})
    for path in sorted(done_dir.rglob("*.md")):
        if path.name in SECRET_FILES:
            continue
        if path.name in recorded:      # 이미 적은 티켓은 열지 않는다
            continue
        info = read_ticket(path)
        info["key"] = path.name
        items.append(info)
    items.sort(key=lambda i: i["completed"] or "")
    return items


def refill_note(body: str) -> str:
    """기록 중 '완료'라고 적힌 줄에서 요약만 골라 온다(보류 줄은 쓰지 않는다).

    시각·담당 칸은 이미 적힌 값을 그대로 두고 요약 칸만 바꾸기 때문에,
    줄 전체를 새로 만들 때보다 틀어질 여지가 적다.
    """
    cands = []
    for line in body.splitlines():
        s = line.strip()
        m = LOG_LINE.match(s)
        if not m:
            continue
        text = (m.group("text") or "").strip()
        if text.startswith("보류") or not DONE_MARK.search(text):
            continue
        cands.append((m.group("ts"), text))
    if not cands:
        return ""
    text = max(cands, key=lambda c: c[0])[1]
    return re.sub(r"^완료\s*[—–:-]?\s*", "", text).strip()


def refill(root: Path, state: dict, quiet: bool, dry_run: bool) -> int:
    """이미 적힌 줄 중 '요약 없음'인 것을 원문에서 다시 찾아 요약 칸만 채운다."""
    done_dir = root / "완료"
    fixed, looked = 0, 0
    for key, rec in list(state.get("recorded", {}).items()):
        doc = Path(rec.get("doc", ""))
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8")
        if EMPTY_MARK not in text:
            continue
        needle = f"`{key}` |"
        lines = text.splitlines(keepends=True)
        for i, line in enumerate(lines):
            if needle not in line or EMPTY_MARK not in line:
                continue
            looked += 1
            src = done_dir / key
            if not src.exists():
                cand = list(done_dir.rglob(key))
                if not cand:
                    break
                src = cand[0]
            try:
                body = src.read_text(encoding="utf-8", errors="replace")
            except OSError:
                break
            summary = one_line(refill_note(body))
            if not summary or len(summary) < 8 or summary[0] in ".,·-—:;":
                break
            cells = line.split("|")
            if len(cells) < 7:
                break
            cells[5] = f" {summary} "
            new_line = "|".join(cells)
            if dry_run:
                say(f"[refill 예정] {line.strip()}\n        → {new_line.strip()}", quiet)
                fixed += 1
                break
            lines[i] = new_line
            doc.write_text("".join(lines), encoding="utf-8")
            say(f"[refill] {key} 요약 채움", quiet)
            fixed += 1
            break
    say(f"[refill] 대상 {looked}줄 · 채움 {fixed}줄", quiet)
    return fixed


# ===== LOOP3_QLOG_BEGIN (2026-12-15, 지우 님 승인 "조사기록 done시 루틴화") =====
# 완료된 티켓 1건마다 조사기록(qlog)에 "시간 · 티켓# · 핵심 결과/파일" 1줄을 자동으로 넣는다.
# - queue_board.py 가 잠금(444)이라 그 파일은 건드리지 않는다. 대신 queue_board.py done 이
#   실제로 부르는 이 기록기(실시간)와 10분 크론(따라잡기) 두 길에서 함께 적재한다.
# - 토큰 0원. 같은 티켓은 두 번 적지 않는다(근거 경로·티켓 번호로 확인).
# - 비밀값은 옮기지 않는다(mask() 를 거친다).
import subprocess as _ql_sp
import sqlite3 as _ql_sq

_QLOG_SCRIPT = Path("/home/fred9303/.hermes/scripts/qlog.py")
_QLOG_DB = Path(os.environ.get("QLOG_DB") or os.path.expanduser("~/.hermes/investigation_log.db"))
_QL_NUMMAP = Path("/home/fred9303/.hermes/local_queue/백로그_큐/번호매핑.md")
_QL_BITS = re.compile(r"^[-*]\s*(결과|증거 자리|확인 방법|다시 쓸 것)\s*[:：]\s*(.+)$", re.M)


def _ql_perm_number(tid):
    """내부 번호(261215-62) → 지우 님께 보이는 영구 번호(#669)."""
    try:
        for ln in _QL_NUMMAP.read_text(encoding="utf-8", errors="replace").splitlines():
            g = re.findall(r"\|\s*(#\d+)\s*\|\s*(2612\d\d-\d+)\s*\|", ln)
            for num, t in g:
                if t == tid:
                    return num
    except OSError:
        pass
    return ""


def _ql_known(path, tid):
    try:
        c = _ql_sq.connect("file:%s?mode=ro" % _QLOG_DB, uri=True)
        row = c.execute("SELECT 1 FROM entries WHERE evidence=? OR question LIKE ? LIMIT 1",
                        (str(path), "%" + tid + "%")).fetchone()
        c.close()
        return bool(row)
    except Exception:
        return False


def qlog_one_line(info, src_path=None):
    """완료 티켓 1건을 조사기록에 1줄 넣는다. 실패해도 완료 기록은 그대로 둔다(곁다리)."""
    if not _QLOG_SCRIPT.exists():
        return "no_qlog"
    tid = re.sub(r"^auto_", "", str(info.get("id") or "")).strip()
    if not tid:
        return "no_id"
    path = Path(src_path) if src_path else None
    ev = str(path) if path else ""
    if _ql_known(path or Path(info.get("file", "")), tid):
        return "dup"
    bits = {}
    if path:
        try:
            body = path.read_text(encoding="utf-8", errors="replace")[:6000]
            for k, v in _QL_BITS.findall(body):
                bits.setdefault(k, mask(v.strip())[:180])
        except OSError:
            pass
    num = _ql_perm_number(tid)
    label = num or tid
    q = "[%s] %s" % (label, mask(str(info.get("title") or "")[:80]))
    parts = []
    if info.get("summary"):
        parts.append("결과: " + mask(str(info["summary"])[:200]))
    if bits.get("결과"):
        parts.append("결과(티켓): " + bits["결과"])
    if bits.get("증거 자리"):
        parts.append("증거: " + bits["증거 자리"])
    if bits.get("확인 방법"):
        parts.append("확인: " + bits["확인 방법"])
    if bits.get("다시 쓸 것"):
        parts.append("재사용: " + bits["다시 쓸 것"])
    if ev:
        parts.append("티켓 파일: " + ev)
    ans = " / ".join(parts) or ("완료: " + (ev or info.get("file", "")))
    cmd = [sys.executable, str(_QLOG_SCRIPT), "add", "--q", q, "--a", ans[:900],
           "--ev", ev, "--tags", "완료,자동,티켓", "--agent", str(info.get("who") or ""),
           "--source", "done_hook", "--ttl", "365"]
    if os.environ.get("QLOG_DRY") == "1":
        return "dry:" + q[:40]
    try:
        r = _ql_sp.run(cmd, capture_output=True, text=True, timeout=25)
        return "added" if r.returncode == 0 else "fail(%s)" % r.returncode
    except Exception as e:
        return "err(%s)" % type(e).__name__
# ===== LOOP3_QLOG_END =====


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--doc-dir", default=str(DOC_DIR))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refill", action="store_true", help="'요약 없음' 줄을 원문에서 다시 채운다")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    root, doc_dir, state_path = Path(a.root), Path(a.doc_dir), Path(a.state)
    if not root.is_dir():
        say(f"[skip] 큐 폴더 없음: {root}", a.quiet)
        return 0

    lock_path = state_path.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            say("[skip] 다른 기록 작업이 진행 중", a.quiet)   # 기다리지 않는다
            return 0

        state = load_state(state_path)
        if a.refill:
            refill(root, state, a.quiet, a.dry_run)
            return 0

        items = collect(root, state)[: a.limit]
        if not items:
            say("[ok] 새로 기록할 완료 티켓 없음", a.quiet)
            return 0
        if a.dry_run:
            say(f"[dry-run] 기록 대상 {len(items)}건", a.quiet)
            for info in items:
                say(row_for(info).rstrip(), a.quiet)
            return 0

        written = {}
        qlog_results = {}
        for info in items:
            day = day_of(info)
            path = doc_for_day(day, doc_dir, state)
            with open(path, "a", encoding="utf-8") as f:
                f.write(row_for(info))
            state.setdefault("recorded", {})[info["key"]] = {
                "id": info["id"], "at": info["completed"], "doc": str(path)}
            # 조사기록(qlog) 1줄 적립 — 같은 티켓은 두 번 적지 않는다.
            try:
                _qsrc = root / "완료" / info["key"]
                _qres = qlog_one_line(info, _qsrc if _qsrc.exists() else None)
                qlog_results[_qres.split("(")[0]] = qlog_results.get(_qres.split("(")[0], 0) + 1
            except Exception:
                qlog_results["err"] = qlog_results.get("err", 0) + 1
            written[path.name] = written.get(path.name, 0) + 1
        save_state(state_path, state)
        for name, count in written.items():
            say(f"[ok] {name} ← {count}줄 기록", a.quiet)
        if qlog_results:
            say("[qlog] " + " · ".join(f"{k} {v}" for k, v in sorted(qlog_results.items())), a.quiet)
        return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    try:
        _rc = main()
        # 2026-12-13 muse2: --quiet 여도 한 줄은 남긴다. 기록이 없으면 감시자가
        # '멈춘 일정'으로 오해해 30분마다 다시 돌리고 알림까지 보냈다.
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [heartbeat] queue_doc_journal rc={_rc}", flush=True)
        sys.exit(_rc)
    except BrokenPipeError:      # head 등으로 잘라 볼 때 조용히 끝난다
        try:
            sys.stdout.close()
        except Exception:
            pass
        sys.exit(0)
