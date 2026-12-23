#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""투자자료 0토큰 색인 + 이미지 PDF 배치 OCR (261221-INVF-P2).

원칙
- 50만 파일 전수 OCR 금지. `.docx` 와 '텍스트 PDF'는 텍스트만 뽑아 0토큰으로 색인한다.
- '이미지 PDF'(텍스트 레이어 없음)만 OCR 한다. NAS 원본을 두 번 읽지 않도록
  `/tmp` 로 1회 복사 → SHA-256 계산 → 5개 배치 OCR → 정리.
- 부하 완화 기준: load1 >= 5.0 이면 OCR 을 대기(건너뛰고 다음 회차로). (원안 2.5 → 완화)
- OCR 산출물에는 `source_type: ocr_unverified` 메타를 반드시 붙인다(검증 전 텍스트).

롤백: INVF_INDEX_V1=0 이면 아무것도 하지 않는다.

사용
    python3 invest_archive_index.py --dry-run           # 대상 세기만
    python3 invest_archive_index.py                     # 색인 갱신
    python3 invest_archive_index.py --ocr-batch 5       # OCR 배치 크기
    python3 invest_archive_index.py --root <경로>       # 대상 폴더 바꾸기
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

V1_ENV = 'INVF_INDEX_V1'
DEFAULT_ROOT = '/mnt/nas_10tb/hermes/02_투자_자산'
STATE_DIR = os.path.expanduser('~/.hermes/state')
INDEX_PATH = os.path.join(STATE_DIR, 'invest_archive_index.json')
TMP_PREFIX = 'invf_pdf_'
LOAD_LIMIT = 5.0          # 이 값 이상이면 OCR 대기(261221-INVF-P2 완화 기준)
MAX_PDF_BYTES = 80 * 1024 * 1024   # /tmp 복사 상한(디스크 보호)
PREVIEW_CHARS = 800      # 색인에는 미리보기만. 전문은 원본에서 필요할 때 읽는다
                         # (13,000건 × 전문을 넣으면 색인 json 이 수십 MB 로 불어난다).
TEXT_EXT = {'.txt', '.md', '.csv'}
DOCX_EXT = {'.docx'}
PDF_EXT = {'.pdf'}
SKIP_DIR = {'.git', '__pycache__', 'node_modules', '.venv', '_backups'}


def log(msg):
    sys.stderr.write('[invf] %s\n' % msg)


def load1():
    """1분 부하. 못 읽으면 0(막지 않는다)."""
    try:
        with open('/proc/loadavg') as f:
            return float(f.read().split()[0])
    except Exception:
        return 0.0


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIR]
        for name in filenames:
            ext = os.path.splitext(name)[1].lower()
            if ext in TEXT_EXT or ext in DOCX_EXT or ext in PDF_EXT:
                yield os.path.join(dirpath, name), ext


def read_text_file(path, limit=400_000):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read(limit)
    except Exception as e:
        log('텍스트 읽기 실패 %s: %s' % (path, e))
        return ''


def read_docx(path, limit=400_000):
    """docx 는 zip 안 word/document.xml 이 본문이다. python-docx 없이 0의존으로 뽑는다."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read('word/document.xml').decode('utf-8', 'replace')
    except Exception as e:
        log('docx 열기 실패 %s: %s' % (path, e))
        return ''
    xml = re.sub(r'</w:p>', '\n', xml)
    xml = re.sub(r'<[^>]+>', '', xml)
    xml = xml.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    return xml[:limit]


def pdf_text(path, limit=400_000):
    """PDF 텍스트 레이어. pypdf → fitz 순으로 시도. 실패하면 빈 문자열(→이미지 PDF 후보)."""
    try:
        import pypdf  # noqa: F401
        from pypdf import PdfReader
        r = PdfReader(path)
        out = []
        for page in r.pages[:60]:
            out.append(page.extract_text() or '')
            if sum(len(x) for x in out) > limit:
                break
        return ('\n'.join(out))[:limit]
    except Exception:
        pass
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(path)
        out = []
        for i, page in enumerate(doc):
            if i >= 60:
                break
            out.append(page.get_text() or '')
            if sum(len(x) for x in out) > limit:
                break
        return ('\n'.join(out))[:limit]
    except Exception as e:
        log('pdf 텍스트 추출 실패 %s: %s' % (path, e))
        return ''


def looks_scanned(text, pages=1):
    """텍스트가 거의 없으면 이미지 PDF 로 본다(쪽당 글자 40자 미만)."""
    return len((text or '').strip()) < 40 * max(1, pages)


def ocr_one(src_path):
    """이미지 PDF 1개 OCR. NAS 원본은 1회만 읽어 /tmp 로 복사한다."""
    base = os.path.basename(src_path)
    tmpdir = tempfile.mkdtemp(prefix=TMP_PREFIX)
    dst = os.path.join(tmpdir, base)
    try:
        shutil.copy2(src_path, dst)          # NAS 읽기 1회
        digest = sha256_of(dst)
        text = ''
        # 1순위 tesseract (페이지를 이미지로 뽑아 OCR)
        try:
            import fitz
            doc = fitz.open(dst)
            parts = []
            for i, page in enumerate(doc):
                if i >= 20:
                    break
                pix = page.get_pixmap(dpi=200)
                img = os.path.join(tmpdir, 'p%03d.png' % i)
                pix.save(img)
                r = subprocess.run(['tesseract', img, 'stdout', '-l', 'kor+eng'],
                                   capture_output=True, text=True, timeout=120)
                parts.append(r.stdout or '')
            text = '\n'.join(parts)
        except Exception as e:
            log('tesseract OCR 실패 %s: %s' % (base, e))
        return {
            'text': text,
            'sha256': digest,
            'source_type': 'ocr_unverified',
            'ocr_engine': 'tesseract',
            'ocr_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)   # /tmp 즉시 정리


def build_index(root, dry=False, ocr_batch=5, do_ocr=True):
    if os.environ.get(V1_ENV, '1') == '0':
        log('%s=0 — 아무것도 하지 않습니다(롤백 스위치).' % V1_ENV)
        return {'ok': True, 'skipped': 'rollback'}

    stats = {'docx': 0, 'text_pdf': 0, 'image_pdf': 0, 'text': 0,
             'ocr_done': 0, 'ocr_deferred_load': 0, 'errors': 0}
    entries = {}
    image_pdfs = []

    for path, ext in iter_files(root):
        rel = os.path.relpath(path, root)
        if dry:
            if ext in DOCX_EXT:
                stats['docx'] += 1
            elif ext in PDF_EXT:
                stats['image_pdf'] += 1     # 실제 판별은 본실행에서
            else:
                stats['text'] += 1
            continue
        try:
            st = os.stat(path)
            item = {'path': rel, 'size': st.st_size, 'mtime': int(st.st_mtime)}
            if ext in DOCX_EXT:
                item['text'] = read_docx(path)
                item['source_type'] = 'docx'
                stats['docx'] += 1
            elif ext in PDF_EXT:
                txt = pdf_text(path)
                if looks_scanned(txt):
                    item['source_type'] = 'pdf_image_pending'
                    item['text'] = ''
                    image_pdfs.append((rel, path))
                    stats['image_pdf'] += 1
                else:
                    item['text'] = txt
                    item['source_type'] = 'pdf_text'
                    stats['text_pdf'] += 1
            else:
                item['text'] = read_text_file(path)
                item['source_type'] = 'text'
                stats['text'] += 1
            raw_len = len(item.get('text') or '')
            item['text'] = (item.get('text') or '')[:PREVIEW_CHARS]
            item['text_len'] = raw_len
            entries[rel] = item
        except Exception as e:
            stats['errors'] += 1
            log('색인 실패 %s: %s' % (rel, e))

    # 이미지 PDF OCR — 5개 배치, load1 가드
    if do_ocr and image_pdfs:
        for i in range(0, len(image_pdfs), max(1, ocr_batch)):
            if load1() >= LOAD_LIMIT:
                stats['ocr_deferred_load'] += len(image_pdfs) - i
                log('load1 %.2f >= %.1f — 남은 OCR %d건 다음 회차로'
                    % (load1(), LOAD_LIMIT, len(image_pdfs) - i))
                break
            for rel, path in image_pdfs[i:i + ocr_batch]:
                if os.path.getsize(path) > MAX_PDF_BYTES:
                    log('너무 큼(복사 생략) %s' % rel)
                    stats['ocr_deferred_load'] += 1
                    continue
                res = ocr_one(path)
                e = entries.setdefault(rel, {'path': rel})
                _rl = len(res.get('text') or '')
                res['text'] = (res.get('text') or '')[:PREVIEW_CHARS]
                res['text_len'] = _rl
                e.update(res)
                stats['ocr_done'] += 1

    if dry:
        return {'ok': True, 'dry': True, 'stats': stats}

    out = {'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
           'root': root, 'stats': stats, 'entries': entries}
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = INDEX_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, INDEX_PATH)
    return {'ok': True, 'stats': stats, 'index': INDEX_PATH, 'files': len(entries)}


def main(argv=None):
    ap = argparse.ArgumentParser(description='투자자료 0토큰 색인 + 배치 OCR')
    ap.add_argument('--root', default=DEFAULT_ROOT)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--ocr-batch', type=int, default=5)
    ap.add_argument('--no-ocr', action='store_true')
    args = ap.parse_args(argv)

    if not os.path.isdir(args.root):
        print(json.dumps({'ok': False, 'error': 'no such root: %s' % args.root},
                         ensure_ascii=False))
        return 2
    res = build_index(args.root, dry=args.dry_run, ocr_batch=args.ocr_batch,
                      do_ocr=not args.no_ocr)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get('ok') else 1


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
