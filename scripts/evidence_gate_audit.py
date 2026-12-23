#!/usr/bin/env python3
"""[구조C] 완료 증거 게이트 우회로 감사 (읽기 전용).

완료/ 폴더를 훑어 '게이트를 통과했지만 실제 증거가 없는' 티켓을 목록으로 보고한다.
되돌리지 않는다. 아무것도 쓰지 않는다.

우회 4경로 지표:
  1) no_gate        : --no-gate 로 증거검사 자체를 건너뜀 (사유 기록 없음)
  2) evidence_missing: 증거경로 없이 verify_cmd 만으로 통과(경고만 남김)
  3) five_autofilled : 완료 다섯 줄을 자동 채움(사람이 안 씀)
  4) bare           : 위 셋 다 없는데 본문·files 어디에도 실재하는 파일 경로가 없음

사용: python3 evidence_gate_audit.py [--root ROOT] [--limit N] [--json]
"""
import argparse
import json
import os
import re
import sys

DEFAULT_ROOT = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
PATH_RE = re.compile(r"(/(?:home|mnt|tmp|opt)/[\w가-힣._\-/]+)")
URL_RE = re.compile(r"https?://[\w.\-]+[^\s)\"']*")


def split_front(txt):
    if not txt.startswith("---"):
        return {}, txt
    parts = txt.split("\n---", 1)
    head = parts[0][3:]
    body = parts[1] if len(parts) > 1 else ""
    meta = {}
    for ln in head.splitlines():
        m = re.match(r"^([A-Za-z_][\w\-]*):\s*(.*)$", ln)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip('"')
    return meta, body


def real_paths(text):
    out = []
    for m in PATH_RE.findall(text or ""):
        p = m.rstrip(".,;)`")
        if os.path.exists(p):
            out.append(p)
    return out


def audit(root, limit=40):
    done = os.path.join(root, "완료")
    stats = {"total": 0, "no_gate": 0, "evidence_missing": 0,
             "five_autofilled": 0, "bare": 0, "verify_as_evidence": 0}
    hits = []
    for dp, dn, fn in os.walk(done):
        for f in fn:
            if not f.endswith(".md"):
                continue
            p = os.path.join(dp, f)
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            meta, body = split_front(txt)
            stats["total"] += 1
            flags = []
            if "no_gate" in meta or "--no-gate" in txt:
                flags.append("no_gate")
                stats["no_gate"] += 1
            if "evidence_missing" in meta:
                flags.append("evidence_missing")
                stats["evidence_missing"] += 1
            if (meta.get("five_autofilled") or "").strip():
                flags.append("five_autofilled")
                stats["five_autofilled"] += 1
            rp = real_paths(body) or real_paths(meta.get("files", ""))
            if not rp and not URL_RE.search(txt):
                flags.append("bare")
                stats["bare"] += 1
            elif meta.get("evidence_missing") in ("1", "true", "True") and rp:
                stats["verify_as_evidence"] += 1
            if flags:
                hits.append({
                    "file": f,
                    "id": meta.get("id", ""),
                    "who": meta.get("claimed_by", "") or meta.get("completed_by", ""),
                    "flags": flags,
                    "five_autofilled": (meta.get("five_autofilled") or "")[:120],
                    "path": p,
                })
    # 우회 흔적 많은 순
    order = {"no_gate": 0, "bare": 1, "evidence_missing": 2, "five_autofilled": 3}
    hits.sort(key=lambda h: min(order.get(x, 9) for x in h["flags"]))
    return stats, hits[:limit], len(hits)


def main(argv=None):
    ap = argparse.ArgumentParser(description="완료 증거 게이트 우회로 감사(읽기 전용)")
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    stats, hits, total_hits = audit(a.root, a.limit)
    if a.json:
        print(json.dumps({"stats": stats, "hits_total": total_hits, "hits": hits},
                         ensure_ascii=False, indent=1))
        return 0
    print("완료 md 총 %d건" % stats["total"])
    print("  no_gate(--no-gate 로 건너뜀)      : %d" % stats["no_gate"])
    print("  evidence_missing(경고만 통과)     : %d" % stats["evidence_missing"])
    print("  five_autofilled(다섯 줄 자동 채움): %d (%.1f%%)" % (
        stats["five_autofilled"],
        100.0 * stats["five_autofilled"] / max(1, stats["total"])))
    print("  bare(실재 경로·주소 0)            : %d" % stats["bare"])
    print("우회 흔적 있는 티켓 %d건 (아래 %d건 표시)" % (total_hits, len(hits)))
    for h in hits:
        print("  [%s] %s | %s" % (",".join(h["flags"]), h["id"] or "-", h["file"][:80]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
