# Voice Briefing TTS Rate Clamp (2026-09-18)

## 증상
- `voice-briefing` 크론이 매일 08:30에 `Script exited with code 1`로 실패
- 에러 메시지: `[Voice Briefing] TTS 오류: Invalid rate '100%'.`

## 근본 원인
- `voice_briefing.py`의 `TTS_SPEED`가 2.0 이상으로 설정되면 `(TTS_SPEED - 1.0) * 100`이 100%를 초과
- Edge TTS 서버가 `+100%` 이상의 rate를 거부
- Cron subprocess 환경에서 `TTS_SPEED`가 어떻게 설정되었는지 trace가 필요할 수 있음 (프로세스 환경 상속)

## 고정 사항
- `voice_briefing.py` `_tts()` 함수에 범위 클램핑 추가:
  ```python
  speed = max(0.5, min(2.0, TTS_SPEED))
  rate = f"{(speed - 1.0) * 100:+.0f}%"
  ```
- Edge TTS의 `rate` 파라미터는 반드시 `+` 부호가 있는 형식: `+0%`, `-20%`, `+50%`
- `rate="100%"` (부호 없음)는 `Invalid rate '100%'` 에러 발생
- `rate="+100%"` (부호 있음)는 정상 수락

## 검증 방법
```bash
TTS_SPEED=2.0 python3 voice_briefing.py --test
```
음성 파일이 정상 생성되면 통과.

## TTS rate 경계값 테스트 결과 (edge_tts 7.2.8)
- `+0%` → OK
- `+100%` → OK (부호 있으면 수락)
- `100%` → FAIL (부호 없으면 거부)
- `x-slow`, `slow`, `medium`, `fast` → FAIL (문자열 rate는 거부)
- 클램핑 범위: [0.5, 2.0] → rate 범위 [-50%, +100%]

## 드리프트 방지 (2026-09-18 추가)
- root와 profile-local version이 분리되면 동일 오류가 반복 발생한다.
- profile-local을 root의 symlink로 통일하여 드리프트를 방지한다.
- `diff root/profile-local` → IDENTICAL 확인, `readlink profile-local` → root 경로 확인.

## TTS 폴백 체인 (2026-09-18 추가)
- `voice_tts_utils.py`에 `generate_voice()`를 만들어 edge_tts → gTTS → espeak 폴백을 표준화한다.
- 두 스크립트가 동일 폴백을 공유하므로, 한쪽 수정 시 다른 쪽에 누락되지 않는다.