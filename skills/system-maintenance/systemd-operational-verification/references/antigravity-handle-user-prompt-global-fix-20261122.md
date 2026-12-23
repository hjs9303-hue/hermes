# 안티그래비티 봇 handle_user_prompt global active_children 패치 (2026-11-22)

## 문제
4개 안티그래비티 봇(1~4호기)에서 `handle_user_prompt` 함수 내부에서 `active_children.append(proc)` 호출 시 `UnboundLocalError: name 'active_children' is not defined` 발생.

- 모듈 레벨에 `active_children: list[asyncio.subprocess.Process] = []` 선언되어 있음
- `async def main()` 내 graceful shutdown 핸들러에서 `active_children` 전역 변수 사용
- `handle_user_prompt` 함수에서 `active_children.append(proc)` 호출 시 전역 변수 선언(`global active_children`) 누락

## 원인
`handle_user_prompt` 함수가 `asyncio.create_subprocess_exec`로 `agy` CLI 자식 프로세스 생성 시 `active_children.append(proc)`를 호출하지만, 함수 최상단에 `global active_children` 선언이 없어서 로컬 변수로 간주되어 할당 시 에러 발생.

## 해결: 4개 봇 모두 함수 최상단에 `global active_children` 추가

```python
@bot.message_handler(func=lambda m: True)
async def handle_user_prompt(message: types.Message):
    global active_children  # ← 이 한 줄 추가
    if not is_authorized(message.from_user.id):
        ...
```

## 적용 대상 및 라인 번호

| 봇 | 파일 | 라인 |
|-----|------|------|
| 1호기 | `/home/fred9303/.hermes/profiles/hermes_antigravity_bot/bot.py` | 1448 |
| 2호기 | `/home/fred9303/.hermes/profiles/hermes_antigravity2_bot/bot.py` | 1430 |
| 3호기 | `/home/fred9303/.hermes/profiles/hermes_antigravity3_bot/bot.py` | 1246 |
| 4호기 | `/home/fred9303/.hermes/profiles/hermes_antigravity4_bot/bot.py` | 1238 |

## 검증
```bash
# 1. 문법 검사
python3 -m py_compile bot.py  # 4개 모두 OK

# 2. 서비스 재시작
systemctl --user restart hermes-antigravity-bot.service hermes-antigravity2-bot.service hermes-antigravity3-bot.service hermes-antigravity4-bot.service

# 3. 헬스체크로 고아 프로세스 확인
curl -s http://127.0.0.1:8082/api/bots/health | jq '.bridges[].orphan_pids'
# → 모든 봇 orphan_pids가 빈 배열([])이면 성공
```

## 효과
- `handle_user_prompt`에서 자식 프로세스 추적 정상 작동
- graceful shutdown 핸들러가 `active_children` 리스트에 접근 가능
- SIGTERM/SIGINT 수신 시 모든 자식 프로세스 강제 정리 → **healthy 6/6** 유지

## 관련 변경 사항
이 패치는 기존 graceful shutdown 패턴(2026-11-20)과 연계됨:
- 모듈 레벨: `active_children: list[asyncio.subprocess.Process] = []` (라인 72)
- `main()` 함수 내 graceful shutdown 핸들러에서 전역 변수로 접근
- `handle_user_prompt`에서 `global active_children` 선언으로 동일 리스트 공유