#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""유튜브 교재 색인(news-pipe/yt_index.json)을 대시보드 화면용 yt_index.js 로 옮긴다.

- 원본: /home/fred9303/news-pipe/yt_index.json (261217-9995 1단계 산출물)
- 출력: 같은 폴더의 yt_index.js  ->  window.YT_INDEX = {...};
- 원본이 없거나 읽지 못하면 window.YT_INDEX = null; 을 쓰고 화면은 "아직 색인 없음"을 보여 준다.
- 화면에 내부 파일 경로를 내보내지 않도록 textbook_path 는 빼고 싣는다.
사용: python3 ~/.hermes/services/runtime/dashboard/yt_index.py
"""
import datetime
import json
import os
import sys

SRC = "/home/fred9303/news-pipe/yt_index.json"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "yt_index.js")

KEEP_KEYS = ("video_id", "title", "channel", "duration", "created_at",
             "verify_status", "classification", "archived")


def build_payload(data):
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None, None
    items = []
    for it in data["items"]:
        if not isinstance(it, dict):
            continue
        items.append({k: it.get(k) for k in KEEP_KEYS})
    slim = {
        "generated_at": data.get("generated_at", ""),
        "count": len(items),
        "count_live": sum(1 for i in items if not i.get("archived")),
        "count_archived": sum(1 for i in items if i.get("archived")),
        "items": items,
    }
    return slim, items


def main():
    data = None
    err = ""
    try:
        with open(SRC, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        err = "원본 없음"
    except Exception as e:  # noqa: BLE001
        err = "읽기 실패: %s" % e

    slim, items = build_payload(data)
    if slim is not None and items:
        payload = ("/* 유튜브 교재 색인 - %s 에 yt_index.py 가 생성 */\n" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                   + "window.YT_INDEX = " + json.dumps(slim, ensure_ascii=False, separators=(",", ":")) + ";\n")
        summary = "items=%d generated_at=%s" % (len(items), slim.get("generated_at", ""))
    else:
        payload = "/* 유튜브 교재 색인 없음 - yt_index.py */\nwindow.YT_INDEX = null;\n"
        summary = "items=0 (%s)" % (err or "원본에 items 없음")

    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(payload)
    os.replace(tmp, OUT)
    print("WROTE %s %s (%d bytes)" % (OUT, summary, len(payload.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
