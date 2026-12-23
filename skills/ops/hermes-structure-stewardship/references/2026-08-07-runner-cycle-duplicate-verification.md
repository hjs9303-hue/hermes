# runner_cycle.py Duplicate Verification Guard

## 증상
세션 종료 시 ad-hoc verification 출력이 두 번 등장.

## 원인
`runner_cycle.py` 종료 블록에서 다음 두 실행이 연달아 호출됨:
- `session_end_auto_verify.sh` / `.py`
- `session_pipeline_runner.py`

`session_pipeline_runner.py`는 promote/approve 스크립트를 실행하면서 유사한 검증 출력을 내보냄.

## 수정
`runner_cycle.py`에서 `session_pipeline_runner.py` 호출을 제거하고,
필요하면 explicit 호출로 전환.

## 검증
```bash
python3 /tmp/hermes-verify-runner-cycle-no-pipeline.py
```

검증 항목:
- `py_compile` 통과
- `session_pipeline_runner.py` 참조 없음
- dry-run 출력에 `PROMOTE:` / `APPROVE:` 없음
