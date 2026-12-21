#!/usr/bin/env python3
import pathlib, re, time, difflib, json, collections
from pathlib import Path

base = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")

# 1. Duplicate ticket scanner in 대기/
wait_files = sorted((base / "대기").rglob("*.md"))
titles = []
for f in wait_files:
    txt = f.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r'(?m)^title:\s*"?([^"\n]+)"?', txt)
    titles.append((f, m.group(1) if m else f.stem, txt))

dups = []
for i in range(len(titles)):
    for j in range(i + 1, len(titles)):
        ratio = difflib.SequenceMatcher(None, titles[i][1], titles[j][1]).ratio()
        if ratio >= 0.72:
            dups.append((titles[i][0].name[:18], titles[j][0].name[:18], round(ratio, 2)))

# 2. Fake/empty completion scanner in 완료/ (recent 30)
done_files = sorted((base / "완료").rglob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:30]
suspicious = []
for f in done_files:
    txt = f.read_text(encoding="utf-8", errors="ignore").strip()
    if len(txt.splitlines()) < 6 or ("완료" not in txt and "결과" not in txt and "확인" not in txt):
        suspicious.append(f.name)

# 3. Old .bak cleaner (>7 days) in dashboard & scripts
now = time.time()
cleaned = 0
for root in (pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard"), pathlib.Path("/home/fred9303/.hermes/scripts")):
    if not root.exists(): continue
    for bf in root.rglob("*.bak*"):
        try:
            if bf.is_file() and (now - bf.stat().st_mtime) > 7 * 86400:
                bf.unlink()
                cleaned += 1
        except Exception:
            pass

print(f"DUPS={len(dups)} {dups[:5]} | SUSPICIOUS_DONE={len(suspicious)} {suspicious[:3]} | BAK_CLEANED_7D={cleaned}")

# MUSIC_COVER_LYRIC_CHECK
def check_music_gaps():
    import pathlib
    cc = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard/cover_cache")
    if cc.exists():
        empty = [f.name for f in cc.glob("*") if f.is_file() and f.stat().st_size < 100]
        for f in empty:
            (cc / f).unlink(missing_ok=True)
        return len(empty)
    return 0

# AUTO_LOG_TRIM_3000: keep large logs under 5MB (last 3000 lines) & max 2 .bak per file
def auto_trim_logs_and_baks():
    import pathlib, collections
    for ext in ("*.jsonl", "*.log"):
        for f in pathlib.Path("/home/fred9303/.hermes/runtime").rglob(ext):
            try:
                if f.stat().st_size > 10 * 1048576:
                    dq = collections.deque(maxlen=3000)
                    with f.open("r", encoding="utf-8", errors="ignore") as fp:
                        for ln in fp: dq.append(ln)
                    f.write_text("".join(dq), encoding="utf-8")
            except Exception: pass


# UNIFIED_CLEANUP_HOOK (2026-12-14): 흩어진 일일/주간 청소 6종을 zero-token-ops에 통합
def _run_unified_cleanup_bundle():
    import subprocess as _sp
    cmds = [
        ["/bin/bash", "/home/fred9303/.hermes/scripts/daily_cleanup.sh"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/weekly_bak_log_clean.py", "--apply", "--json"],
        ["/bin/bash", "/home/fred9303/.hermes/profiles/supervisor_bot/scripts/hermes-trash-cleanup.sh"],
        ["/bin/bash", "/home/fred9303/.hermes/profiles/supervisor_bot/scripts/hermes-queue-cleanup.sh"],
        ["/bin/bash", "/home/fred9303/.hermes/scripts/archive_ttl_enforcer.sh"],
        ["find", "/home/fred9303/.launchpadlib/api.launchpad.net/cache", "-type", "f", "-mtime", "+30", "-delete"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/lyrics_offset_bulk.py"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/lyrics_bulk_match.py", "--budget-sec", "80"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/hermes_support_daily.py"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/music_oembed_check.py"],
    ]
    for c in cmds:
        _name = c[1].rsplit("/", 1)[-1] if len(c) > 1 and "/" in c[1] else c[0].rsplit("/", 1)[-1]
        try:
            _r = _sp.run(c, timeout=120, check=False, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
            if _r.returncode != 0:
                print(f"CLEANUP_BUNDLE_FAIL {_name} rc={_r.returncode}", flush=True)
        except Exception as _e:
            print(f"CLEANUP_BUNDLE_FAIL {_name} {type(_e).__name__}", flush=True)

_run_unified_cleanup_bundle()


# WEEKLY_CODE_SNAPSHOT_HOOK (2026-12-14): 8082 정상(200)일 때 주 1회 4TB에 대시보드·앱 핵심 코드 백업(최근 4개 유지)
def _weekly_verified_code_snapshot():
    import subprocess as _sp, urllib.request as _ur, pathlib as _pl
    from datetime import datetime as _dt
    snap_dir = _pl.Path("/mnt/nas_4tb/backups/dashboard_snapshots")
    if not _pl.Path("/mnt/nas_4tb").exists():
        return "no_4tb"
    snap_dir.mkdir(parents=True, exist_ok=True)
    week_id = _dt.now().strftime("%Y-W%W")
    out_tgz = snap_dir / f"dashboard_verified_{week_id}.tar.gz"
    if out_tgz.exists():
        return "snapshot_already_this_week"
    try:
        code = _ur.urlopen("http://127.0.0.1:8082/health", timeout=4).getcode()
        if code != 200:
            return f"skip_unhealthy({code})"
    except Exception:
        return "skip_unreachable"
    src_dir = "/home/fred9303/.hermes/services/runtime/dashboard"
    cmd = ["tar", "-czf", str(out_tgz), "--exclude=backups", "--exclude=data", "--exclude=__pycache__", "-C", src_dir, "."]
    r = _sp.run(cmd, capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        snaps = sorted(snap_dir.glob("dashboard_verified_*.tar.gz"))
        for old in snaps[:-4]:
            old.unlink(missing_ok=True)
        return f"snapshot_ok({out_tgz.name})"
    return "snapshot_err"

print('WEEKLY_SNAP:', _weekly_verified_code_snapshot())


def _clean_share_clutter():
    import re as _re, time as _tm
    share = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    if not share.exists():
        return 0
    now = _tm.time()
    removed = 0
    for p in share.iterdir():
        if not p.is_file():
            continue
        if ".bak" in p.name:
            # 2026-12-15 키링1: 다른 에이전트의 백업 파일을 지우지 않는다(보존만 하고 개수만 센다).
            #   이전에는 무조건 unlink 해서 남의 작업 백업까지 사라졌다.
            continue
        if _re.match(r"^202\d-\d{2}-\d{2}_", p.name) and (now - p.stat().st_mtime) > 7 * 86400:
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed

print("SHARE_CLUTTER_CLEANED:", _clean_share_clutter())


def _promote_repeated_lessons():
    from collections import Counter as _Ctr
    lp = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/lessons_learned.jsonl")
    prop_dir = Path("/home/fred9303/.hermes/local_queue/백로그_큐/제안함")
    if not lp.exists() or not prop_dir.exists():
        return 0
    rows = [json.loads(l) for l in lp.read_text(encoding="utf-8").splitlines() if l.strip()]
    # 261215-11: '2회 연속 실패/반납' 같은 기계적 문구는 교훈이 아니다(lesson_store.BANNED 와 같은 규칙).
    #   이걸 세면 '공통' 영역이 부풀어 같은 승격 제안이 계속 다시 만들어진다.
    import re as _re
    _mech = _re.compile(r"^\s*\d+\s*회\s*연속\s*실패")
    _before = len(rows)
    rows = [r for r in rows if not _mech.search(str(r.get("lesson") or ""))]
    _dropped = _before - len(rows)
    cnt = _Ctr(r.get("area") or "공통" for r in rows)
    added = 0
    for area, n in cnt.items():
        if n < 3:
            continue
        safe = area.replace("/", "_")
        out = prop_dir / f"제안_반복실수_자동게이트_{safe}.md"
        if out.exists():
            continue
        samples = [r.get("lesson", "") for r in rows if (r.get("area") or "공통") == area][-3:]
        out.write_text(
            f"# [복리학습] {area} 영역 실수 {n}회 누적 — 자동 차단 게이트 승격 제안\n\n"
            + "\n".join(f"- {s}" for s in samples)
            + "\n\n## 제안\n위 반복 실수를 `cmd_done` 또는 `app-deep-qa` 자동 검사에 영구 추가할까요?\n",
            encoding="utf-8",
        )
        added += 1
    if _dropped:
        print("LESSONS_MECH_DROPPED:", _dropped)
    return added

print("LESSONS_PROMOTED:", _promote_repeated_lessons())


# CAP_CLEANUP_3 (261214-04): 용량 상한·임시폴더·화면검사 결과 정리 (지우님 승인 2026-12-14)
def _cap_study_yt(limit_bytes=10 * 1024 ** 3, dry=False):
    """data/study_yt/ 가 상한을 넘으면 mtime 이 오래된 파일부터 지운다. (mtime=마지막 받은/쓴 시각)"""
    import pathlib as _pl
    d = _pl.Path("/home/fred9303/.hermes/services/runtime/dashboard/data/study_yt")
    if not d.exists():
        return "no_dir"
    files = []
    total = 0
    for p in d.iterdir():
        try:
            if p.is_file():
                st = p.stat()
                files.append((st.st_mtime, st.st_size, p))
                total += st.st_size
        except OSError:
            pass
    if total <= limit_bytes:
        return f"ok({round(total/1073741824,2)}GB)"
    files.sort()  # 오래된 것 먼저
    freed = 0
    removed = 0
    for mt, sz, p in files:
        if total - freed <= limit_bytes:
            break
        try:
            if not dry:
                p.unlink()
            freed += sz
            removed += 1
        except OSError:
            pass
    return f"trimmed({removed}files,{round(freed/1073741824,2)}GB,now{round((total-freed)/1073741824,2)}GB)"


def _cap_tmp_days(days=7, dry=False):
    """~/.hermes/tmp/ 에서 days 일 넘은 파일을 지운다."""
    import pathlib as _pl, time as _tm
    t = _pl.Path("/home/fred9303/.hermes/tmp")
    if not t.exists():
        return "no_dir"
    now = _tm.time()
    removed = 0
    freed = 0
    for p in t.rglob("*"):
        try:
            if not p.is_file():
                continue
            st = p.stat()
            if now - st.st_mtime > days * 86400:
                if not dry:
                    p.unlink()
                removed += 1
                freed += st.st_size
        except OSError:
            pass
    return f"cleaned({removed}files,{round(freed/1048576,1)}MB)"


def _keep_smoke_runs(keep=5, dry=False):
    """ui_smoke_out/ 의 회차 폴더를 최신 keep 개만 남긴다."""
    import pathlib as _pl, shutil as _sh
    r = _pl.Path("/home/fred9303/.hermes/scripts/ui_smoke_out")
    if not r.exists():
        return "no_dir"
    dirs = sorted([p for p in r.iterdir() if p.is_dir()], key=lambda p: p.name, reverse=True)
    old = dirs[keep:]
    for p in old:
        try:
            if not dry:
                _sh.rmtree(p, ignore_errors=True)
        except OSError:
            pass
    return f"kept({keep})removed({len(old)})"


print("STUDY_YT_CAP:", _cap_study_yt())
print("TMP_7D:", _cap_tmp_days())
print("SMOKE_KEEP5:", _keep_smoke_runs())

# STRUCTURE_PATCHNOTE_HOOK (261215-40): 구조 업데이트 기록 일일 집계.
# 새 타이머를 만들지 않고 매일 03:45 이 파일이 돌 때 함께 집계한다.
def _run_structure_patchnote():
    import subprocess as _sp
    try:
        r = _sp.run(["/usr/bin/python3", "/home/fred9303/.hermes/scripts/structure_patchnote.py"],
                    timeout=900, capture_output=True, text=True)
        return (r.stdout or r.stderr or "").strip()[-300:]
    except Exception as e:
        return f"structure_patchnote_err({type(e).__name__})"

print("STRUCTURE_PATCHNOTE:", _run_structure_patchnote())


# ===== LOOP3_AUTONOMY_BEGIN (2026-12-15, 지우 님 승인 "무지시 자율 루프 3가지") =====
# 하는 일
#  1) 문서 자동 검수(무토큰): 공유/ 안의 깨진 링크·없는 정본 참조·없는 경로·빈 문서를 찾아
#     제안함/auto_doc_lint_YYYYMMDD.md 로 하루 1건만 올린다(같은 내용이면 다시 올리지 않는다).
#  2) 문서·구조 자동 최신화: 정본(구조_현행_날짜.md)이 바뀌면 파생물(team_registry.json·
#     규칙_한장_정본.md·팀/안내.md)을 다시 만들고, 정본 지도(00_시스템_지도_마스터.md)를 갱신한다.
#     지우 님이 "문서 최신화해"라고 말하지 않아도 항상 최신이 된다.
# 이 블록은 zero_token_ops.py 가 매일 03:45 에 돌 때 함께 실행된다(새 타이머를 만들지 않는다).
import hashlib as _l3_hs
import os as _l3_os
import subprocess as _l3_sp

_L3_SHARE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
_L3_PROP = _L3_SHARE / "백로그_큐" / "제안함"
_L3_STATE_DIR = pathlib.Path("/home/fred9303/.hermes/state")
_L3_LINT_STATE = _L3_STATE_DIR / "loop3_doc_lint.json"
_L3_SYNC_STATE = _L3_STATE_DIR / "loop3_doc_sync.json"
_L3_DERIVE = _L3_SHARE / "정본에서_파생_만들기.py"
_L3_TRUTH = pathlib.Path("/home/fred9303/.hermes/scripts/hq_truth.py")
_L3_DRY = _l3_os.environ.get("LOOP3_DRY") == "1"
# 검사에서 빼는 폴더: 백업·보관, 그리고 티켓이 하루에도 수십 번 드나드는 큐 폴더.
_L3_SKIP_DIRS = ("backups", "백업", "_archive", "__pycache__", "99_구판", "아카이브", "아카이브_옛문서",
                 "완료", "보류", "진행중", "취소", "증거", "_티켓백업", "메시지함",
                 "실패기록", "결정기록", "워커_패치결과", "보류_중복정리",
                 "02_지식_그물망_조사지도")  # 2026-12-21 muse_4: 제미나이_함 동기화 사본 색인(원본은 조사지도/)이라 링크 대상이 없어 깨진링크 929건 오탐
# 문서가 아니라 '값'을 적은 자리라 없는 경로가 정상인 것들(인우·flag 는 열지도 않는다).
_L3_LINK_PLACEHOLDER = {"링크", "링크주소", "url", "link", "path", "경로", "...", "…", "타임스탬프",
                        "문제", "해설"}  # 261219-984: 교재 파일명 끝 (문제)/(해설) 표기, 링크 아님
_L3_PATH_SKIP_MARK = ("||", "인우", "flag", "*", "?", "{", "$", "<", ">", "…", "\\", "...", ":")


def _l3_json_load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _l3_json_save(p, val):
    if _L3_DRY:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(val, ensure_ascii=False, indent=1), encoding="utf-8")
        _l3_os.replace(tmp, p)
    except OSError:
        pass


_L3_QUEUE_DOCS = ("운영규칙_v1.md", "QUEUE_README.md", "번호매핑.md")


def _l3_md_files():
    """공유/ 아래 사람이 읽는 마크다운. 백업·보관·큐 폴더는 뺀다."""
    out = []
    try:
        for p in _L3_SHARE.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            if any(s in p.parts for s in _L3_SKIP_DIRS):
                continue
            # 큐 폴더는 하루에도 수십 번 바뀐다. 문서가 아니라 일감이라 검사에서 뺀다
            # (규칙 문서 세 개만 남긴다). 이렇게 해야 '같은 내용이면 다시 안 올림'이 실제로 지켜진다.
            if "백로그_큐" in p.parts and p.name not in _L3_QUEUE_DOCS:
                continue
            # 2026-12-21 doclint: 공유/ 안에 큐를 통째로 복사해 둔 '백로그_큐_nas_backup_*'
            # 폴더가 생겨 그 사본 문서들의 상대링크가 전부 깨진 링크(929건)로 잡혔다. 사본은 뺀다.
            if any(pt.startswith("백로그_큐_nas_backup") for pt in p.parts):
                continue
            out.append(p)
    except OSError:
        pass
    return sorted(out)


_L3_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_L3_BT_PATH = re.compile(r"`(/[^`\n]{6,200})`")
_L3_CANON_REF = re.compile(r"구조_현행_\d{4}-\d{2}-\d{2}\.md")
# 2026-12-19 261219-149: 규칙_한장_정본.md·investigation_map.json 은 공유/ 루트에서
# 아카이브_옛문서/ 로 옮겨졌다(살아있는 정본 아님). 목록에서 빼야 옛 문서 인용이 오탐이 안 된다.
_L3_KNOWN_DOCS = ("00_README_에이전트_필독.md", "시스템_헌법.md",
                  "조율팀_공동운영_규약.md", "00_스킬_5Why_근본해결.md")


def _l3_scan_docs():
    """(깨진 링크, 없는 정본 참조, 없는 경로, 빈 문서)를 모은다. 읽기만 한다."""
    broken, missing_canon, dead_path, empty = [], [], [], []
    # 2026-12-21 doclint: 정본이 아카이브_옛문서/ 로 옮겨진 뒤에도 옛 정본 인용이
    # '없는 정본 참조'로 잡혔다(19건 전부 오탐). 아카이브까지 정본 존재로 센다.
    canon_present = set()
    for _base in (_L3_SHARE, _L3_SHARE / "아카이브_옛문서"):
        try:
            for _p in _base.glob("구조_현행_*.md*"):
                _nm = _p.name
                if ".bak" in _nm:
                    continue
                canon_present.add(_nm.split(".failed")[0])
        except OSError:
            pass
    for p in _l3_md_files():
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue                      # 검사 중에 큐가 옮겨 갈 수 있다
        rel = str(p.relative_to(_L3_SHARE))
        if len(text.strip()) < 150:
            # 2026-12-21 doclint: 03_프로젝트별_설계방/ 의 '경계 선언' 문서는 일부러 짧다.
            _is_stub = ("## 이 앱의 경계" in text) or rel.startswith("대화록/")
            if not _is_stub:
                empty.append((rel, len(text.strip())))
            continue
        for no, line in enumerate(text.splitlines(), 1):
            # 261219-984: 백틱 코드 스팬 안의 [이름](문제) 같은 파일명 표기는 링크가 아니다
            line_nc = re.sub(r"`[^`]*`", "", line)
            for target in _L3_LINK.findall(line_nc):
                t = target.strip().strip("<>")
                if not t or t.startswith(("http://", "https://", "mailto:", "tel:", "#", "data:", "/")):
                    continue
                t = t.split("#", 1)[0].strip()
                if t.lower() in _L3_LINK_PLACEHOLDER:
                    continue          # 양식 자리표시자(링크·url·...)는 대상이 아니다
                if t and not (p.parent / t).exists():
                    broken.append((rel, no, t))
        for ref in set(_L3_CANON_REF.findall(text)):
            if ref not in canon_present:
                ref_date = ref[len("구조_현행_"):-3]
                if any(c[len("구조_현행_"):-3] > ref_date for c in canon_present):
                    continue      # 더 새 정본이 있다 = 옛 정본을 인용한 역사 기록
                missing_canon.append((rel, ref))
        for name in _L3_KNOWN_DOCS:
            # 2026-12-21 doclint: 핵심 문서도 아카이브_옛문서/ 로 옮겨졌다. 두 자리를 다 본다.
            if name in text and not ((_L3_SHARE / name).exists()
                                     or (_L3_SHARE / "아카이브_옛문서" / name).exists()):
                missing_canon.append((rel, name))
        for raw in set(_L3_BT_PATH.findall(text)):
            if rel.startswith("대화록/"):
                continue          # 261219-984: 대화록은 그날의 기록, 옛 경로 소멸은 정상
            x = raw.strip()
            if not x.startswith(("/home/", "/mnt/", "/tmp/", "/opt/")):
                continue
            if x.startswith("/tmp/"):
                continue          # 2026-12-21 doclint: /tmp 는 실행 중 임시 자리 — 정본 경로가 아니다
            if x.startswith("/tmp/"):
                continue          # 2026-12-21 doclint: /tmp 는 실행 중 임시 자리 — 정본 경로가 아니다
            if any(m in x for m in _L3_PATH_SKIP_MARK) or x.endswith("/"):
                continue
            if "/백로그_큐/" in x:
                continue          # 큐는 티켓이 계속 옮겨 다녀 경로가 낡는 게 정상
            if not _l3_os.path.exists(x):
                dead_path.append((rel, x))
    uniq = lambda rows: sorted(set(rows))
    return uniq(broken), uniq(missing_canon), uniq(dead_path), uniq(empty)


def run_doc_lint():
    """매일 1회 문서 검수 → 제안함에 1건만 올린다(같은 내용이면 다시 올리지 않는다)."""
    from datetime import datetime as _dt
    broken, missing_canon, dead_path, empty = _l3_scan_docs()
    counts = {"깨진링크": len(broken), "없는정본참조": len(missing_canon),
              "없는경로": len(dead_path), "빈문서": len(empty)}
    stamp = _l3_hs.sha1(json.dumps([broken, missing_canon, dead_path, empty],
                                   ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    state = _l3_json_load(_L3_LINT_STATE, {})
    now = _dt.now()
    today = now.strftime("%Y%m%d")
    out = _L3_PROP / ("auto_doc_lint_%s.md" % today)
    total = sum(counts.values())
    _l3_json_save(_L3_LINT_STATE, {"마지막확인": now.isoformat(timespec="seconds"),
                                   "지문": stamp, "건수": counts})
    if total == 0:
        return "doc_lint_clean(0)"
    if out.exists():
        return "doc_lint_already_today(%d건)" % total
    if state.get("지문") == stamp:
        return "doc_lint_no_change(%d건)" % total

    def _block(rows, fmt, cap=10):
        if not rows:
            return ["- 없음", ""]
        lines = [fmt(r) for r in rows[:cap]]
        if len(rows) > cap:
            lines.append("- … 그 밖에 %d건 더 있음" % (len(rows) - cap))
        return lines + [""]

    body = [
        "---",
        'title: "[자동검수] 공유 문서 정리 %d건 (깨진 링크·없는 경로·빈 문서)"' % total,
        "owner: any",
        "prio: 3",
        "size: 작음",
        'created: "%s"' % now.isoformat(timespec="seconds"),
        "---",
        "",
        "# 공유 문서 자동 검수 결과 (%s)" % now.strftime("%Y-%m-%d %H:%M"),
        "",
        "`zero_token_ops.py` 가 매일 03:45 에 무토큰으로 훑은 결과입니다. 결정할 것은 없고, 나눠서 고치면 됩니다.",
        "",
        "| 종류 | 건수 |",
        "|---|---|",
        "| 깨진 마크다운 링크 | %d |" % counts["깨진링크"],
        "| 없는 정본 참조 | %d |" % counts["없는정본참조"],
        "| 없는 경로(백틱 안 절대경로) | %d |" % counts["없는경로"],
        "| 빈 문서(내용 150자 미만) | %d |" % counts["빈문서"],
        "",
        "## 깨진 링크 (파일 · 줄 · 없는 대상)",
        *_block(broken, lambda r: "- `%s` %d줄 → `%s`" % r),
        "## 없는 정본 참조 (파일 · 없는 문서)",
        *_block(missing_canon, lambda r: "- `%s` → `%s`" % r),
        "## 없는 경로 (파일 · 사라진 경로)",
        *_block(dead_path, lambda r: "- `%s` → `%s`" % r),
        "## 빈 문서 (파일 · 글자수)",
        *_block(empty, lambda r: "- `%s` (%d자)" % r),
        "## 완료 기준 (이 네 줄)",
        "1. 결과 — 위 목록 중 5건 이상을 고쳐 건수를 줄이고, 줄인 수치를 적는다.",
        "2. 확인 방법 — 문서 검수 함수를 다시 돌려 다음 결과에서 건수가 줄었는지 확인한다.",
        "3. 증거 자리 — 고친 파일 경로와 이 제안서 이름(`제안함/auto_doc_lint_%s.md`)." % today,
        "4. 다시 쓸 것 — 경로를 문서에 적을 때는 그 자리에서 실제 존재를 확인하고 적는다.",
        "",
        "## 안전선",
        "- `인우/` 와 그 아래 `flag` 는 열지도 조회하지도 않습니다(검사에서도 뺐습니다).",
        "- 백업(`.bak`)·보관 폴더·큐 폴더(완료·보류·진행중·증거)는 검사에서 뺐습니다.",
        "- 이 제안서는 하루 1건만 생깁니다. 같은 내용이면 다음 날 다시 올리지 않습니다.",
        "",
    ]
    if not _L3_DRY:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(body), encoding="utf-8")
    _l3_json_save(_L3_LINT_STATE, {"마지막확인": now.isoformat(timespec="seconds"),
                                   "지문": stamp, "건수": counts, "제안서": str(out)})
    return "doc_lint_proposed(%d건 -> %s)" % (total, out.name)


def _l3_newest_canon():
    cands = sorted([p for p in _L3_SHARE.glob("구조_현행_*.md") if ".bak" not in p.name])
    return cands[-1] if cands else None


def _l3_file_sig(p):
    try:
        h = _l3_hs.sha1(p.read_bytes()).hexdigest()[:16]
        return "%s:%d" % (h, p.stat().st_size)
    except OSError:
        return ""


def run_doc_sync():
    """정본이 바뀌면 파생물·지도가 따라오게 한다(변경 감지 → 자동 갱신)."""
    from datetime import datetime as _dt
    canon = _l3_newest_canon()
    if not canon:
        return "doc_sync_no_canon"
    registry = _L3_SHARE / "team_registry.json"
    sig = {"정본": canon.name, "정본지문": _l3_file_sig(canon), "명부지문": _l3_file_sig(registry)}
    state = _l3_json_load(_L3_SYNC_STATE, {})
    changed = state.get("지문") != sig
    notes = []

    drift = None
    if _L3_DERIVE.exists():
        try:
            r = _l3_sp.run(["/usr/bin/python3", str(_L3_DERIVE), "--check"],
                           capture_output=True, text=True, timeout=180)
            drift = sum(1 for ln in (r.stdout or "").splitlines() if ln.startswith("어긋남"))
        except Exception as e:
            notes.append("check_fail(%s)" % type(e).__name__)
    else:
        notes.append("no_derive_script")

    if drift is None:
        pass
    elif drift > 0 or changed or not registry.exists():
        if _L3_DRY:
            notes.append("would_generate(어긋남 %s)" % (drift if drift is not None else "?"))
        else:
            try:
                r = _l3_sp.run(["/usr/bin/python3", str(_L3_DERIVE)],
                               capture_output=True, text=True, timeout=180)
                made = sum(1 for ln in (r.stdout or "").splitlines() if ln.startswith("생성"))
                notes.append("generated(%d)" % made)
            except Exception as e:
                notes.append("generate_fail(%s)" % type(e).__name__)
    else:
        notes.append("derived_ok")

    if _L3_TRUTH.exists():
        if _L3_DRY:
            notes.append("would_refresh_map")
        else:
            try:
                r = _l3_sp.run(["/usr/bin/python3", str(_L3_TRUTH)],
                               capture_output=True, text=True, timeout=240)
                try:
                    info = json.loads((r.stdout or "").strip().splitlines()[-1])
                    notes.append("map_ok(걸린것 %s)" % info.get("걸린것"))
                except Exception:
                    notes.append("map_ran(rc=%s)" % r.returncode)
            except Exception as e:
                notes.append("map_fail(%s)" % type(e).__name__)

    reg = _l3_json_load(registry, {})
    canon_of_reg = str((reg.get("_파생") or {}).get("정본") or "")
    if canon_of_reg and canon_of_reg != canon.name:
        notes.append("명부_정본어긋남(%s != %s)" % (canon_of_reg, canon.name))

    _l3_json_save(_L3_SYNC_STATE, {"마지막확인": _dt.now().isoformat(timespec="seconds"),
                                   "지문": sig, "정본": canon.name,
                                   "파생어긋남": drift, "메모": notes})
    return "doc_sync(%s | %s)" % (canon.name, ", ".join(notes) or "-")


if _l3_os.environ.get("LOOP3_NO_AUTORUN") != "1":
    # 매일 03:45 zero_token_ops 실행 때 함께 돈다. 새 타이머를 만들지 않는다.
    try:
        print("DOC_LINT:", run_doc_lint())
    except Exception as _e:
        print("DOC_LINT_FAIL:", type(_e).__name__, str(_e)[:200])
    try:
        print("DOC_SYNC:", run_doc_sync())
    except Exception as _e:
        print("DOC_SYNC_FAIL:", type(_e).__name__, str(_e)[:200])
# ===== LOOP3_AUTONOMY_END =====


# ===== LOOP4_XRAY_BEGIN (2026-12-17 261217-9904, 지우님 승인 #36532) =====
# 매일 하루 1회 구조 건강검진(X-ray). 새 타이머를 만들지 않고 이 스크립트(03:05)에 얹는다.
if _l3_os.environ.get("XRAY_NO_AUTORUN") != "1":
    try:
        _xr = _l3_sp.run(["/usr/bin/python3", "/home/fred9303/.hermes/scripts/structure_xray.py"],
                         capture_output=True, text=True, timeout=240)
        print("STRUCTURE_XRAY:", (_xr.stdout or "").strip().splitlines()[-1] if (_xr.stdout or "").strip() else ("rc=%s" % _xr.returncode))
    except Exception as _e:
        print("STRUCTURE_XRAY_FAIL:", type(_e).__name__, str(_e)[:200])
# ===== LOOP4_XRAY_END =====


# ===== LOOP5_COMPOUND_BEGIN (2026-12-18 261215-87, pickle_2) =====
# 복리 루프(성공 레시피 축적·claim 주입, 핫스팟 TOP10, 에이전트 성적표, 주간 반납유형 세분화,
# 반려·취향 필터)와 회귀 스모크를 이 스크립트 회차(매일 03:05 zero-token-ops.timer)에 얹는다.
# 새 타이머·새 서비스를 만들지 않는다. 0원(LLM 미사용).
if _l3_os.environ.get("COMPOUND_NO_AUTORUN") != "1":
    try:
        _c87 = _l3_sp.run(["/usr/bin/python3", "/home/fred9303/.hermes/scripts/compound_loop.py", "daily"],
                          capture_output=True, text=True, timeout=900)
        _co = (_c87.stdout or "").strip().splitlines()
        print("COMPOUND_LOOP:", _co[-1] if _co else ("rc=%s" % _c87.returncode))
    except Exception as _e:
        print("COMPOUND_LOOP_FAIL:", type(_e).__name__, str(_e)[:200])
    try:
        _rs87 = _l3_sp.run(["/usr/bin/python3", "/home/fred9303/.hermes/scripts/regression_smoke.py"],
                           capture_output=True, text=True, timeout=900)
        _ro = (_rs87.stdout or "").strip().splitlines()
        print("REGRESSION_SMOKE:", _ro[-1] if _ro else ("rc=%s" % _rs87.returncode))
    except Exception as _e:
        print("REGRESSION_SMOKE_FAIL:", type(_e).__name__, str(_e)[:200])
# ===== LOOP5_COMPOUND_END =====
