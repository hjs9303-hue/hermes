#!/usr/bin/env python3
"""bundle_gate_scan.py — 261220-19. 묶음 마감 미리보기 + 증거 없는 완료 목록 (0토큰)."""
import json, os, re, subprocess, sys, time
HOME = os.path.expanduser("~")
QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE = os.path.join(HOME, ".hermes", "state", "bundle_gate_scan")
SCRIPTS = os.path.join(HOME, ".hermes", "scripts")
sys.path.insert(0, SCRIPTS)

def _load(p, d):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d

def _save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = p + ".tmp"
    json.dump(d, open(t, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(t, p)

def _honest():
    return os.getenv("BUNDLE_GATE_HONEST_V1", "1") != "0"

def preview():
    import bundle_close_gate as B
    seen_p = os.path.join(STATE, "preview_seen.json")
    seen = _load(seen_p, {})
    new = []
    scanned = 0
    errors = []
    src = os.path.join(QUEUE, "진행중")
    if not os.path.isdir(src):
        errors.append("NOT_SEEN:진행중")
    for root, _, files in os.walk(src):
        for fn in files:
            if not fn.endswith(".md"):
                continue
            p = os.path.join(root, fn)
            scanned += 1
            try:
                c = B.check(p)
            except Exception as e:
                errors.append("%s:%s" % (fn[:40], type(e).__name__))
                continue
            if not (c.get("need_close") or c.get("warnings")):
                continue
            key = p + "|" + str(c.get("current_open")) + "|" + str(c.get("need_close"))
            if seen.get(p) == key:
                continue
            seen[p] = key
            new.append((os.path.basename(p)[:50], c.get("current_total"), c.get("current_open"), (c.get("warnings") or [""])[0][:60]))
    _save(seen_p, seen)
    if new:
        msg = "묶음 마감 미리보기 %d건: " % len(new) + "; ".join("%s(항목%s/미완료%s)" % (n[0], n[1], n[2]) for n in new[:5])
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "team_bus.py"), "send", "#총괄", msg, "--from", "bundle_gate_scan"], capture_output=True, timeout=60)
    ok = not errors
    print(json.dumps({"mode": "preview", "new": len(new), "items": new[:10],
                      "scanned": scanned, "errors": errors[:10], "ok": ok}, ensure_ascii=False))
    return 1 if (_honest() and not ok) else 0

PATH_RE = re.compile(r'(?:~/|/)[^\s`"\'<>()\[\]]+\.[A-Za-z0-9]{1,5}')

def _has_evidence(text):
    for m in PATH_RE.findall(text):
        q = os.path.expanduser(m)
        if q.startswith("/") and os.path.exists(q):
            return True
        if os.path.exists(os.path.join(QUEUE, m.lstrip("/"))):
            return True
    return False

def evidence():
    today = time.strftime("%Y%m%d")
    out_p = os.path.join(STATE, "evidence_less_%s.json" % today)
    seen_p = os.path.join(STATE, "evidence_attached.json")
    seen = _load(seen_p, {})
    total = 0
    less = []
    errors = []
    src = os.path.join(QUEUE, "완료")
    if not os.path.isdir(src):
        errors.append("NOT_SEEN:완료")
    for root, _, files in os.walk(src):
        for fn in files:
            if not fn.endswith(".md"):
                continue
            p = os.path.join(root, fn)
            total += 1
            try:
                t = open(p, encoding="utf-8", errors="ignore").read()
            except Exception as e:
                errors.append("%s:%s" % (fn[:40], type(e).__name__))
                continue
            if not _has_evidence(t):
                tid = fn.split("_")[0][:40]
                less.append(tid)
                seen.setdefault(tid, today)
    _save(out_p, {"date": today, "total": total, "evidence_less": len(less), "ids": less[:800]})
    _save(seen_p, seen)
    # 공유 폴더에 하루 1회 요약
    try:
        sh = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/bundle_gate_증거없는완료_%s.md" % today
        with open(sh, "w", encoding="utf-8") as f:
            f.write("# 증거 없는 완료 목록 %s\n\n완료 %d건 중 실재 증거 경로가 없는 것 %d건\n\n" % (today, total, len(less)))
            f.write("\n".join("- " + x for x in less[:200]) + "\n")
    except Exception as e:
        errors.append("NAS_WRITE:%s" % type(e).__name__)
    ok = not errors
    print(json.dumps({"mode": "evidence", "total": total, "evidence_less": len(less),
                      "errors": errors[:10], "ok": ok}, ensure_ascii=False))
    return 1 if (_honest() and not ok) else 0

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print("usage: bundle_gate_scan.py [preview|evidence]")
    elif args in ([], ["preview"]):
        sys.exit(preview() or 0)
    elif args == ["evidence"]:
        sys.exit(evidence() or 0)
    else:
        print("usage: bundle_gate_scan.py [preview|evidence]", file=sys.stderr)
        sys.exit(2)
