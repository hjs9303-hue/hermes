#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261220-931 (keyring_3): 2회 실패·격리 티켓 → 제미나이 자동 회송(ASK_REPAIR_<id>.md).

대상:
  1) 보류/·보류_중복정리/·진행중/ 에서 return_count>=2 또는 release_count>=2 (2회 반납)
  2) 실패격리/ 폴더의 티켓
  3) 완료 처리가 '가짜 완료' 로 반려된 티켓 (rework_count>=2)
각 티켓마다 공유/제미나이_발신함/ASK_REPAIR_<id>.md 를 한 번만 만든다.
본문에는 실물 근거만: 대상 파일 핵심 40줄 · 최근 에러 로그 25줄 · 반납 사유.

사용법:
  python3 ask_repair_router.py --dry-run   # 무엇을 만들지 본다
  python3 ask_repair_router.py             # 실제 생성(최대 5건/회)
"""
import argparse
import hashlib
import os
import pathlib
import re
import sys
from datetime import datetime, timezone

SHARED = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
ROOT = SHARED / "백로그_큐"
OUT_DIR = SHARED / "제미나이_발신함"
ERR_LOG = pathlib.Path.home() / ".hermes" / "logs" / "errors.log"
MAX_PER_RUN = 5


def parse_head(text):
    meta = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 2:
            for line in parts[1].splitlines():
                m = re.match(r'^([A-Za-z_][\w-]*):\s*"?([^"\n]*)"?\s*$', line)
                if m:
                    meta[m.group(1)] = m.group(2).strip()
    return meta



LAST_STATS = {"excluded": 0, "duplicate_id": 0, "duplicate_signature": 0}


def _truthy(v):
    return str(v or "").strip().lower() in ("1", "true", "yes", "y", "on")


def _parse_dt(v):
    v = str(v or "").strip().strip('"')
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = datetime.strptime(v[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return d


def exclusion_reason(sub, meta, now=None):
    """오회송 제외: 이미 끝났거나, 지금 누가 잡고 있거나, 날짜·결정 대기로
    의도적으로 멈춘 티켓은 제미나이 수리 회송 대상이 아니다."""
    now = now or datetime.now(timezone.utc)
    status = str(meta.get("status") or "").strip().lower()
    if status in ("완료", "done", "취소", "cancelled", "canceled", "closed"):
        return "이미 완료·취소"
    if any(_truthy(meta.get(k)) for k in ("no_ask", "ask_exclude", "exclude_ask")):
        return "회송 제외 표시"
    # 261220-1354: 이미 대체·중복·완료된 사본은 회송하지 않는다(오회송 0건).
    if str(meta.get("superseded_by") or "").strip():
        return "이미 대체됨(superseded_by)"
    if str(meta.get("dup_of") or "").strip():
        return "중복 티켓(dup_of)"
    if str(meta.get("completed_at") or "").strip():
        return "이미 완료(completed_at)"
    # 261220-1354: 총괄·감독관 티켓은 제미나이 수리 회송 대상이 아니다.
    if _is_supervisor_ticket(sub, meta):
        return "총괄·감독관 티켓"
    if str(meta.get("ask_repair") or "").strip().lower() in ("false", "no", "0", "off"):
        return "회송 제외 표시"
    resume = _parse_dt(meta.get("resume_after") or meta.get("resume_at"))
    if resume and resume > now:
        return "재개일 미도래"
    if sub == "진행중":
        lease = _parse_dt(meta.get("lease_until"))
        if lease and lease > now:
            return "진행중·점유 유효"
    if any(_truthy(meta.get(k)) for k in ("needs_decision", "decision_needed", "approval_required")):
        return "결정·승인 대기"
    owner = str(meta.get("owner") or "").strip().lower()
    if owner in ("human", "휴먼", "user", "사용자"):
        return "사람 담당"
    return ""


# 261220-1354: 총괄·감독관 티켓 판별. 총괄팀 폴더에 있거나, 감독관이 만든
# 배정 기록(assigned_by)만 있고 스스로 실패한 흔적이 없는 건은 회송하지 않는다.
_SUPERVISOR_FOLDERS = ("총괄팀", "조율팀", "coord_duty", "supervisor", "감독관")
_SUPERVISOR_SRC = ("supervisor", "감독관", "총괄", "coord_duty", "muse_3", "muse_2")


def _is_supervisor_ticket(sub, meta):
    if str(sub or "").strip() in _SUPERVISOR_FOLDERS:
        return True
    src = str(meta.get("source") or "").strip().lower()
    if any(s in src for s in _SUPERVISOR_SRC):
        # 사람 지시·승인 건은 총괄 명의로 들어와도 회송 대상이 아니다.
        if any(h in src for h in ("지시", "jiwoo", "승인", "approved", "지우님")):
            return False
        return True
    ttl = str(meta.get("title") or "").strip()
    if ttl.startswith("[총괄]") or ttl.startswith("[감독관]"):
        return True
    return False


def _norm_sig_text(v):
    v = re.sub(r"\b\d{6}-[A-Za-z0-9_-]+\b", " ", str(v or ""))
    v = re.sub(r"(/[^\s:'\"]+)+", " ", v)
    v = re.sub(r"\d+", "#", v)
    v = re.sub(r"[^0-9A-Za-z가-힣#]+", " ", v)
    return re.sub(r"\s+", " ", v).strip().lower()


def error_signature(text, meta, why):
    """동일 에러 시그니처: 사유 종류 + 대상 파일 + 정규화한 에러 줄.
    에러 줄이 없으면 정규화한 제목으로 대신한다. 티켓 번호·숫자·경로는
    지우므로 같은 오류의 사본·재발행은 같은 시그니처가 된다."""
    category = _norm_sig_text(re.split(r"[ (]", why, maxsplit=1)[0])
    refs = re.findall(r"[\w./\-]+\.(?:py|js|html|sh)\b", (meta.get("files") or "") + " " + (meta.get("target_file") or "") + " " + text[:4000])
    targets = sorted({r.split("/")[-1].lower() for r in refs})[:5]
    err_lines = []
    for line in text.splitlines():
        if re.search(r"(Traceback|Error|Exception|FAIL|실패|거절|오류|rc\s*[:=]?\s*[1-9])", line):
            n = _norm_sig_text(line)
            if n and n not in err_lines:
                err_lines.append(n)
    core = " | ".join(err_lines[-3:]) if err_lines else _norm_sig_text(meta.get("title") or "")
    raw = "\n".join([category, ",".join(targets), core])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _dedupe(rows):
    """같은 티켓 사본과 같은 에러 시그니처는 대표 1건만 남긴다.
    대표는 반납·반려 횟수 합이 가장 큰 건, 동률이면 경로 순."""
    by_id, by_sig, out = {}, {}, []
    for row in sorted(rows, key=lambda r: (-r[6], str(r[1]))):
        tid, sig = row[0], row[5]
        if tid in by_id:
            LAST_STATS["duplicate_id"] += 1
            continue
        if sig in by_sig:
            LAST_STATS["duplicate_signature"] += 1
            continue
        by_id[tid] = by_sig[sig] = row
        out.append(row)
    return out


def existing_signatures():
    sigs = set()
    if OUT_DIR.is_dir():
        for f in OUT_DIR.glob("ASK_REPAIR_*.md"):
            try:
                head = f.read_text(encoding="utf-8", errors="ignore")[:2000]
            except OSError:
                continue
            m = re.search(r"ask_signature:\s*([0-9a-f]{16})", head)
            if m:
                sigs.add(m.group(1))
    return sigs


def candidates():
    out = []
    for sub in ("보류", "보류_중복정리", "진행중", "실패격리"):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            meta = parse_head(text)
            tid = meta.get("id") or p.stem
            def _n(k):
                try:
                    return int(meta.get(k) or 0)
                except ValueError:
                    return 0
            rc, lc, rw = _n("return_count"), _n("release_count"), _n("rework_count")
            why = ""
            if sub == "실패격리":
                why = f"실패격리 폴더 · 반납 {rc}회"
            elif rc >= 2 or lc >= 2:
                why = f"반납 {max(rc, lc)}회 (return_count={rc}, release_count={lc})"
            elif rw >= 2:
                why = f"가짜 완료 반려 {rw}회"
            if why:
                if exclusion_reason(sub, meta):
                    LAST_STATS["excluded"] += 1
                    continue
                sig = error_signature(text, meta, why)
                out.append((tid, p, text, meta, why, sig, rc + lc + rw))
    return _dedupe(out)


def _safe_targets(text):
    refs = re.findall(r"(?:/home/fred9303|~)?[\w./\-]+\.(?:py|js|html|sh)\b", text[:4000])
    seen, out = [], []
    for r in refs:
        base = r.split("/")[-1]
        if base in seen:
            continue
        seen.append(base)
        for cand in (pathlib.Path(r).expanduser() if r.startswith(("/", "~")) else None,
                     pathlib.Path.home() / ".hermes" / "scripts" / base,
                     pathlib.Path.home() / ".hermes" / "services" / "runtime" / "dashboard" / base):
            if cand and cand.is_file():
                out.append(cand)
                break
        if len(out) >= 3:
            break
    return out


def _err_tail(n=25):
    try:
        with ERR_LOG.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 20000))
            lines = f.read().decode("utf-8", "replace").splitlines()
        return lines[-n:]
    except OSError:
        return []


def build_ask(tid, path, text, meta, why, sig=""):
    title = meta.get("title") or path.stem
    lines = [
        f"<!-- ask_signature: {sig} -->",
        f"# ASK_REPAIR {tid} — {title}",
        "",
        f"- 자동 회송: ask_repair_router.py · {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}",
        f"- 회송 사유: {why}",
        f"- 티켓 위치: `{path}`",
        f"- 원래 담당: `{meta.get('claimed_by') or meta.get('owner') or ''}` · 단계 `{meta.get('stage') or ''}`",
        "",
        "## 설계 요청",
        "이 티켓이 두 번 이상 막혔습니다. 아래 실물 근거를 보고, **한 번에 통과할 수 있는 최소 수정안**을",
        "① 바꿀 파일·함수 ② 정확히 무엇을 바꾸는지(코드 조각 가능) ③ 0원 검증 명령 3칸으로 답해 주세요.",
        "값을 추정하지 말고, 아래에 없는 것은 '확인 필요'로 적어 주세요.",
        "",
        "## 티켓 본문 앞부분",
        "```",
        text[:1800].replace("```", "'''"),
        "```",
        "",
        "## 실물 코드 (파일 핵심 40줄)",
    ]
    targets = _safe_targets(text)
    if not targets:
        lines.append("- 지목된 코드 파일을 찾지 못했습니다 (사람이 대상을 정해야 함).")
    for t in targets:
        try:
            src = t.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        head = "\n".join(src[:40])
        lines += [f"### `{t}` ({len(src)}줄)", "```", head.replace('"""', "'''"), "```"]
    lines += ["", "## 최근 에러 로그 (끝 25줄)"]
    tail = _err_tail(25)
    lines += ["```"] + [l[:300] for l in tail] + ["```"] if tail else ["- errors.log 없음"]
    lines += ["", "---", "답변은 `공유/제미나이_발신함/REPLY_ASK_REPAIR_%s.md` 로 남겨 주세요." % tid]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="2회 실패·격리 티켓 → 제미나이 ASK_REPAIR 회송")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=MAX_PER_RUN)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    cands = candidates()
    made = skipped = 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seen_sigs = existing_signatures()
    for tid, path, text, meta, why, sig, _score in cands:
        out = OUT_DIR / f"ASK_REPAIR_{tid}.md"
        if out.exists() or sig in seen_sigs:
            skipped += 1
            continue
        seen_sigs.add(sig)
        if made >= a.limit:
            break
        if a.dry_run:
            print(f"[dry-run] {out.name} ← {why} · {path.name[:60]}")
            made += 1
            continue
        tmp = out.with_suffix(".md.kr3tmp")
        tmp.write_text(build_ask(tid, path, text, meta, why, sig), encoding="utf-8")
        os.replace(tmp, out)
        print(f"[ASK_REPAIR] {out.name} ← {why}")
        made += 1
    print(f"대상 {len(cands)}건 · 새로 {made}건 · 이미 있음 {skipped}건 · 제외 {LAST_STATS['excluded']}건 · 중복사본 {LAST_STATS['duplicate_id']}건 · 동일에러중복 {LAST_STATS['duplicate_signature']}건")
    return 0




def selftest():
    now = datetime(2026, 12, 20, 16, 30, tzinfo=timezone.utc)
    assert exclusion_reason("진행중", {"status": "진행중", "lease_until": "2026-12-20T17:00:00+00:00"}, now)
    assert exclusion_reason("보류", {"status": "보류", "resume_after": "2026-12-22"}, now)
    assert exclusion_reason("보류", {"status": "완료"}, now)
    assert exclusion_reason("보류", {"status": "보류", "no_ask": "true"}, now)
    assert not exclusion_reason("보류", {"status": "보류"}, now)
    t1 = "대상 queue_board.py\nValueError: 줄 123 에서 실패 261220-1111"
    t2 = "대상 queue_board.py\nValueError: 줄 987 에서 실패 261220-2222"
    t3 = "대상 queue_board.py\nKeyError: 다른 오류"
    m = {"title": "가", "files": "queue_board.py"}
    s1, s2, s3 = (error_signature(t, m, "반납 2회") for t in (t1, t2, t3))
    assert s1 == s2 and s1 != s3, (s1, s2, s3)
    rows = [("A", pathlib.Path("a.md"), t1, m, "반납 2회", s1, 2),
            ("B", pathlib.Path("b.md"), t2, m, "반납 3회", s2, 3),
            ("B", pathlib.Path("b2.md"), t2, m, "반납 3회", s2, 3),
            ("C", pathlib.Path("c.md"), t3, m, "반납 2회", s3, 2)]
    kept = _dedupe(rows)
    assert [r[0] for r in kept] == ["B", "C"], kept
    print("selftest 통과: 제외 4종 · 동일에러 대표 1건 · 다른에러 유지")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
