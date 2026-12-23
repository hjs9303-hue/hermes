#!/usr/bin/env python3
import argparse, json, subprocess, sys, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
def main():
    ap = argparse.ArgumentParser(description="Read wrong question photo via /vision and log to exam_wrong_log")
    ap.add_argument("image")
    ap.add_argument("--exam", default="모의고사")
    ap.add_argument("--qno", type=int, default=0)
    ap.add_argument("--subject", default="기계일반")
    args = ap.parse_args()
    # 261220-ss1342: 음수 번호·빈 값은 해설 호출 전에 거부한다(기록 조용한 누락 방지)
    if args.qno < 0:
        ap.error("--qno는 0 이상이어야 합니다")
    if not str(args.image or "").strip():
        ap.error("사진 경로가 비었습니다")
    if args.qno > 0 and (not str(args.exam or "").strip() or not str(args.subject or "").strip()):
        ap.error("기록할 시험명·과목은 비울 수 없습니다")
    req = urllib.request.Request("http://127.0.0.1:8090/vision", data=json.dumps({"image_path": args.image, "prompt": "이 문제의 핵심 개념, 정답, 오답 함정을 구어체로 쉽게 해설해줘."}).encode(), headers=H)
    res = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
    # 오류 응답·빈 해설을 오답 기록에 빈 메모로 넣고 성공으로 숨기지 않는다
    answer = res.get("answer") if isinstance(res, dict) else None
    if not isinstance(res, dict) or res.get("ok") is False or res.get("error") or not isinstance(answer, str) or not answer.strip():
        print(json.dumps({"ok": False, "why": "사진 해설 응답이 오류이거나 비었어요"}, ensure_ascii=False), file=sys.stderr)
        return 1
    if args.qno > 0:
        r = subprocess.run(["/home/fred9303/.local/bin/exam_wrong_log", "add", "--exam", args.exam, "--qno", str(args.qno), "--subject", args.subject, "--note", str(answer)[:120]], check=False, timeout=60)
        if r.returncode != 0:
            print(json.dumps({"ok": False, "why": "오답 기록에 실패했어요"}, ensure_ascii=False), file=sys.stderr)
            return 1
    print(json.dumps(res, ensure_ascii=False))
    return 0
if __name__ == "__main__": sys.exit(main())
