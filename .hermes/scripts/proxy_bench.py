#!/usr/bin/env python3
import json, time, urllib.request
MODELS = ["nvidia/nemotron-3-nano-omni-30b-a3b-reasoning", "nvidia/nemotron-3.5-bolt-e4b", "nvidia/nemotron-3-ultra-550b-a55b", "z-ai/glm-5.3-flash"]
def main():
    out = []
    for m in MODELS:
        t0 = time.time()
        try:
            req = urllib.request.Request("http://127.0.0.1:18081/v1/chat/completions", data=json.dumps({"model": m, "messages": [{"role":"user","content":"1+1=? 숫자만"}], "max_tokens": 16}).encode(), headers={"Content-Type":"application/json","Authorization":"Bearer local-proxy"})
            res = json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
            out.append({"model": m, "ok": True, "ms": int((time.time()-t0)*1000), "ans": res["choices"][0]["message"]["content"].strip()})
        except Exception as e:
            out.append({"model": m, "ok": False, "ms": int((time.time()-t0)*1000), "err": str(e)[:80]})
    print(json.dumps(sorted(out, key=lambda x: (not x["ok"], x["ms"])), ensure_ascii=False, indent=2))
if __name__ == "__main__": main()
