---
name: telegram-409-conflict-resolver
description: 텔레그램 getUpdates 409 충돌 자동 해결. polling 충돌, webhook 중복, getUpdates 미종료를
  탐지하고 자동으로 정상 경로로 복구한다.
index_description: Use when resolving Telegram getUpdates 409 conflicts caused by
  duplicate polling or webhook overlap.
trigger:
- telegram 409
- getUpdates conflict
- 텔레그램 충돌
- telegram polling
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- local-llm-script-integration
- db-canonical-role-separation
- gateway-restart-with-verification
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- telegram-operational-verification
---
skill_view(name='5435-knowledge-quality-monitoring')

# 텔레그램 409 충돌 자동 해결 스킬

## 사용 시점
텔레그램 봇이 409 Conflict 오류를 반환하거나, "getUpdates" 충돌, webhook과 polling 동시 실행 오류가 발생했을 때 사용한다.

## 충돌 유형

### 1. getUpdates 미종료
- 이전 getUpdates 호출이 정상 종료되지 않고 세션이 남아 있음
- 해결: getUpdates 명시적 종료 또는 세션 정리

### 2. webhook과 polling 동시 실행
- webhook이 설정된 상태에서 getUpdates 호출
- 해결: webhook 삭제 또는 polling 모드로 전환

### 3. 다중 인스턴스 polling
- 여러 프로세스가 동일 봇 토큰으로 getUpdates 호출
- 해결: 중복 프로세스 종료, 단일 인스턴스 강제

### 4. 봇 내부 polling 루프 이중화 (bot.py)
- `bot.polling(non_stop=True)`가 내부 재시도를 관리하는데, 외부 `while True`가 추가로 `getUpdates` 호출을 발생시켜 409 발생
- 증상: 동일 봇 토큰으로 프로세스가 1개뿐인데도 409 반복, 로그에 "terminated by other getUpdates request"
- 해결: `bot.polling(non_stop=True, ...)`을 `bot.infinity_polling(timeout=..., long_polling_timeout=...)`로 교체. `infinity_polling`은 단일 루프에서 내부 재연결을 관리하여 외부 while 루프와 충돌하지 않는다.

## 해결 순서
1. 현재 webhook 상태 확인: `getWebhookInfo`
2. 현재 getUpdates 상태 확인: `getUpdates` offset 기반 조회
3. 충돌 원인 확인 후 해결 조치 적용
4. 정상 수신 확인: 테스트 메시지 전송

## 보고 형식
- 원인: 충돌 유형과 근거
- 조치: 적용한 해결 방법
- 결과: 정상 수신 여부

## 주의사항
- webhook 삭제는 외부 설정 변경이므로 사용자 확인 후 진행한다.
- 다중 인스턴스 종료는 서비스 재시작을 동반할 수 있다.
