#!/usr/bin/env python3
"""unified_inbox_mirror_0tok.py — 옛 제미나이_함·코덱스_함의 최근 새 파일을
공식 새 집 공동수거함(공유/헤르메스 프로젝트/05_시스템/공동수거함)으로 무삭제 미러링 (0토큰).
- 중복 방지: sha256 해시 원장(state/unified_inbox_seen.json) -> 2회차 재복사 0건
- 이름 규칙: [제미나이]_... / [아스트라]_... 접두 자동 부여
- 롤백(1초): UNIFIED_INBOX_MIRROR_V1=0
"""
import hashlib, json, os, shutil, sys, time

if os.environ.get("UNIFIED_INBOX_MIRROR_V1", "1") == "0":
    print("SKIP UNIFIED_INBOX_MIRROR_V1=0")
    sys.exit(0)

# 주소 상수 단일 정의 (270102-125): 옛 함은 읽기 출발지, 공동수거함은 도착지.
# 일괄 치환으로 출발지까지 도착지로 바꾸면 자기복사가 되므로 아래 가드가 막는다.
SHARED = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
GEMINI_INBOX = SHARED + "/제미나이_함"
CODEX_INBOX = SHARED + "/코덱스_함"
DST = SHARED + "/헤르메스 프로젝트/05_시스템/공동수거함"
SOURCES = [("[제미나이]", GEMINI_INBOX), ("[아스트라]", CODEX_INBOX)]
assert all(os.path.realpath(s) != os.path.realpath(DST) for _, s in SOURCES), "source==dst self-copy guard"
SEEN = "/home/fred9303/.hermes/state/unified_inbox_seen.json"
MAX_AGE_SEC = int(os.environ.get("UNIFIED_INBOX_MAX_AGE_SEC", str(24 * 3600)))
MAX_PER_RUN = int(os.environ.get("UNIFIED_INBOX_MAX_PER_RUN", "50"))

def sha256_file(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    os.makedirs(DST, exist_ok=True)
    os.makedirs(os.path.dirname(SEEN), exist_ok=True)
    seen = {}
    if os.path.exists(SEEN):
        try:
            seen = json.load(open(SEEN, encoding="utf-8"))
        except Exception:
            seen = {}
    hashes = seen.setdefault("hashes", {})
    now = time.time()
    copied, skipped_dup, errors = 0, 0, 0

    for tag, src_dir in SOURCES:
        if not os.path.isdir(src_dir):
            continue
        for entry in sorted(os.scandir(src_dir), key=lambda e: e.name):
            if copied >= MAX_PER_RUN:
                break
            if not entry.is_file():
                continue
            try:
                st = entry.stat()
                if st.st_size == 0 or (now - st.st_mtime) > MAX_AGE_SEC:
                    continue
                digest = sha256_file(entry.path)
                if digest in hashes:
                    skipped_dup += 1
                    continue
                base = entry.name
                out_name = base if base.startswith("[") else f"{tag}_{base}"
                out_fp = os.path.join(DST, out_name)
                if os.path.exists(out_fp):
                    out_fp = os.path.join(DST, f"{digest[:6]}_{out_name}")
                shutil.copy2(entry.path, out_fp)
                hashes[digest] = {
                    "src": entry.path,
                    "dst": out_fp,
                    "size": st.st_size,
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                copied += 1
            except Exception:
                errors += 1

    seen["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
    seen["total_unique"] = len(hashes)
    tmp = SEEN + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(seen, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SEEN)
    print(json.dumps({
        "ok": errors == 0,
        "copied": copied,
        "skipped_dup": skipped_dup,
        "errors": errors,
        "total_unique": len(hashes),
        "dst": DST,
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
