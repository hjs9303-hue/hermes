#!/home/fred9303/.hermes/hermes-agent/.venv/bin/python
import argparse, json, os, sys, time
from faster_whisper import WhisperModel

def main():
    ap = argparse.ArgumentParser(description="Transcribe audio/video file locally with faster-whisper")
    ap.add_argument("media")
    ap.add_argument("--model", default="base")
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    t0 = time.time()
    m = WhisperModel(args.model, device="cpu", compute_type="int8")
    segs, info = m.transcribe(args.media, language=args.lang, vad_filter=True)
    text = "\n".join(s.text.strip() for s in segs if s.text.strip())
    if args.out:
        open(args.out, "w", encoding="utf-8").write(text)
    print(json.dumps({"ok": True, "language": info.language, "duration_s": round(info.duration,1), "elapsed_s": round(time.time()-t0,1), "chars": len(text), "preview": text[:400]}, ensure_ascii=False))

if __name__ == "__main__": main()
