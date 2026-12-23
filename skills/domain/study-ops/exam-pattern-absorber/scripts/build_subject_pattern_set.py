from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_pattern_assets import make_problem_template, make_concept_graph, make_repeat_cycle


def build_mechanical_engineering_pattern_set() -> dict[str, Path]:
    subject = '기계일반'
    out_dir = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output')
    out_dir.mkdir(parents=True, exist_ok=True)

    types = [
        {
            'title': '계산형 (응용)',
            'headers': ['번호', '문제 키워드', '주어진 조건', '공식 선택', '단위 환산', '계산 과정', '정답', '오답 이유'],
        },
        {
            'title': '개념형 (선택)',
            'headers': ['번호', '보기 A', '보기 B', '보기 C', '보기 D', '정답 마킹', '근거 키워드', '오답 보기 이유'],
        },
        {
            'title': '도형·도면 해석',
            'headers': ['번호', '도면 키워드', '치수/기호', '해석 포인트', '정답 마킹', '참고 규격/기호', '오답 포인트', '메모'],
        },
        {
            'title': '공식 응용 (단위·조건)',
            'headers': ['번호', '공식', '단위', '조건', '대체 변수', '계산', '결과 단위', '검증 포인트'],
        },
    ]

    center = '변형 에너지'
    connections = [
        {'term': '용수철', 'formula': 'U = 1/2 k x²', 'color': '#4CAF50'},
        {'term': '보', 'formula': 'U = M²/(2EI)', 'color': '#FF9800'},
        {'term': '압축', 'formula': 'U = σ²/(2E)×V', 'color': '#9C27B0'},
        {'term': '열', 'formula': 'ΔU = m·c·ΔT', 'color': '#F44336'},
        {'term': '일', 'formula': 'W = ∫F dx', 'color': '#009688'},
    ]

    rows = [
        ['Day', '학습 내용', '시간(분)', '시험유형', '정답률목표', '복습포인트', '다음주기'],
        ['1', '새 유형 3개\n계산형 5문제', '90', '계산/개념', '70%', '오답 3문제 재작', 'Day3'],
        ['2', 'Day1 복습\n도형형 3문제', '60', '도면', '80%', '틀린 패턴 메모', 'Day4'],
        ['3', 'Day1 복습\n개념형 5문제', '60', '개념', '80%', '보기 패턴 암기', 'Day5'],
        ['4', 'Day1~3\n통합 복습', '45', '혼합', '85%', '오답 항목 집중', 'Day6'],
        ['5', 'Day2 복습\n공식 응용 3문제', '60', '공식응용', '85%', '단위·조건 실수 체크', 'Day7'],
        ['6', '과목 전반\n복습', '45', '혼합', '90%', '빠른 풀이 루틴 확인', 'Day7'],
        ['7', '주간 테스트\n10문제', '50', '혼합', '90%', '약점 Day1으로 기록', '주간 1'],
    ]

    results = {
        'problem_template': make_problem_template(subject, types, f'{subject}_유형별문제풀이템플릿.pdf'),
        'concept_graph': make_concept_graph(subject, center, connections, f'{subject}_용어공식연결그래프.pdf'),
        'repeat_cycle': make_repeat_cycle(subject, rows, f'{subject}_반복학습사이클표.pdf'),
    }
    return results


def main() -> None:
    results = build_mechanical_engineering_pattern_set()
    for key, path in results.items():
        print(key, path, path.exists(), path.stat().st_size)


if __name__ == '__main__':
    main()
