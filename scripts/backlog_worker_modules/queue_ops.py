from __future__ import annotations
from .common import *


def folder_listing(d: Path, max_files: int = 200, max_chars: int = LISTING_PER_DIR) -> str:
    """`ls -lh` 에 해당하는 실제 목록(파일명·크기·수정시각). 폴더가 아니면 빈 문자열."""
    try:
        kids = list(os.scandir(d))
    except OSError:
        return ""
    dirs: list[tuple[str, int, int]] = []
    files: list[tuple[str, int, float]] = []
    for e in kids:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if e.is_dir(follow_symlinks=False):
            sub_n = sub_b = 0
            try:
                for s in os.scandir(e.path):
                    try:
                        if s.is_file(follow_symlinks=False):
                            sub_n += 1
                            sub_b += s.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
            except OSError:
                pass
            dirs.append((e.name, sub_n, sub_b))
        else:
            files.append((e.name, st.st_size, st.st_mtime))
    dirs.sort(key=lambda x: x[0])
    files.sort(key=lambda x: -x[2])
    lines = [f"[폴더] {d}",
             f"(파일 {len(files)}개 · 하위폴더 {len(dirs)}개 · 파일 총 {human_size(sum(f[1] for f in files))})"]
    for name, n, b in dirs[:25]:
        lines.append(f"  DIR  {name}/  (파일 {n}개, {human_size(b)})")
    for name, size, mt in files[:max_files]:
        lines.append(f"  {human_size(size):>8}  {datetime.fromtimestamp(mt, KST):%Y-%m-%d %H:%M}  {name}")
    if len(files) > max_files:
        lines.append(f"  …외 {len(files) - max_files}개 파일")
    out = "\n".join(lines)
    return out if len(out) <= max_chars else out[:max_chars] + f"\n…(목록 생략, 전체 {len(out)}자)"


def find_scan_folders(body: str) -> list[Path]:
    """티켓 본문이 가리키는 폴더들 — 절대경로와, 경로 없이 적힌 알려진 폴더명 둘 다."""
    out: list[Path] = []
    seen: set[str] = set()

    def add(p: Path | None) -> None:
        if p is None or str(p) in seen:
            return
        try:
            if not p.is_dir():
                return
        except OSError:
            return
        seen.add(str(p))
        out.append(p)

    for tok in re.findall(r"(?:~|/(?:mnt|home))[^\s`'\"(),、：:]+", body):
        add(resolve_token(tok.rstrip(".")))
    for name, p in KNOWN_DIRS.items():
        if name in body:
            add(p)
    return out


def file_outline(p: Path, limit: int = 12, max_chars: int = 600) -> str:
    """파일 앞부분을 잘라 넣을 때, 뒤쪽 내용의 지도가 되도록 제목만 뽑아 붙인다."""
    try:
        if p.stat().st_size > 2_000_000:
            return ""
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return ""
    heads = [ln.strip() for ln in lines if re.match(r"^#{1,3}\s", ln)]
    if len(heads) <= 1:
        return ""
    out = " | ".join(h[:60] for h in heads[:limit])
    if len(heads) > limit:
        out += f" | …외 {len(heads) - limit}개 절"
    return out if len(out) <= max_chars else out[:max_chars] + "…"


def build_llm_doc_context(inputs: list[Path], body: str, include_listing: bool,
                          deadline: float | None = None) -> dict:
    """참고 문서 본문(최대 12KB) + (목록 점검형이면) 폴더 실제 목록을 프롬프트 블록으로 만든다.

    include_listing=False 인 본문 작성형 티켓에 폴더 목록을 넣으면, 모델이 '검토 후 이동' 같은
    엉뚱한 정리 권고를 섞어 쓴다(2026-12-11 Q16 시험). 그래서 목록은 목록 점검형에만 넣는다.
    """
    files = [p for p in inputs if p.is_file()]
    if include_listing:
        files = files[:2]          # 점검형은 폴더에서 긁힌 무관 .md 본문을 줄이고 목록에 무게를 둔다
    blocks: list[str] = []
    used = 0
    for p in files[:5]:
        if deadline is not None and time.monotonic() > deadline:
            break
        room = min(CTX_PER_FILE, CTX_TOTAL - used)
        if room < 400:
            break
        txt = read_text(p, room)
        block = f"[파일] {p}\n{txt}"
        outline = file_outline(p)
        if outline:
            block += f"\n[파일 목차] {outline}"
        blocks.append(block)
        used += len(txt)
    listings: list[str] = []
    folders = find_scan_folders(body) if include_listing else []
    for d in folders[:3]:
        if deadline is not None and time.monotonic() > deadline:
            break
        lst = folder_listing(d)
        if lst:
            listings.append(lst)
    listing = "\n\n".join(listings)
    if len(listing) > LISTING_TOTAL:
        listing = listing[:LISTING_TOTAL] + "\n…(폴더 목록 생략)"
    return {"src": "\n\n".join(blocks), "listing": listing,
            "files": files, "folders": folders[:3], "used_chars": used}


def _norm_stem(name: str) -> str:
    s = re.sub(r"\.(md|txt|json|csv|pdf)$", "", name, flags=re.I)
    s = re.sub(r"\.(bak|failed|part|tmp)[_.].*$", "", s, flags=re.I)
    s = SUSPECT_NAME_RE.sub("", s)
    return re.sub(r"[\s_\-()\[\]{}]+", "", s).lower()


def _list_dir_rows(d: Path) -> list[tuple[str, int, float]]:
    rows: list[tuple[str, int, float]] = []
    try:
        for e in os.scandir(d):
            try:
                if e.is_file(follow_symlinks=False):
                    st = e.stat(follow_symlinks=False)
                    rows.append((e.name, st.st_size, st.st_mtime))
            except OSError:
                continue
    except OSError:
        return []
    rows.sort(key=lambda x: -x[2])
    return rows


def _list_subdirs(d: Path) -> list[tuple[str, int, int]]:
    """한 단계 아래 폴더별 파일 수·용량."""
    out: list[tuple[str, int, int]] = []
    try:
        for e in os.scandir(d):
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
                n = b = 0
                for s in os.scandir(e.path):
                    try:
                        if s.is_file(follow_symlinks=False):
                            n += 1
                            b += s.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
                out.append((e.name, n, b))
            except OSError:
                continue
    except OSError:
        return []
    out.sort(key=lambda x: x[0])
    return out


def deterministic_doc(dest: Path, meta: dict, ctxd: dict) -> str | None:
    """실제 파일 목록만으로 만드는 결정론 리포트 — 표의 모든 값은 서버에서 읽은 사실값."""
    folders = ctxd.get("folders") or []
    if not folders:
        return None
    title = re.sub(r"^\d+[_-]", "", dest.stem).replace("_", " ")
    per_dir: list[tuple[Path, list[tuple[str, int, float]], list[tuple[str, int, int]]]] = []
    allrows: list[tuple[Path, str, int, float]] = []
    for d in folders:
        rows = _list_dir_rows(d)
        if rows:
            per_dir.append((d, rows, _list_subdirs(d)))
            allrows.extend((d, n, s, m) for n, s, m in rows)
    if not allrows:
        return None
    groups: dict[str, list[tuple[Path, str, int, float]]] = {}
    for d, n, s, m in allrows:
        groups.setdefault(_norm_stem(n), []).append((d, n, s, m))
    # 같은 이름 묶음 중, 이미 '의심'으로 잡힌 파생본만 모인 묶음은 아래 의심 목록과 중복되므로 빼다.
    dup_groups = []
    for k, v in groups.items():
        if not k or len(v) < 2:
            continue
        dirs = {str(d) for d, _, _, _ in v}
        clean = [x for x in v if not SUSPECT_NAME_RE.search(x[1])]
        if len(dirs) > 1 or len(clean) > 1:
            dup_groups.append((k, v))
    suspects = [(d, n, s, m) for d, n, s, m in allrows if SUSPECT_NAME_RE.search(n)]
    clean_rows = [(d, n, s, m) for d, n, s, m in allrows if not SUSPECT_NAME_RE.search(n)]
    clean_rows.sort(key=lambda x: -x[3])
    total_b = sum(s for _, _, s, _ in allrows)
    backup_dirs = [(d, sub) for d, _, subs in per_dir for sub in subs
                   if re.search(r"backup|백업|정리보관|보관_?\d|\.old|old|임시|tmp", sub[0], re.I)]

    out = [f"# {title}", "",
           f"> 티켓 {meta.get('id', '?')} · {now():%Y-%m-%d %H:%M} KST · hermes 자율 워커",
           "> 이 리포트는 NAS에서 실제로 읽은 파일명·크기·수정시각만 근거로 만들었습니다. "
           "파일 삭제·이동은 하지 않았습니다(사람이 확인 후 결정).", "",
           "## 1. 요약", "",
           f"- 점검 폴더 {len(per_dir)}곳 · 상위 파일 {len(allrows)}개 · {human_size(total_b)}",
           f"- 이름에 백업·실패·사본·초안 표시가 붙은 파일 {len(suspects)}건",
           f"- 같은 이름(정규화)로 중복 의심되는 묶음 {len(dup_groups)}쌍",
           f"- 백업·임시로 보이는 하위 폴더 {len(backup_dirs)}곳", ""]
    if clean_rows:
        out.append("- 최근 수정된 기준본 후보: " + ", ".join(
            f"`{n}`({datetime.fromtimestamp(m, KST):%m-%d %H:%M})" for _, n, _, m in clean_rows[:3]))
        out.append("")
    out += ["## 2. 폴더별 파일 목록", ""]
    for i, (d, rows, subs) in enumerate(per_dir, 1):
        out += [f"### 2.{i} `{d.name}/` — 파일 {len(rows)}개 · {human_size(sum(r[1] for r in rows))}", "",
                "| 파일명 | 크기 | 수정시각 | 비고 |", "|---|---|---|---|"]
        for n, s, m in rows[:80]:
            note = "중복·구버전 의심" if SUSPECT_NAME_RE.search(n) else ""
            out.append(f"| {n} | {human_size(s)} | {datetime.fromtimestamp(m, KST):%Y-%m-%d %H:%M} | {note} |")
        if len(rows) > 80:
            out.append(f"| …외 {len(rows) - 80}개 | | | |")
        out.append("")
    has_subs = any(subs for _, _, subs in per_dir)
    if has_subs:
        out += ["## 3. 하위 폴더 현황", ""]
        for i, (d, rows, subs) in enumerate(per_dir, 1):
            if not subs:
                continue
            out += [f"### 3.{i} `{d.name}/` · 하위 {len(subs)}곳", "",
                    "| 하위 폴더 | 파일 수 | 용량 | 비고 |", "|---|---|---|---|"]
            for name, n, b in subs[:40]:
                note = "백업·임시 폴더 의심" if re.search(r"backup|백업|정리보관|보관_?\d|\.old|old|임시|tmp", name, re.I) else (
                    "비어 있음" if n == 0 else "")
                out.append(f"| {name}/ | {n} | {human_size(b)} | {note} |")
            out.append("")
    out += ["## 4. 중복·구버전 의심 후보", ""]
    if not suspects and not dup_groups:
        out += ["- 이름 규칙·이름 중복 기준으로 의심할 파일이 없습니다.", ""]
    for d, n, s, m in suspects[:40]:
        out.append(f"- `{d.name}/{n}` — {human_size(s)} · {datetime.fromtimestamp(m, KST):%Y-%m-%d %H:%M}"
                   f"(이름에 백업·실패·사본 표시)")
    for _, v in dup_groups[:20]:
        out.append("- 같은 이름 묶음: " + ", ".join(f"`{Path(str(d)).name}/{n}`" for d, n, _, _ in v))
    out += ["", "## 5. 정리 권고 (삭제 금지)", ""]
    out += ["1. `.failed_*`·`*.bak_*` 는 실패·백업 검사본입니다. 내용을 확인한 뒤 남길 1개만 고르고 "
            "나머지는 `_정리보관_YYYYMMDD/` 폴더로 옮기세요(삭제보다 이동 권장).",
            "2. 최신 뮤즈 신권·16권 조판본을 기준본으로 두고, 같은 주제의 옛 초안은 그 기준본과 "
            "목차를 맞춰 보존 여부를 판단하세요.",
            "3. 이동 전에는 이 리포트의 파일명·크기·수정시각으로 실물을 대조하세요. "
            "이 리포트는 파일을 직접 지우거나 옮기지 않았습니다.", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- 후보 스캔
def ticket_age_seconds(path: Path, meta: dict) -> float:
    created = (meta.get("created") or "").strip()
    t = None
    if created:
        for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
            try:
                t = datetime.strptime(created.replace("Z", "+0000"), fmt)
                break
            except ValueError:
                continue
    if t is None:
        try:
            t = datetime.fromtimestamp(path.stat().st_mtime, KST)
        except OSError:
            return 0.0
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    return (now() - t).total_seconds()


def _prep_gate_block(meta: dict, body: str = "", root: Path | None = None) -> str:
    """261217-09: queue_board._claim_gate_block 과 같은 준비 게이트.

    자율 워커는 os.rename 으로 바로 옮겨서 queue_board.claim 의 게이트를 타지
    않았다. 그래서 ready=false 티켓(261215-202)을 두 번 잡아 라이브 화면을
    건드렸다. 선점 길과 같은 검사를 여기서도 한다. 빈 문자열이면 통과.
    """
    ready = str(meta.get("ready") or "").strip().lower()
    if ready in ("false", "0", "no", "n"):
        return "준비 미달(ready=false)"
    for key, label in (("gate_reason", "게이트 미해제"), ("blocked_reason", "파일 잠금/차단"),
                       ("hold_reason", "보류"), ("hq_hold", "보류(hq_hold)")):
        if str(meta.get(key) or "").strip():
            return f"{label}: {str(meta.get(key))[:120]}"
    if str(meta.get("decision_owner") or "").strip():
        return f"결정 대기(decision_owner: {meta.get('decision_owner')})"
    if str(meta.get("blocked_by") or "").strip():
        return f"차단됨(blocked_by): {meta.get('blocked_by')}"
    # 261217-142: 사람 답 대기·재개일 전 티켓은 자율 선점하지 않는다
    # (queue_board._claim_gate_block 과 같은 규칙). 자율 워커는 queue_board.claim 을
    # 타지 않고 바로 옮기므로 이 검사가 없으면 게이트를 그대로 우회한다.
    if str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        return "사람 답 대기(wait_human)"
    _ra = str(meta.get("resume_after") or "").strip().strip('"')
    if _ra:
        try:
            _dt = datetime.fromisoformat(_ra.replace("Z", "+00:00"))
            if _dt.tzinfo is None:
                _dt = _dt.replace(tzinfo=KST)
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", _ra):
                _dt = _dt + timedelta(days=1)   # 날짜만 적힌 값은 그날 끝에 풀린다
            if now() < _dt:
                return f"재개일 전(resume_after: {_ra})"
        except Exception:
            pass
    _tid_cfq = str(meta.get("id") or "").strip()
    if _tid_cfq and (meta.get("files") or meta.get("target_file") or meta.get("target") or body):
        try:
            import core_file_queue as _cfq
            _qroot = Path(root) if root is not None else _cfq.ROOT
            _pf = _cfq.scan(_qroot)
            for _cr in _cfq.check_ticket(_pf, _tid_cfq):
                if not _cr.get("can_claim"):
                    _blk = ", ".join(_cr.get("blocked_by") or []) or f"대기{_cr.get('position')}번"
                    return f"대기 순서 차단({_cr['file']} 대기{_cr['position']}번 · 앞선 대기/점유: {_blk})"
        except Exception:
            pass
    return ""


def eligibility(path: Path, meta: dict, body: str) -> tuple[bool, str]:
    owner = (meta.get("owner") or "any").strip().lower()
    status = (meta.get("status") or "대기").strip()
    if path.name.startswith("muse_") or owner == "muse":
        return False, "뮤즈 전용 티켓"
    _qroot = path.parent.parent if path.parent.name in ("대기", "보조") else None
    _gate = _prep_gate_block(meta, body=body, root=_qroot)
    if _gate:
        return False, _gate
    if status in ("보류", "완료", "취소"):
        return False, f"상태={status}"
    # 2026-12-19 지우님 지시: 헤르메스는 선작업만. 실행·검수 본티켓 선점 차단.
    _stage0 = (meta.get("stage") or "").strip()
    _pre_marked = (str(meta.get("prework") or "").strip().lower() in ("1", "true", "yes")
                   or str(meta.get("lane") or "").strip().lower() in ("prework", "보조")
                   or "[선작업]" in str(meta.get("title") or ""))
    if _stage0 in ("실행", "검수"):
        return False, f"헤르메스 선작업 전용(stage={_stage0} 본티켓 차단)"
    if _stage0 != "선작업" and not _pre_marked:
        return False, "헤르메스 선작업 전용(선작업 표시 없음)"
    if (meta.get("needs_strong") or "").strip() == "1":
        return False, "강한 담당자 필요(2회 실패)"
    # 261217-09: needs_strong 표시가 빠져 있어도, 가짜 완료가 2회 이상 거절된
    # 티켓(quick_rejects>=2)은 자율 워커가 다시 잡지 않는다. 사람이 볼 몫이다.
    try:
        if int(str(meta.get("quick_rejects") or "0").strip().strip('"')) >= 2:
            return False, "가짜 완료 2회 거절 — 사람 결정 대기(자율 재선점 금지)"
    except Exception:
        pass
    if (meta.get("quick_reject_by") or "").strip().lower() == WHO:
        _raw = str(meta.get("quick_reject_at") or "").strip().strip('"')
        try:
            _dt = datetime.fromisoformat(_raw.replace("Z", "+00:00"))
            if _dt.tzinfo is None:
                _dt = _dt.replace(tzinfo=KST)
            if (now() - _dt).total_seconds() < 3600:
                return False, "1분 안 완료 거절 뒤 60분 재선점 금지(261215-27)"
        except Exception:
            return False, "1분 안 완료 거절 기록 있음 — 재선점 금지(261215-27)"
    # blocked_until(1시간 쿨다운)은 지우님 지시로 뺐다 — 쉬지 않고 바로 강한 담당자에게 넘긴다.
    tier = (meta.get("tier") or "").strip().lower()
    if tier == "heavy":
        return False, "tier=heavy (상위 에이전트 우선)"
    if owner == WHO:
        return True, "명시 지시(owner=hermes)"
    if tier == "light" and owner in ("keyring", "any", ""):
        return True, "가벼운 작업(tier=light) — 지원팀·엔비디아 즉시 처리"
    _nv_lane = int(os.environ.get("HERMES_WORKER_SLOT", "0") or 0) >= 20
    _stage = (meta.get("stage") or "").strip()
    _nv_model = os.environ.get("FREE_NVIDIA_MODEL", "")
    _rq = int(re.search(r"^requeue_count:\s*(\d+)", body, re.M).group(1)) if re.search(r"^requeue_count:\s*(\d+)", body, re.M) else (1 if "반납" in body[-600:] else 0)
    if _nv_lane and "lightning-30b" in _nv_model and (_rq >= 1 or tier == "heavy" or _stage == "검수"):
        return False, "30B 건너뜀(1회 이상 반납/검수/무거움 → 120B/550B 승격)"
    if _nv_lane and "120b" in _nv_model and _rq >= 2:
        return False, "120B 건너뜀(2회 반납 → 550B 울트라 승격)"
    if _nv_lane and _stage in ("검수", "선작업") and owner in ("keyring", "any", "", "nvidia_team"):
        if "nvidia_team" not in (meta.get("last_executor") or ""):
            return True, "1차 검수(stage=검수) — 엔비디아 타 모델 교차 검수"
    head = path.stem + " " + " ".join(body.split())[:400]
    action = path.stem + " " + PROHIBIT_RE.sub(" ", section(body, "할 일") or body[:800])
    if HEAVY_RE.search(action):
        return False, "무거운 유형(조판/코드/설치/연동) — 워커 범위 밖"
    if owner not in ("keyring", "any"):
        return False, f"타 에이전트(owner={owner})"
    age_min = ticket_age_seconds(path, meta) / 60
    if age_min < FAILOVER_MINUTES:
        return False, f"대기 {age_min:.0f}분 < {FAILOVER_MINUTES}분(키링 우선권)"
    _nv_lane = int(os.environ.get("HERMES_WORKER_SLOT", "0") or 0) >= 20
    _light_ok = _nv_lane and bool(re.search(r"정리|문서|보수|매핑|색인|표|대조|목록|가이드|규칙|점검|확인|보고|집계|통계|이름|라벨|안내|설명|조사|분석", head))
    if not SAFE_RE.search(head) and not _light_ok:
        return False, "안전 유형(요약·분류·OCR·검수) 아님"
    return True, f"시간 초과 폴백(대기 {age_min:.0f}분)"


CODE_TARGET_RE = re.compile(r"study\.html|music\.html|collab\.html|index\.html|server\.py|\b[\w\-]+\.js\b|\b[\w\-]+\.py\b", re.I)
DATA_TARGET_RE = re.compile(r"\.json\b|\.csv\b", re.I)
RESTORE_WORD_RE = re.compile(r"복원|파싱|추출|재생성|마이그레이션", re.I)
PATCH_WORD_RE = re.compile(r"업그레이드|개편|수리|수정|연결|제거|캐시|현황판|안전판|연동|패치|디자인|UI", re.I)



LANE_NAMES = ("llm_doc", "sandbox_patch", "ocr_excerpt", "flashcards")
DECLARED_LANE_RE = re.compile(r"^\s*(?:lane|kind|worker)\s*:\s*(llm_doc|sandbox_patch|ocr_excerpt|flashcards)\s*$",
                              re.I | re.M)
# 고치겠다는 뜻 -- 코드 대상 파일이 있어도 이 말이 없으면 패치 대상이 아니다.
CHANGE_RE = re.compile(r"고치|고쳐|수정|변경|바꾸|바꿔|만들|추가|제거|삭제|분기|라우팅|연결|연동|"
                       r"개편|수리|패치|업그레이드|최적화|고립|격리|분리", re.I)
# 코드 냄새 — 대상 파일이 없는데 본문이 코드 이야기면 문서 워커로 덮지 않는다.
CODE_WORD_RE = re.compile(r"코드|함수|버그|스크립트|패치|구현|라우팅|게이트|워커|분기", re.I)


def detect_lane(path: Path, meta: dict, body: str) -> str:
    """티켓 종류를 보고 길(lane)을 정한다.

    문서는 llm_doc, 코드는 sandbox_patch, OCR 은 ocr_excerpt, 카드는 flashcards.
    예전에는 PATCH_WORD_RE 까지 맞아야만 sandbox_patch 로 가서, '고치기'류 코드
    티켓이 전부 llm_doc 로 떨어졌다(요약문만 남기는 가짜 완료의 원인).
    """
    owner = (meta.get("owner") or "").strip().lower()
    text = path.stem + " " + body

    # 0) 티켓이 길을 직접 밝히면 그 길을 따른다 — 가장 확실한 신호.
    declared = (meta.get("lane") or meta.get("kind") or meta.get("worker") or "").strip().lower()
    if declared in LANE_NAMES:
        return declared
    m = DECLARED_LANE_RE.search(body)
    if m:
        return m.group(1).lower()

    code_target = CODE_TARGET_RE.search(text)

    # 1) 자료(.json/.csv)를 복원·파싱하는 티켓은 코드 패치가 아니다.
    #    코드 파일이 지정되지 않았으면 워커 몫이 아니다(AP028·AP007).
    if RESTORE_WORD_RE.search(text) and not code_target:
        return "unsupported"

    # 2) 코드 대상 파일이 지정된 티켓은 문서 워커로 보내지 않는다.
    #    단, 파일 이름만 스쳐 지나간 티켓(설명·조사)은 패치 대상이 아니다 --
    #    할 일 칸에 고치겠다는 뜻(CHANGE_RE)이 있어야 코드 길로 보낸다.
    if code_target:
        if owner not in (WHO, "any"):
            return "unsupported"
        action = PROHIBIT_RE.sub(" ", section(body, "할 일") or body[:800])
        if CHANGE_RE.search(action) or PATCH_WORD_RE.search(text):
            return "sandbox_patch"
        return "unsupported"

    head = path.stem + " " + " ".join(body.split())[:600]
    title = re.sub(r"^\d{2,3}[_\-]", "", path.stem)

    # 3) OCR 발췌·요약(대상이 명시된 것만). PDF 인덱스/추출은 무거워 제외.
    if OCR_RE.search(head) and re.search(r"발췌|요약|매칭", head):
        return "ocr_excerpt" if find_targets(path, body) else "unsupported"
    if OCR_RE.search(head) and re.search(r"인덱스|추출", head):
        return "unsupported"

    # 4) 카드(함정·암기·OX) 는 flashcards.
    if CARD_RE.search(head) and re.search(r"\d{2,3}", title):
        return "flashcards"

    # 5) 문서·요약·검수류는 llm_doc.
    if SAFE_RE.search(head):
        return "llm_doc"

    # 6) 코드 이야기인데 대상 파일이 없다 — 문서로 덮지 않고 강한 담당자에게 넘긴다.
    if CODE_WORD_RE.search(head):
        return "unsupported"

    return "llm_doc" if owner in (WHO, "any") else "unsupported"

def find_output(meta: dict, body: str) -> Path | None:
    vc = (meta.get("verify_cmd") or "").strip()
    if not vc:
        m = re.search(r"^verify_cmd\s*:\s*(.+)$", body, re.M)
        vc = m.group(1).strip().strip('"') if m else ""
    for pat in (r"test\s+-s\s+'([^']+)'", r"test\s+-s\s+(\S+)", r"-f\s+'([^']+)'"):
        m = re.search(pat, vc)
        if m:
            p = Path(m.group(1))
            # 261215-168: verify_cmd 안 경로라도 티켓 파일(대기/진행중/완료/보류/취소 …)이면
            #   산출물이 아니다. 증거 자료는 산출물로 허용한다.
            #   (261215-144: 헤르메스가 verify_cmd의 test -s 경로를 산출물로 잡아 티켓을 덮어썼다)
            _sp = str(p)
            if "백로그_큐" in _sp and "/증거/" not in _sp and "/증거" not in _sp.rsplit("/", 1)[0] + "/":
                return None
            return None if p.suffix in (".json", ".csv") else p
    sec = section(body, "산출물") or body
    m = re.search(r"(/(?:mnt|home)/[^\s'\"`,、]+\.(?:md|txt|json|csv))", sec)
    if not m:
        return None
    p = Path(m.group(1))
    # 261215-148: 백로그_큐 안 티켓 파일은 산출물이 아니다.
    #   (261215-144: 헤르메스 패치가 티켓 파일을 산출물로 잡아 앞머리·본문을 덮어썼다)
    if "백로그_큐" in str(p):
        return None
    # .json/.csv 는 자료 파일이지 문서 산출물이 아니다 — 문서 경로로 쓰면
    # 패치 길이가 요약문을 자료 파일에 덮어쓴다(AP028). 산출물 없음으로 둔다.
    return None if p.suffix in (".json", ".csv") else p


PATH_ROOTS = [Path("/mnt/nas_10tb/hermes"),
              Path("/mnt/nas_10tb/hermes/02_투자_자산"),
              Path("/mnt/nas_10tb/hermes/02_투자_자산/리서치"),
              Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직"),
              Path("/mnt/nas_10tb/hermes/04_에이전트_협업")]
_RESOLVE_CACHE: dict = {}


def resolve_token(tok: str) -> Path | None:
    tok = tok.strip().strip("`'\"()[]")
    if not tok:
        return None
    hit = _RESOLVE_CACHE.get(tok, "__miss__")
    if hit != "__miss__":
        return hit
    p = None
    if tok.startswith("~"):
        # HOME 미설정(systemd 유닛 등)이어도 워커가 죽지 않게 고정 홈으로 대체
        try:
            cand = Path(tok).expanduser()
        except RuntimeError:
            cand = Path("/home/fred9303") / tok.lstrip("~").lstrip("/")
        p = cand if cand.exists() else None
    elif tok.startswith("/"):
        cand = Path(tok)
        p = cand if cand.exists() else None
    else:
        for root in PATH_ROOTS:
            cand = root / tok
            if cand.exists():
                p = cand
                break
    _RESOLVE_CACHE[tok] = p
    return p


def _scan_folder(d: Path, lane: str, limit: int = 4) -> list[Path]:
    """지정 폴더에서 참고 .md 를 고른다. 관련 키워드 파일을 우선하고, 없으면 최신순."""
    try:
        cands = [p for p in d.glob("*.md") if p.is_file() and p.stat().st_size > 500]
    except OSError:
        return []
    if not cands:
        return []
    kw = r"OX|역학|함정|암기|단위|기계|법령|공식" if lane in ("flashcards", "llm_doc") else r"."
    preferred = [p for p in cands if re.search(kw, p.name)]
    pool = preferred or sorted(cands, key=lambda p: -p.stat().st_mtime)
    return sorted(pool, key=lambda p: -p.stat().st_mtime)[:limit]


def find_inputs(body: str, lane: str) -> list[Path]:
    """티켓 본문에서 입력 파일·폴더를 뽑는다. 폴더는 라인에 맞춰 .md 로 펼친다."""
    files: list[Path] = []
    dirs: list[Path] = []
    seen: set[str] = set()

    # 1) 확장자 있는 파일 토큰 (절대·상대·~)
    for tok in re.findall(r"(?:~|/)?[\w가-힣@%\-./]+\.(?:md|txt|json|csv|pdf)", body):
        p = resolve_token(tok)
        if p and p.is_file() and str(p) not in seen:
            seen.add(str(p))
            files.append(p)
        if len(files) >= 8:
            break
    # 2) 폴더 토큰
    for tok in re.findall(r"(/mnt/[^\s`'\"(),、]+/)", body):
        p = resolve_token(tok)
        if p and p.is_dir() and str(p) not in seen:
            seen.add(str(p))
            dirs.append(p)

    # 2b) 경로 없이 이름만 적힌 알려진 폴더 (제목에 `02_투자_자산`처럼 적히는 경우)
    for name, p in KNOWN_DIRS.items():
        if name in body and p.is_dir() and str(p) not in seen:
            seen.add(str(p))
            dirs.append(p)

    if lane == "ocr_excerpt":
        # OCR 발췌는 폴더를 그대로 넘겨 재귀 스캔해야 한다.
        return (files + dirs)[:8]

    # 문서·카드는 폴더를 실제 .md 로 펼친다(티켓이 폴더만 알려준 경우 대비).
    out = list(files)
    for d in dirs[:3]:
        for p in _scan_folder(d, lane):
            if str(p) not in seen:
                seen.add(str(p))
                out.append(p)
    if not out and lane == "flashcards":
        base = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
        out = _scan_folder(base, lane) if base.is_dir() else []
    if not out and lane == "llm_doc" and dirs:
        out = [p for p in _scan_folder(dirs[0], lane)][:3]
    return [p for p in out if p.is_file()][:8]


def find_targets(path: Path, body: str) -> list[str]:
    """6종목 같은 대상 목록 — 제목 괄호 안 '·' 목록 또는 알려진 티커."""
    for chunk in (path.stem, re.search(r"^#[^\n]*", body, re.M).group(0) if re.search(r"^#", body, re.M) else ""):
        m = re.search(r"[\(（]([^\)）]{4,120})[\)）]", chunk)
        if m and ("·" in m.group(1) or "," in m.group(1)):
            parts = [x.strip() for x in re.split(r"[·,]", m.group(1)) if x.strip()]
            if len(parts) >= 2:
                return parts
    found = [k for k in TICKER_ALIASES if any(a in body or a in path.stem for a in TICKER_ALIASES[k])]
    return found


def item_count_wanted(path: Path, body: str) -> int:
    head = path.stem + " " + (re.search(r"^#[^\n]*", body, re.M).group(0) if re.search(r"^#", body, re.M) else "")
    for pat in (r"TOP\s*(\d+)", r"(\d+)\s*(?:선|제|개|가지|장)"):
        m = re.search(pat, head)
        if m:
            n = int(m.group(1))
            if 5 <= n <= 200:
                return n
    return 30


# ---------------------------------------------------------------- 선점/마감
def claim(qb, path: Path, meta: dict, body: str) -> Path | None:
    # 2026-12-19 지우님 지시: 이동 직전에도 선작업만 허용(우회 차단)
    _st = (meta.get("stage") or "").strip()
    _pre = (str(meta.get("prework") or "").strip().lower() in ("1", "true", "yes")
            or str(meta.get("lane") or "").strip().lower() in ("prework", "보조")
            or "[선작업]" in str(meta.get("title") or ""))
    if _st in ("실행", "검수") or (_st != "선작업" and not _pre):
        log(f"[claim] 헤르메스 선작업 전용 차단: {path.name} stage={_st or '없음'}", "warn")
        return None
    _gate = _prep_gate_block(meta, body=body, root=getattr(qb, "ROOT", None))
    if _gate:
        log(f"[claim] 게이트 차단({path.name}): {_gate[:140]}", "warn")
        return None
    dest_dir = qb.ROOT / "진행중" / WHO
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / path.name
    if dest.exists():
        log(f"[claim] 이미 진행중/hermes/{path.name} 존재 → 건너뜀", "warn")
        return None
    if not path.exists():
        log(f"[claim] 원본이 사라졌습니다(다른 에이전트 선점): {path.name}", "warn")
        return None
    try:
        os.rename(path, dest)          # 같은 FS, 원자적 이동 = 잠금
    except OSError as exc:
        log(f"[claim] 이동 실패({path.name}): {exc}", "warn")
        return None
    meta2, body2 = qb.parse(dest)
    qb.write_fm(dest, meta2, body2, {"status": "진행중", "claimed_by": WHO, "claimed_at": iso()})
    qb.append_log(dest, f"{WHO}: 대기 → 진행중 선점 (hermes_backlog_worker)")
    post_event({"source": WHO, "to": "pickle",
                "task": f"[{meta.get('id', '?')}] 착수: {path.stem}",
                "status": "running",
                "summary": f"자율 워커가 선점: 진행중/hermes/{path.name}"})
    return dest


def release(qb, dest: Path, reason: str) -> None:
    """시간 예산 초과 등 — 보류가 아니라 대기/로 되돌려 다음 주기에 이어간다."""
    meta, body = qb.parse(dest)
    qb.append_log(dest, f"{WHO}: 대기 복귀 — {reason}")
    qb.write_fm(dest, meta, qb.parse(dest)[1], {"status": "대기"})
    target = (qb.ROOT / ("보조" if getattr(qb, "is_prework_meta", lambda m: False)(meta) else "대기")) / dest.name
    try:
        __import__('queue_transition').move_and_mirror(dest, target)
    except Exception as exc:
        log(f"[release] 이동 실패: {exc}", "error")
        return
    post_event({"source": WHO, "to": "pickle",
                "task": f"[{meta.get('id', '?')}] 다음 주기로 이월: {dest.stem}",
                "status": "queued", "summary": reason[:500]})


def give_up(qb, dest: Path, meta: dict, reason: str) -> None:
    """이건 내 담당이 아니다 — 점유를 즉시 풀고 대기로 돌려 다음 작업을 시작한다.
    (지우님 지시 2026-12-11 22:00: 포기 판단 가능. 쉬는 시간 없음, 바로 강한 담당자에게.)"""
    tid = meta.get("id") or dest.stem.split("_")[0]
    try:
        m2, b2 = qb.parse(dest)
        qb.write_fm(dest, m2, b2, {"needs_strong": "1"})
        qb.append_log(dest, f"{WHO}: 포기 — {reason} (강한 담당자 필요)")
    except Exception as exc:
        log(f"[give_up] 표시 기록 실패: {exc}", "warn")
    release(qb, dest, reason)
    log(f"[give_up] {tid} 점유 해제 → 대기 (강한 담당자 필요): {reason[:160]}")


def recover_stale_claims(qb, stale_min: int = 10) -> list[str]:
    """진행중/hermes/ 에 남은 채 주기가 죽은 티켓(TimeoutStartSec·SIGKILL 등)을 대기로 되돌린다."""
    base = qb.ROOT / "진행중" / WHO
    if not base.is_dir():
        return []
    back = []
    for p in sorted(base.glob("*.md")):
        try:
            meta, body = qb.parse(p)
        except Exception:
            continue
        eff_stale_min = max(stale_min, 1440) if getattr(qb, "is_long_task", None) and qb.is_long_task(meta, body) else stale_min
        last_act = qb.effective_last_progress(p, meta, body) if getattr(qb, "effective_last_progress", None) else p.stat().st_mtime
        age_min = (time.time() - last_act) / 60  # 진행 기록(mtime + /events) 기준
        if age_min < eff_stale_min:
            continue
        qb.append_log(p, f"{WHO}: {age_min:.0f}분째 방치 → 대기로 복구(주기 중단 감지)")
        meta, body = qb.parse(p)
        qb.write_fm(p, meta, body, {"status": "대기"})
        try:
            _lane = "보조" if getattr(qb, "is_prework_meta", lambda m: False)(meta) else "대기"
            (qb.ROOT / _lane).mkdir(parents=True, exist_ok=True)
            __import__('queue_transition').move_and_mirror(p, qb.ROOT / _lane / p.name)
        except Exception as exc:
            log(f"[recover] 이동 실패: {exc}", "warn")
            continue
        back.append(meta.get("id", p.stem))
        post_event({"source": WHO, "to": "pickle",
                    "task": f"[{meta.get('id', '?')}] 잔류 선점 복구: {p.stem}",
                    "status": "queued",
                    "summary": f"진행중/hermes 에 {age_min:.0f}분 방치된 티켓을 대기/로 되돌렸습니다(주기 중단 감지)"})
    if back:
        log(f"[recover] 잔류 선점 복구: {back}")
    return back


def run_qb(args: list[str], timeout: int = 300) -> tuple[int, str]:
    cmd = [sys.executable, str(QB_PATH)] + args
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return 124, f"queue_board 시간 초과({timeout}s)"
    except Exception as exc:
        return 125, f"queue_board 실행 실패: {exc}"


_LAST_SKIPS: list[dict] = []


def last_skips() -> list[dict]:
    """직전 스캔에서 '안 가져간 티켓과 그 이유' (261213-33)."""
    return _LAST_SKIPS


def pick_candidates(qb, args) -> list[tuple[Path, dict, str, str]]:
    global _LAST_SKIPS
    out = []
    skips = []
    for p in qb.pending_files(qb.ROOT):
        try:
            meta, body = qb.parse(p)
        except Exception as exc:
            log(f"[scan] {p.name} 파싱 실패: {exc}", "warn")
            continue
        if args.ticket and (meta.get("id", "").upper() != args.ticket.upper()
                            and not p.name.upper().startswith(args.ticket.upper() + "_")):
            continue
        ok, why = eligibility(p, meta, body)
        lane = detect_lane(p, meta, body)
        if ok and lane == "unsupported":
            # 워커에 맞는 길이 없는 티켓은 억지로 코드 길로 보내지 않는다
            # (AP007: OCR 요약이 sandbox_patch 로 가서 같은 실패를 2번 반복함).
            # 강한 담당자(키링·뮤즈·피클)가 claim 으로 가져가게 둔다.
            ok, why = False, "처리 라인 없음(워커 범위 밖 — 강한 담당자 필요)"
        if ok and find_output(meta, body) is None:
            _is_nv_light = int(os.environ.get("HERMES_WORKER_SLOT", "0") or 0) >= 20 and ((meta.get("tier") or "").strip().lower() == "light" or "선작업" in p.name)
            if (meta.get("owner") or "").strip().lower() != WHO and not _is_nv_light:
                ok, why = False, "산출물 경로 미확인(키링 몫으로 남김)"
        if args.dry_run:
            print(f"  {'OK ' if ok else '-- '} [{str(meta.get('id', '?')):>5}] {p.name}")
            print(f"        owner={meta.get('owner', '?')} pri={meta.get('priority', '?')} "
                  f"age={ticket_age_seconds(p, meta) / 60:.0f}m → {why}")
            if ok:
                outp = find_output(meta, body)
                ins = find_inputs(body + "\n" + p.stem, lane)
                print(f"        lane={lane} · 출력={outp} · 입력 {len(ins)}건")
                out.append((p, meta, body, lane))
            continue
        if ok:
            out.append((p, meta, body, lane))
        else:
            skips.append({"id": str(meta.get("id", "")), "file": p.name,
                          "owner": (meta.get("owner") or "any").lower(),
                          "priority": str(meta.get("priority") or meta.get("prio") or ""),
                          "why": why})
    if not args.dry_run:
        _LAST_SKIPS = skips
        # 261219-S09: 같은 prio 안에서 직전 완료 project와 같은 티켓을 먼저 집는다
        try:
            _lp = qb.last_project_of(WHO) if hasattr(qb, "last_project_of") else ""
        except Exception:
            _lp = ""
        _lp_n = re.sub(r"\s+", "", str(_lp or "")).strip().lower()

        def _sticky_rank(meta):
            if not _lp_n:
                return 1
            mp = re.sub(r"\s+", "", str(meta.get("project") or "")).strip().lower()
            return 0 if mp and mp == _lp_n else 1

        def keyf(item):
            try:
                pr = int(re.sub(r"\D", "", str(item[1].get("priority", "99"))) or 99)
            except Exception:
                pr = 99
            explicit = 0 if (item[1].get("owner") or "").lower() == WHO else 1
            return (explicit, pr, _sticky_rank(item[1]), item[0].name)
        out.sort(key=keyf)
    return out

