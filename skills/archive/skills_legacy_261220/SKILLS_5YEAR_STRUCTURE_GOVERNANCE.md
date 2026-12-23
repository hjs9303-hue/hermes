# Skills 5-Year Structure Governance

> SSOT: skills/skills_index.json + SKILL.md frontmatter
> 버전: 2.0
> 생성: 2026-08-25

## 1. 핵심 원칙

| 원칙 | 설명 |
|------|------|
| frontmatter SSOT | `name`, `category`, `related_skills`는 SKILL.md frontmatter이 단일 진실원 |
| directory는 물리 위치 | 디렉터리 구조는 탐색 편의일 뿐, 기능 분류가 아님 |
| 인덱스는 frontmatter 기반 | `skills_index.json`은 디스크 frontmatter를 읽어 재생성 |
| 관련 스킬은 frontmatter 안 | `related_skills` 블록은 반드시 `---` 안에 위치 |

## 2. 금지 패턴 (드리프트 재발 방지)

```
- related_skills를 body에 작성 (인덱스가 읽지 못함)
- frontmatter에 --- 구분자 없이 필드 나열
- directory 이름과 frontmatter name 불일치 허용
- category를 directory에서 자동 추측 (frontmatter가 정확)
```

## 3. 스킬 구조 표준

```
skills/
  <category>/                          # 탐색용 디렉터리
    <skill-name>/
      SKILL.md                         # 반드시 frontmatter 포함
```

SKILL.md frontmatter 최소 필드:
```yaml
---
name: <skill-name>                     # directory-name과 일치
description: <한국어 설명>
category: <category>                   # 기능 분류, directory와 무관
related_skills:                        # 반드시 frontmatter 안
  - related-skill-a
  - related-skill-b
---
```

## 4. Hub 연결 구조

6개 허브 스킬이 전체 스킬 그래프를 연결 (실제 활성 스킬 기준, inbound/outbound related_skills 엣지 분석 결과):

| 허브 스킬 | 담당 도메인 |
|-----------|-----------|
| investigation-cache-architecture | 조사 캐시 3계층 (L1 정본 지도, L2 facts DB, L3 freshness detector) |
| skill-library-stewardship | 스킬 라이브러리 헬스 (successor to skill-knowledge-compound-maintainer) |
| canonical-structure-governance | SSOT 거버넌스, 런타임 검증 루프 |
| systemd-operational-verification | 운영 서비스 런타임 검증 |
| evidence-based-system-modification | 증거 기반 시스템 변경 워크플로 |
| investment-chart-engine-maintenance | 투자 차트 엔진 유지보수 및 계약 |

모든 스킬은 허브 중 1개 이상과 연결되어 장기 추적 가능.

## 5. 카테고리 정책

- frontmatter `category`가 SSOT
- 디렉터리 위치와 category 불일치는 허용 (마이그레이션 중간 상태)
- 인덱스 재생성 시 frontmatter 값을 우선

## 6. 검증 기준

- 파싱 실패 0
- 인덱스-디스크 이름 일치 103/103
- name 충돌 0
- frontmatter 밖 related_skills 0
- 허브 연결 62/103 (41 unconnected은 의미있는 related_skills 참조가 없는 스킬 — 데이터 입력 필요)

## 7. 인덱스 재생성 명령

```bash
python skills/scripts/rebuild_skills_index.py
```

재생성 후 반드시:
1. `skills_index.json` 수정 시간 확인
2. 파싱 실패 0 확인
3. 인덱스-디스크 일치 확인

> **Note (2026-09-06)**: `related_skills`가 시스템 프롬프트에 노출되려면 런타임 스냅샷(`~/.hermes/.skills_prompt_snapshot.json`)도 재생성해야 합니다. 인덱스 재생성 후 다음 명령으로 스냅샷을 무효화하세요:
> ```bash
> rm ~/.hermes/.skills_prompt_snapshot.json
> ```
> 다음 Hermes 실행 시 자동으로 재생성되며, `related_skills`가 `[related: ...]` 형태로 시스템 프롬프트에 포함됩니다.

## 8. SKILL.md 파서 패턴 (드리프트 방지)

파서는 closing `---`의 newline 유무에 따라 결과가 달라진다. 반드시 다음 패턴을 사용한다:

```python
# Frontmatter terminator: closing --- with or without trailing newline
m = re.match(r'^---\s*\n(.*?)(?:\n?---\s*\n|$)', text, re.DOTALL)

# List items inside frontmatter: optional trailing newline
rel_m = re.search(r'^related_skills:\s*\n(?:\s+-\s+.*\n?)+', fm, re.MULTILINE)
```

구식 패턴 `^related_skills:\s*\n(?:\s+-\s+.*\n)+`는 closing `---` 바로 앞에 newline이 없으면 body drift로 오인한다.

## 9. 드리프트 감지기 유지보수

- 감지기는 `scripts/detect_skills_drift.py`로 제공
- hub 목록이 변경되면 `HUB_SKILLS` 세트도 함께 업데이트
- threshold는 실제 구조에 맞춰 조정 (기본: 5)
