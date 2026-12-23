# cron-operations — 상세 7/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

## TTS rate 파라미터 형식 주의 (edge_tts)
- `edge_tts.Communicate`의 `rate` 파라미터는 **부호 필수** 형식: `+0%`, `-20%`, `+50%` 등
- 잘못된 예: `"100%"` → `Invalid rate` 에러 발생
- 올바른 변환 공식: `rate=f"{(TTS_SPEED - 1.0) * 100:+.0f}%"`
  - `TTS_SPEED=1.0` → `+0%` (정상 속도)
  - `TTS_SPEED=0.8` → `-20%` (느림)
  - `TTS_SPEED=1.2` → `+20%` (빠름)
- 스크립트 수정 후 반드시 `--test` 또는 `--dry_run`으로 실제 음성 파일 생성 확인
- **TTS_SPEED 범위 클램핑 필수**: `TTS_SPEED > 2.0`이면 `(TTS_SPEED - 1.0) * 100`이 `+100%`를 초과하여 edge_tts가 `Invalid rate` 오류를 발생시킨다. `voice_briefing.py`의 `_tts()` 함수에서 `speed = max(0.5, min(2.0, TTS_SPEED))`를 적용하여 범위 [0.5, 2.0]을 강제한다.
- **모든 voice_briefing.py 버전에 동일 적용**: hermes root(`/home/fred9303/.hermes/scripts/investment/voice_briefing.py`)와 profile-local(`/home/fred9303/.hermes/profiles/jiwoo_investing_bot/scripts/voice_briefing.py`) 둘 다 적용됨.
- **voice_delivery.py도 동일**: `/home/fred9303/.hermes/scripts/chart/voice_delivery.py`에 클램핑 적용됨.
- **TTS 폴백**: `scripts/tts/voice_tts_utils.py`에 `generate_voice()`로 중앙화. edge_tts → gTTS → espeak 폴백.
- **드리프트 방지**: profile-local은 root의 symlink로 통일. `diff root/profile-local` → IDENTICAL, `readlink profile-local` → root 경로 확인.
