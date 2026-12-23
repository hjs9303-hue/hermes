---
name: symlink-drift-detector
description: 심링크 타겟 변경, 깨진 심링크, 정본-심링크 불일치를 탐지하고 정본 우선으로 복구하는 스킬. inode/device 비교로
  중복 판단한다.
index_description: Use when detecting symlink drift, broken links, or canonical-vs-symlink
  mismatches in Hermes runtime.
trigger:
- symlink drift
- 깨진 심링크
- 심링크 정리
- symlink check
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

# 심링크 드리프트 탐지 스킬

## 사용 시점
심링크가 깨졌거나, 타겟이 변경되었거나, 정본과 심링크가 불일치할 때 사용한다.

## 점검 항목

### 1. 깨진 심링크
- `find -L`로 깨진 심링크 탐지
- 타겟이 존재하지 않는 심링크 목록

### 2. 타겟 변경 감지
- inode/device 번호 비교로 타겟 변경 여부 확인
- 심링크 생성 시점과 타겟 수정 시점 비교

### 3. 정본-심링크 불일치
- 정본 경로와 심링크 경로의 내용 비교
- 같은 inode를 공유하는지 확인

### 4. 로컬 파일 (심링크 대신 존재)
- 동일 위치에 심링크가 아닌 실제 파일이 존재하면 드리프트로 분류
- 내용을 정본과 비교하여 차이 여부 판단
- SOUL.md, config.yaml은 내용 차이가 의미 있을 수 있으므로 반드시 비교

### 5. 크론/자동 점검 설정 확인
- 일일 감사 스크립트가 크론에 등록되어 있는지 확인
- cron 진입이 없으면 자동 점검이 끊어진 것임

## 점검 방법
1. `find -L <dir> -type l`로 깨진 심링크 탐지
2. `stat`으로 inode/device 비교
3. `diff`로 내용 비교
4. 로컬 파일 발견 시: 정본과 내용 비교 후 교정 여부 판단
5. `crontab -l`로 일일 감사 크론 존재 확인

## 보고 형식
- 정상: 모든 심링크가 정본과 일치
- 이상: 깨진 심링크, 타겟 변경, 불일치 위치, 로컬 파일, 크론 누락

## 주의사항
- 심링크를 발견했다고 바로 제거하지 않는다. 생성 주체·읽기/쓰기 주체·참조 관계·실행 경로를 확인한다.
- 정상적인 추상화일 수도 있으므로 먼저 소유권을 확인한다.
- **SOUL.md 내용 불일치**: 로컬 SOUL.md가 SOUL_COMMON.md와 다를 수 있다. 내용을 비교하고 교체 전 확인한다.
- **config.yaml 내용 불일치**: 로컬 config.yaml이 중앙 config.yaml과 다를 수 있다. 고유 설정인지 확인 후 교정 여부를 결정한다.
- **크론 누락**: 감사가 크론에 등록 안 되면 자동 점검이 끊어진다. 반드시 cron 진입을 확인한다.

## 세션 증거
- `references/symlink-drift-20260915.md`: 2026-09-15 감사 결과 (7봇 MEMORY.md 대상 불일치, 4봇 config.yaml 대상 불일치, 7파일 로컬 파일, 10봇 결측 SSOT, 3봇 결측 파일)
