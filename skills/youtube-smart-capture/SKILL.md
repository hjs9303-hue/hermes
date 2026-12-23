---
name: youtube-smart-capture
description: 유튜브 영상 전체를 내려받지 않고 대본(VTT) 타임스탬프에서 차트·도식·핵심 키워드 구간만 찾아 딱 필요한 프레임만 초고속 캡처·분석한다.
---

# YouTube Smart Capture (0토큰 구간 선별 + 선택 프레임 캡처)

## ⚠️ 프리플라이트 계약 (캡처·백필 전 필수, 설계 정본 §2-3)
모든 에이전트는 캡처·백필 실행 전에 반드시 아래 1줄을 먼저 통과해야 한다.
```bash
python3 ~/.hermes/scripts/yt_preflight_check.py --role worker
```
- 검증: ① `00_INDEX.json` 스키마 버전(`yt_index/v2`) ② 채널 SSOT SHA-256 드리프트
  ③ `yt_manifest.db` SQLite WAL 무결성 ④ Redis 서킷브레이커(`yt:cb:cool_until`)
  ⑤ bgutil :4416 응답. 실패(rc≠0) 시 조치 코드대로 멈추고 임의로 우회하지 않는다.
- 하드 룰: NAS 정본(`youtube_archive` NAS 루트)에 워커가 직접 쓰지 않는다(로컬 Hot에만).
  체크섬 검증 없는 삭제 금지. 수집 전 `yt_manifest.db`에서 video_id 상태 확인(중복 수집 방지).
- 롤백: `YT_PIPE_V2=0`이면 V2 게이트·병합이 꺼지고 기존 V1 경로로 즉시 복귀한다.
  모듈별: `YT_OCR_GATE_V2=0`(OCR 게이트), `YT_BACKOFF_V2=0`(서킷/쿼터), `YT_TTL_V2=0`(TTL 회전).

## 언제 쓰나
- 사용자가 유튜브 강의/차트 영상에서 **화면 속 그림·도식·차트까지 포함해 완벽히 정리**해 달라고 할 때
- 전체 영상 다운로드 없이 **필요한 순간만** 저용량·저토큰으로 뽑아야 할 때

## 실행 명령
```bash
# 0) 오프라인 검증 (네트워크 없음: VTT 8초 병합·타깃 선별 확인)
YT_PIPE_V2=1 python3 ~/.hermes/scripts/yt_smart_capture.py --dry-run --vtt-file 자막.vtt

# 1) 키워드 자동 선별 캡처 (기본 최대 6장, 최소 30초 간격)
python3 ~/.hermes/scripts/yt_smart_capture.py --url "https://www.youtube.com/watch?v=VIDEO_ID" --keywords "냉동사이클,도식,그림,차트" --max-frames 6

# 2) OCR/도식 2단 게이트까지 (순수텍스트/수식정제/도식 판정 + dHash 중복 제외)
python3 ~/.hermes/scripts/yt_smart_capture.py --url "https://www.youtube.com/watch?v=VIDEO_ID" --ocr-gate --category 공부

# 3) 특정 시각 지정 캡처
python3 ~/.hermes/scripts/yt_smart_capture.py --url "https://www.youtube.com/watch?v=VIDEO_ID" --timestamps "03:15,12:40,21:05"
```

## 파이프라인 동작 (YT_PIPE_V2=1)
- VTT 자동자막 롤링 중복을 제거하고 8초 미만 간격 구간을 병합한 뒤 키워드 타깃을 고른다.

> 상세 예시·절차 전체는 `references/detail.md` 참고 (`safe_read.py`로 필요한 줄만 읽기).
