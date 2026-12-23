#!/usr/bin/env python3
"""night_digest.py — 매일 05:30, 밤사이 N100 에이전트 결산 10줄 초안.

읽기 전용. 큐(완료/보류/진행중/대기) + events.jsonl + 시스템 지표만 보고
정확히 10줄짜리 경량 요약을 만들어 NAS 브리핑 폴더에 저장한다.
아무것도 삭제·이동하지 않는다.

Usage:
  python3 night_digest.py              # 생성 + 저장
  python3 night_digest.py --dry-run    # 화면 출력만
  python3 night_digest.py --since "2026-12-11 18:00"
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, deque
from datetime import datetime, timedelta
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
OUT_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/브리핑")
FALLBACK_DIR = Path.home() / ".hermes" / "reports" / "night_digest"
LOG_DIR = Path.home() / ".hermes" / "logs"


def window_start(now: datetime) -> datetime:
    """전날 18:00 ~ 지금. 낮에 돌려도 같은 규칙(가장 최근 18:00)을 쓴다."""
    base = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    return datetime(base.year, base.month, base.day, 18, 0)


def read_front(text: str) -> dict:
    meta = {}
    if not text.startswith("---"):
        return meta
    for line in text.split("---", 2)[1].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def ticket_files(folder: Path):
    if not folder.is_dir():
        return []
    return sorted([p for p in folder.glob("*.md") if p.is_file()], key=lambda p: p.stat().st_mtime)


def in_window(p: Path, start: datetime, end: datetime) -> bool:
    try:
        m = datetime.fromtimestamp(p.stat().st_mtime)
    except OSError:
        return False
    return start <= m <= end


def unescape(s: str) -> str:
    """이벤트 로그에 이중 인코딩된 \\uXXXX 표기를 한글로 되돌린다."""
    if "\\u" not in s:
        return s
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)


def short(title: str, n: int = 22) -> str:
    t = re.sub(r"\s+", " ", unescape(title)).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def collect(start: datetime, end: datetime) -> dict:
    d = {"errors": []}

    done = ticket_files(QUEUE / "완료")
    d["done_window"] = [p for p in done if in_window(p, start, end)]
    d["done_total"] = len(done)

    hold = ticket_files(QUEUE / "보류")
    d["hold"] = hold

    wait = ticket_files(QUEUE / "대기")
    d["wait"] = wait

    prog = []
    prog_root = QUEUE / "진행중"
    if prog_root.is_dir():
        for agent_dir in sorted(prog_root.iterdir()):
            if not agent_dir.is_dir():
                continue
            files = ticket_files(agent_dir)
            if files:
                prog.append((agent_dir.name, files))
    d["progress"] = prog

    # events.jsonl — 마지막 6000줄만 훑는다 (NAS 느림 대비)
    status_counts = Counter()
    fail_samples = []
    if EVENTS.is_file():
        try:
            with EVENTS.open("r", encoding="utf-8", errors="replace") as f:
                tail = deque(f, maxlen=6000)
            for line in tail:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = str(ev.get("ts", ""))
                try:
                    t = datetime.fromisoformat(ts)
                except ValueError:
                    continue
                if t.tzinfo is not None:
                    t = t.astimezone().replace(tzinfo=None)
                if not (start <= t <= end):
                    continue
                st = str(ev.get("status", ""))
                status_counts[st] += 1
                if st in ("block", "blocked", "warn", "error", "fail"):
                    fail_samples.append((st, str(ev.get("source", "")), short(str(ev.get("summary", ev.get("task", ""))), 34)))
        except OSError as e:
            d["errors"].append(f"events: {e}")
    d["status_counts"] = status_counts
    d["fail_samples"] = fail_samples[-3:]

    # 시스템 지표
    sys.path.insert(0, str(Path.home() / ".hermes" / "scripts"))
    os.environ.setdefault("HERMES_HOME", str(Path.home() / ".hermes"))
    sm, sv = None, None
    try:
        from system_status_snapshot import get_system_metrics  # type: ignore
        sm = get_system_metrics()
    except Exception as e:  # noqa: BLE001
        d["errors"].append(f"metrics: {e}")
    try:
        from system_status_snapshot import get_service_status  # type: ignore
        sv = get_service_status()
    except Exception as e:  # noqa: BLE001
        d["errors"].append(f"services: {e}")
    d["sys"] = sm
    d["svc"] = sv
    return d


def build_lines(d: dict, start: datetime, end: datetime) -> list:
    """정확히 10줄."""
    sm, sv = d.get("sys") or {}, d.get("svc") or {}
    sc = d.get("status_counts") or Counter()
    lines = []

    # 1 완료
    dw = d["done_window"]
    if dw:
        names = ", ".join(short(read_front(p.read_text(encoding="utf-8", errors="replace")).get("title", p.stem), 16) for p in dw[-3:])
        lines.append(f"완료 {len(dw)}건 — {names}" + (" 외" if len(dw) > 3 else ""))
    else:
        lines.append(f"완료 0건 — 밤사이 마감된 티켓 없음(누적 {d['done_total']}건)")

    # 2 완료 보고 상태
    done_ev = sc.get("done", 0)
    lines.append(f"완료 보고 이벤트 {done_ev}건 / 전체 이벤트 {sum(sc.values())}건")

    # 3 차단·경고
    blocked = sum(sc[s] for s in ("block", "blocked", "error", "fail"))
    warned = sc.get("warn", 0)
    if blocked or warned:
        parts = []
        if blocked:
            parts.append(f"차단·실패 {blocked}건")
        if warned:
            parts.append(f"경고 {warned}건")
        sample = d.get("fail_samples") or []
        if sample:
            head = sample[-1]
            parts[-1] += f"(최근 {head[1]}: {head[2]})"
        lines.append(" · ".join(parts))
    else:
        lines.append("차단·경고 0건 — 막힌 티켓 없음")

    # 4 보류
    lines.append(f"보류 {len(d['hold'])}건" + (f" — {', '.join(short(p.stem, 26) for p in d['hold'][:2])}" if d["hold"] else ""))

    # 5 진행중
    prog = d["progress"]
    if prog:
        who = ", ".join(f"{a}({len(f)}건)" for a, f in prog)
        lines.append(f"진행중 {sum(len(f) for _, f in prog)}건 — {who}")
    else:
        lines.append("진행중 0건 — 지금 붙잡고 있는 일꾼 없음")

    # 6 대기
    lines.append(f"대기 잔여 {len(d['wait'])}건")

    # 7 부하
    load = sm.get("load_1m", "?")
    cpu = sm.get("cpu_pct", "?")
    lines.append(f"시스템 부하 load1 {load} / CPU 환산 {cpu}%")

    # 8 메모리·디스크
    lines.append(f"메모리 {sm.get('mem_pct', '?')}% 사용 / 로컬 디스크 여유 {sm.get('disk_free_gb', '?')}GB")

    # 9 NAS
    if sm.get("nas_mounted"):
        lines.append(f"NAS 10TB 정상 — 여유 {sm.get('nas_free_tb', '?')}TB ({sm.get('nas_used_pct', '?')}% 사용)")
    else:
        lines.append("NAS 10TB ❌ 마운트 끊김 — 큐·백업 확인 필요")

    # 10 서비스·다음 행동
    failed_units = (sv or {}).get("failed_units") or []
    bots = f"봇 {(sv or {}).get('active_bots_count', '?')}/{(sv or {}).get('total_bots_count', '?')} 정상"
    if failed_units:
        lines.append(f"실패 서비스 {len(failed_units)}건({', '.join(failed_units[:3])}) · {bots} → 오늘 첫 일: 실패 유닛 재시작 확인")
    elif len(d["wait"]) > 0:
        lines.append(f"실패 서비스 0건 · {bots} → 오늘 첫 일: 대기 {len(d['wait'])}건 중 1건 선점")
    else:
        lines.append(f"실패 서비스 0건 · {bots} → 대기 큐 비었음, 새 지시 대기")

    if d.get("errors"):
        lines[-1] += f" (수집 경고 {len(d['errors'])}건)"
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--since", default="")
    args = ap.parse_args()

    now = datetime.now()
    start = datetime.fromisoformat(args.since) if args.since else window_start(now)
    d = collect(start, now)
    lines = build_lines(d, start, now)

    header = f"[밤사이 결산] {start:%m-%d %H:%M} ~ {now:%m-%d %H:%M}"
    body = "\n".join(f"{i}. {ln}" for i, ln in enumerate(lines, 1))
    text = f"{header}\n{body}\n"

    print(text)

    if args.dry_run:
        return 0

    out_dir = OUT_DIR if OUT_DIR.parent.parent.is_dir() else FALLBACK_DIR
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        out_dir = FALLBACK_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{now:%Y-%m-%d}_밤사이결산.txt"
    out.write_text(text, encoding="utf-8")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / "night_digest.log").open("a", encoding="utf-8") as f:
        f.write(f"{now:%Y-%m-%d %H:%M:%S} saved={out} lines={len(lines)} errors={len(d.get('errors', []))}\n")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
