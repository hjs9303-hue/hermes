# Language Rules Runtime Scope Drift

확인일: 2026-09-03

## 증상

- 정본 `HERMES_LANGUAGE_RULES.md`에는 1~9장 + 메타데이터 + 도메인 용어 체계가 있다.
- 런타임 `HERMES_LANGUAGE_RULES_RUNTIME.md`에는 1~7장만 들어있다.
- 결과: 드리프트 방지 3항 검증(section 9.3), 감사 체크리스트(9.4), 용어 체계(8.x)가 운영에 반영되지 않는다.
- `source_hash`는 정본 해시와 일치하지만, **실제 내용 범위는 정본보다 좁다**.
- 이는 `generate_runtime_core.py`의 `RUNTIME_SECTIONS` 목록에 8·9장이 누락되어 발생한다.

## 재현 명령

```bash
python3 /home/fred9303/.hermes/scripts/generate_runtime_core.py
```

생성 후 확인:

```bash
grep -c '^## ' /home/fred9303/.hermes/governance/RULE/HERMES_LANGUAGE_RULES_RUNTIME.md
grep '^## ' /home/fred9303/.hermes/governance/RULE/HERMES_LANGUAGE_RULES_RUNTIME.md
```

정본 섹션 수와 런타임 섹션 수가 다르면 범위 드리프트가 발생한 상태다.

## 교정 패턴

1. `scripts/generate_runtime_core.py`의 `RUNTIME_SECTIONS` 목록에 누락된 섹션을 추가한다.
2. 재생성 후 `source_hash`와 `runtime_contract_hash`가 실제 파일 내용과 대조되는지 확인한다.
3. 시스템 프롬프트 주입 코드가 stable tier에 정상 삽입하는지 검증한다.

## 장기 운영 포인트

- SOUL_COMMON을 런타임에 직접 혼입하지 않는다. 범위를 넘는 혼입은 규칙 드리프트를 유발한다.
- stable tier 부피가 커지면 모델이 출력규칙을 일부만 읽을 가능성이 높아진다.
- 현재 모든 봇이 단일 소형 무료 모델을 공유하면, stable tier의 모든 규칙을 균등하게 적용하기 어렵다.
- 장기적으로는 모델 계층화 또는 프롬프트 예산 도입을 검토해야 한다.
