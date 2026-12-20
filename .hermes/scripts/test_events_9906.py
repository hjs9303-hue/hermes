#!/usr/bin/env python3
"""261217-9906 회귀 시험 — 팀명 이벤트 자동 전개.

무엇을 재는가
  A. 격리 시험: 임시 events.jsonl 로 실제 코드 경로(events_mod.handle_post → select)를
     그대로 불러 18명 × 주소 6종의 포함/제외를 전부 확인한다. 실제 events.jsonl 은 건드리지 않는다.
  B. 실호출 시험(--live): 살아 있는 브릿지(127.0.0.1:8090)에 실제 POST/GET 을 보내
     같은 것을 확인하고, 만든 시험 이벤트를 받은편지함에서 지운다.

정본 명부(2026-12-17): 18명. 티켓·문서의 "16명"은 12-15 기준값이고
  16 + gemini_agent + muse_3 + queuing_3 − gemini(퇴역) = 18 이다.
 
사용:  python3 ~/.hermes/scripts/test_events_9906.py          # A 만
       python3 ~/.hermes/scripts/test_events_9906.py --live   # A + B(실호출)
"""
import importlib.util
import json
import os
import sys
import tempfile
import urllib.parse
import urllib.request

HOME = os.path.expanduser("~")
if HOME not in sys.path:
    sys.path.insert(0, HOME)

ROSTER = os.path.join(HOME, ".hermes", "registry", "teams.json")
LIVE_URL = "http://127.0.0.1:8090"
TOKEN_FILE = os.path.join(HOME, ".hermes", "registry", "secrets", "factory_supervisor.secret")

TEAMS = {
    "총괄팀": ["pickle", "pickle_2", "muse", "muse_2", "muse_3", "gemini_agent"],
    "실행팀": ["keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "pickle_3", "pickle_4"],
    "지원팀": ["queing", "queing_2", "queuing_3", "hermes", "hermes_2"],
}
ALL = [n for ms in TEAMS.values() for n in ms]

# (보내는 주소, 받아야 하는 사람, 받으면 안 되는 사람)
CASES = [
    ("총괄팀", TEAMS["총괄팀"], ["keyring_3", "queing", "hermes"]),
    ("실행팀", TEAMS["실행팀"], ["pickle", "muse_3", "queing"]),
    ("지원팀", TEAMS["지원팀"], ["pickle", "keyring_3", "muse"]),
    ("all", ALL, []),
    ("전체", ALL, []),
    ("pickle_2", ["pickle_2"], ["pickle", "keyring_3"]),
    ("keyring_3_1", ["keyring_3"], ["keyring_2", "keyring", "pickle"]),
    ("keyring_3-1", ["keyring_3"], ["keyring_2", "keyring", "pickle"]),
    ("피클4", ["pickle_2"], ["pickle", "muse"]),
]

fails = []
checks = [0]


def check(cond, label):
    checks[0] += 1
    if not cond:
        fails.append(label)


# ---------------------------------------------------------------- A. 격리 시험
class _FakeH:
    def __init__(self, body):
        self._body = json.dumps(body, ensure_ascii=False).encode()
        self.status, self.payload = None, None

    def _read_body(self):
        return self._body

    def _send(self, status, payload, extra=None):
        self.status = status
        self.payload = json.loads(payload.decode())


def load_app():
    spec = importlib.util.spec_from_file_location("bridge_asgi_9906", os.path.join(HOME, "pickle_bridge_asgi.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_isolated():
    app = load_app()
    core = app.core
    from bridge_modules import events_mod

    tmp = tempfile.mkdtemp(prefix="ev9906_")
    core.EVENTS = os.path.join(tmp, "events.jsonl")
    with open(core.EVENTS, "w", encoding="utf-8") as f:
        f.write("")

    # 정본 명부가 시험이 아는 18명과 같은지 먼저 확인한다(명부가 바뀌면 시험이 먼저 말한다).
    roster = json.load(open(ROSTER, encoding="utf-8"))["teams"]
    check(set(roster) == set(TEAMS), "명부 팀 이름이 다르다: %s" % sorted(roster))
    for t, ms in TEAMS.items():
        check(sorted(roster.get(t, [])) == sorted(ms), "명부 %s 구성원이 다르다: %s" % (t, roster.get(t)))
    check(len(ALL) == 18, "명부 18명이 아니다: %d" % len(ALL))

    ids = {}
    for to, _inc, _exc in CASES:
        h = _FakeH({"source": "harness_9906", "to": to, "task": "261217-9906",
                    "status": "probe", "summary": "A %s" % to})
        events_mod.handle_post(h, None, core)
        check(h.status == 200, "POST to=%s status=%s" % (to, h.status))
        ids[to] = (h.payload or {}).get("id")

    # 저장된 레코드에 to_team/to_members 가 박혔는가 (파생값 저장 = 배달 근거)
    stored = {}
    for e in core.read_events(limit=500):
        stored[e.get("id")] = e
    for to, inc, _exc in CASES:
        ev = stored.get(ids[to], {})
        check(ev.get("to") == to, "저장된 to 가 다르다: %s -> %s" % (to, ev.get("to")))
        if to in TEAMS or to in ("all", "전체"):
            members = ev.get("to_members") or []
            check(bool(members), "to=%s 에 to_members 가 없다" % to)
            check(sorted(members) == sorted(inc), "to=%s to_members 불일치: %s" % (to, members))

    # 부스터 파생명·옛 별칭은 부모 사람으로 접힌다
    person = {"keyring_3_1": "keyring_3", "keyring_3-1": "keyring_3", "피클4": "pickle_2"}

    # for=<이름> : 그 사람이 받아야 하는가
    names = ALL + list(person)
    for to, inc, _exc in CASES:
        for name in names:
            who = person.get(name, name)
            got = [e.get("id") for e in events_mod.select({"for": name, "limit": "500"}, core)]
            if who in inc:
                check(ids[to] in got, "for=%s 가 to=%s 를 못 봤다" % (name, to))
            else:
                check(ids[to] not in got, "for=%s 가 to=%s 를 잘못 봤다" % (name, to))

    # to=<주소> : 그 주소 앞으로 간 이벤트. 받는 사람이 겹치는 주소끼리는 보이는 것이 맞다
    #            (전체 공지는 어느 팀 조회에도 보이고, 자기 팀 이벤트는 팀원 개인 조회에도 보인다).
    for to, inc, _exc in CASES:
        got = [e.get("id") for e in events_mod.select({"to": to, "limit": "500"}, core)]
        check(ids[to] in got, "to=%s 조회가 자기 이벤트를 못 봤다" % to)
        for other, oinc, _ in CASES:
            if other == to or set(oinc) & set(inc):
                continue
            check(ids[other] not in got, "to=%s 조회가 to=%s 를 잘못 봤다" % (to, other))

    # 개인 주소는 그 사람에게만: to=pickle_2 조회에 다른 팀 이벤트가 섞이지 않는가
    got = [e.get("id") for e in events_mod.select({"to": "pickle_2", "limit": "500"}, core)]
    check(ids["실행팀"] not in got, "to=pickle_2 조회에 실행팀 이벤트가 섞였다")
    check(ids["총괄팀"] in got, "to=pickle_2 조회에 총괄팀 이벤트가 빠졌다")

    # 응답 모양: 목록이어야 한다(대시보드·broadcast 가 list 를 기대)
    check(isinstance(events_mod.select({}, core), list), "select 응답이 list 가 아니다")

    print("A. 격리 시험: 검사 %d개, 실패 %d개 (임시 파일 %s)" % (checks[0], len(fails), core.EVENTS))


# ---------------------------------------------------------------- B. 실호출 시험
def _live(path, data=None):
    body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
    tok = open(TOKEN_FILE, encoding="utf-8").read().strip()
    req = urllib.request.Request(LIVE_URL + path, data=body,
                                 method="POST" if data is not None else "GET",
                                 headers={"Authorization": "Bearer " + tok,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode() or "null")


def run_live():
    before = checks[0]
    ids = {}
    for to, _inc, _exc in CASES:
        r = _live("/events", {"source": "harness_9906", "to": to, "task": "261217-9906",
                              "status": "probe", "level": "digest", "summary": "B %s" % to})
        check(isinstance(r, dict) and r.get("ok"), "실호출 POST to=%s 실패: %s" % (to, r))
        ids[to] = (r or {}).get("id")

    for to, inc, exc in CASES:
        for name in ALL:
            got = _live("/events?for=" + urllib.parse.quote(name) + "&limit=200")
            check(isinstance(got, list), "실호출 응답이 list 가 아니다(for=%s)" % name)
            if not isinstance(got, list):
                continue
            seen = any(e.get("id") == ids[to] for e in got if isinstance(e, dict))
            if name in inc:
                check(seen, "실호출 for=%s 가 to=%s 를 못 봤다" % (name, to))
            else:
                check(not seen, "실호출 for=%s 가 to=%s 를 잘못 봤다" % (name, to))

    for to in ("총괄팀", "실행팀", "keyring_3_1", "pickle_2"):
        got = _live("/events?to=" + urllib.parse.quote(to) + "&limit=200")
        check(isinstance(got, list) and any(e.get("id") == ids[to] for e in got),
              "실호출 to=%s 조회가 자기 이벤트를 못 봤다" % to)

    plain = _live("/events?limit=20")
    check(isinstance(plain, list), "실호출 /events?limit=20 이 list 가 아니다(대시보드 회귀)")

    # 시험 이벤트를 받은편지함에서 지운다(events.jsonl 은 이력이라 그대로 둔다).
    cleaned = 0
    inbox_dir = os.path.join(HOME, ".hermes", "inbox")
    if os.path.isdir(inbox_dir):
        for fn in os.listdir(inbox_dir):
            if not fn.endswith(".jsonl"):
                continue
            p = os.path.join(inbox_dir, fn)
            try:
                lines = open(p, encoding="utf-8").read().splitlines()
            except OSError:
                continue
            keep = [l for l in lines if '"harness_9906"' not in l]
            if len(keep) != len(lines):
                tmp = p + ".tmp9906"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write("\n".join(keep) + ("\n" if keep else ""))
                os.replace(tmp, p)
                cleaned += len(lines) - len(keep)

    print("B. 실호출 시험: 검사 %d개, 실패 %d개 · 받은편지함에서 시험 이벤트 %d줄 정리"
          % (checks[0] - before, len(fails), cleaned))
    print("   남긴 시험 이벤트 id(이력): %s" % json.dumps(ids, ensure_ascii=False))


if __name__ == "__main__":
    run_isolated()
    if "--live" in sys.argv:
        run_live()
    if fails:
        print("\n실패 목록:")
        for f in fails:
            print("  -", f)
        sys.exit(1)
    print("전부 통과")

