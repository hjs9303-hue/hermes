# Canonical Path Policy

## 규칙
모든 실행 파일은 반드시 `module_registry.yaml`에 `표준_path`로 등록한다.

## 검증 절차
1. `patch` 또는 `write_file` 전: `readlink -f <path>`로 실제 위치 확인
2. 실제 경로가 `module_registry.yaml`의 `표준_path`와 다르면 BLOCK
3. 사용 중지 디렉터리(`사용 중지_*`)의 파일을 수정하는 것은 금지

## 예시
```
scripts/change_gate.py
↓ readlink -f
→ /home/fred9303/.hermes/scripts/change_gate.py

module_registry.yaml:
  change_gate:
    표준_path: scripts/change_gate.py
```

일치 → 허용  
불일치 → BLOCK + 표준 경로로 복구

## 위반 시 조치
- FILE_NOT_EXIST / WRONG_CANONICAL_PATH / SYMLINK_DRIFT 분류
- PENDING artifact 생성
- 실제 표준 경로로 patch 이동
