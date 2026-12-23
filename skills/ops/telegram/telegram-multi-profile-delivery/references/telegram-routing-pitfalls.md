# Telegram Routing Pitfalls

## supervisor 토큰이 환경을 오염시키는 패턴

- `telegram_sender.py` 모듈 임포트 시 `load_dotenv(...supervisor_bot/.env)`를 실행하면
  프로세스 전체의 `TELEGRAM_BOT_TOKEN`이 supervisor 값으로 고정된다.
- 호출자가 나중에 investing `.env`를 다시 로드해도 `os.environ`은 이미 오염되어 있다.
- 결과: investing 대상으로 보내려 해도 실제로는 supervisor 대상으로 간다.

## 해결: 모듈 레벨 자동 로드 제거

- `telegram_sender.py`는 `.env`를 읽지 않고, 호출자가 `token`과 `chat_id`를 인자로 전달한다.
- 호출부에서는 `dotenv_values()`로 필요한 `.env`만 직접 파싱한다.

## `.env` 로드 순서

- 여러 파일을 병합할 때는 investing가 최종 값을 가지도록 마지막에 `update()` 한다.
- `load_dotenv(..., override=True)`는 프로세스 환경을 변경하므로 가능한 쓰지 않는다.

## 루트 경로 주의

- 스크립트 위치: `.hermes/scripts/*.py`
- investing env 경로: `.hermes/profiles/jiwoo_investing_bot/.env`
- 올바른 root: `Path(__file__).resolve().parents[1]`
- `parents[2]`를 쓰면 `/home/fred9303`으로 resolving되어 존재하지 않는 경로가 된다.

## 크론 중복 전송

- 같은 시간대에 텍스트 크론과 차트 크론이 모두 `deliver=origin`이면 supervisor로 2회 전송된다.
- 직접 전송 스크립트는 `deliver=local`로 설정하고, 스크립트 내부에서만 Telegram 전송을 책임진다.