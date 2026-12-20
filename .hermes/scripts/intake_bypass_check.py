#!/usr/bin/env python3
"""대기/ 우회 검사 (261214-49).

티켓을 만드는 코드가 `queue_board.py add` 를 거치지 않고 대기 폴더에 .md 를
직접 쓰면, 상한(80건)·출처별 하루 상한·거름망(중복·없는 파일)이 통째로 빠진다.
이 검사는 그런 티켓을 찾아 알린다.

판별: queue_board add 가 남기는 표식 `queue_board: 티켓 생성` 이 없는 .md.
`--since` 이전에 만든 티켓은 옛 방식이라 알리지 않고 개수만 센다.
읽기 전용이다. 파일을 옮기거나 지우지 않는다.

사용: python3 intake_bypass_check.py [--root PATH] [--since YYYY-MM-DD] [--event] [--quiet]
종료코드: 0 새 우회 없음, 2 새 우회 있음
"""
import argparse, json, pathlib, re, sys

MARK = "queue_board: 티켓 생성"
DEFAULT_ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
STATE = pathlib.Path("/home/fred9303/.hermes/state/intake_bypass_seen.json")


def created_of(txt):
    # 261220-927: 일괄생성 티켓은 created_at: 표기라 created:만 보면 옛것으로 분류돼 우회 감지를 놓쳤다
    m = re.search(r'(?m)^created(?:_at)?:\s*"?([0-9]{4}-[0-9]{2}-[0-9]{2})', txt)
    return m.group(1) if m else ""


def scan(root, since):
    wait = pathlib.Path(root) / "대기"
    if not wait.is_dir():
        return [], []
    new, legacy = [], []
    for p in sorted(wait.glob("*.md")):
        if ".bak" in p.name:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if MARK in txt:
            continue
        c = created_of(txt)
        (new if (c and c >= since) else legacy).append(p.name)
    return new, legacy


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--since", default="2026-12-14")
    ap.add_argument("--event", action="store_true", help="새 우회가 있으면 조율팀에 알린다")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    new, legacy = scan(a.root, a.since)
    if new:
        print("[우회 의심] %s 이후 queue_board add 표식 없는 대기 티켓 %d건: %s"
              % (a.since, len(new), ", ".join(new[:8])))
    elif not a.quiet:
        print("[우회 없음] 새 대기 티켓은 모두 queue_board add 표식을 갖고 있습니다")
    if legacy and not a.quiet:
        print("[참고] 옛 방식(%s 이전) 티켓 %d건 — 조치 대상 아님" % (a.since, len(legacy)))

    if a.event and new:
        try:
            seen = set(json.loads(STATE.read_text(encoding="utf-8")).get("seen", []))
        except Exception:
            seen = set()
        fresh = [n for n in new if n not in seen]
        if fresh:
            try:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
                import queue_board as qb
                qb.post_event({"source": "intake_bypass_check", "to": "조율팀",
                               "task": "대기 폴더 우회 생성 감지",
                               "status": "blocked",
                               "summary": "queue_board add 를 거치지 않은 새 티켓 %d건: %s"
                                          % (len(fresh), ", ".join(fresh[:5]))})
            except Exception as e:
                print("[경고] 이벤트 못 보냄: %s" % e)
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({"seen": sorted(seen | set(fresh))},
                                        ensure_ascii=False), encoding="utf-8")
    return 2 if new else 0


if __name__ == "__main__":
    sys.exit(main())
