#!/usr/bin/env python3
"""깃밥(깃허브) 매일 자동 확인 — 261219-AA001 / keyring1-1
토큰 0: 공개 GitHub 검색 API(unauth) 2가지 검색 → 점수 → 중복·스팸 거르기 → 후보 목록.
검색: ① 새로 만든 레포(별 150+) ② 최근 푸시가 활발한 인기 레포(별 800+)
산출: ~/.hermes/state/github_watch_state.json (본 full_name)
      ~/.hermes/state/github_watch_last.json
      조사지도/github_watch_<날짜>.md
"""
import json, os, urllib.parse, urllib.request, datetime, sys

STATE = "/home/fred9303/.hermes/state/github_watch_state.json"
LAST = "/home/fred9303/.hermes/state/github_watch_last.json"
OUTDIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도"
KEYWORDS = ("app", "dashboard", "automation", "study", "learning", "music",
            "finance", "investment", "korean", "self-hosted", "pwa", "notes", "cli", "api")
SPAM = ("unofficial windows fork", "mod planner", "modpack", "save editor", "stardew", "cyberpunk", "hollow knight", "satisfactory", "equalizer apo", "game mod", "trainer", "aimbot", "hack", "crack", "mod menu", "modmenu", "uncensored", "nsfw", "onlyfans",
        "free download", "generator", "lossless scaling", "jenny mod", "cheat", "keygen",
        "vpn", "streaming free", "torrent", "crypto bot", "airdrop", "giveaway")
TOP = 20


def http_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "keyring-github-watch"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def is_spam(r):
    blob = ((r.get("description") or "") + " " + (r.get("full_name") or "")).lower()
    return any(s in blob for s in SPAM)


def score(repo):
    s = 0.0
    stars = int(repo.get("stargazers_count") or 0)
    s += min(40.0, (stars ** 0.5) / 5.0)
    push = str(repo.get("pushed_at") or "")[:10]
    try:
        age = (datetime.date.today() - datetime.date.fromisoformat(push)).days
        s += 25 if age <= 1 else 15 if age <= 7 else 8 if age <= 30 else 0
    except Exception:
        pass
    lic = (repo.get("license") or {}).get("spdx_id") or ""
    if lic and lic != "NOASSERTION":
        s += 12
    desc = (repo.get("description") or "").lower()
    s += min(18, sum(3 for k in KEYWORDS if k in desc))
    if repo.get("archived"):
        s -= 40
    if repo.get("fork"):
        s -= 25
    return round(s, 1)


def fetch(q, per=60):
    url = "https://api.github.com/search/repositories?q=" + urllib.parse.quote(q) + f"&sort=stars&order=desc&per_page={per}"
    try:
        return http_json(url).get("items") or []
    except Exception as e:
        print("fetch failed:", q, e); return []


def main(days=1):
    today = datetime.date.today()
    since = (today - datetime.timedelta(days=max(1, int(days)))).isoformat()
    items = fetch(f"created:>={since} stars:>=150")
    items += fetch(f"pushed:>={since} stars:>=800")
    seen = set()
    if os.path.exists(STATE):
        try: seen = set(json.load(open(STATE, encoding="utf-8")))
        except Exception: seen = set()
    uniq, dup, spam = {}, 0, 0
    for r in items:
        fn = r.get("full_name") or ""
        if not fn: continue
        if is_spam(r):
            spam += 1; continue
        if fn in seen:
            dup += 1; continue
        if fn in uniq: continue
        uniq[fn] = {"full_name": fn, "url": r.get("html_url"), "stars": r.get("stargazers_count"),
                    "pushed": str(r.get("pushed_at") or "")[:10],
                    "license": (r.get("license") or {}).get("spdx_id") or "",
                    "lang": r.get("language") or "",
                    "desc": (r.get("description") or "")[:160], "score": score(r)}
    fresh = sorted(uniq.values(), key=lambda x: -x["score"])
    top = fresh[:TOP]
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(sorted(seen | {x["full_name"] for x in top}), open(STATE, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"date": today.isoformat(), "fetched": len(items), "dup": dup, "spam": spam,
               "fresh": len(fresh), "candidates": top},
              open(LAST, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    md = [f"# 깃밥 새 레포 후보 — {today.isoformat()} (AA001)", "",
          f"- 검색 결과 {len(items)}줄 · 이미 본 것 {dup} · 스팸 제외 {spam} · 새 후보 {len(fresh)} → 상위 {len(top)}", "",
          "| 점수 | 별 | 최근 푸시 | 라이선스 | 언어 | 레포 | 설명 |", "|-|-|-|-|-|-|-|"]
    for x in top:
        md.append(f"| {x['score']} | {x['stars']} | {x['pushed']} | {x['license'] or '-'} | {x['lang'] or '-'} | [{x['full_name']}]({x['url']}) | {x['desc'].replace('|','/')} |")
    md += ["", "다음: ①중복(티켓·스킬 제목) 대조 ②지원팀 분야 분류 ③총괄팀 최종 3~5개 판단 ④흡수 전 영향도·라이선스 확인."]
    os.makedirs(OUTDIR, exist_ok=True)
    outp = os.path.join(OUTDIR, f"github_watch_{today.isoformat()}.md")
    open(outp, "w", encoding="utf-8").write("\n".join(md) + "\n")
    print(f"fetched={len(items)} dup={dup} spam={spam} fresh={len(fresh)} top={len(top)} -> {outp}")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 1))
