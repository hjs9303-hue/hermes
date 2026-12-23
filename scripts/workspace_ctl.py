#!/usr/bin/env python3
"""workspace_ctl.py — 디지털 작업 공간(공통 작업 공간·결과물 버전·중단 후 재개) CLI. 261217-DWS01 (pickle_2).

새 파일이다. 기존 444 공용 스크립트(queue_board.py, server.py, routes/* 등)는 건드리지 않는다.

작업 공간 루트: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/작업공간/<task-id>/  (WORKSPACE_ROOT 로 바꿀 수 있음)
  workspace.json   지금 상태: 단계·소유자·임대·체크포인트·산출물·인계
  history.jsonl    변경 이력(추가만)
  files/           작업 파일(원본·수정본)
  deliverables/    결과물 버전: original/ revision/ final/
  final/           최종본 사본

기존 자원 연결(읽기/미러만, 새 DB·서비스 없음):
  - Redis(127.0.0.1:6379): 임대 미러 키 hermes:workspace:lease:<task> (best-effort, 실패해도 동작에 영향 없음)
  - ~/.hermes/state/tickets_wal.db: 티켓 상태 읽기(읽기 전용)  → status --links
  - /mnt/.../04_에이전트_협업/events.jsonl: 마지막 이벤트 읽기 → status --links
  - 피클_받을곳/: deliver --nas-receive 로 최종본 전달

명령:
  init      --task T --title "..." --owner A [--stage S] [--stages "a,b,c"] [--lease-ttl 900]
  save      --task T --by A --stage STAGE [--note N] [--next X] [--file PATH ...] [--kind original|revision]
  checkpoint (save 와 같음)
  status    --task T [--json] [--links]
  handoff   --task T --from A --to B [--next X] [--did D] [--note N] [--refs "a;b"] [--allow-incomplete]
  resume    --task T --by B [--lease-ttl N] [--json]
  deliver   --task T --by A --file PATH --kind original|revision|final [--note N] [--name N] [--nas-receive] [--json]
  verify    --task T                 체크포인트 해시 사슬·산출물 파일·최종본 확인
  list                               작업 공간 목록
  selftest                           temp 루트에서 전 기능 자체 점검
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
DEFAULT_ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/작업공간")
DEFAULT_RECEIVE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/피클_받을곳")
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
TICKETS_WAL = HOME / ".hermes/state/tickets_wal.db"
SCHEMA = "hermes.workspace.v1"
KINDS = ("original", "revision", "final")
HANDOFF_FIELDS = ("무엇을 했나", "어디까지 했나", "다음 할 일", "참고 파일", "체크포인트 id")


def ws_root() -> Path:
    return Path(os.environ.get("WORKSPACE_ROOT") or DEFAULT_ROOT)


def receive_dir() -> Path:
    return Path(os.environ.get("WORKSPACE_RECEIVE_DIR") or DEFAULT_RECEIVE)


def now_dt() -> datetime:
    return datetime.now(KST)


def iso(dt: datetime | None = None) -> str:
    return (dt or now_dt()).isoformat(timespec="seconds")


def parse_iso(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def safe_task(task: str) -> str:
    t = task.strip()
    if not t or "/" in t or t in (".", "..") or ".." in t or "\x00" in t:
        raise SystemExit(f"잘못된 task id: {task!r}")
    return t


def ws_dir(task: str) -> Path:
    return ws_root() / safe_task(task)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def short(sha: str) -> str:
    return sha.split(":")[-1][:12]


@contextlib.contextmanager
def locked(wsdir: Path):
    lockf = open(wsdir / ".lock", "w")
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(lockf, fcntl.LOCK_UN)
        finally:
            lockf.close()


def load_ws(wsdir: Path) -> dict:
    return json.loads((wsdir / "workspace.json").read_text("utf-8"))


def write_ws(wsdir: Path, ws: dict) -> None:
    ws["updated"] = iso()
    tmp = wsdir / "workspace.json.tmp"
    tmp.write_text(json.dumps(ws, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, wsdir / "workspace.json")


def hist(wsdir: Path, ws: dict, by: str, action: str, **detail) -> None:
    row = {"at": iso(), "task": ws.get("task"), "by": by, "action": action, "rev": ws.get("revision")}
    row.update(detail)
    with open(wsdir / "history.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def lease_alive(ws: dict) -> bool:
    try:
        return parse_iso(ws["lease_until"]) > now_dt()
    except Exception:
        return False


def lease_left_sec(ws: dict) -> int:
    try:
        return max(0, int((parse_iso(ws["lease_until"]) - now_dt()).total_seconds()))
    except Exception:
        return 0


def renew_lease(ws: dict, ttl: int | None = None) -> None:
    ttl = int(ttl or ws.get("lease_ttl") or 900)
    ws["lease_ttl"] = ttl
    ws["lease_until"] = iso(now_dt() + timedelta(seconds=ttl))


def redis_mirror(ws: dict) -> bool:
    """임대를 기존 Redis에 비춰 둔다(실패해도 무시). 새 DB 아님."""
    if os.environ.get("WORKSPACE_NO_REDIS") == "1":
        return False
    try:
        import redis  # type: ignore

        r = redis.Redis(host="127.0.0.1", port=6379, db=0, socket_connect_timeout=0.4, socket_timeout=0.4)
        ttl = max(1, lease_left_sec(ws))
        r.set(f"hermes:workspace:lease:{ws['task']}", ws["owner"], ex=ttl)
        r.hset(
            f"hermes:workspace:{ws['task']}",
            mapping={
                "owner": ws["owner"],
                "stage": ws.get("stage", ""),
                "revision": str(ws.get("revision", 0)),
                "updated": ws.get("updated", ""),
                "lease_until": ws.get("lease_until", ""),
            },
        )
        r.expire(f"hermes:workspace:{ws['task']}", max(ttl, 86400))
        return True
    except Exception:
        return False


def cp_hash(prev_hash: str, payload: dict) -> str:
    h = hashlib.sha256()
    h.update((prev_hash or "").encode("utf-8"))
    h.update(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return "sha256:" + h.hexdigest()


def copy_versioned(src: Path, dest_dir: Path, name: str) -> tuple[Path, str, bool]:
    """같은 내용이면 그대로 재사용, 다르면 _v2, _v3... 로 새로 복사."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    sha = sha256_file(src)
    dest = dest_dir / name
    if dest.exists() and sha256_file(dest) == sha:
        return dest, sha, False
    stem, suf = os.path.splitext(name)
    i = 2
    while dest.exists():
        if sha256_file(dest) == sha:
            return dest, sha, False
        dest = dest_dir / f"{stem}_v{i}{suf}"
        i += 1
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    return dest, sha, True


def rel_to(wsdir: Path, p: Path) -> str:
    try:
        return str(p.resolve().relative_to(wsdir.resolve()))
    except Exception:
        return str(p)


def lease_check(ws: dict, by: str) -> str | None:
    """쓰기 권한 확인. 문제 있으면 사유 문자열, 없으면 None."""
    if ws.get("owner") != by:
        state = "임대 살아있음" if lease_alive(ws) else "임대 만료"
        return f"소유권 없음: 지금 소유자={ws.get('owner')}({state}, ~{ws.get('lease_until')}) · 요청={by} · resume 또는 handoff 를 먼저 하세요"
    if not lease_alive(ws):
        return f"임대 만료: 소유자 {by} 의 임대가 {ws.get('lease_until')} 에 끝났습니다 · resume 으로 다시 잡으세요"
    return None


def last_cp(ws: dict) -> dict | None:
    return ws["checkpoints"][-1] if ws.get("checkpoints") else None


def completed_stages(ws: dict) -> list[str]:
    out: list[str] = []
    for c in ws.get("checkpoints", []):
        st = c.get("stage")
        if st and st not in out:
            out.append(st)
    return out


# ------------------------------------------------------------------ commands


def cmd_init(a) -> int:
    task = safe_task(a.task)
    d = ws_dir(task)
    if (d / "workspace.json").exists() and not a.force:
        print(f"이미 있습니다: {d}")
        return 2
    d.mkdir(parents=True, exist_ok=True)
    for sub in ("files", "deliverables", "final"):
        (d / sub).mkdir(exist_ok=True)
    ttl = int(a.lease_ttl)
    ws = {
        "schema": SCHEMA,
        "task": task,
        "title": a.title,
        "stage": a.stage or "시작",
        "owner": a.owner,
        "owner_since": iso(),
        "lease_until": iso(now_dt() + timedelta(seconds=ttl)),
        "lease_ttl": ttl,
        "created": iso(),
        "updated": iso(),
        "revision": 1,
        "plan_stages": [s.strip() for s in (a.stages or "").split(",") if s.strip()],
        "next": a.next or "",
        "checkpoints": [],
        "artifacts": [],
        "handoffs": [],
        "handoff": None,
        "resume_log": [],
        "path": str(d),
    }
    with locked(d):
        write_ws(d, ws)
        hist(d, ws, a.owner, "init", title=a.title, stage=ws["stage"])
    redis_mirror(ws)
    print(f"작업 공간 준비: {d}")
    print(f"  소유자={a.owner} · 단계={ws['stage']} · 임대 ~{ws['lease_until']} ({ttl}s)")
    if ws["plan_stages"]:
        print(f"  단계 계획: {' → '.join(ws['plan_stages'])}")
    return 0


def _do_save(a) -> int:
    d = ws_dir(a.task)
    if not (d / "workspace.json").exists():
        print(f"작업 공간이 없습니다: {d}")
        return 2
    files_in = list(a.file or [])
    by = a.by
    with locked(d):
        ws = load_ws(d)
        err = lease_check(ws, by)
        if err:
            print("거부: " + err)
            return 3
        stage = a.stage
        ws["stage"] = stage
        if a.next is not None:
            ws["next"] = a.next
        saved = []
        for fp in files_in:
            src = Path(fp).expanduser()
            if not src.is_file():
                print(f"파일 없음: {fp}")
                return 2
            name = Path(a.name).name if (a.name and len(files_in) == 1) else src.name
            dest, sha, copied = copy_versioned(src, d / "files", name)
            existing = [x for x in ws["artifacts"] if x["name"] == name]
            kind = a.kind or ("revision" if existing else "original")
            if kind not in ("original", "revision"):
                print("save 의 --kind 는 original|revision 만 됩니다 (최종본은 deliver)")
                return 2
            if existing and existing[-1]["kind"] == kind and existing[-1]["sha256"] == sha:
                art = existing[-1]
            else:
                ver = (max([x["version"] for x in existing]) if existing else 0) + 1
                art = {
                    "id": f"art-{len(ws['artifacts']) + 1:03d}",
                    "name": name,
                    "kind": kind,
                    "version": ver,
                    "rel": rel_to(d, dest),
                    "by": by,
                    "at": iso(),
                    "sha256": sha,
                    "bytes": dest.stat().st_size,
                    "note": a.note or "",
                    "source": str(src),
                }
                ws["artifacts"].append(art)
            saved.append({"name": name, "rel": rel_to(d, dest), "sha256": sha, "bytes": dest.stat().st_size,
                          "kind": art["kind"], "version": art["version"], "copied": copied})
        prev = last_cp(ws)["hash"] if last_cp(ws) else ""
        seq = len(ws["checkpoints"]) + 1
        cp = {
            "id": f"cp-{seq:03d}",
            "seq": seq,
            "at": iso(),
            "by": by,
            "stage": stage,
            "note": a.note or "",
            "next": ws.get("next", ""),
            "files": [{k: s[k] for k in ("name", "rel", "sha256", "bytes")} for s in saved],
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "host": socket.gethostname(),
            "cmdline": " ".join(sys.argv)[:180],
            "prev_hash": prev,
        }
        payload = {k: cp[k] for k in ("seq", "by", "stage", "note", "next", "files", "at")}
        cp["hash"] = cp_hash(prev, payload)
        ws["checkpoints"].append(cp)
        renew_lease(ws)
        ws["revision"] += 1
        write_ws(d, ws)
        hist(d, ws, by, "save", stage=stage, checkpoint=cp["id"], files=[s["name"] for s in saved], note=a.note or "")
    redis_mirror(ws)
    for s in saved:
        print(f"  파일 {s['name']} → {s['rel']} ({s['kind']} v{s['version']}, sha {short(s['sha256'])})")
    print(f"체크포인트 {cp['id']} 저장 · 단계={stage} · by={by} · 해시 {short(cp['hash'])} · 임대 ~{ws['lease_until']}")
    if a.json:
        print(json.dumps({"ok": True, "checkpoint": cp, "artifacts": saved}, ensure_ascii=False))
    return 0


def cmd_save(a) -> int:
    return _do_save(a)


def cmd_status(a) -> int:
    d = ws_dir(a.task)
    if not (d / "workspace.json").exists():
        print(f"작업 공간이 없습니다: {d}")
        return 2
    ws = load_ws(d)
    if a.json:
        print(json.dumps(ws, ensure_ascii=False, indent=2))
        return 0
    alive = lease_alive(ws)
    cps = ws.get("checkpoints", [])
    arts = ws.get("artifacts", [])
    print(f"작업 공간 {ws['task']} — 「{ws['title']}」")
    print(f"단계: {ws['stage']} · 소유자: {ws['owner']} (임대 {'살아있음' if alive else '만료'} ~{ws['lease_until']}, 남은 {lease_left_sec(ws)}초) · rev {ws['revision']}")
    if ws.get("plan_stages"):
        done = completed_stages(ws)
        rem = [s for s in ws["plan_stages"] if s not in done]
        print(f"계획 단계: {' → '.join(ws['plan_stages'])} · 완료 {len(done)}/{len(ws['plan_stages'])} · 남음: {', '.join(rem) or '없음'}")
    print(f"체크포인트 {len(cps)}개" + ("".join([f"\n  - {c['id']} [{c['stage']}] {c['at'][11:16]} {c['by']} · {c['note'][:50]}" for c in cps[-3:]])))
    if arts:
        cnt = {k: sum(1 for x in arts if x["kind"] == k) for k in KINDS}
        print(f"산출물 {len(arts)}개 (원본 {cnt['original']} · 수정본 {cnt['revision']} · 최종본 {cnt['final']})")
        for x in arts[-4:]:
            print(f"  - {x['id']} {x['kind']} v{x['version']} {x['name']} [{x['rel']}] sha {short(x['sha256'])} by {x['by']}")
        finals = [x for x in arts if x["kind"] == "final"]
        if finals:
            print(f"최종본: {', '.join(x.get('final_rel') or x['rel'] for x in finals)}")
    else:
        print("산출물 0개")
    if ws.get("next"):
        print(f"다음 할 일: {ws['next']}")
    ho = ws.get("handoff")
    if ho:
        print(f"마지막 인계: {ho['id']} {ho['from']} → {ho['to']} @{ho['at'][11:16]} · 체크포인트 {ho.get('checkpoint')} · 누락 {len(ho.get('missing', []))}/5")
    if a.links:
        print("연결(읽기 전용):")
        t = _link_ticket(ws["task"])
        print("  - 티켓: " + (f"{t['folder']} · claimed_by={t['claimed_by'] or '-'} · lease_until={t['lease_until'] or '-'}" if t else "없음"))
        ev = _link_event(ws["task"])
        print("  - 마지막 이벤트: " + (f"{ev.get('status')} @{ev.get('ts') or ev.get('at')} — {str(ev.get('summary', ''))[:60]}" if ev else "없음"))
    return 0


def _link_ticket(task: str):
    try:
        if TICKETS_WAL.exists():
            c = sqlite3.connect(f"file:{TICKETS_WAL}?mode=ro", uri=True, timeout=2)
            row = c.execute("select folder,status,owner,claimed_by,lease_until from tickets where id=?", (task,)).fetchone()
            c.close()
            if row:
                return {"folder": row[0], "status": row[1], "owner": row[2], "claimed_by": row[3], "lease_until": row[4]}
    except Exception:
        pass
    return None


def _link_event(task: str):
    try:
        if not EVENTS.exists():
            return None
        size = EVENTS.stat().st_size
        with open(EVENTS, "rb") as f:
            f.seek(max(0, size - 512 * 1024))
            data = f.read().decode("utf-8", "replace")
        found = None
        for line in data.splitlines():
            try:
                e = json.loads(line)
            except Exception:
                continue
            if task in str(e.get("task", "")):
                found = e
        return found
    except Exception:
        return None


def cmd_handoff(a) -> int:
    d = ws_dir(a.task)
    if not (d / "workspace.json").exists():
        print(f"작업 공간이 없습니다: {d}")
        return 2
    if a.from_ != a.to:
        pass
    else:
        print("거부: from 과 to 가 같습니다")
        return 2
    with locked(d):
        ws = load_ws(d)
        if ws.get("owner") != a.from_:
            print(f"거부: 인계자 {a.from_} 가 지금 소유자가 아닙니다(소유자={ws.get('owner')})")
            return 3
        if not lease_alive(ws):
            print(f"거부: {a.from_} 의 임대가 만료됐습니다(~{ws.get('lease_until')}) · resume 으로 다시 잡은 뒤 인계하세요")
            return 3
        cp = last_cp(ws)
        arts = ws.get("artifacts", [])
        did = (a.did or "").strip() or (cp.get("note", "").strip() if cp else "")
        where = cp.get("stage", "") if cp else ""
        nxt = (a.next or "").strip()
        if a.refs:
            refs = [s.strip() for s in a.refs.replace(",", ";").split(";") if s.strip()]
        else:
            refs = [x["name"] for x in arts]
        cpid = cp["id"] if cp else ""
        fields = {"무엇을 했나": did, "어디까지 했나": where, "다음 할 일": nxt, "참고 파일": refs, "체크포인트 id": cpid}
        missing = [k for k in HANDOFF_FIELDS if not fields[k]]
        if missing and not a.allow_incomplete:
            print("거부: 인계 필수 필드 누락 — " + ", ".join(missing) + " (--allow-incomplete 로 누락을 남기고 인계할 수 있음)")
            return 4
        seq = len(ws.get("handoffs", [])) + 1
        rec = {
            "id": f"ho-{seq:03d}",
            "seq": seq,
            "at": iso(),
            "from": a.from_,
            "to": a.to,
            "stage": ws["stage"],
            "checkpoint": cpid,
            "did": did,
            "where": where,
            "next": nxt,
            "refs": refs,
            "note": a.note or "",
            "missing": missing,
            "complete": not missing,
            "pid": os.getpid(),
            "host": socket.gethostname(),
        }
        ws.setdefault("handoffs", []).append(rec)
        ws["handoff"] = rec
        ws["owner"] = a.to
        ws["owner_since"] = iso()
        if nxt:
            ws["next"] = nxt
        renew_lease(ws, int(a.lease_ttl) if a.lease_ttl else None)
        ws["revision"] += 1
        write_ws(d, ws)
        hist(d, ws, a.from_, "handoff", to=a.to, handoff=rec["id"], missing=missing)
    redis_mirror(ws)
    print(f"인계 {rec['id']}: {a.from_} → {a.to} · 체크포인트 {cpid} · 단계={where} · 누락 {len(missing)}/5 · 임대 ~{ws['lease_until']}")
    print(f"  다음 할 일: {nxt or '(없음)'}")
    print(f"  참고 파일 {len(refs)}개: {', '.join(refs[:5])}{' …' if len(refs) > 5 else ''}")
    if a.json:
        print(json.dumps(rec, ensure_ascii=False))
    return 0


def cmd_resume(a) -> int:
    d = ws_dir(a.task)
    if not (d / "workspace.json").exists():
        print(f"작업 공간이 없습니다: {d}")
        return 2
    with locked(d):
        ws = load_ws(d)
        prev_owner = ws.get("owner")
        if prev_owner == a.by:
            renew_lease(ws, int(a.lease_ttl) if a.lease_ttl else None)
            reason = "self"
            ws["revision"] += 1
            write_ws(d, ws)
            hist(d, ws, a.by, "resume_self", lease_until=ws["lease_until"])
            taken = False
        elif lease_alive(ws):
            print(f"거부: 소유자 {prev_owner} 의 임대가 아직 살아있습니다(~{ws['lease_until']}, 남은 {lease_left_sec(ws)}초) · 소유권 충돌")
            return 3
        else:
            reason = "lease_expired"
            ws["owner"] = a.by
            ws["owner_since"] = iso()
            renew_lease(ws, int(a.lease_ttl) if a.lease_ttl else None)
            ws.setdefault("resume_log", []).append({"at": iso(), "by": a.by, "prev_owner": prev_owner, "reason": reason})
            ws["revision"] += 1
            write_ws(d, ws)
            hist(d, ws, a.by, "resume_takeover", prev_owner=prev_owner, lease_until=ws["lease_until"])
            taken = True
    redis_mirror(ws)
    cp = last_cp(ws)
    done = completed_stages(ws)
    plan = ws.get("plan_stages") or []
    remaining = [s for s in plan if s not in done] if plan else []
    out = {
        "ok": True,
        "task": ws["task"],
        "by": a.by,
        "took_over": taken,
        "reason": reason,
        "prev_owner": prev_owner,
        "lease_until": ws["lease_until"],
        "resume_from": cp["id"] if cp else None,
        "last_checkpoint": cp,
        "completed_stages": done,
        "skip_stages": done,
        "remaining_stages": remaining,
        "next": ws.get("next", ""),
        "artifacts": [{"name": x["name"], "kind": x["kind"], "rel": x["rel"], "sha256": x["sha256"]} for x in ws.get("artifacts", [])],
    }
    print(f"resume: {a.by} {'인수(임대 만료 후)' if taken else '이어가기'} · 마지막 체크포인트 {cp['id'] if cp else '없음'} [{cp['stage'] if cp else '-'}] · 이미 끝낸 단계 {len(done)}개는 다시 하지 않음: {', '.join(done) or '없음'}")
    if plan:
        print(f"  남은 단계: {', '.join(remaining) or '없음'}")
    print(f"  다음 할 일: {ws.get('next') or '(없음)'}")
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    return 0


def cmd_deliver(a) -> int:
    d = ws_dir(a.task)
    if not (d / "workspace.json").exists():
        print(f"작업 공간이 없습니다: {d}")
        return 2
    src = Path(a.file).expanduser()
    if not src.is_file():
        print(f"파일 없음: {a.file}")
        return 2
    if a.kind not in KINDS:
        print("kind 는 original|revision|final")
        return 2
    name = Path(a.name).name if a.name else src.name
    with locked(d):
        ws = load_ws(d)
        err = lease_check(ws, a.by)
        if err:
            print("거부: " + err)
            return 3
        existing = [x for x in ws["artifacts"] if x["name"] == name]
        sha = sha256_file(src)
        same = [x for x in existing if x["kind"] == a.kind and x["sha256"] == sha]
        if same and a.kind != "final":
            art = same[-1]
            print(f"이미 같은 파일이 있습니다: {art['id']} {art['kind']} v{art['version']} {art['rel']} (sha {short(sha)})")
            if a.json:
                print(json.dumps(art, ensure_ascii=False))
            return 0
        dest, sha, copied = copy_versioned(src, d / "deliverables" / a.kind, name)
        ver = (max([x["version"] for x in existing]) if existing else 0) + 1
        art = {
            "id": f"art-{len(ws['artifacts']) + 1:03d}",
            "name": name,
            "kind": a.kind,
            "version": ver,
            "rel": rel_to(d, dest),
            "by": a.by,
            "at": iso(),
            "sha256": sha,
            "bytes": dest.stat().st_size,
            "note": a.note or "",
            "source": str(src),
        }
        if a.kind == "final":
            fdest, fsha, fcopied = copy_versioned(dest, d / "final", dest.name)
            art["final_rel"] = rel_to(d, fdest)
            if a.nas_receive:
                recv = receive_dir()
                recv.mkdir(parents=True, exist_ok=True)
                rname = f"{now_dt().strftime('%Y-%m-%d_%H%M')}_피클_{name}"
                rdest, rsha, _ = copy_versioned(dest, recv, rname)
                art["receive_path"] = str(rdest)
        ws["artifacts"].append(art)
        renew_lease(ws)
        ws["revision"] += 1
        write_ws(d, ws)
        hist(d, ws, a.by, "deliver", artifact=art["id"], kind=a.kind, name=name, version=ver, sha256=sha,
             final_rel=art.get("final_rel"), receive_path=art.get("receive_path"))
    redis_mirror(ws)
    print(f"납품 {art['id']} · {a.kind} v{ver} · {name} → {art['rel']} (sha {short(sha)}, {art['bytes']}B)")
    if art.get("final_rel"):
        print(f"  최종본 사본: {art['final_rel']}")
    if art.get("receive_path"):
        print(f"  피클_받을곳 전달: {art['receive_path']}")
    if a.json:
        print(json.dumps(art, ensure_ascii=False))
    return 0


def cmd_verify(a) -> int:
    d = ws_dir(a.task)
    if not (d / "workspace.json").exists():
        print(f"작업 공간이 없습니다: {d}")
        return 2
    ws = load_ws(d)
    problems = []
    prev = ""
    for c in ws.get("checkpoints", []):
        payload = {k: c.get(k) for k in ("seq", "by", "stage", "note", "next", "files", "at")}
        if c.get("prev_hash", "") != prev:
            problems.append(f"{c['id']}: prev_hash 불일치")
        if cp_hash(prev, payload) != c.get("hash"):
            problems.append(f"{c['id']}: 해시 불일치(내용이 바뀜)")
        prev = c.get("hash", "")
    for x in ws.get("artifacts", []):
        p = d / x["rel"]
        if not p.exists():
            problems.append(f"{x['id']}: 파일 없음 {x['rel']}")
        elif sha256_file(p) != x["sha256"]:
            problems.append(f"{x['id']}: 파일 해시 불일치 {x['rel']}")
        if x.get("final_rel"):
            fp = d / x["final_rel"]
            if not fp.exists() or sha256_file(fp) != x["sha256"]:
                problems.append(f"{x['id']}: 최종본 사본 불일치 {x['final_rel']}")
    if problems:
        print("verify 실패:")
        for p in problems:
            print("  - " + p)
        return 1
    print(f"verify 통과: 체크포인트 {len(ws.get('checkpoints', []))}개 해시 사슬 정상 · 산출물 {len(ws.get('artifacts', []))}개 파일 일치 · 최종본 {sum(1 for x in ws.get('artifacts', []) if x['kind'] == 'final')}개")
    return 0


def cmd_list(a) -> int:
    root = ws_root()
    if not root.exists():
        print("작업 공간 루트 없음")
        return 0
    n = 0
    for p in sorted(root.iterdir()):
        wf = p / "workspace.json"
        if not wf.exists():
            continue
        try:
            ws = json.loads(wf.read_text("utf-8"))
        except Exception:
            continue
        n += 1
        print(f"{ws['task']} · {ws['stage']} · 소유자 {ws['owner']} ({'임대 살아있음' if lease_alive(ws) else '만료'}) · 체크포인트 {len(ws.get('checkpoints', []))} · 산출물 {len(ws.get('artifacts', []))}")
    if n == 0:
        print("작업 공간 없음")
    return 0


# ------------------------------------------------------------------ selftest


def _run(args, env=None, timeout=60):
    e = dict(os.environ)
    if env:
        e.update(env)
    t0 = time.time()
    r = subprocess.run([sys.executable, __file__] + args, capture_output=True, text=True, env=e, timeout=timeout)
    return r.returncode, r.stdout.strip(), r.stderr.strip(), int((time.time() - t0) * 1000)


def cmd_selftest(a) -> int:
    tmp = tempfile.mkdtemp(prefix="ws_selftest_")
    root = os.path.join(tmp, "root")
    recv = os.path.join(tmp, "receive")
    env = {"WORKSPACE_ROOT": root, "WORKSPACE_RECEIVE_DIR": recv, "WORKSPACE_NO_REDIS": "1"}
    work = Path(tmp) / "work"
    work.mkdir()
    results = []

    def check(name, cond, extra=""):
        results.append((name, bool(cond), extra))
        print(f"{'PASS' if cond else 'FAIL'} · {name}" + (f" · {extra}" if extra and not cond else ""))

    try:
        # 1 init
        rc, out, err, ms = _run(["init", "--task", "ST-1", "--title", "셀프점검", "--owner", "A", "--stage", "조사",
                                  "--stages", "조사,분석,제작", "--lease-ttl", "60"], env)
        d = Path(root) / "ST-1"
        check("1 init 생성", rc == 0 and (d / "workspace.json").exists() and (d / "history.jsonl").exists()
              and (d / "files").is_dir() and (d / "deliverables").is_dir() and (d / "final").is_dir(), out + err)
        # 2 non-owner save refused
        f1 = work / "메모.md"
        f1.write_text("v1 내용", "utf-8")
        rc, out, err, _ = _run(["save", "--task", "ST-1", "--by", "B", "--stage", "조사", "--file", str(f1)], env)
        check("2 비소유자 save 거부 rc=3", rc == 3, f"rc={rc} {out}")
        # 3 owner save → cp-001 original
        rc, out, err, _ = _run(["save", "--task", "ST-1", "--by", "A", "--stage", "조사", "--note", "조사 마침", "--file", str(f1)], env)
        ws = json.loads((d / "workspace.json").read_text("utf-8"))
        check("3 save cp-001·원본 등록", rc == 0 and len(ws["checkpoints"]) == 1 and ws["artifacts"][0]["kind"] == "original"
              and ws["checkpoints"][0]["pid"] > 0, f"rc={rc} {out}")
        # 4 same name changed → revision v2
        f1.write_text("v2 수정 내용", "utf-8")
        rc, out, err, _ = _run(["save", "--task", "ST-1", "--by", "A", "--stage", "분석", "--note", "분석 수정", "--file", str(f1)], env)
        ws = json.loads((d / "workspace.json").read_text("utf-8"))
        check("4 같은 이름 수정 → revision v2", rc == 0 and ws["artifacts"][-1]["kind"] == "revision" and ws["artifacts"][-1]["version"] == 2, out)
        # 5 handoff complete
        rc, out, err, _ = _run(["handoff", "--task", "ST-1", "--from", "A", "--to", "B", "--next", "제작으로"], env)
        ws = json.loads((d / "workspace.json").read_text("utf-8"))
        check("5 handoff 완전(누락 0·소유권 B)", rc == 0 and ws["owner"] == "B" and ws["handoff"]["missing"] == [], f"rc={rc} {out}")
        # 6 resume by C while lease alive → rc 3
        rc, out, err, _ = _run(["resume", "--task", "ST-1", "--by", "C"], env)
        check("6 살아있는 임대에 다른 AI resume 거부 rc=3", rc == 3, f"rc={rc} {out}")
        # 7 handoff missing fields detection
        rc, out, err, _ = _run(["init", "--task", "ST-2", "--title", "누락검사", "--owner", "A"], env)
        rc, out, err, _ = _run(["handoff", "--task", "ST-2", "--from", "A", "--to", "B", "--allow-incomplete"], env)
        ws2 = json.loads((Path(root) / "ST-2" / "workspace.json").read_text("utf-8"))
        m = ws2["handoff"]["missing"]
        check("7 빠진 인계 필드 누락으로 셈(5개)", rc == 0 and len(m) == 5, f"rc={rc} missing={m}")
        rc2, out2, _, _ = _run(["handoff", "--task", "ST-2", "--from", "B", "--to", "A"], env)
        check("7b 누락 있는 handoff 기본 거부 rc=4", rc2 == 4, f"rc={rc2} {out2}")
        # 8 lease expiry → resume takeover
        rc, out, err, _ = _run(["init", "--task", "ST-3", "--title", "만료검사", "--owner", "A", "--stages", "조사,분석,제작", "--lease-ttl", "3"], env)
        rc_save, out_save, err_save, _ = _run(["save", "--task", "ST-3", "--by", "A", "--stage", "조사", "--note", "조사", "--file", str(f1)], env)
        for _ in range(200):
            ws3 = json.loads((Path(root) / "ST-3" / "workspace.json").read_text("utf-8"))
            if parse_iso(ws3["lease_until"]) <= now_dt():
                break
            time.sleep(0.05)
        rc, out, err, _ = _run(["resume", "--task", "ST-3", "--by", "C", "--lease-ttl", "60", "--json"], env)
        ws3 = json.loads((Path(root) / "ST-3" / "workspace.json").read_text("utf-8"))
        check("8 임대 만료 후 다른 AI resume 인수·완료 단계 반환", rc == 0 and rc_save == 0 and ws3["owner"] == "C" and len(ws3["checkpoints"]) == 1 and "조사" in out and ws3["resume_log"][-1]["prev_owner"] == "A", f"rc={rc} save={rc_save} {out_save[:120]} {out[:200]}")
        # 9 deliver kinds
        d1 = work / "원본.md"; d1.write_text("원본", "utf-8")
        d2 = work / "원본.md"; d2.write_text("수정본", "utf-8")
        d3 = work / "최종.md"; d3.write_text("최종 내용입니다", "utf-8")
        r1 = _run(["deliver", "--task", "ST-3", "--by", "C", "--file", str(d1), "--kind", "original", "--name", "보고서.md"], env)
        r2 = _run(["deliver", "--task", "ST-3", "--by", "C", "--file", str(d2), "--kind", "revision", "--name", "보고서.md"], env)
        r3 = _run(["deliver", "--task", "ST-3", "--by", "C", "--file", str(d3), "--kind", "final", "--name", "보고서.md", "--nas-receive"], env)
        ws3 = json.loads((Path(root) / "ST-3" / "workspace.json").read_text("utf-8"))
        kinds = [(x["kind"], x["version"]) for x in ws3["artifacts"] if x["name"] == "보고서.md"]
        fin = [x for x in ws3["artifacts"] if x["kind"] == "final"][0]
        check("9 deliver 원본·수정본·최종본 구분 + final/ + 피클_받을곳",
              r1[0] == 0 and r2[0] == 0 and r3[0] == 0 and kinds == [("original", 1), ("revision", 2), ("final", 3)]
              and (Path(root) / "ST-3" / fin["final_rel"]).exists() and os.path.exists(fin["receive_path"])
              and sha256_file(Path(fin["receive_path"])) == fin["sha256"], f"{r1[1]} | {r2[1]} | {r3[1]}")
        # 10 verify + tamper detect
        rc, out, err, _ = _run(["verify", "--task", "ST-3"], env)
        check("10 verify 해시 사슬 통과", rc == 0 and "체크포인트 1개" in out, out)
        p = Path(root) / "ST-3" / "workspace.json"
        w = json.loads(p.read_text("utf-8")); w["checkpoints"][0]["note"] = "몰래 바꿈"; p.write_text(json.dumps(w, ensure_ascii=False), "utf-8")
        rc, out, err, _ = _run(["verify", "--task", "ST-3"], env)
        check("10b 내용 변조 verify 가 잡음 rc=1", rc == 1, out)
        # 11 status --links --json
        rc, out, err, _ = _run(["status", "--task", "ST-1", "--links"], env)
        rc2, outj, _, _ = _run(["status", "--task", "ST-1", "--json"], env)
        check("11 status --links 텍스트·--json", rc == 0 and "연결(읽기 전용)" in out and json.loads(outj)["task"] == "ST-1", out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, c, _ in results if c)
    print(f"selftest: {ok}/{len(results)} 통과")
    return 0 if ok == len(results) else 1


# ------------------------------------------------------------------ parser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="workspace_ctl.py", description="디지털 작업 공간 CLI (261217-DWS01)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="작업 공간 만들기")
    s.add_argument("--task", required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--owner", required=True)
    s.add_argument("--stage", default="")
    s.add_argument("--stages", default="", help="계획 단계 목록(쉼표 구분)")
    s.add_argument("--next", default="")
    s.add_argument("--lease-ttl", type=int, default=900)
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_init)

    for name in ("save", "checkpoint"):
        s = sub.add_parser(name, help="단계 저장(체크포인트)")
        s.add_argument("--task", required=True)
        s.add_argument("--by", required=True)
        s.add_argument("--stage", required=True)
        s.add_argument("--note", default="")
        s.add_argument("--next", default=None)
        s.add_argument("--file", action="append", default=[])
        s.add_argument("--kind", default="")
        s.add_argument("--name", default="")
        s.add_argument("--json", action="store_true")
        s.set_defaults(fn=cmd_save)

    s = sub.add_parser("status", help="현재 상태")
    s.add_argument("--task", required=True)
    s.add_argument("--json", action="store_true")
    s.add_argument("--links", action="store_true")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("handoff", help="소유권 이전·인계 기록")
    s.add_argument("--task", required=True)
    s.add_argument("--from", dest="from_", required=True)
    s.add_argument("--to", required=True)
    s.add_argument("--next", default="")
    s.add_argument("--did", default="")
    s.add_argument("--note", default="")
    s.add_argument("--refs", default="")
    s.add_argument("--lease-ttl", type=int, default=0)
    s.add_argument("--allow-incomplete", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_handoff)

    s = sub.add_parser("resume", help="임대 확인 후 이어받기")
    s.add_argument("--task", required=True)
    s.add_argument("--by", required=True)
    s.add_argument("--lease-ttl", type=int, default=0)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_resume)

    s = sub.add_parser("deliver", help="결과물 납품(원본/수정본/최종본)")
    s.add_argument("--task", required=True)
    s.add_argument("--by", required=True)
    s.add_argument("--file", required=True)
    s.add_argument("--kind", required=True)
    s.add_argument("--note", default="")
    s.add_argument("--name", default="")
    s.add_argument("--nas-receive", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_deliver)

    s = sub.add_parser("verify", help="체크포인트 해시 사슬·산출물 확인")
    s.add_argument("--task", required=True)
    s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("list", help="작업 공간 목록")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("selftest", help="자체 점검")
    s.set_defaults(fn=cmd_selftest)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
