#!/usr/bin/env python3
"""헤르메스 선작업 질 지킴이 (무토큰).
- 진행중/hermes* 티켓은 stage: 선작업만 허용, 아니면 대기로 반납
- 시작 기록(조사지도 먼저 봤는지, 실제 파일 자리)과 종료 교훈(교훈 한 줄) 칸이 없으면 양식 추가
- 빈칸 수를 로그에 남김. 완료를 막지는 않음(과거 대기 폭증 방지)
"""
import glob, os, re, sys, tempfile
Q = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
LOG = os.path.expanduser("~/.hermes/logs/hermes_prework_guard.log")
START = "\n## 시작 기록 (헤르메스 선작업 필수)\n- 조사지도 먼저 봤는지: \n- 실제 파일 자리: \n- 여태 작업에서 얻은 개선사항: \n"
END = "\n## 종료 교훈 (헤르메스 선작업 필수)\n- 교훈 한 줄: \n- 실제 파일 자리: \n- 개선사항 제안: \n"
def stage_of(text):
    m = re.search(r'(?m)^stage:\s*"?([^"\n]+)"?\s*$', text)
    return m.group(1).strip() if m else ""
def prework_marked(text):
    head=text[:2000]
    return bool(re.search(r'(?m)^prework:\s*"?(1|true|yes)',head,re.I) or re.search(r'(?m)^lane:\s*"?prework',head,re.I) or "[선작업]" in head)
def blanks(text):
    n = 0
    for f in ["조사지도 먼저 봤는지", "실제 파일 자리", "교훈 한 줄"]:
        for m in re.finditer(r'(?m)^\s*[-*]\s*' + re.escape(f) + r'[ \t]*[:：][ \t]*(.*)$', text):
            if not m.group(1).strip():
                n += 1
    return n
def ensure(text):
    added = 0
    if "시작 기록" not in text:
        text += START; added += 1
    if "종료 교훈" not in text:
        text += END; added += 1
    # 실제 파일 자리 칸이 아예 없으면 시작 기록 뒤에 한 줄 추가
    if "실제 파일 자리" not in text:
        text = text.replace("## 시작 기록", "## 시작 기록\n- 실제 파일 자리: ", 1); added += 1
    return text, added
def self_test():
    sample = 'stage: "선작업"\n# 시험\n'
    out, added = ensure(sample)
    assert added == 2 and "실제 파일 자리" in out and "교훈 한 줄" in out
    assert blanks(out) >= 3
    assert stage_of('stage: "실행"\n') == "실행"
    print("self-test ok added=2 blanks=%d" % blanks(out))
def main():
    _args = sys.argv[1:]
    _usage = "사용법: hermes_prework_guard.py [--self-test]  (무인자=선작업 티켓 점검)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return
    if _args == ["--self-test"]:
        self_test(); return
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    moved = templated = blank_total = checked = 0
    for path in sorted(glob.glob(os.path.join(Q, "진행중", "hermes*", "*.md"))):
        checked += 1
        with open(path, encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
        if not prework_marked(text):  # stage 표시만으로는 본티켓이 새므로 명시 표시 필수
            dest = os.path.join(Q, "대기", os.path.basename(path))
            if not os.path.exists(dest):
                os.rename(path, dest); moved += 1
            continue
        new, added = ensure(text)
        if added:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            templated += added; text = new
        blank_total += blanks(text)
    msg = f"checked={checked} moved_to_waiting={moved} templates_added={templated} blank_required_fields={blank_total}"
    print(msg)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(msg + "\n")
if __name__ == "__main__":
    main()
