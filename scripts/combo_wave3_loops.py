#!/usr/bin/env python3
"""combo_wave3_loops.py — 3차 복리 조합 4대 폐루프 얇은 헬퍼 (261227-COMBO-101-150-4LOOPS).

새 데몬·서버·DB 0개. 기존 단일 진입점(work_core.py · n100_diag_snapshot.py)에 얹는 순수 함수 모음.

  · T04 생산성   : StageTimer + e2e_record() — E2E 단계(s) 시간 기록(jsonl) + 병목 Top1 1줄
                   (배선: work_core.py run → report["e2e"], 롤백 WAVE3_E2E_TIMER_V1=0)
  · T26 학습     : norm_error_line() / compress_log() — 로그·오류 정규화 압축(반복 패턴 TopN)
  · T39 학습     : append_success_lesson() — 성공 패턴을 lessons_work_core.md 에 1줄 환류
                   ('+' 줄 — 기존 '-' 실패교훈만 읽는 recent_failure_lesson 과 분리)
                   (배선: work_core.py stage_close → learn_from_report(), 롤백 WAVE3_LEARN_LESSON_V1=0)
  · T33 데이터   : snapshot_consistency() — 같은 시각 스냅샷 일관성(시각 일치·카운트 항등식·신선도)
                   (배선: n100_diag_snapshot.py build_snapshot → out["consistency"],
                    롤백 WAVE3_SNAPSHOT_CONSISTENCY_V1=0)
  · T44 협업/앱  : bundle_summary() — 실행 결과 + 완료기준 + 검증을 한 묶음 요약
                   (배선: work_core.py run/verify → report["bundle"], 롤백 WAVE3_BUNDLE_SUMMARY_V1=0)

공통 롤백: WAVE3_LOOPS_V1=0 → 위 4종 전부 즉시 OFF.
CLI: combo_wave3_loops.py --selftest
     combo_wave3_loops.py e2e-top1 [--limit N]
     combo_wave3_loops.py digest <로그파일|-> [--top N]
     combo_wave3_loops.py snapshot-check [--json]
     combo_wave3_loops.py bundle <work_core 영수증.json>
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
STATE = HERMES / "state"
E2E_LOG = STATE / "wave3_e2e_stage_times.jsonl"
E2E_KEEP = 4000
LESSONS = STATE / "lessons_work_core.md"
CONSISTENCY_OUT = STATE / "wave3_snapshot_consistency.json"
DIGEST_OUT = STATE / "wave3_error_digest.json"
SNAP_FULL = STATE / "N100_진단스냅샷.json"
SNAP_SLIM = STATE / "N100_진단스냅샷_slim.json"
SNAP_BOARD = STATE / "N100_오늘의_상황판.md"
SNAP_RECEIPT = STATE / "N100_최근완료_영수증.md"
QUEUE = HERMES / "local_queue" / "백로그_큐"
SUCCESS_PREFIX = "+ "
SUCCESS_KEEP = 200
_OFF = ("0", "false", "off", "no")


def flag_on(name: str) -> bool:
    """기본 1(켬). WAVE3_LOOPS_V1=0 또는 해당 플래그=0/false/off/no 면 즉시 롤백."""
    if os.getenv("WAVE3_LOOPS_V1", "1").strip().lower() in _OFF:
        return False
    return os.getenv(name, "1").strip().lower() not in _OFF


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _stamp() -> str:
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")


# ══════════════════════ T04 생산성: E2E 단계 시간 기록 + 병목 Top1 ══════════════════════
class StageTimer:
    """단계 이름마다 mark(name) 를 부르면 직전 mark 이후 경과 ms 를 기록한다."""

    def __init__(self):
        self._last = time.perf_counter()
        self.stages = {}

    def mark(self, name: str):
        now = time.perf_counter()
        ms = round((now - self._last) * 1000.0, 1)
        self.stages[str(name)] = ms
        self._last = now
        return ms

    def total_ms(self) -> float:
        return round(sum(v for v in self.stages.values() if isinstance(v, (int, float))), 1)


def bottleneck_top1(stages_ms: dict) -> dict:
    """단계 dict 에서 가장 오래 걸린 1단계 → {stage, ms, share_pct, line}."""
    items = [(str(k), float(v)) for k, v in (stages_ms or {}).items()
             if isinstance(v, (int, float)) and not isinstance(v, bool)]
    total = sum(v for _, v in items)
    if not items or total <= 0:
        return {"stage": "", "ms": 0.0, "share_pct": 0.0, "line": "병목 Top1: 기록 없음"}
    st, ms = max(items, key=lambda kv: kv[1])
    share = round(ms * 100.0 / total, 1)
    return {"stage": st, "ms": round(ms, 1), "share_pct": share,
            "line": "병목 Top1: %s %.2fs (%.1f%%)" % (st, ms / 1000.0, share)}


def _append_jsonl(path: Path, rec: dict, keep: int = E2E_KEEP) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if len(lines) > keep:
            path.write_text("\n".join(lines[-keep:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def e2e_record(report: dict, timer: StageTimer, ticket: str = "", receipt_path: str = "",
               log_path: str | Path | None = None) -> dict | None:
    """E2E 단계 시간을 jsonl 에 1줄 남기고, report 에 넣을 e2e 요약(dict)을 돌려준다."""
    if not flag_on("WAVE3_E2E_TIMER_V1") or timer is None:
        return None
    stages = dict(timer.stages)
    total = timer.total_ms()
    top = bottleneck_top1(stages)
    tid = str(ticket or report.get("ticket") or report.get("query") or "-").strip() or "-"
    rec = {"ts": _now_iso(), "ticket": tid, "status": report.get("status"),
           "outcome": report.get("outcome"), "total_ms": total,
           "stages_ms": stages, "bottleneck_top1": top}
    lp = Path(log_path) if log_path else E2E_LOG
    try:
        _append_jsonl(lp, rec)
    except Exception:
        pass
    e2e = {"total_ms": total, "stages_ms": stages, "bottleneck_top1": top,
           "line": "E2E %.2fs · %s" % (total / 1000.0, top["line"]),
           "log": str(lp)}
    # 방금 저장된 영수증 JSON 에 e2e 를 덧붙인다(close 가 끝난 뒤 호출되므로).
    rp = receipt_path or (report.get("close") or {}).get("saved") or ""
    if rp and os.path.isfile(rp):
        try:
            with open(rp, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                d["e2e"] = e2e
                with open(rp, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        except Exception:
            pass
    return e2e


def read_e2e_records(log_path: str | Path | None = None, limit: int = 200):
    lp = Path(log_path) if log_path else E2E_LOG
    if not lp.exists():
        return []
    out = []
    try:
        lines = lp.read_text(encoding="utf-8", errors="ignore").splitlines()[-max(1, limit):]
    except Exception:
        return []
    for ln in lines:
        try:
            d = json.loads(ln)
            if isinstance(d, dict) and isinstance(d.get("stages_ms"), dict):
                out.append(d)
        except Exception:
            continue
    return out


def aggregate_top1(limit: int = 200, log_path: str | Path | None = None) -> dict:
    """최근 E2E 기록들의 단계별 평균 → 병목 Top1."""
    recs = read_e2e_records(log_path, limit)
    if not recs:
        return {"records": 0, "avg_stages_ms": {}, "avg_total_ms": 0.0,
                "bottleneck_top1": bottleneck_top1({}), "line": "E2E 기록 없음"}
    sums = {}
    for r in recs:
        for k, v in (r.get("stages_ms") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                sums[k] = sums.get(k, 0.0) + float(v)
    n = float(len(recs))
    avg = {k: round(v / n, 1) for k, v in sums.items()}
    top = bottleneck_top1(avg)
    avg_total = round(sum(avg.values()), 1)
    return {"records": len(recs), "avg_stages_ms": avg, "avg_total_ms": avg_total,
            "bottleneck_top1": top,
            "line": "최근 %d건 평균 E2E %.2fs · %s" % (len(recs), avg_total / 1000.0, top["line"])}


# ══════════════════════ T26·T39 학습: 오류 정규화 압축 + 성공패턴 1줄 ══════════════════════
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_NORM_RULES = [
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:[+-]\d{2}:?\d{2}|Z)?"), "<TS>"),
    (re.compile(r"\b\d{8}_\d{6}(?:_\d+)*\b"), "<TS>"),
    (re.compile(r"\b\d{2}:\d{2}:\d{2}\b"), "<TIME>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<UUID>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<HEX>"),
    (re.compile(r"\b[0-9a-fA-F]{10,}\b"), "<HEX>"),
    (re.compile(r"(?:/(?:tmp|home|var|run|proc|mnt)/)[^\s:'\"\])]+"), "<PATH>"),
    (re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|KB|MB|GB|B|s|%)\b"), "<N>"),
    (re.compile(r"\b\d+\b"), "<N>"),
]


def norm_error_line(line: str, limit: int = 160) -> str:
    """로그 1줄 → 시각·해시·경로·숫자를 토큰으로 접어 같은 원인을 한 패턴으로 묶는다."""
    s = _ANSI_RE.sub("", str(line or "")).strip()
    if not s:
        return ""
    for pat, repl in _NORM_RULES:
        s = pat.sub(repl, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def compress_log(text: str, top_n: int = 5) -> dict:
    """여러 줄 로그 → 정규화 패턴 빈도 TopN 압축 요약."""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    counts = {}
    for ln in lines:
        k = norm_error_line(ln)
        if not k:
            continue
        counts[k] = counts.get(k, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:max(1, int(top_n))]
    top = [{"count": c, "pattern": p} for p, c in ranked]
    joined = " · ".join("%s×%d" % (p[:90], c) for p, c in ranked)
    lines_out = len(top)
    return {"lines_in": len(lines), "lines_unique": len(counts), "lines_out": lines_out,
            "top": top, "compressed": joined[:400],
            "one_line": "오류 %d종(원본 %d줄→%d줄): %s" % (len(counts), len(lines), lines_out, joined[:220] or "없음")}


def _squeeze(txt, limit: int = 600) -> str:
    """여러 줄(JSON 꼬리 등)을 한 줄로 접는다 — 줄 단위 빈도 압축이 뜻 있는 패턴이 되게."""
    s = _ANSI_RE.sub("", str(txt or "")).strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s[-limit:] if len(s) > limit else s


def error_digest_from_report(report: dict, top_n: int = 3) -> dict | None:
    """work_core report 의 실패 검사(err/tail/reason)를 정규화 압축한 다이제스트."""
    v = (report or {}).get("verify") or {}
    chunks = []
    for c in (v.get("checks") or []):
        if c.get("ok"):
            continue
        tool = c.get("tool") or "?"
        txt = c.get("err") or c.get("tail") or c.get("reason") or ""
        sq = _squeeze(txt)
        chunks.append("[%s] %s" % (tool, sq or c.get("reason") or "failed"))
    reason = v.get("reason") or (report or {}).get("reason") or ""
    if reason:
        chunks.append("[reason] %s" % reason)
    if not chunks:
        return None
    return compress_log("\n".join(chunks), top_n=top_n)


def _tool_counts(checks) -> str:
    cnt = {}
    for c in (checks or []):
        t = str(c.get("tool") or "?")
        cnt[t] = cnt.get(t, 0) + 1
    return ", ".join("%s×%d" % (k, cnt[k]) for k in sorted(cnt))


def _success_lesson_line(report: dict) -> str:
    v = (report or {}).get("verify") or {}
    checks = v.get("checks") or []
    total = len(checks)
    passed = sum(1 for c in checks if c.get("ok"))
    target = ""
    for c in checks:
        if c.get("target"):
            target = os.path.basename(str(c.get("target")))
            break
    ticket = str((report or {}).get("ticket") or (report or {}).get("query") or "-").strip() or "-"
    status = str((report or {}).get("outcome") or (report or {}).get("status") or "DONE")
    line = "+ [%s] %s | %s | 성공패턴: 검증 %d/%d OK (%s)" % (
        _stamp(), ticket, status, passed, total, _tool_counts(checks) or "-")
    if target:
        line += " · target=%s" % target
    return line[:260]


def _trim_success_lines(path: Path, keep: int = SUCCESS_KEEP) -> None:
    try:
        if path.stat().st_size < 48 * 1024:
            return
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        succ = [i for i, ln in enumerate(lines) if ln.startswith(SUCCESS_PREFIX)]
        if len(succ) <= keep:
            return
        drop = set(succ[:len(succ) - keep])
        kept = [ln for i, ln in enumerate(lines) if i not in drop]
        path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    except Exception:
        pass


def append_success_lesson(report: dict, lessons_path: str | Path | None = None) -> dict:
    """검증 통과(DONE) 건 → lessons_work_core.md 에 '+' 1줄 환류(같은 날 같은 티켓 1회만)."""
    if not flag_on("WAVE3_LEARN_LESSON_V1"):
        return {"written": False, "reason": "flag_off"}
    v = (report or {}).get("verify") or {}
    if not v.get("ok"):
        return {"written": False, "reason": "not_success"}
    lp = Path(lessons_path) if lessons_path else LESSONS
    line = _success_lesson_line(report)
    ticket = str((report or {}).get("ticket") or (report or {}).get("query") or "-")
    day = _stamp()[:10]
    try:
        if lp.exists():
            tail = lp.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
            for ln in tail:
                if ln.startswith(SUCCESS_PREFIX) and ("[%s" % day) in ln and ticket in ln:
                    return {"written": False, "reason": "dedup", "line": ln[:200]}
    except Exception:
        pass
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
        with lp.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        _trim_success_lines(lp)
        return {"written": True, "file": str(lp), "line": line}
    except Exception as e:  # noqa: BLE001
        return {"written": False, "reason": "write_error:%s" % str(e)[:60]}


def learn_from_report(report: dict, lessons_path: str | Path | None = None,
                      digest_path: str | Path | None = None) -> dict | None:
    """work_core close 훅: 성공 → 성공패턴 1줄 환류, 실패 → 오류 정규화 압축 다이제스트."""
    if not flag_on("WAVE3_LEARN_LESSON_V1"):
        return None
    v = (report or {}).get("verify") or {}
    out = {"ok": True}
    if v.get("ok"):
        out["success_lesson"] = append_success_lesson(report, lessons_path=lessons_path)
        return out
    dig = error_digest_from_report(report)
    if dig:
        dp = Path(digest_path) if digest_path else DIGEST_OUT
        try:
            dp.parent.mkdir(parents=True, exist_ok=True)
            dp.write_text(json.dumps({"ts": _now_iso(),
                                      "ticket": (report or {}).get("ticket") or (report or {}).get("query"),
                                      "lines_in": dig["lines_in"], "lines_unique": dig["lines_unique"],
                                      "top": dig["top"], "one_line": dig["one_line"]},
                                     ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        out["error_digest"] = {"lines_in": dig["lines_in"], "lines_unique": dig["lines_unique"],
                               "one_line": dig["one_line"]}
    return out


# ══════════════════════ T33 데이터: 동일 시각 스냅샷 일관성 체크 ══════════════════════
def _load_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def _parse_iso(s):
    try:
        return datetime.datetime.fromisoformat(str(s))
    except Exception:
        return None


def snapshot_consistency(full_path=None, slim_path=None, board_path=None, receipt_path=None,
                         queue_root=None, max_age_s: float = 300.0, now=None,
                         out_path=None) -> dict:
    """같은 시각 스냅샷 일관성: 시각 일치(full·slim·board·receipt·mtime) + 카운트 항등식 + 신선도."""
    full_p = Path(full_path) if full_path else SNAP_FULL
    slim_p = Path(slim_path) if slim_path else SNAP_SLIM
    board_p = Path(board_path) if board_path else SNAP_BOARD
    receipt_p = Path(receipt_path) if receipt_path else SNAP_RECEIPT
    qroot = Path(queue_root) if queue_root else QUEUE
    nowdt = now or datetime.datetime.now().astimezone()
    mism = []
    full = _load_json(full_p)
    if not isinstance(full, dict):
        out = {"ok": False, "reason": "snapshot_missing", "mismatches": ["snapshot_missing"],
               "line": "스냅샷 일관성 실패: snapshot_missing", "checked_at": nowdt.isoformat(timespec="seconds")}
        return out
    gen = full.get("generated_at")
    gdt = _parse_iso(gen)
    age_s = None
    if gdt is None:
        mism.append("generated_at_missing")
    else:
        if gdt.tzinfo is None:
            gdt = gdt.replace(tzinfo=nowdt.tzinfo)
        age_s = round((nowdt - gdt).total_seconds(), 1)
        if age_s > max_age_s:
            mism.append("stale:%ss>%ss" % (age_s, max_age_s))
    # 1) 같은 시각 — 슬림·상황판·영수증 머리가 full.generated_at 과 같은가
    slim = _load_json(slim_p)
    if isinstance(slim, dict) and slim.get("generated_at") != gen:
        mism.append("slim_generated_at:%s" % slim.get("generated_at"))
    for p, label in ((board_p, "board"), (receipt_p, "receipt")):
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:400]
            if gen and gen not in head:
                mism.append("%s_generated_at_mismatch" % label)
        except Exception:
            mism.append("%s_missing" % label)
    # 2) 파일 mtime 도 같은 시각(±120s)
    for p, label in ((full_p, "full"), (slim_p, "slim")):
        try:
            mt = datetime.datetime.fromtimestamp(p.stat().st_mtime).astimezone()
            if gdt is not None and abs((mt - gdt).total_seconds()) > 120:
                mism.append("%s_mtime_diff:%ss" % (label, round(abs((mt - gdt).total_seconds()), 1)))
        except OSError:
            if label == "full":
                mism.append("full_stat_failed")
    # 3) 카운트 항등식 — 진행중 == in_progress_count == len(in_progress), 폴더 md 수 == queue_counts
    qc = ((full.get("queue_counts") or {}).get("data") or {})
    inprog = full.get("in_progress") or []
    if isinstance(qc.get("진행중"), int) and qc.get("진행중") != full.get("in_progress_count"):
        mism.append("진행중:%s!=in_progress_count:%s" % (qc.get("진행중"), full.get("in_progress_count")))
    if full.get("in_progress_count") != len(inprog):
        mism.append("in_progress_count:%s!=len:%s" % (full.get("in_progress_count"), len(inprog)))
    folder_counts = {}
    for folder in ("대기", "진행중", "보류", "완료"):
        d = qroot / folder
        n = 0
        if d.is_dir():
            for _r, _ds, fs in os.walk(d):
                n += sum(1 for f in fs if f.endswith(".md"))
        folder_counts[folder] = n
        if isinstance(qc.get(folder), int) and qc.get(folder) != n:
            mism.append("%s:snap%s!=folder%s" % (folder, qc.get(folder), n))
    total = sum(v for v in qc.values() if isinstance(v, int))
    if isinstance(qc.get("진행중"), int) and isinstance(full.get("in_progress_count"), int) \
            and qc.get("진행중") != full.get("in_progress_count"):
        pass  # 위에서 이미 기록
    ok = not mism
    out = {"ok": ok, "generated_at": gen, "age_s": age_s, "mismatches": mism,
           "folder_counts": folder_counts, "queue_counts": qc, "total": total,
           "max_age_s": max_age_s, "checked_at": nowdt.isoformat(timespec="seconds"),
           "line": ("스냅샷 일관성 OK (age %ss · 총 %s건)" % (age_s, total)) if ok
           else ("스냅샷 불일치 %d건: %s" % (len(mism), "; ".join(mism)[:200]))}
    op = Path(out_path) if out_path else CONSISTENCY_OUT
    try:
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
    return out


# ══════════════════════ T44 협업/앱: 실행 결과 + 완료기준 묶음 검증 요약 ══════════════════════
def bundle_summary(report: dict) -> dict | None:
    """work_core report(또는 영수증 json) → 실행·완료기준·검증·산출물 1줄 묶음 요약."""
    if not flag_on("WAVE3_BUNDLE_SUMMARY_V1"):
        return None
    r = report or {}
    v = r.get("verify") or {}
    checks = v.get("checks") or []
    total = len(checks)
    passed = sum(1 for c in checks if c.get("ok"))
    failed = sorted({str(c.get("tool") or "?") for c in checks if not c.get("ok")})
    prep = r.get("prep") or {}
    dc = prep.get("done_criteria") or {}
    if dc:
        if dc.get("already_resolved"):
            crit = "이미충족"
        elif dc.get("all_passed"):
            crit = "통과"
        elif dc.get("checkable"):
            crit = "미충족"
        elif dc.get("ticket_text_found"):
            crit = "기준없음"
        else:
            crit = "티켓없음"
    else:
        crit = "없음"
    ex = r.get("exec") or {}
    if ex.get("skipped"):
        exline = "건너뜀(%s)" % (ex.get("reason") or "skip")
    elif ex:
        exline = "%s/%s" % (ex.get("mode") or "-", ex.get("worker") or "-")
    else:
        exline = "없음"
    gate = next((c for c in checks if c.get("tool") == "done_check_gate"), None)
    gate_s = "통과" if gate and gate.get("ok") else ("불통과" if gate else "미지정")
    art = (gate or {}).get("artifact_path") or ""
    art_s = ""
    if art:
        try:
            art_s = " · 산출물 %s(%sB)" % (os.path.basename(art), os.path.getsize(art))
        except OSError:
            art_s = " · 산출물 %s(없음)" % os.path.basename(art)
    ok = bool(v.get("ok")) and not failed and gate_s != "불통과"
    verdict = "PASS" if ok else ("BLOCKED" if (checks or v.get("reason")) else "EMPTY")
    ticket = str(r.get("ticket") or r.get("query") or "-")
    line = "[묶음검증] %s | %s | 검증 %d/%d%s | 완료기준 %s · rc게이트 %s | 실행 %s | 상태 %s / %s%s" % (
        ticket, verdict, passed, total,
        (" 실패:" + ",".join(failed)) if failed else "",
        crit, gate_s, exline, r.get("status") or "-", r.get("outcome") or "-", art_s)
    return {"verdict": verdict, "ticket": ticket, "checks_total": total, "checks_passed": passed,
            "failed_tools": failed, "done_criteria": crit, "done_check_gate": gate_s,
            "artifact": art, "exec": exline, "status": r.get("status"), "outcome": r.get("outcome"),
            "line": line[:420]}


# ══════════════════════ 자체 시험(격리 임시폴더, 기존 state 무변경) ══════════════════════
def selftest() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="wave3_selftest_", dir=str((HERMES / "tmp")) if (HERMES / "tmp").is_dir() else None))
    checks = {}
    # 1) T04 StageTimer + 병목 Top1 + jsonl 기록
    st = StageTimer()
    time.sleep(0.06)
    st.mark("intake")
    time.sleep(0.01)
    st.mark("verify")
    time.sleep(0.01)
    st.mark("close")
    e2e_log = tmp / "e2e.jsonl"
    e2e = e2e_record({"ticket": "SELFTEST-1", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE"},
                     st, log_path=e2e_log, receipt_path="")
    agg = aggregate_top1(log_path=e2e_log)
    checks["t04"] = {"ok": bool(e2e and e2e["bottleneck_top1"]["stage"] == "intake" and agg["records"] == 1
                                and e2e["bottleneck_top1"]["stage"] == "intake"),
                     "top": e2e["bottleneck_top1"], "stages_ms": st.stages, "line": e2e["line"]}
    # 2) T26 오류 정규화 압축
    log = "\n".join([
        "2026-12-27 21:05:08 ERROR TimeoutExpired: 127.0.0.1:8090 after 30.0s pid 12345",
        "2026-12-27 21:05:09 ERROR TimeoutExpired: 127.0.0.1:8090 after 30.0s pid 12346",
        "2026-12-27 21:06:11 ERROR TimeoutExpired: 127.0.0.1:8090 after 30.0s pid 99999",
        "File \"/home/fred9303/.hermes/scripts/x.py\", line 42",
        "File \"/home/fred9303/.hermes/scripts/y.py\", line 77",
        "0xdeadbeefdeadbeef gone",
    ])
    comp = compress_log(log, top_n=3)
    checks["t26"] = {"ok": comp["lines_in"] == 6 and comp["lines_unique"] == 3
                     and "TimeoutExpired" in comp["one_line"] and "<N>" in comp["one_line"],
                     "lines_unique": comp["lines_unique"], "one_line": comp["one_line"]}
    # 3) T39 성공패턴 1줄 환류(+중복 차단)
    les = tmp / "lessons_work_core.md"
    les.write_text("- [2026-12-27 15:34] OLD | BLOCKED_VERIFY (missing_verify_target)\n", encoding="utf-8")
    rep_ok = {"ticket": "SELFTEST-2", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
              "verify": {"ok": True, "checks": [
                  {"tool": "done_check_gate", "ok": True, "rc": 0, "artifact_path": ""},
                  {"tool": "py_compile", "ok": True, "target": "/x/combo_wave3_loops.py"},
                  {"tool": "gitleaks", "ok": True, "target": "/x/combo_wave3_loops.py"}]}}
    a1 = append_success_lesson(rep_ok, lessons_path=les)
    a2 = append_success_lesson(rep_ok, lessons_path=les)
    lines = les.read_text(encoding="utf-8").splitlines()
    checks["t39"] = {"ok": a1.get("written") is True and a2.get("written") is False
                     and a2.get("reason") == "dedup" and len(lines) == 2
                     and lines[1].startswith("+ ") and "성공패턴" in lines[1]
                     and "py_compile×1" in lines[1] and lines[0].startswith("- "),
                     "line": a1.get("line", ""), "dedup": a2.get("reason")}
    # 4) T33 스냅샷 일관성(정상 → 1건 훼손)
    qr = tmp / "queue"
    for folder, n in (("대기", 2), ("진행중", 1), ("보류", 0), ("완료", 3)):
        d = qr / folder
        d.mkdir(parents=True)
        for i in range(n):
            (d / ("t%d.md" % i)).write_text("x", encoding="utf-8")
    nowiso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    snap = {"generated_at": nowiso,
            "queue_counts": {"ok": True, "data": {"대기": 2, "진행중": 1, "보류": 0, "완료": 3}},
            "in_progress": [{"id": "t0"}], "in_progress_count": 1}
    sp = tmp / "snap.json"; slp = tmp / "snap_slim.json"
    bp = tmp / "board.md"; rcp = tmp / "receipt.md"
    sp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    slp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    bp.write_text("# board (%s)\n" % nowiso, encoding="utf-8")
    rcp.write_text("# receipt (%s)\n" % nowiso, encoding="utf-8")
    c_ok = snapshot_consistency(sp, slp, bp, rcp, qr, now=datetime.datetime.now().astimezone(), out_path=tmp / "cons.json")
    snap_bad = dict(snap, in_progress_count=9)
    sp.write_text(json.dumps(snap_bad, ensure_ascii=False), encoding="utf-8")
    c_bad = snapshot_consistency(sp, slp, bp, rcp, qr, now=datetime.datetime.now().astimezone(), out_path=tmp / "cons.json")
    checks["t33"] = {"ok": c_ok["ok"] is True and c_bad["ok"] is False
                     and any("in_progress_count" in m for m in c_bad["mismatches"]),
                     "ok_line": c_ok["line"], "bad_mismatches": c_bad["mismatches"]}
    # 5) T44 묶음 검증 요약
    b_ok = bundle_summary(rep_ok)
    rep_bad = {"ticket": "SELFTEST-3", "status": "BLOCKED_VERIFY", "outcome": "FAIL",
               "exec": {"mode": "ENFORCE", "worker": "free_worker_primary"},
               "prep": {"done_criteria": {"criteria_found": False, "checkable": False}},
               "verify": {"ok": False, "reason": "missing_verify_target", "checks": []}}
    b_bad = bundle_summary(rep_bad)
    checks["t44"] = {"ok": b_ok["verdict"] == "PASS" and b_bad["verdict"] == "BLOCKED"
                     and "검증 3/3" in b_ok["line"], "pass_line": b_ok["line"], "blocked_line": b_bad["line"]}
    allok = all(c["ok"] for c in checks.values())
    return {"ok": allok, "tmp": str(tmp), "checks": checks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="3차 복리 조합 4대 폐루프 헬퍼 (T04·T26·T33·T39·T44)")
    ap.add_argument("cmd", nargs="?", default="", help="e2e-top1 | digest | snapshot-check | bundle | selftest")
    ap.add_argument("arg", nargs="?", default="", help="digest/bundle 입력 파일")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    cmd = "selftest" if args.selftest else args.cmd
    if cmd == "selftest":
        r = selftest()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r.get("ok") else 2
    if cmd == "e2e-top1":
        r = aggregate_top1(args.limit)
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(r["line"])
        return 0
    if cmd == "digest":
        src = args.arg or "-"
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8", errors="ignore")
        r = compress_log(text, top_n=args.top)
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else r["one_line"])
        return 0
    if cmd == "snapshot-check":
        r = snapshot_consistency()
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else r["line"])
        return 0 if r.get("ok") else 2
    if cmd == "bundle":
        d = json.loads(Path(args.arg).read_text(encoding="utf-8"))
        r = bundle_summary(d)
        print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else (r or {}).get("line", ""))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
