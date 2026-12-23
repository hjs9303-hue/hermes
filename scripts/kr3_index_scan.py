#!/usr/bin/env python3
# 261220-918 전수분석: 3곳 스캔 → INDEX_자료지도.md (읽기 전용, 이동 없음)
import os, sys, json, hashlib, time, collections

ROOTS = [
    ("01_부산교통공사_운전직", "/mnt/nas_10tb/hermes/01_부산교통공사_운전직"),
    ("10TB_시험자료", "/mnt/nas_10tb/시험자료"),
    ("4TB_공부", "/mnt/nas_4tb/공부"),
]
HASH_MAX = 30 * 1024 * 1024      # 30MB 이하만 해시
HASH_BUDGET = 900 * 1024 * 1024  # 총 900MB까지만 해시(시간 상한)
OUT = "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/INDEX_자료지도.md"
SKIP_DIRS = {"#recycle", ".Trash", ".Trashes", "@eaDir", "__pycache__"}

def sha256(p, limit=HASH_MAX):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(1024 * 256)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

def main():
    t0 = time.time()
    rows = []
    hashed = 0
    errors = 0
    for label, root in ROOTS:
        if not os.path.isdir(root):
            rows.append({"root": label, "path": root, "err": "ROOT_MISSING"})
            continue
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    errors += 1
                    continue
                rec = {"root": label, "path": p, "size": st.st_size,
                       "mtime": int(st.st_mtime), "ext": os.path.splitext(fn)[1].lower(),
                       "sha": ""}
                if st.st_size <= HASH_MAX and hashed < HASH_BUDGET:
                    try:
                        rec["sha"] = sha256(p)
                        hashed += st.st_size
                    except OSError:
                        errors += 1
                rows.append(rec)
    # 통계
    ext_size = collections.Counter()
    ext_cnt = collections.Counter()
    root_cnt = collections.Counter()
    root_size = collections.Counter()
    for r in rows:
        if "err" in r:
            continue
        ext_size[r["ext"] or "(없음)"] += r["size"]
        ext_cnt[r["ext"] or "(없음)"] += 1
        root_cnt[r["root"]] += 1
        root_size[r["root"]] += r["size"]
    dup = collections.defaultdict(list)
    for r in rows:
        if r.get("sha"):
            dup[r["sha"]].append(r["path"])
    dups = {k: v for k, v in dup.items() if len(v) > 1}
    dup_waste = 0
    for k, v in dups.items():
        sz = next(r["size"] for r in rows if r["path"] == v[0])
        dup_waste += sz * (len(v) - 1)

    def human(n):
        for u in ["B", "KB", "MB", "GB", "TB"]:
            if n < 1024 or u == "TB":
                return f"{n:.1f}{u}" if u != "B" else f"{n}B"
            n /= 1024.0

    # 낱개(01 루트 바로 아래) 파일 5분류
    base = ROOTS[0][1]
    loose = [r for r in rows if r.get("root") == "01_부산교통공사_운전직"
             and os.path.dirname(r["path"]) == base]
    def classify(fn):
        f = fn.lower()
        if f.endswith((".bak", ".bak_" + "x")) or ".bak_" in f or ".bak" in f or f.startswith("_removed"):
            return "99_중복_임시_정리"
        if f.endswith(".pdf") or f.endswith(".hwp") or "강의" in fn:
            return "01_원본_교재_PDF"
        if f.startswith("study_") or f.endswith(".json") or "ocr" in f:
            return "02_OCR_변환결과"
        if "a4" in f or "아이패드" in f or "집약" in f or "올인원" in f:
            return "03_완성_교재_집약본"
        if "법령" in fn or "기출" in fn or "커트라인" in fn or "면접" in fn:
            return "04_도해_강의_참고"
        return "04_도해_강의_참고"
    buckets = collections.defaultdict(list)
    for r in loose:
        buckets[classify(os.path.basename(r["path"]))].append(os.path.basename(r["path"]))

    lines = []
    lines.append("# INDEX_자료지도 (261220-918 전수분석, 읽기 전용 스캔)\n")
    lines.append(f"- 생성: {time.strftime('%Y-%m-%d %H:%M:%S')} · 스캔 {time.time()-t0:.1f}초 · 파일 {len([r for r in rows if 'err' not in r])}개 · 오류 {errors}건")
    lines.append("- 방식: 이동·삭제 없음. 확장자·크기·수정일 수집, 30MB 이하만 SHA256(중복 판정).")
    lines.append("\n## 1. 대상 3곳 규모\n")
    lines.append("| 구역 | 경로 | 파일 수 | 용량 |\n|---|---|---|---|")
    for label, root in ROOTS:
        if root_cnt[label]:
            lines.append(f"| {label} | `{root}` | {root_cnt[label]:,} | {human(root_size[label])} |")
        else:
            lines.append(f"| {label} | `{root}` | 경로 없음 | - |")
    lines.append("\n## 2. 확장자별 상위 15\n")
    lines.append("| 확장자 | 파일 수 | 용량 |\n|---|---|---|")
    for ext, cnt in ext_cnt.most_common(15):
        lines.append(f"| {ext} | {cnt:,} | {human(ext_size[ext])} |")
    lines.append("\n## 3. 중복(해시 동일) 그룹\n")
    lines.append(f"- 해시 계산 {human(hashed)} 분량, 중복 그룹 {len(dups)}개, 중복 낭비 약 {human(dup_waste)}")
    for i, (k, v) in enumerate(list(dups.items())[:40], 1):
        lines.append(f"{i}. `{k[:12]}` × {len(v)}")
        for p in v[:4]:
            lines.append(f"   - `{p}`")
    if len(dups) > 40:
        lines.append(f"- … 나머지 {len(dups)-40}그룹 생략")
    lines.append("\n## 4. 01_부산교통공사_운전직 낱개 파일 5분류 (제안)\n")
    lines.append(f"- 낱개 파일 {len(loose)}개를 아래 5개 표준 폴더로 분류 제안. **이동은 하지 않았다.**")
    for b in ["01_원본_교재_PDF", "02_OCR_변환결과", "03_완성_교재_집약본", "04_도해_강의_참고", "99_중복_임시_정리"]:
        names = sorted(buckets.get(b, []))
        lines.append(f"\n### {b} — {len(names)}개")
        for n in names:
            lines.append(f"- {n}")
    lines.append("\n## 5. 지켜야 할 경계\n")
    lines.append("- `_build_study_json`, `공부_PDF`, `업무앱자료` 는 앱이 직접 참조 → 이동/단절 금지(심볼릭 링크 유지).")
    lines.append("- 낱개 `study_*.json` 은 공부앱 데이터 원천일 수 있어 이동 전 참조 확인 필요.")
    lines.append("- 중복은 삭제하지 않고 `99_중복_임시_정리/` 로 1차 격리만.")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps({"ok": True, "files": len([r for r in rows if "err" not in r]),
                      "loose": len(loose), "dup_groups": len(dups),
                      "out": OUT, "secs": round(time.time()-t0, 1)}, ensure_ascii=False))

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
