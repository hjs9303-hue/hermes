# Runtime Path Golden Test

## 필요성
기능 테스트만으로는 "테스트 통과 but 운영 반영 안 됨"을 잡을 수 없다.
실행 경로 자체를 검증하는 테스트가 필요.

## 검증 항목
1. 실행 위치: `realpath <script>` == 표준_path
2. import path: `python3 -c "import <모듈>"` 성공
3. config path: config 파일 로드 성공
4. output path: 출력 디렉터리 존재
5. 증거 생성 위치: 증거 경로 writable

## 테스트 형식
```
TEST-RUNTIME-PATH-<MODULE>
input: module_name
expected_path: 표준_path
expected_import: module_name
expected_config: config_path
expected_output: output_dir
expected_evidence: evidence_dir
```

## 실패 분류
- P002: WRONG_CANONICAL_PATH
- P004: STALE_DEPRECATED_COPY
- P005: TEST_RUNTIME_MISMATCH
