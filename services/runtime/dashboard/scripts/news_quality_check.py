#!/usr/bin/env python3
"""뉴스 품질 숫자 네 가지를 매일 같은 방식으로 세어 기록한다.

미분류 비율, 중복 비율, 요약 있는 비율, 조회 실패 수를
대시보드 뉴스 목록에서 직접 세어 한 줄 기록으로 쌓는다.
"""
import datetime
import json
import pathlib
import sys
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8082"
LOG = pathlib.Path(__file__).resolve().parent.parent / "data" / "news_quality_log.jsonl"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as resp:
        return json.load(resp)


def main():
    failures = []
    items = []
    stats = {}
    cursor = None
    snapshot = None
    for _ in range(20):
        query = {"scope": "all", "sort": "latest"}
        if cursor:
            query["cursor"] = cursor
        if snapshot:
            query["snapshot"] = snapshot
        try:
            page = get("/api/news/feed?" + urllib.parse.urlencode(query))
        except Exception:
            failures.append("뉴스 전체 목록")
            break
        if not isinstance(page, dict):
            failures.append("뉴스 전체 목록 모양")
            break
        items.extend(it for it in (page.get("items") or []) if isinstance(it, dict))
        stats = page.get("stats") or stats
        snapshot = page.get("snapshot") or snapshot
        cursor = page.get("next_cursor")
        if not cursor:
            break

    key_items = []
    try:
        key_items = get("/api/news/feed?scope=key&sort=importance").get("items") or []
    except Exception:
        failures.append("주요 뉴스 목록")

    snapshot_items = []
    try:
        snap = get("/api/home/snapshot")
        snapshot_items = (snap.get("news_feed") or {}).get("items") or []
    except Exception:
        failures.append("첫 화면 저장 자료")

    total = len(items)
    unclassified = sum(1 for it in items if it.get("sector_label") == "미분류·기타")
    with_summary = sum(1 for it in items if (it.get("summary") or "").strip())
    collected = stats.get("collected") or total
    duplicates = max(collected - total, 0)

    record = {
        "기록시각": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "수집": collected,
        "화면항목": total,
        "미분류": unclassified,
        "미분류비율": round(unclassified / total, 3) if total else None,
        "중복으로접힌건수": duplicates,
        "중복비율": round(duplicates / collected, 3) if collected else None,
        "요약있는항목": with_summary,
        "요약비율": round(with_summary / total, 3) if total else None,
        "주요후보": len(key_items),
        "첫화면주요뉴스": len(snapshot_items),
        "조회실패수": len(failures),
        "조회실패": failures,
    }
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(
        "수집 {수집}건, 화면 {화면항목}건, 미분류 {미분류}건, "
        "중복으로 접힌 {중복으로접힌건수}건, 요약 {요약있는항목}건, "
        "주요 후보 {주요후보}건, 첫 화면 주요 뉴스 {첫화면주요뉴스}건, "
        "조회 실패 {조회실패수}건".format(**record)
    )
    # 261220-1279: 조회실패·빈목록을 기록만 하고 성공으로 숨기지 않는다
    return 1 if failures or total == 0 else 0


if __name__ == "__main__":
    _args = sys.argv[1:]
    _usage = "사용법: news_quality_check.py  (무인자만 뉴스 품질점검 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    raise SystemExit(main())
