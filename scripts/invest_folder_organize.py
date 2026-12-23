#!/usr/bin/env python3
"""invest_folder_organize.py — 투자자료 5칸 대정리 (삭제 0건 · 심볼릭 링크 호환).

설계: ~/.hermes/shared/gemini_designs/2026-12-21_투자자료_5칸_대정리_설계.md
- 01_원본_자료 / 02_소화_텍스트 / 03_실전_지식팩 / 04_캐시_시스템 / 05_아카이브
- 원본은 옮기기만 하고 지우지 않는다. 옛 경로 이름에는 심볼릭 링크를 남겨 기존 스크립트가 그대로 돈다.
- 몇 번을 돌려도 결과가 같다(멱등). 이미 자리가 잡힌 것은 건드리지 않고 'ok' 로 보고한다.

쓰는 법:
    python3 ~/.hermes/scripts/invest_folder_organize.py --dry-run
    python3 ~/.hermes/scripts/invest_folder_organize.py --apply
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

ROOT = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료")

COLUMNS = [
    "01_원본_자료",
    "02_소화_텍스트",
    "03_실전_지식팩",
    "04_캐시_시스템",
    "05_아카이브",
]

# 옛 최상위 이름 → 5칸 안 자리 (설계서 매핑)
MOVE_MAP = {
    "텔레그램 채널 자료": "01_원본_자료/텔레그램_채널",
    "자산제곱": "01_원본_자료/자산제곱",
    "지텐 퇴근후스쿨": "01_원본_자료/지텐_퇴근후스쿨",
    "차분남_기술적분석_정통교과서_전권": "01_원본_자료/차분남_교과서",
    "투자 자료": "01_원본_자료/투자자료_기타",
    "ocr_text": "02_소화_텍스트/ocr_text",
    "_non_pdf_materials": "02_소화_텍스트/non_pdf_text",
    "ocr_manifest.jsonl": "04_캐시_시스템/ocr_manifest.jsonl",
}


def _kind(p: Path) -> str:
    if p.is_symlink():
        return "link"
    if p.is_dir():
        return "dir"
    if p.is_file():
        return "file"
    return "none"


def _link_ok(p: Path, target: Path) -> bool:
    if not p.is_symlink():
        return False
    try:
        return p.resolve() == target.resolve()
    except OSError:
        return False


def plan(root: Path = ROOT):
    """(action, name, detail) 목록을 만든다. 쓰기는 하지 않는다."""
    out = []
    for col in COLUMNS:
        d = root / col
        out.append(("ok" if d.is_dir() else "mkdir", col, str(d)))
    for old, rel in MOVE_MAP.items():
        op, tp = root / old, root / rel
        k_old, k_tgt = _kind(op), _kind(tp)
        if k_old == "link":
            if _link_ok(op, tp):
                out.append(("ok", old, f"링크 → {rel}"))
            else:
                out.append(("relink", old, f"{rel} 로 다시 연결"))
        elif k_old in ("dir", "file"):
            if k_tgt == "none":
                out.append(("move", old, f"{rel} 로 이동 후 링크"))
            else:
                out.append(("conflict", old, f"옛 이름과 {rel} 둘 다 있음 — 손대지 않음"))
        else:
            if k_tgt == "none":
                out.append(("missing", old, f"{rel} 도 없음 — 건너뜀"))
            else:
                out.append(("link", old, f"→ {rel}"))
    return out


def apply(root: Path = ROOT):
    log = []
    for col in COLUMNS:
        (root / col).mkdir(parents=True, exist_ok=True)
    for old, rel in MOVE_MAP.items():
        op, tp = root / old, root / rel
        k_old, k_tgt = _kind(op), _kind(tp)
        if k_old == "link":
            if not _link_ok(op, tp):
                op.unlink()
                os.symlink(rel, op)
                log.append(f"relink {old} -> {rel}")
            continue
        if k_old in ("dir", "file"):
            if k_tgt == "none":
                tp.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(op), str(tp))
                os.symlink(rel, op)
                log.append(f"move {old} -> {rel} (+link)")
            else:
                log.append(f"conflict {old} / {rel} — 손대지 않음")
            continue
        if k_tgt != "none":
            os.symlink(rel, op)
            log.append(f"link {old} -> {rel}")
    return log


STATE_PATH = Path.home() / ".hermes/state/invest_folder_incremental.json"
DEDUPE_DIR = "05_아카이브/중복_해시"
ORIGIN_EXT = {".pdf", ".docx", ".epub", ".hwp", ".ppt", ".pptx", ".xls", ".xlsx"}
TEXT_EXT = {".txt", ".md", ".csv"}
SKIP_ROOT_NAMES = {"00_투자폴더_정리제안.md", "_폴더지시.md"}


def _sha256(p: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_state() -> dict:
    import json
    try:
        d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("hashes", {})
            return d
    except Exception:
        pass
    return {"last_ts": 0, "hashes": {}}


def _save_state(d: dict) -> None:
    import json
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def _classify(p: Path) -> str:
    ext = p.suffix.lower()
    if ext in TEXT_EXT:
        return "02_소화_텍스트"
    if ext == ".json":
        return "03_실전_지식팩"
    if ext == ".jsonl":
        return "04_캐시_시스템"
    return "01_원본_자료"


def _lstat(p: Path):
    import stat as _stat
    try:
        st = os.lstat(p)
    except OSError:
        return None, 0
    if _stat.S_ISLNK(st.st_mode):
        return "link", st
    if _stat.S_ISDIR(st.st_mode):
        return "dir", st
    if _stat.S_ISREG(st.st_mode):
        return "file", st
    return "other", st


def _iter_new_files(root: Path, since: float, cap: int = 2000):
    """mtime 이 since 이후인 파일만 찾는다. 바뀐 디렉터리만 내려간다(큰 트리 가지치기).

    CIFS(mfsymlinks)는 dirent 에 타입이 없어 DirEntry.is_symlink() 가 False 로 보인다.
    반드시 os.lstat 으로 링크를 가른다.
    """
    out = []
    stack = [root]
    while stack and len(out) < cap:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                names = [e.path for e in it]
        except OSError:
            continue
        for path in names:
            kind, st = _lstat(Path(path))
            if kind in (None, "link", "other"):
                continue
            if kind == "dir":
                if st.st_mtime >= since - 60:
                    stack.append(Path(path))
            elif st.st_mtime >= since - 60:
                out.append(Path(path))
    return out


def incremental(root: Path = ROOT, apply: bool = False, cap: int = 2000):
    """새 유입 파일을 5칸 규칙으로 분류하고, 중복 PDF는 해시로 05_아카이브에 링크 보관(삭제 0건)."""
    import time
    st = _load_state()
    since = float(st.get("last_ts") or 0)
    hashes = st.get("hashes") or {}
    log, plan_rows = [], []
    if not root.is_dir():
        print(f"[ERR] 루트 없음: {root}")
        return 2
    for col in COLUMNS:
        if not (root / col).is_dir():
            plan_rows.append(("mkdir", col))
            if apply:
                (root / col).mkdir(parents=True, exist_ok=True)

    # 1) 최상위에 새로 떨어진 파일 → 5칸으로 분류 (이동 후 원위치에 심볼릭 링크)
    strays = []
    try:
        for e in os.scandir(root):
            if e.name in COLUMNS or e.name in SKIP_ROOT_NAMES or e.name.startswith("."):
                continue
            kind, _st = _lstat(Path(e.path))
            if kind != "file":
                continue
            strays.append(Path(e.path))
    except OSError:
        pass
    for sp in sorted(strays):
        col = _classify(sp)
        tp = root / col / sp.name
        if tp.exists():
            tp = root / col / f"{sp.stem}_2{sp.suffix}"
        plan_rows.append(("classify", f"{sp.name} -> {col}"))
        if apply:
            tp.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(sp), str(tp))
            os.symlink(os.path.relpath(tp, sp.parent), sp)
            log.append(f"classify {sp.name} -> {col}")

    # 2) 새로 생긴 파일 해시 → 중복 PDF 는 05_아카이브/중복_해시 로 이동 + 링크
    new_files = _iter_new_files(root, since, cap) if since else []
    seen_now = 0
    for fp in sorted(new_files):
        try:
            rel = fp.relative_to(root).as_posix()
        except ValueError:
            continue
        if rel.startswith("05_아카이브/") or fp.suffix.lower() != ".pdf":
            continue
        try:
            size = fp.stat().st_size
        except OSError:
            continue
        if size <= 0 or size > 200 * 1024 * 1024:
            continue
        try:
            h = _sha256(fp)
        except OSError:
            continue
        seen_now += 1
        owner = hashes.get(h)
        if owner and owner != rel and (root / owner).exists():
            dup_dir = root / DEDUPE_DIR / h[:12]
            tgt = dup_dir / fp.name
            plan_rows.append(("dedupe", f"{rel} == {owner} -> {DEDUPE_DIR}/{h[:12]}/{fp.name}"))
            if apply:
                dup_dir.mkdir(parents=True, exist_ok=True)
                if tgt.exists():
                    tgt = dup_dir / f"{fp.stem}_{h[:8]}{fp.suffix}"
                shutil.move(str(fp), str(tgt))
                os.symlink(os.path.relpath(tgt, fp.parent), fp)
                log.append(f"dedupe {rel} -> {DEDUPE_DIR}/{h[:12]}/{tgt.name}")
        else:
            hashes.setdefault(h, rel)

    for act, detail in plan_rows:
        print(f"  inc {act:8s} {detail}")
    print(f"[INCREMENTAL] {'APPLY' if apply else 'DRY'} changed={len(log)} planned={len(plan_rows)} hashed={seen_now}")
    if apply:
        st["last_ts"] = time.time()
        st["hashes"] = hashes
        st["version"] = 1
        st["root"] = str(root)
        st["last_run"] = {"changed": len(log), "planned": len(plan_rows),
                          "hashed": seen_now, "hash_count": len(hashes)}
        _save_state(st)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="투자자료 5칸 대정리 (삭제 0건, 멱등)")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--dry-run", action="store_true", help="계획만 보여 주고 아무것도 안 바꾼다")
    ap.add_argument("--apply", action="store_true", help="실제로 적용")
    ap.add_argument("--incremental", action="store_true", help="새 유입 분류·중복 해시 아카이브만 (5칸 대정리 생략)")
    ap.add_argument("--cap", type=int, default=2000, help="한 회차 최대 검사 파일 수")
    a = ap.parse_args(argv)
    root = Path(a.root)
    if not root.is_dir():
        print(f"[ERR] 루트 없음: {root}")
        return 2
    if a.incremental:
        return incremental(root, apply=bool(a.apply and not a.dry_run), cap=a.cap)
    if a.apply and not a.dry_run:
        log = apply(root)
        print("[APPLY]", len(log), "건 바꿈")
        for line in log:
            print("  -", line)
    rows = plan(root)
    counts = {}
    for act, name, detail in rows:
        counts[act] = counts.get(act, 0) + 1
        print(f"  {act:8s} {name}  {detail}")
    print("요약:", counts)
    bad = counts.get("conflict", 0) + counts.get("missing", 0)
    return 1 if bad else 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
