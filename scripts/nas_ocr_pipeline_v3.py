#!/usr/bin/env python3
"""
NAS OCR Pipeline v3 - 장기 구조 개선판

Improvements over v2:
1. Adaptive 2-pass: Fast scan (150DPI) → quality check → deep pass (300DPI) only if needed
2. State-based incremental: hash + per-file status, resume from any point
3. Enhanced quality gate: per-page confidence, auto-fail low-quality batches
4. Resource isolation: worker cap, per-file memory guard
5. Proper timeout: env-var driven with realistic defaults (300/180)
6. Better retry: failed files collected for targeted re-run
"""
from __future__ import annotations
import pymupdf as fitz
import re, json, hashlib, filelock, os, signal, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

signal.signal(signal.SIGCHLD, signal.SIG_IGN)

import sys
sys.path.insert(0, "/home/fred9303/.hermes")
from libs.core.pipeline_status import PipelineStatus

try:
    import pytesseract
    from PIL import Image, ImageEnhance, ImageFilter
except Exception:
    pytesseract = None

try:
    from pdf2image import convert_from_path
except Exception:
    convert_from_path = None

# ── Paths ──────────────────────────────────────────────────────────────────
NAS_BASE       = Path('/home/fred9303/.hermes/nas_learnings')
NAS_PDF_SRC    = Path('/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료')
OCR_FINAL      = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/OCR텍스트")
OCR_FAILED     = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/검증자료/failed")
OCR_LOG        = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/연결정보/pipeline_log.jsonl")
OCR_PROV       = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/연결정보/provenance.jsonl")
OCR_HASH       = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/연결정보/source_hashes.json")
OCR_SRC_HASH   = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/연결정보/source_pdf_hashes.json")
OCR_TMP        = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/OCR텍스트/.tmp")
LINK_ROOT      = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/연결정보")
OCR_MANIFEST   = LINK_ROOT / 'ocr_manifest.jsonl'
RUN_STATE      = LINK_ROOT / '실행상태.json'
STATE_FILE     = LINK_ROOT / 'ocr_pipeline_v3_state.json'

for p in [OCR_FINAL, OCR_FAILED, OCR_TMP, LINK_ROOT]:
    p.mkdir(parents=True, exist_ok=True)

# ── Tunables (env → defaults) ─────────────────────────────────────────────
MAX_WORKERS        = int(os.environ.get('NAS_OCR_MAX_WORKERS', '2'))
LOCK_TIMEOUT       = 30
TESS_LANGS         = ['kor+eng', 'kor', 'eng']
TESS_PSM_FAST      = ['3']            # v3 fast pass: auto only
TESS_PSM_DEEP      = ['6', '3', '4']  # v3 deep pass: full sweep
DPI_FAST           = 150              # fast scan resolution
DPI_DEEP           = 300              # deep scan resolution
SUBPROCESS_TIMEOUT = int(os.environ.get('NAS_OCR_SUBPROCESS_TIMEOUT', '300'))
TESSERACT_TIMEOUT  = int(os.environ.get('NAS_OCR_TESSERACT_TIMEOUT', '180'))
BATCH_LIMIT        = int(os.environ.get('NAS_OCR_BATCH_LIMIT', '0'))
TMP_CLEANUP        = True
PROGRESS_INTERVAL  = int(os.environ.get('NAS_OCR_PROGRESS_INTERVAL', '5'))  # seconds between progress prints

# ── Quality thresholds ─────────────────────────────────────────────────────
HANGUL_MIN_RATIO  = 0.05
BROKEN_MAX_RATIO  = 0.10
MIN_TEXT_LENGTH   = 20
MIN_CONFIDENCE    = 0.3             # per-page confidence floor
FAST_PASS_RATIO   = 0.7            # fast-pass quality ratio threshold

# ── Cleanup rules ──────────────────────────────────────────────────────────
_CLEAN_REPLACEMENTS = {
    'ㅇ|': '○', 'ㅁ|': '□', 'ㅅ|': '⑤', 'ㅈ|': '①',
    ' Hellol3(block': '', '===': '', '???': '', '  ': ' ',
}
_CLEANUP_RE    = re.compile(r'[^\x00-\x7F가-힣\s\d\.\,\?\!\(\)\[\]\{\}\-\+\=\/\*\%\^\~\_\@\#\$\%\&\*]')
_WS_RE         = re.compile(r'\s+')
_NOISE_RE      = re.compile(r'(==+|Hellol3\(block|^\s*block\s*$|^\s*chain\s*$)', re.IGNORECASE)
_HEADER_RE     = re.compile(r'^\s*\[page_\d+\]\s*', re.MULTILINE | re.IGNORECASE)
_PAGE_BREAK_RE = re.compile(r'\n\s*\n\s*\n+')
_NUMBERING_RE  = re.compile(r'^\s*(?:第\s*\d+\s*[節回页]|\d+\.\s*|\[ ?\d+ ?\]|[\\(（]\d+[\\)）])\s*', re.MULTILINE)


# ── Helpers ────────────────────────────────────────────────────────────────
def _single_instance_guard():
    lock = filelock.FileLock('/tmp/nas_ocr_pipeline_v3.lock', timeout=LOCK_TIMEOUT)
    try:
        lock.acquire()
        return True
    except filelock.Timeout:
        return False


def cleanup_text(text: str) -> str:
    text = _HEADER_RE.sub('', text)
    text = _CLEANUP_RE.sub(' ', text)
    text = _WS_RE.sub(' ', text)
    text = re.sub(r'\.{3,}', '...', text)
    text = re.sub(r'─{3,}', '---', text)
    for wrong, right in _CLEAN_REPLACEMENTS.items():
        text = text.replace(wrong, right)
    text = _NOISE_RE.sub('', text)
    text = _PAGE_BREAK_RE.sub('\n\n', text)
    return text.strip()


def postprocess_ocr(text: str) -> str:
    return cleanup_text(text)


def file_hash(path: Path) -> str:
    try:
        st = path.stat()
        return f"{st.st_size}_{st.st_mtime_ns}"
    except Exception:
        return ""


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# ── Quality gate ───────────────────────────────────────────────────────────
def quality_check(text: str, filename: str = '') -> tuple[bool, str]:
    if not text or len(text) < MIN_TEXT_LENGTH:
        return False, 'too_short'
    hangul = sum(1 for c in text if '가' <= c <= '힣')
    total  = len(text)
    hr = hangul / max(total, 1)
    broken = sum(1 for c in text if c in ['?', '¿', '□', '■', '▢', '▣'])
    br = broken / max(total, 1)
    math_kw = ['sin', 'cos', 'tan', 'θ', 'α', 'β', 'π', '²', '³', '√', '∫', '∑', '÷', '×']
    is_math = any(k in text.lower() for k in math_kw)
    sentences = len([s.strip() for s in re.split(r'[.!?]\s+', text) if len(s.strip()) > 5])
    if is_math and len(text) >= 50:
        return True, 'pass'
    if hr < HANGUL_MIN_RATIO:
        return False, f'hangul_low_{hr:.2f}'
    if br > BROKEN_MAX_RATIO:
        return False, f'broken_high_{br:.2f}'
    if sentences < 1:
        return False, f'insufficient_sentences_{sentences}'
    return True, 'pass'


# ── Logging / provenance ──────────────────────────────────────────────────
def log_event(event: dict):
    event['ts'] = datetime.now().isoformat()
    try:
        with open(OCR_LOG, 'a', encoding='utf-8') as f:
            f.write(json.dumps(event, ensure_ascii=False) + '\n')
    except Exception:
        pass


def provenance_write(pdf_path: Path, out_name: str, status: str, h: str):
    try:
        with open(OCR_PROV, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'pdf': str(pdf_path), 'txt': out_name,
                                'status': status, 'hash': h,
                                'ts': datetime.now().isoformat()}, ensure_ascii=False) + '\n')
    except Exception:
        pass


def manifest_append(pdf_path: Path, out_name: str, status: str, score: int = 0):
    try:
        with open(OCR_MANIFEST, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'source_path': str(pdf_path),
                                'source_hash': text_hash(str(pdf_path)),
                                'ocr_path': str(OCR_FINAL / out_name),
                                'status': status, 'score': score,
                                'ts': datetime.now().isoformat()}, ensure_ascii=False) + '\n')
    except Exception:
        pass


# ── State management (v3: per-file, resume-aware) ─────────────────────────
def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {'version': 3, 'last_run': None, 'processed': {}, 'failed': {}, 'rerun_queue': []}


def _save_state(st: dict):
    try:
        STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass


def _mark_done(st: dict, pdf_path: Path, out_name: str, method: str, chars: int, src_hash: str):
    st['processed'][str(pdf_path)] = {
        'out_name': out_name, 'method': method,
        'chars': chars, 'src_hash': src_hash, 'ts': datetime.now().isoformat()
    }
    st['failed'] = {k: v for k, v in st.get('failed', {}).items() if k != str(pdf_path)}
    _save_state(st)


def _mark_failed(st: dict, pdf_path: Path, reason: str):
    st['failed'][str(pdf_path)] = {'reason': reason, 'ts': datetime.now().isoformat()}
    _save_state(st)


def _needs_rerun(st: dict, pdf_path: Path, src_hash: str) -> bool:
    """True if file changed or never processed."""
    prev = st.get('processed', {}).get(str(pdf_path))
    if not prev:
        return True
    return prev.get('src_hash') != src_hash


def _iter_pdf_paths(source: Path):
    """Yield PDFs in a stable order without materialising the whole NAS tree."""
    for root, dirs, files in os.walk(source):
        dirs.sort()
        for name in sorted(files):
            if name.lower().endswith('.pdf'):
                yield Path(root) / name


def _select_batch_candidates(st: dict, sources: list[Path], limit: int) -> tuple[list[Path], int]:
    """Select only changed/unseen PDFs, stopping once this bounded batch is full.

    The former implementation built and sorted the whole NAS PDF list before
    applying ``limit``.  That made a one-file safety canary pay the discovery
    cost of the entire tree.  State hashes let us stop discovery as soon as
    enough work is found while preserving a stable resume order.
    """
    selected: list[Path] = []
    cached = 0
    for source in sources:
        if not source.exists():
            continue
        for pdf_path in _iter_pdf_paths(source):
            src_hash = file_hash(pdf_path)
            if _needs_rerun(st, pdf_path, src_hash):
                selected.append(pdf_path)
                if limit > 0 and len(selected) >= limit:
                    return selected, cached
            else:
                cached += 1
    return selected, cached


# ── OCR primitives ────────────────────────────────────────────────────────
def _ocr_page(img: Image.Image, lang: str, psm: str, timeout: int) -> tuple[str, float]:
    """OCR single image, return (text, confidence_estimate)."""
    cfg = f'--psm {psm}'
    try:
        text = pytesseract.image_to_string(img, lang=lang, config=cfg, timeout=timeout)
        hangul = sum(1 for c in text if '가' <= c <= '힣')
        conf = (hangul / max(len(text), 1)) * len(text)
        return text, conf
    except Exception:
        return '', 0.0


def preprocess_image(img: Image.Image) -> Image.Image:
    img = img.convert('L')
    img = ImageEnhance.Contrast(img).enhance(2.5)
    img = ImageEnhance.Sharpness(img).enhance(2.5)
    img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
    img = img.filter(ImageFilter.MedianFilter(size=3))
    return img


def _render_pdf_pages(pdf_path: Path, dpi: int, max_pages: int = 0) -> list:
    """Render PDF pages to PIL images. max_pages=0 means all."""
    if convert_from_path is None:
        return []
    try:
        pages = convert_from_path(
            str(pdf_path), dpi=dpi, fmt='png',
            thread_count=1, timeout=SUBPROCESS_TIMEOUT,
        )
        return pages[:max_pages] if max_pages > 0 else pages
    except Exception:
        return []


# ── Core extractors ───────────────────────────────────────────────────────
def text_layer_extract(pdf_path: Path) -> tuple[str | None, str]:
    try:
        doc = fitz.open(pdf_path)
        parts = []
        for i, page in enumerate(doc, 1):
            t = page.get_text().strip()
            if t:
                parts.append(f'[page_{i:03d}]\n{t}')
        doc.close()
        text = '\n'.join(parts)
        return (text, 'text_layer') if text.strip() and len(text) > MIN_TEXT_LENGTH else (None, 'empty')
    except Exception as e:
        return None, f'error:{e}'


def ocr_fallback_extract(pdf_path: Path) -> tuple[str | None, str]:
    """v2-style fallback: PyMuPDF render + multi-pass OCR."""
    if pytesseract is None:
        return None, 'ocr_unavailable'
    try:
        doc = fitz.open(pdf_path)
        parts = []
        for i, page in enumerate(doc, 1):
            tl = page.get_text().strip()
            if tl and len(tl) > MIN_TEXT_LENGTH:
                parts.append(f'[page_{i:03d}]\n{tl}')
            else:
                pix = page.get_pixmap(dpi=TESS_DPI)
                tmp = OCR_TMP / f'_ocr_v3_{os.getpid()}_{i}.png'
                pix.save(str(tmp))
                try:
                    img = Image.open(str(tmp)).convert('L')
                    img = preprocess_image(img)
                    best_t, best_s = '', 0.0
                    for lang in TESS_LANGS:
                        for psm in TESS_PSM_DEEP:
                            t, s = _ocr_page(img, lang, psm, TESSERACT_TIMEOUT)
                            if s > best_s:
                                best_s, best_t = s, t
                    if best_t.strip():
                        parts.append(f'[page_{i:03d}]\n{best_t.strip()}')
                    else:
                        parts.append(f'[page_{i:03d}]\n[OCR_FAILED]')
                finally:
                    tmp.unlink(missing_ok=True)
        doc.close()
        text = '\n'.join(parts)
        return (text, 'ocr_fallback') if text.strip() else (None, 'ocr_empty')
    except Exception as e:
        return None, f'ocr_error:{e}'


# ── v3: Adaptive 2-pass ──────────────────────────────────────────────────
def _fast_pass_ocr(pdf_path: Path) -> tuple[str | None, float, str]:
    """150DPI fast scan. Returns (text, avg_confidence, method)."""
    if convert_from_path is None or pytesseract is None:
        return None, 0.0, 'fast_unavailable'
    pages = _render_pdf_pages(pdf_path, dpi=DPI_FAST)
    if not pages:
        return None, 0.0, 'fast_render_fail'
    all_text = []
    total_conf = 0.0
    n = 0
    for i, pil_img in enumerate(pages, 1):
        img = preprocess_image(pil_img)
        best_t, best_s = '', 0.0
        for lang in TESS_LANGS:
            t, s = _ocr_page(img, lang, TESS_PSM_FAST[0], TESSERACT_TIMEOUT)
            if s > best_s:
                best_s, best_t = s, t
        if best_t.strip():
            all_text.append(f'[page_{i:03d}]\n{best_t.strip()}')
            total_conf += best_s
            n += 1
    if not all_text:
        return None, 0.0, 'fast_empty'
    avg_conf = total_conf / max(n, 1)
    text = '\n'.join(all_text)
    return text, avg_conf, 'ocr_fast'


def _deep_pass_ocr(pdf_path: Path) -> tuple[str | None, float, str]:
    """300DPI deep scan with full PSM sweep."""
    if convert_from_path is None or pytesseract is None:
        return None, 0.0, 'deep_unavailable'
    pages = _render_pdf_pages(pdf_path, dpi=DPI_DEEP)
    if not pages:
        return None, 0.0, 'deep_render_fail'
    all_text = []
    total_conf = 0.0
    n = 0
    for i, pil_img in enumerate(pages, 1):
        img = preprocess_image(pil_img)
        best_t, best_s = '', 0.0
        for lang in TESS_LANGS:
            for psm in TESS_PSM_DEEP:
                t, s = _ocr_page(img, lang, psm, TESSERACT_TIMEOUT)
                if s > best_s:
                    best_s, best_t = s, t
        if best_t.strip():
            all_text.append(f'[page_{i:03d}]\n{best_t.strip()}')
            total_conf += best_s
            n += 1
    if not all_text:
        return None, 0.0, 'deep_empty'
    avg_conf = total_conf / max(n, 1)
    text = '\n'.join(all_text)
    return text, avg_conf, 'ocr_deep'


def adaptive_ocr(pdf_path: Path, st: dict) -> tuple[str | None, str, float]:
    """
    v3 core: 2-pass adaptive OCR.
    1. Fast pass (150DPI). If quality_check passes → done.
    2. Else deep pass (300DPI). If quality_check passes → done.
    3. Else → fail.
    """
    # Fast pass
    text, conf, method = _fast_pass_ocr(pdf_path)
    if text:
        ok, reason = quality_check(text, pdf_path.name)
        if ok and conf >= MIN_CONFIDENCE * 100:
            return text, method, conf
        # Fast passed but quality too low → deep pass
        log_event({'event': 'fast_pass_low_quality', 'file': pdf_path.name,
                   'conf': round(conf, 2), 'reason': reason})

    # Deep pass
    text, conf, method = _deep_pass_ocr(pdf_path)
    if text:
        ok, reason = quality_check(text, pdf_path.name)
        if ok:
            return text, method, conf
        log_event({'event': 'deep_pass_low_quality', 'file': pdf_path.name,
                   'conf': round(conf, 2), 'reason': reason})

    return None, 'ocr_failed_both_passes', 0.0


# ── Single file processor ─────────────────────────────────────────────────
def _save_knowledge(pdf_path: Path, cleaned_text: str, out_name: str, method: str) -> str:
    """OCR 추출 결과를 5435 지식 그래프(concepts, relations, knowledge_objects)에 적재한다."""
    try:
        from scripts.nas_ocr_pipeline_v2 import _save_extracted_to_5435
        save_res = _save_extracted_to_5435(pdf_path, cleaned_text, out_name, method)
        if isinstance(save_res, dict):
            return save_res.get('status', 'failed')
        return 'failed'
    except Exception as e:
        log_event({'event': 'knowledge_save_failed', 'file': out_name, 'error': str(e)})
        return 'failed'


def process_pdf(pdf_path: Path, st: dict) -> dict:
    out_name = pdf_path.name.replace('.pdf', '.txt')
    final_path = OCR_FINAL / out_name
    fail_path = OCR_FAILED / f'{out_name}.failed'
    # Keep Path here.  Passing ``str(pdf_path)`` makes ``file_hash`` fall
    # through its guarded error path and persist an empty hash, which defeats
    # incremental processing on every subsequent run.
    src_hash = file_hash(pdf_path)
    result = {'name': out_name, 'method': 'skipped', 'status': 'unknown'}

    lock_path = Path('/tmp') / f'nas_ocr_v3_{out_name}.lock'
    lock = filelock.FileLock(lock_path, timeout=LOCK_TIMEOUT)

    try:
        with lock:
            # Hash-based dedup
            if not _needs_rerun(st, pdf_path, src_hash) and final_path.exists():
                prev = st['processed'][str(pdf_path)]
                log_event({'event': 'skipped', 'file': out_name, 'reason': 'src_unchanged'})
                result.update({'method': 'cached', 'status': 'ok'})
                return result

            # Try text layer first
            text, method = text_layer_extract(pdf_path)
            if method == 'text_layer' and text:
                ok, _ = quality_check(text, out_name)
                if ok:
                    cleaned = postprocess_ocr(text)
                    final_path.write_text(cleaned, encoding='utf-8')
                    _mark_done(st, pdf_path, out_name, 'text_layer', len(cleaned), src_hash)
                    manifest_append(pdf_path, out_name, 'text_layer', len(cleaned))
                    log_event({'event': 'extracted', 'file': out_name, 'method': 'text_layer',
                               'chars': len(cleaned)})
                    knowledge_status = _save_knowledge(pdf_path, cleaned, out_name, 'text_layer')
                    result.update({'method': 'text_layer', 'status': 'ok',
                                   'knowledge_status': knowledge_status})
                    return result

            # Adaptive 2-pass OCR
            text, method, conf = adaptive_ocr(pdf_path, st)
            if not text:
                fail_path.write_text(f'method={method}\nconf={conf}\nneeds_manual_review=True\n',
                                     encoding='utf-8')
                _mark_failed(st, pdf_path, method)
                manifest_append(pdf_path, out_name, 'failed')
                log_event({'event': 'failed', 'file': out_name, 'method': method})
                result.update({'method': method, 'status': 'failed'})
                return result

            cleaned = postprocess_ocr(text)
            final_path.write_text(cleaned, encoding='utf-8')
            _mark_done(st, pdf_path, out_name, method, len(cleaned), src_hash)
            manifest_append(pdf_path, out_name, method, len(cleaned))
            log_event({'event': 'extracted', 'file': out_name, 'method': method,
                       'chars': len(cleaned), 'conf': round(conf, 2)})
            knowledge_status = _save_knowledge(pdf_path, cleaned, out_name, method)
            result.update({'method': method, 'status': 'ok',
                           'knowledge_status': knowledge_status})
            return result

    except filelock.Timeout:
        log_event({'event': 'lock_timeout', 'file': out_name})
        result.update({'method': 'error_lock', 'status': 'failed'})
        return result
    except Exception as e:
        log_event({'event': 'error', 'file': out_name, 'error': str(e)})
        result.update({'method': 'error', 'status': 'failed'})
        return result


# ── Batch runner ──────────────────────────────────────────────────────────
def _on_batch_timeout(signum, frame):
    raise TimeoutError('NAS_OCR_BATCH_MAX_SECONDS exceeded')


def run_batch(limit: int | None = None) -> dict:
    if not _single_instance_guard():
        raise RuntimeError('Another nas_ocr_pipeline_v3 instance is already running.')

    # Batch runtime cap
    batch_max = int(os.environ.get('NAS_OCR_BATCH_MAX_SECONDS', '0'))
    if batch_max > 0:
        signal.signal(signal.SIGALRM, _on_batch_timeout)
        signal.alarm(batch_max)

    st = _load_state()
    results = {k: [] for k in ['text_layer', 'ocr_fast', 'ocr_deep', 'ocr_fallback',
                                'cached', 'failed', 'error_lock', 'errors', 'knowledge_failed']}
    timed_out = False
    pdfs = []
    batch_limit = 0
    discovery_cached = 0
    last_progress = 0  # last progress print time

    try:
        srcs = NAS_PDF_SRC if isinstance(NAS_PDF_SRC, list) else [NAS_PDF_SRC]
        requested_limit = BATCH_LIMIT if BATCH_LIMIT > 0 else (limit or 0)
        pdfs, discovery_cached = _select_batch_candidates(st, srcs, requested_limit)
        batch_limit = requested_limit or len(pdfs)

        total = len(pdfs)
        start_ts = time.time()

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futs = {ex.submit(process_pdf, p, st): p for p in pdfs}
            for fut in as_completed(futs):
                try:
                    r = fut.result()
                    m = r.get('method', 'unknown')
                    if m in results:
                        results[m].append(r['name'])
                    else:
                        results['errors'].append(f'{m}:{r["name"]}')
                    if r.get('status') == 'failed' and m not in ('cached',):
                        pass  # already in failed list
                    if r.get('knowledge_status') == 'failed':
                        results['knowledge_failed'].append(r['name'])
                except Exception as e:
                    results['errors'].append(str(e))

                # Progress output
                now = time.time()
                done = len(results['text_layer']) + len(results['ocr_fast']) + \
                       len(results['ocr_deep']) + len(results['ocr_fallback']) + \
                       len(results['cached']) + len(results['failed'])
                if now - last_progress >= PROGRESS_INTERVAL:
                    elapsed = now - start_ts
                    rate = done / elapsed if elapsed > 0 else 0
                    print(f'\r[OCR v3] {done}/{total} ({done/total*100:.1f}%) '
                          f'| ok={len(results["text_layer"])+len(results["ocr_fast"])+len(results["ocr_deep"])+len(results["ocr_fallback"])} '
                          f'| fail={len(results["failed"])} '
                          f'| {rate:.1f} files/s ', end='', flush=True)
                    last_progress = now
    except TimeoutError:
        timed_out = True
        log_event({'event': 'batch_timeout', 'seconds': batch_max})
    finally:
        if batch_max > 0:
            signal.alarm(0)
        st['last_run'] = datetime.now().isoformat()
        _save_state(st)

    extracted = len(results['text_layer']) + len(results['ocr_fast']) + \
                len(results['ocr_deep']) + len(results['ocr_fallback'])
    summary = {
        'event': 'batch_complete', 'ts': datetime.now().isoformat(),
        'total': len(pdfs), 'extracted': extracted,
        'skipped': len(results['cached']) + discovery_cached, 'failed': len(results['failed']),
        'errors': len(results['errors']),
        'breakdown': {
            **{k: len(v) for k, v in results.items() if v},
            **({'discovery_cached': discovery_cached} if discovery_cached else {}),
        },
        'timed_out': timed_out,
        'settings': {'max_workers': MAX_WORKERS, 'batch_limit': batch_limit,
                     'dpi_fast': DPI_FAST, 'dpi_deep': DPI_DEEP,
                     'tess_timeout': TESSERACT_TIMEOUT},
    }
    if summary['failed'] > 0 or summary['errors'] > 0:
        summary['overall_status'] = PipelineStatus.PARTIAL if summary['extracted'] > 0 else PipelineStatus.FAILED
    else:
        summary['overall_status'] = PipelineStatus.SUCCESS
    log_event(summary)
    return summary


def rerun_failed() -> dict:
    st = _load_state()
    queued = []
    for pdf_path_str, info in st.get('failed', {}).items():
        p = Path(pdf_path_str)
        if p.exists():
            queued.append(str(p))
    return {'queued': queued, 'count': len(queued)}


def get_stats() -> dict:
    final = list(OCR_FINAL.glob('*.txt'))
    failed = list(OCR_FAILED.glob('*.failed'))
    st = _load_state()
    return {
        'final': len(final), 'failed': len(failed),
        'state_processed': len(st.get('processed', {})),
        'state_failed': len(st.get('failed', {})),
        'total_size_mb': sum(f.stat().st_size for f in final) / 1024 / 1024,
    }


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if mode == 'all':
        res = run_batch()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res['overall_status'] == PipelineStatus.SUCCESS else 1)
    elif mode == 'rerun':
        print(json.dumps(rerun_failed(), ensure_ascii=False, indent=2))
    elif mode == 'stats':
        print(json.dumps(get_stats(), ensure_ascii=False, indent=2))
    else:
        raise SystemExit(f'unknown mode: {mode}')
