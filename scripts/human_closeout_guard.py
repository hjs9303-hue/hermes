#!/usr/bin/env python3
"""휴먼(휴식) 진입 대화록 마무리 지킴이 (0토큰).

worker_status/*.json 의 status 가 human/resting 으로 바뀌는 순간을 감지해,
그 에이전트의 오늘 대화록(공유/대화록/<표시이름>_<날짜>.md)에 마무리 절을
자동으로 덧붙인다. 규칙: 토큰을 다 써서 휴먼 처리 들어가기 전에 대화록을
올린다 (2026-12-19 지우님 지시). 에이전트 본인이 못 올리고 꺼져도,
이 지킴이가 보유 티켓·사유·다음 행동을 남겨 인수인계가 끊기지 않게 한다.

- 처음 보는 에이전트는 기준선만 기록하고 쓰지 않는다(과거 휴먼 소급 폭주 방지).
- 같은 휴먼 상태가 이어지는 동안은 한 번만 쓴다. 재개 후 다시 휴먼이 되면 또 쓴다.
- 쓰기 전에 dialogue_autolog.py 를 한 번 돌려 오늘 티켓 기록을 먼저 채운다.
- 사람이 쓴 줄은 건드리지 않고 절만 덧붙인다. 비밀 값은 적지 않는다.

사용: human_closeout_guard.py [--dry-run]
시험용 환경변수: HUMAN_GUARD_STATUS_DIR, HUMAN_GUARD_DLG_DIR,
                 HUMAN_GUARD_QUEUE_DIR, HUMAN_GUARD_STATE, HUMAN_GUARD_NO_AUTOLOG=1
"""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
STATUS_DIR = Path(os.environ.get("HUMAN_GUARD_STATUS_DIR", HOME / ".hermes/worker_status"))
DLG = Path(os.environ.get("HUMAN_GUARD_DLG_DIR",
           "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록"))
QUEUE = Path(os.environ.get("HUMAN_GUARD_QUEUE_DIR",
             "/home/fred9303/.hermes/local_queue/백로그_큐"))
STATE = Path(os.environ.get("HUMAN_GUARD_STATE",
             HOME / ".hermes/state/human_closeout_seen.json"))
REST = {"human", "resting"}
NAMES = {
    "keyring": "키링1", "keyring_1": "키링1", "keyring_2": "키링2",
    "keyring_3": "키링3", "keyring_4": "키링4", "keyring_5": "키링5",
    "pickle": "피클1", "pickle_2": "피클4", "pickle_3": "피클3", "pickle_4": "피클2",
    "muse": "뮤즈1", "muse_1": "뮤즈1", "muse_2": "뮤즈2", "muse_3": "총괄팀",
    "gemini_agent": "제미나이", "gemini_auto": "제미나이AUTO1",
    "gemini_auto1": "제미나이AUTO1", "gemini_auto_2": "제미나이AUTO2",
    "gemini_auto2": "제미나이AUTO2",
    "queuing": "큐잉1", "queuing_1": "큐잉1", "queuing_2": "큐잉2",
    "queuing_3": "큐잉3", "queing": "큐잉1", "queing_2": "큐잉2",
    "hermes": "헤르메스", "hermes_2": "헤르메스2",
    "nvidia_team": "엔비디아",
    "조율팀": "총괄팀",
}
# 261220-910: 퇴역 이름(muse_3·조율팀) 레인은 총괄팀 파일로 모으고 출처 표시를 붙인다(dialogue_autolog 261220-412와 같은 규칙).
SOURCE_TAGS = {"muse_3": "#뮤즈3", "조율팀": "#조율팀"}
# PROP-510: 퇴역 이름 표시이름은 teams.json retired_display_names 한 곳에서 파생한다.
try:
    _rdn = json.loads((HOME / ".hermes/registry/teams.json").read_text(encoding="utf-8")).get("retired_display_names") or {}
    for _k, _v in _rdn.items():
        if isinstance(_k, str) and isinstance(_v, str) and _k and _v:
            NAMES[_k] = _v
except Exception:
    pass


def display_name(worker):
    """레인 접미사(muse_3_md0752 등)가 붙어도 앞 토큰으로 되짚어 표시이름을 정한다."""
    w = (worker or "").strip()
    if w in NAMES:
        return NAMES[w]
    parts = w.replace("-", "_").split("_")
    for n in range(len(parts) - 1, 0, -1):
        cand = "_".join(parts[:n])
        if cand in NAMES:
            return NAMES[cand]
    return w


def source_tag(worker):
    w = (worker or "").strip().lstrip("@")
    parts = w.replace("-", "_").split("_")
    for n in range(len(parts), 0, -1):
        cand = "_".join(parts[:n])
        if cand in SOURCE_TAGS:
            return SOURCE_TAGS[cand] + " "
    return ""


def held_tickets(worker):
    d = QUEUE / "진행중" / worker
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.glob("*.md"))


def counts():
    out = {}
    for name in ("대기", "보류", "제안함"):
        d = QUEUE / name
        if not d.is_dir():
            out[name] = -1
        elif name == "보류":
            out[name] = len(list(d.rglob("*.md")))
        else:
            out[name] = len(list(d.glob("*.md")))
    return out


def write_closeout(worker, info, dry):
    now = datetime.datetime.now()
    display = display_name(worker)
    tag = source_tag(worker)
    path = DLG / f"{display}_{now:%Y-%m-%d}.md"
    held = held_tickets(worker)
    c = counts()
    lines = [
        "",
        f"## {tag}휴먼 진입 마무리 (자동, {now:%H:%M})",
        f"- 상태: {info.get('status')} / 사유: {info.get('note') or '기록 없음'}",
        f"- 마지막 기록: {info.get('last_seen') or info.get('updated_at') or '모름'}",
    ]
    if held:
        lines.append("- 들고 있던 티켓(아직 안 된 일):")
        lines += [f"  - {h}" for h in held]
    elif info.get("ticket"):
        lines.append(f"- 들고 있던 티켓(아직 안 된 일): {info['ticket']}")
    else:
        lines.append("- 들고 있던 티켓: 없음")
    lines += [
        f"- 큐 현황: 대기 {c['대기']} · 보류 {c['보류']} · 제안함 {c['제안함']}",
        "- 재개 규칙: 휴먼은 그날 00시 전까지만 유효, 자정 지나면 재개로 본다"
        "(피클은 04시에 깨어나면 자동 해제).",
        "- 다음 행동: 재개하면 위 티켓부터 이어받고, 결정·남은 일은 이 대화록에 덧붙인다.",
        "",
    ]
    if dry:
        return f"{display}:쓸예정({path.name})"
    DLG.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(f"# {display} 대화록 {now:%Y-%m-%d}\n", encoding="utf-8")
    with path.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return f"{display}:마무리기록({path.name})"


def main():
    _args = sys.argv[1:]
    _usage = "사용법: human_closeout_guard.py [--dry-run]  (무인자=휴먼 마무리 감시·기록)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args not in ([], ["--dry-run"]):
        print(_usage, file=sys.stderr); return 2
    dry = _args == ["--dry-run"]
    seen = {}
    if STATE.exists():
        try:
            seen = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            seen = {}
    current = {}
    if STATUS_DIR.is_dir():
        for p in sorted(STATUS_DIR.glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            worker = d.get("worker") or p.stem
            if d.get("status"):
                current[worker] = d
    entered = [w for w, d in current.items()
               if d["status"] in REST and w in seen and seen[w] not in REST]
    baseline = [w for w in current if w not in seen]
    results = []
    if entered and not dry and not os.environ.get("HUMAN_GUARD_NO_AUTOLOG"):
        try:
            subprocess.run([sys.executable,
                            str(HOME / ".hermes/scripts/dialogue_autolog.py")],
                           capture_output=True, text=True, timeout=60)
        except Exception:
            pass
    for w in entered:
        results.append(write_closeout(w, current[w], dry))
    if not dry:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({w: d["status"] for w, d in current.items()},
                                     ensure_ascii=False), encoding="utf-8")
    rest_now = sum(1 for d in current.values() if d["status"] in REST)
    print(f"휴먼마무리 감시 {len(current)}명·휴먼 {rest_now}명·기준선 {len(baseline)}명 "
          + (" ".join(results) if results else "새 진입 없음"))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
