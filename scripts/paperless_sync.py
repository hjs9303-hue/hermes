#!/usr/bin/env python3
"""Paperless 자동 투입 (경량 동기화)

1) 최신 기본서 PDF  (/mnt/nas_10tb/hermes/01_부산교통공사_운전직/01_기계일반_A4/*.pdf)
2) 텔레그램 투자 이미지 OCR 텍스트 (~/hot_cache/invest_ocr_out/*.txt)

consume/ 으로 복사만 한다. 실제 소비·색인은 paperless 컨테이너가 한다.
중복 방지는 sha256 원장(~/.hermes/state/paperless_sync.json) + paperless 자체 체크섬 검사.
"""
import argparse, hashlib, json, os, shutil, sys, time
from pathlib import Path

HOME = Path.home()
CONSUME = Path("/opt/stacks/paperless/consume")
BOOK_DIR = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/01_기계일반_A4")
OCR_DIR = HOME / "hot_cache/invest_ocr_out"
STATE = HOME / ".hermes/state/paperless_sync.json"
LOGDIR = HOME / ".hermes/logs"


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"files": {}, "runs": 0}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def _pdf_is_encrypted(path):
    """261223-CORE-076: 암호화 PDF 는 Paperless 인입에서 건너뛴다(색인 실패·빈 문서 방지)."""
    try:
        with open(path, "rb") as f:
            head = f.read(2 * 1024 * 1024)
    except OSError:
        return False
    return head.startswith(b"%PDF") and b"/Encrypt" in head


def candidates():
    """(source_path, target_name, kind) 목록"""
    out = []
    if BOOK_DIR.is_dir():
        for p in sorted(BOOK_DIR.glob("*.pdf")):
            out.append((p, p.name, "book"))
    if OCR_DIR.is_dir():
        for p in sorted(OCR_DIR.glob("*.txt")):
            out.append((p, "투자OCR_" + p.name, "ocr"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60, help="이번 실행에서 투입할 최대 파일 수")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed", choices=["book", "ocr", "all"], help="이미 들어간 파일로 원장만 채우기")
    ap.add_argument("--mark", help="이 경로 하나를 '이미 들어감'으로 원장에 기록")
    args = ap.parse_args()

    st = load_state()
    known = st.setdefault("files", {})
    stats = {"seen": 0, "already": 0, "queued": 0, "skipped_limit": 0, "errors": []}
    queued = []

    if args.mark:
        p = Path(args.mark).expanduser()
        d = sha256(p)
        known[d] = {"name": p.name, "src": str(p), "kind": "marked",
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seeded": True}
        save_state(st)
        print(json.dumps({"ok": True, "marked": str(p), "sha256": d}, ensure_ascii=False))
        return 0

    for src, name, kind in candidates():
        stats["seen"] += 1
        if kind == "book" and _pdf_is_encrypted(src):
            stats.setdefault("skipped_encrypted", 0)
            stats["skipped_encrypted"] += 1
            continue
        try:
            digest = sha256(src)
        except Exception as e:
            stats["errors"].append(f"{name}: hash {e}")
            continue
        if digest in known:
            stats["already"] += 1
            continue
        if args.seed and args.seed in (kind, "all"):
            known[digest] = {"name": name, "src": str(src), "kind": kind,
                             "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seeded": True}
            continue
        if len(queued) >= args.limit:
            stats["skipped_limit"] += 1
            continue
        queued.append((src, name, kind, digest))

    for src, name, kind, digest in queued:
        if args.dry_run:
            stats["queued"] += 1
            continue
        try:
            CONSUME.mkdir(parents=True, exist_ok=True)
            target = CONSUME / name
            shutil.copy2(src, target)
            known[digest] = {"name": name, "src": str(src), "kind": kind,
                             "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            stats["queued"] += 1
        except Exception as e:
            stats["errors"].append(f"{name}: copy {e}")

    st["runs"] = st.get("runs", 0) + 1
    st["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    st["last_stats"] = stats
    if not args.dry_run:
        save_state(st)

    stats["ok"] = not stats["errors"]
    stats["known_total"] = len(known)
    print(json.dumps(stats, ensure_ascii=False))
    return 0 if stats["ok"] else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
