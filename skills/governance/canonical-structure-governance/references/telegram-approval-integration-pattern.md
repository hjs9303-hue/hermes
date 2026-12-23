# Telegram 승인 통합 패턴 (HXL Loop + ApprovalToken)

## 개요
HXL Loop의 4단계(Approval 발급)를 자동 생성에서 **텔레그램 사용자 승인**으로 전환하는 패턴.
전략 계약 게이트와 함께 "검증된 전략만, 사용자 승인 시에만 실행"이라는 이중 안전장치 완성.

## 구성 요소

### 1. 승인 요청 흐름
```
HXL Loop (run_once)
    ↓ 4단계: Approval 발급
scripts.telegram_approval.request_approval(ApprovalRequest)
    ↓ 텔레그램 전송 (send_approval_request)
사용자 텔레그램 수신 → 인라인 버튼 [승인/거절/수정]
    ↓ 버튼 클릭 → 게이트웨이 콜백 핸들러
scripts.telegram_approval._handle_callback_async (python-telegram-bot)
    ↓ 결과 파일 저장 (resolve_pending_approval)
HXL Loop 대기 중인 request_approval() 반환 → ApprovalToken 획득
    ↓ 5단계: Execution
paper_trader.execute(..., token, ...)
```

### 2. 핵심 파일
| 파일 | 역할 |
|------|------|
| `scripts/telegram_approval.py` | 승인 요청 전송, 콜백 처리, 결과 저장 |
| `libs/core/hxl_loop.py` | HXL Loop 4단계에서 `request_approval` 호출 |
| `hermes-agent/plugins/platforms/telegram/adapter.py` | 게이트웨이 `appr_*` 콜백 라우팅 |
| `libs/core/approval_token.py` | ApprovalToken 생성/검증 (GOLD-003) |

### 3. 데이터 저장
- 대기 중인 요청: `runtime/approvals/pending/{decision_id}.json`
- 승인 결과: `runtime/approvals/pending/{decision_id}.result.json`

## 게이트웨이 콜백 라우팅 추가

`hermes-agent/plugins/platforms/telegram/adapter.py`의 `_handle_callback_query`에 추가:

```python
# --- Approval callbacks (appr_*) ---
if data.startswith("appr_"):
    caller_id = str(getattr(query.from_user, "id", ""))
    if not self._is_callback_user_authorized(...):
        await query.answer(text="⛔ 권한이 없습니다.")
        return
    await query.answer(text="처리 중입니다.")
    import sys
    if "/home/fred9303/.hermes" not in sys.path:
        sys.path.insert(0, "/home/fred9303/.hermes")
    try:
        from scripts.telegram_approval import _handle_callback_async
        asyncio.create_task(_handle_callback_async(query, data, caller_id))
    except Exception as e:
        print(f"Approval callback error: {e}")
        await query.answer(text=f"오류: {e}", show_alert=True)
    return
```

## 실행 경로 게이트 배선 검증 (이 패턴의 핵심)

이 패턴이 **문서화가 아닌 실제 보호 장치**가 되려면 다음 3곳 모두에 배선되어야 함:

| 실행 경로 | 게이트 위치 | 확인 방법 |
|-----------|-------------|-----------|
| HXL Loop | `hxl_loop.py:run_once()` 4단계 | `request_approval` 호출 확인 |
| PaperTrader | `paper_trader.py:execute()` 진입 | `_check_strategy_gate` + `ApprovalToken` 검증 |
| NewsConsumerV2 | `news_consumer_v2.py:process_queue()` 진입 | `_check_strategy_gate` 호출 확인 |

**검증 스크립트**: `skills/governance/canonical-structure-governance/scripts/verify_gate_wiring.py`

## 승인 토큰 (ApprovalToken) 통합

- `libs/core/approval_token.py`: GOLD-003 표준
- 서명(HMAC-SHA256), 만료, 슬리피지 검증 내장
- `paper_trader.execute()`에서 필수 인자로 강제 요구

## 운영 규칙

1. **타임아웃**: 기본 30초 (`request_approval` timeout_seconds)
2. **권한**: `TELEGRAM_HOME_CHANNEL` 채팅의 사용자만 승인 가능
3. **전략 게이트 선행**: 승인 요청 전 `strategy_contract_gate` 통과 필수
4. **타임아웃 시**: 자동 거절 (`timeout` reason), 이벤트 `REJECTED:timeout` 마킹

## 5년 유지보수 체크리스트

- [ ] 게이트웨이 재시작 후 `appr_*` 콜백 라우팅 정상 작동 확인
- [ ] 승인 결과 파일(`*.result.json`)이 HXL Loop에 정확히 전달되는지 확인
- [ ] 전략 계약 게이트 → 승인 요청 → 토큰 생성 → 실행 전체 파이프라인 E2E 테스트
- [ ] `runtime/approvals/pending/` 디렉토리 주기적 정리 (30일 이상 파일)

## 관련 참조
- `references/execution-path-gate-wiring-verification-20261102.md`
- `scripts/verify_gate_wiring.py`
- `scripts/telegram_approval.py`
- `libs/core/hxl_loop.py`
- `libs/core/approval_token.py`