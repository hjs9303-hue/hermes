#!/usr/bin/env python3
"""dia_compare.py — 다이아 그림 원본 이미지 ↔ 추출 데이터(shif_dia.json) 대조 도구.

261215-156 결과 검수용. 읽기만 한다(원본 이미지·JSON 모두 건드리지 않음).

쓰임:
  python3 dia_compare.py                 전체 요약(세션별 장수·빈값·문항)
  python3 dia_compare.py weekday 6       그 한 장의 추출값과 이미지 경로
  python3 dia_compare.py --json weekday 6
  python3 dia_compare.py --check          티켓에 적힌 확인값 3개를 그대로 대조
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DASH = Path.home() / ".hermes/services/runtime/dashboard"
DATA = DASH / "shift_dia.json"
IMG = DASH / "shift_img"

# 티켓(261215-156)에 적힌 확인용 기대값 (지우님 화면에서 옮긴 값)
EXPECT = {
    "gwangan-weekday-6": {
        "legs": [
            ("19:14:05", "2255", "19:29:30"),
            ("19:55:30", "2280", "19:40:00"),
            ("20:13:05", "2275", "20:28:30"),
            ("21:49:55", "2298", "20:36:00"),
            ("05:39:00", "2606", "05:25:45"),
            ("05:45:00", "2011", "07:12:00"),
            ("07:35:00", "2030", "07:19:30"),
        ],
        "summary": {"영업": "122.8", "계": "122.8", "운전": "04:28:30",
                    "준비": "02:30:00", "대기": "03:00:00", "합계": "09:58:30"},
    },
    "gwangan-holiday-2": {
        "legs": [
            ("21:42:10", "2253", "21:57:35"),
            ("22:22:30", "2274", "22:07:00"),
            ("22:41:40", "2267", "22:57:05"),
            ("00:42:25", "2452", "23:11:00"),
            ("06:03:00", "2015", "07:30:00"),
            ("07:58:00", "2040", "07:42:30"),
        ],
        "summary": {"합계": "10:05:30"},
    },
}


def load():
    return json.loads(DATA.read_text(encoding="utf-8"))


def summary(d):
    # 261220-318: 깨진 다이아 모양은 그 칸만 빈값으로 보고 대조 전체를 죽이지 않는다
    out = []
    if not isinstance(d, dict):
        return out
    for st, sess_map in d.items():
        if not isinstance(sess_map, dict):
            continue
        for sess, items in sess_map.items():
            if not isinstance(items, dict):
                continue
            empty = sum(1 for v in items.values() if not v)
            noneg = sum(1 for v in items.values()
                        if isinstance(v, dict) and v and not v.get("legs"))
            out.append((st, sess, len(items), empty, noneg))
    return out


def find_image(st, sess, num):
    """원본 이미지 경로 후보 (webp 로 시작)."""
    try:
        n = int(num)
    except (TypeError, ValueError):
        return None
    pref = "" if st == "gwangan" else str(st) + "_"
    for ext in ("webp", "jpg"):
        p = IMG / f"{pref}{sess}_{n:02d}.{ext}"
        if p.exists():
            return p
    return None


def _entry(st, sess, num, d):
    if not isinstance(d, dict):
        return {}
    sess_map = d.get(st)
    if not isinstance(sess_map, dict):
        return {}
    items = sess_map.get(sess)
    if not isinstance(items, dict):
        return {}
    v = items.get(str(num))
    return v if isinstance(v, dict) else {}


def line_of(st, sess, num, d):
    v = _entry(st, sess, num, d)
    if not v:
        return f"[{st} {sess} {num}] 없음"
    raw_legs = v.get("legs") if isinstance(v.get("legs"), list) else []
    leg_items = [l for l in raw_legs if isinstance(l, dict)]
    legs = "  ".join(f"{l.get('dep')}→{l.get('arr')} ({l.get('train')})"
                     f"{'*' if l.get('board') else ''}" for l in leg_items)
    img = find_image(st, sess, num)
    return (f"[{st} {sess} {num}] {v.get('title')}  legs={len(leg_items)}\n"
            f"  {legs}\n"
            f"  summary={json.dumps(v.get('summary'), ensure_ascii=False)}\n"
            f"  marks={json.dumps(v.get('marks'), ensure_ascii=False)}\n"
            f"  이미지: {img or '(없음)'}")


def _legkey(dep, train, arr):
    """티켓에 적힌 순서가 항목마다 뒤섞여 있어(출발/열차/도착 또는 도착/열차/출발)
    순서와 무관하게 '열차번호 + 두 시각(순서 무시)' 로 맞춘다."""
    return (str(train), tuple(sorted((str(dep), str(arr)))))


def check(d):
    """티켓 확인값과 실데이터를 비교."""
    rows = []
    for key, exp in EXPECT.items():
        st, sess, num = key.split("-")
        got = _entry(st, sess, num, d)
        raw_legs = got.get("legs") if isinstance(got.get("legs"), list) else []
        gl = [(l.get("dep"), l.get("train"), l.get("arr"))
              for l in raw_legs if isinstance(l, dict)]
        e_keys = sorted(_legkey(*x) for x in exp["legs"])
        g_keys = sorted(_legkey(*x) for x in gl)
        rows.append((key, "legs", len(exp["legs"]), len(gl), e_keys == g_keys,
                     "" if e_keys == g_keys else f"\n      기대={e_keys}\n      실제={g_keys}"))
        gs = got.get("summary") if isinstance(got.get("summary"), dict) else {}
        for k, v in exp["summary"].items():
            rows.append((key, f"summary.{k}", v, gs.get(k), str(gs.get(k)) == str(v), ""))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("station", nargs="?", default="gwangan")
    ap.add_argument("session", nargs="?", default="weekday")
    ap.add_argument("num", nargs="?", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()

    if not DATA.exists():
        print("추출 데이터가 없어요:", DATA)
        return 2
    try:
        d = load()
    except Exception as e:
        print("추출 데이터를 읽을 수 없어요:", type(e).__name__, str(e)[:120])
        return 2
    if a.check:
        ok = 0
        for key, what, exp, got, same, extra in check(d):
            ok += bool(same)
            print(("OK  " if same else "DIFF") + f" {key} {what}: 기대 {exp} / 실제 {got}{extra}")
        print(f"\n{ok}/{len(check(d))} 일치")
        return 0 if ok == len(check(d)) else 1
    if a.num is not None:
        entry = _entry(a.station, a.session, a.num, d)
        if a.json:
            print(json.dumps(entry or None, ensure_ascii=False, indent=1))
        else:
            print(line_of(a.station, a.session, a.num, d))
        # 261220-1027: 없는 역·세션·번호를 없음이라고만 찍고 성공으로 숨기지 않는다
        return 0 if entry else 1
    print("== 세션별 장수 (역·구분·키수·빈값·legs없음)")
    for row in summary(d):
        print("  %-7s %-8s 키 %2d  빈값 %d  legs없음 %d" % row)
    print("\n== 사용법: python3 dia_compare.py weekday 6 / --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
