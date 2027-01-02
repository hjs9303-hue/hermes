#!/usr/bin/env python3
# 무토큰 교훈 지킴이: 시작/종료 칸 부착 + 빈 칸 자동추출 채움 (LLM 없음)
# 2026-12-18 보완: 칸만 붙이고 빈칸이 쌓이던 문제 -> 티켓 본문의 진행 기록·
# 완료 요약에서 근거를 뽑아 "빈 칸만" 채운다. 기존 내용은 덮어쓰지 않고,
# 자동 채움에는 (자동추출) 표시를 붙여 사람이 고칠 수 있게 한다.
# 사용: lesson_guard.py            # 부착+채움 적용 (타이머 기본 동작)
#       lesson_guard.py --preview  # 미리보기만, 파일 수정 없음
#       lesson_guard.py --stats    # 채움률 숫자만
#       옵션: --limit N (최근 완료 N건, 기본 100) --queue-root 경로 (시험용)
import argparse
import datetime
import glob
import os
import re
import sys

Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
LOG = os.path.expanduser("~/.hermes/lesson_guard.log")
START = ("\n\n## 시작 기록 (자동)\n- 조사지도 먼저 봤는지: \n"
         "- 여태 작업에서 얻은 개선사항: \n- 제안함에 남길 것: \n")
END = ("\n\n## 종료 교훈 (자동)\n- 조사기록에 남긴 것: \n- 교훈 한 줄: \n"
       "- 개선사항 제안: \n- 제안함 티켓 번호: \n")
START_FIELDS = ["조사지도 먼저 봤는지", "여태 작업에서 얻은 개선사항", "제안함에 남길 것"]
END_FIELDS = ["조사기록에 남긴 것", "교훈 한 줄", "개선사항 제안", "제안함 티켓 번호"]
MARK = " (자동추출)"
AUTOFILL_MARKERS = ("〔자동 채움〕", "[자동 채움]", "(자동 기록", "(자동추출)")
QUARANTINE_END = "\n\n## 종료 교훈 (격리)\n- 격리 상태: "
BOILERPLATE_VALUES = (
    "다음 일은 이 보고서",
    "같은 일이 오면 이 티켓의 과정과 증거 자리를 먼저 읽는다",
    "문법 검사와 실행 확인을 마침",
    "없었음, 막힌 자리가 기록되지 않아",
    "없음", "없었음", "미확인", "해당없음", "-",
)


def _strip_autofill_lines(body):
    """〔자동 채움〕·[자동 채움]·(자동 기록 줄을 제거한 본문을 돌려준다."""
    out = []
    in_autofill_sec = False
    for ln in (body or "").splitlines():
        if re.match(r"^\s*##\s*진행 기록\s*\(자동 채움", ln):
            in_autofill_sec = True
            continue
        if in_autofill_sec and re.match(r"^\s*##\s", ln):
            in_autofill_sec = False
        if in_autofill_sec:
            continue
        if any(m in ln for m in AUTOFILL_MARKERS):
            continue
        out.append(ln)
    return "\n".join(out)


def _parse_fm(body):
    meta = {}
    if (body or "").startswith("---"):
        parts = body.split("---", 2)
        if len(parts) >= 3:
            for ln in parts[1].splitlines():
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"\'')
    return meta


def _is_boilerplate(val):
    v = (val or "").strip(" -*·\"'")
    if not v:
        return True
    return any(v == bp or v.startswith(bp) for bp in BOILERPLATE_VALUES)


def _is_quarantined_completion(body):
    """261224-5YR-WHY2: 자동 채움·증거 없는 완료는 교훈 추출에서 빼고 격리 표시한다."""
    if os.environ.get("LESSON_QUARANTINE_V1", "1") == "0":
        return False, ""
    meta = _parse_fm(body)
    vstat = (meta.get("verify_status") or meta.get("verify_result") or "").strip().lower()
    if vstat in ("실패", "fail", "거절", "미확인", "unverified", "통과(기록 자동 채움)", "quarantined"):
        return True, f"검증 상태={vstat}"
    if str(meta.get("fake_completion") or "").strip().lower() in ("true", "1", "yes"):
        return True, "가짜 완료 표시"
    clean_body = _strip_autofill_lines(body)
    ev = field_value(clean_body, ["증거 자리", "증거", "검증(방법·증거 자리)"])
    res = field_value(clean_body, ["결과"])
    reuse = field_value(clean_body, ["다시 쓸 것", "교훈 한 줄"])
    has_ev = not _is_boilerplate(ev)
    has_res = not _is_boilerplate(res)
    has_reuse = not _is_boilerplate(reuse)
    five_auto = str(meta.get("five_autofilled") or "").strip()
    if five_auto and not has_ev and not has_res:
        return True, f"자동 채움({five_auto})·실증거 없음"
    if not has_ev and not has_res and not has_reuse:
        return True, "증거·결과 기록 없음"
    return False, ""


def clip(text, limit=220):
    text = re.sub(r"\s+", " ", (text or "")).strip(" -*·")
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


def field_value(body, names):
    """본문에서 '- 이름: 값' 줄의 값을 찾는다 (진행 기록 다섯 줄 등)."""
    for name in names:
        m = re.search(r"(?m)^\s*[-*]?\s*(?:\d{4}-\d{2}-\d{2}T[\d:+]+ \S+:\s*)?"
                      + re.escape(name) + r"\s*[:：—-]\s*(.+)$", body)
        if m and m.group(1).strip():
            return clip(m.group(1))
    return ""


def section_lines(body, title):
    m = re.search(r"(?m)^#{2,3}\s*.*" + re.escape(title) + r".*$", body)
    if not m:
        return []
    rest = body[m.end():]
    m2 = re.search(r"(?m)^#{2,3}\s", rest)
    sec = rest[:m2.start()] if m2 else rest
    return [ln.strip(" -*") for ln in sec.splitlines() if ln.strip(" -*")]


def extract_end(body, ticket_id, proposal_ids):
    """종료 교훈 빈 칸에 넣을 값을 본문 기록에서 뽑는다. 없으면 빈 문자열."""
    clean_body = _strip_autofill_lines(body)
    evidence = field_value(clean_body, ["증거 자리", "증거", "검증(방법·증거 자리)"])
    if _is_boilerplate(evidence):
        evidence = ""
    reuse = field_value(clean_body, ["다시 쓸 것"])
    if _is_boilerplate(reuse):
        reuse = ""  # 양식·자동채움 문구는 교훈이 아니다
    fail_val = field_value(clean_body, ["실패 모양"])
    if _is_boilerplate(fail_val):
        fail_val = ""
    if not fail_val:
        # 완료 기록의 실제 칸 이름은 '교훈/실패 모양'이고 댓글 접두가 붙기도 한다 (2027-01-02 muse_2)
        cands = [clip(m) for m in re.findall(r"교훈/실패 모양\s*[:：]\s*(.+)$", clean_body, re.M)]
        cands = [v for v in cands if len(v) >= 12 and not _is_boilerplate(v) and not v.rstrip().endswith(":")]
        if cands:
            fail_val = max(cands, key=len)
    res_val = field_value(clean_body, ["결과"])
    if _is_boilerplate(res_val):
        res_val = ""
    lesson = reuse or fail_val or res_val
    improve_lines = section_lines(clean_body, "다음에 고칠 개선점") or section_lines(clean_body, "개선점")
    improve = clip(improve_lines[0]) if improve_lines and not _is_boilerplate(improve_lines[0]) else ""
    if not improve and fail_val:
        improve = clip("실패 모양 재발 방지: " + fail_val)
    return {
        "조사기록에 남긴 것": ("증거 자리: " + evidence) if evidence else "",
        "교훈 한 줄": lesson,
        "개선사항 제안": improve,
        "제안함 티켓 번호": proposal_ids.get(ticket_id, ""),
    }


def extract_start(body):
    refs = [ln for ln in section_lines(body, "조사지도 참조") if len(ln) > 5]
    scout = section_lines(body, "지원팀 사전 조사") or section_lines(body, "선작업 결과")
    improve = ""
    for ln in scout:
        if "요약" not in ln and len(ln) > 15:
            improve = clip(ln)
            break
    return {
        "조사지도 먼저 봤는지": ("예 — 조사지도 참조 %d건" % len(refs)) if refs else "",
        "여태 작업에서 얻은 개선사항": improve,
        "제안함에 남길 것": "",
    }


def fill_blank_fields(text, section_title, values):
    """해당 절 안의 빈 필드 줄만 채운다. 채운 칸 수를 돌려준다."""
    m = re.search(r"(?m)^## " + re.escape(section_title) + r".*$", text)
    if not m:
        return text, 0
    rest = text[m.end():]
    m2 = re.search(r"(?m)^## ", rest)
    sec = rest[:m2.start()] if m2 else rest
    tail = rest[m2.start():] if m2 else ""
    filled = 0
    for field, value in values.items():
        if not value:
            continue
        pat = re.compile(r"(?m)^(\s*[-*]\s*" + re.escape(field) + r"[ \t]*[:：])[ \t]*$")
        sec, n = pat.subn(lambda mm: mm.group(1) + " " + value + MARK, sec, count=1)
        filled += n
    return text[:m.end()] + sec + tail, filled


def ticket_id_of(path, body):
    m = re.search(r'(?m)^id:\s*"?([^"\n]+)"?\s*$', body)
    if m:
        return m.group(1).strip()
    m = re.search(r"(2612\d\d-[A-Za-z0-9]+)", os.path.basename(path))
    return m.group(1) if m else ""


def proposal_index(queue_root):
    """제안함 파일명·본문에 적힌 티켓 번호 -> 제안함 파일명."""
    index = {}
    for f in glob.glob(os.path.join(queue_root, "제안함", "*.md")):
        name = os.path.basename(f)
        for tid in re.findall(r"2612\d\d-[A-Za-z0-9]+", name):
            index.setdefault(tid, name)
    return index


def read(path):
    with open(path, encoding="utf-8", errors="ignore") as fh:
        return fh.read()


def stats(queue_root, limit):
    prog = sorted(glob.glob(os.path.join(queue_root, "진행중", "*", "*.md")))
    done = sorted(glob.glob(os.path.join(queue_root, "완료", "**", "*.md"), recursive=True),
                  key=lambda f: os.path.getmtime(f), reverse=True)[:limit]

    def rate(files, title, fields):
        has = filled = cells = cell_filled = 0
        for f in files:
            body = read(f)
            m = re.search(r"(?m)^## " + re.escape(title) + r".*$", body)
            if not m:
                continue
            has += 1
            rest = body[m.end():]
            m2 = re.search(r"(?m)^## ", rest)
            sec = rest[:m2.start()] if m2 else rest
            any_filled = False
            for field in fields:
                mm = re.search(r"(?m)^\s*[-*]\s*" + re.escape(field) + r"[ \t]*[:：][ \t]*(.*)$", sec)
                if mm:
                    cells += 1
                    if mm.group(1).strip():
                        cell_filled += 1
                        any_filled = True
            filled += 1 if any_filled else 0
        return has, filled, cells, cell_filled

    s = rate(prog, "시작 기록", START_FIELDS)
    e = rate(done, "종료 교훈", END_FIELDS)
    print("진행중 %d건 중 시작 기록 칸 %d건, 하나라도 채움 %d건, 칸 채움 %d/%d"
          % (len(prog), s[0], s[1], s[3], s[2]))
    print("최근 완료 %d건 중 종료 교훈 칸 %d건, 하나라도 채움 %d건, 칸 채움 %d/%d"
          % (len(done), e[0], e[1], e[3], e[2]))
    return s, e


def run(queue_root, limit, apply):
    proposals = proposal_index(queue_root)
    n_attach_start = n_attach_end = n_fill_start = n_fill_end = 0
    changed = []

    for f in sorted(glob.glob(os.path.join(queue_root, "진행중", "*", "*.md"))):
        body = read(f)
        new = body
        if "## 시작 기록" not in new:
            new += START
            n_attach_start += 1
        new, n = fill_blank_fields(new, "시작 기록", extract_start(body))
        n_fill_start += n
        if new != body:
            changed.append(f)
            if apply:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(new)

    done = sorted(glob.glob(os.path.join(queue_root, "완료", "**", "*.md"), recursive=True),
                  key=lambda f: os.path.getmtime(f), reverse=True)[:limit]
    n_quarantined = 0
    for f in done:
        body = read(f)
        new = body
        q_flag, q_reason = _is_quarantined_completion(body)
        if q_flag:
            n_quarantined += 1
            if "[격리:" not in new:
                if "## 종료 교훈" not in new:
                    new += QUARANTINE_END + f"[격리: {q_reason} — 교훈 추출 제외]\n"
                else:
                    new += f"\n- 격리 상태: [격리: {q_reason} — 교훈 추출 제외]\n"
            if new != body:
                changed.append(f)
                if apply:
                    with open(f, "w", encoding="utf-8") as fh:
                        fh.write(new)
            continue
        if "## 종료 교훈" not in new:
            new += END
            n_attach_end += 1
        values = extract_end(body, ticket_id_of(f, body), proposals)
        new, n = fill_blank_fields(new, "종료 교훈", values)
        n_fill_end += n
        if new != body:
            changed.append(f)
            if apply:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(new)

    mode = "적용" if apply else "미리보기"
    print("%s: 시작칸 부착 %d, 종료칸 부착 %d, 시작칸 채움 %d칸, 종료칸 채움 %d칸, 격리 제외 %d건, 바뀔 파일 %d건"
          % (mode, n_attach_start, n_attach_end, n_fill_start, n_fill_end, n_quarantined, len(changed)))
    if apply:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(datetime.datetime.now().isoformat()
                     + " start=%d end=%d fill_start=%d fill_end=%d quarantined=%d back=0\n"
                     % (n_attach_start, n_attach_end, n_fill_start, n_fill_end, n_quarantined))
    return changed


def main():
    ap = argparse.ArgumentParser(description="무토큰 교훈 지킴이")
    ap.add_argument("--preview", action="store_true", help="미리보기만")
    ap.add_argument("--apply", action="store_true", help="적용 (기본 동작과 같음)")
    ap.add_argument("--stats", action="store_true", help="채움률만")
    ap.add_argument("--limit", type=int, default=100, help="최근 완료 몇 건까지 볼지")
    ap.add_argument("--queue-root", default=Q)
    args = ap.parse_args()
    if args.stats:
        stats(args.queue_root, args.limit)
        return 0
    run(args.queue_root, args.limit, apply=not args.preview)
    return 0


if __name__ == "__main__":
    sys.exit(main())
