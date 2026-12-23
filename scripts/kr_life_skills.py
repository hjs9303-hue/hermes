#!/usr/bin/env python3
"""한국 생활 스킬 1차 묶음 통합 조회 도구 (티켓 261217-87).

날씨·미세먼지, 한국 법령 검색, 공휴일 달력, 한국어 맞춤법, 네이버 뉴스 5종을
API 키·로그인·개인정보 없이 조회 전용으로 실행한다.
숫자와 날짜는 출처·기준일과 함께 출력하며, 확인되지 않은 값은 '미확인'으로 표시한다.
"""
import argparse
import datetime
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
KST = datetime.timezone(datetime.timedelta(hours=9))

CITY_COORDS = {
    "서울": (37.5665, 126.9780, "서울특별시"),
    "부산": (35.1796, 129.0756, "부산광역시"),
    "대구": (35.8714, 128.6014, "대구광역시"),
    "인천": (37.4563, 126.7052, "인천광역시"),
    "광주": (35.1595, 126.8526, "광주광역시"),
    "대전": (36.3504, 127.3845, "대전광역시"),
    "울산": (35.5384, 129.3114, "울산광역시"),
    "세종": (36.4800, 127.2890, "세종특별자치시"),
    "수원": (37.2636, 127.0286, "경기도 수원시"),
    "창원": (35.2280, 128.6811, "경상남도 창원시"),
    "제주": (33.4996, 126.5312, "제주특별자치도"),
    "해운대": (35.1631, 129.1635, "부산 해운대구"),
    "기장": (35.2446, 129.2223, "부산 기장군"),
    "노포": (35.2838, 129.0948, "부산 금정구 노포동"),
    "서면": (35.1578, 129.0591, "부산 부산진구 서면"),
}

WMO_KO = {
    0: "맑음",
    1: "대체로 맑음",
    2: "구름 조금",
    3: "흐림",
    45: "안개",
    48: "서리 안개",
    51: "약한 이슬비",
    53: "이슬비",
    55: "강한 이슬비",
    61: "약한 비",
    63: "비",
    65: "강한 비",
    71: "약한 눈",
    73: "눈",
    75: "강한 눈",
    80: "약한 소나기",
    81: "소나기",
    82: "강한 소나기",
    95: "뇌우",
}

WEEKDAY_KO = ["월", "화", "수", "목", "금", "토", "일"]


def now_kst_str():
    return datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")


def fetch_text(url, data=None, timeout=12):
    headers = {"User-Agent": UA}
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    for attempt in range(2):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt == 0:
                time.sleep(1.5)
                continue
            raise


def pm10_grade(val):
    if val is None:
        return "미확인"
    if val <= 30:
        return "좋음"
    if val <= 80:
        return "보통"
    if val <= 150:
        return "나쁨"
    return "매우나쁨"


def pm25_grade(val):
    if val is None:
        return "미확인"
    if val <= 15:
        return "좋음"
    if val <= 35:
        return "보통"
    if val <= 75:
        return "나쁨"
    return "매우나쁨"


def resolve_coords(place):
    key = place.strip()
    if key in CITY_COORDS:
        return CITY_COORDS[key]
    q = urllib.parse.quote(key)
    url = f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=ko&countryCode=KR"
    raw = json.loads(fetch_text(url))
    results = raw.get("results") or []
    if not results:
        return None
    r = results[0]
    label = r.get("name") or key
    admin = r.get("admin1") or ""
    full = f"{admin} {label}".strip() if admin and admin != label else label
    return (r["latitude"], r["longitude"], full)


def cmd_weather(args):
    coords = resolve_coords(args.place)
    if not coords:
        print(f"지역 '{args.place}' 좌표를 찾지 못했습니다(미확인).")
        return 1
    lat, lon, label = coords
    w_url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
        "&timezone=Asia%2FSeoul&forecast_days=2"
    )
    a_url = (
        f"https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}"
        "&current=pm10,pm2_5&timezone=Asia%2FSeoul"
    )
    w = json.loads(fetch_text(w_url))
    a = json.loads(fetch_text(a_url))
    cur = w.get("current") or {}
    daily = w.get("daily") or {}
    air = a.get("current") or {}

    wcode = cur.get("weather_code")
    wdesc = WMO_KO.get(wcode, f"코드 {wcode}" if wcode is not None else "미확인")
    temp = cur.get("temperature_2m")
    hum = cur.get("relative_humidity_2m")
    rain = cur.get("precipitation")
    wind = cur.get("wind_speed_10m")
    pm10 = air.get("pm10")
    pm25 = air.get("pm2_5")

    tmin = (daily.get("temperature_2m_min") or [None])[0]
    tmax = (daily.get("temperature_2m_max") or [None])[0]
    rprob = (daily.get("precipitation_probability_max") or [None])[0]
    t_date = (daily.get("time") or ["미확인"])[0]

    print(f"[날씨·미세먼지] {label}")
    print(f"- 현재 상태: {wdesc}, 기온 {temp if temp is not None else '미확인'}°C, 습도 {hum if hum is not None else '미확인'}%, 강수 {rain if rain is not None else '미확인'}mm, 풍속 {wind if wind is not None else '미확인'}km/h")
    print(f"- 오늘({t_date}) 예보: 최저 {tmin if tmin is not None else '미확인'}°C / 최고 {tmax if tmax is not None else '미확인'}°C, 강수확률 최대 {rprob if rprob is not None else '미확인'}%")
    print(f"- 미세먼지: PM10 {pm10 if pm10 is not None else '미확인'}㎍/㎥({pm10_grade(pm10)}), PM2.5 {pm25 if pm25 is not None else '미확인'}㎍/㎥({pm25_grade(pm25)})")
    print(f"- 기준시각: 날씨 {cur.get('time', '미확인')} / 대기질 {air.get('time', '미확인')} (조회 {now_kst_str()})")
    print(f"- 출처: Open-Meteo Forecast API & Air Quality API (위도 {lat}, 경도 {lon})")
    return 0


def cmd_law(args):
    law_name = args.name.strip()
    enc = urllib.parse.quote(f"법령/{law_name}")
    page_url = f"https://www.law.go.kr/{enc}"
    body = fetch_text(page_url)

    lsi_m = re.search(r'lsiSeq[=:"\'\s]+(\d+)', body)
    if not lsi_m:
        print(f"[한국 법령 검색] '{law_name}' 법령 번호(lsiSeq)를 찾지 못했습니다(미확인).")
        print(f"- 출처: {page_url} (조회 {now_kst_str()})")
        return 1
    lsi_seq = lsi_m.group(1)

    p_url = f"https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq={lsi_seq}"
    p_body = fetch_text(p_url)
    lsid_m = re.search(r'id="lsId"[^>]*value="([^"]+)"', p_body)
    efyd_m = re.search(r"efYd\s*=\s*'(\d{8})'", p_body)
    meta_m = re.search(r"\[시행\s*([^\]]+)\]\s*\[([^\]]+)\]", p_body)

    ef_date = meta_m.group(1).strip() if meta_m else "미확인"
    law_meta = meta_m.group(2).strip() if meta_m else "미확인"
    ls_id = lsid_m.group(1) if lsid_m else ""
    ef_yd = efyd_m.group(1) if efyd_m else ""

    article_label = args.article.strip() if args.article else "제1조"
    article_text = "미확인"
    if ls_id and ef_yd:
        r_url = (
            f"https://www.law.go.kr/LSW/lsInfoR.do?lsiSeq={lsi_seq}&efYd={ef_yd}"
            f"&chrClsCd=010202&lsId={ls_id}&ancYnChk=0&urlMode=lsInfoR&viewCls=lsInfoR"
        )
        r_body = fetch_text(r_url)
        plain = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", r_body)))
        pat = re.escape(article_label) + r"(?:\([^)]*\))?\s+.*?(?=제\d+조(?:의\d+)?\(|$)"
        m = re.search(pat, plain)
        if m:
            article_text = m.group(0).strip()
            if len(article_text) > 350:
                article_text = article_text[:350].rstrip() + "..."

    print(f"[한국 법령 검색] {law_name}")
    print(f"- 시행일: {ef_date}")
    print(f"- 공포·개정 정보: {law_meta}")
    print(f"- {article_label} 요약: {article_text}")
    print(f"- 기준시각: 조회 {now_kst_str()} (lsiSeq={lsi_seq})")
    print(f"- 출처: 국가법령정보센터 ({page_url})")
    return 0


def cmd_holiday(args):
    year = args.year
    url = f"https://date.nager.at/api/v3/PublicHolidays/{year}/KR"
    items = json.loads(fetch_text(url))
    today_str = datetime.datetime.now(KST).strftime("%Y-%m-%d")

    filtered = []
    for it in items:
        d = it.get("date", "")
        if args.month:
            try:
                if int(d.split("-")[1]) != args.month:
                    continue
            except Exception:
                continue
        if args.upcoming and d < today_str:
            continue
        filtered.append(it)

    filtered.sort(key=lambda x: x.get("date", ""))
    scope = f"{year}년"
    if args.month:
        scope += f" {args.month}월"
    if args.upcoming:
        scope += f" ({today_str} 이후)"

    print(f"[공휴일 달력] 대한민국 {scope} 공휴일 ({len(filtered)}건)")
    if not filtered:
        print("- 해당 조건의 공휴일이 없습니다.")
    else:
        for it in filtered:
            d = it.get("date", "미확인")
            try:
                dt = datetime.date.fromisoformat(d)
                wd = WEEKDAY_KO[dt.weekday()]
                d_disp = f"{d}({wd})"
            except Exception:
                d_disp = d
            name = it.get("localName") or it.get("name") or "미확인"
            print(f"- {d_disp}: {name}")
    print(f"- 기준시각: 조회 {now_kst_str()}")
    print(f"- 출처: Nager.Date Public Holidays API ({url}) — 임시공휴일은 관보 확정 여부 별도 확인 필요")
    return 0


def cmd_spell(args):
    sentence = args.text.strip()
    url = "https://dic.daum.net/grammar_checker.do"
    data = urllib.parse.urlencode({"sentence": sentence}).encode("utf-8")
    body = fetch_text(url, data=data)

    matches = re.findall(
        r'data-error-type="([^"]*)"\s+data-error-input="([^"]*)"\s+data-error-output="([^"]*)"',
        body,
    )
    corrected = sentence
    print("[한국어 맞춤법 검사]")
    print(f"- 원문: {sentence}")
    print(f"- 교정 후보: {len(matches)}건")
    for idx, (etype, inp, out) in enumerate(matches, 1):
        inp_u = html.unescape(inp)
        out_u = html.unescape(out)
        print(f"  {idx}. '{inp_u}' → '{out_u}' (유형: {etype or '미확인'})")
        if inp_u and out_u:
            corrected = corrected.replace(inp_u, out_u, 1)
    print(f"- 교정문: {corrected}")
    print(f"- 기준시각: 조회 {now_kst_str()}")
    print(f"- 출처: 다음 맞춤법 검사기 ({url})")
    return 0


def cmd_news(args):
    q = args.query.strip()
    sort_code = "1" if args.sort == "recent" else "0"
    enc_q = urllib.parse.quote(q)
    url = f"https://search.naver.com/search.naver?where=news&query={enc_q}&sort={sort_code}"
    body = fetch_text(url)

    raw_items = re.findall(
        r'href="(https?://[^"]+)"[^>]*data-heatmap-target="\.tit"[^>]*>(.*?)</a>',
        body,
        re.S,
    )
    if not raw_items:
        raw_items = re.findall(
            r'data-heatmap-target="\.tit"[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>',
            body,
            re.S,
        )

    seen = set()
    results = []
    for href, inner in raw_items:
        href_u = html.unescape(href)
        title = html.unescape(re.sub(r"<[^>]+>", "", inner)).strip()
        title = re.sub(r"새 창 열림$", "", title).strip()
        if not title or href_u in seen:
            continue
        seen.add(href_u)
        results.append((title, href_u))
        if len(results) >= args.limit:
            break

    sort_label = "최신순" if args.sort == "recent" else "관련도순"
    print(f"[네이버 뉴스 검색] '{q}' ({sort_label}, {len(results)}건)")
    if not results:
        print("- 검색 결과를 찾지 못했습니다(미확인).")
    else:
        for idx, (title, href_u) in enumerate(results, 1):
            print(f"- {idx}. {title}")
            print(f"     링크: {href_u}")
    print(f"- 기준시각: 조회 {now_kst_str()}")
    print(f"- 출처: 네이버 뉴스 검색 ({url})")
    return 0


def main():
    p = argparse.ArgumentParser(description="한국 생활 스킬 5종 통합 조회 도구 (조회 전용, 무인증)")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_w = sub.add_parser("weather", help="날씨·미세먼지 조회")
    p_w.add_argument("place", help="지역명 (예: 부산, 서울, 해운대)")
    p_w.set_defaults(func=cmd_weather)

    p_l = sub.add_parser("law", help="한국 법령·조문 조회")
    p_l.add_argument("name", help="법령명 (예: 철도안전법, 근로기준법)")
    p_l.add_argument("--article", default="제1조", help="조문 번호 (기본: 제1조)")
    p_l.set_defaults(func=cmd_law)

    p_h = sub.add_parser("holiday", help="대한민국 공휴일 조회")
    p_h.add_argument("year", type=int, help="연도 (예: 2026, 2027)")
    p_h.add_argument("--month", type=int, default=None, help="특정 월 필터 (1~12)")
    p_h.add_argument("--upcoming", action="store_true", help="오늘 이후 공휴일만 표시")
    p_h.set_defaults(func=cmd_holiday)

    p_s = sub.add_parser("spell", help="한국어 맞춤법 검사")
    p_s.add_argument("text", help="검사할 한국어 문장")
    p_s.set_defaults(func=cmd_spell)

    p_n = sub.add_parser("news", help="네이버 뉴스 검색")
    p_n.add_argument("query", help="검색어")
    p_n.add_argument("--limit", type=int, default=5, help="표시 건수 (기본: 5)")
    p_n.add_argument("--sort", choices=["recent", "rel"], default="recent", help="정렬 (recent=최신순, rel=관련도순)")
    p_n.set_defaults(func=cmd_news)

    args = p.parse_args()
    try:
        sys.exit(args.func(args))
    except Exception as e:
        print(f"조회 오류(미확인): {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
