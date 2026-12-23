#!/usr/bin/env python3
"""Hermes Safe Update - 자동 업데이트 워크플로우."""

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"실행: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout.rstrip())
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    if check and result.returncode != 0:
        sys.exit(result.returncode)
    return result


def backup_branch() -> str:
    name = f"backup-{datetime.now().strftime('%Y%m%d_%H%M')}"
    run(["git", "branch", name])
    return name


def stash_changes() -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    # 이미 stash가 있는지 확인
    existing = run(["git", "stash", "list"], check=False)
    count = len([l for l in existing.stdout.splitlines() if l.strip()])
    suffix = f"-{count + 1}" if count > 0 else ""
    msg = f"pre-update-{ts}{suffix}"
    run(["git", "stash", "push", "-m", msg])
    return msg


def verify_tests(skip: bool) -> bool:
    if skip:
        print("테스트 생략 (--skip-tests)")
        return True
    result = run(["pytest", "tests/", "-x"], check=False)
    return result.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes Safe Update")
    parser.add_argument("--rebase", action="store_true", help="merge 대신 rebase 사용")
    parser.add_argument("--skip-tests", action="store_true", help="테스트 생략")
    args = parser.parse_args()

    repo = Path.home() / ".hermes" / "hermes-agent"
    if not (repo / ".git").exists():
        print(f"오류: {repo}가 git 저장소가 아닙니다.", file=sys.stderr)
        return 1

    import os
    os.chdir(repo)

    print("=== Hermes Safe Update ===")

    # 1. 사전 점검
    print("\n[1/5] 사전 점검")
    run(["git", "status", "--short"], check=False)
    run(["git", "diff", "--stat"], check=False)

    # 2. 백업 브랜치
    print("\n[2/5] 백업 브랜치 생성")
    branch = backup_branch()
    print(f"백업 브랜치: {branch}")

    # 3. stash
    print("\n[3/5] 로컬 변경 보관")
    msg = stash_changes()
    print(f"stash 메시지: {msg}")

    # 4. 업데이트
    print("\n[4/5] 업스트림 동기화")
    run(["git", "fetch", "origin"])

    if args.rebase:
        run(["git", "rebase", "origin/main"])
    else:
        run(["git", "merge", "origin/main"])

    # 5. 검증
    print("\n[5/5] 테스트 검증")
    if verify_tests(args.skip_tests):
        print("업데이트 완료.")
    else:
        print("테스트 실패. 롤백: git reset --hard", branch, file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
