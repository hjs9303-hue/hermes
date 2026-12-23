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

> 상세 예시·절차 전체는 `references/detail.md` 참고 (`safe_read.py`로 필요한 줄만 읽기).
