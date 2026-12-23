# Patch Failure Classification

## 분류 체계

P001: FILE_NOT_EXIST  
- patch 대상 파일이 실제 경로에 없음  
- 증거: `test -f <path>` 실패, `find` 결과 없음

P002: WRONG_CANONICAL_PATH  
- 파일은 존재하지만 표준 경로가 아님  
- 증거: `readlink -f <path>` != `module_registry.yaml` 표준_path

P003: SYMLINK_DRIFT  
- 심링크 target이 깨졌거나 원래 위치와 다름  
- 증거: `readlink <symlink>` 결과가 기대와 다름

P004: STALE_DEPRECATED_COPY  
- 사용 중지 디렉터리의 사본을 수정하려고 시도  
- 증거: 경로에 `사용 중지_` 포함, 실제 표준 위치와 불일치

P005: TEST_RUNTIME_MISMATCH  
- 테스트 환경 경로와 운영 경로가 달라서 오탐  
- 증거: 테스트는 통과했지만 운영 경로의 파일이 변경되지 않음

## 사용
prevention_check.py 결과와 함께 evidence에 저장.
30일간 통계 내어 최다 실패 원인 TOP5 분석.
