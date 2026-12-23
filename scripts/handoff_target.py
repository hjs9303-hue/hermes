#!/usr/bin/env python3
"""인계 대상 추천 규칙 (261212-168 · keyring_2).

30분 조용한 티켓이 `대기/`로 돌아갈 때 **누가 이어받을지**를 정하는 규칙.
정한 순서(2026-12-12):

  1) 티켓에 적힌 `fallback_owner`(대체 담당) — 그 사람이 이 티켓의 파일을 잡고 있지 않을 때
  2) 파일 주 담당(FILE_OWNERS, 제목·본문 키워드로 판정) — 그 사람이 그 파일을 잡고 있지 않을 때
  3) 큐(`owner: any`) — 아무나 집게 푼다
  4) 피클에게 알림 — 아무도 못 집는 상태

자동 넘김(`queue_board.py handoff --to`)은 **켜지 않는다.** 감시자는 "추천 대상"만 적는다.
자동으로 넘길 때는 상대가 그 파일을 잡고 있지 않은지 먼저 확인해야 하는데(덮어쓰기 방지),
그 확인을 사람이 마지막에 하는 편이 사고가 적다. 켜려면 `auto_handoff=True` 를 명시한다.

이 파일은 읽기 전용 판정만 한다. 티켓을 집거나 옮기지 않는다.
"""
import json
import re
import sys

# 파일 주 담당 — 위에서부터 먼저 맞는 규칙 하나만 쓴다.
FILE_OWNERS = [
    # 앱 코드(화면·서버) = 키링
    (("study.html", "music.html", "collab.html", "server.py", "app_main.js", "study-app", "music-app"),
     "keyring_2"),
    # 큐·감시·대시보드 도구 = 피클2
    (("queue_board", "coordinator_watch", "hermes-dashboard", "dashboard", "관제판", "백로그_큐"),
     "pickle_2"),
    # 집필·조판·리서치 문서 = 뮤즈
    (("조판", "집필", "원고", "문제집", "해설", "리서치", "번역", "카드뉴스"),
     "muse"),
    # 검증·데이터 정제·NAS 파이프라인 = 키링
    (("검증", "verify", "데이터", "정제", "파이프라인", "NAS", "백업"),
     "keyring_2"),
]

# 큐에서 실제로 집을 수 있는 사람들(피클은 알림 대상이라 큐 후보에서 뺀다).
ROSTER = ["keyring_2", "pickle_2", "muse"]

# 피클 계열은 마지막에만 쓴다(유료·최종 판단).
PICKLE = "pickle"

FILE_RE = re.compile(r"[A-Za-z0-9_./-]+\.(?:py|html|js|css|json|md|sh|yaml|yml)")


def files_of(body):
    """본문에서 건드릴 파일 후보를 뽑는다(대소문자 구분 없이 비교하려고 lower 저장)."""
    return sorted({m.lower() for m in FILE_RE.findall(body or "")})


def domain_owner(meta, body):
    """제목·본문 키워드로 파일 주 담당을 고른다."""
    hay = f"{meta.get('title') or ''}\n{meta.get('task') or ''}\n{body or ''}".lower()
    for keys, owner in FILE_OWNERS:
        if any(k.lower() in hay for k in keys):
            return owner
    return None


def _busy(agent, busy):
    return (agent or "").lower() in {(b or "").lower() for b in busy}


def _holding(agent, targets, holding):
    """상대가 같은 파일을 잡고 있으면 True(덮어쓰기 방지)."""
    a = (agent or "").lower()
    for f in targets:
        holder = (holding.get(f) or "").lower()
        if holder and holder == a:
            return True
    return False


def recommend(meta, body="", busy=(), holding=None, auto_handoff=False):
    """인계 대상을 추천한다. 반환: {target, mode, reason, files}"""
    holding = holding or {}
    cur = (meta.get("owner") or "").strip().lower()
    targets = files_of(body)
    tried = []

    def usable(cand):
        c = (cand or "").strip().lower()
        if not c or c in ("any", "none"):
            return False, "빈 값"
        if c == cur and c != "any":
            return False, "지금 담당과 같음"
        if _busy(c, busy):
            return False, "지금 다른 티켓을 잡고 있음"
        if _holding(c, targets, holding):
            return False, "같은 파일을 잡고 있음"
        return True, ""

    for label, cand in (
        ("fallback_owner", meta.get("fallback_owner")),
        ("파일 주 담당", domain_owner(meta, body)),
    ):
        ok, why = usable(cand)
        if ok:
            return {"target": cand.strip().lower(), "mode": "handoff",
                    "reason": f"{label} {cand} 비어 있음", "files": targets,
                    "auto_handoff": bool(auto_handoff), "tried": tried}
        if cand:
            tried.append(f"{label} {cand}: {why}")

    # 3) 큐로 풀기 — 빈 사람이 한 명이라도 있으면 owner:any 로 열어 그 사람이 집게 한다.
    free = [a for a in ROSTER
            if not _busy(a, busy) and not _holding(a, targets, holding) and a != cur]
    if free:
        return {"target": "any", "mode": "queue",
                "reason": "대체 담당·파일 주 담당 모두 못 받음 → 큐로 풀기(빈 사람: "
                          + ", ".join(free) + ")",
                "files": targets, "auto_handoff": False, "tried": tried}
    # 4) 아무도 못 받음 → 피클에게 알린다(나눠줄지/쪼갤지/닫을지 판단).
    return {"target": PICKLE, "mode": "notify",
            "reason": "받을 수 있는 사람 없음(전원 다른 일·같은 파일) → 피클에게 알림",
            "files": targets, "auto_handoff": False, "tried": tried}


def main(argv):
    # 사용: handoff_target.py '<meta json>' [body]
    meta = json.loads(argv[1]) if len(argv) > 1 else {}
    body = argv[2] if len(argv) > 2 else ""
    busy = argv[3].split(",") if len(argv) > 3 and argv[3] else []
    print(json.dumps(recommend(meta, body, busy=busy), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
