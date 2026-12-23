#!/home/fred9303/.hermes/hermes-agent/.venv/bin/python
import argparse, fcntl, json, os, sys, time
from pathlib import Path
from faster_whisper import WhisperModel


def _acquire_heavy_ai_lock():
    """Docling/faster-whisper 순차 실행 잠금 (HERMES_HEAVY_AI_FLOCK=0 으로 1초 롤백)."""
    if os.environ.get("HERMES_HEAVY_AI_FLOCK", "1") == "0":
        return None
    lock_path = Path.home() / ".hermes/state/heavy_ai_worker.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "w", encoding="utf-8")
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    return fh


def main():
    ap = argparse.ArgumentParser(description="Transcribe audio/video file locally with faster-whisper")
    ap.add_argument("media")
    ap.add_argument("--model", default="base")
    ap.add_argument("--lang", default="ko")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    lock_fh = _acquire_heavy_ai_lock()
    try:
        t0 = time.time()
        m = WhisperModel(args.model, device="cpu", compute_type="int8")
        segs, info = m.transcribe(args.media, language=args.lang, vad_filter=True)
        text = "\n".join(s.text.strip() for s in segs if s.text.strip())
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text)
        print(json.dumps({"ok": True, "language": info.language, "duration_s": round(info.duration,1), "elapsed_s": round(time.time()-t0,1), "chars": len(text), "preview": text[:400]}, ensure_ascii=False))
    finally:
        if lock_fh is not None:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            lock_fh.close()

if __name__ == "__main__": main()
