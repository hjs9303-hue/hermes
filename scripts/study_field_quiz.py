#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""study_field_quiz.py — 2호선 비상 6종 → 공부앱 1일 1실무 퀴즈 (261219-919)

0원(LLM 없음). 교번앱 매뉴얼 데이터(work-app/data.json 의 emergency_cards)를
공부앱 문제은행 색인(data/study_field_quiz.json)으로 옮긴다.
하루 1문항은 date 문자열을 md5 시드로 골라 정한다(날짜 바뀌면 다음 문항).

CLI: python3 study_field_quiz.py            # 생성(원자적 교체)
     python3 study_field_quiz.py --check    # 지금 파일 상태만
API: GET /api/study/field-quiz
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
SRC = DASH + "/work-app/data.json"
OUT = DASH + "/data/study_field_quiz.json"

# 2호선 비상 6종(35일차 emergency_cards) + 30~35일차 카드에서 시험에 연계되는 문항.
# 문장은 work-app/data.json 의 flow 값을 그대로 옮기고, 시험용으로 짧게 다듬었다.
ITEMS = [
    {"id": "field-emg-01", "kind": "mc",
     "q": "2호선 열차화재 대응 순서로 맞는 것은?",
     "choices": ["① 발생 → 초기진화 → 보고 → 관제",
                 "② 발생 → 보고 → 초기진화·대피 → 관제",
                 "③ 관제 지시 → 대피 → 보고 → 초기진화",
                 "④ 발생 → 대피 → 초기진화 → 보고"],
     "answer": "②", "section": "비상 대응 · 열차화재",
     "explain": "열차화재는 발생 → 보고 → 초기 진화·대피 → 관제 보고 순서로 움직이고, 승강장 정차 중인지 운행 중인지에 따라 대응이 달라진다. 대구지하철 사례(사망 191·부상 146)를 거울삼아 초동 대응이 중요하다."},
    {"id": "field-emg-02", "kind": "ox", "q": "태풍 때 풍속 30m/s 이상이면 운전을 중지한다.",
     "answer": "O", "section": "비상 대응 · 태풍",
     "explain": "태풍은 동요가 있으면 보고부터 한다. 지상구간에서는 MCS 주의운전과 제한속도를 따르며, 풍속 15m/s 이상 동승, 20~25m/s 40km/h 이하, 25~30m/s 정차·보류, 30m/s 이상 운전중지다."},
    {"id": "field-emg-03", "kind": "ox", "q": "태풍 때 풍속 20~25m/s 구간의 제한속도는 40km/h 이하다.",
     "answer": "O", "section": "비상 대응 · 태풍",
     "explain": "풍속 15m/s 이상 동승, 20~25m/s 40km/h 이하, 25~30m/s 정차·보류, 30m/s 이상 운전중지 순서로 기준이 올라간다."},
    {"id": "field-emg-04", "kind": "ox", "q": "선로 침수 때 수위가 레일면 이하이면 15km/h 이하로 주의운전한다.",
     "answer": "O", "section": "비상 대응 · 선로 침수",
     "explain": "전방을 보며 일단정차·보고가 먼저다. 레일면 이하이면 15km/h 이하 주의운전, 레일면 이상이면 관제 지시를 따른다. 수위는 레일면을 눈으로 목측한다."},
    {"id": "field-emg-05", "kind": "ox", "q": "지진이 나면 진도 Ⅳ는 주의(25km/h 이하), 진도 Ⅴ 이상은 경보(15km/h 이하)다.",
     "answer": "O", "section": "비상 대응 · 지진",
     "explain": "지진이면 즉시정차·안내·보고가 먼저다. 진도 Ⅳ는 주의로 25km/h 이하, 진도 Ⅴ 이상은 경보로 15km/h 이하. 역에 정차 중이면 관제 지시로 대피한다."},
    {"id": "field-emg-06", "kind": "mc",
     "q": "탈선·충돌 사고 때의 기본 순서는?",
     "choices": ["① 보고 → 방호 → 고객 유도대피", "② 방호 → 보고 → 고객 유도대피",
                 "③ 고객 유도대피 → 보고 → 방호", "④ 초기진화 → 보고 → 방호"],
     "answer": "①", "section": "비상 대응 · 탈선·충돌",
     "explain": "탈선·충돌은 보고 → 방호 → 고객 유도대피 순서다(규정 제234조)."},
    {"id": "field-emg-07", "kind": "ox", "q": "폭발물·독가스 테러가 의심되면 접근을 막고 최근역에서 하차시켜 회송한다.",
     "answer": "O", "section": "비상 대응 · 폭발물·독가스 테러",
     "explain": "접수·확인 → 보고 → 신속 대피·구역 차단(출입문·PSD 개방·방독면) 순서다. 접근 열차는 긴급정차하고, 유독가스가 있으면 접근금지·최근역 하차·회송이다."},
    {"id": "field-emg-08", "kind": "ox", "q": "사상사고가 나면 비상정차 후 1분 안에 장소와 사상자 상태를 보고하고 안내방송한다.",
     "answer": "O", "section": "비상 대응 · 사상사고",
     "explain": "비상정차 → 1분 안에 장소·사상자 상태 보고와 안내방송 → 방호용품·무전기 휴대 후 현장 확인. 경상은 최근 역 인계, 중상은 119 구호와 감시자 배치 협의. 사망이 명백한 경우가 아니면 생존자로 보고 구급치료를 받게 한다."},
    {"id": "field-emg-09", "kind": "ox", "q": "103선 쇼트가 나면 모든 등 소등과 비상제동 뒤 1분 안에 관제 보고와 대피를 협의한다.",
     "answer": "O", "section": "비상 대응 · 103선 쇼트",
     "explain": "모든 등 소등과 비상제동 → 1분 안에 관제 보고·대피 협의, 메가폰 안내 → 승강장이면 고객 대피, 터널이면 30분 이상 걸릴 때 대피 협의 → 복귀가 안 되면 구원. 연결기와 공기호스만 연결한다."},
    {"id": "field-emg-10", "kind": "ox", "q": "본선 정전이 되면 10분을 넘기면 구원과 고객 대피를 협의한다.",
     "answer": "O", "section": "비상 대응 · 본선 정전",
     "explain": "가능하면 무동력으로 최근 역까지 → 1분 안에 관제 통보와 안내방송 → 역간 정차면 원인 확인과 안전한 객실 이동 안내 → 10분이 넘으면 구원과 고객 대피 협의. 재급전 후 전압이 1100V 이하이면 출발을 보류한다."},
    {"id": "field-emg-11", "kind": "ox", "q": "전차선 단선이 나면 선로전환기를 피해 비상정차한다.",
     "answer": "O", "section": "비상 대응 · 전차선 단선",
     "explain": "선로전환기를 피해 비상정차 → 1분 안에 관제 보고와 안내방송, 필요하면 PAN 하강 협의 → 대피 방향 결정과 사다리 설치, 반대선 운행 중단 확인 → 복구 구간 서행 또는 구원."},
    {"id": "field-emg-12", "kind": "ox", "q": "구간운전을 할 때 시격은 6.5분이다.",
     "answer": "O", "section": "비상 대응 · 구간운전",
     "explain": "구간운전은 사고 구간을 끊고 운행 가능 구간만 운행한다. 구간별 운행 구간과 열번이 정해져 있고 시격은 6.5분이다. 회차 때는 MCS로 신호·진로를 확인하고 안내방송으로 환승과 순환버스를 알린다."},
]


def _today():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    except Exception:
        return (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).date().isoformat()


def today_item(items=None, date_key=None):
    """날짜 시드로 오늘의 실무 1문항을 고른다 (0원, 결정적)."""
    its = items if items is not None else ITEMS
    # 261220-173: 깨진 값 모양이면 죽지 않고 문항 없음으로 본다
    if not isinstance(its,list) or not its:
        return None
    key = date_key if isinstance(date_key,str) and date_key else _today()
    h = int(hashlib.md5(("study-field:" + key).encode("utf-8")).hexdigest()[:8], 16)
    return its[h % len(its)]


def build():
    out = {
        "ok": True,
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": "work-app/data.json emergency_cards (2호선 표준업무매뉴얼 30~35일차)",
        "subject": "field",
        "count": len(ITEMS),
        "items": ITEMS,
    }
    errs = validate(out)
    if errs:
        raise SystemExit("NG build 중단: " + "; ".join(errs[:10]))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    return out



def validate(d):
    errs = []
    # 261220-1171: 실패 표시·만든 시각 없는 파일이 검수를 통과하지 않게 한다
    if not isinstance(d, dict) or d.get("ok") is not True:
        errs.append("ok 표시 없음/실패")
    gen = d.get("generated_at") if isinstance(d, dict) else None
    try:
        _gen = datetime.datetime.fromisoformat(str(gen))
        # 261220-2050: 미래·너무 오래된 생성시각은 검수 통과로 숨기지 않는다.
        # 1일 1문항 자료라 7일이면 운영 주기보다 넉넉하고, 미래는 1시간 오차만 허용한다.
        _now = datetime.datetime.now().astimezone()
        if _gen.tzinfo is None:
            _gen = _gen.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
        if _gen > _now + datetime.timedelta(hours=1):
            errs.append("generated_at 미래")
        elif _gen < _now - datetime.timedelta(days=7):
            errs.append("generated_at 오래됨")
    except (TypeError, ValueError):
        errs.append("generated_at 없음/깨짐")
    items = d.get("items") if isinstance(d, dict) else None
    if not isinstance(items, list) or not items:
        return ["items 없음/빈 목록"]
    cnt = d.get("count")
    if not isinstance(cnt, int) or isinstance(cnt, bool) or cnt != len(items):
        errs.append("count 불일치: %s != %d" % (cnt, len(items)))
    seen = set()
    for it in items:
        iid = it.get("id") if isinstance(it, dict) else None
        if not isinstance(iid,(str,int)) or isinstance(iid,bool) or not str(iid).strip():
            errs.append("id 없음")
            continue
        # 261220-2050: 숫자 1과 글자 "1"은 같은 번호로 본다
        _iid_key = str(iid).strip()
        if _iid_key in seen:
            errs.append("중복 id: %s" % iid)
        seen.add(_iid_key)
        # 261220-1266: 숫자·목록 모양 문항·해설·구분은 글자가 아니므로 통과시키지 않는다
        if not isinstance(it.get("q"), str) or not it["q"].strip():
            errs.append("%s 빈 문항" % iid)
        if not isinstance(it.get("explain"), str) or not it["explain"].strip():
            errs.append("%s 빈 해설" % iid)
        if not isinstance(it.get("section"), str) or not it["section"].strip():
            errs.append("%s 구분 없음" % iid)
        kind, ans = it.get("kind"), str(it.get("answer") or "").strip()
        if kind == "mc":
            choices = it.get("choices") if isinstance(it.get("choices"), list) else []
            # 261220-1171: 보기 1개·중복·빈 보기로는 객관식이 성립하지 않는다
            texts = [c.strip() if isinstance(c, str) else "" for c in choices]
            if len(texts) < 2 or any(not x for x in texts) or len(set(texts)) != len(texts):
                errs.append("%s 보기 부족/중복/빈값" % iid)
            hits = sum(1 for c in choices if isinstance(c, str) and c.strip().startswith(ans)) if ans else 0
            if ans not in ("①", "②", "③", "④") or hits != 1:
                errs.append("%s 정답이 보기에 없음: %s" % (iid, ans))
        elif kind == "ox":
            if ans not in ("O", "X"):
                errs.append("%s OX 정답 표기 오류: %s" % (iid, ans))
        else:
            errs.append("%s kind 오류: %s" % (iid, kind))
    return errs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="파일 상태만 본다")
    a = ap.parse_args()
    if a.check:
        try:
            d = json.load(open(OUT, encoding="utf-8"))
            errs = validate(d)
            if errs:
                print("NG " + "; ".join(errs[:10]))
                return 1
            print("OK count=%s generated=%s today=%s" % (
                d.get("count"), d.get("generated_at"),
                (today_item(d.get("items")) or {}).get("id")))
            return 0
        except Exception as e:  # noqa: BLE001
            print("NG %s: %s" % (type(e).__name__, str(e)[:120]))
            return 1
    out = build()
    t = today_item(out["items"])
    print("WROTE %s count=%d today=%s" % (OUT, out["count"], (t or {}).get("id")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
