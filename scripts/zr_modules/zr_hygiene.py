"""zero_routines domain module: zr_hygiene (10 routines, ZR_4SPLIT_V1)."""
from zr_modules.zr_core import *
from zr_modules.zr_core import _dead_scan_refs, _heavy_due, _heavy_mark, _heavy_skip, _run, _run_zero_script  # [AUTO_PRIV_FIX]
from zr_modules import zr_core as _core

def r05_archive_candidates(apply=False):
    """공유 폴더의 .bak_* 와 오래된 미진행 서류 후보 수만 센다(이동은 --apply)."""
    roots = ["/mnt/nas_10tb/hermes/04_에이전트_협업/공유"]
    baks = 0
    for root in roots:
        try:
            for d in os.listdir(root):
                if ".bak_" in d or d.startswith("_bak"):
                    baks += 1
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L15", "zr_hygiene", exc=_e)
    try:
        n = sum(1 for f in os.listdir(os.path.join(QROOT, "보류")) if f.endswith(".md"))
    except OSError:
        n = 0
    return {"name": "r05_archive_candidates", "field": "문서·색인", "ok": True,
            "summary": "공유 .bak_* %d건 · 보류 %d건 — 아카이브 후보(이동은 별도 승인)" % (baks, n),
            "detail": []}



def r06_meili_sync(apply=False):
    if not apply:
        return {"name": "r06_meili_sync", "field": "문서·색인", "ok": True,
                "summary": "Meilisearch 색인 동기화 미리보기(적용은 --apply)", "detail": []}
    if not _heavy_due("r06_meili_sync"):
        return _heavy_skip("r06_meili_sync", "문서·색인", "Meilisearch 전체 재색인")
    code, out = _run([PY, SCRIPTS + "/meili_sync.py"], 300)
    if code == 0:
        _heavy_mark("r06_meili_sync")
    tail = out.splitlines()[-1] if out.strip() else ""
    return {"name": "r06_meili_sync", "field": "문서·색인", "ok": code == 0,
            "summary": "Meilisearch 색인 동기화: " + tail[:160], "detail": []}



def r13_nas_dedupe(apply=False):
    """AA040: NAS 중복정리 다이어트 보고를 0토큰으로 생성(읽기 전용, 삭제·이동 없음)."""
    code, out = _run([PY, SCRIPTS + "/nas_dedupe_report.py", "--md", DEDUPE_MD, "--json", DEDUPE_JSON,
                      "--max-seconds", "120", "--read-budget-mb", "800"], 200)
    tail = out.splitlines()[-1] if out.strip() else ""
    cand = ""
    try:
        if os.path.exists(DEDUPE_MD):
            cand = " | 보고서=%s (%d bytes)" % (DEDUPE_MD, os.path.getsize(DEDUPE_MD))
    except OSError as _e:
        log_structured_error("ZR_HYGIENE_IO_ERR_L51", "zr_hygiene", exc=_e)
    return {"name": "r13_nas_dedupe", "field": "서버·NAS", "ok": code in (0,),
            "summary": "NAS 중복정리 보고: " + tail[:170] + cand, "detail": []}



def r16_daily_cleanup(apply=False):
    """261219-487 (keyring_2 2026-12-19): 일회성 잔재 자동 청소 영구화.
    /tmp/*.py 24시간 초과 · .bak* 는 24시간 지난 것만 파일당 최신 1개 남기고 삭제(444 코어·인우 제외).
    261221-544: 24시간 안에 만든 백업은 지우지 않는다(수리 중 원본 복원 불가 방지).
    """
    import glob as _glob
    now = time.time()
    day = 86400
    # (1) /tmp/*.py 24시간 초과
    tmp = [f for f in _glob.glob("/tmp/*.py") if os.path.isfile(f) and now - os.path.getmtime(f) > day]
    # (2) .bak* 최신 1개만 남김 — 단 24시간 안에 만든 백업은 건드리지 않는다
    #     261221-544: 수리 도중 만든 .bak 이 몇 분 만에 지워져 원본 복원이 불가능했다.
    #     지우지 않고 24시간 지난 것만, 그것도 파일당 최신 1개를 남기고 정리한다.
    PROTECT_S = 24 * 3600

    def _baks(pat):
        fs = [f for f in _glob.glob(pat) if os.path.isfile(f)]
        groups = {}
        for f in fs:
            groups.setdefault(f.split(".bak")[0], []).append(f)
        old = []
        protected = 0
        for _b, g in groups.items():
            g.sort(key=lambda x: os.path.getmtime(x), reverse=True)
            for f in g[1:]:
                try:
                    age = now - os.path.getmtime(f)
                except OSError:
                    protected += 1
                    continue
                if age < PROTECT_S:
                    protected += 1   # 오늘 만든 백업은 보호
                    continue
                old.append(f)
        return len(fs), len(old), old, protected
    d_tot, d_old, d_list, d_prot = _baks(DASH + "/*.bak*")
    s_tot, s_old, s_list, s_prot = _baks(SCRIPTS + "/*.bak*")
    removed_tmp = removed_bak = 0
    if apply:
        for f in tmp:
            try:
                os.remove(f); removed_tmp += 1
            except OSError as _e:
                log_structured_error("ZR_HYGIENE_IO_ERR_L100", "zr_hygiene", exc=_e)
        for f in (d_list + s_list):
            try:
                os.remove(f); removed_bak += 1
            except OSError as _e:
                log_structured_error("ZR_HYGIENE_IO_ERR_L105", "zr_hygiene", exc=_e)
    summary = ("/tmp/*.py 24h↑ %s · dashboard .bak %d→%d · scripts .bak %d→%d%s"
               % (("%d 삭제" % removed_tmp) if apply else ("%d 대상" % len(tmp)),
                  d_tot, d_tot - (removed_bak if apply else len(d_list)),
                  s_tot, s_tot - (0 if apply else 0) if False else (s_tot - 0),
                  "" if apply else " (미리보기)"))
    summary = ("/tmp/*.py 24h↑ %d · dash .bak %d(정리대상 %d·보호 %d) · scripts .bak %d(정리대상 %d·보호 %d)%s"
               % (removed_tmp if apply else len(tmp), d_tot, d_old, d_prot,
                  s_tot, s_old, s_prot,
                  "" if apply else " (미리보기)"))
    return {"name": "r16_daily_cleanup", "field": "자원·정리", "ok": True, "summary": summary,
            "detail": []}



def r33_dead_script_candidates(apply=False):
    """261220-1168 조각3-B: 14일 미참조 스크립트 '후보'만 뽑는다(삭제·이동 금지).

    미참조 판정 = ① mtime 이 14일보다 오래됨 ② 다른 .py·systemd 유닛·crontab 어디에도
    이름이 안 나옴 ③ 코어 보호 목록에 없음. 실제 아카이브 이동은 별도 승인 몫이다.
    참조는 낱말 경계로 센다 — `from scripts.x import`, `"x.py"`, `x(`, `x"` 를 모두 잡고,
    유닛 이름의 하이픈 표기(hermes-news-intelligence)도 같이 본다.
    """
    name = "r33_dead_script_candidates"
    if not _heavy_due(name):
        return _heavy_skip(name, "문서·색인", "14일 미참조 후보 스캔")
    try:
        files, blobs, env = _dead_scan_refs()
    except Exception as e:
        return {"name": name, "field": "문서·색인", "ok": False,
                "summary": "스캔 실패: %s" % str(e)[:100], "detail": []}
    now = time.time()
    cands = []
    for p, st in files:
        if p.name in DEAD_PROTECT:
            continue
        age_days = (now - st.st_mtime) / 86400.0
        if age_days < DEAD_DAYS:
            continue
        stem = p.stem
        pat = re.compile(r"(?<![\w])" + re.escape(stem) + r"(?![\w])")
        hyp = re.compile(r"(?<![\w])" + re.escape(stem.replace("_", "-")) + r"(?![\w])")
        refs = 0
        for _other, text in blobs:
            if not text:
                continue
            refs += len(pat.findall(text)) + len(hyp.findall(text))
        # 자기 자신 본문에서 센 몫은 참조가 아니다(정의·docstring).
        refs -= len(pat.findall(p.read_text(encoding="utf-8", errors="ignore"))) if p.exists() else 0
        refs += len(pat.findall(env)) + len(hyp.findall(env))
        if refs > 0:
            continue
        cands.append({"script": p.name, "age_days": round(age_days, 1),
                      "size": st.st_size,
                      "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")})
    cands.sort(key=lambda x: (-x["age_days"], x["script"]))
    try:
        os.makedirs(os.path.dirname(DEAD_SCAN_STATE), exist_ok=True)
        tmp = DEAD_SCAN_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"ts": datetime.now().isoformat(timespec="seconds"),
                       "scanned": len(files), "days": DEAD_DAYS,
                       "count": len(cands), "candidates": cands}, fh,
                      ensure_ascii=False, indent=1)
        os.replace(tmp, DEAD_SCAN_STATE)
    except OSError as _e:
        log_structured_error("ZR_HYGIENE_IO_ERR_L171", "zr_hygiene", exc=_e)
    _heavy_mark(name)
    return {"name": name, "field": "문서·색인", "ok": True,
            "summary": "스크립트 %d개 중 %d일 미참조 후보 %d건 — 목록만(이동·삭제는 별도 승인)"
                       % (len(files), DEAD_DAYS, len(cands)),
            "detail": ["%s (%s일)" % (c["script"], c["age_days"]) for c in cands[:5]]}



def r77_skill_doc_size(apply=False):
    """261221-SKL1: 공용스킬 정본 5KB 상한 가드. >5000 WARN, >6000 BLOCK."""
    name = "r77_skill_doc_size"
    base = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    targets = [(base / "00_공용스킬_통합.md", 5000, 6000),
               (base / "스킬/00_공용스킬_묶음.md", 1000, 2000),
               (base / "스킬/team-coordination/SKILL.md", 1000, 2000),
               (base / "스킬/README.md", 1000, 2000)]
    detail, ok = [], True
    for f, warn, block in targets:
        try:
            n = f.stat().st_size
        except OSError:
            detail.append(f"MISSING {f.name}"); ok = False; continue
        if n > block:
            detail.append(f"BLOCK_SKILL_DOC_BLOAT {f.name} {n}B>{block}B 상세는 전문 파일로 분리하라")
            ok = False
        elif n > warn:
            detail.append(f"WARN_SKILL_DOC_SIZE {f.name} {n}B>{warn}B")
        else:
            detail.append(f"OK {f.name} {n}B")
    return {"name": name, "field": "문서·색인", "ok": ok,
            "summary": "; ".join(detail)[:200], "detail": detail}



def r43_skill_hash_diff(apply=False):
    # 261222-SIMPL-D4-E1: 겹침 스킬 47개 해시 매니페스트 diff 검사 (자동 동기화 없음)
    return _run_zero_script("zero_skill_hash_diff.py", "r43_skill_hash_diff", "문서·색인", apply)



def r46_bak_bloat_trim(apply=False):
    """0토큰: scripts/ 내 동일 파일 .bak_* 3개 초과분 무삭제 아카이브 (BAK_TRIM_V1=0 즉시 OFF)."""
    if os.getenv("BAK_TRIM_V1", "1") != "1":
        return {"name": "r46_bak_bloat_trim", "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re, shutil, time
    sdir = os.path.expanduser("~/.hermes/scripts")
    adir = os.path.expanduser("~/.hermes/archive/bak_" + time.strftime("%Y-%m"))
    groups = {}
    if os.path.isdir(sdir):
        for fn in os.listdir(sdir):
            m = re.match(r"^(.+?)\.bak[_.-].*$", fn)
            if m:
                fp = os.path.join(sdir, fn)
                if os.path.isfile(fp):
                    groups.setdefault(m.group(1), []).append(fp)
    excess = []
    for base, paths in groups.items():
        if len(paths) <= 3:
            continue
        paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        excess.extend(paths[3:])
    moved = 0
    if apply and excess:
        os.makedirs(adir, exist_ok=True)
        for fp in excess:
            dst = os.path.join(adir, os.path.basename(fp))
            if not os.path.exists(dst):
                shutil.move(fp, dst)
                moved += 1
    return {"name": "r46_bak_bloat_trim", "field": "정리", "ok": True,
            "summary": f".bak 초과 {len(excess)}건 (이동={moved}, apply={apply})",
            "detail": [os.path.basename(x) for x in excess[:8]]}



def r49_dashboard_bak_trim(apply=False):
    """0토큰: dashboard/ 내 동일 파일 .bak_* 3개 초과분 무삭제 아카이브 (DASH_BAK_TRIM=0 즉시 OFF)."""
    if os.getenv("DASH_BAK_TRIM", "1") != "1":
        return {"name": "r49_dashboard_bak_trim", "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re, shutil, time
    ddir = os.path.expanduser("~/.hermes/services/runtime/dashboard")
    adir = os.path.expanduser("~/.hermes/archive/dash_bak_" + time.strftime("%Y-%m"))
    groups = {}
    if os.path.isdir(ddir):
        for r, _, fs in os.walk(ddir):
            for fn in fs:
                m = re.match(r"^(.+?)\.bak[_.-].*$", fn)
                if m:
                    fp = os.path.join(r, fn)
                    key = os.path.join(r, m.group(1))
                    groups.setdefault(key, []).append(fp)
    excess = []
    for _, paths in groups.items():
        if len(paths) <= 3:
            continue
        paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        excess.extend(paths[3:])
    moved = 0
    if apply and excess:
        os.makedirs(adir, exist_ok=True)
        for fp in excess:
            dst = os.path.join(adir, os.path.basename(fp))
            if not os.path.exists(dst):
                shutil.move(fp, dst)
                moved += 1
    return {"name": "r49_dashboard_bak_trim", "field": "정리", "ok": True,
            "summary": f"대시보드 .bak 초과 {len(excess)}건 (이동={moved}, apply={apply})",
            "detail": [os.path.basename(x) for x in excess[:8]]}



def r50_tmp_script_hygiene(apply=False):
    """0토큰: /tmp 내 7일 지난 임시 .py/.json 스캔 및 무삭제 정리 (TMP_HYGIENE=0 즉시 OFF)."""
    if os.getenv("TMP_HYGIENE", "1") != "1":
        return {"name": "r50_tmp_script_hygiene", "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import shutil, time
    now = time.time()
    old = []
    for fn in os.listdir("/tmp"):
        if not (fn.endswith(".py") or fn.endswith(".json") or fn.startswith("hermes_")):
            continue
        fp = os.path.join("/tmp", fn)
        try:
            if os.path.isfile(fp) and now - os.path.getmtime(fp) > 7 * 86400:
                old.append(fp)
        except OSError:
            continue
    moved = 0
    if apply and old:
        adir = os.path.expanduser("~/.hermes/archive/tmp_old_" + time.strftime("%Y-%m"))
        os.makedirs(adir, exist_ok=True)
        for fp in old:
            try:
                dst = os.path.join(adir, os.path.basename(fp))
                if not os.path.exists(dst):
                    shutil.move(fp, dst)
                    moved += 1
            except OSError:
                continue
    return {"name": "r50_tmp_script_hygiene", "field": "정리", "ok": True,
            "summary": f"/tmp 7일+ 임시파일 {len(old)}건 (이동={moved}, apply={apply})",
            "detail": [os.path.basename(x) for x in old[:8]]}



def r82_script_sprawl_gate(apply=False):
    """다음세션 무혼선 가드: scripts/ 루트 .py 개수 상한 감시 (SCRIPT_CAP_GATE_V1=0 즉시 OFF, 0토큰).

    상한(cap)을 넘으면 새 .py 를 만들지 말고 5대 허브(zr_modules/queue_board/team_bus/safe_read/app_deep_qa)
    안에 함수로 넣으라는 신호를 낸다. ok 는 항상 True(warn 만) — 개수 초과로 zero_routines 전체를 NG 로 만들지 않는다.
    """
    name = "r82_script_sprawl_gate"
    if os.getenv("SCRIPT_CAP_GATE_V1", "1") == "0":
        return {"name": name, "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    try:
        cap = int(os.getenv("SCRIPTS_PY_CAP", "160"))
    except ValueError:
        cap = 160
    root = pathlib.Path(SCRIPTS)
    try:
        pys = [p for p in root.glob("*.py") if p.is_file()]
    except OSError as e:
        return {"name": name, "field": "정리", "ok": False, "summary": "스캔 실패: %s" % type(e).__name__, "detail": []}
    cnt = len(pys)
    over = cnt > cap
    newest = sorted(pys, key=lambda p: p.stat().st_mtime, reverse=True)[:5]
    detail = ["%s (%s)" % (p.name, datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M"))
              for p in newest]
    freeze_violated = False
    new_files = []
    if os.getenv("ARCH_5Y_34_V1", "1") != "0":
        freeze_p = pathlib.Path.home() / ".hermes/state/scripts_root_freeze.json"
        cur_names = sorted(p.name for p in pys)
        if freeze_p.exists():
            try:
                fz = json.loads(freeze_p.read_text(encoding="utf-8"))
                base_set = set(fz.get("files") or [])
                new_files = [n for n in cur_names if n not in base_set]
                if new_files:
                    freeze_violated = True
            except Exception:
                pass
        elif apply:
            try:
                freeze_p.parent.mkdir(parents=True, exist_ok=True)
                freeze_p.write_text(json.dumps({"frozen_at": datetime.now().isoformat(timespec="seconds"),
                                                "count": cnt, "files": cur_names},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass
    if freeze_violated:
        msg = "scripts/ 루트 동결 위반(신규 %d개: %s) — zr_modules·5대 허브로 흡수 필요" % (len(new_files), ", ".join(new_files[:5]))
    else:
        msg = ("scripts/ 루트 .py %d개 (상한 %d·동결유지) — 정상" % (cnt, cap)) if not over else ("scripts/ 루트 .py %d개 > 상한 %d — 새 .py 금지, 5대 허브(zr_modules·queue_board·team_bus·safe_read·app_deep_qa)에 함수로 추가" % (cnt, cap))
    return {"name": name, "field": "정리", "ok": not freeze_violated, "warn": over or freeze_violated,
            "freeze_violated": freeze_violated, "new_files": new_files, "summary": msg, "detail": detail}


_INGEST_SRC = "/mnt/nas_10tb/hermes/컴퓨터자료 올림"
_INGEST_OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/컴퓨터자료_중복리포트.json"
_SENS_RE = re.compile(r"급여|명세|원천징수|주민|계좌|통장|신분증|계약서|보험|병원|세금")


def _fast_sig(path, size):
    """크기 + 앞/중/뒤 64KB SHA-256 부분 해시(원본 전체 읽기 없음)."""
    import hashlib
    chunk = 65536
    h = hashlib.sha256()
    h.update(str(size).encode("ascii") + b":")
    with open(path, "rb") as fh:
        h.update(fh.read(chunk))
        if size > chunk:
            fh.seek(max(0, (size - chunk) // 2))
            h.update(fh.read(chunk))
            fh.seek(max(0, size - chunk))
            h.update(fh.read(chunk))
    return h.hexdigest()


def _zip_crc_list(path):
    """zip 중앙 디렉터리에서 CRC32 목록만 읽는다(압축 해제 0건)."""
    import hashlib
    import zipfile
    items = []
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            items.append((info.filename, info.file_size, info.CRC))
    items.sort()
    h = hashlib.sha256()
    for fn, sz, crc in items:
        h.update(f"{fn}|{sz}|{crc:08x}\n".encode("utf-8", errors="replace"))
    return len(items), h.hexdigest()


def r83_ingest_isolate_dedup(apply=False, src_dir=_INGEST_SRC, out_json=_INGEST_OUT):
    """261222-UP-0-ISOLATE-DEDUP: 개인문서 선격리(0700) + fast_sig·zip CRC32 중복 리포트(0원)."""
    name = "r83_ingest_isolate_dedup"
    if os.getenv("INGEST_DEDUP_V1", "1") == "0":
        return {"name": name, "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import shutil
    for _ in range(3):
        try:
            load1 = os.getloadavg()[0]
        except OSError:
            load1 = 0.0
        if load1 < 8.0:
            break
        time.sleep(2)
    else:
        return {"name": name, "field": "정리", "ok": True, "warn": True,
                "summary": f"load1={load1:.2f} >= 8.0 자동 일시정지", "detail": []}

    if not os.path.isdir(src_dir):
        return {"name": name, "field": "정리", "ok": False,
                "summary": f"원본 폴더 없음: {src_dir}", "detail": []}

    quarantine_dir = os.path.join(src_dir, "개인_격리")
    if apply:
        os.makedirs(quarantine_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(quarantine_dir, 0o700)
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L410", "zr_hygiene", exc=_e)

    now = time.time()
    moved = 0
    cand_quarantine = 0
    skipped_recent = 0
    scanned = 0
    zip_scanned = 0
    by_size = {}
    by_zip_crc = {}

    for root, dirs, files in os.walk(src_dir):
        if "개인_격리" in dirs:
            dirs.remove("개인_격리")
        if "인우" in dirs:
            dirs.remove("인우")
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            if now - st.st_mtime < 600:
                skipped_recent += 1
                continue
            if _SENS_RE.search(fn):
                cand_quarantine += 1
                if apply:
                    dst = os.path.join(quarantine_dir, fn)
                    if os.path.exists(dst):
                        stem, ext = os.path.splitext(fn)
                        dst = os.path.join(quarantine_dir, f"{stem}_{int(st.st_mtime)}{ext}")
                    shutil.move(fp, dst)
                    try:
                        os.chmod(dst, 0o600)
                    except OSError as _e:
                        log_structured_error("ZR_HYGIENE_IO_ERR_L446", "zr_hygiene", exc=_e)
                    moved += 1
                continue
            scanned += 1
            by_size.setdefault(st.st_size, []).append((fp, st.st_size))

    dup_groups = []
    for sz, items in sorted(by_size.items(), key=lambda kv: kv[0] * (len(kv[1]) - 1), reverse=True):
        if len(items) < 2:
            continue
        by_sig = {}
        for fp, size in items:
            try:
                sig = _fast_sig(fp, size)
            except OSError:
                continue
            by_sig.setdefault(sig, []).append(fp)
            if fp.lower().endswith(".zip"):
                try:
                    cnt, zsig = _zip_crc_list(fp)
                    zip_scanned += 1
                    by_zip_crc.setdefault(zsig, []).append({"path": fp, "entries": cnt, "size": size})
                except Exception as _e:
                    log_structured_error("ZR_HYGIENE_EXC_ERR_L469", "zr_hygiene", exc=_e)
        for sig, paths in by_sig.items():
            if len(paths) >= 2:
                dup_groups.append({
                    "kind": "fast_sig",
                    "size": sz,
                    "count": len(paths),
                    "waste_bytes": sz * (len(paths) - 1),
                    "fast_sig": sig,
                    "files": sorted(paths),
                })

    # 단일 크기 그룹이라도 .zip CRC32 목록이 동일한 파일 추가 확인
    seen_zip_paths = {g["fast_sig"]: set(g["files"]) for g in dup_groups}
    for root, dirs, files in os.walk(src_dir):
        if "개인_격리" in dirs:
            dirs.remove("개인_격리")
        if "인우" in dirs:
            dirs.remove("인우")
        for fn in files:
            if not fn.lower().endswith(".zip") or _SENS_RE.search(fn):
                continue
            fp = os.path.join(root, fn)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            if now - st.st_mtime < 600:
                continue
            if any(fp in s for s in seen_zip_paths.values()):
                continue
            if any(fp == x["path"] for lst in by_zip_crc.values() for x in lst):
                continue
            try:
                cnt, zsig = _zip_crc_list(fp)
                zip_scanned += 1
                by_zip_crc.setdefault(zsig, []).append({"path": fp, "entries": cnt, "size": st.st_size})
            except Exception as _e:
                log_structured_error("ZR_HYGIENE_EXC_ERR_L507", "zr_hygiene", exc=_e)

    zip_dup_groups = []
    for zsig, items in by_zip_crc.items():
        if len(items) >= 2:
            zip_dup_groups.append({
                "kind": "zip_crc32",
                "count": len(items),
                "zip_crc_sig": zsig,
                "entries": items[0]["entries"],
                "files": sorted(x["path"] for x in items),
            })

    reclaim_bytes = sum(g["waste_bytes"] for g in dup_groups)
    q_mode = None
    if os.path.isdir(quarantine_dir):
        try:
            q_mode = oct(os.stat(quarantine_dir).st_mode & 0o777)
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L526", "zr_hygiene", exc=_e)

    report = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "flag": "INGEST_DEDUP_V1",
        "apply": apply,
        "source_dir": src_dir,
        "quarantine": {
            "dir": quarantine_dir,
            "mode": q_mode,
            "candidates": cand_quarantine,
            "moved": moved,
            "delete": 0,
        },
        "skipped_recent_10m": skipped_recent,
        "scanned_files": scanned,
        "zip_crc_checked": zip_scanned,
        "zip_extracted": 0,
        "fast_sig_dup_groups": len(dup_groups),
        "zip_crc_dup_groups": len(zip_dup_groups),
        "reclaim_bytes": reclaim_bytes,
        "reclaim_mb": round(reclaim_bytes / 1048576.0, 2),
        "groups": dup_groups,
        "zip_crc_groups": zip_dup_groups,
    }
    if apply and out_json:
        os.makedirs(os.path.dirname(out_json), exist_ok=True)
        tmp = out_json + f".tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, out_json)

    summary = (f"moved={moved}(cand={cand_quarantine},delete=0,mode={q_mode}) · "
               f"scan={scanned} · fast_sig_dup={len(dup_groups)} · "
               f"zip_crc_dup={len(zip_dup_groups)} · reclaim={report['reclaim_mb']}MB")
    return {"name": name, "field": "정리", "ok": True, "summary": summary, "detail": []}


# ---------------------------------------------------------------------------
# 261222-ZERO-AUTO2: 무토큰(0원) 자동화 5종 (r83~r87, 기존 r40~r82와 비충돌)
# ---------------------------------------------------------------------------
_ZA2_METRICS_P = os.path.expanduser("~/.hermes/state/zero_auto2_metrics.json")
_ZA2_DEDUP_P = os.path.expanduser("~/.hermes/state/zero_auto2_alert_dedup.json")
_ZA2_SUMMARY_P = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/상태요약_1장.json"


def _za2_atomic_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def _za2_merge_summary(updates, summary_path=None, metrics_path=None):
    mp = metrics_path or _ZA2_METRICS_P
    sp = summary_path or _ZA2_SUMMARY_P
    try:
        cur_m = json.load(open(mp, encoding="utf-8")) if os.path.isfile(mp) else {}
        if not isinstance(cur_m, dict):
            cur_m = {}
    except Exception:
        cur_m = {}
    cur_m.update(updates)
    try:
        _za2_atomic_json(mp, cur_m)
    except OSError as _e:
        log_structured_error("ZR_HYGIENE_IO_ERR_L593", "zr_hygiene", exc=_e)
    if os.path.isfile(sp):
        try:
            cur_s = json.load(open(sp, encoding="utf-8"))
            if isinstance(cur_s, dict):
                cur_s.update(updates)
                _za2_atomic_json(sp, cur_s)
        except Exception as _e:
            log_structured_error("ZR_HYGIENE_EXC_ERR_L601", "zr_hygiene", exc=_e)


def _za2_send_bus(topic, msg, dedup_key=None, cooldown_sec=3600):
    now = time.time()
    if dedup_key:
        try:
            dd = json.load(open(_ZA2_DEDUP_P, encoding="utf-8")) if os.path.isfile(_ZA2_DEDUP_P) else {}
            if not isinstance(dd, dict):
                dd = {}
        except Exception:
            dd = {}
        prev = dd.get(dedup_key) or {}
        if prev.get("msg") == msg and (now - float(prev.get("ts") or 0)) < cooldown_sec:
            return False
        dd[dedup_key] = {"msg": msg, "ts": now}
        try:
            _za2_atomic_json(_ZA2_DEDUP_P, dd)
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L620", "zr_hygiene", exc=_e)
    try:
        subprocess.run(
            [PY, SCRIPTS + "/team_bus.py", "send", topic, msg, "--from", "zero_routines", "--kind", "wake"],
            capture_output=True, text=True, timeout=15,
        )
        return True
    except Exception:
        return False


def r83_mapping_folder_drift(apply=False, _qroot=None, _out_json=None, _summary_path=None):
    """0토큰: 번호매핑.md ↔ 실제 폴더(대기/진행중/보류/제안함/완료) 불일치 감지."""
    name, field = "r83_mapping_folder_drift", "큐·정합"
    if os.getenv("ZERO_AUTO2_OFF") == "1" or os.getenv("R83_OFF") == "1":
        return {"name": name, "field": field, "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re
    qroot = _qroot or QROOT
    map_p = os.path.join(qroot, "번호매핑.md")
    out_p = _out_json or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/매핑_불일치.json"
    if not os.path.isfile(map_p):
        return {"name": name, "field": field, "ok": False, "summary": "번호매핑.md 없음", "detail": []}

    actual_by_name = {}
    for folder in ("대기", "진행중", "보류", "제안함", "완료"):
        fdir = os.path.join(qroot, folder)
        if not os.path.isdir(fdir):
            continue
        for root, _dirs, files in os.walk(fdir):
            for fn in files:
                if fn.endswith(".md"):
                    rel = os.path.relpath(os.path.join(root, fn), qroot).replace(os.sep, "/")
                    actual_by_name.setdefault(fn, []).append(rel)

    drifts = []
    missing_cnt = 0
    total_rows = 0
    pat = re.compile(r"^\|\s*(#\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|")
    with open(map_p, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = pat.match(line.strip())
            if not m:
                continue
            total_rows += 1
            num, legacy, rel_path = m.group(1), m.group(2).strip(), m.group(3).strip()
            full = os.path.join(qroot, rel_path)
            if os.path.isfile(full):
                continue
            base = os.path.basename(rel_path)
            real_paths = actual_by_name.get(base, [])
            if real_paths:
                drifts.append({
                    "num": num,
                    "legacy": legacy,
                    "mapped": rel_path,
                    "actual": real_paths[0],
                    "candidates": real_paths,
                })
            else:
                missing_cnt += 1

    if apply:
        report = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "total_mapped": total_rows,
            "drift_count": len(drifts),
            "missing_count": missing_cnt,
            "drifts": drifts[:100],
        }
        try:
            _za2_atomic_json(out_p, report)
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L692", "zr_hygiene", exc=_e)
        _za2_merge_summary({"mapping_drift_count": len(drifts)}, summary_path=_summary_path)
        if drifts:
            sample = ", ".join(f"{d['num']}({d['mapped'].split('/')[0]}→{d['actual'].split('/')[0]})" for d in drifts[:3])
            _za2_send_bus("#총괄", f"[매핑불일치] 번호매핑↔실제폴더 {len(drifts)}건 불일치 (예: {sample})",
                          dedup_key="r83_drift", cooldown_sec=3600)

    return {
        "name": name,
        "field": field,
        "ok": True,
        "summary": f"매핑 {total_rows}행 · 폴더불일치 {len(drifts)}건 · 미존재 {missing_cnt}건 (apply={apply})",
        "detail": [f"{d['num']}: {d['mapped']} -> {d['actual']}" for d in drifts[:8]],
    }


def r84_token_spike_guard(apply=False, _usage_path=None, _summary_path=None, _state_path=None):
    """0토큰: llm-usage.jsonl 최근 1h·24h 및 EMPTY_AGENT 감시 → 상태요약 노출 + #코어 경고. (EMPTY_AGENT_GUARD)"""
    name, field = "r84_token_spike_guard", "토큰·비용"
    if os.getenv("ZERO_AUTO2_OFF") == "1" or os.getenv("R84_OFF") == "1":
        return {"name": name, "field": field, "ok": True, "summary": "OFF(ENV)", "detail": []}
    upath = _usage_path or os.path.expanduser("~/.hermes/logs/llm-usage.jsonl")
    spath = _state_path or os.path.expanduser("~/.hermes/state/r84_token_guard.json")
    now = time.time()
    c1h, c24h = now - 3600, now - 86400
    tok_1h = 0
    tok_24h = 0
    empty_24h = 0
    by_caller = {}

    if os.path.isfile(upath):
        with open(upath, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                ts_raw = str(rec.get("ts") or "")
                try:
                    dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                    ts_epoch = dt.timestamp()
                except Exception:
                    continue
                if ts_epoch < c24h:
                    continue
                tot = int(rec.get("in") or 0) + int(rec.get("out") or 0)
                caller = str(rec.get("agent") or "").strip()
                is_empty = (not caller) or (caller.upper() == "EMPTY_AGENT")
                caller_label = "EMPTY_AGENT" if is_empty else caller.split()[0]
                if len(caller_label) > 28:
                    caller_label = caller_label[:28]
                tok_24h += tot
                by_caller[caller_label] = by_caller.get(caller_label, 0) + tot
                if is_empty:
                    empty_24h += 1
                if ts_epoch >= c1h:
                    tok_1h += tot

    top_caller = max(by_caller.items(), key=lambda x: x[1])[0] if by_caller else "-"
    prev_empty = 0
    try:
        if os.path.isfile(spath):
            prev_empty = int((json.load(open(spath, encoding="utf-8")) or {}).get("empty_agent_24h") or 0)
    except Exception:
        prev_empty = 0

    alerts = []
    if tok_1h > 15000:
        alerts.append(f"1h토큰급증={tok_1h}")
    if empty_24h > prev_empty:
        alerts.append(f"EMPTY_AGENT신규=+{empty_24h - prev_empty}(24h={empty_24h})")

    if apply:
        _za2_merge_summary({
            "tokens_1h": tok_1h,
            "tokens_24h": tok_24h,
            "empty_agent_24h": empty_24h,
            "top_caller": top_caller,
        }, summary_path=_summary_path)
        try:
            _za2_atomic_json(spath, {"ts": now, "empty_agent_24h": empty_24h, "tokens_1h": tok_1h})
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L777", "zr_hygiene", exc=_e)
        if alerts:
            _za2_send_bus("#코어", f"[토큰경고] {' · '.join(alerts)} · top={top_caller}",
                          dedup_key="r84_spike", cooldown_sec=1800)

    return {
        "name": name,
        "field": field,
        "ok": True,
        "summary": f"1h={tok_1h} · 24h={tok_24h} · empty24h={empty_24h} · top={top_caller} (apply={apply})",
        "detail": alerts,
    }


def r85_503_model_quarantine_sync(apply=False, _circuit_path=None, _lane_glob=None, _health_data=None):
    """0토큰: 18081/health와 /tmp/lane*.log의 503·ReadTimeout을 읽어 model_circuit.json에 30분 격리 반영."""
    name, field = "r85_503_model_quarantine_sync", "모델·격리"
    if os.getenv("ZERO_AUTO2_OFF") == "1" or os.getenv("R85_OFF") == "1":
        return {"name": name, "field": field, "ok": True, "summary": "OFF(ENV)", "detail": []}
    import glob as _glob, re, urllib.request
    cpath = _circuit_path or os.path.expanduser("~/.hermes/runtime/model_circuit.json")
    lglob = _lane_glob or "/tmp/lane*.log"
    now = time.time()
    cooldown_sec = 1800  # 30분 쿨다운

    hdata = _health_data
    if hdata is None:
        hdata = {}
        try:
            with urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=2) as r:
                hdata = json.loads(r.read().decode("utf-8", errors="replace"))
        except Exception:
            hdata = {}

    fail_counts = {}
    if isinstance(hdata, dict):
        for _prov, info in hdata.items():
            if not isinstance(info, dict):
                continue
            qm = info.get("quarantined_models") or {}
            if isinstance(qm, dict):
                for mname in qm:
                    fail_counts[mname] = max(fail_counts.get(mname, 0), 2)

    mod_pat = re.compile(r"([a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+)")
    for lp in sorted(_glob.glob(lglob)):
        try:
            if os.path.getsize(lp) == 0:
                continue
            with open(lp, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()[-120:]
        except OSError:
            continue
        for ln in lines:
            if ("503" in ln or "ReadTimeout" in ln) and ("model" in ln.lower() or "/" in ln):
                for m in mod_pat.findall(ln):
                    if m.startswith(("tmp/", "home/", "mnt/", "var/", "usr/")):
                        continue
                    fail_counts[m] = fail_counts.get(m, 0) + 1

    try:
        circuit = json.load(open(cpath, encoding="utf-8")) if os.path.isfile(cpath) else {}
        if not isinstance(circuit, dict):
            circuit = {}
    except Exception:
        circuit = {}

    tripped = []
    for mname, cnt in fail_counts.items():
        if cnt >= 2:
            cur = circuit.get(mname) if isinstance(circuit.get(mname), dict) else {}
            cur_until = float(cur.get("until") or 0)
            target_until = max(cur_until, now + cooldown_sec)
            if target_until > cur_until or cur.get("fails", 0) < cnt:
                tripped.append(f"{mname}({cnt}회)")
            if apply:
                circuit[mname] = {
                    "fails": max(int(cur.get("fails") or 0), cnt),
                    "until": target_until,
                    "reason": "r85_503_sync",
                }

    if apply and tripped:
        try:
            _za2_atomic_json(cpath, circuit)
        except OSError as _e:
            log_structured_error("ZR_HYGIENE_IO_ERR_L863", "zr_hygiene", exc=_e)

    return {
        "name": name,
        "field": field,
        "ok": True,
        "summary": f"감지모델 {len(fail_counts)}종 · 30분격리반영 {len(tripped)}건 (apply={apply})",
        "detail": tripped[:8],
    }


def r86_bak_bloat_gc(apply=False, _targets=None, _archive_base=None, _min_age_days=7, _keep=2):
    """0토큰: ~/.hermes/scripts/ 및 ~/.config/systemd/user/ .bak_* 최신 2개만 남기고 7일 지난 나머지 _archive/bak_old/로 이동."""
    name, field = "r86_bak_bloat_gc", "정리"
    if os.getenv("ZERO_AUTO2_OFF") == "1" or os.getenv("R86_OFF") == "1":
        return {"name": name, "field": field, "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re, shutil
    targets = _targets or [
        ("scripts", os.path.expanduser("~/.hermes/scripts")),
        ("systemd", os.path.expanduser("~/.config/systemd/user")),
    ]
    arch_base = _archive_base or os.path.expanduser("~/.hermes/_archive/bak_old")
    cutoff = time.time() - (_min_age_days * 86400)

    candidates = []
    for tag, tdir in targets:
        if not os.path.isdir(tdir):
            continue
        groups = {}
        for fn in os.listdir(tdir):
            m = re.match(r"^(.+?)\.bak[_.-].*$", fn)
            if not m:
                continue
            fp = os.path.join(tdir, fn)
            if os.path.isfile(fp):
                groups.setdefault(m.group(1), []).append(fp)
        for _base, paths in groups.items():
            if len(paths) <= _keep:
                continue
            paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
            for old_fp in paths[_keep:]:
                try:
                    if os.path.getmtime(old_fp) <= cutoff:
                        candidates.append((tag, old_fp))
                except OSError as _e:
                    log_structured_error("ZR_HYGIENE_IO_ERR_L908", "zr_hygiene", exc=_e)

    moved = 0
    if apply and candidates:
        for tag, fp in candidates:
            dst_dir = os.path.join(arch_base, tag)
            os.makedirs(dst_dir, exist_ok=True)
            dst = os.path.join(dst_dir, os.path.basename(fp))
            if os.path.exists(dst):
                dst = f"{dst}.{int(time.time())}"
            try:
                shutil.move(fp, dst)
                moved += 1
            except OSError as _e:
                log_structured_error("ZR_HYGIENE_IO_ERR_L922", "zr_hygiene", exc=_e)

    return {
        "name": name,
        "field": field,
        "ok": True,
        "summary": f"7일경과·2개초과 백업 {len(candidates)}건 (아카이브이동={moved}, 삭제=0, apply={apply})",
        "detail": [f"{tag}/{os.path.basename(p)}" for tag, p in candidates[:8]],
    }


def _r87_move_safe(src, dst_dir):
    import shutil as _sh
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, os.path.basename(src))
    if os.path.exists(dst):
        base, ext = os.path.splitext(os.path.basename(src))
        dst = os.path.join(dst_dir, f"{base}_dup_{int(os.stat(src).st_mtime)}{ext}")
    _sh.move(src, dst)
    return dst


def r87_hq_inbox_stale_watch(apply=False, _inbox_dir=None, _summary_path=None, _now_ts=None):
    """0토큰: 공유/총괄_함/ 24h 방치·0바이트·6h 미회신 ASK_ 점검 + 24h 경과 처리완료 문서 자동 아카이브."""
    name, field = "r87_hq_inbox_stale_watch", "문서·색인"
    if os.getenv("ZERO_AUTO2_OFF") == "1" or os.getenv("R87_OFF") == "1":
        return {"name": name, "field": field, "ok": True, "summary": "OFF(ENV)", "detail": []}
    inbox = _inbox_dir or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/총괄_함"
    if not os.path.isdir(inbox):
        return {"name": name, "field": field, "ok": False, "summary": "총괄_함 없음", "detail": []}

    now = _now_ts if _now_ts is not None else time.time()
    zero_bytes = []
    stale_24h = []
    unanswered_ask = []
    reply_names = set()
    to_done = []
    to_archive = []
    skip_root = {"README.md", "INDEX.md"}
    hold_tokens = ("결재대기", "URGENT", "ASK_")

    for check_dir in (inbox, os.path.join(inbox, "반영완료"), os.path.join(inbox, "처리완료")):
        if os.path.isdir(check_dir):
            for fn in os.listdir(check_dir):
                if fn.startswith("REPLY_"):
                    reply_names.add(fn)

    for fn in sorted(os.listdir(inbox)):
        if fn.startswith(".") or fn in skip_root:
            continue
        fp = os.path.join(inbox, fn)
        if not os.path.isfile(fp):
            continue
        try:
            st = os.stat(fp)
        except OSError:
            continue
        age_s = now - st.st_mtime
        if st.st_size == 0:
            zero_bytes.append(fn)
        if not fn.startswith("REPLY_") and age_s >= 86400:
            stale_24h.append(fn)
        if fn.startswith("ASK_") and age_s >= 21600:
            tail = fn[4:]
            has_reply = any(tail in rn or rn == f"REPLY_{tail}" or rn == f"REPLY_{fn}" for rn in reply_names)
            if not has_reply:
                unanswered_ask.append(fn)
        if age_s >= 86400 and not any(tok in fn for tok in hold_tokens) and (
            fn.startswith("REPLY_") or ".bak" in fn
        ):
            to_done.append(fp)

    done_dir = os.path.join(inbox, "처리완료")
    if os.path.isdir(done_dir):
        for fn in sorted(os.listdir(done_dir)):
            if fn.startswith(".") or fn.startswith("_"):
                continue
            fp = os.path.join(done_dir, fn)
            if not os.path.isfile(fp):
                continue
            try:
                st = os.stat(fp)
            except OSError:
                continue
            if (now - st.st_mtime) >= 86400:
                ym = time.strftime("%Y-%m", time.localtime(st.st_mtime))
                to_archive.append((fp, os.path.join(done_dir, "아카이브", ym)))

    moved_done, archived = 0, 0
    if apply and os.getenv("R87_AUTO_ARCHIVE", "1") != "0":
        for fp in to_done:
            _r87_move_safe(fp, done_dir)
            moved_done += 1
        for fp, arc_dir in to_archive:
            _r87_move_safe(fp, arc_dir)
            archived += 1
        if moved_done or archived:
            rem_files = sorted(
                [fn for fn in os.listdir(inbox) if fn not in skip_root and not fn.startswith(".") and os.path.isfile(os.path.join(inbox, fn))],
                key=lambda fn: os.stat(os.path.join(inbox, fn)).st_mtime,
                reverse=True,
            )
            done_cnt = sum(1 for fn in os.listdir(done_dir) if os.path.isfile(os.path.join(done_dir, fn))) if os.path.isdir(done_dir) else 0
            idx_lines = [
                f"# 총괄_함 1줄 색인 (갱신: {time.strftime('%Y-%m-%d %H:%M', time.localtime(now))})",
                f"- 루트 잔여: {len(rem_files)}건 (README.md, INDEX.md 제외) | 처리완료: {done_cnt}건",
                "",
            ]
            for fn in rem_files:
                st = os.stat(os.path.join(inbox, fn))
                mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
                idx_lines.append(f"- `{fn}` | {mt} | {st.st_size}B | 미처리·최신")
            with open(os.path.join(inbox, "INDEX.md"), "w", encoding="utf-8") as fh:
                fh.write("\n".join(idx_lines) + "\n")

    total_issues = len(zero_bytes) + len(stale_24h) + len(unanswered_ask)
    if apply:
        _za2_merge_summary({"hq_inbox_stale_count": total_issues}, summary_path=_summary_path)
        if total_issues > 0:
            msg = (f"[총괄함점검] 24h방치 {len(stale_24h)}건 · 0바이트 {len(zero_bytes)}건 · "
                   f"6h미회신ASK {len(unanswered_ask)}건 · 자동아카이브 {archived}건")
            _za2_send_bus("#총괄", msg, dedup_key="r87_inbox", cooldown_sec=3600)

    arc_disp = archived if apply else len(to_archive)
    done_disp = moved_done if apply else len(to_done)
    return {
        "name": name,
        "field": field,
        "ok": True,
        "summary": f"24h방치={len(stale_24h)} · 0B={len(zero_bytes)} · 미회신ASK={len(unanswered_ask)} · 완료이동={done_disp} · 24h아카이브={arc_disp} (apply={apply})",
        "detail": (zero_bytes + unanswered_ask + stale_24h)[:8],
    }




# ---------------------------------------------------------------------------
# 261223-CORE-032 1단계: 스크립트 호출그래프 정적 역추적(읽기 전용, 무삭제)
# ---------------------------------------------------------------------------
SCRIPT_CALL_GRAPH_JSON = "/home/fred9303/.hermes/state/script_call_graph_20261223.json"


def r88_script_call_graph(apply=False):
    """261223-CORE-032 1단계: scripts/*.py 호출그래프(import/systemd/cron/sh) 역추적.

    참조 0 후보를 목록만 뽑는다. 이동·삭제는 하지 않는다(_legacy_archive 격리는
    7일 관찰 뒤 별도 승인 — 자문서 REPLY 3. CORE-032 2단계).
    CORE32_V1=0 이면 즉시 OFF. 결과: state/script_call_graph_20261223.json
    """
    name = "r88_script_call_graph"
    if os.getenv("CORE32_V1", "1") == "0":
        return {"name": name, "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re as _re
    import subprocess
    from collections import Counter
    root = pathlib.Path(SCRIPTS)
    out = pathlib.Path(SCRIPT_CALL_GRAPH_JSON)
    tok = _re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

    def _rd(p):
        try:
            return p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return ""

    try:
        pys = sorted([p for p in root.glob("*.py") if p.is_file()])
        shs = sorted(root.glob("*.sh"))
        zrs = sorted((root / "zr_modules").glob("*.py"))
        sysd = sorted((pathlib.Path.home() / ".config/systemd/user").glob("*"))
        hooks = sorted((pathlib.Path.home() / "hooks").rglob("*"))
    except OSError as e:
        return {"name": name, "field": "정리", "ok": False,
                "summary": "스캔 실패: %s" % type(e).__name__, "detail": []}
    cron = ""
    try:
        cron = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=10).stdout
    except Exception as _e:
        log_structured_error("ZR_HYGIENE_EXC_ERR_L1100", "zr_hygiene", exc=_e)

    corpus = []
    for p in zrs + sysd + hooks + shs + pys:
        if p.is_file():
            corpus.append(_rd(p))
    corpus.append(cron)

    names = set(p.stem for p in pys)
    refs = Counter()
    for text in corpus:
        if not text:
            continue
        for t in tok.findall(text):
            if t in names:
                refs[t] += 1

    now = time.time()
    rows = []
    for p in pys:
        own = _rd(p)
        self_hits = sum(1 for t in tok.findall(own) if t == p.stem)
        st = p.stat()
        rows.append({"script": p.name,
                     "refs_total": refs.get(p.stem, 0),
                     "refs_external_est": refs.get(p.stem, 0) - self_hits,
                     "age_days": round((now - st.st_mtime) / 86400.0, 1),
                     "size": st.st_size})
    zero = [r for r in rows if r["refs_external_est"] <= 0]
    zero7 = [r for r in zero if r["age_days"] >= 7]
    data = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "scanned": len(rows),
            "zero_ref": len(zero), "zero_ref_old7": len(zero7),
            "zero_ref_old7_list": sorted([(r["script"], r["age_days"]) for r in zero7],
                                         key=lambda x: -x[1])[:80],
            "rows": rows}
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(out) + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, out)
    except OSError as _e:
        log_structured_error("ZR_HYGIENE_IO_ERR_L1142", "zr_hygiene", exc=_e)
    return {"name": name, "field": "정리", "ok": True,
            "summary": "스크립트 %d개 역추적 — 참조0 후보 %d건(7일+ %d건) 목록만(이동·삭제 금지)"
                       % (len(rows), len(zero), len(zero7)),
            "detail": ["%s (%s일)" % (n, a) for n, a in sorted(
                [(r["script"], r["age_days"]) for r in zero7], key=lambda x: -x[1])[:5]]}


# ---------------------------------------------------------------------------
# 261223-CORE-031: zr_modules except:pass 구조화 점검 + 보류 자동 치유 루프
# ---------------------------------------------------------------------------
CORE31_HEAL_STATE = "/home/fred9303/.hermes/state/core31_hold_heal.json"
_HOLD_PROTECT_KEYWORDS = ("승인", "401", "로그인", "시험", "반납", "지시", "재개시각")


def _r89_requeue_frontmatter(txt):
    import re as _re
    for k, v in [("status", '"대기"'), ("ready", "true"), ("blocked_reason", '""'), ("hold_reason", '""')]:
        if _re.search(r"^%s:" % k, txt[:2500], _re.M):
            txt = _re.sub(r"^%s:\s*.*$" % k, "%s: %s" % (k, v), txt, count=1, flags=_re.M)
    return txt


def r89_hold_auto_heal(apply=False, _qroot=None, _state_path=None, _now_ts=None, _ttl_hours=72):
    """261223-CORE-031: 보류 큐 원인별(중복/선행완료/72h만료) 무삭제 자동 치유 + except:pass 감사.

    CORE31_V1=0 이면 즉시 OFF(롤백). delete=0 (이동만, 삭제 금지).
    """
    name = "r89_hold_auto_heal"
    if os.getenv("CORE31_V1", "1") == "0":
        return {"name": name, "field": "정리", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re as _re
    import shutil as _shutil
    import tempfile as _tf

    qroot = pathlib.Path(_qroot or QROOT)
    hold_dir = qroot / "보류"
    wait_dir = qroot / "대기"
    done_dir = qroot / "완료"
    state_p = pathlib.Path(_state_path or CORE31_HEAL_STATE)
    now = float(_now_ts if _now_ts is not None else time.time())
    cutoff_s = float(_ttl_hours) * 3600.0

    done_ids = set()
    if done_dir.is_dir():
        for dp in done_dir.rglob("*.md"):
            if ".bak" in dp.name:
                continue
            m = _re.search(r"(\d{6}-[A-Za-z0-9-]+)", dp.stem)
            if m:
                done_ids.add(m.group(1).lower())

    counts = {"total": 0, "requeued": 0, "archived_dup": 0, "archived_expired": 0, "kept": 0}
    seen_titles = set()
    if hold_dir.is_dir():
        for f in sorted(hold_dir.rglob("*.md")):
            if "archive" in f.parts or ".bak" in f.name or f.name.startswith("."):
                continue
            counts["total"] += 1
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
                st = f.stat()
            except OSError as _e:
                log_structured_error("HOLD_READ_ERR", "zr_hygiene", f.name, exc=_e)
                counts["kept"] += 1
                continue

            title_line = ""
            for ln in txt.splitlines()[:40]:
                if ln.startswith("title:"):
                    title_line = ln.split(":", 1)[1].strip().strip('"\' ')
                    break

            # 1) 중복 제목 -> 보류/archive/dup/
            if title_line and title_line in seen_titles:
                counts["archived_dup"] += 1
                if apply:
                    dst = hold_dir / "archive" / "dup"
                    dst.mkdir(parents=True, exist_ok=True)
                    _shutil.move(str(f), str(dst / f.name))
                continue
            if title_line:
                seen_titles.add(title_line)

            # 2) 선행완료 -> 대기/ 재투입
            if "depends_on:" in txt[:3000]:
                raw_deps = txt[:3000].split("depends_on:", 1)[1].splitlines()[0].strip(" []")
                deps = [d.strip().strip('"\' ').lower() for d in raw_deps.split(",") if d.strip()]
                if deps and all(d in done_ids for d in deps):
                    counts["requeued"] += 1
                    if apply:
                        wait_dir.mkdir(parents=True, exist_ok=True)
                        new_txt = _r89_requeue_frontmatter(txt)
                        (wait_dir / f.name).write_text(new_txt, encoding="utf-8")
                        f.unlink()
                    continue

            # 3) 72h 만료(보호 키워드 제외) -> 보류/archive/expired/
            if (now - st.st_mtime) > cutoff_s and not any(k in txt[:3000] for k in _HOLD_PROTECT_KEYWORDS):
                counts["archived_expired"] += 1
                if apply:
                    dst = hold_dir / "archive" / "expired"
                    dst.mkdir(parents=True, exist_ok=True)
                    _shutil.move(str(f), str(dst / f.name))
                continue

            # 4) 보류/ 내 ready: true 불일치 방지 가드 (261223-CORE-053)
            if apply and re.search(r'(?m)^ready:\s*"?true"?\s*$', txt[:2500]):
                fixed_txt = re.sub(r'(?m)^ready:.*$', 'ready: "false"', txt, count=1)
                f.write_text(fixed_txt, encoding="utf-8")

            counts["kept"] += 1

    except_audit = scan_silent_excepts()
    ro_rem = sum(v["count"] for v in except_audit["by_file"].values() if v["read_only"])
    rw_rem = sum(v["count"] for v in except_audit["by_file"].values() if not v["read_only"])

    payload = {
        "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "apply": bool(apply),
        "hold_counts": counts,
        "except_pass_audit": {
            "writable_remaining": rw_rem,
            "read_only_0444_remaining": ro_rem,
            "total_remaining": except_audit["total"],
            "by_file": except_audit["by_file"],
        },
    }
    try:
        state_p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_p = _tf.mkstemp(prefix=".core31_", suffix=".tmp", dir=str(state_p.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_p, str(state_p))
    except OSError as _e:
        log_structured_error("CORE31_STATE_WRITE_ERR", "zr_hygiene", exc=_e)

    mode_s = "적용" if apply else "미리보기"
    return {
        "name": name,
        "field": "정리",
        "ok": True,
        "summary": "보류 %d건(%s): 재투입 %d · 중복아카이브 %d · 만료아카이브 %d · 유지 %d | except:pass 쓰기가능=%d(0444보호=%d)"
                   % (counts["total"], mode_s, counts["requeued"], counts["archived_dup"],
                      counts["archived_expired"], counts["kept"], rw_rem, ro_rem),
        "detail": [],
    }


# ==============================================================================
# 261223-CORE-041 (35탄): 59개 스킬 · 26개 타이머 영향도 스캔 + 3각 드리프트/중복 티켓 게이트
# ==============================================================================
import ast as _ssot_ast
import fnmatch as _ssot_fnmatch
import hashlib as _ssot_hashlib

try:
    from zr_modules import zr_core as _ssot_core
except ImportError:
    import zr_core as _ssot_core  # type: ignore

_SSOT_SCRIPT_REF_RE = re.compile(
    r"(?:^|[\s'\"`=:(])((?:[A-Za-z0-9_.\-/]*?)scripts/[A-Za-z0-9_.\-/]+\.(?:py|sh))(?=$|[\s'\"`):,;])"
)
_SSOT_EXEC_START_RE = re.compile(r"^\s*ExecStart\s*=\s*(.+?)\s*$", re.MULTILINE)
_SSOT_DUP_RULE_PATTERNS = (
    re.compile(r"\bPOST\s+/exec\b", re.IGNORECASE),
    re.compile(r"\bdelete_allowed\s*[:=]\s*true\b", re.IGNORECASE),
    re.compile(r"\binvestment_mode\s*[:=]\s*(?!READ_ONLY)[A-Z_]+", re.IGNORECASE),
)
_SSOT_DEFAULT_PROTECTED_GLOBS = (
    ".env",
    ".env.*",
    "*.key",
    "*.pem",
    "*token*",
    "*secret*",
    "*credential*",
)
_SSOT_SKIP_DIR_PARTS = {".archive", "_archive", "archive", ".curator_backups", ".locks", "__pycache__", ".git"}


def _ssot_is_protected_path(path: Path, protected_globs=_SSOT_DEFAULT_PROTECTED_GLOBS) -> bool:
    name_lower = path.name.lower()
    for pattern in protected_globs:
        if _ssot_fnmatch.fnmatch(name_lower, pattern.lower()):
            return True
    return False


def _ssot_normalize_script_ref(raw: str) -> str:
    idx = raw.find("scripts/")
    if idx >= 0:
        return raw[idx:].replace("\\", "/")
    return raw.replace("\\", "/")


def scan_markdown_refs(
    skills_dir: Path,
    hermes_root: Path,
    protected_globs=_SSOT_DEFAULT_PROTECTED_GLOBS,
) -> tuple[list[dict], list[dict], int]:
    """skills/ 하위 활성 마크다운에서 scripts/ 참조와 CORE.md 충돌 패턴을 스캔."""
    refs: list[dict] = []
    conflicts: list[dict] = []
    scanned_files = 0
    if not skills_dir.exists():
        return refs, conflicts, scanned_files

    for md_path in sorted(skills_dir.rglob("*.md")):
        if any(part in _SSOT_SKIP_DIR_PARTS for part in md_path.parts):
            continue
        if _ssot_is_protected_path(md_path, protected_globs):
            continue
        scanned_files += 1
        try:
            text = md_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            conflicts.append({"kind": "unreadable_skill_md", "file": str(md_path), "detail": str(exc)})
            continue

        rel_md = str(md_path.relative_to(hermes_root)) if md_path.is_relative_to(hermes_root) else str(md_path)
        for line_no, line in enumerate(text.splitlines(), start=1):
            for match in _SSOT_SCRIPT_REF_RE.finditer(line):
                norm = _ssot_normalize_script_ref(match.group(1))
                exists = (hermes_root / norm).exists()
                refs.append({
                    "source_type": "skill_md",
                    "source_file": rel_md,
                    "line": line_no,
                    "ref": norm,
                    "target_exists": exists,
                })
            for pat in _SSOT_DUP_RULE_PATTERNS:
                if pat.search(line) and "금지" not in line and "forbidden" not in line.lower() and "never" not in line.lower():
                    conflicts.append({
                        "kind": "possible_core_rule_conflict",
                        "source_file": rel_md,
                        "line": line_no,
                        "pattern": pat.pattern,
                    })
    return refs, conflicts, scanned_files


def scan_systemd_refs(
    unit_dirs: list[Path],
    hermes_root: Path,
    protected_globs=_SSOT_DEFAULT_PROTECTED_GLOBS,
) -> tuple[list[dict], int]:
    """systemd .service/.timer 유닛의 ExecStart에서 scripts/ 참조를 스캔."""
    refs: list[dict] = []
    unit_count = 0
    seen_units: set[Path] = set()
    for unit_dir in unit_dirs:
        if not unit_dir.exists():
            continue
        for unit_path in sorted(unit_dir.iterdir()):
            if unit_path in seen_units or not unit_path.is_file():
                continue
            if unit_path.suffix not in (".service", ".timer"):
                continue
            if _ssot_is_protected_path(unit_path, protected_globs):
                continue
            seen_units.add(unit_path)
            unit_count += 1
            try:
                text = unit_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for exec_match in _SSOT_EXEC_START_RE.finditer(text):
                cmd_line = exec_match.group(1)
                for ref_match in _SSOT_SCRIPT_REF_RE.finditer(cmd_line):
                    norm = _ssot_normalize_script_ref(ref_match.group(1))
                    exists = (hermes_root / norm).exists()
                    refs.append({
                        "source_type": "systemd_unit",
                        "source_file": str(unit_path),
                        "line": 0,
                        "ref": norm,
                        "target_exists": exists,
                    })
    return refs, unit_count


def scan_python_ast_imports(
    py_root: Path,
    hermes_root: Path,
    protected_globs=_SSOT_DEFAULT_PROTECTED_GLOBS,
) -> list[dict]:
    """zr_modules/*.py AST에서 scripts/ 문자열 경로 및 import 참조를 스캔."""
    findings: list[dict] = []
    if not py_root.exists():
        return findings

    for py_path in sorted(py_root.rglob("*.py")):
        if any(part in _SSOT_SKIP_DIR_PARTS for part in py_path.parts):
            continue
        if _ssot_is_protected_path(py_path, protected_globs):
            continue
        try:
            source = py_path.read_text(encoding="utf-8", errors="replace")
            tree = _ssot_ast.parse(source, filename=str(py_path))
        except (OSError, SyntaxError):
            continue

        rel_py = str(py_path.relative_to(hermes_root)) if py_path.is_relative_to(hermes_root) else str(py_path)
        for node in _ssot_ast.walk(tree):
            if isinstance(node, _ssot_ast.ImportFrom) and node.module and "scripts" in node.module:
                findings.append({
                    "source_type": "python_ast_import",
                    "source_file": rel_py,
                    "line": getattr(node, "lineno", 0),
                    "ref": node.module,
                    "target_exists": True,
                })
            elif isinstance(node, _ssot_ast.Constant) and isinstance(node.value, str):
                if "scripts/" in node.value:
                    for m in _SSOT_SCRIPT_REF_RE.finditer(node.value):
                        norm = _ssot_normalize_script_ref(m.group(1))
                        findings.append({
                            "source_type": "python_ast_literal",
                            "source_file": rel_py,
                            "line": getattr(node, "lineno", 0),
                            "ref": norm,
                            "target_exists": (hermes_root / norm).exists(),
                        })
    return findings


def run_impact_scan(
    hermes_root: Path | None = None,
    write_report: bool = True,
) -> dict:
    """스킬·systemd·zr_modules 3각 읽기 전용 전수 영향도 스캔."""
    root = _ssot_core.get_hermes_root(hermes_root)
    contract_path = root / "state" / "paths_contract.json"
    if contract_path.exists():
        contract = _ssot_core.load_contract(root, verify_hash=False)
        protected = tuple(contract.get("protected_globs", _SSOT_DEFAULT_PROTECTED_GLOBS))
        roots = contract["roots"]
        skills_dir = root / str(roots.get("skills_dir", "skills"))
        modules_dir = root / str(roots.get("modules_dir", "scripts/zr_modules"))
        unit_dirs = [Path(str(roots.get("systemd_unit_dir", "/home/fred9303/.config/systemd/user")))]
        sys_unit_dir = roots.get("systemd_system_unit_dir")
        if sys_unit_dir:
            unit_dirs.append(Path(str(sys_unit_dir)))
    else:
        protected = _SSOT_DEFAULT_PROTECTED_GLOBS
        skills_dir = root / "skills"
        modules_dir = root / "scripts/zr_modules"
        unit_dirs = [Path.home() / ".config/systemd/user", Path("/etc/systemd/system")]

    skill_refs, rule_conflicts, scanned_skill_files = scan_markdown_refs(skills_dir, root, protected)
    systemd_refs, scanned_unit_files = scan_systemd_refs(unit_dirs, root, protected)
    ast_refs = scan_python_ast_imports(modules_dir, root, protected)

    all_refs = skill_refs + systemd_refs + ast_refs
    broken_refs = [r for r in all_refs if not r["target_exists"]]
    referenced_scripts = {r["ref"] for r in all_refs if r["ref"].startswith("scripts/")}

    report = {
        "generated_at": _ssot_core._ssot_now_kst_iso(),
        "hermes_root": str(root),
        "summary": {
            "scanned_skill_md_files": scanned_skill_files,
            "scanned_systemd_unit_files": scanned_unit_files,
            "skill_ref_count": len(skill_refs),
            "systemd_ref_count": len(systemd_refs),
            "ast_ref_count": len(ast_refs),
            "unique_referenced_scripts": len(referenced_scripts),
            "broken_ref_count": len(broken_refs),
            "rule_conflict_count": len(rule_conflicts),
        },
        "referenced_scripts": sorted(referenced_scripts),
        "broken_refs": broken_refs,
        "rule_conflicts": rule_conflicts,
    }

    if write_report and _ssot_core.ssot_is_enabled():
        report_path = root / "state" / "impact_scan_35_report.json"
        lock_path = root / "state" / ".ssot_contract.lock"
        with _ssot_core.safe_file_lock(lock_path):
            _ssot_core.ssot_atomic_write_json(report_path, report)
        report["report_path"] = str(report_path)
    return report


def compute_target_fingerprint(target_paths: list[str] | tuple[str, ...]) -> str:
    """대상 경로 정규화 SHA-256 지문(16자) 생성."""
    cleaned = sorted({str(p).strip().replace("\\", "/").lstrip("./") for p in target_paths if str(p).strip()})
    joined = "|".join(cleaned).encode("utf-8")
    return _ssot_hashlib.sha256(joined).hexdigest()[:16]


def check_ticket_collision(
    new_ticket_id: str,
    target_paths: list[str] | tuple[str, ...],
    active_tickets: list[dict] | tuple[dict, ...],
) -> dict:
    """동일 파일/모듈을 건드리는 활성 티켓 중복 생성 차단 (CORE-027 vs CORE-038 류 방지)."""
    if not _ssot_core.ssot_is_enabled():
        return {"allow": True, "skipped": True, "reason": f"{_ssot_core.SSOT_KILL_SWITCH_ENV}=0"}

    normalized_new = {str(p).strip().replace("\\", "/").lstrip("./") for p in target_paths if str(p).strip()}
    if not normalized_new:
        return {"allow": False, "reason": "target_paths_required_for_intake_gate"}

    new_fp = compute_target_fingerprint(list(normalized_new))
    collisions: list[dict] = []
    for ticket in active_tickets:
        tid = str(ticket.get("id", "")).strip()
        status = str(ticket.get("status", "")).strip().lower()
        if not tid or tid == new_ticket_id:
            continue
        if status in ("done", "closed", "cancelled", "archived", "완료", "취소", "아카이브"):
            continue
        existing_targets = {
            str(p).strip().replace("\\", "/").lstrip("./")
            for p in (ticket.get("target_paths") or [])
            if str(p).strip()
        }
        overlap = sorted(normalized_new.intersection(existing_targets))
        if overlap:
            collisions.append({
                "conflicting_ticket": tid,
                "status": status,
                "overlap_targets": overlap,
            })

    if collisions:
        return {
            "allow": False,
            "ticket_id": new_ticket_id,
            "target_fingerprint": new_fp,
            "reason": "overlapping_active_ticket",
            "collisions": collisions,
        }
    return {
        "allow": True,
        "ticket_id": new_ticket_id,
        "target_fingerprint": new_fp,
        "collisions": [],
    }


def ssot_drift_gate(
    hermes_root: Path | None = None,
    active_tickets: list[dict] | None = None,
) -> dict:
    """0토큰 SSOT 무결성·3각 참조·중복 티켓 하드 게이트."""
    if not _ssot_core.ssot_is_enabled():
        return {"pass": True, "skipped": True, "reason": f"{_ssot_core.SSOT_KILL_SWITCH_ENV}=0"}

    root = _ssot_core.get_hermes_root(hermes_root)
    failures: list[str] = []
    try:
        _ssot_core.load_contract(root, verify_hash=True)
    except _ssot_core.SSOTContractError as exc:
        failures.append(str(exc))

    report = run_impact_scan(root, write_report=False)
    summary = report["summary"]
    if summary["broken_ref_count"] > 0:
        failures.append(f"broken_refs={summary['broken_ref_count']}")
    if summary["rule_conflict_count"] > 0:
        failures.append(f"rule_conflicts={summary['rule_conflict_count']}")

    ticket_collisions: list[dict] = []
    if active_tickets:
        seen: list[dict] = []
        for t in active_tickets:
            tid = str(t.get("id", "")).strip()
            status = str(t.get("status", "")).strip().lower()
            if status in ("done", "closed", "cancelled", "archived", "완료", "취소", "아카이브"):
                continue
            res = check_ticket_collision(tid, t.get("target_paths") or [], seen)
            if not res["allow"] and res.get("collisions"):
                ticket_collisions.append({"ticket": tid, "collisions": res["collisions"]})
            seen.append(t)
        if ticket_collisions:
            failures.append(f"ticket_collisions={len(ticket_collisions)}")

    return {
        "pass": len(failures) == 0,
        "checked_at": _ssot_core._ssot_now_kst_iso(),
        "failures": failures,
        "summary": summary,
        "ticket_collisions": ticket_collisions,
    }


done_exit_hard_gate = ssot_drift_gate

