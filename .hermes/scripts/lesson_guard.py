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
    evidence = field_value(body, ["증거 자리", "증거"])
    reuse = field_value(body, ["다시 쓸 것"])
    if reuse.startswith("다음 일은 이 보고서"):
        reuse = ""  # 양식 문구는 교훈이 아니다
    lesson = reuse or field_value(body, ["실패 모양"]) or field_value(body, ["결과"])
    improve_lines = section_lines(body, "다음에 고칠 개선점") or section_lines(body, "개선점")
    improve = clip(improve_lines[0]) if improve_lines else ""
    if not improve:
        fail = field_value(body, ["실패 모양"])
        if fail and not fail.startswith(("없었음", "없음")):
            improve = clip("실패 모양 재발 방지: " + fail)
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
    for f in done:
        body = read(f)
        new = body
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
    print("%s: 시작칸 부착 %d, 종료칸 부착 %d, 시작칸 채움 %d칸, 종료칸 채움 %d칸, 바뀔 파일 %d건"
          % (mode, n_attach_start, n_attach_end, n_fill_start, n_fill_end, len(changed)))
    if apply:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(datetime.datetime.now().isoformat()
                     + " start=%d end=%d fill_start=%d fill_end=%d back=0\n"
                     % (n_attach_start, n_attach_end, n_fill_start, n_fill_end))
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
