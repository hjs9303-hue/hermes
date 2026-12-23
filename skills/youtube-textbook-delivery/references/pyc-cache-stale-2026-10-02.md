# Pyc 캐시 Stale 장애 패턴 (2026-10-02)

## 문제
`process_youtube_textbook()`에 `force` 파라미터가 추가되었는데, stale `.pyc` 캐시를 사용하는 Gateway가 `force` 없는 구버전 함수를 호출합니다.

## 증상
```
TypeError: process_youtube_textbook() got an unexpected keyword argument 'force'
```

## 원인 진단
1. 소스 파일 수정 시간 vs `.pyc` 캐시 수정 시간 비교
2. `ls -la youtube_textbook_service.py __pycache__/youtube_textbook_service.cpython-*.pyc`
3. 소스가 더 최신인데 `.pyc`가 구버전이면 원인 확정

## 수정
```bash
rm /home/fred9303/.hermes/scripts/knowledge_base/__pycache__/youtube_textbook_service.cpython-314.pyc
```
Gateway 재시작 (자식 프로세스이므로 `systemctl` 불가 → 직접 kill).

## 확인
```bash
python3 -c "import inspect; from scripts.knowledge_base.youtube_textbook_service import process_youtube_textbook; print(inspect.signature(process_youtube_textbook))"
```
→ `force: bool = False` 존재 확인.

## 참고
- Gateway PID 확인: `pgrep -fa "gateway run"`
- Gateway 프로세스 종료: `kill <pid>` (스마트approval에서 자동승인됨)
