#!/usr/bin/env python3
"""부산교통공사 공식 열차시각표를 받아 JSON으로 뽑는다 (양방향). 2026-12-15 keyring_2.

사용: python3 tt_fetch.py <호선> <역번호> [--up]
  --up 이면 반대 방향(&updown=1).
출력: tt_<호선>_<역번호>[_up].json
"""
import re, json, sys, os, urllib.request

BASE = ("https://data.humetro.busan.kr/homepage/default/stationtime/page/view.do"
        "?menu_no=1001010301&s_ho={ho}&s_station={st}")


def fetch(ho, st, up=False):
    url = BASE.format(ho=ho, st=st) + ("&updown=1" if up else "")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def parse(html):
    i = html.find("timetable-detail")
    if i < 0:
        raise SystemExit("상세 시간표 표를 찾지 못했습니다")
    tbl = html[i:]
    j = tbl.find("</table>")
    tbl = tbl[:j if j > 0 else len(tbl)]

    m = re.search(r"<caption>.*?<span class=\"blind\">\s*(\S+)\s*역", tbl, re.S)
    station = m.group(1) if m else "?"

    days = ["평일", "토요일", "일/공휴일"]
    out = {d: {} for d in days}

    rows = re.findall(r"<tr>\s*<th scope=\"row\">\s*(\d+)\s*</th>(.*?)</tr>", tbl, re.S)
    for hour_s, rest in rows:
        hour = int(hour_s)
        cells = re.findall(r"<td>(.*?)</td>", rest, re.S)
        for di, cell in enumerate(cells):
            if di >= 3:
                break
            for sm in re.finditer(
                r'<span class="blind">\s*([^<]+?)\s*</span>\s*(\d{1,2})\s*<span class="blind">', cell
            ):
                dest = sm.group(1).strip()
                minute = int(sm.group(2))
                hhmm = "%02d:%02d" % (hour, minute)
                out[days[di]].setdefault(dest, []).append(hhmm)

    for d in out:
        for k in out[d]:
            out[d][k] = sorted(set(out[d][k]))
    return station, out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    up = "--up" in sys.argv
    ho = args[0] if len(args) > 0 else "1"
    st = args[1] if len(args) > 1 else "120"
    html = fetch(ho, st, up)
    station, data = parse(html)
    dests = sorted({k for d in data.values() for k in d})
    obj = {"station": station, "ho": int(ho), "station_no": st, "up": up,
           "dests": dests, "days": data}
    suffix = "_up" if up else ""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tt_%s_%s%s.json" % (ho, st, suffix))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print("saved", path, "| dests:", dests)
    for d in data:
        for k in data[d]:
            arr = data[d][k]
            print("  %s / %s : %d회 (%s ~ %s)" % (d, k, len(arr), arr[0], arr[-1]))


if __name__ == "__main__":
    main()
