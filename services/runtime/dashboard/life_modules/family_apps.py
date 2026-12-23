"""생활앱 모듈 4 — 3대 실전 앱 상태와 1클릭 이동.

자료 자리(실측)
- 127.0.0.1:8082 에 실제로 요청해 응답코드를 읽는다(200=열림, 401=잠금, 5xx=오류).
- dashboard/shift.html · study.html · music.html · life.html 파일 시각·크기.
- 교번앱은 오늘 근무까지 함께 보여준다(data/shift_morning.json).
"""
from __future__ import annotations

from . import _base as B

META = {"id": "family_apps", "title": "3대 실전 앱", "icon": "📱", "order": 40,
        "desc": "교번앱 · 공부앱 · MuseWave · 생활앱 상태와 바로가기"}

APPS = (
    {"key": "shift", "name": "교번앱", "path": "/shift.html", "file": "shift.html",
     "hint": "근무표·열차"},
    {"key": "study", "name": "공부앱", "path": "/study.html", "file": "study.html",
     "hint": "오늘 분량·문제"},
    {"key": "music", "name": "MuseWave", "path": "/music.html", "file": "music.html",
     "hint": "음악"},
    {"key": "life", "name": "생활앱", "path": "/life-app", "file": "life.html",
     "hint": "가족·집안·돈"},
)

CODE_KR = {200: "열림", 401: "잠금", 403: "잠금", 404: "없음", 500: "오류", 502: "오류", 503: "오류"}


def _status(code):
    if code is None:
        return "응답 없음", "error"
    word = CODE_KR.get(code, "정상" if 200 <= code < 300 else "오류")
    if 200 <= code < 300:
        return word, "ok"
    if code in (401, 403):
        return word, ""
    return word, "error"


def collect():
    rows_facts, items, links = [], [], []
    ok_count = 0
    for app in APPS:
        code = B.http_status(app["path"])
        word, state = _status(code)
        info = B.file_info(B.DASH / app["file"])
        # 401/403 은 '잠금'이지 고장이 아니다(생활앱은 공용 비밀번호로 잠겨 있는 게 정상)
        if code is not None and code < 500 and code != 404:
            ok_count += 1
        rows_facts.append(B.fact(app["name"], word, state,
                                 ("파일 %s" % B.ago(info["mtime"])) if info else "파일 없음"))
        if app["key"] == "life" and code in (401, 403):
            items.append(B.item("생활앱은 공용 비밀번호로 잠겨 있어요 — 열면 가족·돈 기록이 나옵니다.",
                                "", "잠금 정상 동작"))
        if code is None:
            items.append(B.item("%s이(가) 응답하지 않아요(%s)." % (app["name"], app["path"]), "error", "확인 필요"))
        if code is not None and code >= 500:
            items.append(B.item("%s이(가) 오류를 내고 있어요(HTTP %s)." % (app["name"], code), "error", app["path"]))
        links.append(B.link(app["name"], app["path"], app["hint"]))

    # 교번앱에 오늘 근무를 붙인다(있는 자료일 때만)
    shift, _ = B.read_json(B.DASH / "data" / "shift_morning.json", None)
    if isinstance(shift, dict):
        offices = shift.get("offices") or {}
        office = offices.get("gwangan") or (next(iter(offices.values())) if offices else {})
        today = (office or {}).get("today") or {}
        if str(today.get("date") or "")[:10] == B.now().strftime("%Y-%m-%d") and today.get("text"):
            items.insert(0, B.item("오늘 근무 · %s" % today.get("text"), "ok", "교번앱과 같은 자료"))

    note_bits = ["응답은 이 서버(8082)에 직접 요청해 확인", "파일 시각은 마지막 수정 시각"]
    return B.result("ok" if ok_count == len(APPS) else "warn",
                    "%d/%d 앱 정상" % (ok_count, len(APPS)),
                    facts=rows_facts, items=items, links=links,
                    note=" · ".join(note_bits),
                    source="http://127.0.0.1:8082 + dashboard 파일",
                    data_at=B.iso())
