#!/usr/bin/env python3
# 261221 muse_4 무토큰: 중복 티켓 병합 실행 — 대표에 기록, 중복은 ready=false+병합표시 (취소/삭제 없음)
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import pathlib, re, sys, time
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
APPLY = "--apply" in sys.argv
def parse(p):
    txt = p.read_text(encoding="utf-8", errors="ignore")
    m = {}
    fm = re.match(r"---\n(.*?)\n---", txt, re.S)
    if fm:
        for line in fm.group(1).splitlines():
            mm = re.match(r'([\w_]+):\s*"?([^"]*)"?\s*$', line)
            if mm: m[mm.group(1)] = mm.group(2)
    return m, txt
def main():
    waiting = qdb_query.list_paths(ROOT, "대기")
    seen, merged = {}, []
    for p in waiting:
        m, txt = parse(p)
        title = re.sub(r"\s+", " ", m.get("title", "")).strip().lower()
        tid = m.get("id", p.name)
        if not title: continue
        if title not in seen:
            seen[title] = (tid, p); continue
        rep_id, rep_p = seen[title]
        if m.get("merged_into") == rep_id: continue
        merged.append((tid, rep_id))
        if not APPLY: continue
        stamp = time.strftime("%Y-%m-%d %H:%M")
        # 대표에 기록 (중복 방지 태그)
        rep_txt = rep_p.read_text(encoding="utf-8", errors="ignore")
        tag = f"[병합흡수:{tid}]"
        if tag not in rep_txt:
            with rep_p.open("a", encoding="utf-8") as f:
                f.write(f"\n- {stamp} 자동병합 {tag}: 중복 티켓 {tid} 내용을 대표에서 함께 처리\n")
        # 중복 티켓: ready=false, merged_into 기록, 본문 표시
        new = txt
        if re.search(r'(?m)^ready:', new):
            new = re.sub(r'(?m)^ready:.*$', 'ready: "false"', new, count=1)
        else:
            new = re.sub(r'(?m)^---\n', '---\nready: "false"\n', new, count=1)
        if "merged_into:" not in new:
            new = re.sub(r'(?m)^---\n', f'---\nmerged_into: "{rep_id}"\n', new, count=1)
        if "not_ready_reason:" not in new[:2000] and new.startswith("---\n"):
            # 261225: ready:false에는 사유를 함께 남겨 고아 ready:false가 되지 않게 한다
            new = new.replace("---\n", f'---\nnot_ready_reason: "중복 병합 → {rep_id}"\n', 1)
        if "[중복병합실행]" not in new:
            new += f"\n- {stamp} 자동조율 [중복병합실행]: 대표 {rep_id} 에 병합, ready=false (취소 아님)\n"
        p.write_text(new, encoding="utf-8")
    print(f"결과: 중복 병합 {'실행' if APPLY else '미리보기'} {len(merged)}건 {merged}")
if __name__ == "__main__": main()
