#!/usr/bin/env python3
"""제안함 주기 협업 판단 (2026-12-13, 지우님 지시).

한 줄: 제안함에 쌓인 것을 주기적으로 모아 '비용 대비 가치' 순으로 줄 세우고,
총괄팀에 판단을 청한다. 판단 결과는 `제안함/_판단기록.jsonl` 에 남는다.

쓰는 법:
  python3 proposal_triage.py brief            # 지금 순위표만 보기
  python3 proposal_triage.py post             # 순위표 + 팀 알림(총괄팀에 판단 요청)
  python3 proposal_triage.py post --dry-run   # 알림 없이 무엇을 보낼지 확인

규칙:
  - 파일을 옮기거나 지우지 않는다(읽기 전용 + 기록만).
  - 같은 제안을 두 번 올리지 않는다(_판단기록.jsonl 의 마지막 판단 이후 바뀐 것만).
  - 비용은 '몇 개 파일을 건드리는가'와 '몇 줄짜리인가'로 어림한다.
  - 가치는 '지금 사용자가 겪는 피해'로 어림한다(보안·깨짐 > 느림 > 정리).
"""
import argparse
import json
import os
import re
import time
import urllib.request
from pathlib import Path
from hermes_secrets import path as _hs_path  # 2026-12-13 피클4: 비밀 단일 입구

SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
PROPOSALS = SHARE / "백로그_큐" / "제안함"
RECORD = PROPOSALS / "_판단기록.jsonl"
EVENTS = ["http://127.0.0.1:8090/events"]
TOKEN = os.environ.get("HERMES_BRIDGE_TOKEN", "")


def _load_token():
    """토큰은 registry 의 비밀 파일 한 곳에서만 읽는다(값을 코드·기록에 남기지 않음)."""
    global TOKEN
    if TOKEN:
        return TOKEN
    for path in (_hs_path("factory_supervisor"), ):
        try:
            TOKEN = Path(path).read_text(encoding="utf-8").strip()
            if TOKEN:
                return TOKEN
        except Exception:
            continue
    return TOKEN

# 가치 축 — 지우님이 실제로 겪는 피해 기준
VALUE_RULES = [
    (("노출", "보안", "비밀", "권한", "유출"), 40, "지금 위험"),
    (("404", "안 됨", "안 됩니다", "깨", "오류", "실패", "열리지", "죽어"), 35, "고장"),
    (("중복", "느", "지연", "무거", "메모리", "용량", "GB"), 20, "느림·낭비"),
    (("정리", "백업", "캐시", "미참조", "안 쓰"), 10, "정리"),
    (("기능", "추가", "아이디어", "제안"), 5, "새 기능"),
]

# 판단 대상이 아닌 문서 종류 (목록·색인·문의·계획서)
SKIP_KINDS = ("목록", "색인", "문의", "실행계획", "전수조사", "사전조사")

PRIORITY_BONUS = {"높음": 15, "중간": 8, "낮음~중간": 5, "낮음": 2}


def _read_front(text):
    """앞머리 읽기.

    2026-12-17 keyring_2: 제안함 스무 건은 `---` 앞머리가 아니라 `# 제목` 으로 시작한다.
    그래서 예전 판독은 전부 빈 앞머리를 돌려주고 `title` 이 없어 20건이 0건으로 걸렸다.
    `---` 블록이 없으면 첫 `# 제목` 줄과 `제안 번호:`/`우선순위:`/`제안자:` 줄에서 채운다.
    """
    out = {}
    if not text.startswith("---"):
        m = re.search(r"^#\s+(.+)$", text, re.M)
        if m:
            out["title"] = m.group(1).strip()
        for key, pat in (("제안 번호", r"^\s*제안\s*번호\s*[:：]\s*(\S+)"),
                         ("우선순위", r"^\s*우선\s*순위\s*[:：]\s*(\S+)"),
                         ("제안자", r"^\s*(?:제안자|올린 사람|작성)\s*[:：]\s*(\S+)"),
                         ("종류", r"^\s*종류\s*[:：]\s*(\S+)")):
            mm = re.search(pat, text, re.M)
            if mm:
                out[key] = mm.group(1).strip()
        return out
    end = text.find("\n---", 3)
    if end < 0:
        return out
    for line in text[3:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _body_metrics(body):
    """본문에서 비용 어림값을 뽑는다."""
    files = set(re.findall(r"`([A-Za-z0-9_./-]+\.(?:py|js|html|css|json))`", body))
    lines = [int(x.replace(",", "")) for x in re.findall(r"(\d[\d,]{1,7})\s*(?:줄|lines)", body)]
    lines = [x for x in lines if x < 200000]
    size_gb = [float(x) for x in re.findall(r"([\d.]+)\s*GB", body)]
    return {
        "files": sorted(files)[:6],
        "file_count": len(files),
        "max_lines": max(lines) if lines else 0,
        "gb": max(size_gb) if size_gb else 0.0,
    }


def _already_done(body):
    """본문이 '이미 했다'고 밝히면 판단 대상에서 뺀다."""
    markers = ("이미 완료", "적용 완료", "처리 결과 (", "반영 결과 (", "반영 완료")
    return any(m in body for m in markers)


def _value_score(title, body, priority):
    text = title + " " + body
    score = PRIORITY_BONUS.get(priority, 3)
    tags = []
    for keys, pts, tag in VALUE_RULES:
        if any(k in text for k in keys):
            score += pts
            tags.append(tag)
            break
    if "지우님" in body and ("결정" in body or "정해" in body):
        score += 5
    return score, tags


def _cost_score(m):
    c = 1
    c += min(m["file_count"], 5) * 2
    if m["max_lines"] > 1000:
        c += 6
    elif m["max_lines"] > 300:
        c += 3
    if m["gb"] > 1:
        c += 4
    return c


def collect():
    items = []
    # 261215-194: 제안 검토 길 — 대상마다 저장소를 먼저 조회한 기록을 남긴다
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        import research_db as _rdb
        _con = _rdb.connect()
    except Exception:
        _rdb, _con = None, None
    for p in sorted(PROPOSALS.glob("*.md")):
        if p.name.startswith("_"):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        fm = _read_front(text)
        kind = fm.get("종류", "")
        if any(k in kind for k in SKIP_KINDS):
            continue
        title = fm.get("제목") or fm.get("title") or ""
        if not title:
            # 앞머리에 제목이 없는 문서(계획서·조사서·보고)는 판단 대상이 아니다.
            continue
        m = re.search(r"^#\s+(.+)$", text, re.M)
        if m and len(title) > 100:
            title = m.group(1).strip()
        if _already_done(text):
            continue
        if _rdb is not None and _con is not None:
            try:
                _rdb.lookup_for_text(_con, "proposal", text, ticket_id=None)
            except Exception:
                pass
        body = text
        priority = fm.get("우선순위", "")
        value, tags = _value_score(title, body, priority)
        metrics = _body_metrics(body)
        cost = _cost_score(metrics)
        items.append({
            "file": p.name,
            "title": title[:120],
            "priority": priority,
            "value": value,
            "cost": cost,
            "ratio": round(value / max(cost, 1), 2),
            "tags": tags,
            "mtime": int(p.stat().st_mtime),
            "author": fm.get("제안자", ""),
        })
    items.sort(key=lambda x: (-x["ratio"], -x["value"]))
    try:
        if _con is not None:
            _con.close()
    except Exception:
        pass
    return items


def _last_posted():
    if not RECORD.exists():
        return {}
    seen = {}
    for line in RECORD.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            d = json.loads(line)
        except Exception:
            continue
        seen[d.get("file")] = d.get("mtime", 0)
    return seen


def render(items, top=6):
    lines = []
    for i, it in enumerate(items[:top], 1):
        who = it["author"] or "?"
        lines.append(
            f"{i}. {it['title']} — 가치 {it['value']} / 비용 {it['cost']} (비율 {it['ratio']})"
            f" · {who} · {', '.join(it['tags']) or '분류없음'}"
        )
    rest = len(items) - min(len(items), top)
    if rest > 0:
        lines.append(f"… 그 밖에 {rest}건")
    return "\n".join(lines)


def cmd_brief(args):
    items = collect()
    print(f"제안함 {len(items)}건 · 비용 대비 가치 순")
    print(render(items, top=args.top))


def cmd_post(args):
    items = collect()
    if not items:
        print("제안 없음")
        return
    seen = _last_posted()
    fresh = [x for x in items if seen.get(x["file"], 0) < x["mtime"]]
    picked = fresh[: args.top] if fresh else items[:3]
    table = render(items, top=args.top)

    summary = (
        "제안함 주기 판단이에요. 지금 쌓인 것 중 비용 대비 가치가 큰 순서입니다.\n"
        + table
        + "\n각 제안에 대해 '진행 / 보류 / 버림' 중 하나로 의견 주세요. "
        "진행으로 모인 것부터 1티켓씩 가져가면 됩니다."
    )

    print(summary)
    if args.dry_run:
        print("\n[미리보기] 알림 안 보냄 · 새 제안", len(fresh))
        return

    body = json.dumps({
        "source": "proposal_triage",
        "to": ["pickle", "pickle_2", "muse", "keyring", "hermes"],
        "status": "info",
        "task": "제안함 주기 협업 판단",
        "summary": summary,
    }, ensure_ascii=False).encode()

    sent = False
    tok = _load_token()
    for url in EVENTS:
        try:
            req = urllib.request.Request(
                url, data=body,
                headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                method="POST")
            with urllib.request.urlopen(req, timeout=15) as r:
                r.read(200)
            sent = True
            break
        except Exception as e:
            print("전송 실패:", url, e)

    if sent:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        with RECORD.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "picked": [{"file": x["file"], "mtime": x["mtime"], "ratio": x["ratio"]} for x in picked],
                "total": len(items),
            }, ensure_ascii=False) + "\n")
        print("팀 알림 보냄 · 새 제안", len(fresh), "/ 전체", len(items))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief")
    b.add_argument("--top", type=int, default=8)
    b.set_defaults(fn=cmd_brief)
    p = sub.add_parser("post")
    p.add_argument("--top", type=int, default=6)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_post)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
