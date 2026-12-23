# Voice Briefing Extraction Pattern

## 문제 (2026-09-18)
마크다운 리포트의 표/체크박스/구분선을 그대로 TTS에 넘기면 "샵샵" 소리가 나고, 종목 코드(`005930.KS`)가 영어로 읽힌다.

## 해결: `_extract_summary()` 정리 로직

### 추출 순서
1. **제목** — `# ` 줄에서 배지(`[![...]`) 제거 후 타이틀만
2. **한 줄 요약** — Section 1에서 `> ` 인용문 한 줄만 (볼드 마커 제거)
3. **핵심 종목** — `### 오늘의 OTE 시그널` 테이블에서 종목+방향+신뢰도만
4. **체크리스트** — Section 7에서 `- [ ] ` 마커 제거, 볼드 마커 제거

### 제거 대상
| 원본 | 정리 후 |
|------|---------|
| `\| 종목 \| 방향 \| 신뢰도 \|` | (헤더 행 건너뜀) |
| `\|------\|------\|` | (구분선 건너뜀) |
| `- [ ] 미국 선물...` | `미국 선물...` |
| `**NVDA**: $208.82...` | `NVDA: $208.82...` |
| `📊 시장 요약:` | (마커 제거) |

### 결과
- 533자 → 320자 (압축률 ~40%)
- 음성 생성: edge_tts `rate="+0%"` → 정상
- 텔레그램 전송: `~/.hermes/resources/secrets/telegram/bots/jiwoo_investing_bot.secret` fallback

## 검증 명령
```bash
cd ~/.hermes/profiles/jiwoo_investing_bot
python3 scripts/voice_briefing.py --send
```

## TTS 폴백 체인 (2026-09-18 추가)
- `voice_tts_utils.py`의 `generate_voice()`를 사용하여 edge_tts → gTTS → espeak 순 폴백.
- 폴백 순서: edge_tts (성공 시 즉시 반환) → gTTS (ImportError 시) → espeak (최후 폴백).
- 속도 클램핑: `max(0.5, min(2.0, speed))`로 범위 [0.5, 2.0] 강제.
- rate 파라미터: edge_tts는 반드시 `+0%`, `-20%`, `+50%` 부호 형식. `100%`(부호 없음) 거부.