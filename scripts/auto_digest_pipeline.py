#!/usr/bin/env python3
"""⚙️ 완전 자동 소화기 — 받은 문서를 1회 원샷으로 소화(요약→색인→기록)한다.

흐름
  inbox(~/.hermes/data/auto_digest_inbox/)에 파일 투입
    → 텍스트 추출(MarkItDown / PyMuPDF, 스캔 PDF는 Tesseract OCR 폴백)
    → free_llm_helper.py 무료 3줄 요약 (실패 시 로컬 발췌 폴백, 0토큰)
    → Meilisearch `auto_digest` 인덱스 + pgvector `doc_embeddings` 자동 색인
    → state/auto_digest_index.json 기록 (SHA-256 기준 멱등 — 같은 파일은 다시 소화하지 않음)

사용 예
  python3 auto_digest_pipeline.py                 # inbox 1회 원샷 처리
  python3 auto_digest_pipeline.py --json          # 기계 판독용 결과
  python3 auto_digest_pipeline.py --limit 2       # 최대 2건만
  python3 auto_digest_pipeline.py --inbox /path   # 다른 폴더 지정
  python3 auto_digest_pipeline.py --no-llm        # 요약 LLM 건너뛰고 로컬 발췌만
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

_SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import pgvector_hybrid_search as pgs  # noqa: E402  (같은 scripts/ 디렉터리)

HERMES = pgs.HERMES
INBOX_DEFAULT = HERMES / "data" / "auto_digest_inbox"
STATE_PATH = HERMES / "state" / "auto_digest_index.json"
MEILI_INDEX = "auto_digest"
SUPPORTED = {".pdf", ".md", ".markdown", ".txt", ".text", ".html", ".htm", ".docx", ".pptx", ".xlsx"}
PLAIN_TEXT_EXT = {".md", ".markdown", ".txt", ".text"}
MIN_TEXT_CHARS = 80
OCR_MAX_PAGES = 3
OCR_DPI = 200


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _import_pdf():
    try:
        import pymupdf as fitz  # PyMuPDF 1.24+ 정식 이름
    except Exception:
        import fitz
    return fitz


# ───────────────────────── 텍스트 추출 ─────────────────────────
def _extract_markitdown(path: pathlib.Path) -> str:
    try:
        from markitdown import MarkItDown

        md = MarkItDown(enable_plugins=False)
        res = md.convert(str(path))
        return str(getattr(res, "text_content", "") or "")
    except Exception:
        return ""


def _extract_pdf_fitz(path: pathlib.Path) -> str:
    try:
        fitz = _import_pdf()

        doc = fitz.open(str(path))
        try:
            return "\n".join((page.get_text("text") or "") for page in doc).strip()
        finally:
            doc.close()
    except Exception:
        return ""


def _ocr_pdf(path: pathlib.Path, max_pages: int = OCR_MAX_PAGES, dpi: int = OCR_DPI) -> str:
    """텍스트 레이어가 없는 스캔 PDF를 페이지 이미지로 렌더해 Tesseract로 읽는다."""
    try:
        fitz = _import_pdf()

        if not shutil.which("tesseract"):
            return ""
        doc = fitz.open(str(path))
        parts: list[str] = []
        env = dict(os.environ, OMP_THREAD_LIMIT="1")  # 부하 높은 서버에서 tesseract 스레드 경합 방지
        try:
            with tempfile.TemporaryDirectory(prefix="auto_digest_ocr_") as td:
                for i in range(min(len(doc), max_pages)):
                    pix = doc[i].get_pixmap(dpi=dpi)
                    png = os.path.join(td, f"p{i}.png")
                    pix.save(png)
                    r = subprocess.run(
                        ["tesseract", png, "stdout", "-l", "kor+eng", "--psm", "6"],
                        capture_output=True, text=True, timeout=120, check=False, env=env,
                    )
                    parts.append(r.stdout or "")
        finally:
            doc.close()
        return "\n".join(parts).strip()
    except Exception:
        return ""


def extract_text(path: pathlib.Path) -> tuple[str, str]:
    """(텍스트, 추출방법)을 돌려준다. 방법: text|markitdown|pymupdf|ocr|none"""
    ext = path.suffix.lower()
    if ext in PLAIN_TEXT_EXT:
        try:
            return path.read_text(encoding="utf-8", errors="ignore"), "text"
        except OSError:
            return "", "none"

    if ext == ".pdf":
        # 1) PyMuPDF 텍스트 레이어가 충분하면 바로 쓴다(빠름)
        fitz_text = _extract_pdf_fitz(path)
        if len(fitz_text.strip()) >= MIN_TEXT_CHARS:
            return fitz_text.strip(), "pymupdf"
        # 2) 텍스트가 거의 없는 PDF는 MarkItDown도 시도해 본다
        md_text = _extract_markitdown(path)
        if len(md_text.strip()) > len(fitz_text.strip()):
            text, method = md_text.strip(), "markitdown"
        else:
            text, method = fitz_text.strip(), ("pymupdf" if fitz_text.strip() else "none")
        # 3) 그래도 부족하면 스캔 PDF로 보고 OCR 폴백
        if len(text) < MIN_TEXT_CHARS:
            ocr_text = _ocr_pdf(path)
            if len(ocr_text.strip()) > len(text):
                text, method = ocr_text.strip(), "ocr"
        return text, method

    md_text = _extract_markitdown(path)
    if md_text.strip():
        return md_text.strip(), "markitdown"
    return "", "none"


# ───────────────────────── 3줄 요약 ─────────────────────────
def _local_3lines(text: str) -> str:
    # C2_LOCAL_LINES_V1=0: 이전 공백 처리로 즉시 복귀.
    t = re.sub(r"\s+", " ", text or "").strip() if os.getenv("C2_LOCAL_LINES_V1", "1") == "0" else re.sub(r"[^\S\n]+", " ", (text or "").replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not t:
        return ""
    sents = re.split(r"(?<=[.!?。！？])\s+|\n+", t)
    out: list[str] = []
    for s in sents:
        s = s.strip(" -•\t")
        if len(s) >= 12:
            out.append(s[:140] + ("…" if len(s) > 140 else ""))
        if len(out) >= 3:
            break
    if not out:
        out = [t[:140]]
    return "\n".join(f"{i+1}. {x}" for i, x in enumerate(out))


def summarize_text(text: str, use_llm: bool = True) -> tuple[str, str]:
    """(요약, 출처). 무료 LLM 실패 시 로컬 발췌로 폴백한다."""
    if use_llm:
        try:
            import free_llm_helper

            s = free_llm_helper.summarize_3lines(text[:2000], public_data=False)
            s = (s or "").strip()
            if len(s) >= 15:
                return s, "free_llm_helper"
        except Exception:
            pass
    return _local_3lines(text), "local_fallback"


# ───────────────────────── Meilisearch ─────────────────────────
def ensure_meili_index() -> bool:
    if MEILI_INDEX in pgs.meili_existing_indexes():
        return True
    try:
        pgs.meili_request("/indexes", {"uid": MEILI_INDEX, "primaryKey": "id"}, method="POST", timeout=10)
    except Exception:
        pass
    for _ in range(24):
        if MEILI_INDEX in pgs.meili_existing_indexes():
            return True
        time.sleep(0.25)
    return MEILI_INDEX in pgs.meili_existing_indexes()


def meili_add_document(doc: dict) -> None:
    res = pgs.meili_request(
        f"/indexes/{MEILI_INDEX}/documents?primaryKey=id", [doc], method="POST", timeout=10
    )
    uid = res.get("taskUid")
    if uid is None:
        return
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            t = pgs.meili_request(f"/tasks/{uid}", timeout=5)
        except Exception:
            time.sleep(0.15)
            continue
        st = t.get("status")
        if st == "succeeded":
            return
        if st == "failed":
            raise RuntimeError(f"meili task failed: {t.get('error')}")
        time.sleep(0.15)


# ───────────────────────── 상태 파일 ─────────────────────────
def load_state(path: pathlib.Path = STATE_PATH) -> dict:
    state = {
        "schema": "auto_digest_index.v1",
        "updated_at": None,
        "inbox": str(INBOX_DEFAULT),
        "meili_index": MEILI_INDEX,
        "pgvector_table": "doc_embeddings",
        "processed": {},
        "stats": {"total": 0, "last_run_at": None, "last_run_processed": 0},
    }
    try:
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(old, dict):
                state.update(old)
                state.setdefault("processed", {})
                state.setdefault("stats", {})
    except Exception:
        pass
    return state


def save_state(state: dict, path: pathlib.Path = STATE_PATH) -> None:
    state["updated_at"] = _now()
    state["stats"]["total"] = len(state.get("processed", {}))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# ───────────────────────── 1건 소화 ─────────────────────────
def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def process_file(path: pathlib.Path, conn, state: dict, use_llm: bool = True) -> dict:
    t0 = time.perf_counter()
    raw = path.read_bytes()
    sha = _sha256_bytes(raw)
    ext = path.suffix.lower()
    text, method = extract_text(path)
    text = re.sub(r"\n{3,}", "\n\n", text or "").strip()
    if not text:
        raise RuntimeError("텍스트 추출 0자")
    title = path.stem
    t_sum = time.perf_counter()
    summary, summary_src = summarize_text(text, use_llm=use_llm)
    summary_ms = round((time.perf_counter() - t_sum) * 1000, 1)
    now = _now()
    # Meilisearch 문서 ID는 영숫자·하이픈·밑줄만 허용 → ':' 대신 '-' (pgvector ID와 동일하게 유지)
    doc_id = f"digest-{sha[:12]}"

    # 1) Meilisearch 색인
    try:
        meili_add_document({
            "id": doc_id,
            "title": title,
            "filename": path.name,
            "ext": ext.lstrip("."),
            "summary": summary,
            "text": text[:8000],
            "chars": len(text),
            "method": method,
            "ts": now,
        })
        meili_ok, meili_err = True, ""
    except Exception as e:  # Meili 장애가 소화 전체를 막지 않게
        meili_ok, meili_err = False, f"{type(e).__name__}: {e}"

    # 2) pgvector 색인 (제목+요약+본문 앞부분으로 임베딩)
    embed_src = f"{title}\n{summary}\n{text[:6000]}"
    pgs.upsert_document(
        conn,
        doc_id=doc_id,
        source="auto_digest",
        ref_id=path.name,
        title=title,
        content=text[: pgs.CONTENT_MAX],
        meta={
            "filename": path.name,
            "ext": ext.lstrip("."),
            "method": method,
            "chars": len(text),
            "sha256": sha,
            "summary": summary,
            "summary_source": summary_src,
            "ts": now,
        },
        embed_text_override=embed_src,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    rec = {
        "file": path.name,
        "doc_id": doc_id,
        "title": title,
        "ext": ext.lstrip("."),
        "bytes": len(raw),
        "chars": len(text),
        "extract_method": method,
        "summary": summary,
        "summary_source": summary_src,
        "summary_ms": summary_ms,
        "meili_index": MEILI_INDEX,
        "meili_ok": meili_ok,
        "meili_error": meili_err,
        "pgvector_id": doc_id,
        "sha256": sha,
        "processed_at": now,
        "elapsed_ms": elapsed_ms,
    }
    state["processed"][sha] = rec
    return rec


def _list_inbox(inbox: pathlib.Path) -> list[pathlib.Path]:
    if not inbox.exists():
        return []
    return sorted(
        p for p in inbox.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in SUPPORTED
    )


def run_once(inbox: pathlib.Path = INBOX_DEFAULT, limit: int | None = None,
             use_llm: bool = True, state_path: pathlib.Path = STATE_PATH) -> dict:
    t0 = time.perf_counter()
    inbox = pathlib.Path(inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    state = load_state(state_path)
    state["inbox"] = str(inbox)

    candidates = _list_inbox(inbox)
    pending: list[pathlib.Path] = []
    for p in candidates:
        try:
            sha = _sha256_bytes(p.read_bytes())
        except OSError:
            continue
        if sha in state["processed"]:
            continue
        pending.append(p)
    if limit is not None:
        pending = pending[:limit]

    results: list[dict] = []
    errors: list[dict] = []
    conn = None
    meili_ready = False
    try:
        if pending:
            conn = pgs.db_connect()
            pgs.ensure_schema(conn)
            meili_ready = ensure_meili_index()
        for p in pending:
            try:
                rec = process_file(p, conn, state, use_llm=use_llm)
                save_state(state, state_path)  # 파일 1건마다 즉시 기록
                results.append(rec)
            except Exception as e:
                errors.append({"file": p.name, "error": f"{type(e).__name__}: {e}"})
        if results and conn is not None:
            # 새 다이제스트 문서가 늘었으니 IDF 표를 갱신해 둔다(다음 검색부터 반영)
            try:
                pgs.compute_idf(conn)
            except Exception:
                pass
    finally:
        if conn is not None:
            conn.close()

    state["stats"]["last_run_at"] = _now()
    state["stats"]["last_run_processed"] = len(results)
    save_state(state, state_path)

    return {
        "ok": len(errors) == 0,
        "inbox": str(inbox),
        "inbox_files": len(candidates),
        "pending_found": len(pending),
        "processed": len(results),
        "failed": len(errors),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        "meili_ready": meili_ready,
        "files": results,
        "errors": errors,
        "state_path": str(state_path),
        "total_processed": len(state["processed"]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="자동 소화기: 문서 추출→3줄 요약→Meili+pgvector 색인→기록")
    ap.add_argument("--inbox", default=str(INBOX_DEFAULT))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    out = run_once(pathlib.Path(args.inbox), limit=args.limit, use_llm=not args.no_llm)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(
            f"⚙️ 자동 소화 완료: 신규 {out['processed']}건 / 실패 {out['failed']}건 "
            f"/ 대기 {out['pending_found']}건 / {out['elapsed_ms']}ms (누적 {out['total_processed']}건)"
        )
        for f in out["files"]:
            print(f"  - {f['file']} → {f['doc_id']} [{f['extract_method']}→{f['summary_source']}, {f['chars']}자, {f['elapsed_ms']}ms]")
            for ln in f["summary"].splitlines()[:3]:
                print(f"      {ln}")
        for e in out["errors"]:
            print(f"  ! {e['file']}: {e['error']}")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
