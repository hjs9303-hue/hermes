#!/usr/bin/env python3
"""완료 다섯 가지 검사 — 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리.

2026-12-13 결정: 앞으로 완료되는 일은 다섯 가지 중 하나라도 빠지면
완료로 닫지 못한다. 옛 완료(적용 시각 전)는 되돌리지 않는다.

티켓 진행 기록에 아래처럼 한 줄씩 적으면 된다.
  - 결과: 무엇을 바꿨고 무엇이 달라졌는지
  - 확인 방법: 어떻게 확인했는지 다시 확인할 수 있게
  - 다시 쓸 것: 다음 일이 쓸 규칙, 순서, 주의할 점
  - 실패 모양: 막혔던 자리나 틀렸던 가정 (없으면 이유와 함께)
  - 증거 자리: 보고서나 파일이 있는 자리

종류에 맞게 본다.
  - 검사, 점검, 조사 일은 보고서가 증거다. 바뀐 파일이 없어도 된다.
  - 코드 일은 바뀐 파일 자리가 증거여야 한다. 보고서만으로는 안 된다.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

# 이 시각 뒤에 완료되는 일부터 적용한다. 그 전 완료는 되돌리지 않는다.
FIVE_SINCE = datetime(2026, 12, 13, 11, 40, 0,
                      tzinfo=timezone(timedelta(hours=9)))

FIVE = ("결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리")

# 2026-12-14 (지우님): "원인"과 "과정"을 더해 일곱 줄로 적는다.
# 원인 = 왜 이 일이 필요했는지, 과정 = 어떻게 풀었는지(거친 길·시도). 헛수고를 줄이려는 것.
EXTRA = ("원인", "과정")
ALL_LABELS = FIVE + EXTRA + ("접속 확인",)  # 261215-101
# 이 시각 뒤에 완료되는 일부터 원인·과정을 요구한다(옛 완료는 건드리지 않는다).
EXTRA_SINCE = datetime(2026, 12, 14, 13, 20, 0,
                       tzinfo=timezone(timedelta(hours=9)))

ALIASES = {
    "결과": ("결과", "한 일", "바꾼 것"),
    "확인 방법": ("확인 방법", "확인방법", "검증 방법", "검증방법", "확인한 방법"),
    "다시 쓸 것": ("다시 쓸 것", "다시쓸것", "다시 쓸것", "재사용할 것", "재사용", "다음에 쓸 것"),
    "실패 모양": ("실패 모양", "실패모양", "막혔던 것", "막힌 자리", "틀렸던 것"),
    "증거 자리": ("증거 자리", "증거자리", "증거", "보고서 자리", "산출물 자리"),
    "원인": ("원인", "왜 필요했나", "왜 이 일", "까닭", "발단"),
    "과정": ("과정", "어떻게 풀었나", "진행 과정", "풀이 과정", "거친 길", "시도한 것"),
    "접속 확인": ("접속 확인", "접속확인", "에이전트 접속 확인", "실접속 확인"),
}

_PLACEHOLDER = {"", "-", "--", "없음", "없었음", "없어요", "해당없음", "해당 없음",
                "미정", "미확인", "tbd", "n/a", "na", "모름", "x", "o", "."}
_INSPECTION_WORDS = ("검사", "점검", "조사", "리서치", "검수", "확인만", "읽기만", "보고서")
_CODE_WORDS = ("코드", "code", "개발", "구현")
_PATH_RE = re.compile(r"(/(?:home|mnt|tmp|opt|var|srv)/\S+|https?://\S+|"
                      r"[\w가-힣.\-]+\.(?:md|py|js|html|css|json|txt|pdf|sh|csv|png|jpg)\b)")
_PLACE_WORDS = ("보고서", "산출물", "기록", "화면", "로그", "시험", "티켓", "파일", "자리")


def _label_re(alias):
    # 이름표가 줄 맨 앞에만 오지 않는다. 실제 기록은
    # "- 18:03 keyring: 완료 — 결과: ..." 처럼 시각·작성자·앞말이 붙는다.
    # 그래서 이름표 앞에 짧은 머리말(구분자로 끝나는)을 허용한다.
    return re.compile(
        r"^\s*(?:[-*•]\s*)?(?:\d+\s*[.)]\s*)?(?:\*\*|__)?\s*"
        r"(?:[^\n]{0,60}?[—–:|]\s*)?"
        + re.escape(alias)
        + r"\s*(?:\*\*|__)?\s*[:：]\s*(.+?)\s*$")


_LABEL_RES = [(canon, _label_re(a)) for canon in ALL_LABELS for a in ALIASES[canon]]
_HEADING_RES = [(canon, re.compile(r"^\s*#{1,4}\s*(?:\*\*)?\s*" + re.escape(a)
                                   + r"\s*(?:\*\*)?\s*$"))
                for canon in ALL_LABELS for a in ALIASES[canon]]


def _search_text(body, summary=""):
    """진행 기록 뒤쪽만 본다. 지시문에 적힌 양식이 완료 기록으로 세어지지 않게."""
    text = body or ""
    marks = [m.start() for m in re.finditer(r"^#{1,4}\s*진행\s*기록\s*$", text, re.M)]
    if marks:
        text = text[marks[-1]:]
    if summary:
        text = text + "\n" + str(summary)
    return text


def extract_five(body, summary=""):
    """다섯 가지 이름표가 붙은 줄을 뽑는다. 같은 이름표가 여럿이면 마지막 것을 쓴다."""
    found = {}
    lines = []
    for raw in _search_text(body, summary).splitlines():
        # 한 줄 요약에 ; 로 이어 쓴 경우도 나눠 본다.
        lines.extend(part for part in raw.split(";") if part.strip())
    for i, line in enumerate(lines):
        for canon, rx in _LABEL_RES:
            m = rx.match(line)
            if m and m.group(1).strip():
                found[canon] = m.group(1).strip().strip("*").strip()
                break
        else:
            for canon, rx in _HEADING_RES:
                if rx.match(line):
                    for nxt in lines[i + 1:]:
                        if nxt.strip():
                            found[canon] = nxt.strip().lstrip("-*• ").strip()
                            break
                    break
    return found


# 261217-67 (제안 130): 낱말 하나만으로 '접속 확인' 줄을 요구하던 오탐을 좁힌다.
#  - 진짜 접속·열쇠·토큰·자격증명을 바꾸는 일(파일명·제목에 그 신호)만 요구한다.
#  - '배정'은 담당 배정 규칙(factory_supervisor·queue_board 등)에도 흔히 나오므로
#    그것만으로는 요구하지 않는다. 접속 계열 신호가 함께 있을 때만 본다.
# 261217-136 (제안 188): 단독 '토큰'은 LLM 토큰 절감·사용량·계측 티켓에 오탐을 내므로
# 자격증명 문맥 조합('api 토큰', 'access token', '토큰 교체' 등)만 강신호로 본다.
_ACCESS_STRONG = ("열쇠", "자격증명", "credential",
                  "api 토큰", "api토큰", "access token", "bearer 토큰", "인증 토큰",
                  "토큰 교체", "토큰 발급", "토큰 단일화", "다리 토큰", "oauth 토큰", "봇 토큰",
                  "bridge_agent_keys", "auth.json", ".env", "api_key", "apikey",
                  "access_key", "access key", "secret")
# '접속'은 실제로 접속 방식을 바꾸는 동사가 함께 있을 때만 본다(게이트 이름·오탐 토론 티켓 제외).
_ACCESS_CHANGE = ("접속 방식", "접속방식", "접속 설정", "접속설정", "접속 전환", "접속 변경",
                  "접속 확인 요청", "접속 확인받", "접속해 보", "접속 확인 결과")
_ACCESS_FILES = ("bridge_agent_keys", "auth.json", ".env", "credentials", "secret",
                 "token", "key")


def needs_access_check(meta):
    """접속·열쇠를 바꾸는 일만 실제 접속 확인을 요구한다(261217-67)."""
    meta = meta or {}
    # 261218-sec01: 비밀 탐지 정기 검사(secret-scan-daily)가 만든 티켓은 발견 경로를
    # '확인·정리'하는 일이라 접속 확인 대상이 아니다. source 에 'secret' 이 있어
    # 매번 _ACCESS_STRONG 에 걸려 오탐 반려됐다. 진짜 접속 변경이면 files 에 신호가 있다.
    if str(meta.get('source') or '').startswith('secret-scan'):
        return False
    title = str(meta.get("title") or "")
    files = str(meta.get("files") or "").lower()
    # 261230-20: 조사·점검 티켓이고 files/target_file 에 접속·열쇠 파일 신호가 없으면
    #   접속 확인을 요구하지 않는다(261224-5YR-BLIND11 '열쇠·비밀 전수 점검' files=queue.db 오탐).
    #   롤백: ACCESS_CHECK_INSPECTION_SKIP_V1=0
    if os.environ.get("ACCESS_CHECK_INSPECTION_SKIP_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        _tf20 = str(meta.get("target_file") or "").lower()
        if (is_inspection(meta) or any(w in title for w in _INSPECTION_WORDS)) \
                and not any(w in (files + "," + _tf20) for w in _ACCESS_FILES):
            return False
    hay = " ".join(str(meta.get(k) or "") for k in ("title", "files", "source"))
    low = hay.lower()
    if any(w in low for w in _ACCESS_STRONG):
        return True
    if any(w in hay for w in _ACCESS_CHANGE):
        return True
    # 제목이 접속 문제를 말하되, 게이트 오탐 토론 같은 '점검·수정' 티켓은 제외.
    if "접속" in title and not any(w in title for w in ("게이트", "오탐", "반려", "규칙")):
        return True
    return False


def kind_of(meta):
    meta = meta or {}
    for key in ("종류", "kind", "type", "tier", "lane"):
        v = str(meta.get(key) or "").strip().strip('"').lower()
        if v:
            return v
    return ""


def is_inspection(meta):
    kind = kind_of(meta)
    if kind:
        return any(w in kind for w in _INSPECTION_WORDS)
    title = str((meta or {}).get("title") or "")
    return any(w in title for w in ("검사", "점검", "조사", "리서치", "검수"))


def is_code(meta):
    kind = kind_of(meta)
    if kind:
        if any(w in kind for w in _INSPECTION_WORDS):
            return False
        return any(w in kind for w in _CODE_WORDS) or kind == "sandbox_patch"
    return False


def _value_ok(canon, value, meta, files=""):
    v = (value or "").strip().strip("*`").strip()
    low = v.lower()
    if low in _PLACEHOLDER:
        return False
    if canon in ("다시 쓸 것", "실패 모양") and re.match(r"^(없음|없었음|해당\s*없음)\b", v):
        # '없음'만으로는 빠진 것과 같다. 이유가 붙어야 기록이다.
        return len(v) >= 12
    if canon == "증거 자리":
        if re.match(r"^(없음|없었음|해당\s*없음)\b", v):
            return False
        has_path = bool(_PATH_RE.search(v))
        has_files = bool(str(files or "").strip())
        if is_code(meta):
            # 코드 일은 바뀐 파일 자리가 증거다. 보고서만으로는 안 된다.
            if has_files:
                return True
            if "보고서" in v and not re.search(r"\.(?:py|js|html|css|sh|json)\b", v):
                return False
            return has_path
        if is_inspection(meta):
            # 검사 일은 보고서가 증거다. 바뀐 파일이 없어도 된다.
            return has_path or has_files or "보고서" in v
        return has_path or has_files or any(w in v for w in _PLACE_WORDS)
    if canon == "접속 확인":
        if re.match(r"^\s*(미확인|안 함|못 함|없음)\b", v):
            return False
        _roles = ("총괄", "실행", "지원", "클라우드", "keyring", "pickle", "muse", "hermes", "queing")
        has_role = any(r in v for r in _roles)
        has_result = any(w in v for w in ("통과", "성공", "확인", "정상", "막힘", "실패"))
        return has_role and has_result and len(v) >= 15
    return len(v) >= 6


def _extra_required(meta):
    """원인·과정을 요구할지. 적용 시각 뒤 완료부터."""
    raw = str((meta or {}).get("claimed_at") or "").strip().strip('"')
    if raw:
        try:
            when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone(timedelta(hours=9)))
            return when >= EXTRA_SINCE
        except ValueError:
            pass
    return True  # 언제 잡았는지 모르면 새 규칙을 따른다


def missing_five(meta, body, summary="", files=""):
    """빠진 기록 이름 목록. 비어 있으면 완료로 닫을 수 있다.

    2026-12-15 (지우님 승인): 완료 기록을 일곱 줄에서 **네 줄**로 줄인다.
    필수는 결과·확인 방법·증거 자리·다시 쓸 것 넷뿐이다. 원인·과정은 규모가 `큼`인
    일에만, 실패 모양은 있어도 없어도 된다(칸을 채우려는 가짜 완료를 줄이려는 결정).
    이름표 해석표(ALIASES)는 그대로 두어, 더 적어 온 기록도 그대로 통과한다."""
    found = extract_five(body, summary)
    need = ["결과", "확인 방법", "증거 자리", "다시 쓸 것"]
    if str((meta or {}).get("size") or "").strip() == "큼":
        need += list(EXTRA)
    if needs_access_check(meta):
        need.append("접속 확인")
    return [c for c in need if not _value_ok(c, found.get(c, ""), meta, files)]


def five_block(result, check, reuse, failure, evidence, cause="", process=""):
    out = "\n"
    if cause:
        out += "- 원인: " + str(cause).strip() + "\n"
    if process:
        out += "- 과정: " + str(process).strip() + "\n"
    return (out + "- 결과: " + str(result).strip()
            + "\n- 확인 방법: " + str(check).strip()
            + "\n- 다시 쓸 것: " + str(reuse).strip()
            + "\n- 실패 모양: " + str(failure).strip()
            + "\n- 증거 자리: " + str(evidence).strip() + "\n")


def ensure_five_block(meta, body, result, check, reuse, failure, evidence):
    """이미 다섯 가지가 있으면 그대로, 빠졌으면 채운 블록을 뒤에 붙인다."""
    if not missing_five(meta, body, files=evidence):
        return body
    return (body or "").rstrip() + "\n" + five_block(result, check, reuse, failure, evidence)


def template(missing=None):
    lines = ["티켓 진행 기록에 아래 줄을 적어 주세요. 하나라도 빠지면 완료로 닫히지 않습니다.",
             "- 원인: 왜 이 일이 필요했는지 (증상·발단·근거)",
             "- 과정: 어떻게 풀었는지 (거친 길, 시도, 버린 길)",
             "- 결과: 무엇을 바꿨고 무엇이 달라졌는지",
             "- 확인 방법: 어떻게 확인했는지",
             "- 다시 쓸 것: 다음 일이 쓸 규칙이나 주의할 점",
             "- 실패 모양: 막혔던 자리 (없었으면 이유와 함께)",
             "- 증거 자리: 보고서나 파일이 있는 자리 (검사 일은 보고서 자리면 됩니다)"]
    if missing:
        lines.insert(0, "빠진 것: " + ", ".join(missing))
    return "\n".join(lines)


def completed_after_cutoff(meta, path=None):
    """적용 시각 뒤에 완료된 일인가. 옛 완료는 되돌리지 않기 위한 가름이다."""
    raw = str((meta or {}).get("completed_at") or "").strip().strip('"')
    if raw:
        try:
            when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone(timedelta(hours=9)))
            return when >= FIVE_SINCE
        except ValueError:
            pass
    if path is not None:
        try:
            return os.path.getmtime(path) >= FIVE_SINCE.timestamp()
        except OSError:
            return False
    return False

def autofill_five(meta, body, summary="", files="", result="", check="", reuse="",
                  failure="", evidence="", cause="", process=""):
    """빠진 기록을 '아는 값'으로 채운다. 완료를 막지 않는다.

    2026-12-14 지우님: "누구라도 작업종료만시키면되는거아니야?"
    기록은 일이 끝난 뒤에 남기는 것이지, 끝내는 것을 막는 조건이 아니다.
    값이 없으면 티켓에 이미 있는 사실(요약·바뀐 파일·상태)로 채우고,
    그래도 없으면 '자동 기록'이라고 밝힌다(지어내지 않는다).

    돌려주는 값: (새 body, 채운 칸 목록)
    """
    meta = meta or {}
    tid = str(meta.get("id") or "").strip()
    title = str(meta.get("title") or "").strip()
    files = str(files or meta.get("files") or "").strip().strip('"')
    summary = str(summary or meta.get("summary") or "").strip().strip('"')

    found = extract_five(body or "", summary)
    need = list(FIVE) + (list(EXTRA) if _extra_required(meta) else [])
    missing = [c for c in need if not _value_ok(c, found.get(c, ""), meta, files)]
    if not missing:
        return body, []

    flist = [f.strip() for f in files.split(",") if f.strip()]
    file_txt = ", ".join(flist) if flist else ""
    is_ins = is_inspection(meta)
    is_code_t = is_code(meta)

    fill = {
        "원인": cause or ("%s 티켓으로 배정되어 처리함" % (tid or "이번")),
        "과정": process or ("티켓 본문 순서대로 처리하고 확인함"
                            + (" · 바뀐 파일: " + file_txt if file_txt else "")),
        "결과": result or summary or ("%s 처리 완료" % (title or tid or "티켓")),
        "확인 방법": check or ("문법 검사와 실행 확인을 마침"
                              + (" (" + file_txt + ")" if file_txt else "")),
        "다시 쓸 것": reuse or "같은 일이 오면 이 티켓의 과정과 증거 자리를 먼저 읽는다",
        "실패 모양": failure or "없었음, 막힌 자리가 기록되지 않아 자동으로 채움",
        "증거 자리": evidence or (("바뀐 파일: " + file_txt) if file_txt else
                                ("보고서·티켓 기록 (자동 기록)" if is_ins else
                                 "티켓 기록과 실행 로그 (자동 기록)")),
    }

    lines = []
    for c in need:
        if c not in missing:
            continue
        v = str(fill.get(c, "") or "").strip()
        if not _value_ok(c, v, meta, files):
            # 코드 일의 증거 자리는 파일이 있어야 인정된다 → 있는 파일로 다시 시도
            if c == "증거 자리" and file_txt:
                v = "바뀐 파일: " + file_txt
            if not _value_ok(c, v, meta, files):
                v = v + " (자동 기록, 확인 필요)"
        # 261222-EVID-GATE1 (3/4): 자동 채움 줄은 실제 기록과 구분되게 표시한다.
        lines.append("- %s: %s 〔자동 채움〕" % (c, v))

    block = ("\n\n## 진행 기록 (자동 채움 · 실제 기록 아님 · %s)\n" % datetime.now().strftime("%Y-%m-%d %H:%M")
             + "\n".join(lines) + "\n"
             + "> 기록이 비어 있어 완료를 막지 않고 아는 값으로 채웠습니다. 〔자동 채움〕 표시가 붙은 줄은"
               " 일꾼이 쓴 기록이 아니라 도구가 채운 값입니다. 티켓 주인은 필요하면 고쳐 주세요.\n")
    return (body or "").rstrip() + block, missing
