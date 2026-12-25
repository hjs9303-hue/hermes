#!/usr/bin/env python3
"""dep_unlock — ready/보류 해제 트리거 (무토큰, 2026-12-21 갈래B 수리).

하는 일 (폴더가 정본):
1) 대기 ready=false 중 선행(depends_on·사유 속 번호)이 완료/취소됐거나
   재개시각이 지난 건 → ready=true, 낡은 차단 칸 정리.
   blocked_reason이 남아 있어도 위 조건이면 해제한다(사람 결정·선점금지·
   미완 선행·별도 잠금은 제외). 강등할 때는 blocked_reason에 사유를 남긴다.
2) 대기 ready=true 인데 실제 차단(결정·사람답·선행 미완·재개일 전·
   부모 총괄 사유)이 남아 있는 건 → ready=false 로 바로잡음(거짓 ready 제거).
   단 대기상한_자동·파일잠금 같은 낡은 표시는 지우고 ready 유지.
3) 보류 중 선행 완료/대기상한 만료이고 사람 결정이 아닌 건 →
   대기 상한(50) 여유만큼 prio 순으로 대기로 승격(ready=true).
JSON 형식 depends_on(["261220-PAIN1"])도 읽는다. 삭제 없음, 백업 후 수정.
사용법: dep_unlock.py [--dry-run]
"""
import datetime, json, os, pathlib, re, shutil, sys

# ---- BEGIN PATCH: archive-walk filter (prop905, 2026-12-25 pickle_4 depfix) ----
# 근본 수리: `import os as _os_original` 는 같은 os 모듈 별칭이라 os.walk 를 덮어쓰면
# _os_original.walk 도 자기 자신이 되어 무한 재귀(RecursionError)가 났다.
# 원래 함수를 함수 값으로 먼저 붙잡고, 방문 집합(seen)으로 디렉터리 순환(링크 루프)까지 막는다.
# 롤백: DEP_UNLOCK_WALK_GUARD=0 (방문집합만 끔) · 완전 원복은 dep_unlock.py.bak_depfix
_OS_WALK_ORIGINAL = os.walk
_DEP_WALK_GUARD = os.environ.get("DEP_UNLOCK_WALK_GUARD", "1") != "0"


def _os_walk_filtered(top, *args, **kwargs):
    seen = set()
    for root, dirs, files in _OS_WALK_ORIGINAL(top, *args, **kwargs):
        # Exclude archive-merged and generic archive folders
        dirs[:] = [d for d in dirs if not (d.startswith('아카이브_통합됨') or d.startswith('_archive_'))]
        if _DEP_WALK_GUARD:
            try:
                _st = os.stat(root)
                _key = (_st.st_dev, _st.st_ino)
            except OSError:
                _key = None
            if _key is not None:
                if _key in seen:
                    dirs[:] = []
                    continue
                seen.add(_key)
        yield root, dirs, files


os.walk = _os_walk_filtered
# ---- END PATCH ----


ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
if not ROOT.exists():
    ROOT = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
BAK = ROOT / "_티켓백업" / "dep_unlock"
WAIT_CAP = 45  # 기록용 상한값. 2026-12-22 C 잠금 폐지로 해제/승격을 막지 않는다(입구+순서로만 유지)
# 261221-AUTO-HEAL1: 파일 비겹침 자동 판별 (0 이면 즉시 OFF)
AUTO_HEAL_V1 = int(os.environ.get("AUTO_HEAL_V1", "1") or 1)
# 261223-CORE-045: blocked_by 선행대기 자동 해제 (0 이면 OFF)
ETA_DEP_V1 = int(os.environ.get("ETA_DEP_V1", "1") or 1)
OVERLAP_HINTS = ("파일 겹침", "동일 파일 충돌", "파일 잠금")
OVERLAP_RE = re.compile(r"겹침|동일 파일 충돌|파일 잠금|파일 충돌")
OVERLAP_EXCLUDE = ("기능 겹침", "중복", "같은 일", "이미 진행")
STRONG_HUMAN_HINTS = ("지우님 결정", "지우님 승인", "사람 승인", "승인이 필요",
                      "결정이 필요", "통합됨", "따로 처리하지 말")
HUMAN_HINTS = ("지우님 결정", "지우님 승인", "총괄팀 결정", "승인이 필요",
               "결정이 필요", "승인 필요", "결정 필요", "사람 승인", "부모 총괄", "부모 우산",
               "선점 금지", "실행 금지", "통합됨", "따로 처리하지 말")
TID_RE = re.compile(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")  # 2026-12-22 B(a): 3단 이상 번호 절단 방지
# 261221-AUTO-HEAL1: 본문·진행기록의 "선행 261221-XXX" 표기도 선행으로 읽는다
BODY_DEP_RE = re.compile(r"(?!.*).")  # [261225-fix] 본문 오탐 강등 차단


def meta(p, body=False):
    try:
        raw = p.read_text(encoding="utf-8", errors="ignore")[:30000 if body else 8000]
        t = raw[:8000]
    except OSError:
        return {}
    m, pos = {}, 0
    for _ in range(4):
        if not t[pos:].startswith("---"):
            break
        end = t.find("\n---", pos + 3)
        block = t[pos + 3:end] if end > 0 else t[pos + 3:]
        for line in block.splitlines():
            mm = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*"?([^"\n]*)"?\s*$', line)
            if mm and mm.group(1) not in m:
                m[mm.group(1)] = mm.group(2).strip()
        if end < 0:
            break
        pos = end + 4
        while pos < len(t) and t[pos] in "\r\n":
            pos += 1
    if body and AUTO_HEAL_V1:
        m["_body_deps"] = " ".join(dict.fromkeys(BODY_DEP_RE.findall(raw)))
    return m


def dep_ids(raw):
    return [x for x in TID_RE.findall(str(raw or ""))
            if x.lower() not in ("none", "null")]


def is_ticket(p):
    return p.is_file() and p.suffix == ".md" and ".bak" not in p.name \
        and not p.name.startswith(".")


def folder_files(folder):
    d = ROOT / folder
    if not d.exists():
        return []
    if folder == "진행중":
        return sorted(p for sub in d.iterdir()
                      if sub.is_dir() and not sub.name.startswith("_")
                      for p in sub.glob("*.md") if is_ticket(p))
    if folder == "완료":
        return sorted(p for p in d.rglob("*.md") if is_ticket(p))
    if folder == "보류" and ETA_DEP_V1:
        files = [p for p in d.glob("*.md") if is_ticket(p)]
        dep_sub = d / "선행대기"
        if dep_sub.is_dir():
            files.extend(p for p in dep_sub.glob("*.md") if is_ticket(p))
        return sorted(files)
    return sorted(p for p in d.glob("*.md") if is_ticket(p))


def files_of(m):
    raw = str(m.get("files") or "").strip().strip("[]")
    out = []
    for x in re.split(r"[,\n]", raw):
        x = x.strip().strip("\"'")
        if x and x not in out:
            out.append(x)
    return out


def _nfile(x):
    return re.sub(r"^\./", "", str(x).replace("\\", "/").strip())


def _busy_files():
    busy = []
    for p in folder_files("진행중"):
        for f in files_of(meta(p)):
            if f not in busy:
                busy.append(f)
    return busy


def files_clash(mine, busy):
    ms = {_nfile(x) for x in mine}
    mb = {_nfile(x).split("/")[-1] for x in mine}
    bs = {_nfile(x) for x in busy}
    bb = {_nfile(x).split("/")[-1] for x in busy}
    return bool((ms & bs) or (mb & bb))


def _overlap_free(m, busy):
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    if not OVERLAP_RE.search(reason):
        return False
    if any(x in reason for x in OVERLAP_EXCLUDE):
        return False
    mine = files_of(m)
    if not mine:
        return False
    return not files_clash(mine, busy)


def _strong_human(m):
    if truthy(m.get("wait_human")):
        return True
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    return any(h in reason for h in STRONG_HUMAN_HINTS)


def _index_files(folder):
    """build_index 전용: 보류 하위 폴더(입구우회·선행대기 등)까지 포함해 id 를 본다.

    2026-12-23 keyring_2: folder_files("보류") 는 최상위 + 선행대기만 읽는다.
    그래서 보류/입구우회·보류_중복정리 에 있는 티켓 id 가 index 에 없어
    '선행 미완료'로 오판됐다(261221-HOLD-GUARD1 등).
    """
    if folder == "보류":
        d = ROOT / "보류"
        if not d.exists():
            return []
        return sorted(p for p in d.rglob("*.md") if is_ticket(p))
    return folder_files(folder)


# 2026-12-25 keyring_4: 아카이브로 내려간 티켓(통합·정리)도 완료로 센다.
#   안 그러면 그 티켓을 선행으로 건 대기 티켓이 '선행 미완료'로 영구 잠긴다(대기 16건 실측).
ARCHIVE_DIRS = ("아카이브_통합됨", "_archive_261225_cleanup", "_archive_dup_261225", "_archive_stale_261225", "아카이브", "아카이브_보류정리", "완료_아카이브", "_아카이브")


def _archived_ids():
    out = {}
    for name in ARCHIVE_DIRS:
        d = ROOT / name
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if not is_ticket(p):
                continue
            tid = meta(p).get("id", "")
            if tid:
                out.setdefault(tid.upper(), set()).add(name)
    return out


def build_index():
    index = {}
    for folder in ("대기", "진행중", "보류", "제안함", "완료", "취소"):
        for p in _index_files(folder):
            tid = meta(p).get("id", "")
            if tid:
                index.setdefault(tid.upper(), set()).add(folder)
    for tid, dirs in _archived_ids().items():
        index.setdefault(tid, set()).add("완료")
    return index


def _drop_prefix_ghosts(ids):
    """2026-12-22 (261221-MW-P1-01): 사유 글에 인용된 **상위 접두 번호**를 선행에서 버린다.

    사유에 "3단 번호를 261221-MW-P0으로 잘라" 처럼 잘린 번호가 인용되면 그 번호는
    어떤 티켓의 id 도 아니라 index 조회가 영원히 비어 ready=false 로 자기 재차단한다.
    같은 집합 안에서 다른 번호의 접두사인 번호는 '설명 속 인용'으로 보고 제외한다.
    서로 접두사가 아닌 진짜 선행은 그대로 둔다.
    """
    uniq = list(dict.fromkeys(ids))
    out = []
    for d in uniq:
        u = d.upper()
        if any(o.upper() != u and o.upper().startswith(u + "-") for o in uniq):
            continue  # 더 긴 진짜 번호가 있으니 이건 잘린 인용
        out.append(d)
    return out


def deps_of(m):
    deps = dep_ids(m.get("depends_on")) + dep_ids(m.get("waiting_for"))
    if ETA_DEP_V1:
        deps += dep_ids(m.get("blocked_by"))
    mentioned = (dep_ids(m.get("blocked_reason")) + dep_ids(m.get("hold_reason"))
                 + dep_ids(m.get("_body_deps")))
    own = str(m.get("id") or "").upper()
    return _drop_prefix_ghosts([d for d in dict.fromkeys(deps + mentioned) if d.upper() != own])


def _declared_dep_ids(m):
    """사람이 먼저 적은 선행 칸(depends_on·waiting_for·blocked_by)의 번호."""
    out = dep_ids(m.get("depends_on")) + dep_ids(m.get("waiting_for"))
    if ETA_DEP_V1:
        out += dep_ids(m.get("blocked_by"))
    return {d.upper() for d in out}


_KNOWN_IDS_CACHE = None


def _known_ids_anywhere():
    """큐 트리 어디에라도 그 번호의 티켓 파일이 있는지 (보류_중복정리·아카이브 포함).

    파일 이름에 번호가 들어 있으면 있다고 본다(티켓 파일은 이름에 id 를 쓴다).
    비싼 전수 스캔이라 한 번만 돌고 기억한다.
    """
    global _KNOWN_IDS_CACHE
    if _KNOWN_IDS_CACHE is not None:
        return _KNOWN_IDS_CACHE
    names = []
    try:
        for dp, dn, fn in os.walk(ROOT):
            if "_티켓백업" in dp or "__pycache__" in dp or "/_backups" in dp or dp.rstrip("/").endswith("_backups"):
                continue
            for f in fn:
                if f.endswith(".md"):
                    names.append(f.upper())
    except OSError:
        pass
    _KNOWN_IDS_CACHE = names
    return names


def _exists_anywhere(dep):
    u = dep.upper()
    pat = re.compile(r"(?<![0-9A-Z])" + re.escape(u) + r"(?![0-9A-Z])")
    for n in _known_ids_anywhere():
        if pat.search(n):
            return True
    return False


def deps_done(m, index):
    """(선행 있음, 전부 완료/취소인가, 미완 목록)

    2026-12-23 keyring_2: 사유 글(blocked_reason·hold_reason·본문)에서만 긁힌 번호가
    큐 어디에도 없는 id 면 '유령 선행'이다. 예: '3회 반납 초과 — 대기열 자동 복귀 중단(261213-35)'
    의 261213-35 는 격리 결정에 붙던 번호로, 티켓 id 가 아니다. 이런 번호를 선행으로 읽으면
    index 조회가 영원히 비어 ready=false 로 스스로를 영구 차단한다(261221-MD0066A 등).
    선언 칸(depends_on·waiting_for·blocked_by)에 적은 번호와, 큐 어디든 파일이 남아 있는 번호는
    그대로 둔다(보류_중복정리 등 폴더 밖 정리함에 있어도 실물이 있는 것으로 본다).
    """
    deps = deps_of(m)
    declared = _declared_dep_ids(m)
    kept = []
    for d in deps:
        u = d.upper()
        if u in index or any(k.startswith(u + "-") for k in index):
            kept.append(d)
        elif _exists_anywhere(d):
            kept.append(d)  # 실물이 있는 번호는 그대로
        elif u in declared:
            # 2026-12-25 q153: 선언 칸(depends_on)에만 있고 큐 트리 어디에도 실물 파일이 없는 번호는
            # 유령 선행 → 영구 잠금 원인이므로 버린다(백업 사본 _backups 도 실물로 치지 않음).
            continue
        # 그 밖: 사유 글에만 인용된, 큐에 없는 번호 → 유령이므로 버린다
    deps = kept
    unmet = [d for d in deps
             if not (index.get(d.upper(), set()) & {"완료", "취소"})]
    return bool(deps), not unmet, unmet


def resume_passed(m, now):
    raw = str(m.get("resume_after") or "").strip()
    if not raw:
        return True
    s = raw.replace(" ", "T", 1) if re.match(r"^\d{4}-\d{2}-\d{2} \d", raw) else raw
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10] <= now.date().isoformat()
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    if len(raw) <= 10:
        return dt.date() <= now.date()
    return dt <= now


def truthy(v):
    return str(v or "").strip().lower() in ("1", "true", "yes", "y")


def human_blocked(m):
    # decision_owner는 보류 세 칸 기본값(총괄팀)이라 단독으로는 사람 결정이 아니다.
    # 실제 결정 대기는 wait_human/decision_waiting 또는 사유 문구로만 판정한다.
    if truthy(m.get("wait_human")) or truthy(m.get("decision_waiting")):
        return True
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    return any(h in reason for h in HUMAN_HINTS)


def stale_reason(v):
    v = str(v or "").strip()
    return (not v or v.startswith("대기상한_자동") or v.startswith("자동 격리")
            or v.startswith("동일 파일 충돌") or v.startswith("파일 잠금")
            or v.startswith("부하 비정상") or v.lower().startswith("approved"))


def set_fm(t, key, val):
    line = f'{key}: "{val}"'
    if re.search(rf"(?m)^{key}:.*$", t):
        return re.sub(rf"(?m)^{key}:.*$", line, t, count=1)
    if t.startswith("---\n"):
        return t.replace("---\n", "---\n" + line + "\n", 1)
    return line + "\n" + t


def backup(p, stamp):
    d = BAK / stamp
    d.mkdir(parents=True, exist_ok=True)
    dst = d / p.name
    if dst.exists():
        dst = d / (p.stem + "." + datetime.datetime.now().strftime("%H%M%S") + p.suffix)
    shutil.copy2(p, dst)


def clear_blockers(t, m):
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold",
              "blocked_by", "claimed_by", "claimed_at", "resume_after",
              "decision_owner", "hold_decider", "wait_human",
              "cap_hold_count", "cap_held_at"):
        if str(m.get(k) or "").strip():
            t = set_fm(t, k, "")
    return t


def main():
    dry = "--dry-run" in sys.argv[1:]
    now = datetime.datetime.now()
    stamp = now.strftime("%Y%m%d")
    index = build_index()
    busy = _busy_files() if AUTO_HEAL_V1 else []
    unlocked, demoted, promoted, kept = [], [], [], []
    overlap_unblocked = []

    # 1·2) 대기 ready 정합 (해제는 할 일 상한 안에서만)
    ready_n = sum(1 for p in folder_files("대기")
                  if str(meta(p).get("ready") or "").strip().lower() != "false")
    for p in folder_files("대기"):
        m = meta(p, body=True)
        if not m.get("id"):
            continue
        ready = str(m.get("ready") or "").strip().lower()
        has_deps, done, unmet = deps_done(m, index)
        passed = resume_passed(m, now)
        overlap_free = AUTO_HEAL_V1 and _overlap_free(m, busy)
        blockers = []
        for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by"):
            v = str(m.get(k) or "").strip()
            if not v or stale_reason(v):
                continue
            # 2026-12-25 q153: 선행이 모두 해소(완료·취소·아카이브·유령)된 "선행 미완료" 사유는 낡은 표시로 본다.
            if k == "blocked_reason" and v.startswith("선행 미완료") and not (has_deps and not done):
                continue
            if k == "blocked_by" and ETA_DEP_V1:
                _left = re.sub(r'[\[\]"\'\s,;]+', '', TID_RE.sub('', v))
                if not _left and dep_ids(v):
                    continue
            if overlap_free and any(x in v for x in OVERLAP_HINTS):
                continue
            blockers.append(k)
        stale = [k for k in ("blocked_reason", "hold_reason", "gate_reason",
                             "hq_hold")
                 if str(m.get(k) or "").strip() and stale_reason(m.get(k))]
        if overlap_free:
            stale += [k for k in ("blocked_reason", "hold_reason", "gate_reason")
                      if any(x in str(m.get(k) or "") for x in OVERLAP_HINTS) and k not in stale]
        if ready == "false":
            auto = stale and not blockers
            # 2026-12-22 B(c): blocked_reason이 남아 있어도 선행 완료 또는
            # 재개시각 경과면 자동 해제한다. 단 사람 결정·선점금지
            # (human_blocked), 미완 선행, gate/hq/blocked_by 별도 잠금,
            # 아직 겹치는 파일 사유는 그대로 막는다.
            _has_resume = bool(str(m.get("resume_after") or "").strip())
            _hard = [k for k in blockers
                     if k in ("gate_reason", "hq_hold", "blocked_by")]
            _reason_text = " ".join(str(m.get(k) or "") for k in blockers)
            _overlap_still = (any(x in _reason_text for x in OVERLAP_HINTS)
                              and not overlap_free)
            _dep_time_released = (
                not _hard and not _overlap_still
                and ((has_deps and done)
                     or (_has_resume and passed
                         and not (has_deps and not done))))
            # 사유 칸이 전부 빈 ready=false(옛 상한잠금 잔재)도 해제한다.
            if (passed and not human_blocked(m)
                    and ((not blockers and not (has_deps and not done))
                         or _dep_time_released)):
                # 상한 초과여도 잠그지 않는다(C). 순서는 점수로만 정한다.
                ready_n += 1
                unlocked.append(m["id"])
                if not dry:
                    backup(p, stamp)
                    t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
                    t = set_fm(t, "ready", "true")
                    t = set_fm(t, "status", "대기")
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 선행 완료/낡은 차단 "
                          f"확인해 ready 해제 (deps={deps_of(m)})\n")
                    p.write_text(t, encoding="utf-8")
            elif not dry and (unmet or not passed or human_blocked(m) or blockers)                     and (not str(m.get("blocked_reason") or "").strip()
                         or stale_reason(m.get("blocked_reason"))):
                # B(b) 확장: 이미 ready=false인데 사유 칸이 빈 차단(본문 선행 등)도
                # blocked_reason에 기록해 사유없는 차단을 남기지 않는다.
                _why = []
                if unmet:
                    _why.append("선행 미완료: " + ",".join(unmet))
                if not passed:
                    _why.append("재개시각 대기: " + str(m.get("resume_after") or ""))
                if human_blocked(m):
                    _why.append("사람 승인/결정 대기")
                if blockers:
                    _why.append("차단 사유 잔존: " + ",".join(blockers))
                backup(p, stamp)
                t = p.read_text(encoding="utf-8", errors="ignore")
                t = set_fm(t, "blocked_reason", "; ".join(_why).replace(chr(34), chr(39)))
                t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 차단 사유 기록 "
                      f"({chr(59).join(_why)})\n")
                p.write_text(t, encoding="utf-8")
            continue
        if ready == "true":
            real_block = bool(blockers) or human_blocked(m) or not passed \
                or (has_deps and not done)
            if real_block:
                demoted.append(m["id"])
                # 2026-12-22 B(b): 강등 사유를 blocked_reason에 남긴다.
                # 기존 의미 있는 사유는 보존하고, 비었거나 낡은 표시만 교체.
                _why = []
                if has_deps and not done:
                    _why.append("선행 미완료: " + ",".join(unmet))
                if not passed:
                    _why.append("재개시각 대기: " + str(m.get("resume_after") or ""))
                if human_blocked(m):
                    _why.append("사람 승인/결정 대기")
                if blockers:
                    _why.append("차단 사유 잔존: " + ",".join(blockers))
                _demote_reason = "; ".join(_why) or "차단 사유 잔존"
                if not dry:
                    backup(p, stamp)
                    t = p.read_text(encoding="utf-8", errors="ignore")
                    t = set_fm(t, "ready", "false")
                    if (not str(m.get("blocked_reason") or "").strip()
                            or stale_reason(m.get("blocked_reason"))):
                        t = set_fm(t, "blocked_reason",
                                   _demote_reason.replace('"', "'"))
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 차단 사유 잔존이라 "
                          f"ready=false 로 바로잡음 (사유={_demote_reason} "
                          f"blockers={blockers} unmet={unmet} "
                          f"resume_passed={passed})\n")
                    p.write_text(t, encoding="utf-8")
            elif stale:
                if not dry:
                    backup(p, stamp)
                    t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 낡은 차단 표시 "
                          f"정리 {stale} (ready 유지)\n")
                    p.write_text(t, encoding="utf-8")
                unlocked.append(m["id"] + "(표시정리)")

    # 3) 보류 승격 (대기 상한 여유만큼)
    wait_n = ready_n  # 막힘(ready=false)은 상한에 안 센다
    cands = []
    for p in folder_files("보류"):
        m = meta(p, body=True)
        if not m.get("id"):
            continue
        has_deps, done, _ = deps_done(m, index)
        reasons = " ".join(str(m.get(k) or "") for k in
                           ("blocked_reason", "hold_reason", "gate_reason"))
        cap_auto = "대기상한_자동" in reasons or "자동 격리" in reasons
        auto = cap_auto
        ov = (AUTO_HEAL_V1 and _overlap_free(m, busy)
              and (not has_deps or done))
        if ov and not _strong_human(m):
            auto = True
        elif human_blocked(m):
            continue
        # 대기상한 가드가 건 resume_after 는 상한 여유가 생기면 기다릴 이유가 없다
        # 겹침 해제만으로 다시 볼 날짜를 건너뛰지 않는다(대기상한 자동만 예외)
        if not resume_passed(m, now) and not cap_auto:
            continue
        if ov and not _strong_human(m):
            overlap_unblocked.append(m["id"])
        if (has_deps and done) or auto:
            try:
                prio = int(float(str(m.get("priority") or m.get("prio") or 9)))
            except ValueError:
                prio = 9
            cands.append((prio, p.stat().st_mtime, p, m))
    cands.sort(key=lambda x: (x[0], x[1]))
    for prio, _mt, p, m in cands:
        # 상한 초과여도 보류에 가두지 않는다(C).
        dst = ROOT / "대기" / p.name
        if dst.exists():
            kept.append(m["id"])
            continue
        promoted.append(m["id"])
        wait_n += 1
        if dry:
            continue
        backup(p, stamp)
        t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
        t = set_fm(t, "status", "대기")
        t = set_fm(t, "ready", "true")
        t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 선행 완료/기한 경과로 "
              f"보류→대기 승격 (deps={deps_of(m)})\n")
        tmp = ROOT / "대기" / (".dep_unlock_" + p.name)
        tmp.write_text(t, encoding="utf-8")
        tmp.rename(dst)
        p.unlink()

    print(json.dumps({"unlocked": unlocked, "demoted_ready_false": demoted,
                      "promoted_from_hold": promoted,
                      "promotable_kept_cap": kept,
                      "overlap_unblocked": overlap_unblocked,
                      "auto_heal_v1": AUTO_HEAL_V1,
                      "count": len(unlocked) + len(promoted), "dry_run": dry},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
