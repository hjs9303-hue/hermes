---
name: archive-with-refcheck
description: 스크립트나 문서를 아카이브로 무삭제 이동하기 전에 코드·타이머·crontab 역참조를 먼저 스캔해 telegram_alert.py 오이동 같은 사고를 막는 공용 스킬.
---

# archive-with-refcheck (역참조 확인 후 무삭제 격리)

## 언제 쓰나
- `scripts/*.py`, 하위 폴더, 구형 자산 등을 `~/.hermes/archive/`로 이동/정리할 때.

## 필수 순서
1. **삭제 금지**: 항상 `~/.hermes/archive/<분류>_YYYY-MM-DD/`로 무삭제 이동.
2. **이동 전 역참조 스캔**:
   - `~/.hermes/scripts/`, `zr_modules/`, `shared/lib/` 내 파일명 참조 grep
   - 활성 `systemd --user` 유닛 `ExecStart` 및 `crontab -l` 내 참조 확인
3. **참조가 1건이라도 있으면 이동 보류** (예외: 먼저 허브 흡수 + `# [ABSORBED_...]` 주석 전환 후).
4. **이동 후 확인**: `zero_routines.py --only=r62` 실행으로 `역참조 0 · 깨진크론 0` 실측 확인.

## 연계 검수 (runtime-verify-no-silent-fail)
- 아카이브 이동 후 `r62`(역참조 0건)와 `r65`(필수 스킬 전수 OK) 실전 `rc=0`을 확인한 뒤 완료 보고한다.
