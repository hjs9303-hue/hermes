# 2026-11-04 디스크 용량 고갈 조치 기록

## 1단계 완료: 백업 스테이징 삭제 (2026-11-04 04:50 KST)

### 검증 내역
- NAS 원본 파일 존재 확인: `/mnt/nas_10tb/hermes/backups/full/hermes_full_20261102_030001.tar.gz`, `hermes_full_20261103_033001.tar.gz`
- NAS checksums.txt 해시 기록 확인
- 로컬 스테이징 파일 해시 계산 후 비교 → **완전 일치**

| 파일 | NAS 해시 | 로컬 해시 | 결과 |
|------|----------|-----------|------|
| hermes_full_20261102_030001.tar.gz | 95d4e489b02ed667a43e7aa5de9bdc7126c908a2b1b8ddb15683c1549a5249c2 | 95d4e489b02ed667a43e7aa5de9bdc7126c908a2b1b8ddb15683c1549a5249c2 | ✓ 일치 |
| hermes_full_20261103_033001.tar.gz | 285c87abb5e53bd044337dbb62c5581762690229966e5f12024e0d2bc86702a7 | 285c87abb5e53bd044337dbb62c5581762690229966e5f12024e0d2bc86702a7 | ✓ 일치 |

### 삭제 실행
```bash
rm /home/fred9303/.hermes/backups/staging/hermes_full_20261102_030001.tar.gz
rm /home/fred9303/.hermes/backups/staging/hermes_full_20261103_033001.tar.gz
```

### 결과
- 확보 공간: **약 11 GB**
- 디스크 사용률: **100% → 96%** (여유 4.5 GB → 89 GB)

---

## 2단계 예정: state.db 비활성 메시지 정리 + VACUUM

### dry-run 실행 결과 (scripts/state_db_vacuum.py --dry-run)
*실행 예정 - 결과 기록 대기 중*

| 프로필 | state.db 크기 | 총 메시지 | 비활성 메시지 | 예상 삭제량 |
|--------|--------------|-----------|--------------|------------|
| jiwoo_hermes_bot | 1.5 GB | 273,217 | 145,979 | ~500 MB |
| jiwoo_investing_bot | 1.3 GB | 124,331 | TBD | TBD |
| hermes_gpt12_bot | 1.3 GB | 121,623 | TBD | TBD |
| hermes_gpt4_bot | 1.2 GB | 114,194 | TBD | TBD |
| hermes_gpt3_bot | 854 MB | TBD | TBD | TBD |
| supervisor_bot | 1.1 GB | TBD | TBD | TBD |

### 실행 계획
```bash
# Dry-run 확인 후
python3 /home/fred9303/.hermes/skills/system-maintenance/hermes-runtime-hygiene/scripts/state_db_vacuum.py --dry-run

# 실제 실행 (서비스 중단 시간대 권장)
python3 /home/fred9303/.hermes/skills/system-maintenance/hermes-runtime-hygiene/scripts/state_db_vacuum.py
```

### 예상 확보 공간
- 합계 **2~3 GB** (각 프로필 30~40% 감소 전망)

---

## 3단계 예정: megaparse-311 격리 (6.5 GB)

### 미사용 확인 사항
- `tools/megaparse-311/` 내 nvidia(2.7GB) + torch(1.1GB) + onnxruntime(770MB) 등 ML 스택
- 최근 30일 내 import/실행 기록 검색 결과: **없음**
- grep 검색: `scripts/`, `cron/`, `profiles/*/bot.py`에서 megaparse/raganything import 없음

### 격리 실행 계획
```bash
mkdir -p /home/fred9303/.hermes/runtime/quarantine/unused_venvs/
mv /home/fred9303/.hermes/tools/megaparse-311 /home/fred9303/.hermes/runtime/quarantine/unused_venvs/
```

### 확보 공간: **6.5 GB**

---

## 후속 스크립트 수정 필요 사항

### 1. nas_backup_3day.sh 수정
NAS 3-2-1 검증 통과 시 로컬 스테이징 즉시 삭제 로직 추가 (라인 204 부근)

### 2. state_db_retention.py 크론 등록
주 1회 실행 + 별도 VACUUM 스크립트 크론 등록

### 3. 대형 venv 주기적 탐지 스크립트 추가
`tools/` 하위 1GB 이상 venv 탐지 → 사용 여부 확인 → 미사용 시 격리 알림