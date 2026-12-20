#!/usr/bin/env python3
import argparse, json, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
def main():
    ap = argparse.ArgumentParser(description="Parallel Map-Reduce summary for large text files using /ask-batch")
    ap.add_argument("file")
    ap.add_argument("--chunk", type=int, default=6000)
    args = ap.parse_args()
    txt = open(args.file, encoding="utf-8", errors="ignore").read()
    chunks = [txt[i:i+args.chunk] for i in range(0, len(txt), args.chunk)]
    prompts = [f"다음 글의 핵심 내용과 수치를 5줄 이내로 요약해줘:\n\n{c}" for c in chunks[:15]]
    req = urllib.request.Request("http://127.0.0.1:8090/ask-batch", data=json.dumps({"prompts": prompts}).encode(), headers=H)
    res = json.loads(urllib.request.urlopen(req, timeout=90).read().decode())
    combined = "\n".join(r.get("answer","") for r in res.get("results", []))
    req2 = urllib.request.Request("http://127.0.0.1:8090/ask", data=json.dumps({"prompt": f"다음 부분 요약들을 하나로 깔끔하게 통합 요약해줘:\n\n{combined}"}).encode(), headers=H)
    print(urllib.request.urlopen(req2, timeout=60).read().decode())
if __name__ == "__main__": main()
