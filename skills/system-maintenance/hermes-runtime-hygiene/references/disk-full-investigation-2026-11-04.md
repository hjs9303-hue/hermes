# 디스크 용량 고갈 조사 기록 (2026-11-04)

## 발단
사용자 "헤르네스 용량이 가득찼대 조사해줘" 요청으로 시작.

## 조사 결과: 3대 핵심 원인

### 1. 백업 스테이징 누적 (11 GB)
- 경로: `/home/fred9303/.hermes/backups/staging/`
- 파일: `hermes_full_20261102_030001.tar.gz` (5.5GB), `hermes_full_20261103_033001.tar.gz` (5.5GB)
- 원인: `nas_backup_3day.sh`가 NAS 전송·검증 후 최근 2개만 보관(`tail -n +3` 삭제)하지만, 각 백업이 5.5GB라 2개만으로 11GB 점유
- NAS 검증 로그(`logs/nas_backup_3day_local.log`)에서 PASS 확인 후 즉시 삭제 가능

### 2. state.db 비대화 (7 GB, 6개 프로필 합계)
| 프로필 | state.db 크기 | 총 메시지 | 비활성 메시지 |
|--------|--------------|-----------|--------------|
| jiwoo_hermes_bot | 1.5 GB | 273,217 | 145,979 |
| jiwoo_investing_bot | 1.3 GB | 124,331 | - |
| hermes_gpt12_bot | 1.3 GB | 121,623 | - |
| hermes_gpt4_bot | 1.2 GB | 114,194 | - |
| supervisor_bot | 1.1 GB | - | - |
| hermes_gpt3_bot | 854 MB | - | - |

- `messages` 테이블에서 `active=0 OR compacted=1`인 비활성 메시지 다량 누적
- 90일 보관 정책(`state_db_retention.py`)은 파일 mtime 기준이라 활성 DB는 아카이브되지 않음
- WAL 체크포인트만으론 공간 회수 안 됨 → `DELETE + VACUUM` 필요

### 3. 미사용 대형 가상환경 (6.7 GB)
- `tools/megaparse-311/` (6.5 GB): nvidia(2.7GB) + torch(1.1GB) + onnxruntime(770MB) 등 ML 스택
- `tools/raganything-env/` (201 MB)
- 최근 30일 내 import/실행 기록 없음 → 격리 권장

## 즉시 확보 가능 공간: 약 15~18 GB

1. **백업 스테이징 2개 삭제** → 11 GB 즉시 확보 (NAS 검증 PASS 확인 후)
2. **megaparse-311 격리** → 6.5 GB 확보
3. **state.db 비활성 메시지 정리 + VACUUM** → 프로필당 30~40% 감소, 합계 2~3 GB 확보 예상

## 권장 후속 조치

### 즉시 (스크립트 수정 전)
```bash
# NAS 검증 로그 확인 후
rm /home/fred9303/.hermes/backups/staging/hermes_full_20261102_030001.tar.gz
rm /home/fred9303/.hermes/backups/staging/hermes_full_20261103_033001.tar.gz

# megaparse-311 격리
mv /home/fred9303/.hermes/tools/megaparse-311 /home/fred9303/.hermes/runtime/quarantine/unused_venvs/
```

### 단기 (스크립트 수정)
1. `nas_backup_3day.sh` 수정: NAS 3-2-1 검증 통과 시 로컬 스테이징 즉시 삭제
2. `state_db_retention.py` 크론 등록 (주 1회) + 별도 VACUUM 스크립트 크론 등록
3. `tools/` 대형 venv 주기적 탐지 스크립트 추가

### 중기
- 백업 전략 재검토: 일일 5.5GB 풀백업 대신 증분 백업 확대
- state.db 메시지 압축 정책 개선 (오래된 세션 자동 compact)
- megaparse 기능이 필요하면 경량화된 별도 venv 구성