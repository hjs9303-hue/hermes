#!/usr/bin/env python3
import sys
import argparse, glob, random, re
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser(description="Pick random review questions from restored markdown")
    ap.add_argument("--dir", default="/mnt/nas_10tb/hermes/04_에이전트_협업/01_입력_지시서/ocr_검수/610제")
    ap.add_argument("--n", type=int, default=5)
    args = ap.parse_args()
    # 261220-1000: 개수 0 이하·문제 없음은 빈 훈련을 성공으로 숨기지 않는다
    if args.n < 1:
        ap.error("--n은 1 이상이어야 합니다")
    files = sorted(glob.glob(args.dir + "/*문제*.md"))
    if not files: print("NO_QUESTION_MD_FOUND"); return 1
    # 첫 파일만 보지 않고 전부 모아 읽는다. 못 읽는 파일은 건너뛴다.
    pool = []
    for _f in files:
        try:
            _text = open(_f, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        qs = re.split(r"\n(?=\d+\.\s)", _text)
        pool += [q for q in qs[1:] if q.strip()]
    if not pool:
        print("NO_QUESTIONS_IN_FILE"); return 1
    for p in random.sample(pool, min(args.n, len(pool))):
        print(p[:500].strip(), "\n---")
    return 0
if __name__ == "__main__": sys.exit(main())
