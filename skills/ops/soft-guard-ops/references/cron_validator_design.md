# Cron Schema Validator 설계 노트

## 문제
- 등록된 크론 잡이 실제 실행 가능한지 사전에 확인할 방법이 없었다.
- no_agent=True python 스크립트가 venv 없이 시스템 python으로 실행되어 ModuleNotFoundError 발생.
- `script` 필드에 인자를 넣으면 runner가 경로로 resolving해서 실패.
- `every 30m` 같은 상대적 스케줄이 검증하기 어렵고 이식성이 낮음.

## 해결
- 크론 잡을 등록 전/정기적으로 검증하는 스크립트를 만들었다.
- 실제 공유 jobs.json(`/home/fred9303/.hermes/profiles/shared/cron/jobs.json`)에서 매번 정규화해서 검증한다.
- 정적 파일 의존 제거.

## 검증 결과
- 44개 잡 대상 Gate 18, Warning 22 확인.
- 패턴: no_agent python + venv 미지정, 경로 오타, 인자 포함, 상대 스케줄.
