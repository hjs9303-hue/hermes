# NAS OCR 배치 로그 타임아웃 패턴 분석 (2026-09-16)

## 발견 사항

### 타임아웃 값 불일치
- 코드 기본값: TESSERACT_TIMEOUT=180초, SUBPROCESS_TIMEOUT=300초
- 배치 로그 실제값: pdftoppm 120초, tesseract 90초
- 원인 추정: systemd env 또는 wrapper에서 더 낮은 값을 주입

### 반복 패턴 (17건 타임아웃)
- pdftoppm -r 250: 120초 타임아웃 (9건, 동일 PDF 연속 재시도)
- tesseract kor+eng psm 6: 90초 타임아웃 (8건, 짧은 문서에서도 발생)

### 경로 이슈
- `ocr_work/` 디렉토리 존재하지 않음 → 작업 디렉토리 설정 변경 추정
- 로그의 경로와 실제 디렉토리 구조 불일치

### 서비스 상태
- hermes-nas-ocr.service: inactive/dead
- 배치 완료 후 progress.jsonl에 batch_end 기록 (ok=48, fail=0, skip=45/93)

## 진단 단계
1. `systemctl --user cat hermes-nas-ocr.service`로 Environment 확인
2. `cat /home/fred9303/.config/systemd/user/hermes-nas-ocr.service`로 실제 env값 확인
3. 코드 내 `os.environ.get()` 호출 지점과 비교
4. `ocr_work/` 경로가 현재 코드와 일치하는지 확인

## 개선 옵션
- A: 타임아웃만 300/180초로 확장
- B: A + DPI 200 + 2패스 처리
- C: B + hash 캐시 + resume + 품질 게이트