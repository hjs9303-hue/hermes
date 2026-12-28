#!/usr/bin/env python3
"""앱 경계 린트 — 공유·배포 앱이 대시보드/NAS로 나가는 '역링크'를 갖지 않는지 검사한다.

규칙 (2026-12-17, 티켓 261217-9936 · 지우님 지시 #37267):
  - 대시보드 → 앱 바로가기: 허용(단방향). 새 앱을 만들면 대시보드 바로가기만 등록한다.
  - 앱 안 → 대시보드·NAS·서버 루트: 금지. 지인·타인에게 배포한 앱에서 지우님 서버 안으로
    들어올 수 있으면 안 된다. 앱 안의 화면 이동(같은 앱 경로)은 그대로 둔다.
  - 관리·관제 화면(index.html 대시보드 자신, collab.html 관제, team/skills/bottleneck,
    watch 콘솔)은 운영자용이라 검사에서 뺀다.

쓰는 법:
  python3 ~/.hermes/scripts/app_boundary_lint.py            # 앱 전체 검사
  python3 ~/.hermes/scripts/app_boundary_lint.py --app shift # 한 앱만
  python3 ~/.hermes/scripts/app_boundary_lint.py --json      # 기계용 결과

종료 코드: 0 위반 없음 / 1 위반 있음 / 2 검사할 파일이 없음
"""
import argparse
import json
import re
import sys
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")

# 앱 이름 -> (라이브 파일, 정본에서 검사할 파일 패턴들)
APPS = {
    "shift": ("shift.html", ["shift_src/template.html", "shift_src/modules/*.js"]),
    "music": ("music.html", ["music_src/template.html", "music_src/modules/*.js"]),
    "study": ("study.html", ["study_src/*.html", "study_src/04_body/*.html", "study_src/*.js"]),
    "aptech": ("aptech.html", ["aptech_src/*.html", "aptech_src/*/*.js"]),
    "invest": ("invest.html", ["invest_src/*.html", "invest_src/*/*.js"]),
    "patchnote": ("patchnote.html", []),
    "watch": ("watch.html", []),
}

# 운영자용 화면 — 지인에게 배포하지 않으므로 검사 제외
ADMIN_PAGES = {"index.html", "collab.html", "watch-collab.html", "team.html", "skills.html", "bottleneck.html"}

# 역링크로 보는 모양들
PATTERNS = [
    (r'href\s*=\s*["\']/(?:["\'])', "대시보드 루트로 가는 링크 (href=\"/\")"),
    (r'href\s*=\s*["\']\.\./', "상위 폴더로 나가는 링크"),
    (r'href\s*=\s*["\']/(?:index|collab|watch|team|skills|bottleneck|patchnote)', "다른 대시보드 화면으로 가는 링크"),
    (r'["\']/app-unlock(?:["\'/?#]|$)|["\']/dash-login', "대시보드 공용 잠금/로그인 화면 경로로 가는 링크"),
    (r'href\s*=\s*["\']index\.html', "대시보드 index.html 링크"),
    (r':8082\b|:8443\b', "대시보드 포트 주소"),
    (r'tail62e386|jiwoo-server', "서버(tailscale) 주소"),
    (r'/mnt/nas|nas_10tb|smb://', "NAS 경로"),
    (r'192\.168\.\d', "내부망 IP 주소"),
    (r'location\.(?:href\s*=\s*|replace\(\s*|assign\(\s*)["\']/', "스크립트로 대시보드 루트 이동"),
    (r'aria-label\s*=\s*["\']대시보드|title\s*=\s*["\']대시보드', "대시보드로 가는 버튼"),
    (r'>\s*⌂\s*<', "집(⌂) 모양 대시보드 버튼"),
]

# 이 낱말이 있는 줄은 링크가 아니라 방어 코드라서 넘긴다
EXEMPT_TOKENS = ("privateHost", "AP064")

# 지우님 전용 운영 화면의 안내판은 예외로 적어 두고, 결과에 그대로 보여 준다(숨기지 않는다).
# invest.html은 투자 기능이 대시보드 '차트' 탭에 있어 /invest로 들어오면 그 탭으로 넘겨 주는 안내판이다.
# 공유·배포 앱이 아니라서 역링크 규칙 대상이 아니다(2026-12-17 판정).
ALLOWED = {
    "invest.html": ['location.replace("/#tab-charts")', 'href="/#tab-charts"'],
}

COMPILED = [(re.compile(p), why) for p, why in PATTERNS]


# UI requirement compliance
def scan_file(path, app=None):
    hits, exempt = [], []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return hits, exempt
    allowed = ALLOWED.get(path.name, [])
    own_prefixes = (("/%s-app/" % app, "/study-v2/") if app == "study"
                    else (("/%s-app/" % app,) if app else ()))
    for no, line in enumerate(text.splitlines(), 1):
        if any(tok in line for tok in EXEMPT_TOKENS):
            continue
        for rx, why in COMPILED:
            if rx.search(line):
                if (why == "스크립트로 대시보드 루트 이동"
                        and any(("'" + pre in line or '"' + pre in line) for pre in own_prefixes)):
                    continue  # 같은 앱 안 화면 이동(/study-app/·/study-v2/…)은 역링크 아님
                item = {"line": no, "why": why, "text": line.strip()[:160]}
                if any(tok in line for tok in allowed):
                    exempt.append(item)
                else:
                    hits.append(item)
                break
    return hits, exempt

# UI requirement compliance

def target_files(app):
    live, srcs = APPS[app]
    files = []
    p = DASH / live
    if p.exists():
        files.append(p)
    for pat in srcs:
        for q in sorted(DASH.glob(pat)):
            name = q.name
            if ".bak" in name or ".bad" in name or "/dist/" in str(q):
                continue
            files.append(q)
    return files
# UI requirement compliance


def main():
    ap = argparse.ArgumentParser(description="앱 경계(단방향) 린트")
    ap.add_argument("--app", default="all", help="shift|music|study|aptech|invest|patchnote|watch|all")
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = ap.parse_args()

    targets = list(APPS) if args.app == "all" else [args.app]
    if args.app != "all" and args.app not in APPS:
        print(json.dumps({"ok": False, "error": "unknown app", "app": args.app}, ensure_ascii=False))
        return 2

    report = {"ok": True, "dash": str(DASH), "excluded_admin_pages": sorted(ADMIN_PAGES), "apps": {}, "scanned_files": 0}
    for app in targets:
        files = target_files(app)
        app_hits, app_exempt = [], []
        for f in files:
            report["scanned_files"] += 1
            hits, exempt = scan_file(f, app=app)
            for h in hits:
                h["file"] = str(f)
                app_hits.append(h)
            for e in exempt:
                e["file"] = str(f)
                app_exempt.append(e)
        report["apps"][app] = {"live": str(DASH / APPS[app][0]), "files_checked": len(files),
                               "violations": len(app_hits), "hits": app_hits, "exempt": app_exempt}
        if app_hits:
            report["ok"] = False

    report["summary"] = "역링크 0건" if report["ok"] else "역링크 발견 — 앱 안에서 대시보드/NAS로 나가는 링크를 지운다"

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"검사 파일 {report['scanned_files']}개 · {report['summary']}")
        for app, info in report["apps"].items():
            mark = "OK " if not info["violations"] else "!! "
            print(f"  {mark}{app:9s} 파일 {info['files_checked']:2d}개 · 위반 {info['violations']}건")
            for h in info["hits"]:
                print(f"       {h['file']}:{h['line']}  {h['why']}\n         {h['text']}")
            for e in info.get("exempt", []):
                print(f"       (예외) {e['file']}:{e['line']}  {e['why']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
