# voice-briefing 순환 래퍼 실패 패턴 (2026-09-19)

## 증상
- `voice-briefing` 크론이 `Script exited with code -15`로 실패
- 에러 메시지에 중지 요청 메시지 동반

## 근본 원인
- `voice_briefing.py` 래퍼가 `subprocess.run([sys.executable, SCRIPT])`으로 **자기 자신**을 호출
- `SCRIPT = '/home/fred9303/.hermes/scripts/investment/voice_briefing.py'` → 같은 파일 재진입
- 무한 재귀 → SIGTERM (code -15)

## 탐지
- `jobs.json`의 `script` 필드가 실제 파일과 동일한 경로를 가리키는지 확인
- `python3 -c "import ast; ast.parse(open('voice_briefing.py').read())"` 문법 검사로는 발견 불가 (유효한 코드)
- **핵심**: `SCRIPT` 상수가 자기 자신의 경로인지, `subprocess` 호출 대상이 자기 자신인지 확인

## 교정
1. 실제 로직이 `.bak`或其他 백업에 있으면 복원
2. 래퍼 스크립트를 실제 진입점으로 교체 (순환 호출 제거)
3. profile-local 버전도 동일 구조로 정렬
4. `python3 voice_briefing.py --test`로 음성 파일 생성 검증
5. `cronjob action=run`으로 크론 수동 실행 검증

## 관련 패턴
- [2026-09-18 TTS rate 클램프](2026-09-18-voice-briefing-tts-rate-clamp.md) — TTS_SPEED > 2.0 → Invalid rate
- [2026-09-18 symlink 드리프트](voice-briefing-extraction-pattern.md) — root/profile-local 드리프트

## 주의
- `code -15`는 Python 예외가 아니라 **프로세스 신호**이다. `kill -15` 또는 재귀 깊이 초과로 인한 SIGTERM일 수 있다.
- 순환 호출은 `strace -p <pid>`로도 확인 가능: `clone()` 또는 `execve()` 반복 패턴.