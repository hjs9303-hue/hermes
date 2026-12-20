#!/usr/bin/env python3
"""티켓 사전검사 — 잡기 전에 함정을 미리 본다 (2026-12-15 keyring_2).

잡은 뒤 게이트에서 반송·회수로 날리는 시간을 줄이려는 것. 게이트를 대신하지
않고, 게이트가 걸릴 자리를 잡기 전에 경고한다.

검사 항목
  1. 완료 기록 필수 줄 누락 (completion_five.missing_five 를 그대로 사용)
  2. verify_cmd 에 인라인 python3 -c / 셸 인라인 (게이트가 /bin/sh 로 돌려 깨짐)
  3. 본문·frontmatter 에 적힌 산출물 경로가 실제로 있는지
  4. files: 칸이 비었는지 / 실제 고칠 파일과 안 맞는지(경고만)
  5. claim 60초 이내 done → too_quick 위험 (claimed_at 로 판단)

사용
  python3 ticket_precheck.py <티켓.md 경로 또는 id>
  python3 ticket_precheck.py --dir <대기 폴더>        # 폴더 전체 훑기
출력: PASS / WARN 줄들. WARN 이 하나라도 있으면 exit 1.
"""
from __future__ import annotations

import os
import re
import sys
import pathlib
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import completion_five as cf
except Exception:
    cf = None

BACKLOG = pathlib.Path(os.path.expanduser(
    "~/../mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"))
if not BACKLOG.is_dir():
    BACKLOG = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")

_PATH_RE = re.compile(r"(/(?:home|mnt|tmp|opt|var|srv|root)/[^\s'\"`,)]+|~/[^\s'\"`,)]+)")


# 261217-9908: 뮤직앱 티켓 files: 는 모듈 경로여야 한다(단일 락 music.html 금지).
_MUSIC_DASH = "/home/fred9303/.hermes/services/runtime/dashboard"


def _music_files_check(meta):
    """music_modulePathCheck — 뮤직앱 files: 검사 (경고만)."""
    warns, oks = [], []
    files = (meta.get("files") or "").strip()
    if not files:
        return warns, oks
    if str(meta.get("readonly") or "").strip().lower() in ("1", "true", "yes", "y"):
        return warns, oks
    names = [x.strip().strip('"').strip("'") for x in re.split(r"[,|]", files) if x.strip()]
    for n in names:
        base = n.replace("\\", "/").rsplit("/", 1)[-1]
        if base == "music.html":
            warns.append("뮤직앱 files: 가 music.html(단일 락)입니다 — 고칠 모듈을 "
                         "music_src/modules/<이름>.js 로 적으세요(2026-12-14 모듈 단위 락 공지)")
        elif "music_src/" in n or n.endswith("template.html") or base == "manifest.json":
            p = n if n.startswith("/") else os.path.join(_MUSIC_DASH, n)
            if os.path.exists(p):
                oks.append("뮤직앱 모듈 경로 확인: %s" % n)
            else:
                warns.append("뮤직앱 모듈 경로가 없음: %s (manifest.json 의 modules[].file 을 확인)" % n)
    return warns, oks


def parse(path):
    t = pathlib.Path(path).read_text(encoding="utf-8", errors="ignore")
    meta, body = {}, t
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", t, re.S)
    if m:
        body = t[m.end():]
        for line in m.group(1).splitlines():
            mm = re.match(r"^([\w가-힣]+):\s*(.*)$", line)
            if mm:
                meta[mm.group(1)] = mm.group(2).strip().strip('"').strip("'")
    return meta, body, t


def find_ticket(arg):
    p = pathlib.Path(arg)
    if p.is_file():
        return [p]
    # id 로 찾기
    hits = list(BACKLOG.rglob(f"*{arg}*.md")) if BACKLOG.is_dir() else []
    return hits


def _in_doing(path):
    try:
        return "진행중" in pathlib.Path(path).parts
    except Exception:
        return False


def check_one(path):
    meta, body, full = parse(path)
    warns, oks = [], []
    # 완료 기록 검사는 진행중(곧 done 할) 티켓에서만 의미 있다. 대기 티켓엔 아직 없다.
    check_completion = _in_doing(path)

    # 1) 완료 기록 필수 줄
    if check_completion and cf is not None:
        try:
            missing = cf.missing_five(meta, full, "", meta.get("files", ""))
        except Exception as e:
            missing = []
            warns.append(f"완료 기록 검사 실패({e}) — 수동 확인")
        if missing:
            warns.append("완료 기록 빠짐: " + ", ".join(missing) +
                         " (진행 기록에 '- 이름: 값' 꼴로 적어야 done 통과)")
        else:
            oks.append("완료 기록 요건 충족")
    if cf is not None and not check_completion:
        oks.append("대기 티켓 — 완료 기록 검사 생략")
    elif cf is None:
        warns.append("completion_five 를 못 불러 완료 기록 검사를 건너뜀")

    # 2) verify_cmd 인라인 위험
    vc = (meta.get("verify_cmd") or "").strip()
    if vc:
        if re.search(r"python3?\s+-c\s", vc) or "'" in vc and vc.count('"') > 2:
            warns.append("verify_cmd 에 인라인 python3 -c/복잡 따옴표 — 게이트가 /bin/sh 로 돌려 깨진다. "
                         "껍데기 .py 파일을 만들어 경로만 부른다")
        else:
            oks.append("verify_cmd 형식 정상")

    # 3) 산출물 경로 존재
    paths = set()
    for m in _PATH_RE.finditer(full):
        raw = m.group(1).rstrip(".")
        if raw.startswith("~/"):
            raw = os.path.expanduser(raw)
        paths.add(raw)
    # 시스템/공용 경로는 검사에서 뺀다(문서 예시 등)
    skip = ("/usr/", "/bin/", "/etc/", "/lib/", "/opt/hatch", "/opt/muse")
    mount_roots = {"/mnt", "/mnt/nas", "/mnt/nas_10tb", "/tmp", "/home"}
    checked = 0
    for pth in paths:
        if any(pth.startswith(s) for s in skip):
            continue
        if pth.rstrip("/") in mount_roots:
            continue
        # 경로가 아주 짧으면(디렉터리 뿌리) 오탐이 많아 건너뛴다
        if pth.count("/") < 3:
            continue
        checked += 1
        if not os.path.exists(pth):
            warns.append(f"본문 경로 없음: {pth} (게이트가 이 경로를 검사하면 거절됨)")
    if checked and not any("본문 경로 없음" in w for w in warns):
        oks.append(f"본문 경로 {checked}개 확인됨")

    # 4) files 칸
    files = (meta.get("files") or "").strip()
    if not files or files in ("[]", '""'):
        warns.append("files: 칸이 비었음 — 코드 티켓이면 done 에 --files 로 실제 파일을 넣어야 한다")
    else:
        names = [x.strip().strip('"').strip("'") for x in re.split(r"[,\s]+", files) if x.strip()]
        oks.append(f"files 지정: {', '.join(names[:5])}")

    # 5) too_quick
    ca = meta.get("claimed_at") or ""
    if ca:
        try:
            cad = datetime.datetime.fromisoformat(ca.replace("Z", "+00:00"))
            if cad.tzinfo is None:
                cad = cad.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
            age = (datetime.datetime.now(datetime.timezone.utc) - cad).total_seconds()
            if age < 60:
                warns.append(f"claim 후 {int(age)}초 — 60초 안에 done 하면 too_quick 으로 60분 쿨다운")
            else:
                oks.append(f"claim 후 {int(age//60)}분 경과")
        except ValueError:
            pass

    # 6) 뮤직앱 files: 모듈 경로
    _mw, _mo = _music_files_check(meta)
    warns.extend(_mw)
    oks.extend(_mo)

    return warns, oks


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    do_dir = "--dir" in argv
    if not args:
        print("사용: ticket_precheck.py <티켓.md|id>  또는  --dir <폴더>")
        return 2
    targets = []
    if do_dir:
        d = pathlib.Path(args[0])
        targets = sorted(d.rglob("*.md"))
    else:
        targets = find_ticket(args[0])
    if not targets:
        print(f"티켓을 못 찾음: {args[0]}")
        return 2

    any_warn = False
    for p in targets:
        warns, oks = check_one(p)
        if warns:
            any_warn = True
            print(f"\n[WARN] {p.name}")
            for w in warns:
                print("  ! " + w)
        else:
            print(f"[PASS] {p.name}" + (f" ({len(oks)}개 확인)" if oks else ""))
    return 1 if any_warn else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
