# change_gate.py 경로 복구 실제 사례 — 2026-08-06

## 문제
`scripts/change_gate.py`에 LESSON 리스크 boost 로직을 패치했지만, 파일이 실제로 존재하지 않았다.

## 실측 과정
```bash
ls scripts/change_gate.py
# ls: cannot access 'scripts/change_gate.py': No such file or directory

find . -name "change_gate.py" -type f 2>/dev/null
# ./런타임/snapshots/skills/.../change_gate.py (스냅샷만 존재)
# ./scripts/사용 중지_lock_20260806/change_gate.py (실제 파일)
```

## 원인
표준 경로인 `scripts/change_gate.py`가 어느 시점에 삭제/이동되었고,
실제 운영 경로는 `scripts/사용 중지_lock_20260806/change_gate.py`였다.

## 해결
```bash
cp scripts/사용 중지_lock_20260806/change_gate.py scripts/change_gate.py
```

## 교훈
1. 표준 경로에 패치해도 실제 운영 경로가 다르면 무의미
2. wrapper (`tools/change_control/change_gate.sh`)가 호출하는 경로 확인 필수
3. `search_files` 결과만 믿지 말고 `find` + `ls`로 실제 파일 위치 확인
