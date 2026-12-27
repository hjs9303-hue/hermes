#!/usr/bin/env python3
"""decision_exit.py — 결재함 일괄 출구 (261228 슬롯4 · 261227-DECISION-EXIT1 기반)

제안함(=결재함)에 남은 '대기' 문서를 규칙으로 자동 분류하고(classify),
총괄·지우님이 고른 결정을 여러 건에 한 번에 적용한다(apply).
  분류: exit48(48시간 초과·의견 없음) · coord_wait(총괄팀 의견 대기) · dev_wait(실행팀 의견 대기)
        · boss_wait(사장님 결재만 남음) · approved_cleanup(승인완료 — 문서 정리만 남음)
  결정: 의견(총괄 의견으로 닫기) · 반납 · 보류 · 승인 · 반려 · 아카이브 · 되돌리기(undo)
원칙(261227-DECISION-EXIT1 금지 항목): 삭제 없음 · 일괄 완료 없음 · 지우님 결정 건(risk/route=boss) 자동 승인 금지
롤백: DECISION_EXIT1=0 → 모든 동작 거부(rc=2, API 503).

쓰는 법
  python3 ~/.hermes/scripts/decision_exit.py classify [--json]
  python3 ~/.hermes/scripts/decision_exit.py apply --decision 의견 --class exit48 --reason "..." [--apply]
  python3 ~/.hermes/scripts/decision_exit.py apply --decision 반납 --no 931 --no 932 --reason "..." --apply
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
DEFAULT_QUEUE_ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
LOG_DEFAULT = HERMES_HOME / "state" / "decision_exit_log.jsonl"
LOCK_DEFAULT = HERMES_HOME / "state" / "decision_exit.lock"

FLAG = "DECISION_EXIT1"

BUCKETS = {
    "exit48": {"label": "⏰ 48시간 초과 · 의견 없음 — 사장님 판단 대기",
               "recommend": "총괄 의견(의견) · 반납 · 보류 중 하나로 닫기, 또는 지우님 승인/반려"},
    "coord_wait": {"label": "총괄팀 의견 대기",
                   "recommend": "총괄 의견(의견)으로 닫기 · 반납 · 보류 · 승인"},
    "dev_wait": {"label": "실행팀 의견 대기",
                 "recommend": "실행팀 의견(의견) · 반납 · 승인"},
    "boss_wait": {"label": "사장님 결재만 남음",
                  "recommend": "지우님 승인/반려"},
    "approved_cleanup": {"label": "승인완료 — 문서 정리만 남음",
                         "recommend": "아카이브(문서 정리)"},
    "other": {"label": "기타 대기", "recommend": "의견 · 반납 · 보류"},
}
EXIT_QUEUE_BUCKETS = ("exit48", "coord_wait", "dev_wait")  # 결재함 27건 대역
CLOSED_STAGES = ("done", "보강요청", "자동닫기후보", "반려", "삭제됨")

DECISION_ALIASES = {
    "의견": "opinion", "opinion": "opinion",
    "반납": "return", "return": "return",
    "보류": "hold", "hold": "hold",
    "승인": "approve", "approve": "approve",
    "반려": "reject", "reject": "reject",
    "아카이브": "archive", "archive": "archive",
    "되돌리기": "undo", "undo": "undo",
}
DECISION_KR = {"opinion": "의견", "return": "반납", "hold": "보류", "approve": "승인",
               "reject": "반려", "archive": "아카이브", "undo": "되돌리기"}
# 아카이브/결정됨 등 이동 목표(정본 폴더만 재사용, 새 폴더는 제안함/보류 하나만)
DEST = {
    "opinion": "아카이브/결정됨",
    "return": "제안함/보강요청",
    "hold": "제안함/보류",
    "approve": "아카이브/결정됨",
    "reject": "아카이브/기각됨",
    "archive": "아카이브/결정됨",
}

# 지우님 결정 영역(돈·삭제·보안·열쇠) — dashboard/routes/collab.py _proposal_review 와 같은 낱말
_BOSS_TITLE = ("결제", "구매", "환불", "계약", "외부 발송", "밖으로 보내", "열쇠 교체", "키 교체",
               "비밀번호 교체", "보안 범위", "포트 개방", "방화벽 열", "영구 삭제", "휴지통 비우",
               "나스 정리", "NAS 정리", "NAS 용량 정리", "NAS_정리", "임시파일_정리", "미참조JS_정리",
               "삭제 승인", "결제 승인")
_BOSS_BODY = ("삭제해 주세요", "삭제 승인", "결제해 주세요", "구매해 주세요", "열쇠를 교체", "키를 교체",
              "보안 범위를 넓", "포트를 개방", "외부로 발송", "밖으로 보내 주세요",
              "사장님 결정이 필요", "사장님 결재가 필요")


def flag_on() -> bool:
    return os.environ.get(FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def now_iso(now=None):
    return datetime.fromtimestamp(now or time.time()).astimezone().isoformat(timespec="seconds")


def _load_json(path, default):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except Exception:
        return default


def _save_json_atomic(path, data):
    p = Path(path)
    tmp = p.with_name(p.name + ".exit.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _append_text(path, block):
    p = Path(path)
    txt = p.read_text(encoding="utf-8", errors="ignore")
    p.write_text(txt.rstrip() + "\n" + block.rstrip() + "\n", encoding="utf-8")


_EXIT_MARKERS = ("\n## 총괄팀 의견 (출구 · ", "\n## 반납 사유 (출구 · ", "\n## 보류 (출구 · ",
                 "\n## 처리 결과 (출구-아카이브 · ", "\n> 거절 사유 (")


def _strip_exit_block(txt):
    """되돌리기(undo): 출구가 문서 끝에 덧붙인 표식을 떼어 낸다."""
    for mk in _EXIT_MARKERS:
        i = txt.find(mk)
        if i >= 0:
            return txt[:i].rstrip() + "\n"
    return txt


def _title_of(txt, name):
    for line in txt.splitlines():
        if line.startswith("# "):
            return line[2:].strip()[:120]
    m = re.search(r'(?m)^title:\s*"?([^"\n]+)', txt)
    if m:
        return m.group(1).strip()[:120]
    return name[:80]


def _stage_of(txt):
    m = re.search(r'^제안 번호:\s*(\d+)', txt, re.M)
    return int(m.group(1)) if m else 0


def classify(root=None, now=None):
    """결재함 대기 문서를 규칙으로 자동 분류한다(읽기 전용)."""
    root = Path(root) if root else Path(os.environ.get("DECISION_EXIT_QUEUE_ROOT") or DEFAULT_QUEUE_ROOT)
    prop = root / "제안함"
    state = _load_json(prop / "_결재검토상태.json", {})
    reg = _load_json(prop / "_문서번호.json", {})
    now = now or time.time()
    buckets = {k: [] for k in BUCKETS}
    if prop.is_dir():
        for f in sorted(prop.glob("*.md")):
            if f.name.startswith("_") or ".bak" in f.name:
                continue
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "## 처리 결과" in txt:
                continue
            entry = state.get(f.name) or {}
            stage = str(entry.get("stage") or "").strip()
            if stage in CLOSED_STAGES:
                continue
            if stage == "승인완료":
                bucket = "approved_cleanup"
            elif entry.get("exit_48h"):
                bucket = "exit48"
            elif stage == "coord":
                bucket = "coord_wait"
            elif stage == "boss":
                bucket = "boss_wait"
            elif stage in ("dev", ""):
                bucket = "dev_wait"
            else:
                bucket = "other"
            title = str(entry.get("title") or _title_of(txt, f.name))
            head = title + " " + f.name
            needs_boss = bool(entry.get("route") == "boss"
                              or any(w in head for w in _BOSS_TITLE)
                              or any(w in txt[:4000] for w in _BOSS_BODY))
            verdict = ""
            for st in ("coord", "dev"):
                e = entry.get(st) or {}
                if e.get("verdict"):
                    verdict = str(e.get("verdict"))
            if not verdict:
                if "실측" in txt[:4000] or "측정" in txt[:4000]:
                    verdict = "참고: 실측 근거 있음"
                else:
                    verdict = "근거 보강 필요"
            age_h = round((now - f.stat().st_mtime) / 3600.0, 1)
            no = int(reg.get(f.name) or entry.get("proposal_no") or _stage_of(txt) or 0)
            rec = BUCKETS[bucket]["recommend"]
            if bucket == "approved_cleanup":
                rec = "아카이브"
            elif needs_boss:
                rec = "지우님 승인/반려"
            elif "근거 보강 필요" in verdict and bucket in ("dev_wait", "coord_wait"):
                rec = "반납"
            elif bucket in ("exit48", "coord_wait", "dev_wait"):
                rec = "의견(총괄 의견으로 닫기)"
            items_b = {
                "file": f.name, "no": no, "title": title[:90], "drafter": entry.get("drafter") or "",
                "stage": stage or "(없음)", "exit_48h": bool(entry.get("exit_48h")),
                "age_h": age_h, "needs_boss": needs_boss, "verdict": verdict,
                "recommend": rec, "bucket": bucket,
            }
            buckets[bucket].append(items_b)
    for k in buckets:
        buckets[k].sort(key=lambda x: (x["no"] or 99999))
    counts = {k: len(v) for k, v in buckets.items()}
    exit_queue = sum(counts[k] for k in EXIT_QUEUE_BUCKETS)
    return {
        "ok": True, "flag": "%s=%s" % (FLAG, "1" if flag_on() else "0"),
        "ts": now_iso(now), "root": str(root),
        "counts": dict(counts, pending_total=sum(counts.values()), exit_queue_total=exit_queue),
        "labels": {k: {"label": v["label"], "recommend": v["recommend"]} for k, v in BUCKETS.items()},
        "buckets": buckets,
    }


def _select(root, cls, files=None, nos=None):
    data = classify(root)
    out = []
    files = set(files or [])
    nos = set(int(n) for n in (nos or []) if str(n).isdigit())
    for k, arr in data["buckets"].items():
        for it in arr:
            if files and it["file"] in files:
                out.append(it)
            elif nos and it["no"] in nos:
                out.append(it)
            elif cls and k == cls:
                out.append(it)
    if not files and not nos and not cls:
        # 기본: 결재함 27건 대역(exit48+coord_wait+dev_wait)
        out = [it for k in EXIT_QUEUE_BUCKETS for it in data["buckets"].get(k, [])]
    seen, uniq = set(), []
    for it in out:
        if it["file"] not in seen:
            seen.add(it["file"])
            uniq.append(it)
    return data, uniq


def _move_to(root, name, rel):
    src = root / "제안함" / name
    dst_dir = root / rel
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / name
    if dst.exists():
        raise FileExistsError("같은 이름 문서가 이미 있습니다: %s" % rel)
    shutil.move(str(src), str(dst))
    return dst


def _log(rec):
    try:
        p = Path(os.environ.get("DECISION_EXIT_LOG") or LOG_DEFAULT)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _create_ticket(title, content):
    cmd = ["python3", str(HERMES_HOME / "scripts" / "queue_board.py"), "add",
           "--title", title[:80], "--owner", "any", "--priority", "중",
           "--source", "전자결재", "--content", content]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    out = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"\[([^\]]{1,40})\]\s*대기 티켓 생성", out)
    if m:
        return m.group(1), ""
    if "거름망" in out or "같은 제목" in out or "합침" in out:
        return "", "티켓 발주 거절: " + (re.search(r"\[거름망\][^\n]*|같은 제목[^\n]*", out).group(0)[:160]
                                    if re.search(r"\[거름망\][^\n]*|같은 제목[^\n]*", out) else "생성 거름망")
    return "", "티켓 번호를 받지 못했습니다: " + out[-160:]


def _apply_one(root, state, it, decision, reason, who, dry_run, resume_after, force):
    name = it["file"]
    prop = root / "제안함"
    src = prop / name
    entry = state.get(name) or {}
    ts = now_iso()

    if decision == "undo":
        ex = entry.get("exit") or {}
        rel = str(ex.get("to_folder") or "")
        if not rel:
            return {"file": name, "no": it["no"], "ok": False, "error": "되돌릴 출구 기록이 없습니다"}
        src_now = root / rel / name
        if not src_now.is_file():
            return {"file": name, "no": it["no"], "ok": False, "error": "출구 폴더에 문서가 없습니다: " + rel}
        if dry_run:
            return {"file": name, "no": it["no"], "ok": True, "dry_run": True, "action": "undo", "to": "제안함"}
        dst = prop / name
        if dst.exists():
            return {"file": name, "no": it["no"], "ok": False, "error": "제안함에 같은 이름이 이미 있습니다"}
        shutil.move(str(src_now), str(dst))
        try:
            dst.write_text(_strip_exit_block(dst.read_text(encoding="utf-8", errors="ignore")), encoding="utf-8")
        except OSError:
            pass
        prev = ex.get("prev") or {}
        if prev.get("stage"):
            entry["stage"] = prev["stage"]
        else:
            entry.pop("stage", None)
        if "coord" in prev:
            entry["coord"] = prev["coord"]
        elif "coord" in ex:
            entry.pop("coord", None)
        entry.pop("exit", None)
        state[name] = entry
        return {"file": name, "no": it["no"], "ok": True, "action": "undo", "to": "제안함"}

    if not src.is_file():
        return {"file": name, "no": it["no"], "ok": False, "error": "제안함에 없음"}

    if decision == "approve" and it.get("needs_boss") and not force:
        return {"file": name, "no": it["no"], "ok": False, "skipped": True,
                "error": "지우님 결정 필요(risk/route=boss) — 총괄이 대신 승인하지 않습니다"}
    if decision in ("opinion", "return", "hold", "reject") and not reason.strip():
        reason = {"opinion": "총괄 의견으로 닫음", "return": "기안자 보강 후 재상정",
                  "hold": "총괄 보류", "reject": "반려"}[decision]

    ticket = ""
    if decision == "approve":
        title = str(entry.get("title") or it.get("title") or name)[:80]
        content = ("%s\n\n(전자결재 승인: %s · 기안 %s)" % (
            str(entry.get("title") or it.get("title") or ""), name, entry.get("drafter") or "")).strip()
        if dry_run:
            return {"file": name, "no": it["no"], "ok": True, "dry_run": True, "action": "approve",
                    "to": DEST["approve"]}
        ticket, err = _create_ticket(title, content)
        if not ticket:
            return {"file": name, "no": it["no"], "ok": False, "error": err or "티켓 발주 실패"}

    if dry_run:
        return {"file": name, "no": it["no"], "ok": True, "dry_run": True, "action": decision,
                "to": DEST[decision]}

    if decision == "opinion":
        block = ("\n## 총괄팀 의견 (출구 · %s · %s)\n\n- %s\n\n## 처리 결과 (출구-의견 · %s)\n\n"
                 "- 총괄 의견으로 닫음: %s\n- 출구: decision_exit · 제안 %s번\n"
                 % (ts, who, reason.strip(), ts, reason.strip(), it["no"] or "?"))
        _append_text(src, block)
        prev = {"stage": entry.get("stage"), "coord": json.loads(json.dumps(entry.get("coord") or {}))}
        coord = dict(entry.get("coord") or {})
        coord.update({"reviewer": coord.get("reviewer") or who, "verdict": "opinion",
                      "opinion": reason.strip()[:500], "reviewed_at": time.time()})
        entry["coord"] = coord
        entry["stage"] = "출구-의견"
    elif decision == "return":
        block = ("\n## 반납 사유 (출구 · %s · %s)\n\n- %s\n- 기안자(%s)가 보강한 뒤 다시 결재함으로 올려 주세요.\n"
                 % (ts, who, reason.strip(), entry.get("drafter") or "기안자"))
        _append_text(src, block)
        prev = {"stage": entry.get("stage")}
        entry["stage"] = "보강요청"
    elif decision == "hold":
        block = ("\n## 보류 (출구 · %s · %s)\n\n- 사유: %s\n- 재개일: %s\n"
                 % (ts, who, reason.strip(), resume_after or "미정"))
        _append_text(src, block)
        prev = {"stage": entry.get("stage")}
        entry["stage"] = "보류"
    elif decision == "reject":
        block = "\n> 거절 사유 (%s): %s\n" % (ts, reason.strip())
        _append_text(src, block)
        prev = {"stage": entry.get("stage")}
        entry["stage"] = "반려"
    elif decision == "archive":
        block = ("\n## 처리 결과 (출구-아카이브 · %s · %s)\n\n- 문서 정리: %s\n"
                 % (ts, who, reason.strip() or "승인완료 문서 정리"))
        _append_text(src, block)
        prev = {"stage": entry.get("stage")}
        entry["stage"] = "done"
    elif decision == "approve":
        prev = {"stage": entry.get("stage")}
        entry["stage"] = "done"
        entry["ticket"] = ticket

    dst_path = _move_to(root, name, DEST[decision])
    entry["exit"] = {"decision": DECISION_KR[decision], "decision_code": decision, "at": ts,
                     "by": who, "reason": reason.strip()[:400],
                     "from_stage": prev.get("stage") or "", "to_folder": DEST[decision],
                     "prev": prev, "ticket": ticket}
    if resume_after:
        entry["exit"]["resume_after"] = resume_after
    state[name] = entry
    return {"file": name, "no": it["no"], "ok": True, "action": decision,
            "to": DEST[decision], "ticket": ticket}


def apply_decision(root=None, decision="", cls="", files=None, nos=None, reason="", who="decision_exit",
                   dry_run=True, limit=0, force=False, resume_after=""):
    """분류한 대기 문서에 결정을 적용한다. dry_run=True 면 아무것도 바꾸지 않는다."""
    if not flag_on():
        return {"ok": False, "disabled": True,
                "error": "%s=0 — 결재함 일괄 출구가 꺼져 있습니다" % FLAG}
    dec = DECISION_ALIASES.get(str(decision or "").strip().lower()) or DECISION_ALIASES.get(str(decision or "").strip())
    if not dec:
        return {"ok": False, "error": "decision 은 의견·반납·보류·승인·반려·아카이브·되돌리기 중 하나입니다"}
    root = Path(root) if root else Path(os.environ.get("DECISION_EXIT_QUEUE_ROOT") or DEFAULT_QUEUE_ROOT)
    bkt = str(cls or "").strip()
    if bkt and bkt not in BUCKETS:
        return {"ok": False, "error": "class 는 %s 중 하나입니다" % ", ".join(BUCKETS)}
    # 되돌리기는 분류에 없는(이미 이동한) 문서라도 state.exit 기록이 있으면 잡는다.
    if dec == "undo":
        state0 = _load_json(root / "제안함" / "_결재검토상태.json", {})
        cand = []
        want = set(files or []) | set()
        for nm, e in state0.items():
            ex = e.get("exit") if isinstance(e, dict) else None
            if not ex:
                continue
            if want and nm not in want:
                continue
            if not want:
                continue
            cand.append({"file": nm, "no": int(e.get("proposal_no") or 0), "title": str(e.get("title") or nm)[:90],
                         "bucket": "other", "needs_boss": False})
        data = {"counts": {"selected": len(cand)}}
        selected = cand
    else:
        data, selected = _select(root, bkt, files=files, nos=nos)
    if limit and limit > 0:
        selected = selected[:limit]
    if dec == "approve":
        cap = 5
        if len(selected) > cap:
            selected = selected[:cap]
            data.setdefault("notes", []).append("승인은 한 번에 %d건까지만(자동승인 상한과 같음)" % cap)
    lock_path = Path(os.environ.get("DECISION_EXIT_LOCK") or LOCK_DEFAULT)
    res = {"ok": True, "decision": DECISION_KR[dec], "decision_code": dec, "dry_run": bool(dry_run),
           "who": who, "reason": str(reason or "")[:400], "ts": now_iso(),
           "selected": len(selected), "applied": [], "skipped": [], "errors": [],
           "counts_before": data.get("counts")}
    if dry_run:
        for it in selected:
            res["applied"].append({"file": it["file"], "no": it.get("no"), "ok": True, "dry_run": True,
                                   "to": DEST.get(dec, ""), "action": dec})
        return res
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"ok": False, "error": "다른 출구 작업이 진행 중입니다 — 잠시 뒤 다시"}
        state_path = root / "제안함" / "_결재검토상태.json"
        state = _load_json(state_path, {})
        state_dirty = False
        for it in selected:
            try:
                r = _apply_one(root, state, it, dec, reason, who, False, resume_after, force)
            except Exception as exc:  # noqa: BLE001
                r = {"file": it["file"], "no": it.get("no"), "ok": False, "error": str(exc)[:200]}
            r["title"] = it.get("title", "")
            if r.get("ok"):
                res["applied"].append(r)
                _save_json_atomic(state_path, state)
            elif r.get("skipped"):
                res["skipped"].append(r)
            else:
                res["errors"].append(r)
            _log({"ts": now_iso(), "decision": dec, "decision_kr": DECISION_KR[dec], "who": who,
                  "reason": str(reason or "")[:200], "file": r.get("file"), "no": r.get("no"),
                  "ok": bool(r.get("ok")), "to": r.get("to", ""), "ticket": r.get("ticket", ""),
                  "error": r.get("error", "")})
        del state_dirty
        try:
            fcntl.flock(lf, fcntl.LOCK_UN)
        except OSError:
            pass
    res["counts_after"] = classify(root).get("counts")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="결재함 일괄 출구 (DECISION_EXIT1)")
    ap.add_argument("--root", default=None, help="백로그_큐 루트(기본 정본)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classify", help="대기 문서 자동 분류(읽기 전용)")
    c.add_argument("--json", action="store_true")
    a = sub.add_parser("apply", help="분류한 문서에 결정 일괄 적용")
    a.add_argument("--decision", required=True)
    a.add_argument("--class", dest="cls", default="")
    a.add_argument("--file", action="append", default=[])
    a.add_argument("--no", action="append", default=[], type=int)
    a.add_argument("--reason", default="")
    a.add_argument("--who", default="decision_exit")
    a.add_argument("--limit", type=int, default=0)
    a.add_argument("--resume-after", default="")
    a.add_argument("--force", action="store_true")
    a.add_argument("--apply", action="store_true", help="실제로 적용(없으면 미리보기만)")
    a.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not flag_on():
        print(json.dumps({"ok": False, "disabled": True,
                          "error": "%s=0 — 결재함 일괄 출구가 꺼져 있습니다" % FLAG}, ensure_ascii=False))
        return 2
    if args.cmd == "classify":
        out = classify(args.root)
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=1))
        else:
            print("결재함 대기 %d건 · 출구 27건 대역 %d건" % (out["counts"]["pending_total"],
                                                    out["counts"]["exit_queue_total"]))
            for k in BUCKETS:
                arr = out["buckets"][k]
                if not arr:
                    continue
                print("== %s (%d) — %s" % (BUCKETS[k]["label"], len(arr), BUCKETS[k]["recommend"]))
                for it in arr:
                    print("  %s %s%s | %s | %s | 추천:%s" % (
                        it["no"], "[지우님결정]" if it["needs_boss"] else "", "",
                        it["age_h"], it["title"][:60], it["recommend"]))
        return 0
    out = apply_decision(root=args.root, decision=args.decision, cls=args.cls,
                         files=args.file or None, nos=args.no or None, reason=args.reason,
                         who=args.who, dry_run=not args.apply, limit=args.limit,
                         force=args.force, resume_after=args.resume_after)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
