#!/usr/bin/env python3
"""채널별 믿을 정도와 핵심 뉴스 알림 기록을 쌓는다.

수집 → 정제 → 판정 → 저장 → 화면 → 복기 흐름에서 복기 자리다.
같은 핵심 뉴스는 묶음 열쇠로 한 번만 알림 후보에 올린다.
실패하면 기록을 남기고 실패로 끝난다. 조용히 넘기지 않는다.
"""
import collections
import datetime
import json
import os
import pathlib
import sys
import tempfile
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8082"
DATA = pathlib.Path(__file__).resolve().parent.parent / "data"
TRUST = DATA / "news_channel_trust.json"
LOG = DATA / "news_channel_trust_log.jsonl"
LEDGER = DATA / "news_alert_ledger.json"
PIPELINE_FEED = DATA.parent / "news_feed.json"  # newspipe 정본(261220-905)


def _write_json_atomic(path: pathlib.Path, payload) -> None:
    """임시 파일에 먼저 쓰고 교체해 부분 덮기·깨진 파일 남김을 막는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as resp:
        return json.load(resp)


def fetch_all():
    items, cursor, snapshot, stats = [], None, None, {}
    for _ in range(20):
        q = {"scope": "all", "sort": "latest"}
        if cursor:
            q["cursor"] = cursor
        if snapshot:
            q["snapshot"] = snapshot
        page = get("/api/news/feed?" + urllib.parse.urlencode(q))
        if not isinstance(page, dict):
            raise ValueError("피드 응답이 객체가 아님")
        if page.get("error"):
            raise ValueError(str(page.get("error")))
        raw_items = page.get("items")
        if raw_items is not None and not isinstance(raw_items, list):
            raise ValueError("피드 items가 목록이 아님")
        items.extend(raw_items or [])
        stats = page.get("stats") or stats
        snapshot = page.get("snapshot") or snapshot
        cursor = page.get("next_cursor")
        if not cursor:
            break
    return items, stats


def trust_score(rows):
    n = len(rows)
    if not n:
        return 50.0
    important = sum(1 for r in rows if r.get("important")) / n
    duplicate = sum(1 for r in rows if (r.get("duplicate_count") or 1) > 1) / n
    unclassified = sum(1 for r in rows if r.get("sector_label") == "미분류·기타") / n
    summary = sum(1 for r in rows if (r.get("summary") or "").strip()) / n
    raw = 50 + important * 40 - duplicate * 20 - unclassified * 20 + summary * 10
    shrunk = 50 + (raw - 50) * n / (n + 10)  # 표본이 적으면 가운데로 당긴다
    return round(max(5.0, min(95.0, shrunk)), 1)


def main():
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print("사용법: news_trust_check.py (인자 없음, 타이머 실행)")
        return 0
    if args:
        print(f"모르는 인자: {' '.join(args)}", file=sys.stderr)
        return 2
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        items, stats = fetch_all()
    except Exception as exc:
        DATA.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"기록시각": now, "실패": str(exc)[:200]}, ensure_ascii=False) + "\n")
        print("뉴스 목록 조회 실패:", exc)
        return 1

    if not items:
        # 2026-12-21 키링1 공장점검: 5434 원장(raw_messages) 수집이 멈추면 이 점검이 2분마다
        # 실패해 OnFailure 알림이 폭주했다(08:00~08:07 13회). 뉴스 정본은 261220-905 이후
        # newspipe(news_pipe_items -> news_feed.json)로 옮겨졌으므로, 원장이 비면
        # PIPELINE_FEED 로 넘어가 오늘 파이프라인 건수를 기록하고 정상 종료한다.
        # 깨짐·읽기 실패는 또렷이 실패(exit 1)로 알리고, 정상적인 빈 피드(0건)는 기존 기록을
        # 덮지 않으면서 실패 재시도 고리를 돌리지 않도록 정상 종료(exit 0)한다.
        DATA.mkdir(parents=True, exist_ok=True)
        try:
            pipe = json.loads(PIPELINE_FEED.read_text(encoding="utf-8"))
            if not isinstance(pipe, dict):
                raise ValueError("파이프라인 정본이 객체가 아님")
        except (OSError, ValueError) as exc:
            with LOG.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"기록시각": now, "원천": "pipeline", "실패": str(exc)[:200]},
                                    ensure_ascii=False) + "\n")
            print(f"파이프라인 정본 읽기 실패({exc}). 기존 기록은 덮지 않습니다.")
            return 1

        today = pipe.get("today") or 0
        n_items = len(pipe.get("items") or [])
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"기록시각": now, "원천": "pipeline", "원장항목": 0,
                                 "파이프라인오늘": today, "파이프라인목록": n_items},
                                ensure_ascii=False) + "\n")
        if today or n_items:
            print("5434 원장 0건 - 파이프라인 정본으로 대체(오늘 %s건, 목록 %s건). 기존 신뢰기록은 그대로 둡니다." % (today, n_items))
            return 0
        print("원장·파이프라인 모두 오늘 항목 0건. 기존 기록은 덮지 않고 정상 종료합니다.")
        return 0

    by_channel = collections.defaultdict(list)
    for it in items:
        by_channel[it.get("source") or "미확인"].append(it)

    channels = {}
    for source, rows in sorted(by_channel.items()):
        channels[source] = {
            "이름": rows[0].get("channel_name") or source,
            "건수": len(rows),
            "핵심": sum(1 for r in rows if r.get("important")),
            "중복묶음": sum(1 for r in rows if (r.get("duplicate_count") or 1) > 1),
            "미분류": sum(1 for r in rows if r.get("sector_label") == "미분류·기타"),
            "요약": sum(1 for r in rows if (r.get("summary") or "").strip()),
            "믿을정도": trust_score(rows),
        }

    ledger = {}
    if LEDGER.exists():
        try:
            ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
            if not isinstance(ledger, dict):
                raise ValueError("알림기록이 객체가 아님")
        except (OSError, ValueError) as exc:
            print(f"알림기록이 깨져 있어 덮지 않고 실패로 끝냅니다: {exc}")
            return 1
    new_alerts = []
    for it in items:
        if not it.get("important"):
            continue
        key = it.get("group_key") or str(it.get("id"))
        if key in ledger:
            continue
        ledger[key] = {"제목": it.get("title"), "채널": it.get("source"), "처음본시각": now}
        new_alerts.append(it.get("title"))

    DATA.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(TRUST, {"기록시각": now, "채널": channels})
    _write_json_atomic(LEDGER, ledger)
    record = {
        "기록시각": now,
        "수집": stats.get("collected"),
        "화면항목": len(items),
        "핵심후보": stats.get("important"),
        "중복묶음": stats.get("duplicate_groups"),
        "미분류": sum(1 for i in items if i.get("sector_label") == "미분류·기타"),
        "요약": sum(1 for i in items if (i.get("summary") or "").strip()),
        "새알림후보": len(new_alerts),
        "알림기록누적": len(ledger),
        "채널수": len(channels),
    }
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    print("수집 {수집}건, 화면 {화면항목}건, 핵심 {핵심후보}건, 중복묶음 {중복묶음}개, "
          "미분류 {미분류}건, 요약 {요약}건, 새 알림 후보 {새알림후보}건, 채널 {채널수}곳".format(**record))
    for source, c in sorted(channels.items(), key=lambda kv: -kv[1]["믿을정도"]):
        print(f"  {c['이름']} 믿을정도 {c['믿을정도']} (건수 {c['건수']}, 핵심 {c['핵심']}, 미분류 {c['미분류']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
