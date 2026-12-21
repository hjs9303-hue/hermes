#!/usr/bin/env python3
"""진행중/<에이전트>/ 빈 폴더 정리 (261218-10040).

빈 폴더는 티켓 0건인데 '진행중 폴더 수'를 부풀려 회수·집계를 흔든다.
queue_board.py 는 core 파일(읽기 전용)이라 건드리지 않고, 이 스크립트가
진행중/ 바로 아래에서 **완전히 빈**(파일·하위폴더 0개) 폴더만 골라 지운다.
claim 은 목적지 폴더를 mkdir(exist_ok=True)로 다시 만들므로 지워도 안전하다.
README.md 를 넣는 방식은 쓰지 않는다 — active_files() 가 진행중/<who>/*.md 를
티켓으로 파싱하므로 README.md 가 가짜 티켓 1건으로 집계된다.

사용: python3 queue_board_prune_empty.py [--root DIR] [--min-age-min 30] [--dry-run]
"""
import argparse
import time
from pathlib import Path

DEFAULT_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
# 역할 폴더·백업 폴더는 빈 채로 남아 있는 게 정상이라 건드리지 않는다.
KEEP = {"_티켓백업", "조율팀", "총괄팀"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--min-age-min", type=float, default=30.0,
                    help="폴더 mtime 이 이만큼 지난 것만 지운다(방금 만든 선점 폴더 보호)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    import math
    if not math.isfinite(a.min_age_min) or a.min_age_min < 0:
        ap.error("--min-age-min은 0 이상의 숫자여야 합니다")
    base = Path(a.root) / "진행중"
    if not base.is_dir():
        print(f"[error] {base} 없음")
        return 2
    now = time.time()
    empty, kept_young, kept_name, removed, failed, kept_future, kept_link = [], [], [], [], [], [], []  # 261220-1466
    for d in sorted(base.iterdir()):
        if d.is_symlink():  # 261220-1466: 링크 대상은 빈 폴더 정리의 대상이 아니다
            kept_link.append(d.name)
            continue
        if not d.is_dir():
            continue
        if d.name in KEEP:
            kept_name.append(d.name)
            continue
        try:
            entries = list(d.iterdir())
            if entries:
                continue
            age_min = (now - d.stat().st_mtime) / 60.0
        except OSError as e:  # 261220-1466: 읽다 사라져도 전체가 죽지 않게
            failed.append((d.name, str(e)))
            continue
        if age_min < 0:  # 261220-1466: 미래 시각은 음수 나이로 숨기지 않고 알린다
            kept_future.append(f"{d.name}({-age_min:.0f}분 미래)")
            continue
        if age_min < a.min_age_min:
            kept_young.append(f"{d.name}({age_min:.0f}분)")
            continue
        empty.append((d, age_min))
    print(f"빈 폴더 {len(empty)}개 · 최근생성 보류 {len(kept_young)}개 · 이름보호 {len(kept_name)}개")
    for d, age in empty:
        if a.dry_run:
            print(f"  [미리보기] rmdir 진행중/{d.name} (빈 폴더, {age:.0f}분 경과)")
            continue
        try:
            d.rmdir()
            removed.append(d.name)
            print(f"  [정리] 진행중/{d.name} 삭제 (빈 폴더, {age:.0f}분 경과)")
        except OSError as e:
            failed.append((d.name, str(e)))
            print(f"  [실패] 진행중/{d.name}: {e}")
    if kept_young:
        print("  · 최근 생성이라 남김: " + ", ".join(kept_young))
    if kept_name:
        print("  · 역할 폴더라 남김: " + ", ".join(kept_name))
    if kept_future:
        print("  · 미래 시각이라 남김(확인 필요): " + ", ".join(kept_future))
    if kept_link:
        print("  · 심볼릭 링크라 남김: " + ", ".join(kept_link))
    print(f"결과: 삭제 {len(removed)}건 · 실패 {len(failed)}건 · {'미리보기' if a.dry_run else '실행'}")
    return 1 if failed else 0  # 261220-1466: 실패를 성공으로 위장하지 않는다


if __name__ == "__main__":
    raise SystemExit(main())
