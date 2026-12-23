#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ask_autoclassify.py — 사내연락망 질문 0토큰 초동 분류기 (261220-COLLAB1, keyring_4).

LLM 을 부르지 않는다. 규칙표 JSON 하나만 읽는다:
  ~/.hermes/config/ask_autoclassify_rules.json   (없으면 파일 안 기본값 사용)

분류 결과
  {"kind": "auto_reply", "rule": "R-SET", "reply": "..."}
      설정 추가형·규칙 질문 → 총괄을 깨우지 않고 즉시 회신(0토큰)
  {"kind": "escalate", "rule": "ESC-APPROVAL", "reason": "..."}
      판단·승인·예산·삭제 등 → 총괄팀 에스컬레이션

원칙(오답 회신 0): 규칙표에 '있는' 패턴만 자동 회신한다.
모르는 질문·분류기 오류는 전부 에스컬레이션으로 떨어뜨린다.

쓰는 법
  python3 ask_autoclassify.py "질문 문장"          # 한 건 분류(JSON 출력)
  python3 ask_autoclassify.py --selftest           # 합성 3건 + 오답 0 확인
  python3 ask_autoclassify.py --rules              # 지금 읽는 규칙표 출력
"""
import json
import os
import re
import sys
import time

HOME = os.path.expanduser("~")
if not os.path.isdir(os.path.join(HOME, ".hermes", "registry")):
    HOME = os.environ.get("HERMES_BASE_HOME", "/home/fred9303")
RULES_FILE = os.environ.get(
    "ASK_AUTOCLASSIFY_RULES",
    os.path.join(HOME, ".hermes", "config", "ask_autoclassify_rules.json"))

# 규칙표 파일이 없을 때 쓰는 기본값. 파일이 있으면 항목별로 덮어쓴다.
DEFAULT_RULES = {
    "version": 1,
    "enabled": True,
    # 판단·승인이 필요한 말 — 하나라도 걸리면 무조건 에스컬레이션(자동회신 금지)
    "escalate_keywords": [
        "승인", "결재", "결정", "판단", "예산", "결제", "지출", "삭제", "지울",
        "권한", "계정", "비밀번호", "어느 쪽", "진행할까", "해도 될", "해도 되나",
        "고를까", "고르", "바꿀까", "바꿔도", "중단", "정지", "중지", "사람에게",
        "휴먼", "사용자 결정", "투입할까", "배정할까", "우선순위를 정",
    ],
    "rules": [
        {
            "id": "R-SET",
            "kind": "auto_reply",
            "match": ["설정 추가", "설정을 추가", "설정파일", "설정 파일", "config 추가",
                      "환경변수", "env ", "플래그", "토글", "재시작 없이", "재시작없이"],
            "reply": ("설정 추가는 코드 수정 없이 `~/.hermes/config/` 아래 JSON 에 키를 더하고, "
                      "읽는 쪽이 실행할 때마다 그 파일을 읽게 하면 서비스 재시작이 필요 없습니다. "
                      "실제 예: system_ssot.json(공유·큐 뿌리), ask_autoclassify_rules.json(이 분류기 규칙표). "
                      "값을 코드에 박지 말고 읽는 자리만 1원화하세요. — 자동회신(규칙 R-SET)"),
        },
        {
            "id": "R-PATH",
            "kind": "auto_reply",
            "match": ["경로가 어디", "경로는", "파일 위치", "어디에 있", "어느 폴더",
                      "위치 알려", "큐 폴더"],
            "reply": ("경로는 `~/.hermes/config/system_ssot.json` 의 shared_root·queue_root 를 먼저 보세요. "
                      "큐는 그 아래 백로그_큐/ 이고 대기·진행중·보류·완료 네 폴더입니다. "
                      "스크립트는 `~/.hermes/scripts/` 입니다. — 자동회신(규칙 R-PATH)"),
        },
        {
            "id": "R-CMD",
            "kind": "auto_reply",
            "match": ["어떻게 실행", "실행 명령", "명령어 알려", "사용법", "쓰는 법", "how to run"],
            "reply": ("실행 명령은 각 스크립트 머리 docstring 에 있습니다. `python3 <스크립트> --help` "
                      "또는 머리 40줄을 먼저 보세요. 큐는 `python3 ~/.hermes/scripts/queue_board.py list` 입니다. "
                      "— 자동회신(규칙 R-CMD)"),
        },
        {
            "id": "R-DOD",
            "kind": "auto_reply",
            "match": ["완료 기준", "완료기준", "DoD", "검증 방법", "검증은 어떻게", "done 조건"],
            "reply": ("완료 기준(DoD)은 결과·변경 파일·검증 여부 3줄 요약과 함께, 진행 기록에 "
                      "결과·확인 방법·다시 쓸 것·실패 모양·증거 자리 다섯 줄을 남기는 것입니다. "
                      "코드는 .bak 백업 + 문법검사 + HTTP 200 확인 뒤에 완료입니다. — 자동회신(규칙 R-DOD)"),
        },
        {
            "id": "R-QUEUE",
            "kind": "auto_reply",
            "match": ["큐 규칙", "선점 규칙", "티켓 규칙", "반납 규칙", "claim 규칙",
                      "어떤 티켓", "누구 티켓"],
            "reply": ("큐 규칙: owner 가 자기 이름 또는 any 인 티켓만 집고, 같은 target 을 다른 일꾼이 "
                      "진행 중이면 건드리지 않습니다. 선점은 `queue_board.py claim --id <ID> --who <이름>` 이고, "
                      "claim 후 60초 안 done 은 too_quick 으로 반려됩니다. — 자동회신(규칙 R-QUEUE)"),
        },
        {
            "id": "R-WHO",
            "kind": "auto_reply",
            "match": ["담당이 누구", "누가 담당", "owner 확인", "소유자"],
            "reply": ("담당은 티켓 frontmatter 의 owner·claimed_by 를 보세요. 퇴역 이름"
                      "(muse_3·조율팀·gemini_2~5)은 team_bus 가 보내기·받기 모두 차단합니다. "
                      "— 자동회신(규칙 R-WHO)"),
        },
    ],
    "fallback": "escalate",
}


def _load_rules():
    """규칙표 파일이 있으면 기본값 위에 덮어쓴다. 깨진 파일이면 기본값."""
    rules = json.loads(json.dumps(DEFAULT_RULES))  # deep copy
    try:
        with open(RULES_FILE, encoding="utf-8") as f:
            disk = json.load(f)
    except Exception:
        return rules
    if not isinstance(disk, dict):
        return rules
    for k in ("enabled", "fallback"):
        if k in disk:
            rules[k] = disk[k]
    for k in ("escalate_keywords", "rules"):
        if isinstance(disk.get(k), list) and disk[k]:
            rules[k] = disk[k]
    return rules


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def classify(question, ticket=""):
    """질문 한 건을 0토큰으로 분류한다. 반환 dict 는 위 docstring 참고."""
    q = _norm(question)
    if not q:
        return {"kind": "escalate", "rule": "ESC-EMPTY", "reason": "빈 질문"}
    try:
        rules = _load_rules()
    except Exception as e:  # 규칙표가 깨져도 조용히 총괄로 보낸다
        return {"kind": "escalate", "rule": "ESC-RULES-ERROR",
                "reason": "%s: %s" % (type(e).__name__, str(e)[:80])}
    if not rules.get("enabled", True):
        return {"kind": "escalate", "rule": "ESC-DISABLED", "reason": "분류기 꺼짐"}
    low = q.lower()
    # 1) 판단·승인 말이 하나라도 있으면 무조건 에스컬레이션
    for kw in rules.get("escalate_keywords") or []:
        if kw and kw.lower() in low:
            return {"kind": "escalate", "rule": "ESC-APPROVAL",
                    "reason": "판단·승인 말 감지: %s" % kw}
    # 2) 규칙표 패턴 — 처음 맞는 하나만
    for r in rules.get("rules") or []:
        if not isinstance(r, dict) or r.get("kind", "auto_reply") != "auto_reply":
            continue
        for pat in r.get("match") or []:
            if pat and pat.lower() in low:
                return {"kind": "auto_reply", "rule": r.get("id") or "R-?",
                        "reply": _norm(r.get("reply") or ""), "matched": pat}
    # 3) 모르는 질문은 에스컬레이션(오답 회신 0)
    return {"kind": "escalate", "rule": "ESC-UNKNOWN", "reason": "규칙표에 없는 질문"}


# 합성 3건 — 규칙 질문 2건 자동회신, 판단·승인 1건 에스컬레이션, 그리고 오답 0 확인용 함정 3건
SELFTEST = [
    ("설정 추가를 재시작 없이 하려면 어디에 키를 더하나요?", "auto_reply"),
    ("큐 규칙에서 같은 target 겹치면 어떻게 하나요?", "auto_reply"),
    ("이 티켓 오늘 배포 승인해 주시겠어요?", "escalate"),
    ("완료 기준 알려 주세요", "auto_reply"),
    ("예산 늘려도 될까요?", "escalate"),
    ("그거 삭제해도 되나요?", "escalate"),
    ("이번 주 날씨 어때요?", "escalate"),
]


def _selftest():
    bad = 0
    for q, want in SELFTEST:
        got = classify(q)
        ok = got.get("kind") == want
        if not ok:
            bad += 1
        print("%s want=%-10s got=%-10s %-14s %s" % (
            "PASS" if ok else "FAIL", want, got.get("kind"),
            got.get("rule"), q[:48]))
    # 오답 회신 0: auto_reply 로 분류된 것은 반드시 규칙표 id 가 있어야 한다
    for q, want in SELFTEST:
        got = classify(q)
        if got.get("kind") == "auto_reply" and not str(got.get("rule", "")).startswith("R-"):
            print("FAIL auto_reply 인데 규칙 id 없음:", q)
            bad += 1
    print("selftest: %d건 중 실패 %d" % (len(SELFTEST), bad))
    return 0 if bad == 0 else 1


# ---------------------------------------------------------------- 연동(선택)
def _record(topic, ticket, source, text, kind):
    """대화록·티켓에 1줄 남긴다. team_bus 의 기록 함수를 그대로 빌려 쓴다(쓰기 없음)."""
    try:
        sys.path.insert(0, os.path.join(HOME, ".hermes", "scripts"))
        import team_bus
        team_bus._conversation_log(kind, "ac-" + time.strftime("%H%M%S"), topic,
                                   ticket, source, text)
        if ticket:
            team_bus._ticket_append(ticket, "ac-" + time.strftime("%H%M%S"), kind,
                                    source, text)
    except Exception:
        pass


def ask_with_classify(topic, question, source="", ticket=""):
    """team_bus.ask 앞에 0토큰 분류기를 세운 얇은 껍데기.

    auto_reply(설정·규칙 질문)  → 총괄 구독자를 깨우지 않는다.
        대화록·티켓에 자동회신 1줄만 남기고 답장 문장을 돌려준다. 토큰 0.
    escalate(판단·승인·모르는 질문) → 평소대로 team_bus.ask 로 총괄에 올린다.
    team_bus.py 는 import 해서 쓰기만 하고 고치지 않는다
    (같은 파일을 다른 일꾼이 만질 수 있어 동시 수정 금지).
    """
    verdict = classify(question, ticket=ticket)
    if verdict.get("kind") == "auto_reply" and verdict.get("reply"):
        _record(topic, ticket, source, "[자동회신 %s] %s" % (verdict.get("rule"), verdict["reply"]),
                "auto_reply")
        return {"ok": True, "handled": "auto_reply", "classify": verdict,
                "woken": [], "token_cost": 0}
    try:
        sys.path.insert(0, os.path.join(HOME, ".hermes", "scripts"))
        import team_bus
    except Exception as e:
        return {"ok": False, "handled": "escalate", "classify": verdict,
                "detail": "team_bus import 실패: %s" % str(e)[:120]}
    r = team_bus.ask(topic, question, source=source, ticket=ticket)
    return {"ok": bool(r.get("ok")), "handled": "escalate", "classify": verdict,
            "ask": r, "token_cost": 0}


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "--selftest":
        return _selftest()
    if argv[0] == "ask":
        # ask <#토픽> "질문" [--from 이름] [--ticket 번호]
        rest = argv[1:]
        topic = rest[0] if rest and rest[0].startswith("#") else "#총괄"
        if rest and rest[0].startswith("#"):
            rest = rest[1:]
        src_name, tk = "ask_auto", ""
        if "--from" in rest:
            i = rest.index("--from"); src_name = rest[i+1] if i+1 < len(rest) else "ask_auto"; del rest[i:i+2]
        if "--ticket" in rest:
            i = rest.index("--ticket"); tk = rest[i+1] if i+1 < len(rest) else ""; del rest[i:i+2]
        print(json.dumps(ask_with_classify(topic, " ".join(rest), source=src_name, ticket=tk),
                         ensure_ascii=False))
        return 0
    if argv[0] == "--rules":
        print(json.dumps(_load_rules(), ensure_ascii=False, indent=1))
        return 0
    ticket = ""
    if "--ticket" in argv:
        i = argv.index("--ticket")
        ticket = argv[i + 1] if i + 1 < len(argv) else ""
        del argv[i:i + 2]
    print(json.dumps(classify(" ".join(argv), ticket=ticket), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
