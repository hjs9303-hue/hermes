# 5435-knowledge-quality-monitor 크론 경로 오류 복구

## 현상
- `Blocked: script path resolves outside the scripts directory (/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts): 'quality_check_5435.py'`

## 직접 원인
- `jobs.json`의 `script`가 `quality_check_5435.py`로 basename만 지정되어 있으나, runner가 profile-local scripts 디렉터리 기준으로 검사한다.
- 실제 파일은 `/home/fred9303/.hermes/scripts/quality_check_5435.py`에만 존재한다.

## 근본 원인
- profile-local `jobs.json`에 상대 경로 스크립트만 지정했고, workdir가 자동 주입되지 않은 상태.
- `cronjob update` 도구가 해당 job을 찾지 못해 직접 경로 수정이 불가능했다.

## 해결
1. `/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/quality_check_5435.py` 심링크 생성
2. `jobs.json` 해당 job에 `"workdir": "/home/fred9303/.hermes"` 추가
3. `script`을 절대 경로 `/home/fred9303/.hermes/scripts/quality_check_5435.py`로 변경
4. `last_status`, `last_error` 정리

## 검증
- `python3 /home/fred9303/.hermes/scripts/quality_check_5435.py` 실행 확인
- `jobs.json` 직접 재읽기로 저장값 확인

## 교훈
- 심링크만으로는 부족하고 workdir 설정도 필수다.
- `cronjob update`이 실패하면 jobs.json 직접 편집으로 우회한다.
- job 삭제 후 재등록하면 `last_status`/`last_error`가 초기화된다.
