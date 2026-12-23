# Book Pipeline Model Fallback Configuration

## 문제
Codex writer 사용량 초과 (free period ended) → Book 엔진 처리 중단
- 모델: `gpt-5.6-sol` → Codex CLI (`/home/fred9303/.local/lib/node/bin/codex` 0.153.4)
- 에러: `This model's free period has ended. To continue using Ling 3.0 Flash, switch to 'inclusionai/ling-3.0-flash'`

## 즉시 해결: 모델 폴백 설정

### 1. 환경변수 설정 (적용: `/home/fred9303/.hermes/runtime/secrets/common.env`)

```bash
# OpenAI API 키 있는 경우 (추천 - 가장 안정적)
BOOK_REPORT_MODEL=gpt-4o-mini
# 또는 gpt-4o (비용 더 높음)

# NVIDIA API 키 있는 경우
# BOOK_REPORT_MODEL=nvidia/nemotron-3-ultra

# 환경변수 적용 후 systemd 재로드 필요
# systemctl --user daemon-reload
```

### 2. writer_adapter.py 설정 확인

```python
# /home/fred9303/.hermes/scripts/knowledge_base/book/writer_adapter.py

def writer_model() -> str:
    return os.environ.get("BOOK_REPORT_MODEL", "gpt-5.6-sol")  # 환경변수 우선

def writer_environment(
    writer_home: Path | None = None,
    source_home: Path | None = None,
) -> dict[str, str]:
    # Codex 격리 환경 설정
    # CODEX_HOME을 별도 디렉토리로 격리 (AGENTS.md 오염 방지)
```

### 3. Codex 폴백 관련 설정

```bash
# 현재 설정 (유지)
CODEX_FALLBACK_TIMEOUT_SECONDS=300
CODEX_BIN=/home/fred9303/.local/lib/node/bin/codex

# Codex writer 격리 디렉토리
# /var/tmp/hermes-book-writer (자동 생성)
```

### 4. quick 모드 설정 (Codex quota 대응)

```python
# book_report_service.py
_MODES = {"quick", "full", "grounded"}

# quick 모드 사용 시:
# - 작은 요청 크기
# - 빠른 폴백
# - CODEX_FALLBACK_TIMEOUT_SECONDS=300
# - _codex_writer_workdir() 격리 환경 활용
```

## 모델별 특성 비교

| 모델 | 장점 | 단점 | 추천도 |
|------|------|------|--------|
| **gpt-4o-mini** | 저렴, 빠름, 품질 양호, 폴백 불필요 | OpenAI API 키 필요 | ⭐⭐⭐⭐⭐ |
| **gpt-4o** | 최고 품질 | 비쌈, OpenAI API 키 필요 | ⭐⭐⭐⭐ |
| **nvidia/nemotron-3-ultra** | 무료(NVIDIA 키), 품질 좋음 | 느림, 타임아웃 잦음 | ⭐⭐⭐ |
| **Codex (gpt-5.6-sol)** | 무료 | **한계 도달**, 사용량 제한 | ❌ (현재 차단) |

## 적용 후 검증

```bash
# 1. 환경변수 적용
echo 'BOOK_REPORT_MODEL=gpt-4o-mini' >> /home/fred9303/.hermes/runtime/secrets/common.env

# 2. systemd 재로드
systemctl --user daemon-reload

# 3. 테스트 실행
/home/fred9303/.hermes/hermes-agent/.venv/bin/python3 -c "
import asyncio, sys
sys.path.insert(0, '/home/fred9303/.hermes')
from scripts.knowledge_base.book.command_router import BookCommandRouter, BookRequest

router = BookCommandRouter('test_profile')
request = BookRequest(
    title='테스트 책',
    mode='quick',
    source_material='테스트 내용',
    sync_knowledge=True,
    candidate=None,
    purpose='이해 중심',
    user_id='test'
)
result = asyncio.run(router.generate(request))
print('ok:', result.get('ok'))
print('stage:', result.get('stage') or result.get('message'))
"
```

## 기대 효과

- Codex 무료 한계 우회 → 무제한 교재 생성 가능
- gpt-4o-mini 사용 시 비용: ~$0.15/1M tokens (매우 저렴)
- 폴백 경로 완성 → Codex 사용량 관계없이 안정적 운영