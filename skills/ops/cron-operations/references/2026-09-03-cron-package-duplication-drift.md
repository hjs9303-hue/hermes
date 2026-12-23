# 2026-09-03 cron 패키지 이중화 드리프트

## 증상
- `cronjob create`로 생성한 잡에 `workdir` 자동 주입이 안 됨
- `create_job()` 코드에는 자동 주입 로직이 있지만 실제 저장은 `workdir=null`

## 원인
- site-packages `/home/fred9303/.local/lib/python3.14/site-packages/cron/`와 hermes-agent `/home/fred9303/.hermes/hermes-agent/cron/`에 **같은 패키지가 이중화**
- Python import가 site-packages를 우선 로드하면서 hermes-agent 내부 변경이 반영되지 않음

## 교정
1. site-packages `cron`을 hermes-agent 심링크로 교체
2. gateway 재시작으로 런타임 반영

## 검증
- `cronjob create` 테스트 잡 생성 → jobs.json `workdir=/home/fred9303/.hermes` 확인
- `python3 -c "import cron; print(cron.__file__)"` → hermes-agent 경로 확인

## 교훈
- 코드 변경 후 파일 시스템만 수정해도 실행 중인 gateway는 구버전을 캐시함
- `sys.path.insert(0, ...)`가 있어도 이미 로드된 모듈은 우선됨
- package 이중화는 `pip install`로 재발 가능성 있음
