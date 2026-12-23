#!/usr/bin/env python3
"""신규 티켓 명명·프로젝트 연속 배정 공용 규칙 (2026-12-22).

규칙
  (a) 신규 티켓 이름은 풀네임+순번만 쓴다. 축약 코드명 금지.
      예) 음악앱-3, 협업관제_큐구조-12, 계정토큰감지기-2
      금지) 261221-AUTH1, 261222-SLIM-P3, PJ-SLIM22, AUTH1
      기존 티켓 이름은 바꾸지 않는다(신규 발행에만 적용).
      --id를 생략하면 시스템 자동 순번(날짜-숫자)이 붙는데 이는
      코드명이 아니므로 허용한다. 단 project:에는 풀네임을 적는다.
  (b) 같은 프로젝트의 다음 순번 티켓은 그 프로젝트를 직전에
      완료한 일꾼에게 연속 배정한다(assign_reason에 기록).

쓰는 곳: qdefer.py(발행 검사), role_assign.py·factory_supervisor.py
(연속 배정). queue_board.py add 직접 경로는 코어 점유 중이라 아직
미강제이며, 점유 해제 후 validate_name()을 그쪽에 이식해야 한다.

사용:
  ticket_naming.py check <이름>     # 풀네임+순번인지 검사
  ticket_naming.py next <풀네임>    # 다음 순번 이름 발급 후보
  ticket_naming.py last <프로젝트>  # 직전 완료자 조회
  ticket_naming.py --selftest
"""
import glob
import os
import re
import sys

ROOT = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
_HANGUL = re.compile(r"[가-힣]")
_LATIN_ABBREV = re.compile(r"[A-Z]{2,}")
_GENERIC_PROJECTS = {"선작업", "기타", "미정", "any", "none", "null", ""}


def validate_name(name):
    """(ok, 사유). 풀네임+순번 형식만 통과시킨다."""
    s = str(name or "").strip()
    if s.endswith(".md"):
        s = s[:-3]
    if not s:
        return False, "이름이 비어 있음"
    if re.fullmatch(r"\d{6}-\d+", s):
        return False, "날짜+숫자는 자동 발급 몫 — --id를 생략하거나 풀네임-순번으로"
    if re.match(r"(?i)PJ[-_]", s) or re.match(r"\d{6}[-_][A-Za-z]", s) \
            or _LATIN_ABBREV.search(s):
        return False, "축약 코드명 금지 — 프로젝트 풀네임+순번으로 (예: 음악앱-3)"
    m = re.fullmatch(r"(.+?)[-_](\d+)", s)
    if not m:
        return False, "순번이 없음 — 풀네임-순번 형식이어야 함 (예: 음악앱-3)"
    full = m.group(1)
    if re.match(r"(?i)PJ[-_]", full) or re.match(r"\d{6}[-_]", full):
        return False, "축약 코드명 접두 금지 — 프로젝트 풀네임으로"
    if _LATIN_ABBREV.search(full):
        return False, "영문 축약 코드명 금지 — 한글 풀네임으로"
    if len(_HANGUL.findall(full)) < 2:
        return False, "풀네임(한글 전체 이름)이 필요함"
    return True, "풀네임+순번"


def title_code_prefix(title):
    """제목 앞 [축약코드] 접두가 있으면 그 코드를, 없으면 ''."""
    m = re.match(r"\s*\[([^\]]{1,40})\]", str(title or ""))
    if not m:
        return ""
    tag = m.group(1).strip()
    if re.fullmatch(r"(?i)PJ[-_][A-Z0-9-_]+", tag):
        return tag
    if re.fullmatch(r"\d{6}-[A-Z][A-Z0-9-_]*", tag):
        return tag
    if re.fullmatch(r"[A-Z]{2,}\d*", tag):
        return tag
    return ""


def parse_fm(txt):
    if not txt.lstrip("\r\n").startswith("---"):
        return {}
    end = txt.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in txt[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*)$", line)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta


def project_key(meta, fname=""):
    """연속 배정용 프로젝트 키. project: 우선, 없으면 id/제목 풀네임."""
    p = str(meta.get("project", "")).strip()
    if p and p not in _GENERIC_PROJECTS:
        return p
    tid = str(meta.get("id", "")).strip() or os.path.basename(fname)
    ok, _ = validate_name(tid)
    if ok:
        return re.fullmatch(r"(.+?)[-_]\d+", tid[:-3] if tid.endswith(".md") else tid).group(1)
    m = re.match(r"\s*\[([^\]]+)\]", str(meta.get("title", "")))
    if m and len(_HANGUL.findall(m.group(1))) >= 2:
        tag = m.group(1).strip()
        mm = re.fullmatch(r"(.+?)[-_]\d+", tag)
        return mm.group(1) if mm else tag
    return ""


def completer_index(root=ROOT, cap=900):
    """{프로젝트: (직전 완료자, 티켓id)}. 완료 최근 cap건만 본다."""
    paths = [p for p in glob.glob(os.path.join(root, "완료", "**", "*.md"),
                                   recursive=True)
             if ".bak" not in os.path.basename(p)]
    paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    best = {}
    for p in paths[:cap]:
        try:
            with open(p, encoding="utf-8", errors="ignore") as f:
                meta = parse_fm(f.read(4000))
        except OSError:
            continue
        if not meta:
            continue
        if str(meta.get("status", "")).strip() in ("취소", "cancelled"):
            continue
        key = project_key(meta, os.path.basename(p))
        if not key:
            continue
        who = ""
        for field in ("completed_by", "claimed_by", "done_by", "assignee", "owner"):
            v = str(meta.get(field, "")).strip()
            if v and v.lower() not in ("any", "미정", "none", "null"):
                who = v
                break
        if not who:
            continue
        when = str(meta.get("completed_at") or meta.get("verified_at") or "")
        stamp = (when, os.path.getmtime(p))
        if key not in best or stamp > best[key][2]:
            best[key] = (who, str(meta.get("id", os.path.basename(p))), stamp)
    return {k: (v[0], v[1]) for k, v in best.items()}


def last_completer(project, root=ROOT):
    hit = completer_index(root).get(str(project).strip())
    return hit[0] if hit else ""


def next_name(project, root=ROOT):
    """풀네임 프로젝트의 다음 순번 이름. 축약 프로젝트명은 거부."""
    proj = str(project or "").strip()
    ok, why = validate_name(proj + "-1")
    if not ok:
        raise ValueError("프로젝트 풀네임이 아님: %s (%s)" % (proj, why))
    pat = re.compile(r"^" + re.escape(proj) + r"[-_](\d+)")
    seq = 0
    for state in ("대기", "진행중", "완료", "보류", "취소"):
        for p in glob.glob(os.path.join(root, state, "**", "*.md"), recursive=True):
            m = pat.match(os.path.basename(p))
            if m:
                seq = max(seq, int(m.group(1)))
    return "%s-%d" % (proj, seq + 1)


def selftest():
    import tempfile
    assert validate_name("음악앱-3")[0]
    assert validate_name("협업관제_큐구조-12")[0]
    assert not validate_name("261221-AUTH1")[0]
    assert not validate_name("261222-SLIM-P3")[0]
    assert not validate_name("PJ-SLIM22")[0]
    assert not validate_name("AUTH1")[0]
    assert not validate_name("261222-1234")[0]
    assert not validate_name("음악앱")[0]
    assert title_code_prefix("[PJ-SLIM22-P3] 버킷 통합") == "PJ-SLIM22-P3"
    assert title_code_prefix("[음악앱-3] 가사 싱크") == ""
    assert title_code_prefix("계정 토큰 감지기") == ""
    with tempfile.TemporaryDirectory() as root:
        for d in ("대기", "완료", "진행중"):
            os.makedirs(os.path.join(root, d))
        with open(os.path.join(root, "완료", "음악앱-2.md"), "w", encoding="utf-8") as f:
            f.write('---\nid: "음악앱-2"\nproject: "음악앱"\nclaimed_by: "keyring"\n'
                    'completed_at: "2026-12-22T07:00:00+09:00"\nstatus: "최종완료"\n---\n본문\n')
        with open(os.path.join(root, "완료", "음악앱-1.md"), "w", encoding="utf-8") as f:
            f.write('---\nid: "음악앱-1"\nproject: "음악앱"\nclaimed_by: "pickle_3"\n'
                    'completed_at: "2026-12-21T07:00:00+09:00"\nstatus: "최종완료"\n---\n본문\n')
        assert last_completer("음악앱", root) == "keyring", completer_index(root)
        assert next_name("음악앱", root) == "음악앱-3"
        assert project_key({"project": "음악앱"}) == "음악앱"
        assert project_key({"id": "음악앱-3"}) == "음악앱"
        try:
            next_name("SLIM", root)
            raise AssertionError("축약 프로젝트명이 통과함")
        except ValueError:
            pass
    print("ticket_naming selftest PASS")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "--help"
    if arg == "--selftest":
        sys.exit(selftest())
    if arg == "check" and len(sys.argv) > 2:
        ok, why = validate_name(sys.argv[2])
        print(("통과: " if ok else "거부: ") + why)
        sys.exit(0 if ok else 1)
    if arg == "next" and len(sys.argv) > 2:
        try:
            print(next_name(sys.argv[2]))
        except ValueError as e:
            print(e)
            sys.exit(1)
        sys.exit(0)
    if arg == "last" and len(sys.argv) > 2:
        print(last_completer(sys.argv[2]) or "직전 완료자 없음")
        sys.exit(0)
    print(__doc__)
    sys.exit(2)
