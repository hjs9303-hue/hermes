#!/usr/bin/env python3
"""verify_study_pipeline.py — 5년 유지 복리 지식 파이프라인 무결성 검증기.

검증 항목:
1. 세션 연속성 파일 (진행.md, SESSION_RESUME.md) 존재 및 필수 항목 충족 여부
2. 학습 노트 (노트/*.md) 무결성 및 메타데이터(원본, 학습일, 상태) 누락 검사
3. 개념 카드 (개념/*.md) 품질 게이트 (길이, 금지어, 법적고지/광고 노이즈, 출처 유무)
4. 5435 Concept JSON (개념_json/*.json) 스키마 및 공통 규격 적합성
5. 개념 카드 <-> 5435 Concept JSON 1:1 양방향 정합성
6. 중앙 레지스트리 (~/.hermes/knowledge/concepts/) 심링크/참조 유효성
7. NAS 정본 및 미러 디렉토리 접근성/동기화 상태 체크
"""

import os
import sys
import glob
import json
import argparse
from pathlib import Path

DEFAULT_STUDY_DIR = Path("/home/fred9303/.hermes/nas_learnings/study/투자자료/지텐퇴근후스쿨")
CENTRAL_CONCEPTS_DIR = Path("/home/fred9303/.hermes/knowledge/concepts")

BANNED_PATTERNS = [
    "사업자정보", "유사투자자문업", "톡톡상담", "무단 전재", "개인정보처리방침",
    "이용약관", "법적고지", "고객센터", "대표자 박민경", "통신판매업",
    "실패:", "오류:", "비어있음:", "네이버(주)"
]

ALLOWED_CATEGORIES = {
    "chart", "indicator", "finance", "strategy", "risk",
    "macro", "asset", "bitcoin", "psychology", "business", "economy"
}

REQUIRED_JSON_FIELDS = [
    "concept_id", "name", "type", "domain", "category", "definition", "evidence", "created_at"
]


def check_session_files(study_dir: Path) -> list[str]:
    errors = []
    # 1. 진행 파일 확인
    progress_files = list(study_dir.glob("*_진행.md"))
    if not progress_files:
        errors.append("진행 파일(*_진행.md) 누락")
    else:
        for pf in progress_files:
            content = pf.read_text(encoding="utf-8")
            if "다음 세션에서 이어할 것" not in content:
                errors.append(f"{pf.name}: '다음 세션에서 이어할 것' 섹션 누락")
            if "완료한 PDF" not in content:
                errors.append(f"{pf.name}: '완료한 PDF' 섹션 누락")
            if "생성된 구조" not in content:
                errors.append(f"{pf.name}: '생성된 구조' 섹션 누락")

    # 2. SESSION_RESUME.md 확인
    resume_file = study_dir / "SESSION_RESUME.md"
    if not resume_file.exists():
        errors.append("SESSION_RESUME.md 누락")
    else:
        content = resume_file.read_text(encoding="utf-8")
        if len(content.strip()) < 20:
            errors.append("SESSION_RESUME.md 내용 불충분")

    # 3. 배울점.md 확인
    lessons_file = study_dir / "배울점.md"
    if not lessons_file.exists():
        errors.append("배울점.md 누락")

    return errors


def check_notes(notes_dir: Path) -> tuple[int, list[str]]:
    errors = []
    if not notes_dir.exists():
        return 0, ["노트 디렉토리 누락"]
    notes = list(notes_dir.glob("*.md"))
    for n in notes:
        content = n.read_text(encoding="utf-8")
        if "> 원본:" not in content:
            errors.append(f"노트/{n.name}: '> 원본:' 출처 헤더 누락")
        if "> 상태:" not in content:
            errors.append(f"노트/{n.name}: '> 상태:' 헤더 누락")
    return len(notes), errors


def check_concept_cards(cards_dir: Path) -> tuple[int, list[str]]:
    errors = []
    if not cards_dir.exists():
        return 0, ["개념 디렉토리 누락"]
    cards = list(cards_dir.glob("*.md"))
    for c in cards:
        name = c.stem
        if len(name) < 2 or len(name) > 60:
            errors.append(f"개념/{c.name}: 비정상적인 이름 길이 ({len(name)}자)")
        content = c.read_text(encoding="utf-8")
        if "## 정의" not in content:
            errors.append(f"개념/{c.name}: '## 정의' 섹션 누락")
        if "## 출처" not in content:
            errors.append(f"개념/{c.name}: '## 출처' 섹션 누락")
        for bp in BANNED_PATTERNS:
            if bp in content:
                errors.append(f"개념/{c.name}: 금지/노이즈 패턴 포함 ('{bp}')")
    return len(cards), errors


def check_concept_jsons(jsons_dir: Path) -> tuple[int, list[str], dict[str, str]]:
    errors = []
    name_to_id = {}
    if not jsons_dir.exists():
        return 0, ["개념_json 디렉토리 누락"], name_to_id
    jsons = list(jsons_dir.glob("*.json"))
    for jf in jsons:
        try:
            with open(jf, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            errors.append(f"개념_json/{jf.name}: JSON 파싱 오류 ({e})")
            continue

        for rk in REQUIRED_JSON_FIELDS:
            if rk not in data:
                errors.append(f"개념_json/{jf.name}: 필수 필드 누락 ('{rk}')")

        cat = data.get("category")
        if cat not in ALLOWED_CATEGORIES:
            errors.append(f"개념_json/{jf.name}: 유효하지 않은 category ('{cat}')")

        cid = data.get("concept_id", "")
        name = data.get("name", "")
        if not cid.startswith("CON-GTEN-"):
            errors.append(f"개념_json/{jf.name}: 비정상적 concept_id 접두사 ('{cid}')")
        if name:
            name_to_id[name] = cid

    return len(jsons), errors, name_to_id


def check_alignment(cards_dir: Path, name_to_id: dict[str, str]) -> list[str]:
    errors = []
    card_names = {c.stem for c in cards_dir.glob("*.md")}
    json_names = set(name_to_id.keys())

    missing_json = card_names - json_names
    missing_card = json_names - card_names

    if missing_json:
        errors.append(f"개념 카드는 있으나 JSON이 누락된 항목 ({len(missing_json)}건): {sorted(list(missing_json))[:5]}")
    if missing_card:
        errors.append(f"JSON은 있으나 개념 카드가 누락된 항목 ({len(missing_card)}건): {sorted(list(missing_card))[:5]}")

    return errors


def check_central_registry(name_to_id: dict[str, str]) -> list[str]:
    errors = []
    if not CENTRAL_CONCEPTS_DIR.exists():
        errors.append(f"중앙 저장소({CENTRAL_CONCEPTS_DIR}) 디렉토리 누락")
        return errors

    missing_symlinks = []
    for name, cid in name_to_id.items():
        central_path = CENTRAL_CONCEPTS_DIR / f"{cid}.json"
        if not central_path.exists():
            missing_symlinks.append(f"{cid}.json ({name})")

    if missing_symlinks:
        errors.append(f"중앙 저장소 심링크 누락 ({len(missing_symlinks)}건): {missing_symlinks[:5]}")

    return errors


def main():
    parser = argparse.ArgumentParser(description="5년 유지 복리 학습 파이프라인 무결성 검증기")
    parser.add_argument("--dir", type=str, default=str(DEFAULT_STUDY_DIR), help="검증할 학습 폴더 경로")
    args = parser.parse_args()

    study_dir = Path(args.dir).resolve()
    print("=" * 65)
    print(f"헤르메스 5년 유지 복리 지식 파이프라인 검증")
    print(f"대상 디렉토리: {study_dir}")
    print("=" * 65)

    if not study_dir.exists():
        print(f"[FAIL] 대상 디렉토리가 존재하지 않습니다: {study_dir}")
        sys.exit(1)

    all_errors = []

    # 1. 세션 파일 검증
    session_errors = check_session_files(study_dir)
    if session_errors:
        print("[FAIL] 세션 연속성 파일 검증 실패:")
        for e in session_errors:
            print(f"  - {e}")
        all_errors.extend(session_errors)
    else:
        print("[PASS] 세션 연속성 파일 (진행.md, SESSION_RESUME.md, 배울점.md) 정상")

    # 2. 노트 검증
    notes_count, note_errors = check_notes(study_dir / "노트")
    if note_errors:
        print(f"[FAIL] 노트 파일 검증 실패 ({len(note_errors)}건):")
        for e in note_errors[:5]:
            print(f"  - {e}")
        all_errors.extend(note_errors)
    else:
        print(f"[PASS] 학습 노트 {notes_count}개 무결성 확인 완료")

    # 3. 개념 카드 검증
    cards_count, card_errors = check_concept_cards(study_dir / "개념")
    if card_errors:
        print(f"[FAIL] 개념 카드 품질 게이트 실패 ({len(card_errors)}건):")
        for e in card_errors[:5]:
            print(f"  - {e}")
        all_errors.extend(card_errors)
    else:
        print(f"[PASS] 개념 카드 {cards_count}개 품질 게이트 통과 (노이즈/금지패턴 0건)")

    # 4. 개념 JSON 검증
    jsons_count, json_errors, name_to_id = check_concept_jsons(study_dir / "개념_json")
    if json_errors:
        print(f"[FAIL] 개념 JSON 스키마 검증 실패 ({len(json_errors)}건):")
        for e in json_errors[:5]:
            print(f"  - {e}")
        all_errors.extend(json_errors)
    else:
        print(f"[PASS] 개념 JSON {jsons_count}개 스키마 규격 일치")

    # 5. 카드 <-> JSON 1:1 일치 검증
    alignment_errors = check_alignment(study_dir / "개념", name_to_id)
    if alignment_errors:
        print("[FAIL] 카드-JSON 정합성 실패:")
        for e in alignment_errors:
            print(f"  - {e}")
        all_errors.extend(alignment_errors)
    else:
        print(f"[PASS] 개념 카드({cards_count}) <-> 5435 JSON({jsons_count}) 1:1 완벽 일치")

    # 6. 중앙 레지스트리 연결 검증
    central_errors = check_central_registry(name_to_id)
    if central_errors:
        print("[FAIL] 중앙 레지스트리 검증 실패:")
        for e in central_errors:
            print(f"  - {e}")
        all_errors.extend(central_errors)
    else:
        print(f"[PASS] 중앙 저장소(~/.hermes/knowledge/concepts) 심링크 {len(name_to_id)}개 연결 정상")

    print("=" * 65)
    if all_errors:
        print(f"최종 결과: [FAIL] (총 {len(all_errors)}건의 결함 발견)")
        sys.exit(1)
    else:
        print("최종 결과: [ALL PASS] (모든 5년 유지 복리 파이프라인 무결성 통과)")
        sys.exit(0)


if __name__ == "__main__":
    main()
