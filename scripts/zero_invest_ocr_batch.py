#!/usr/bin/env python3
"""0토큰 투자자료 미변환 DOCX·PDF 저부하 분할 추출기 v2 (5칸 구조 대응)

- NAS 원본을 /tmp/ocr_stage_<pid> 로 복사한 뒤 zipfile/fitz/tesseract 처리
- 결과 .txt 는 atomic(os.replace) 저장:
    .docx -> 02_소화_텍스트/non_pdf_text/
    .pdf  -> 02_소화_텍스트/ocr_text/<기존 하위폴더명>/
- 04_캐시_시스템/ocr_manifest.jsonl 에 sha256·상태 기록 (중복 변환 0건)
- 환경변수:
    OCR_BACKFILL=0  -> 즉시 종료(롤백 스위치)
    OCR_MAX_SEC     -> 1회 실행 최대 시간(초), 기본 9
    OCR_TESS_EST    -> tesseract 1페이지 예상 소요(초), 기본 5 (남은 시간이 이보다 적으면 OCR 시작 안 함)
    OCR_MAX_OCR_PAGES -> 1회 최대 OCR 페이지 수, 기본 5
    OCR_MAX_IMAGE_PDFS -> 1회 최대 이미지 PDF 수, 기본 5
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import fitz

BASE = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료")

# (원본 폴더 상대경로, ocr_text 하위폴더명, 구버전 최상위 폴더명)
TARGETS = [
    ("01_원본_자료/투자자료_기타", "투자 자료", "투자 자료"),
    ("01_원본_자료/자산제곱", "자산제곱", "자산제곱"),
    ("01_원본_자료/지텐_퇴근후스쿨", "지텐 퇴근후스쿨", "지텐 퇴근후스쿨"),
    ("01_원본_자료/차분남_교과서", "차분남", "차분남_기술적분석_정통교과서_전권"),
]

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def text_root() -> Path:
    p = BASE / "02_소화_텍스트"
    return p if p.is_dir() else BASE


def ocr_root() -> Path:
    return text_root() / "ocr_text"


def non_pdf_dir() -> Path:
    return text_root() / "non_pdf_text"


def cache_dir() -> Path:
    return BASE / "04_캐시_시스템"


def manifest_path() -> Path:
    return cache_dir() / "ocr_manifest.jsonl"


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return re.sub(r"[^0-9a-z가-힣]", "", s)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_docx(stage_path: Path) -> str:
    with zipfile.ZipFile(stage_path) as z:
        xml_data = z.read("word/document.xml")
    root = ET.fromstring(xml_data)
    paras = []
    for p in root.iter(f"{W_NS}p"):
        texts = [t.text for t in p.iter(f"{W_NS}t") if t.text]
        if texts:
            paras.append("".join(texts))
    return "\n".join(paras)


def load_manifest():
    """sha -> 최신 엔트리 dict, done 셋, src->(size,mtime) 빠른 스킵맵, partial_srcs 반환"""
    latest = {}
    src_map = {}
    last_status_by_src = {}
    mp = manifest_path()
    if mp.is_file():
        try:
            with open(mp, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        e = json.loads(line)
                    except Exception:
                        continue
                    sha = e.get("sha256")
                    if sha:
                        latest[sha] = e
                    st = e.get("status")
                    if e.get("src"):
                        last_status_by_src[e["src"]] = st
                        if st in ("done", "empty", "error"):
                            src_map[e["src"]] = (e.get("size"), e.get("mtime"))
        except Exception:
            pass
    done = {s for s, e in latest.items() if e.get("status") == "done"}
    partial_srcs = {s for s, st in last_status_by_src.items() if st == "partial"}
    return latest, done, src_map, partial_srcs


def src_already_done(rel: str, fp: Path, src_map: dict) -> bool:
    if rel not in src_map:
        return False
    size, mtime = src_map[rel]
    try:
        st = fp.stat()
    except Exception:
        return False
    if size is not None and st.st_size != size:
        return False
    if mtime is not None and abs(st.st_mtime - mtime) > 2.0:
        return False
    return True


def append_manifest(entry: dict):
    mp = manifest_path()
    mp.parent.mkdir(parents=True, exist_ok=True)
    with open(mp, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        try:
            os.fsync(f.fileno())
        except Exception:
            pass


def atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".tmp_" + path.name + f"_{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


PAGE_RE = re.compile(r"^--- p\.(\d+)( \(OCR\))? ---\s*$", re.M)


def parse_pages(text: str):
    """기존 txt 에서 {page:int -> (is_ocr, body)} 복원"""
    pages = {}
    if not text:
        return pages
    matches = list(PAGE_RE.finditer(text))
    if not matches:
        return pages
    for i, m in enumerate(matches):
        pg = int(m.group(1))
        is_ocr = bool(m.group(2))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        pages[pg] = (is_ocr, text[start:end].strip())
    return pages


def render_pages_text(pages: dict) -> str:
    out = []
    for pg in sorted(pages):
        is_ocr, body = pages[pg]
        if not body:
            continue
        mark = " (OCR)" if is_ocr else ""
        out.append(f"--- p.{pg}{mark} ---\n{body}")
    return "\n\n".join(out) + "\n"


def norm_index(folder: Path):
    idx = {}
    if folder.is_dir():
        for f in folder.iterdir():
            try:
                if f.is_file() and f.suffix.lower() == ".txt" and f.stat().st_size > 80:
                    idx[norm_name(f.stem)] = f
            except Exception:
                continue
    return idx


def run():
    if os.getenv("OCR_BACKFILL", "1") != "1":
        print("OCR_BACKFILL_OFF")
        return

    t0 = time.monotonic()
    max_sec = float(os.getenv("OCR_MAX_SEC", "9"))
    tess_est = float(os.getenv("OCR_TESS_EST", "5"))
    max_ocr_pages = int(os.getenv("OCR_MAX_OCR_PAGES", "5"))
    max_image_pdfs = int(os.getenv("OCR_MAX_IMAGE_PDFS", "5"))
    deadline = t0 + max_sec

    pid = os.getpid()
    stage_dir = Path(f"/tmp/ocr_stage_{pid}")
    stage_dir.mkdir(parents=True, exist_ok=True)

    latest, done, src_map, partial_srcs = load_manifest()
    stats = {
        "docx_done": 0, "docx_skip": 0, "pdf_text_done": 0, "pdf_ocr_pages": 0,
        "pdf_ocr_done": 0, "pdf_partial": 0, "pdf_legacy_recorded": 0,
        "pdf_skip_dup": 0, "deferred": 0, "errors": 0,
    }

    def out_taken_by_other_sha(out: Path, sha: str) -> bool:
        rel = str(out.relative_to(BASE)) if str(out).startswith(str(BASE)) else str(out)
        for s, e in latest.items():
            if s != sha and e.get("out") == rel and e.get("status") == "done":
                return True
        return False

    targets = []
    for src_rel, sub_name, old_name in TARGETS:
        sd = BASE / src_rel
        if not sd.is_dir():
            sd = BASE / old_name
        if sd.is_dir():
            targets.append((sd, sub_name))

    # ---- Phase A: .docx 전부 즉시 ----
    docx_files = []
    for sd, sub_name in targets:
        for root, _, files in os.walk(sd):
            for fn in sorted(files):
                if fn.lower().endswith(".docx") and not fn.startswith("~$"):
                    docx_files.append(Path(root) / fn)

    docx_stage = stage_dir / "stage.docx"
    for fp in docx_files:
        if time.monotonic() > deadline:
            stats["deferred"] += 1
            continue
        rel = str(fp.relative_to(BASE))
        if src_already_done(rel, fp, src_map):
            stats["docx_skip"] += 1
            continue
        try:
            st = fp.stat()
            shutil.copy2(fp, docx_stage)
            sha = file_sha256(docx_stage)
            if sha in done:
                stats["docx_skip"] += 1
                append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                 "kind": "docx", "status": "done", "src": rel,
                                 "size": st.st_size, "mtime": st.st_mtime})
                continue
            txt = extract_docx(docx_stage)
            if len(txt.strip()) < 30:
                append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha, "kind": "docx",
                                 "status": "empty", "src": rel,
                                 "size": st.st_size, "mtime": st.st_mtime})
                continue
            out = non_pdf_dir() / (fp.stem + ".txt")
            if out_taken_by_other_sha(out, sha):
                out = non_pdf_dir() / (fp.stem + "_" + sha[:8] + ".txt")
            atomic_write(out, txt + "\n")
            append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha, "kind": "docx",
                             "status": "done", "src": rel,
                             "out": str(out.relative_to(BASE)), "chars": len(txt),
                             "size": st.st_size, "mtime": st.st_mtime})
            latest[sha] = {"status": "done"}
            done.add(sha)
            src_map[rel] = (st.st_size, st.st_mtime)
            stats["docx_done"] += 1
        except Exception as e:
            stats["errors"] += 1
            print("DOCX_ERR", fp.name, str(e)[:120])
        finally:
            try:
                docx_stage.unlink()
            except Exception:
                pass

    # ---- Phase B: .pdf ----
    page_budget = max_ocr_pages
    img_pdf_budget = max_image_pdfs
    pdf_stage = stage_dir / "stage.pdf"
    png_path = stage_dir / "page.png"

    for sd, sub_name in targets:
        if time.monotonic() > deadline:
            break
        out_dir = ocr_root() / sub_name
        out_dir.mkdir(parents=True, exist_ok=True)
        legacy_idx = norm_index(out_dir)
        pdfs = []
        for root, _, files in os.walk(sd):
            for fn in sorted(files):
                if fn.lower().endswith(".pdf"):
                    pdfs.append(Path(root) / fn)

        # 미변환(텍스트 없는) 파일과 진행중(partial) 파일을 먼저 처리
        def _prio(p):
            relp = str(p.relative_to(BASE))
            skip_like = (norm_name(p.stem) in legacy_idx) and (relp not in partial_srcs)
            return (skip_like, str(p))
        pdfs.sort(key=_prio)
        for fp in pdfs:
            if time.monotonic() > deadline:
                stats["deferred"] += 1
                continue
            rel = str(fp.relative_to(BASE))
            if src_already_done(rel, fp, src_map):
                stats["pdf_skip_dup"] += 1
                continue
            try:
                legacy_hit = legacy_idx.get(norm_name(fp.stem))
                if legacy_hit is not None and rel not in partial_srcs:
                    # 기존 변환본 확인 -> sha 만 장부에 기록하고 스킵
                    st = fp.stat()
                    sha = file_sha256(fp)
                    if sha not in done:
                        append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                         "kind": "pdf_legacy", "status": "done",
                                         "src": rel,
                                         "out": str(legacy_hit.relative_to(BASE)),
                                         "size": st.st_size, "mtime": st.st_mtime})
                        done.add(sha)
                        stats["pdf_legacy_recorded"] += 1
                    else:
                        # 같은 내용의 다른 경로도 장부에 남겨 다음 번엔 해시 없이 스킵
                        append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                         "kind": "pdf_legacy", "status": "done",
                                         "src": rel,
                                         "out": str(legacy_hit.relative_to(BASE)),
                                         "size": st.st_size, "mtime": st.st_mtime})
                        stats["pdf_skip_dup"] += 1
                    src_map[rel] = (st.st_size, st.st_mtime)
                    continue

                st = fp.stat()
                shutil.copy2(fp, pdf_stage)
                sha = file_sha256(pdf_stage)
                if sha in done:
                    stats["pdf_skip_dup"] += 1
                    continue

                doc = None
                try:
                    doc = fitz.open(str(pdf_stage))
                except Exception as oe:
                    # 열 수 없는 PDF(비밀번호 잠김 등)는 장부에 error 로 남기고 재시도하지 않는다
                    append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                     "kind": "pdf_error", "status": "error", "src": rel,
                                     "note": str(oe)[:120], "size": st.st_size, "mtime": st.st_mtime})
                    latest[sha] = {"status": "error"}
                    src_map[rel] = (st.st_size, st.st_mtime)
                    stats["errors"] += 1
                    print("PDF_ERR", fp.name, str(oe)[:120])
                    continue
                if getattr(doc, "needs_pass", 0):
                    append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                     "kind": "pdf_error", "status": "error", "src": rel,
                                     "note": "password_required", "size": st.st_size, "mtime": st.st_mtime})
                    latest[sha] = {"status": "error"}
                    src_map[rel] = (st.st_size, st.st_mtime)
                    stats["errors"] += 1
                    print("PDF_ERR", fp.name, "password_required")
                    doc.close()
                    continue
                try:
                    text_pages = {}
                    img_pages = []
                    for i, page in enumerate(doc):
                        t = (page.get_text("text") or "").strip()
                        if len(t) >= 40:
                            text_pages[i + 1] = (False, t)
                        else:
                            img_pages.append(i + 1)
                    out = out_dir / (fp.stem + ".txt")
                    if out_taken_by_other_sha(out, sha):
                        out = out_dir / (fp.stem + "_" + sha[:8] + ".txt")

                    existing = {}
                    if out.is_file():
                        try:
                            existing = parse_pages(out.read_text(encoding="utf-8", errors="ignore"))
                        except Exception:
                            existing = {}

                    merged = dict(text_pages)
                    for pg, val in existing.items():
                        if val[0]:  # 기존 OCR 페이지 보존
                            merged[pg] = val

                    if not img_pages:
                        atomic_write(out, render_pages_text(merged))
                        append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                         "kind": "pdf_text", "status": "done",
                                         "src": rel,
                                         "out": str(out.relative_to(BASE)),
                                         "pages": len(merged),
                                         "size": st.st_size, "mtime": st.st_mtime})
                        latest[sha] = {"status": "done"}
                        done.add(sha)
                        src_map[rel] = (st.st_size, st.st_mtime)
                        stats["pdf_text_done"] += 1
                        continue

                    # 이미지 페이지 OCR (예산 + 시간 여유 있을 때만)
                    ocr_have = {pg for pg, (is_ocr, _) in merged.items() if is_ocr}
                    remaining = [pg for pg in img_pages if pg not in ocr_have]
                    did_this_pdf = False
                    if remaining and img_pdf_budget > 0 and page_budget > 0 and (time.monotonic() + tess_est < deadline):
                        img_pdf_budget -= 1
                        did_this_pdf = True
                        for pg in remaining:
                            if page_budget <= 0 or time.monotonic() + tess_est > deadline:
                                break
                            try:
                                pix = doc[pg - 1].get_pixmap(dpi=150)
                                pix.save(str(png_path))
                                r = subprocess.run(["tesseract", str(png_path), "stdout", "-l", "kor+eng"],
                                                   capture_output=True, text=True, timeout=120)
                                page_budget -= 1
                                ocr_txt = (r.stdout or "").strip()
                                if ocr_txt:
                                    merged[pg] = (True, ocr_txt)
                                    stats["pdf_ocr_pages"] += 1
                            except Exception:
                                stats["errors"] += 1
                            finally:
                                try:
                                    png_path.unlink()
                                except Exception:
                                    pass

                    ocr_now = {pg for pg, (is_ocr, _) in merged.items() if is_ocr}
                    all_done = all(pg in ocr_now for pg in img_pages)
                    if did_this_pdf or merged:
                        atomic_write(out, render_pages_text(merged))
                    if all_done:
                        append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                         "kind": "pdf_ocr", "status": "done",
                                         "src": rel,
                                         "out": str(out.relative_to(BASE)),
                                         "ocr_pages": sorted(ocr_now),
                                         "size": st.st_size, "mtime": st.st_mtime})
                        latest[sha] = {"status": "done"}
                        done.add(sha)
                        src_map[rel] = (st.st_size, st.st_mtime)
                        partial_srcs.discard(rel)
                        stats["pdf_ocr_done"] += 1
                    else:
                        append_manifest({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sha256": sha,
                                         "kind": "pdf_ocr", "status": "partial",
                                         "src": rel,
                                         "out": str(out.relative_to(BASE)),
                                         "ocr_done": sorted(ocr_now), "img_pages": len(img_pages),
                                         "size": st.st_size, "mtime": st.st_mtime})
                        partial_srcs.add(rel)
                        stats["pdf_partial"] += 1
                        if not did_this_pdf:
                            stats["deferred"] += 1
                finally:
                    try:
                        doc.close()
                    except Exception:
                        pass
            except Exception as e:
                stats["errors"] += 1
                print("PDF_ERR", fp.name, str(e)[:120])
            finally:
                try:
                    pdf_stage.unlink()
                except Exception:
                    pass

    try:
        shutil.rmtree(stage_dir, ignore_errors=True)
    except Exception:
        pass

    elapsed = time.monotonic() - t0
    try:
        import load_gate as _lg_zoi
        load1 = float(_lg_zoi.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        load1 = -1
    print("OCR_BATCH_V2 | " + " ".join(f"{k}={v}" for k, v in stats.items()) +
          f" | pages_left={page_budget} imgpdf_left={img_pdf_budget} elapsed={elapsed:.1f}s load1={load1:.2f}")


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_invest_ocr_batch', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    run()
