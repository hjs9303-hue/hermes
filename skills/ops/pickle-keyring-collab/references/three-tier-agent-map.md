---
name: three-tier-agent-map
description: "3단(공유/내부/외부) 에이전트 배치와 공지/적용 확인 절차."
version: "1.0"
author: "Hermes"
license: "MIT"
metadata:
  hermes:
    tags: [agents, collaboration, structure]
    related_skills: [pickle-keyring-collab, hermes-inside-outside]
---

# 3단 에이전트 배치와 확인

## When to Use
- 내부/외부 에이전트 구조를 만들거나, 공지 후 실제 적용 여부를 확인할 때.
- 활성 프로필의 SOUL/skills 링크와 외부 에이전트 상태 파일/이벤트를 대조할 때.

## 층

- 1층 공유: `04_에이전트_협업/공유`. 규칙·정본·결정·인수인계·메시지함·이벤트 장부. 전원이 읽고, 헤르메스/총괄이 주로 쓴다.
- 2층 내부: N100 `~/.hermes`, `profiles/*`, `runtime/`, 타이머. 실행팀/헤르메스가 쓴다. 활성 프로필은 `SOUL.md`→`governance/SOUL_COMMON.md`, `skills`→`~/.hermes/skills` 심링크가 기본이다.
- 3층 외부: 브리지 8090, `피클/`, `키링/`, `공유/메시지함/`. 피클은 웹·문서·검수, 키링은 대시보드·크론·서비스·봇·게이트웨이 점검.

## 배치 확인
1. 내부: 활성 프로필 목록을 먼저 뽑고 테스트/휴면 프로필은 뺀다. 각 프로필의 `SOUL.md`와 `skills` 링크 대상이 정본을 가리키는지, 복사본이 없는지 확인한다.
2. 외부: 상태 파일과 `/events` 최신 줄을 함께 본다. 상태 파일이 idle이어도 최근 이벤트가 running이면 작업 중으로 보고(갱신 지연 가능), 반대도 마찬가지다.
3. 공지: 정본 문서 1개 → README 포인터(백업) → 메시지함 파일 + `/events` running → 답장/완료 확인. 답장 전에는 "공지 보냄"까지만 말한다.

## 함정
- `/ping` 200은 프로세스 확인, `/events` 인증 200은 중심 기능 확인이다.
- 구조 문서/README 수정은 백업 후, 이동/삭제는 증거 후. 삭제·이동 전 참조와 백업을 확인한다.
- 브리지/인증/인프라 타이머/핵심 엔진/개인 영역은 별도 승인 없이 건드리지 않는다.
- 남의 이벤트/일지/메시지 수정 금지, 답장은 `reply` 파일로.
- 요청 없이 쉬는 사람을 깨우지 않는다.
