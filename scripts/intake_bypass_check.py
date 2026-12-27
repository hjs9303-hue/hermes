#!/usr/bin/env python3
"""대기/ 우회 검사 (261214-49) + 고스트/이중 큐 감시 (261225).

티켓을 만드는 코드가 `queue_board.py add` 를 거치지 않고 대기 폴더에 .md 를
직접 쓰면, 상한(80건)·출처별 상한·거름망(중복·없는 파일)이 통째로 빠진다.
이 검사는 그런 티켓을 찾아 알린다.

261225 보강: 정본(`local_queue/백로그_큐`)만 보던 맹점을 메운다.
상대경로 `공유/백로그_큐/대기` 가 `~/.hermes/공유/backlog` 로 잘못 풀려
생긴 고스트 큐(2026-12-25 17건 사건)처럼, 정본 밖에 이중 큐·고스트 대기 폴더가
나타나면 파일이 없어도(빈 폴더라도) 즉시 경고하고 종료코드 2를 돌려준다.

판별: queue_board add 가 남기는 표식 `queue_board: 티켓 생성` 이 없는 .md.
`--since` 이전에 만든 티켓은 옛 방식이라 알리지 않고 개수만 센다.
읽기 전용이다. 파일을 옮기거나 지우지 않는다.

사용: python3 intake_bypass_check.py [--root PATH] [--since YYYY-MM-DD] [--event] [--quiet]
종료코드: 0 새 우회 없음, 2 새 우회 또는 고스트 큐 있음
"""
import argparse, json, os, pathlib, re, sys

MARK = "queue_board: 티켓 생성"
# 2026-12-27 muse2: 공식 입구는 MARK 본문 표식과 intake_sig 머리표 두 표기를 쓴다.
# ticket_bug_scan 의 판정(intake_sig 또는 MARK)과 정의를 맞춰 오탐을 뺀다.
# 롤백: INTAKE_BYPASS_SIG_V1=0 이면 옛 MARK 전용 판정 + 고스트 경로만 기억으로 복귀.
SIG_V1 = os.environ.get("INTAKE_BYPASS_SIG_V1", "1") != "0"
# 2026-12-28 muse2: 정본에 이미 이관된 고스트 원본은 반복 경고하지 않는다.
# 원본 삭제·이동은 사용자 결재 전 금지라 그대로 두고, 감시 안에서 정본
# 상태 폴더(대기·진행중·완료·보류·제안함·취소, 하위 폴더 포함) 파일명과
# 대조해 이관 완료분만 경고에서 뺀다. 미이관분이 하나라도 남으면 그만큼만 경고.
# 롤백: INTAKE_GHOST_MIGRATED_V1=0 이면 옛 판정(원본 전부 경고)으로 복귀.
MIGRATED_V1 = os.environ.get("INTAKE_GHOST_MIGRATED_V1", "1") != "0"
CANON_STATES = ("대기", "진행중", "완료", "보류", "제안함", "취소")
SIG_RE = re.compile(r"(?m)^intake_sig:\s*\"?[^\"\s]+")
DEFAULT_ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE = pathlib.Path("/home/fred9303/.hermes/state/intake_bypass_seen.json")
HERMES_ROOT = pathlib.Path("/home/fred9303/.hermes")
# 고스트/이중 큐 탐색 패턴(상대경로가 잘못 풀린 `~/.hermes/공유/백로그_큐/대기` 류)
GHOST_PATTERNS = ("백로그_큐", "대기", "*/백로그_큐", "*/*/백로그_큐", "*/대기", "*/*/대기")
GHOST_SKIP = {"archive", "backups", "backup", "_archive", "_bak_archive", "_legacy_bak_archive",
              "logs", "state", "services", "local_queue", "__pycache__", "node_modules",
              "hermes-agent", "test", "tests", "quarantine", "snapshots", "work_staging",
              "modular_rollback"}
# 상대경로 사고가 났던 자리(공유 · work)는 빈 폴더만 생겨도 즉시 경고한다.
# 그 밖의 정본 밖 중복 큐는 .md 티켓이 들어 있을 때만 경고한다(빈 테스트 폴더 오탐 방지).
GHOST_PRIMARY_TOPS = {"공유", "work"}


def created_of(txt):
    # 261220-927: 일괄생성 티켓은 created_at: 표기라 created:만 보면 옛것으로 분류돼 우회 감지를 놓쳤다
    m = re.search(r'(?m)^created(?:_at)?:\s*"?([0-9]{4}-[0-9]{2}-[0-9]{2})', txt)
    return m.group(1) if m else ""


def scan(root, since):
    wait = pathlib.Path(root) / "대기"
    if not wait.is_dir():
        return [], []
    new, legacy = [], []
    for p in sorted(wait.glob("*.md")):
        if ".bak" in p.name:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if MARK in txt or (SIG_V1 and SIG_RE.search(txt)):
            continue
        c = created_of(txt)
        (new if (c and c >= since) else legacy).append(p.name)
    return new, legacy


def _canonical_names(canonical):
    names = []
    root = pathlib.Path(canonical)
    for st in CANON_STATES:
        d = root / st
        if d.is_dir():
            names += [f.name for f in d.rglob("*.md") if ".bak" not in f.name]
    return names


def find_ghosts(hermes_root=HERMES_ROOT, canonical=DEFAULT_ROOT):
    """정본 밖에 생긴 이중 큐(`.../백로그_큐`)·고스트 대기(`.../대기`) 폴더를 찾는다.

    빈 폴더도 탐지 대상이다(폴더 출현 즉시 경고). 정본 경로·보관(archive/backups)·
    임시(tmp) 폴더는 제외한다. 반환: dict 목록(path, rel, kind, count, samples).
    """
    hroot = pathlib.Path(hermes_root)
    canon_res = pathlib.Path(canonical).resolve()
    cands = []
    for pat in GHOST_PATTERNS:
        try:
            cands += list(hroot.glob(pat))
        except OSError:
            continue
    cands.sort(key=lambda p: (len(p.parts), str(p)))
    ghosts, flagged, silenced, canon_names = [], [], [], None
    for p in cands:
        try:
            rel = p.relative_to(hroot)
        except ValueError:
            continue
        top = rel.parts[0] if rel.parts else ""
        if top.startswith(".") or top.startswith("tmp") or top in GHOST_SKIP:
            continue
        if any(part in GHOST_SKIP for part in rel.parts):
            continue
        if not p.is_dir():
            continue
        try:
            rp = p.resolve()
        except OSError:
            continue
        s = str(rp)
        if rp == canon_res or canon_res in rp.parents or rp in canon_res.parents:
            continue
        if any(s == f or s.startswith(f + "/") for f in flagged):
            continue
        flagged.append(s)
        if p.name == "백로그_큐":
            wait = p / "대기"
            files = sorted(wait.glob("*.md")) if wait.is_dir() else []
            kind = "이중 큐 폴더"
        else:  # 대기
            files = sorted(p.glob("*.md"))
            kind = "고스트 대기 폴더"
        migrated = []
        if MIGRATED_V1 and files:
            if canon_names is None:
                canon_names = _canonical_names(canonical)
            keep = []
            for f in files:
                stem = f.name[:-3] if f.name.endswith(".md") else f.stem
                (migrated if any(stem in n for n in canon_names) else keep).append(f)
            files = keep
        silenced.extend(f.name for f in migrated)
        if top not in GHOST_PRIMARY_TOPS and not files:
            continue
        ghosts.append({"path": s, "rel": str(rel), "kind": kind,
                       "count": len(files), "samples": [f.name for f in files[:5]],
                       "migrated": len(migrated)})
    return ghosts, silenced


def _load_state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--hermes-root", default=str(HERMES_ROOT))
    ap.add_argument("--since", default="2026-12-14")
    ap.add_argument("--event", action="store_true", help="새 우회/고스트 큐가 있으면 조율팀에 알린다")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    new, legacy = scan(a.root, a.since)
    ghosts, silenced = find_ghosts(a.hermes_root, a.root)
    if new:
        print("[우회 의심] %s 이후 queue_board add 표식 없는 대기 티켓 %d건: %s"
              % (a.since, len(new), ", ".join(new[:8])))
    elif not a.quiet:
        print("[우회 없음] 새 대기 티켓은 모두 queue_board add 표식을 갖고 있습니다")
    if ghosts:
        for g in ghosts:
            extra = (" — " + ", ".join(g["samples"])) if g["samples"] else " (빈 폴더)"
            print("[고스트 큐] 정본 밖 %s: ~/.hermes/%s (%s, 대기 .md %d건)%s"
                  % (g["kind"], g["rel"], g["kind"], g["count"], extra))
    elif not a.quiet:
        print("[고스트 큐 없음] 정본 밖 이중 큐 폴더 없음")
    if silenced and not a.quiet:
        print("[참고] 정본 이관 완료 고스트 원본 %d건은 경고에서 뺌(원본 보관 자리 결정 대기): %s"
              % (len(silenced), ", ".join(silenced[:11])))
    if legacy and not a.quiet:
        print("[참고] 옛 방식(%s 이전) 티켓 %d건 — 조치 대상 아님" % (a.since, len(legacy)))

    if a.event and (new or ghosts):
        st = _load_state()
        seen = set(st.get("seen", []))
        ghost_seen = set(st.get("ghost_seen", []))
        fresh = [n for n in new if n not in seen]
        def _gkey(g):
            # 경로만 기억하면 같은 고스트 폴더에 티켓이 늘어도 다시 알리지 않는다(2026-12-27 11건 매몰).
            return ("%s|%d|%s" % (g["rel"], g["count"], ",".join(g["samples"]))) if SIG_V1 else g["rel"]
        fresh_ghost = [g for g in ghosts if _gkey(g) not in ghost_seen]
        posted = False
        if fresh:
            try:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
                import queue_board as qb
                qb.post_event({"source": "intake_bypass_check", "to": "조율팀",
                               "task": "대기 폴더 우회 생성 감지",
                               "status": "blocked",
                               "summary": "queue_board add 를 거치지 않은 새 티켓 %d건: %s"
                                          % (len(fresh), ", ".join(fresh[:5]))})
            except Exception as e:
                print("[경고] 이벤트 못 보냄: %s" % e)
            seen |= set(fresh)
            posted = True
        if fresh_ghost:
            try:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
                import queue_board as qb
                for g in fresh_ghost:
                    qb.post_event({"source": "intake_bypass_check", "to": "조율팀",
                                   "task": "정본 밖 고스트/이중 큐 폴더 감지",
                                   "status": "blocked",
                                   "summary": "정본 밖 %s ~/.hermes/%s (대기 .md %d건%s)"
                                              % (g["kind"], g["rel"], g["count"],
                                                 (": " + ", ".join(g["samples"][:3])) if g["samples"] else "")})
            except Exception as e:
                print("[경고] 이벤트 못 보냄: %s" % e)
            ghost_seen |= {_gkey(g) for g in fresh_ghost}
            posted = True
        if posted:
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({"seen": sorted(seen), "ghost_seen": sorted(ghost_seen)},
                                        ensure_ascii=False), encoding="utf-8")
    return 2 if (new or ghosts) else 0


if __name__ == "__main__":
    sys.exit(main())
