#!/usr/bin/env python3
"""astra_order_ticket_bridge.py — 코덱스_함 대기 주문(ORDER_*)을 queue_board 공식 티켓으로 넘긴다.
롤백: ASTRA_ORDER_TICKET_V1=0 (즉시 비활성)
멱등: state/astra_order_ticket_seen.json + 큐 폴더에 같은 제목 티켓 존재 확인
원칙: 삭제 0 · 새 데몬 0 · 주문 원문 무수정 · 납품물이 이미 있는 주문은 건너뜀
"""
import json, os, pathlib, re, subprocess, sys, datetime

ENABLED = os.environ.get("ASTRA_ORDER_TICKET_V1", "1").strip().lower() not in ("0", "false", "off", "no")
SIG = pathlib.Path.home() / ".hermes/state/codex_inbox_signal.json"
SEEN = pathlib.Path.home() / ".hermes/state/astra_order_ticket_seen.json"
QB = pathlib.Path.home() / ".hermes/scripts/queue_board.py"
BOX = pathlib.Path(os.environ.get("ASTRA_ORDER_BOX", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"))
SHARED_BOX = pathlib.Path("/mnt/nas_10tb/hermes/헤르메스 프로젝트/05_시스템/공동수거함")
if SHARED_BOX.is_dir() and "ASTRA_ORDER_BOX" not in os.environ:
    BOX = SHARED_BOX
CUTOFF_TS = float(os.environ.get("ASTRA_ORDER_CUTOFF_TS", "1798897500"))  # 2027-01-02 22:45 KST 이후 파일만 접수
QUEUE = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
MAX = int(os.environ.get("ASTRA_ORDER_TICKET_MAX", "3"))
LOG = pathlib.Path.home() / ".hermes/logs/astra_order_ticket_bridge.log"


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception as _silent_e:
        print("[silent-io] scripts/astra_order_ticket_bridge.py:24 %r" % (_silent_e,), file=sys.stderr)


def key_of(name):
    stem = re.sub(r"\.[^.]+$", "", name)
    stem = re.sub(r"^\[클로드\]_", "", stem)
    k = re.sub(r"^(ORDER|ASK)_(CODEX|ASTRA|SOL|CLAUDE)_", "", stem, flags=re.I)
    k = re.sub(r"^(ORDER|ASK)_", "", k, flags=re.I)
    k = re.sub(r"_20\d{6}$|_27\d{4}$", "", k)
    return k


def ticket_exists(tok):
    for sub in ("대기", "진행중", "완료", "보류"):
        d = QUEUE / sub
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            if tok and tok in p.name:
                return str(p)
    return ""


def main():
    if not ENABLED:
        print("disabled")
        return 0
    if not SIG.exists():
        print("no signal file")
        return 0
    try:
        pend = json.loads(SIG.read_text(encoding="utf-8")).get("pending_codex") or []
    except Exception as e:
        print("signal parse err", e)
        return 0
    try:
        raw = json.loads(SEEN.read_text(encoding="utf-8")) if SEEN.exists() else {}
        seen = {k: v for k, v in raw.items()
                if isinstance(v, dict) and str(v.get("status","")).startswith(("ticket_created","deliverable_exists","ticket_exists","blocked"))}
    except Exception:
        seen = {}
    try:
        box_names = [p.name for p in BOX.iterdir() if p.is_file()]
    except Exception:
        box_names = []

    claude_cands = []
    for n in box_names:
        if n.startswith(("[클로드]_ORDER_", "[클로드]_ASK_")):
            try:
                if (BOX / n).stat().st_mtime >= CUTOFF_TS:
                    claude_cands.append(n)
            except Exception:
                pass
    all_cands = list(dict.fromkeys(list(pend) + sorted(claude_cands)))
    made = 0
    for name in all_cands:
        _nu = name.upper()
        _is_claude = name.startswith(("[클로드]_ORDER_", "[클로드]_ASK_"))
        if not (_nu.startswith(("ORDER_", "ASK_")) or _is_claude):
            continue
        try:
            if (BOX / name).exists() and (BOX / name).stat().st_mtime < CUTOFF_TS:
                continue
        except Exception:
            pass
        if name in seen:
            continue
        k = key_of(name)
        tok = k[:22].upper()
        hit = [n for n in box_names if tok and tok in n.upper() and n != name
               and not n.upper().startswith(("ORDER_", "ASK_")) and not n.startswith(("[클로드]_ORDER_", "[클로드]_ASK_"))]
        if hit:
            seen[name] = {"ts": datetime.datetime.now().isoformat(timespec="seconds"),
                          "status": "deliverable_exists", "hit": hit[0]}
            continue
        ex = ticket_exists(k[:40])
        if ex:
            seen[name] = {"ts": datetime.datetime.now().isoformat(timespec="seconds"),
                          "status": "ticket_exists", "hit": ex}
            continue
        if made >= MAX:
            break
        src = BOX / name
        try:
            body = src.read_text(encoding="utf-8", errors="ignore")[:6000]
        except Exception:
            body = f"(원문 읽기 실패: {src})"
        content = (f"[아스트라 주문 자동접수] {name}\n"
                   f"원문: {src}\n"
                   f"target_file: {src}\n\n"
                   f"이 티켓은 코덱스_함에 대기 중이던 주문을 queue_board 로 옮긴 것이다.\n"
                   f"주문 원문을 읽고 수행한 뒤, 납품물을 같은 폴더({BOX})에 쓰고\n"
                   f"REPLY_{name} 한 줄 파일로 결과를 남겨라.\n\n--- 주문 원문 ---\n{body}")
        title = f"클로드발주_{k[:60]}" if _is_claude else f"아스트라주문_{k[:60]}"
        _vcmd = ('find "%s" -maxdepth 1 -type f -iname "*%s*" '
                 '! -iname "ORDER_*" ! -iname "ASK_*" -size +0c | grep -q .' % (BOX, tok))
        cmd = ["/usr/bin/python3", str(QB), "add",
               "--title", title,
               "--priority", "P1", "--tier", "auto", "--recipe", "custom",
               "--source", "astra_order_bridge", "--content", content, "--file", str(src),
               "--dod", f"납품물을 {BOX} 에 쓰고 REPLY_{name} 남김"]
        if os.environ.get("ASTRA_ORDER_VERIFY_V1", "1") != "0":
            cmd += ["--verify-cmd", _vcmd]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            out = ((r.stdout or "") + (r.stderr or "")).strip()
            ok = r.returncode == 0
            if ok:
                made += 1
                seen[name] = {"ts": datetime.datetime.now().isoformat(timespec="seconds"),
                              "status": "ticket_created", "title": title, "out": out[-160:]}
            elif r.returncode in (4, 12):
                seen[name] = {"ts": datetime.datetime.now().isoformat(timespec="seconds"),
                              "status": f"blocked_rc{r.returncode}", "out": out[-160:]}
            log(f"{name} -> rc={r.returncode} {out[-160:].replace(chr(10),' ')}")
            print(name, r.returncode, out[-200:].replace("\n", " "))
        except Exception as e:
            log(f"{name} err {e}")
            print(name, "err", e)
    SEEN.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    print("made", made)
    try:
        relay_sync()
    except Exception as _relay_exc:
        log(f"relay err {type(_relay_exc).__name__}: {_relay_exc}")
        print("relay_err", type(_relay_exc).__name__, str(_relay_exc)[:160])
    return 0


# ===== NEON<->ASTRA RELAY V1 (270101) — 제미나이_함 ↔ 코덱스_함 양방향 요청/반환 릴레이 =====
# 롤백(1초): NEON_ASTRA_RELAY_V1=0 → 이 블록만 no-op (기존 주문→티켓 접수 동작 그대로)
# 원칙: 삭제 0 · 덮어쓰기 0 · 원문 무수정 · 중복은 job_id/req_id/rev 기준(해시는 무결성 확인용)
# 연결: drive_box_0token_sync.sh:2558-2559 가 이 파일을 2분마다 실행 → relay_sync() 동승
#   - 요청: 제미나이_함 ORDER_ASTRA_*/ASK_ASTRA_* → 코덱스_함 (기존 드라이브 동기화가 업로드)
#   - 역방향: 코덱스_함 ASK_NEON_*/ORDER_NEON_* → 제미나이_함 (+ gitleaks 통과 시 gemini_box: 로 copyto)
#   - 반환: REPLY_* 를 요청자 함으로 복사 → 원장 status=returned → state_wake add + #총괄 기록
RELAY_ON = os.environ.get("NEON_ASTRA_RELAY_V1", "1").strip().lower() not in ("0", "false", "off", "no")
RELAY_LEDGER = pathlib.Path(os.environ.get(
    "NA_RELAY_LEDGER", str(pathlib.Path.home() / ".hermes/state/astra_neon_relay_ledger.json")))
RELAY_RECEIPT = pathlib.Path(os.environ.get(
    "NA_RELAY_RECEIPT", str(pathlib.Path.home() / ".hermes/state/receipts/astra_neon_relay_last.json")))
RELAY_LOCK = pathlib.Path(os.environ.get(
    "NA_RELAY_LOCK", str(pathlib.Path.home() / ".hermes/state/astra_neon_relay.lock")))
RELAY_NEON_BOX = pathlib.Path(os.environ.get(
    "NA_RELAY_NEON_BOX", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함"))
RELAY_CODEX_BOX = pathlib.Path(os.environ.get(
    "NA_RELAY_CODEX_BOX", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/코덱스_함"))
RELAY_QUEUE_DB = pathlib.Path(os.environ.get(
    "NA_RELAY_QUEUE_DB", str(pathlib.Path.home() / ".hermes/state/queue.db")))
RELAY_TEAM_BUS = os.environ.get(
    "NA_RELAY_TEAM_BUS", str(pathlib.Path.home() / ".hermes/scripts/team_bus.py"))
RELAY_STATE_WAKE = os.environ.get(
    "NA_RELAY_STATE_WAKE", str(pathlib.Path.home() / ".hermes/scripts/state_wake.py"))
RELAY_RCLONE = os.environ.get(
    "NA_RELAY_RCLONE", str(pathlib.Path.home() / ".local/bin/rclone"))
RELAY_GITLEAKS = os.environ.get(
    "NA_RELAY_GITLEAKS", str(pathlib.Path.home() / ".local/bin/gitleaks"))
RELAY_GEMINI_REMOTE = os.environ.get("NA_RELAY_GEMINI_REMOTE", "gemini_box:")
RELAY_NOTIFY = os.environ.get("NA_RELAY_NOTIFY", "1").strip() != "0"
RELAY_UPLOAD = os.environ.get("NA_RELAY_UPLOAD", "1").strip() != "0"

_RELAY_RULES = (
    ("neon->astra", RELAY_NEON_BOX, RELAY_CODEX_BOX, re.compile(r"^(?:ORDER|ASK)_ASTRA_", re.I)),
    ("astra->neon", RELAY_CODEX_BOX, RELAY_NEON_BOX, re.compile(r"^(?:ASK|ORDER)_NEON_", re.I)),
)


def _relay_now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _relay_sha(path_obj):
    import hashlib
    h = hashlib.sha256()
    with open(path_obj, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _relay_identity(name, text):
    """파일명·본문 머리에서 job_id / req_id / rev 를 뽑는다(내용 해시는 중복 판정에 쓰지 않는다)."""
    stem = re.sub(r"\.[^.]+$", "", name)
    m = re.match(r"^(ORDER|ASK)_(ASTRA|CODEX|NEON|GEMINI|SOL)_(.+)$", stem, re.I)
    rest = m.group(3) if m else stem
    head = (text or "")[:8000]

    def _hdr(keys):
        mm = re.search(r"(?im)^\s*(?:[-*]\s*)?(?:" + keys + r")\s*[:=]\s*[`\"']?([^\s`\"',]+)", head)
        return mm.group(1).strip() if mm else ""

    job = _hdr(r"job[ _-]?id|작업\s*id")
    req = _hdr(r"req[ _-]?id|request[ _-]?id|요청\s*id")
    rev_s = _hdr(r"rev(?:ision)?|개정(?:\s*번호)?")
    rev = 1
    if re.fullmatch(r"\d{1,4}", rev_s or ""):
        rev = int(rev_s)
    else:
        mr = re.search(r"(?:^|_)(?:R|REV|V)(\d{1,4})$", rest, re.I)
        if mr:
            rev = int(mr.group(1))
    base = rest
    for _ in range(3):
        base = re.sub(r"_(?:20\d{6}(?:_\d{4})?|\d{8}|(?:R|REV|V)\d{1,4})$", "", base, flags=re.I)
    base = base.strip("_- ") or rest
    if not job:
        job = base.upper()
    if not req:
        req = re.sub(r"_(?:R|REV|V)\d{1,4}$", "", stem, flags=re.I).upper()
    return job[:96], req[:128], max(1, rev)


def _relay_tokens(job_id, req_id):
    toks = set()
    for t in (job_id, req_id):
        t = str(t or "").upper().strip()
        if not t:
            continue
        t2 = re.sub(r"^(?:ORDER|ASK)_(?:ASTRA|CODEX|NEON|GEMINI|SOL)_", "", t)
        for _ in range(3):
            t2 = re.sub(r"_(?:20\d{6}(?:_\d{4})?|\d{8}|(?:R|REV|V)\d{1,4})$", "", t2)
        for cand in (t, t2):
            if len(cand) >= 5:
                toks.add(cand)
    return sorted(toks)


def _relay_load():
    try:
        d = json.loads(RELAY_LEDGER.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("entries"), dict):
            if not isinstance(d.get("stats"), dict):
                d["stats"] = {}
            return d
    except Exception:
        pass
    return {"v": 1, "updated_at": "", "entries": {}, "stats": {}}


def _relay_save(ledger):
    ledger["updated_at"] = _relay_now()
    RELAY_LEDGER.parent.mkdir(parents=True, exist_ok=True)
    tmp = RELAY_LEDGER.with_name(RELAY_LEDGER.name + ".tmp.%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, RELAY_LEDGER)


def _relay_copy_new(src_path, dst_dir, want_name, sha):
    """덮어쓰기 0 복사. 같은 내용이 이미 있으면 그대로 재사용, 다른 내용이면 새 이름(__r<sha8>)."""
    import shutil
    dst = dst_dir / want_name
    if dst.exists():
        if dst.is_file() and _relay_sha(dst) == sha:
            return dst, False, "already_same"
        stem, ext = os.path.splitext(want_name)
        alt = dst_dir / (stem + "__r" + sha[:8] + ext)
        if alt.exists() and alt.is_file() and _relay_sha(alt) == sha:
            return alt, False, "already_same_alt"
        n = 2
        while alt.exists():
            alt = dst_dir / (stem + "__r" + sha[:8] + "_" + str(n) + ext)
            n += 1
        dst = alt
    tmp = dst_dir / ("." + dst.name + ".relay.tmp." + str(os.getpid()))
    shutil.copyfile(str(src_path), str(tmp))
    try:
        with open(tmp, "rb") as fh:
            os.fsync(fh.fileno())
    except OSError as _silent_e:
        print("[silent-io] scripts/astra_order_ticket_bridge.py:275 %r" % (_silent_e,), file=sys.stderr)
    if dst.exists():
        os.replace(tmp, dst_dir / ("." + dst.name + ".relaydup." + sha[:8]))
        return dst_dir / ("." + dst.name + ".relaydup." + sha[:8]), False, "race_keep_other"
    os.replace(tmp, dst)
    return dst, True, "copied"


def _relay_upload_to_neon(path_obj):
    """제미나이_함에 놓인 파일을 외부 네온이 보는 드라이브(gemini_box:)로 올린다. gitleaks 통과 필수."""
    if not RELAY_UPLOAD:
        return "disabled"
    try:
        g = subprocess.run(
            [RELAY_GITLEAKS, "detect", "--no-git", "--source", str(path_obj),
             "--no-banner", "--no-color", "--redact",
             "--report-format", "json", "--report-path", "-"],
            capture_output=True, text=True, timeout=60)
        grc = g.returncode
    except Exception as exc:
        return "gitleaks_err:" + type(exc).__name__
    if grc != 0:
        return "gitleaks_blocked"
    dest = RELAY_GEMINI_REMOTE + path_obj.name
    try:
        r = subprocess.run([RELAY_RCLONE, "copyto", str(path_obj), dest, "--timeout", "60s"],
                           capture_output=True, text=True, timeout=90)
    except Exception as exc:
        return "rclone_err:" + type(exc).__name__
    if r.returncode != 0:
        return "rclone_rc%s" % r.returncode
    return "uploaded"


def _relay_notify(msg, ticket=""):
    if not RELAY_NOTIFY:
        return "disabled"
    cmd = ["/usr/bin/python3", RELAY_TEAM_BUS, "send", "#총괄", msg[:238],
           "--from", "neon_astra_relay", "--kind", "info"]
    if ticket:
        cmd += ["--ticket", str(ticket)[:80]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        return "ok" if r.returncode == 0 else ("rc%s" % r.returncode)
    except Exception as exc:
        return "err:" + type(exc).__name__


def _relay_wake(ticket):
    if not RELAY_NOTIFY:
        return "disabled"
    try:
        r = subprocess.run(
            ["/usr/bin/python3", RELAY_STATE_WAKE, "emit", "add",
             "--ticket", str(ticket)[:80], "--who", "neon_astra_relay"],
            capture_output=True, text=True, timeout=25)
        return "rc%s" % r.returncode
    except Exception as exc:
        return "err:" + type(exc).__name__


def _relay_queue_lookup(tokens):
    """기존 queue.db 작업 원장에서 같은 job 토큰 티켓을 찾는다(읽기 전용)."""
    if not RELAY_QUEUE_DB.is_file():
        return None
    try:
        import sqlite3
        con = sqlite3.connect("file:" + str(RELAY_QUEUE_DB) + "?mode=ro", uri=True, timeout=2)
    except Exception:
        return None
    try:
        for tok in tokens:
            if len(tok) < 6:
                continue
            rows = con.execute(
                "SELECT id,status,folder,claimed_by,title,filename FROM tickets "
                "WHERE UPPER(id) LIKE ? OR UPPER(filename) LIKE ? OR UPPER(title) LIKE ? "
                "ORDER BY updated_at DESC LIMIT 2",
                ("%" + tok + "%", "%" + tok + "%", "%" + tok + "%")).fetchall()
            if rows:
                r = rows[0]
                return {"ticket_id": r[0], "status": r[1], "folder": r[2],
                        "claimed_by": r[3] or "", "title": (r[4] or "")[:120], "filename": r[5] or ""}
    except Exception:
        return None
    finally:
        con.close()
    return None


def relay_sync():
    """양방향 요청 전달 → 반환 복사 → 원장/영수증 갱신 → #총괄 기록 + state_wake 기상."""
    if not RELAY_ON:
        print("relay disabled")
        return 0
    import fcntl
    import time as _time
    t0 = _time.time()
    lock_f = None
    try:
        RELAY_LOCK.parent.mkdir(parents=True, exist_ok=True)
        lock_f = open(str(RELAY_LOCK), "w")
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("relay busy skip")
        return 0
    except Exception:
        lock_f = None
    run = {"scanned_requests": 0, "forwarded_new": 0, "duplicates_skipped": 0,
           "replies_relayed": 0, "uploads_ok": 0, "uploads_blocked": 0,
           "tickets_linked": 0, "notices": 0, "wakes": 0, "errors": 0}
    actions = []
    ledger = _relay_load()
    entries = ledger["entries"]
    now = _relay_now()
    try:
        # 1) 요청 파일 스캔 (지정 접두어만 → 왕복 폭주 불가)
        for direction, src_box, dst_box, rx in _RELAY_RULES:
            if not src_box.is_dir() or not dst_box.is_dir():
                continue
            try:
                names = sorted(os.listdir(src_box))
            except OSError:
                continue
            for name in names:
                if not rx.match(name) or name.startswith("."):
                    continue
                p = src_box / name
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    st = p.stat()
                    if st.st_size <= 0 or st.st_size > 2 * 1024 * 1024:
                        continue
                    with open(p, "rb") as fh:
                        text = fh.read(20000).decode("utf-8", "ignore")
                    sha = _relay_sha(p)
                except OSError:
                    continue
                run["scanned_requests"] += 1
                job_id, req_id, rev = _relay_identity(name, text)
                key = "%s|%s|%s|rev%d" % (direction, job_id, req_id, rev)
                ent = entries.get(key)
                if isinstance(ent, dict):
                    ent["dup_seen"] = int(ent.get("dup_seen", 0)) + 1
                    ent["last_dup_at"] = now
                    if ent.get("sha256") and ent.get("sha256") != sha and not ent.get("sha_mismatch_same_rev"):
                        ent["sha_mismatch_same_rev"] = True
                        ent.setdefault("events", []).append({
                            "ts": now, "event": "dup_same_rev_diff_sha",
                            "detail": "같은 job/req/rev, 내용 해시 다름 → 새 요청으로 보지 않음(개정 rev를 올려야 함)"})
                    run["duplicates_skipped"] += 1
                    continue
                prefix = "%s|%s|%s|rev" % (direction, job_id, req_id)
                higher = False
                for k in entries:
                    if k.startswith(prefix):
                        try:
                            if int(k[len(prefix):] or 0) > rev:
                                higher = True
                                break
                        except ValueError:
                            pass
                if higher:
                    run["duplicates_skipped"] += 1
                    continue
                try:
                    dst_path, copied, mode = _relay_copy_new(p, dst_box, name, sha)
                except Exception:
                    run["errors"] += 1
                    continue
                ent = {
                    "job_id": job_id, "req_id": req_id, "rev": rev, "direction": direction,
                    "src_box": str(src_box), "dst_box": str(dst_box),
                    "request_file": name, "dst_file": dst_path.name,
                    "sha256": sha, "size": st.st_size,
                    "status": "forwarded", "copied": bool(copied), "copy_mode": mode,
                    "ticket_id": "", "ticket_status": "", "reply_file": "",
                    "created_at": now, "updated_at": now,
                    "events": [{"ts": now, "event": "forwarded",
                                "detail": "%s/%s -> %s/%s (%s)" % (src_box.name, name, dst_box.name, dst_path.name, mode)}],
                }
                entries[key] = ent
                run["forwarded_new"] += 1
                actions.append("forward:%s:%s:rev%d" % (direction, job_id, rev))
                if dst_box == RELAY_NEON_BOX and RELAY_UPLOAD:
                    up = _relay_upload_to_neon(dst_path)
                    ent["drive_upload"] = up
                    ent["events"].append({"ts": now, "event": "drive_upload", "detail": up})
                    if up == "uploaded":
                        run["uploads_ok"] += 1
                    elif str(up).startswith("gitleaks"):
                        run["uploads_blocked"] += 1
                msg = "[네온↔아스트라 릴레이] 요청 전달 %s job=%s req=%s rev=%d → %s/%s" % (
                    direction, job_id, req_id, rev, dst_box.name, dst_path.name)
                if _relay_notify(msg, ticket=job_id) != "disabled":
                    run["notices"] += 1
                wk = _relay_wake(job_id)
                ent["wake_forward"] = wk
                if wk != "disabled":
                    run["wakes"] += 1
                tk = _relay_queue_lookup(_relay_tokens(job_id, req_id))
                if tk:
                    ent["ticket_id"] = tk["ticket_id"]
                    ent["ticket_status"] = tk["status"]
                    ent["ticket_claimed_by"] = tk.get("claimed_by", "")
                    run["tickets_linked"] += 1
        # 2) 진행 중 항목: 티켓 상태 갱신 + REPLY_* 반환 복사
        for key, ent in list(entries.items()):
            if not isinstance(ent, dict):
                continue
            direction = ent.get("direction", "")
            job_id = ent.get("job_id", "")
            req_id = ent.get("req_id", "")
            src_box = pathlib.Path(ent.get("src_box") or (RELAY_NEON_BOX if direction == "neon->astra" else RELAY_CODEX_BOX))
            dst_box = pathlib.Path(ent.get("dst_box") or (RELAY_CODEX_BOX if direction == "neon->astra" else RELAY_NEON_BOX))
            toks = _relay_tokens(job_id, req_id)
            tk = _relay_queue_lookup(toks)
            if tk:
                changed = (ent.get("ticket_status") != tk["status"]) or (ent.get("ticket_id") != tk["ticket_id"])
                ent["ticket_id"] = tk["ticket_id"]
                ent["ticket_status"] = tk["status"]
                ent["ticket_claimed_by"] = tk.get("claimed_by", "")
                if changed:
                    ent["updated_at"] = now
                    ent.setdefault("events", []).append({
                        "ts": now, "event": "ticket_state",
                        "detail": "%s %s (%s)" % (tk["ticket_id"], tk["status"], tk.get("claimed_by") or "-")})
                    run["tickets_linked"] += 1
                if tk["status"] == "완료" and ent.get("status") == "returned":
                    ent["status"] = "closed"
                    ent["closed_at"] = now
                    ent.setdefault("events", []).append({"ts": now, "event": "closed", "detail": "티켓 %s 완료" % tk["ticket_id"]})
            if ent.get("status") == "closed" or ent.get("reply_file"):
                continue
            # 반환 파일(REPLY_*) 찾기: 상대 함(dst_box) 우선, 없으면 요청자 함(src_box)
            reply_name, reply_src_is_dst = "", False
            for box, is_dst in ((dst_box, True), (src_box, False)):
                try:
                    for rn in sorted(os.listdir(box)):
                        if not rn.upper().startswith("REPLY_"):
                            continue
                        up = rn.upper()
                        if any(t in up for t in toks) and (box / rn).is_file():
                            reply_name, reply_src_is_dst = rn, is_dst
                            break
                except OSError:
                    pass
                if reply_name:
                    break
            if not reply_name:
                continue
            reply_from = dst_box if reply_src_is_dst else src_box
            reply_to = src_box if reply_src_is_dst else dst_box
            reply_dst_name = ""
            reply_sha = ""
            try:
                rp = reply_from / reply_name
                reply_sha = _relay_sha(rp)
                if reply_src_is_dst:
                    cp, _done, _mode = _relay_copy_new(rp, reply_to, reply_name, reply_sha)
                    reply_dst_name = cp.name
            except Exception:
                run["errors"] += 1
                continue
            ent["reply_file"] = reply_name
            ent["reply_sha256"] = reply_sha
            ent["reply_from_box"] = reply_from.name
            ent["reply_copied_to"] = reply_dst_name
            ent["status"] = "returned"
            ent["returned_at"] = now
            ent["updated_at"] = now
            ent.setdefault("events", []).append({
                "ts": now, "event": "returned",
                "detail": "%s/%s -> %s/%s" % (reply_from.name, reply_name, reply_to.name, reply_dst_name or "-")})
            run["replies_relayed"] += 1
            actions.append("reply:%s:%s" % (direction, job_id))
            if reply_src_is_dst and reply_to == RELAY_NEON_BOX and RELAY_UPLOAD:
                up = _relay_upload_to_neon(reply_to / reply_dst_name)
                ent["reply_drive_upload"] = up
                ent["events"].append({"ts": now, "event": "reply_drive_upload", "detail": up})
                if up == "uploaded":
                    run["uploads_ok"] += 1
                elif str(up).startswith("gitleaks"):
                    run["uploads_blocked"] += 1
            msg = "[네온↔아스트라 릴레이] 결과 반환 %s job=%s req=%s ← %s/%s" % (
                direction, job_id, req_id, reply_from.name, reply_name)
            if _relay_notify(msg, ticket=ent.get("ticket_id") or job_id) != "disabled":
                run["notices"] += 1
            wk = _relay_wake(ent.get("ticket_id") or job_id)
            ent["wake_return"] = wk
            if wk != "disabled":
                run["wakes"] += 1
        # 3) 원장·영수증·로그
        st = ledger.setdefault("stats", {})
        st["runs"] = int(st.get("runs", 0)) + 1
        for k2 in ("forwarded_new", "duplicates_skipped", "replies_relayed", "uploads_ok", "uploads_blocked", "tickets_linked", "notices", "wakes", "errors"):
            st[k2 + "_total"] = int(st.get(k2 + "_total", 0)) + int(run.get(k2, 0))
        _relay_save(ledger)
        by_status = {}
        for e in entries.values():
            if isinstance(e, dict):
                s = str(e.get("status") or "?")
                by_status[s] = by_status.get(s, 0) + 1
        receipt = {"ts": now, "switch": "NEON_ASTRA_RELAY_V1=" + ("1" if RELAY_ON else "0"),
                   "run": run, "actions": actions[:30], "entries_total": len(entries),
                   "by_status": by_status, "upload": bool(RELAY_UPLOAD), "notify": bool(RELAY_NOTIFY),
                   "delete": 0, "overwrite": 0, "elapsed_ms": int((_time.time() - t0) * 1000)}
        try:
            RELAY_RECEIPT.parent.mkdir(parents=True, exist_ok=True)
            tmp = RELAY_RECEIPT.with_name(RELAY_RECEIPT.name + ".tmp.%d" % os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(receipt, fh, ensure_ascii=False, indent=1)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, RELAY_RECEIPT)
        except OSError as _silent_e:
            print("[silent-io] scripts/astra_order_ticket_bridge.py:592 %r" % (_silent_e,), file=sys.stderr)
        if actions or run["errors"]:
            log("relay run new=%d dup=%d reply=%d tickets=%d notices=%d wakes=%d errors=%d actions=%s" % (
                run["forwarded_new"], run["duplicates_skipped"], run["replies_relayed"], run["tickets_linked"],
                run["notices"], run["wakes"], run["errors"], ",".join(actions[:8])))
        print("relay new=%d dup=%d reply=%d tickets=%d entries=%d" % (
            run["forwarded_new"], run["duplicates_skipped"], run["replies_relayed"], run["tickets_linked"], len(entries)))
    finally:
        try:
            if lock_f is not None:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
                lock_f.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    if "--relay-only" in sys.argv:
        try:
            relay_sync()
        except Exception as _relay_exc:
            log(f"relay err {type(_relay_exc).__name__}: {_relay_exc}")
            print("relay_err", type(_relay_exc).__name__, str(_relay_exc)[:160])
        sys.exit(0)
    sys.exit(main())
