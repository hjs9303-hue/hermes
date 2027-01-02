#!/usr/bin/env python3
"""bundle_gate_scan.py — 261220-19. 묶음 마감 미리보기 + 증거 없는 완료 목록 (0토큰)."""
import hashlib, json, os, re, subprocess, sys, time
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

# 270102-35 증거 사각지대 수리: 상대경로·증거폴더 ID 매칭 + 변경분 해시 skip.
#   롤백(1초): BUNDLE_GATE_EVID_PATCH_V1=0 → 옛 절대경로 전용 판정·전수 재읽기.
EVID_PATCH_ENV = "BUNDLE_GATE_EVID_PATCH_V1"
REL_PATH_RE = re.compile(r'(?<![\w/.-])((?:[\w가-힣.-]+/)+[\w가-힣.-]+\.[A-Za-z0-9]{1,5})')
_ev_entries_cache = None

def _evid_patch_on():
    return os.getenv(EVID_PATCH_ENV, "1") != "0"

def _evidence_entries():
    global _ev_entries_cache
    if _ev_entries_cache is None:
        d = os.path.join(QUEUE, "증거")
        try:
            _ev_entries_cache = os.listdir(d)
        except Exception:
            _ev_entries_cache = []
    return _ev_entries_cache

def _ticket_id(fn, text):
    m = re.search(r'^id:\s*"?([^\s"]+)', text, re.M)
    if m:
        return m.group(1)[:40]
    parts = fn[:-3].split("_") if fn.endswith(".md") else fn.split("_")
    if len(parts) > 1 and parts[0] in ("auto", "chain"):
        return parts[1][:40]
    return parts[0][:40]

def _has_evidence2(text, tid=""):
    if _has_evidence(text):
        return True
    if not _evid_patch_on():
        return False
    for m in REL_PATH_RE.findall(text):
        for base in (QUEUE, os.path.join(HOME, ".hermes"), HOME):
            if os.path.exists(os.path.join(base, m)):
                return True
    if tid and len(tid) >= 4 and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", tid):
        pat = re.compile(r"(?<![0-9A-Za-z-])" + re.escape(tid) + r"(?![0-9A-Za-z])")
        for e in _evidence_entries():
            if pat.search(e):
                full = os.path.join(QUEUE, "증거", e)
                if os.path.isfile(full) or (os.path.isdir(full) and os.listdir(full)):
                    return True
    return False

def evidence():
    today = time.strftime("%Y%m%d")
    out_p = os.path.join(STATE, "evidence_less_%s.json" % today)
    seen_p = os.path.join(STATE, "evidence_attached.json")
    cache_p = os.path.join(STATE, "evidence_hash_cache.json")
    seen = _load(seen_p, {})
    cache = _load(cache_p, {}) if _evid_patch_on() else {}
    total = 0
    less = []
    errors = []
    cache_hits = 0
    rescanned = 0
    src = os.path.join(QUEUE, "완료")
    if not os.path.isdir(src):
        errors.append("NOT_SEEN:완료")
    for root, _, files in os.walk(src):
        for fn in files:
            if not fn.endswith(".md"):
                continue
            p = os.path.join(root, fn)
            total += 1
            rel = os.path.relpath(p, QUEUE)
            try:
                st = os.stat(p)
            except Exception as e:
                errors.append("%s:%s" % (fn[:40], type(e).__name__))
                continue
            hit = cache.get(rel)
            if hit and hit.get("mtime") == int(st.st_mtime) and hit.get("size") == st.st_size:
                cache_hits += 1
                has = bool(hit.get("has"))
                tid = hit.get("tid") or fn.split("_")[0][:40]
            else:
                rescanned += 1
                try:
                    raw = open(p, "rb").read()
                except Exception as e:
                    errors.append("%s:%s" % (fn[:40], type(e).__name__))
                    continue
                t = raw.decode("utf-8", errors="ignore")
                tid = _ticket_id(fn, t) if _evid_patch_on() else fn.split("_")[0][:40]
                has = _has_evidence2(t, tid)
                if _evid_patch_on():
                    cache[rel] = {"mtime": int(st.st_mtime), "size": st.st_size,
                                  "sha256": hashlib.sha256(raw).hexdigest(),
                                  "has": has, "tid": tid}
            if not has:
                less.append(tid)
                seen.setdefault(tid, today)
    _save(out_p, {"date": today, "total": total, "evidence_less": len(less), "ids": less[:800]})
    _save(seen_p, seen)
    if _evid_patch_on():
        _save(cache_p, cache)
    try:
        sh = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/bundle_gate_증거없는완료_%s.md" % today
        with open(sh, "w", encoding="utf-8") as f:
            f.write("# 증거 없는 완료 목록 %s\n\n완료 %d건 중 실재 증거 경로가 없는 것 %d건\n\n" % (today, total, len(less)))
            f.write("\n".join("- " + x for x in less[:200]) + "\n")
    except Exception as e:
        errors.append("NAS_WRITE:%s" % type(e).__name__)
    ok = not errors
    print(json.dumps({"mode": "evidence", "total": total, "evidence_less": len(less),
                      "cache_hits": cache_hits, "rescanned": rescanned,
                      "errors": errors[:10], "ok": ok}, ensure_ascii=False))
    return 1 if (_honest() and not ok) else 0

# ---------------------------------------------------------------------------
# 270102 ECC알짜(설치-큐 상태 불일치 & 검증완료 미설치 대조) — 기존 0토큰 스캐너에 모드 1개로 통합.
#   읽기 전용: queue.db mode=ro + 티켓 .md 읽기만. 새 DB·데몬·타이머 0.
#   롤백(1초): UNAPPLIED_DRIFT_CHECK_V1=0 → status DISABLED_BY_ENV, rc=0.
DRIFT_ROLLBACK_ENV = "UNAPPLIED_DRIFT_CHECK_V1"
DRIFT_SCRIPT_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_\-]*\.(?:py|sh)\b")
DRIFT_INSTALL_KW = re.compile(r"설치|신설|도입|구축|배치|운영\s*연결|모듈")
DRIFT_PATH_SCRIPT_RE = re.compile(r"scripts/(?:[A-Za-z0-9_\-]+/)*([A-Za-z0-9_][A-Za-z0-9_\-]*\.(?:py|sh))")


def _drift_front(text):
    """티켓 frontmatter 단순 파싱(key: value) — 실패 시 빈 dict."""
    out = {}
    if not text.startswith("---"):
        return out
    for ln in text.splitlines()[1:]:
        if ln.strip() == "---":
            break
        if ":" in ln:
            k, v = ln.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _drift_iso_epoch(s):
    try:
        import datetime as _dt
        return _dt.datetime.fromisoformat(s).timestamp()
    except Exception:
        return None


def _drift_refs(title, meta, installed_names, stem_to_name):
    """티켓 제목·메타(files)에서 scripts/ 최상위 스크립트 참조를 뽑는다(verify_cmd는 검사도구라 제외)."""
    text = title or ""
    files_v = meta.get("files") or ""
    for part in re.split(r"[,\s]+", files_v):
        if part.strip():
            text += " " + os.path.basename(part.strip().strip('"').strip("'"))
    refs = set(DRIFT_SCRIPT_RE.findall(text))
    for tok in re.findall(r"[A-Za-z0-9_]{10,}", title or ""):
        if tok in stem_to_name:
            refs.add(stem_to_name[tok])
    return sorted(r for r in refs if r in installed_names)


def drift(days=2):
    """설치-큐 상태 불일치 + 검증완료 미설치 대조 리포트(요약 JSON 1줄, rc=0)."""
    if os.getenv(DRIFT_ROLLBACK_ENV, "1").strip() == "0" or os.getenv("ENV", "").strip() == "0":
        print(json.dumps({"mode": "drift", "status": "DISABLED_BY_ENV", "ok": True,
                          "rollback": DRIFT_ROLLBACK_ENV + "=0"}, ensure_ascii=False))
        return 0
    import sqlite3
    db_path = os.path.join(HOME, ".hermes", "state", "queue.db")
    installed = {}
    installed_any = set()
    try:
        for nm in os.listdir(SCRIPTS):
            fp = os.path.join(SCRIPTS, nm)
            if os.path.isfile(fp) and nm.endswith((".py", ".sh")):
                installed[nm] = os.path.getmtime(fp)
        for root, dirs, names in os.walk(SCRIPTS):
            dirs[:] = [d for d in dirs if d not in ("__pycache__")]
            for nm in names:
                if nm.endswith((".py", ".sh")) and ".bak" not in nm:
                    installed_any.add(nm)
    except Exception as e:
        print(json.dumps({"mode": "drift", "ok": False, "status": "ERROR",
                          "error": "scripts:%s" % type(e).__name__}, ensure_ascii=False))
        return 1
    stem_to_name = {}
    for nm in installed:
        st = nm.rsplit(".", 1)[0]
        if len(st) >= 10:
            stem_to_name[st] = nm
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=5)
        try:
            rows = list(con.execute(
                "SELECT id, folder, title, filename, updated_at FROM tickets WHERE folder IN ('대기','보류')"))
            pending_by = {}
            for r in rows:
                pending_by[r[1]] = pending_by.get(r[1], 0) + 1
            pending_total = len(rows)

            # A) 설치-큐 상태 불일치: 대기/보류 티켓이 가리키는 스크립트가 티켓 생성 뒤에 이미 설치되어 있는데
            #    큐 상태가 아직 대기/보류인 건.
            mismatch = []
            for tid, folder, title, fn, upd in rows:
                fp = os.path.join(QUEUE, fn or "")
                try:
                    text = open(fp, encoding="utf-8", errors="ignore").read()
                except Exception:
                    text = ""
                meta = _drift_front(text)
                created = _drift_iso_epoch(meta.get("created") or "")
                title_install = bool(DRIFT_INSTALL_KW.search(title or ""))
                refs = _drift_refs(title or "", meta, installed, stem_to_name)
                if not refs or not title_install:
                    continue
                hit = []
                for r in refs:
                    mt = installed.get(r, 0)
                    if created is None or mt > created + 60:
                        hit.append(r)
                if hit:
                    mismatch.append({"id": tid, "folder": folder, "title": (title or "")[:80],
                                     "scripts": hit, "created": meta.get("created", ""),
                                     "installed_mtime": {h: time.strftime("%m-%d %H:%M",
                                                         time.localtime(installed[h])) for h in hit},
                                     "reason": "installed_after_ticket_created"})

            # B) 검증완료 미설치: 최근 N일 완료 티켓이 scripts/<파일> 설치를 주장하지만 실제로 없는 건.
            cutoff = time.time() - days * 86400
            comp = list(con.execute(
                "SELECT id, title, filename, updated_at FROM tickets WHERE folder='완료' AND updated_at >= ? "
                "ORDER BY updated_at DESC", (cutoff,)))
            not_installed = []
            for tid, title, fn, upd in comp:
                fp = os.path.join(QUEUE, fn or "")
                try:
                    text = open(fp, encoding="utf-8", errors="ignore").read()
                except Exception:
                    text = ""
                all_txt = (title or "") + "\n" + text
                names = set(DRIFT_PATH_SCRIPT_RE.findall(all_txt))
                if "설치" not in all_txt and "신설" not in all_txt and "배치" not in all_txt and "구축" not in all_txt:
                    names = set()
                missing = sorted(n for n in names if n not in installed_any)
                if missing:
                    not_installed.append({"id": tid, "title": (title or "")[:80],
                                          "missing": missing[:5],
                                          "updated": time.strftime("%m-%d %H:%M", time.localtime(upd or 0))})
        finally:
            con.close()
    except Exception as e:
        print(json.dumps({"mode": "drift", "ok": False, "status": "ERROR",
                          "error": "queue_db:%s" % type(e).__name__}, ensure_ascii=False))
        return 1

    unapplied = len(mismatch) + len(not_installed)
    out = {
        "mode": "drift", "ok": True,
        "status": "DRIFT" if unapplied else "PASS",
        "readonly": True, "queue_db": db_path,
        "pending": {"대기": pending_by.get("대기", 0), "보류": pending_by.get("보류", 0),
                    "total": pending_total},
        "installed_scripts": len(installed),
        "unapplied_count": unapplied,
        "installed_queue_mismatch_count": len(mismatch),
        "verified_not_installed_count": len(not_installed),
        "unapplied_ratio": {"numerator": unapplied, "denominator": pending_total,
                            "pct": round(100.0 * unapplied / pending_total, 2) if pending_total else 0.0},
        "installed_queue_mismatch": mismatch,
        "verified_not_installed": not_installed,
        "window_days": days,
        "rollback": DRIFT_ROLLBACK_ENV + "=0",
        "token_cost": 0,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print("usage: bundle_gate_scan.py [preview|evidence|drift [--days N]]")
    elif args in ([], ["preview"]):
        sys.exit(preview() or 0)
    elif args == ["evidence"]:
        sys.exit(evidence() or 0)
    elif args and args[0] == "drift":
        _days = 2
        if "--days" in args and args.index("--days") + 1 < len(args):
            try:
                _days = int(args[args.index("--days") + 1])
            except ValueError:
                _days = 2
        sys.exit(drift(_days) or 0)
    else:
        print("usage: bundle_gate_scan.py [preview|evidence|drift [--days N]]", file=sys.stderr)
        sys.exit(2)
