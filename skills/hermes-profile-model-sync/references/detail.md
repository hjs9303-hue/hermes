---
name: hermes-profile-model-sync
description: 여러 헤르메스 프로필의 모델 설정을 정본에 맞추고 검증할 때.
category: ops
version: 2
author: fred9303
license: MIT
metadata_version: 1
status: L2 (Production Ready)
tags: [hermes, profiles, model-config, verification]
related_skills:
  - runtime-ssot-governance
  - telegram-multibot-operations
  - evidence-based-system-modification
metadata:
  hermes:
    tags: [hermes, profiles, model-config, verification]
    related_skills:
      - runtime-ssot-governance
      - telegram-multibot-operations
      - evidence-based-system-modification
---

# 헤르메스 프로필 모델 동기화

## When to Use
- 여러 프로필/봇 설정이 각자 모델, 제공자, 대체 모델을 갖고 있고 게이트웨이 기본값으로 맞춰야 할 때.
- 옛 무료 모델이나 중복 사본을 없애야 할 때.
- 각 프로필이 실제로 어떤 모델로 도는지, 내부와 외부가 같은지 확인해야 할 때.

## 순서
1. 인벤토리를 먼저 만든다. `hermes -p <프로필> config path`로 이름이 실제로 가리키는 파일을 확인한다. 게이트웨이 봇은 resources/config/bots/<이름>.yaml, CLI 프로필은 profiles/<이름>/config.yaml, 브리지는 archive/profiles/<이름>/config.yaml에 있을 수 있다. 같은 이름의 사본이 여러 곳에 있을 수 있으니, 최상위 `model:` 또는 `fallback_providers:`가 있는 파일을 전부 나열한다. 파일 수를 세기 전에 활성 경로를 먼저 확정한다.
2. 정본을 읽는다. 게이트웨이 기본 설정에서 provider, base_url, default, 대체 체인을 확인하고, 라우팅 정책 파일이 따로 있으면 그쪽 규칙도 본다. 프로필이 정본을 자동으로 물려받는다고 가정하지 않는다.
3. 백업한다. 대상 파일과 정본 설정을 타임스탬프 폴더에 상대 경로 그대로 복사하고 압축본도 만든다. 복사 해시와 압축 항목 수를 편집 전에 확인한다. 백업이 없으면 수정하지 않는다.
4. 수정한다. 텍스트 치환 대신 ruamel.yaml round-trip으로 읽고 쓴다. 다른 키, 주석, 앵커/별칭, max_tokens, aliases를 보존한다. model의 provider/base_url/default를 정본으로 맞추고 fallback_providers를 정본 체인으로 맞춘다. 파일마다 기존 max_tokens/aliases가 있으면 보존한다. 무료 모델을 없애라는 지시면 별칭과 비활성 MOA 참조까지 확인하고 교체하거나 제거한다. 최상위 키만 보지 말고 YAML 전체를 재귀적으로 훑어 ':free' 문자열이 있는지 확인한다(MOA 참조 목록·aliases 포함). 정본 경로를 파일 첫 줄 주석으로 남긴다.
5. 삭제는 검증 후에 한다. `model:` 블록을 지우면 모델이 비는 버전이 있다. 별도 사본으로 `config get model.default`를 확인해 실제 상속 여부를 보고, 상속이 안 되면 정본 값을 쓴다.
6. 검증한다. 모든 파일이 파싱되고 기본/대체 모델이 정본과 같고, 요구 시 무료 모델이 0건인지 확인한다. 모델 키가 아닌 키가 바뀌지 않았는지 비교한다. round-trip이 `install_strategy: off` 같은 문자열을 불리언으로 바꿀 수 있으니 원래 타입을 복원한다. CLI 프로필은 `hermes -p <프로필> config get model.default`로 실제 해석값을 확인하고, `-p`가 통하지 않는 봇/브리지 설정은 파일 해석 검증으로 구분해 실 호출 검증과 섞지 않는다.
7. 반영을 확인한다. 게이트웨이가 설정 변경 후 프로필을 다시 읽는지 로그로 확인한다. 재스캔/재로드 기록이 있으면 재시작 없이 반영된다. 없으면 실제 세션은 재로드나 재시작이 필요하다고 보고하고, 허락 없이 재시작하지 않는다. 실 호출 모델은 프록시 사용 로그(llm-usage.jsonl)에서 model/provider/in/out/시각으로 특정 호출을 찾아 확인한다. 재스캔 로그만으로는 호출 모델이 증명되지 않는다(어댑터 0개·모델명 없음 가능).
8. 보고한다. 프로필별 이전/이후, 갈라짐 수와 일치 수, 중복 사본 처리, 확인 방법(파일 검증인지 CLI 해석인지 실 호출인지), 아직 확인 안 된 것, 백업 위치를 한 번에 준다. 확인 수준(파일/CLI/재로드/실 호출)을 구분해 쓰고, 실 호출 주장은 로그 증거로 받친다. 비밀값과 키는 출력하지 않는다. 돈, 비밀번호, 보안 설정은 건드리지 않는다.

## 함정
- 프로필이 게이트웨이 모델을 상속하지 않는 버전이 있다. `model:`를 지우면 설정 없음이 된다. 메커니즘은 프로필 설정이 단독으로 해석되고 기본 설정이 병합되지 않는 것이다. 그래서 삭제 대신 정본 값과 경로 표시를 쓴다.
- 텍스트 치환은 앵커/별칭을 깨워 파싱 오류를 낼 수 있다. 백업에서 복원하고 round-trip YAML로 다시 한다.
- round-trip 덤프가 스칼라 타입을 바꾼다. `install_strategy: off`(문자열)가 `false`(불리언)가 될 수 있으니 원래 타입을 확인하고 필요하면 `'off'`로 복원한다.
- 무료 모델은 최상위 model/fallback에만 있지 않다. MOA 참조 목록·aliases에 남을 수 있으니 YAML 전체를 재귀적으로 ':free' 검색한다.
- 재스캔/재로드 로그와 실 호출은 다른 증거다. 재스캔은 설정 반영을, 프록시 사용 로그는 특정 호출의 모델을 증명한다. 후자 없이 실 호출을 주장하지 않는다.
- 사본이 여러 개면 활성 프로필이 맞아도 옛 무료 모델이 남는다. 모든 사본을 맞추거나 활성 경로를 확정해 사본 여부를 표시한다.
- 게이트웨이 자동 재스캔은 로그로 확인하되, 로그에 모델명이 없거나 어댑터 0개로 나올 수 있다. 설정과 재로드 검증과 실 호출 검증을 혼동하지 않는다.
- 비밀값은 파싱 결과에서 확인하고 원문을 출력하지 않는다.

## 보고 형태
한 줄 결론 → 프로필별 이전/이후(압축 표 허용) → 갈라짐/일치 수 → 중복 사본 → 확인 방법과 숫자(파일/CLI/재로드) → 미확인 → 백업과 재시작 여부.

## 참고
- references/profile-layout-and-reconcile.md — 프로필/봇/브리지 위치, 이름 해석, 게이트웨이 재스캔 로그 패턴.
- references/evidence-levels.md — 파일/CLI/재로드/실 호출 증거 구분과 추적 방법.
