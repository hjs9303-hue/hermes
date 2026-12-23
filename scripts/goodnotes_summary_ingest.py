#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GoodNotes typed PDF -> isolated [내 요약집] notes & 0-token blank 4-choice quiz.

원칙:
- 유료 API 0원 · 신규 데몬 0개 · delete=0 (삭제 대신 active=false).
- 산안기/산업안전/안전관리/건설안전/위험물/플랜 등 시험 외 노트 2중 차단.
- 《기계의 진리》 1,493제 본진 DB와 물리 격리된 study_my_notes.json · study_my_quiz.json 사용.
- STUDY_GOODNOTES_V1=0 설정 시 즉시 무변경 정상 종료(rc=0).
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))

DEFAULT_OUT_DIR = Path(
    "/home/fred9303/.hermes/services/runtime/dashboard/static/study_modules/data"
)

FORBIDDEN_KEYWORDS = (
    "산안기",
    "산안산기",
    "산업안전",
    "안전관리",
    "건설안전",
    "위험물",
    "플랜트",
    "플랜트설비",
    "소방설비",
    "건축기사",
    "토목기사",
)

ALLOWED_SUBJECT_HINTS = {
    "기계일반": (
        "유압",
        "공압",
        "기계제작",
        "기계설계",
        "기계재료",
        "기계요소",
        "공작",
        "재료역학",
        "열역학",
        "유체",
        "역학",
        "용접",
        "절삭",
        "베어링",
        "기어",
    ),
    "NCS": (
        "독끝",
        "의사소통",
        "수리",
        "문제해결",
        "자료해석",
        "PSAT",
        "모듈",
        "명제",
        "추론",
        "기초독해",
        "기초논리",
        "운전직",
        "부산교통공사",
    ),
}

PARTICLES = (
    "에서는",
    "으로는",
    "에게는",
    "이라는",
    "라고는",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "의",
    "에",
    "로",
    "와",
    "과",
    "도",
    "만",
)

HEADER_FOOTER_RE = re.compile(
    r"^(?:[-–—]?\s*\d{1,3}\s*[-–—]?|\d+\s*/\s*\d+|GoodNotes.*|Page\s*\d+)$",
    re.I,
)
BULLET_RE = re.compile(r"^(?:[•▪▸◦●\-*◈]|(?:\d{1,2}|[①-⑮])[.)])\s+")
HEADING_RE = re.compile(r"^(?:\d{1,2}\.|\[.+?\]|◆|■|▶|유형\s*\d*\)?|◈)\s*(.{2,60})$")
NUM_UNIT_RE = re.compile(
    r"^\d+(?:\.\d+)?\s*(?:MPa|kPa|Pa|bar|mm|cm|m|kg|N|℃|°C|%|rpm|Hz|V|A|kW|W)$"
)
PURE_NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")

STOPWORDS = {
    "것", "수", "등", "때", "중", "내", "후", "전", "경우", "대한", "위해", "통해",
    "있다", "없다", "한다", "된다", "이다", "높아야함", "낮아야함", "작고", "크고",
    "다음", "아래", "그림", "설명", "특징", "종류", "방법", "원리", "조건", "기타",
    "관련", "해당", "이용", "사용", "발생", "정도", "상태", "문제", "정답", "해설",
    "기본", "내용", "유형", "적절한", "올바른", "아닌", "무엇", "가지", "이상", "이하",
}


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def sha1_short(text: str, length: int = 10) -> str:
    return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:length]


def normalize_for_hash(text: str) -> str:
    return re.sub(r"[\s•▪▸◦●\-*,.()\[\]{}:;/·]+", "", _nfc(text)).lower()


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, str(path))
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def is_forbidden_note(title: str, sample_text: str) -> tuple[bool, str]:
    hay = _nfc(f"{title} {sample_text[:2000]}").lower()
    for kw in FORBIDDEN_KEYWORDS:
        if kw.lower() in hay:
            return True, kw
    return False, ""


def detect_subject(title: str, sample_text: str) -> str:
    hay = _nfc(f"{title} {sample_text[:2000]}")
    scores = {
        subj: sum(1 for kw in kws if kw.lower() in hay.lower())
        for subj, kws in ALLOWED_SUBJECT_HINTS.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "기계일반"


def strip_particle(word: str) -> tuple[str, str]:
    clean = word.strip(".,;:()[]\"'「」『』")
    for p in sorted(PARTICLES, key=len, reverse=True):
        if clean.endswith(p) and len(clean) - len(p) >= 2:
            return clean[: -len(p)], p
    return clean, ""


def extract_pdf_pages_and_highlights(pdf_path: Path) -> list[dict]:
    """pypdf(있으면 주석 포함) 우선 시도, 미설치 시 pdftotext로 페이지별 추출."""
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
        pages_out = []
        for idx, page in enumerate(reader.pages, start=1):
            try:
                raw_text = _nfc(page.extract_text() or "")
            except Exception as exc:
                sys.stderr.write(f"[warn] page {idx} extract failed: {exc}\n")
                raw_text = ""

            annots_hints = []
            annots = page.get("/Annots") or []
            for a_ref in annots:
                try:
                    obj = a_ref.get_object()
                    subtype = str(obj.get("/Subtype", ""))
                    if subtype in ("/Highlight", "/Underline", "/Square", "/Text"):
                        contents = _nfc(str(obj.get("/Contents", "")).strip())
                        if contents:
                            annots_hints.append(contents)
                except Exception:
                    continue

            pages_out.append({"page": idx, "text": raw_text, "annots": annots_hints})
        return pages_out
    except ImportError:
        pass

    # Fallback: poppler pdftotext (form-feed '\x0c' separates pages)
    res = subprocess.run(
        ["pdftotext", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if res.returncode != 0:
        raise RuntimeError(f"pdftotext_failed(rc={res.returncode}): {res.stderr.strip()[:120]}")
    raw_pages = _nfc(res.stdout or "").split("\x0c")
    pages_out = []
    for idx, ptext in enumerate(raw_pages, start=1):
        if idx == len(raw_pages) and not ptext.strip():
            continue
        pages_out.append({"page": idx, "text": ptext, "annots": []})
    return pages_out


def extract_keywords(text: str, annot_hint: str) -> tuple[list[str], list[str]]:
    tokens = re.findall(r"[가-힣A-Za-z0-9°℃%./]{2,20}", _nfc(text))
    kws: list[str] = []
    emps: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        base, _ = strip_particle(tok)
        if len(base) < 2 or base in STOPWORDS or base in seen:
            continue
        if re.fullmatch(r"[가-힣]{2,12}|[A-Za-z]{2,8}\d*|\d+(?:\.\d+)?(?:[A-Za-z%℃°]+)", base):
            seen.add(base)
            kws.append(base)
            if annot_hint and base in annot_hint:
                emps.append(base)
    return kws[:6], emps[:6]


def clean_and_structure_pages(pages: list[dict]) -> list[dict]:
    sections: list[dict] = []
    current_heading = "핵심 요약"
    current_paras: list[dict] = []
    seen_para_ids: set[str] = set()

    def flush_section() -> None:
        if current_paras:
            sid = f"sec_{sha1_short(normalize_for_hash(current_heading), 8)}"
            sections.append(
                {
                    "section_id": sid,
                    "heading": current_heading,
                    "paragraphs": list(current_paras),
                }
            )
            current_paras.clear()

    for pinfo in pages:
        page_no = pinfo["page"]
        annots_join = " ".join(pinfo.get("annots", []))
        raw_lines = [_nfc(ln).strip() for ln in pinfo["text"].splitlines()]
        merged_lines: list[str] = []

        for ln in raw_lines:
            if not ln or HEADER_FOOTER_RE.match(ln):
                continue
            is_new_item = bool(BULLET_RE.match(ln) or HEADING_RE.match(ln))
            if (
                merged_lines
                and not is_new_item
                and len(merged_lines[-1]) < 90
                and not merged_lines[-1].endswith((".", "함", "음", "다", "됨", "임", "?", ":"))
            ):
                merged_lines[-1] = f"{merged_lines[-1]} {ln}"
            else:
                merged_lines.append(ln)

        for ln in merged_lines:
            h_match = HEADING_RE.match(ln)
            if h_match and len(ln) <= 45 and not ln.endswith(("함", "음", "다")):
                flush_section()
                current_heading = h_match.group(1).strip()
                continue

            body = BULLET_RE.sub("", ln).strip()
            body = re.sub(r"\s+", " ", body)
            if len(body) < 8:
                continue

            norm = normalize_for_hash(body)
            if len(norm) < 6:
                continue
            para_id = f"p_{sha1_short(norm, 10)}"
            if para_id in seen_para_ids:
                continue
            seen_para_ids.add(para_id)

            kws, emps = extract_keywords(body, annots_join)
            current_paras.append(
                {
                    "para_id": para_id,
                    "text": body,
                    "keywords": kws,
                    "emphasized": emps,
                    "page": page_no,
                }
            )

    flush_section()
    return sections


def _is_numeric_kw(kw: str) -> bool:
    return bool(NUM_UNIT_RE.match(kw) or PURE_NUM_RE.match(kw))


def generate_quizzes_from_note(note: dict) -> list[dict]:
    quizzes: list[dict] = []
    note_id = note["source_note_id"]
    subject = note["subject"]

    # 단원별 풀 + 단원 내 부족 시 과목 내 동일 타입 풀로 보완하지 않고 단원 내 3개 이상일 때만 생성
    for sec in note["sections"]:
        sec_id = sec["section_id"]
        noun_pool: list[str] = []
        num_pool: list[str] = []
        for para in sec["paragraphs"]:
            for kw in para["keywords"]:
                if _is_numeric_kw(kw):
                    if kw not in num_pool:
                        num_pool.append(kw)
                else:
                    if kw not in noun_pool:
                        noun_pool.append(kw)

        for para in sec["paragraphs"]:
            origin = para["text"]
            candidates = para["emphasized"] or para["keywords"]
            if not candidates:
                continue

            target = ""
            stem_body = ""
            for cand in candidates:
                if len(cand) < 2:
                    continue
                is_num = _is_numeric_kw(cand)
                pool = [
                    c
                    for c in (num_pool if is_num else noun_pool)
                    if c != cand and cand not in c and c not in cand
                ]
                if len(pool) < 3:
                    continue
                pat = re.compile(
                    rf"(?<![가-힣A-Za-z0-9]){re.escape(cand)}(?=[은는이가을를의에로와과도만\s,.]|$)"
                )
                replaced, count = pat.subn("[ _____ ]", origin, count=1)
                if count == 1 and replaced != origin:
                    target = cand
                    stem_body = replaced
                    break

            if not target:
                continue

            is_num = _is_numeric_kw(target)
            pool = [
                c
                for c in (num_pool if is_num else noun_pool)
                if c != target and target not in c and c not in target
            ]
            distractors = sorted(
                pool, key=lambda x: sha1_short(f"{para['para_id']}:{x}", 8)
            )[:3]
            choices = sorted(
                [target] + distractors,
                key=lambda x: sha1_short(f"ch:{para['para_id']}:{x}", 8),
            )
            ans_idx = choices.index(target)

            quizzes.append(
                {
                    "quiz_id": f"qz_{para['para_id']}_{sha1_short(target, 6)}",
                    "source_note_id": note_id,
                    "section_id": sec_id,
                    "para_id": para["para_id"],
                    "subject": subject,
                    "kind": "blank_4choice",
                    "stem": f'빈칸에 알맞은 것은? "{stem_body}"',
                    "choices": choices,
                    "answer_index": ans_idx,
                    "origin_text": origin,
                    "page": para["page"],
                }
            )
    return quizzes


def load_existing_json(path: Path, default_schema: str) -> dict:
    if not path.exists():
        return {"schema": default_schema, "items": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), dict):
            return data
    except Exception as exc:
        sys.stderr.write(f"[warn] existing json corrupt, backing up: {exc}\n")
        bak = path.with_suffix(path.suffix + ".bak_corrupt")
        os.replace(str(path), str(bak))
    return {"schema": default_schema, "items": {}}


def ingest_pdf(
    pdf_path: Path,
    out_dir: Path,
    dry_run: bool = False,
    title_override: str | None = None,
    source_id_override: str | None = None,
) -> dict:
    if os.getenv("STUDY_GOODNOTES_V1", "1") == "0":
        return {"status": "rollback_disabled", "pdf": pdf_path.name}
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        return {"status": "skip_missing_or_empty", "pdf": str(pdf_path)}

    display_title = _nfc(title_override or pdf_path.stem)
    lock_path = out_dir / ".study_my_notes.lock"
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            pages = extract_pdf_pages_and_highlights(pdf_path)
            full_sample = " ".join(p["text"] for p in pages[:3])
            blocked, hit_kw = is_forbidden_note(display_title, full_sample)
            if blocked:
                return {
                    "status": "excluded_forbidden",
                    "pdf": display_title,
                    "keyword": hit_kw,
                }

            sections = clean_and_structure_pages(pages)
            note_key = source_id_override or display_title
            note_id = f"gn_{sha1_short(note_key, 10)}"
            pdf_hash = hashlib.sha1(pdf_path.read_bytes()).hexdigest()[:16]
            note = {
                "source_note_id": note_id,
                "title": display_title,
                "subject": detect_subject(display_title, full_sample),
                "pdf_sha1": pdf_hash,
                "updated_at": datetime.now(KST).isoformat(timespec="seconds"),
                "sections": sections,
            }
            quizzes = generate_quizzes_from_note(note)

            notes_file = out_dir / "study_my_notes.json"
            quiz_file = out_dir / "study_my_quiz.json"
            if not dry_run:
                notes_db = load_existing_json(notes_file, "my_notes_v1")
                quiz_db = load_existing_json(quiz_file, "my_quiz_v1")
                notes_db["isolated_from_jinri"] = True
                notes_db["ticket"] = "261223-STUDY-008"
                notes_db["updated_at"] = note["updated_at"]
                notes_db["items"][note_id] = note

                active_ids = set()
                for q in quizzes:
                    qid = q["quiz_id"]
                    active_ids.add(qid)
                    prev = quiz_db["items"].get(qid, {})
                    q["active"] = True
                    q["stats"] = prev.get("stats", {"solved": 0, "wrong": 0})
                    quiz_db["items"][qid] = q
                for qid, qitem in quiz_db["items"].items():
                    if qitem.get("source_note_id") == note_id and qid not in active_ids:
                        qitem["active"] = False

                quiz_db["isolated_from_jinri"] = True
                quiz_db["ticket"] = "261223-STUDY-008"
                quiz_db["updated_at"] = note["updated_at"]
                atomic_write_json(notes_file, notes_db)
                atomic_write_json(quiz_file, quiz_db)

            return {
                "status": "ok",
                "pdf": display_title,
                "note_id": note_id,
                "subject": note["subject"],
                "sections": len(sections),
                "paragraphs": sum(len(s["paragraphs"]) for s in sections),
                "quizzes": len(quizzes),
                "dry_run": dry_run,
            }
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True, help="GoodNotes PDF path")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    ap.add_argument("--title", default=None, help="Optional display title override")
    ap.add_argument("--source-id", default=None, help="Optional stable source key")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        res = ingest_pdf(
            Path(args.pdf),
            Path(args.out_dir),
            dry_run=args.dry_run,
            title_override=args.title,
            source_id_override=args.source_id,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("status") in ("ok", "excluded_forbidden", "rollback_disabled") else 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
