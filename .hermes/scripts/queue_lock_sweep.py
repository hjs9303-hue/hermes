#!/usr/bin/env python3
"""261219-493: 잠금·반납 고리 자동 해제 스위퍼 (0토큰).

대기 티켓의 '비본질 잠금'만 풀어 대기 줄이 흐르게 한다.
유지(건드리지 않음): decision_owner, hold_reason/hq_hold, wait_human, blocked_by,
  depends_on, no_reclaim(가짜 완료 잠금), 같은 파일 잠금(진행중·core_lock), 민감 단어(비밀번호·삭제·구매·결제·키 발급).

푸는 것:
  R1 gate_reason '파일 잠금 중: …' 이 지금은 거짓이면(file_gate_is_stale) → gate_reason 제거
  R2 blocked_reason '동일 파일 충돌…' 이 지금은 거짓이면(conflict_block_is_stale) → blocked_reason 제거
  R3 resume_after 시각이 이미 지났으면 → resume_after 제거 (재개 시각 잠금 해제)
  R4 ready:false 인데 막는 사유가 하나도 없고 민감 단어도 없으면 → ready:true (준비 표시 잠금 해제)
"""
import re, sys, json, os
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import queue_board as qb
import queue_gate_helpers as qgh

ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
SENS = ("비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "토큰 교체", "지우님 승인", "지우님 결정")
BLOCK_KEYS = ("gate_reason", "blocked_reason", "hold_reason", "hq_hold", "decision_owner",
              "wait_human", "blocked_by", "no_reclaim", "depends_on")


def _past(rs):
    """시각 문자열이 이미 지났는지. 시간대가 붙은 값(+09:00·Z)도 정확히 본다(261220-1418).

    예전에는 naive/aware 비교가 예외로 떨어져, '2020-01-01T10:00:00+09:00' 처럼
    시간대가 붙은 지난 시각을 '아직 안 지남'으로 잘못 읽었다. 그러면 지난
    lease_until·resume_after 가 영원히 차단으로 남는다.
    """
    s = str(rs or "").strip().strip('"').strip("'")
    if not s:
        return False
    dt = None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            break
        except ValueError:
            continue
    if dt is None:
        try:
            dt = qb.parse_resume(s)
        except Exception:
            dt = None
    if dt is None:
        return False
    now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
    return dt < now


def sweep(apply=False, limit=0):
    out = {"at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "apply": apply, "scanned": 0, "released": [], "skipped": 0, "kept": 0}
    pend = qb.pending_files(ROOT)
    out["before_pending"] = len(pend)
    for p in pend:
        if limit and len(out["released"]) >= limit:
            break
        try:
            meta, body = qb.parse(p)
        except Exception:
            continue
        out["scanned"] += 1
        tid = str(meta.get("id") or p.name[:30])
        title = str(meta.get("title") or "")
        head = (title + " " + body[:400])
        acts = []
        # R1
        g = str(meta.get("gate_reason") or "").strip()
        if g.startswith("파일 잠금 중"):
            try:
                if qgh.file_gate_is_stale(g, ROOT):
                    acts.append(("gate_reason", g))
            except Exception:
                pass
        # R2
        b = str(meta.get("blocked_reason") or "").strip()
        if b.startswith("동일 파일 충돌"):
            try:
                if qgh.conflict_block_is_stale(b, ROOT):
                    acts.append(("blocked_reason", b))
            except Exception:
                pass
        # R3
        rs = str(meta.get("resume_after") or "").strip()
        if rs and _past(rs):
            acts.append(("resume_after", rs))
        # R4
        rd = str(meta.get("ready") or "").strip().lower()
        if rd in ("false", "0", "no", "n"):
            # 261220-1418: gate_reason이 결정 대기 등 살아 있으면 ready를 풀지 않는다.
            # R1로 이번에 푸는 낡은 파일잠금만 예외다. 미래 재개·임대도 차단이다.
            releasing = {k for k, _ in acts}
            others = [k for k in BLOCK_KEYS
                      if k not in releasing and str(meta.get(k) or "").strip()]
            if rs and "resume_after" not in releasing:
                others.append("resume_after")
            lease = str(meta.get("lease_until") or "").strip()
            if lease and not _past(lease):
                others.append("lease_until")
            if str(meta.get("decision_waiting") or "").strip().lower() in ("true", "1", "yes"):
                others.append("decision_waiting")
            if not others and not any(s in head for s in SENS):
                acts.append(("ready", "false->true"))
        if not acts:
            if str(meta.get("ready") or "").strip().lower() in ("false", "0", "no", "n") or \
               str(meta.get("decision_owner") or "").strip() or str(meta.get("no_reclaim") or "").strip():
                out["kept"] += 1
            continue
        if apply:
            try:
                m2, b2 = qb.parse(p)
                upd = {}
                for k, v in acts:
                    if k == "ready":
                        upd["ready"] = "true"
                    else:
                        upd[k] = ""
                qb.write_fm(p, m2, b2, upd)
                qb.append_log(p, "keyring1-1: 잠금 스위퍼 — " + "; ".join(f"{k} 해제" for k, _ in acts))
            except Exception as exc:
                out["skipped"] += 1
                continue
        out["released"].append({"id": tid, "title": title[:50],
                                "acts": [f"{k}: {str(v)[:70]}" for k, v in acts]})
    out["after_pending"] = len(qb.pending_files(ROOT)) if apply else out["before_pending"]
    return out


USAGE = """사용법: queue_lock_sweep.py [--apply]

인자 없이: 대기 티켓의 비본질 잠금을 미리보기만 합니다(적용 안 함).
  --apply: 미리보기 결과를 실제로 적용합니다.
  -h, --help: 이 사용법을 보여 주고 끝냅니다.
"""

if __name__ == "__main__":
    args = sys.argv[1:]
    if any(a in ("-h", "--help") for a in args):
        sys.stdout.write(USAGE)
        sys.exit(0)
    unknown = [a for a in args if a != "--apply"]
    if unknown:
        sys.stderr.write("알 수 없는 인자: %s\n\n" % " ".join(unknown))
        sys.stderr.write(USAGE)
        sys.exit(2)
    apply = "--apply" in args
    out = sweep(apply=apply)
    print(json.dumps(out, ensure_ascii=False, indent=1))
