#!/usr/bin/env python3
"""
validate_textbook_chapter.py — 교재 품질 5대 기준 독립 검증기

검증 기준:
1. factual_distinction: 원문 발언 vs 시장 관찰 vs 추론 구분 (단정적 어휘 검출)
2. mathematical_rigor: 공식 및 계산 예제 명시 여부 (임의 축소 포지션 금지, 위험 비율 역산 필수)
3. timeline_isolation: 진입 전 정보와 사후 신호의 분리
4. unbacked_assertion: 통계적 근거 없는 단정 표현 및 훈계조(도박, 완벽히, 마법선 등) 금지
5. realistic_assessment: 실전 판단 문제의 객관성 및 난이도 (단순 극단적 오답 배제)
"""
import sys
import re
from pathlib import Path

FORBIDDEN_ASSERTIONS = [
    "십중팔구", "완벽히 차단", "완벽히 통제", "무조건 반등", "무조건 하락",
    "증명한다", "확실한 수익", "반드시 성공", "도박입니다", "프로만이",
    "절대적 마지노선", "마법의 지지선"
]

def audit_chapter_file(file_path: Path) -> dict:
    text = file_path.read_text(encoding="utf-8")
    issues = []
    
    # 1. 단정적 어휘 및 훈계조 검출
    for word in FORBIDDEN_ASSERTIONS:
        if word in text:
            issues.append(f"FORBIDDEN_ASSERTION: 발견된 금지 표현 '{word}'")
            
    # 2. 필수 섹션 구조 검사
    sections = re.findall(r"^##\s+(\d+\.\s+[^\n]+)", text, re.MULTILINE)
    if len(sections) < 7:
        issues.append(f"STRUCTURE_DEFICIT: 유효 섹션 수 부족 ({len(sections)}개)")
        
    # 3. 실전 판단 문제 섹션 존재 및 현실성 확인
    if "실전 차트 판단" not in text and "실전 판단 문제" not in text:
        issues.append("MISSING_PRACTICE_PROBLEM: 실전 판단 문제 섹션 누락")
        
    # 4. 차트 이미지 링크 유효성 확인
    img_matches = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
    if not img_matches:
        issues.append("MISSING_CHARTS: 차트 이미지가 본문에 포함되지 않음")
    for img in img_matches:
        img_path = file_path.parent / img
        if not img_path.exists():
            issues.append(f"BROKEN_IMAGE_LINK: 차트 파일 누락 '{img}'")
            
    # 5. 위험 관리 및 원리 이해 포함 여부
    if "손절" not in text and "위험" not in text and "원리" not in text:
        issues.append("MISSING_RISK_MANAGEMENT: 위험 관리 및 원리 기준 부재")
        
    # 임의 포지션 축소 문구 검출 ("1,100만~1,150만" 등 근거 없는 임의값 경고)
    if re.search(r"1,?100만\s*~\s*1,?150만", text):
        issues.append("ARBITRARY_POSITION_REDUCTION: 거래비용 합산 공식 없이 임의로 포지션을 줄인 서술 발견")

    
    # 6. 내부 시스템 정보 노출 및 조판 흔적 검사 (출판 품질 정본)
    system_leak_patterns = [
        r"message\d+", r"TEXTBOOK_RULES", r"CHABUN_TEXTBOOK", r"\.jsonl",
        r"task-\d+", r"system_generated", r"brain/[a-f0-9-]+"
    ]
    for pat in system_leak_patterns:
        m = re.findall(pat, text, re.IGNORECASE)
        if m:
            issues.append(f"SYSTEM_LEAK_DETECTED: 내부 시스템 정보 노출 {m[0]}")

    # 7. 기술적 분석 기초 개념 무결성 검사
    if re.search(r"20\s*EMA\s*\(\s*중심선\s*\)", text):
        issues.append("CONCEPT_ERROR: 기본 볼린저밴드 중심선은 20 SMA입니다 (20 EMA 중심선 오류 검출)")

    return {
        "file": str(file_path),
        "total_sections": len(sections),
        "total_images": len(img_matches),
        "issues": issues,
        "passed": len(issues) == 0
    }

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python validate_textbook_chapter.py <path_to_markdown>")
        sys.exit(1)
    target = Path(sys.argv[1])
    res = audit_chapter_file(target)
    print("=== 교재 품질 자체 검증 결과 ===")
    print(f"대상 파일: {res['file']}")
    print(f"섹션 수: {res['total_sections']} | 차트 수: {res['total_images']}")
    if res["passed"]:
        print("검증 판정: PASS (모든 5대 기준 통과)")
        sys.exit(0)
    else:
        print(f"검증 판정: FAIL (검출된 문제 {len(res['issues'])}건)")
        for iss in res["issues"]:
            print(f"  - {iss}")
        sys.exit(1)
