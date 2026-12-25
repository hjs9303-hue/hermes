#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""아내 굿노트 드라이브(GoodNotes) 0토큰 선별 수거 및 요약집 JSON 생성.

규칙:
- 산안산기/산업안전/안전관리/건설안전/위험물/플랜 포함 문서는 파일명·폴더명·첫 2페이지 검사로 절대 차단.
- 기계/유압/기계제작/공작/열역학/재료/독끝/기초논리/기초독해/NCS/수리/자료해석/운전직/부산교통공사만 선별.
- 《기계의 진리》 1,493제 본진 DB와 완전 분리된 static/study_modules/data/study_goodnotes_summary.json 에만 저장.
- GOODNOTES_SYNC_V1=0 으로 즉시 비활성화 가능.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unicodedata

_SCRIPTS_DIR = str(pathlib.Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from zr_modules.zr_core import gdrive_pull_large  # noqa: E402

GOODNOTES_FOLDER_ID = "1VNYdJ0AMqk2YDPiG5f4VQgnh3lbzcWvG"
RCLONE_REMOTE = os.getenv("GOODNOTES_RCLONE_REMOTE", "jiwoo:")

BLOCK_KEYWORDS = (
    "산안산기",
    "산업안전",
    "안전관리",
    "건설안전",
    "위험물",
    "플랜",
)

ALLOW_KEYWORDS = (
    "기계",
    "유압",
    "기계제작",
    "공작",
    "열역학",
    "재료",
    "독끝",
    "기초논리",
    "기초독해",
    "NCS",
    "수리",
    "자료해석",
    "운전직",
    "부산교통공사",
)

MECH_HINTS = ("기계", "유압", "기계제작", "공작", "열역학", "재료")

STATE_PATH = pathlib.Path("/home/fred9303/.hermes/state/receipts/goodnotes_seen.json")
OUT_JSON_PATH = pathlib.Path(
    "/home/fred9303/.hermes/services/runtime/dashboard/static/study_modules/data/study_goodnotes_summary.json"
)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def _rclone_cmd() -> list[str]:
    cfg = os.getenv("RCLONE_CONFIG", "")
    if not cfg:
        default_cfg = pathlib.Path.home() / ".config/rclone/rclone.conf"
        fallback_cfg = pathlib.Path("/home/fred9303/.config/rclone/rclone.conf")
        if not default_cfg.exists() and fallback_cfg.exists():
            cfg = str(fallback_cfg)
    cmd = ["rclone"]
    if cfg:
        cmd.extend(["--config", cfg])
    return cmd


def _pdftotext(pdf_path: pathlib.Path, first_pages: int | None = None) -> str:
    cmd = ["pdftotext"]
    if first_pages is not None:
        cmd.extend(["-f", "1", "-l", str(first_pages)])
    cmd.extend([str(pdf_path), "-"])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    if res.returncode != 0:
        return ""
    return _nfc(res.stdout or "")


OCR_CACHE_ROOT = pathlib.Path(
    "/home/fred9303/.hermes/ocr_extraction/unified_output"
)


def _ocr_pdf(pdf_path: pathlib.Path, max_pages: int | None = None) -> str:
    """261223-STUDY-013: 스캔 PDF 0토큰 OCR 폴백 (pdftoppm -> tesseract kor+eng).

    GOODNOTES_OCR_V1=0 이면 빈 문자열. 결과는 sha256 캐시에 남겨 다음 회차 재사용.
    """
    if os.getenv("GOODNOTES_OCR_V1", "1") == "0":
        return ""
    try:
        sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    except Exception:
        sha = ""
    cache_file = None
    if sha:
        cache_file = OCR_CACHE_ROOT / sha[:2] / (sha + ".txt")
        try:
            if cache_file.exists() and cache_file.stat().st_size > 0:
                return _nfc(cache_file.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            pass
    mp = int(max_pages or os.getenv("GOODNOTES_OCR_MAX_PAGES", "3"))
    dpi = int(os.getenv("GOODNOTES_OCR_DPI", "150"))
    chunks: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="gn_ocr_") as td:
            prefix = str(pathlib.Path(td) / "pg")
            cmd = ["pdftoppm", "-f", "1", "-l", str(mp), "-r", str(dpi), "-png",
                   str(pdf_path), prefix]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                return ""
            imgs = sorted(pathlib.Path(td).glob("pg*.png"))
            for img in imgs[:mp]:
                try:
                    t = subprocess.run(["tesseract", str(img), "stdout", "-l", "kor+eng",
                                        "--psm", "6"], capture_output=True, text=True,
                                       timeout=60)
                    if t.returncode == 0 and t.stdout:
                        chunks.append(t.stdout)
                except Exception:
                    continue
    except Exception:
        return ""
    out = _nfc("\n".join(chunks)).strip()
    if out and cache_file is not None:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(out, encoding="utf-8")
        except Exception:
            pass
    return out


def classify_pdf(rel_path: str, head_text: str) -> tuple[str, list[str]]:
    """문서 선별 판정: ('allow' | 'blocked' | 'nonmatch', matched_keywords)."""
    hay_raw = _nfc(rel_path) + "\n" + _nfc(head_text)
    hay_low = hay_raw.lower()

    blocked = [kw for kw in BLOCK_KEYWORDS if kw.lower() in hay_low]
    if blocked:
        return "blocked", blocked

    allowed = [kw for kw in ALLOW_KEYWORDS if kw.lower() in hay_low]
    if allowed:
        return "allow", allowed

    return "nonmatch", []


def _clean_lines(raw_text: str) -> list[str]:
    out = []
    seen = set()
    for line in raw_text.splitlines():
        s = re.sub(r"\s+", " ", _nfc(line)).strip()
        if len(s) < 4:
            continue
        # 노이즈 기호·단일 숫자 페이지 번호 제외
        if re.fullmatch(r"[\d\W_]+", s):
            continue
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def summarize_text(rel_path: str, full_text: str, matched_kws: list[str]) -> dict:
    lines = _clean_lines(full_text)
    headings = []
    for ln in lines:
        if any(ln.startswith(p) for p in ("유형", "", "◈", "1.", "2.", "3.", "(1)", "(2)", "❶", "❷", "❸")) or (
            len(ln) <= 36 and any(k in ln for k in ("이론", "유형", "명제", "추론", "오류", "구조", "세부", "실무", "기계", "유압", "열역학", "재료", "공작"))
        ):
            headings.append(ln)
            if len(headings) >= 12:
                break

    summary_lines = lines[:15]
    excerpt = " / ".join(lines[:8])[:600]
    nfc_path = _nfc(rel_path)
    folder = str(pathlib.PurePosixPath(nfc_path).parent)
    if folder == ".":
        folder = "루트"
    name = pathlib.PurePosixPath(nfc_path).name
    is_mech = any(k in nfc_path or k in " ".join(matched_kws) for k in MECH_HINTS)
    subject = "기계일반" if is_mech else "NCS"

    return {
        "name": name,
        "path": nfc_path,
        "folder": folder,
        "subject": subject,
        "matched_keywords": matched_kws,
        "chars": len(full_text),
        "headings": headings,
        "summary_lines": summary_lines,
        "excerpt": excerpt,
    }


def _load_state(path: pathlib.Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("files"), dict):
                return data
        except Exception:
            pass
    return {"schema": "goodnotes_seen_v1", "files": {}}


def _load_existing_out(path: pathlib.Path) -> dict[str, dict]:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            items = data.get("items") or []
            return {str(it.get("id") or it.get("path")): it for it in items if isinstance(it, dict)}
        except Exception:
            pass
    return {}


def list_remote_pdfs() -> tuple[int, list[dict], str]:
    cmd = _rclone_cmd() + [
        "lsjson",
        RCLONE_REMOTE,
        "--drive-root-folder-id",
        GOODNOTES_FOLDER_ID,
        "--recursive",
        "--files-only",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
    if res.returncode != 0:
        return res.returncode, [], (res.stderr or res.stdout or "").strip()[:200]
    items = json.loads(res.stdout or "[]")
    pdfs = [it for it in items if str(it.get("Name", "")).lower().endswith(".pdf")]
    return 0, pdfs, ""


def _download_remote_pdf(rel_path: str, dst_path: pathlib.Path, expected_size: int = 0, timeout: int = 180) -> bool:
    if os.getenv("GDRIVE_LARGE_PULL_V1", "1") == "0":
        cmd = _rclone_cmd() + [
            "copyto",
            f"{RCLONE_REMOTE}{rel_path}",
            str(dst_path),
            "--drive-root-folder-id",
            GOODNOTES_FOLDER_ID,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=min(timeout, 60))
        return res.returncode == 0 and dst_path.exists()

    remote_name = RCLONE_REMOTE if RCLONE_REMOTE.endswith(":") else f"{RCLONE_REMOTE}:"
    res = gdrive_pull_large(
        f"{remote_name}{rel_path}",
        dst_path,
        expected_size=expected_size,
        timeout=max(30, int(timeout)),
        chunk_size=os.getenv("GOODNOTES_CHUNK_SIZE", "32M"),
        root_folder_id=GOODNOTES_FOLDER_ID,
    )
    return bool(res.get("ok")) and dst_path.exists()


def _atomic_write_json(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(path))


def _build_out_doc(remote_pdfs: list[dict], existing_items: dict[str, dict], seen_files: dict) -> dict:
    items_sorted = sorted(existing_items.values(), key=lambda x: (x.get("subject", ""), x.get("path", "")))
    return {
        "schema": "study_goodnotes_summary_v1",
        "ticket": "261223-STUDY-007",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "isolated_from_jinri": True,
        "filter": {
            "blocked_keywords": list(BLOCK_KEYWORDS),
            "allowed_keywords": list(ALLOW_KEYWORDS),
        },
        "stats": {
            "total_remote_pdfs": len(remote_pdfs),
            "extracted_count": len(items_sorted),
            "blocked_count": sum(1 for v in seen_files.values() if v.get("status") == "blocked"),
            "nonmatch_count": sum(1 for v in seen_files.values() if v.get("status") == "nonmatch"),
        },
        "items": items_sorted,
    }


def run_sync(apply: bool = False, local_dir: str | None = None) -> dict:
    if os.getenv("GOODNOTES_SYNC_V1", "1") == "0":
        return {"name": "study_goodnotes_sync", "ok": True, "summary": "OFF(ENV)", "detail": []}

    state = _load_state(STATE_PATH)
    seen_files: dict = state["files"]
    existing_items = _load_existing_out(OUT_JSON_PATH)

    if local_dir:
        root = pathlib.Path(local_dir)
        remote_pdfs = []
        for p in sorted(root.rglob("*.pdf")):
            st = p.stat()
            rel = p.relative_to(root).as_posix()
            remote_pdfs.append({
                "ID": f"local:{rel}",
                "Path": rel,
                "Name": p.name,
                "Size": st.st_size,
                "ModTime": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(),
                "_local_path": str(p),
            })
    else:
        rc, remote_pdfs, err = list_remote_pdfs()
        if rc != 0:
            return {
                "name": "study_goodnotes_sync",
                "ok": False,
                "summary": f"스킵(rclone rc={rc}: {err[:80]})",
                "detail": [],
            }

    candidates = []
    for it in remote_pdfs:
        fid = str(it.get("ID") or it.get("Path"))
        sig = f"{it.get('Size', 0)}|{it.get('ModTime', '')}"
        prev = seen_files.get(fid)
        if prev and prev.get("sig") == sig:
            continue
        candidates.append(it)

    if not apply:
        return {
            "name": "study_goodnotes_sync",
            "ok": True,
            "summary": f"원격 {len(remote_pdfs)}건 · 신규/변경 {len(candidates)}건 (dry-run)",
            "detail": [_nfc(it.get("Path", "")) for it in candidates[:10]],
        }

    added = []
    blocked_list = []
    nonmatch_list = []
    stopped_by_budget = False
    t_start = time.monotonic()
    time_budget = float(os.getenv("GOODNOTES_TIME_BUDGET_SEC", "65"))
    max_files = int(os.getenv("GOODNOTES_MAX_FILES_PER_RUN", "10"))
    dl_timeout_base = int(os.getenv("GOODNOTES_DOWNLOAD_TIMEOUT_SEC", "180"))
    processed_count = 0

    def _flush_progress() -> dict:
        doc = _build_out_doc(remote_pdfs, existing_items, seen_files)
        if not local_dir:
            _atomic_write_json(STATE_PATH, state)
            _atomic_write_json(OUT_JSON_PATH, doc)
        return doc

    with tempfile.TemporaryDirectory(prefix="gn_sync_") as tmpdir:
        tmp_root = pathlib.Path(tmpdir)
        for it in candidates:
            elapsed = time.monotonic() - t_start
            if (max_files > 0 and processed_count >= max_files) or (time_budget > 0 and elapsed >= time_budget):
                stopped_by_budget = True
                break

            fid = str(it.get("ID") or it.get("Path"))
            rel = str(it.get("Path") or it.get("Name") or "")
            fsize = int(it.get("Size") or 0)
            sig = f"{fsize}|{it.get('ModTime', '')}"

            # 1차: 파일명/폴더명만으로 차단 키워드 선검사 (다운로드 전 0비용 차단)
            pre_status, pre_kws = classify_pdf(rel, "")
            if pre_status == "blocked":
                seen_files[fid] = {
                    "sig": sig,
                    "path": _nfc(rel),
                    "status": "blocked",
                    "reason": pre_kws,
                    "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
                }
                existing_items.pop(fid, None)
                blocked_list.append(_nfc(rel))
                _flush_progress()
                continue

            if "_local_path" in it:
                pdf_fp = pathlib.Path(it["_local_path"])
            else:
                pdf_fp = tmp_root / f"{fid}.pdf"
                rem_budget = max(25, int(time_budget - (time.monotonic() - t_start))) if time_budget > 0 else dl_timeout_base
                per_dl_timeout = min(dl_timeout_base, rem_budget)
                if not _download_remote_pdf(rel, pdf_fp, expected_size=fsize, timeout=per_dl_timeout):
                    continue

            processed_count += 1
            head_txt = _pdftotext(pdf_fp, first_pages=2)
            if len("".join(head_txt.split())) < int(os.getenv("GOODNOTES_OCR_MIN_CHARS", "50")):
                _head_ocr = _ocr_pdf(pdf_fp)
                if len("".join(_head_ocr.split())) > len("".join(head_txt.split())):
                    head_txt = _head_ocr
            status, kws = classify_pdf(rel, head_txt)
            if status == "blocked":
                seen_files[fid] = {
                    "sig": sig,
                    "path": _nfc(rel),
                    "status": "blocked",
                    "reason": kws,
                    "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
                }
                existing_items.pop(fid, None)
                blocked_list.append(_nfc(rel))
                _flush_progress()
                continue

            if status != "allow":
                seen_files[fid] = {
                    "sig": sig,
                    "path": _nfc(rel),
                    "status": "nonmatch",
                    "reason": [],
                    "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
                }
                existing_items.pop(fid, None)
                nonmatch_list.append(_nfc(rel))
                _flush_progress()
                continue

            full_txt = _pdftotext(pdf_fp, first_pages=None)
            # 261223-STUDY-013: 스캔 PDF(pdftotext 0자) → tesseract OCR 폴백
            _ocr_min = int(os.getenv("GOODNOTES_OCR_MIN_CHARS", "50"))
            if len("".join(full_txt.split())) < _ocr_min:
                _ocr_txt = _ocr_pdf(pdf_fp)
                if len("".join(_ocr_txt.split())) > len("".join(full_txt.split())):
                    full_txt = _ocr_txt
            entry = summarize_text(rel, full_txt, kws)
            entry["id"] = fid
            entry["size"] = fsize
            entry["modtime"] = it.get("ModTime", "")
            entry["extracted_at"] = datetime.datetime.now().isoformat(timespec="seconds")

            existing_items[fid] = entry
            seen_files[fid] = {
                "sig": sig,
                "path": _nfc(rel),
                "status": "extracted",
                "reason": kws,
                "checked_at": entry["extracted_at"],
            }
            added.append(_nfc(rel))
            if not local_dir and os.getenv("STUDY_GOODNOTES_V1", "1") != "0":
                try:
                    import goodnotes_summary_ingest as _gni  # noqa: E402
                    _gni.ingest_pdf(
                        pdf_fp,
                        OUT_JSON_PATH.parent,
                        title_override=pathlib.PurePosixPath(_nfc(rel)).stem,
                        source_id_override=_nfc(rel),
                    )
                except Exception:
                    pass
            _flush_progress()

    out_doc = _flush_progress()
    items_sorted = out_doc["items"]
    remain_cnt = max(0, len(candidates) - (len(added) + len(blocked_list) + len(nonmatch_list)))
    budget_note = f" · 잔여 {remain_cnt}건(다음 회차 이어받기)" if stopped_by_budget and remain_cnt > 0 else ""

    return {
        "name": "study_goodnotes_sync",
        "ok": True,
        "summary": f"신규 추출 {len(added)}건 · 차단 {len(blocked_list)}건 · 미해당 {len(nonmatch_list)}건 (누적 {len(items_sorted)}건){budget_note}",
        "detail": added[:10],
        "out_doc": out_doc if local_dir else None,
    }


USAGE = """사용법:
  study_goodnotes_sync.py --dry-run         원격 GoodNotes 신규/변경 PDF만 조회
  study_goodnotes_sync.py --apply           선별 수거 후 study_goodnotes_summary.json 반영
  study_goodnotes_sync.py --local-dir DIR   로컬 폴더 대상 필터·추출 검증 (상태파일 미기록)
  (스캔 PDF 는 pdftotext 결과 50자 미만이면 tesseract kor+eng OCR 폴백 · GOODNOTES_OCR_V1=0 으로 끔)
"""


def main() -> int:
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if not args:
        print(USAGE)
        return 2
    allowed_flags = {"--dry-run", "--apply", "--json"}
    local_dir = None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--local-dir" and i + 1 < len(args):
            local_dir = args[i + 1]
            i += 2
            continue
        if a not in allowed_flags:
            print(USAGE, file=sys.stderr)
            return 2
        i += 1
    if "--dry-run" in args and "--apply" in args:
        print(USAGE, file=sys.stderr)
        return 2

    res = run_sync(apply=("--apply" in args), local_dir=local_dir)
    if "--json" in args:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["summary"])
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
