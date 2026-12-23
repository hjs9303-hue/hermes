# 2026-09-02 analysis.technical 모듈 복구

## 증상
- `from analysis.technical.telegram_chart_handler import run_asset_analysis` 실행 시 `IndentationError: expected an indented block after 'for' statement on line 260`

## 근본 원인
- `analysis/technical/telegram_chart_handler.py`의 `_extract_past_judgments` 함수 내부에 모듈 독스트릭이 잘못 삽입됨
- 결과: 함수 본체가 절단되고 Python 구문 오류 발생

## 교정
1. 잘못 삽입된 모듈 독스트링 블록 제거
2. `_extract_past_judgments` 함수 본체 복원
3. `python3 -c "import ast; ast.parse(open(...).read())"`로 구문 검증

## 교훈
- `analysis/technical/` 디렉토리는 `__init__.py`가 없어도 모듈로 동작한다.
- 모듈 독스트릭이 함수 내부에 끼어들면 구문 오류보다 심각한 구조 파괴가 발생한다.
- grep로 전체 파일을 스캔할 때 출력이 3.4MB로 넘어가면 원인定位이 어렵다. **증상이 발생한 모듈만 먼저 격리 검증**하는 게 효율적이다.
