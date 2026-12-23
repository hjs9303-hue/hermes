#!/usr/bin/env python3
import json, os, sqlite3, sys, urllib.request
DB = "/home/fred9303/hot_cache/wrong_answers.db"
USAGE = "사용법: daily_quiz_5.py  (무인자만 오늘의 5문제 생성)"
def main():
    # 261220-959: 도움말·오타 인자에는 비밀값 읽기·네트워크 호출을 하지 않는다
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); return 0
    if args:
        print(USAGE, file=sys.stderr); return 2
    subjects = ["재료역학", "열역학", "유체역학", "기계재료", "유압기기"]
    try:
        if os.path.exists(DB):
            con = sqlite3.connect(DB, timeout=15)
            rows = con.execute("SELECT subject, COUNT(*) FROM wrongs GROUP BY subject ORDER BY 2 DESC LIMIT 3").fetchall()
            con.close()
            # 261220-1284: 숫자·빈 과목명은 빼고 글자 과목만 쓴다(생성 전체 중단 방지)
            picked = [r[0].strip() for r in rows if r and isinstance(r[0], str) and r[0].strip()]
            if picked: subjects = picked
    except Exception as e:
        print(json.dumps({"ok": False, "why": "오답 기록을 읽지 못했어요", "error": type(e).__name__}, ensure_ascii=False), file=sys.stderr)
        return 1
    prompt = f"부산교통공사 운전직(9급) 대비용으로 {', '.join(subjects)} 핵심 개념 5문제(4지선다+정답+한줄해설)를 구어체로 깔끔하게 만들어줘."
    try:
        from hermes_secrets import read as _hs_read  # 비밀 단일 입구
        headers = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
        req = urllib.request.Request("http://127.0.0.1:8090/ask", data=json.dumps({"prompt": prompt, "model": "nvidia/nemotron-3.5-bolt-e4b"}).encode(), headers=headers)
        text = urllib.request.urlopen(req, timeout=45).read().decode()
    except Exception as e:
        # 261220-959: 호출 실패를 traceback·성공으로 숨기지 않는다
        print(json.dumps({"ok": False, "why": "문제 생성 호출이 실패했어요", "error": type(e).__name__}, ensure_ascii=False), file=sys.stderr)
        return 1
    if not text.strip():
        print(json.dumps({"ok": False, "why": "문제 생성 응답이 비었어요"}, ensure_ascii=False), file=sys.stderr)
        return 1
    # 오류 JSON 응답을 문제인 것처럼 성공으로 내보내지 않는다
    try:
        _j = json.loads(text)
    except Exception:
        _j = None
    if isinstance(_j, dict) and (_j.get("ok") is False or _j.get("error")):
        print(json.dumps({"ok": False, "why": "문제 생성 응답이 오류예요"}, ensure_ascii=False), file=sys.stderr)
        return 1
    # 261220-1073: 브리지 /ask 는 {"ok":true,...,"answer":"..."} 봉투로 답한다.
    # 봉투를 그대로 인쇄하면 문제 대신 JSON 이 나가므로 answer 본문만 꺼낸다.
    if isinstance(_j, dict):
        _ans = _j.get("answer")
        if not isinstance(_ans, str) or not _ans.strip():
            print(json.dumps({"ok": False, "why": "문제 생성 응답에 문제 본문이 없어요"}, ensure_ascii=False), file=sys.stderr)
            return 1
        text = _ans
    if not text.strip():
        print(json.dumps({"ok": False, "why": "문제 생성 응답이 비었어요"}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(text)
    return 0
if __name__ == "__main__": sys.exit(main())
