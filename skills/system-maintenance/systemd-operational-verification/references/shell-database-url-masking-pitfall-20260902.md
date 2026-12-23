# 셸 스크립트 DATABASE_URL 마스킹 오탐 패턴 (2026-09-02)

## 증상
service/timer 자동화 검증 중 `run_*.sh` 스크립트에서 `DATABASE_URL` 구성 코드를 봤을 때,
- 비밀번호 인코딩 라인이 있고
- 이후 `DATABASE_URL="postgresql://${DB_USER}:***@..."`로 마스킹되어 있어도
- 실제 export된 값이 ***인지 인코딩값인지 단정할 수 없다.

## 확인 포인트
```bash
# 1. service unit 실제 환경
systemctl --user show <unit> -p Environment

# 2. 프로세스 환경
cat /proc/<MainPID>/environ | tr '\0' '\n' | grep DATABASE_URL

# 3. 스크립트 직접 실행 결과
bash -x /path/run_*.sh 2>&1 | grep DATABASE_URL
```

## 오해 금지
- 스크립트 내용만 보고 "DATABASE_URL 버그 수정됨" 또는 "환경 주입 정상"이라고 단정하지 않는다.
- 인코딩 변수가 존재한다고 해서 실제 export 값도 인코딩된 값인 것은 아니다.

## 최소 수정 원칙
- 환경변수 주입에 의존하지 않고, 코드가 정본 파일을 직접 읽는 구조가 더 안정적이다.
- service/timer 자동화 검증은 **파일 읽기**가 아니라 **실행 경로 확인**으로 끝내야 한다.
