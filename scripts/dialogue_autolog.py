#!/usr/bin/env python3
"""대화록 자동 기록 (0토큰, 261218 지우님 "이제 대화록 자동화해").

매 시간 정산(hourly_closeout_bus)이 한 번 부르면, 오늘 바뀐 티켓(완료·시작)을
공유/대화록/<표시이름>_<YYYY-MM-DD>.md 의 '## 자동 기록' 절에 한 줄씩 덧붙인다.
- 이미 적은 티켓은 ~/.hermes/state/dialogue_autolog_seen.json 으로 걸러 두 번 안 적는다.
- 사람이 쓴 줄은 건드리지 않고, 절 맨 뒤에 새 줄만 붙인다.
- 표시이름을 모르는 일꾼은 id 그대로 적는다.
- 줄머리에 번호매핑.md 기준 영구 #번호를 붙인다(261219-283).
- 완료/ 는 최근 24시간 안에 바뀐 파일만 연다(261219-283, NAS 풀스캔 제거).

사용: dialogue_autolog.py [--dry-run] [--date YYYY-MM-DD]
"""
import datetime
import json
import os
import re
import sys
from pathlib import Path

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
DLG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록")
SEEN = Path.home() / ".hermes/state/dialogue_autolog_seen.json"
NUMMAP = BASE / "번호매핑.md"
NAMES = {
    "keyring": "키링1", "keyring_2": "키링2", "keyring_3": "키링3", "keyring_4": "키링4", "keyring_5": "키링5",
    "pickle": "피클1", "pickle_2": "피클2", "pickle_3": "피클3", "pickle_4": "피클4",
    "muse": "뮤즈1", "muse_2": "뮤즈2", "muse_3": "총괄팀", "muse_4": "뮤즈4",
    "gemini_agent": "제미나이", "gemini_auto": "제미나이AUTO1", "gemini_auto_2": "제미나이AUTO2",
    # 261219-283: 이름 오타 보정 — 실제 표기는 queuing_1/2/3, gemini_auto1/2
    "queuing": "큐잉1", "queuing_1": "큐잉1", "queuing_2": "큐잉2", "queuing_3": "큐잉3",
    "gemini_auto1": "제미나이AUTO1", "gemini_auto2": "제미나이AUTO2",
    # 옛 표기(레거시)도 계속 받는다
    "queing": "큐잉1", "queing_2": "큐잉2",
    "hermes": "헤르메스", "hermes_2": "헤르메스2",
    "keyring1": "키링1",
}
ALIASES = {"keyring1": "keyring"}
# 261220-412: 퇴역 이름(muse_3·조율팀)은 총괄팀 파일로 모으고 줄머리에 출처 표시를 붙인다.
SOURCE_TAGS = {"muse_3": "#뮤즈3", "조율팀": "#조율팀"}
# PROP-510: 퇴역 이름 표시이름은 teams.json retired_display_names 한 곳에서 파생한다.
# 조율팀이 NAMES에 없어 조율팀_<날짜>.md가 되살아나던 것 방지. 읽기 실패 시 내장 표 유지.
NAMES.setdefault("조율팀", "총괄팀")
try:
    _rdn = json.loads((Path.home() / ".hermes/registry/teams.json").read_text(encoding="utf-8")).get("retired_display_names") or {}
    for _k, _v in _rdn.items():
        if isinstance(_k, str) and isinstance(_v, str) and _k and _v:
            NAMES[_k] = _v
except Exception:
    pass
SYS_PREFIX = re.compile(r"^\s*-\s*#\d+\s")


def norm_who(who):
    """레인 id 끝의 _2·-1 같은 조각 번호를 떼어 원래 일꾼 이름으로 모은다."""
    w = (who or "").strip()
    if not w:
        return w
    mapping = dict(NAMES)
    seen = set()
    while w and w not in mapping and w not in seen:
        seen.add(w)
        if "_" in w and w.rsplit("_", 1)[1].isdigit():
            w = w.rsplit("_", 1)[0]
        elif "-" in w and w.rsplit("-", 1)[1].isdigit():
            w = w.rsplit("-", 1)[0]
        else:
            break
    w = ALIASES.get(w, w)
    if w in mapping:
        return mapping[w]
    # 261220-412: 레인 접미사가 숫자가 아니어도(muse_3_md0752·muse_3_struct9) 앞 토큰으로 되짚는다.
    # 그래야 퇴역 이름 레인이 제 이름 파일을 새로 만들지 않는다.
    parts = w.replace("-", "_").split("_")
    for n in range(len(parts) - 1, 0, -1):
        cand = "_".join(parts[:n])
        if cand in mapping:
            return mapping[cand]
    return w


def _tag(who):
    """퇴역 이름이면 줄머리에 출처 표시('#뮤즈3 ')를 붙인다. 아니면 빈 문자열.
    muse_3_md0752 처럼 레인 접미사가 붙어도 토큰 앞부분이 맞으면 알아본다(261220-412)."""
    w = (who or "").strip().lstrip("@")
    parts = w.replace("-", "_").split("_")
    for n in range(len(parts), 0, -1):
        cand = "_".join(parts[:n])
        if cand in SOURCE_TAGS:
            return SOURCE_TAGS[cand] + " "
    return ""


def fm_head(path, nbytes=2000):
    """frontmatter 만 보려고 파일 전체(평균 8KB)를 읽지 않고 앞부분만 읽는다(261219-283)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(nbytes)
            text = raw.decode("utf-8", errors="replace")
            if text.startswith("---") and text.find("\n---", 3) < 0:
                fh.seek(0)
                text = fh.read(16384).decode("utf-8", errors="replace")
    except OSError:
        return {}
    return fm(text)


def fm(text):
    """frontmatter 첫 블록만 dict 로 (key: "value" 꼴)."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    out = {}
    for line in text[3:end].splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in out:
            out[k] = v
    return out


def load_seen():
    try:
        return json.loads(SEEN.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_nummap():
    """번호매핑.md → {티켓id: '#1234'}. 없으면 빈 표(번호 없이 적는다)."""
    out = {}
    try:
        text = NUMMAP.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for ln in text.splitlines():
        for num, tid in re.findall(r"\|\s*(#\d+)\s*\|\s*(2612\d\d-\d+)\s*\|", ln):
            out.setdefault(tid, num)
    return out


def hhmm(ts):
    return ts.split("T")[1][:5] if "T" in ts else ""


def recent_md(folder, cutoff_ts):
    """폴더 아래 .md 중 mtime 이 cutoff 이후인 것만. NAS 풀스캔·전문 읽기 절감."""
    if not folder.exists():
        return
    for dirpath, dirnames, filenames in os.walk(folder):
        for name in filenames:
            if not name.endswith(".md") or ".bak" in name:
                continue
            p = Path(dirpath) / name
            try:
                if p.stat().st_mtime < cutoff_ts:
                    continue
            except OSError:
                continue
            yield p


def section_insert(old, block):
    """'## 자동 기록' 절이 있으면 그 절 끝에만, 없으면 파일 끝에 새 절로 넣는다.

    261219-283: 예전엔 파일 끝에 붙여, 절이 중간에 있으면 다른 섹션 끝에 줄이 섞였다.
    """
    lines = old.splitlines()
    head = None
    for i, ln in enumerate(lines):
        if ln.startswith("## 자동 기록"):
            head = i
            break
    if head is None:
        return old.rstrip("\n") + "\n\n## 자동 기록 (티켓·정산)\n" + block + "\n"
    end = len(lines)
    for j in range(head + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    # 절 마지막 비어있지 않은 줄 뒤에 새 줄을 넣고, 다음 섹션 앞 빈 줄은 유지
    last = head
    for j in range(head + 1, end):
        if lines[j].strip():
            last = j
    merged = lines[:last + 1] + block.splitlines() + lines[last + 1:]
    return "\n".join(merged).rstrip("\n") + "\n"


def main():
    dry = "--dry-run" in sys.argv
    day = sys.argv[sys.argv.index("--date") + 1] if "--date" in sys.argv else None
    now = datetime.datetime.now()
    today = day or now.strftime("%Y-%m-%d")
    seen = load_seen()
    nummap = load_nummap()
    rows = []

    # 최근 24시간(mtime) 필터 — --date 를 주면 그 날 하루를 본다
    if day:
        d0 = datetime.datetime.strptime(day, "%Y-%m-%d")
        cutoff = (d0 - datetime.timedelta(days=1)).timestamp()
    else:
        cutoff = (now - datetime.timedelta(hours=24)).timestamp()

    # 1) 오늘 완료된 티켓
    for f in recent_md(BASE / "완료", cutoff):
        m = fm_head(f)
        ts = m.get("completed_at") or m.get("work_done_at") or ""
        if not ts.startswith(today):
            continue
        who = m.get("claimed_by") or ""
        if who in ("", "any"):
            who = m.get("owner") or ""
        if who in ("", "any"):
            continue
        tid = m.get("id") or f.stem[:14]
        key = "done:" + tid
        if key in seen:
            continue
        title = (m.get("title") or f.stem).replace("\n", " ")[:90]
        num = nummap.get(tid, "")
        head = (num + " ") if num else ""
        rows.append((who, hhmm(ts), f"{head}{_tag(who)}{hhmm(ts)} 완료 · {title}"))
        seen[key] = today

    # 2) 오늘 잡아서 하는 중인 티켓
    for f in recent_md(BASE / "진행중", cutoff):
        m = fm_head(f)
        ts = m.get("claimed_at") or ""
        if not ts.startswith(today):
            continue
        who = m.get("claimed_by") or ""
        if who in ("", "any"):
            continue
        tid = m.get("id") or f.stem[:14]
        key = "doing:" + tid + ":" + ts[:16]
        if key in seen:
            continue
        title = (m.get("title") or f.stem).replace("\n", " ")[:90]
        num = nummap.get(tid, "")
        head = (num + " ") if num else ""
        rows.append((who, hhmm(ts), f"{head}{_tag(who)}{hhmm(ts)} 시작 · {title}"))
        seen[key] = today

    # 7일 넘은 seen 정리
    cutoff_day = (now - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    seen = {k: v for k, v in seen.items() if v >= cutoff_day}

    by_file = {}
    for who, _, line in rows:
        disp = norm_who(who)
        by_file.setdefault(disp, []).append(line)

    changed = []
    for disp, lines in sorted(by_file.items()):
        lines = sorted(dict.fromkeys(lines))
        p = DLG / f"{disp}_{today}.md"
        if dry:
            changed.append((p.name, lines))
            continue
        old = p.read_text(encoding="utf-8") if p.exists() else f"# {disp} 대화록 {today}\n"
        block = "\n".join("- " + x for x in lines)
        new = section_insert(old, block)
        p.write_text(new, encoding="utf-8")
        changed.append((p.name, lines))

    if not dry:
        SEEN.parent.mkdir(parents=True, exist_ok=True)
        SEEN.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")

    print(f"대화록 자동기록 {today}: {len(rows)}줄, 파일 {len(changed)}개, 번호매핑 {len(nummap)}건")
    for name, lines in changed:
        print(f"  {name} +{len(lines)}")
        for s in lines[:3]:
            print("    ", s[:80])


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
