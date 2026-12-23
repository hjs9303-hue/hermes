#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""claim 즉시 준비물 패키지 + 교차앱 병렬 판정 + 난이도 매칭 + 다음 티켓 선로딩 (261218-48)

기본은 읽기 전용 미리보기다. --apply 를 붙였을 때만 준비물 파일을 증거 폴더에 쓴다.
티켓을 옮기거나 선점하지 않는다. 키링1·키링3(오늘 휴먼)·헤르메스 본티켓 배정은 추천에서 뺀다.

쓰는 법:
  python3 ~/.hermes/scripts/zero_claim_pack.py --id 261218-48
  python3 ~/.hermes/scripts/zero_claim_pack.py --id 261218-48 --json
  python3 ~/.hermes/scripts/zero_claim_pack.py --next 5
  python3 ~/.hermes/scripts/zero_claim_pack.py --id 261218-48 --apply
"""
import argparse, json, re, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

Q = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
KST = timezone(timedelta(hours=9))
SENSITIVE = ["비밀번호", "삭제", "구매", "결제", "키 발급", "키발급"]
EXCLUDE_WORKERS = {"keyring", "keyring_3", "hermes", "hermes_2"}
FILE_RE = re.compile(r"[\w./\-]+\.(?:py|html|js|css|json|md|sh)\b")


def parse(path):
    text = path.read_text(encoding="utf-8", errors="ignore")
    meta = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            for line in text[3:end].splitlines():
                m = re.match(r"^([A-Za-z_]+):\s*(.*)$", line)
                if m:
                    meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta, text


def find_ticket(tid):
    for sub in ["진행중/*", "대기", "보류", "제안함"]:
        for p in sorted(Q.glob(f"{sub}/*{tid}*.md")):
            return p
    return None


def difficulty(meta, text):
    title = meta.get("title", "")
    size = meta.get("size", "")
    if "0원" in title or ("스크립트" in title and size in ("작음", "중간", "")):
        return "0원", "무토큰 루틴(스크립트 실행·검수)"
    if size == "작음":
        return "경량", "실행팀 경량 풀(keyring_2·keyring_4·keyring_5·pickle_3)"
    if size == "큼" or any(k in title for k in ("구조", "통합", "개편", "전수", "마이그레이션")):
        return "중량", "실행팀 중량 풀(pickle_3·pickle_2·keyring_2·keyring_4)"
    return "경량", "실행팀 경량 풀(keyring_2·keyring_4·keyring_5·pickle_3)"


def work_files(text):
    body = text.split("## 진행 기록")[0]
    body = re.sub(r"## 조사지도 참조.*?(?=\n## |\Z)", "", body, flags=re.S)
    body = re.sub(r"## 선작업 결과.*?(?=\n## |\Z)", "", body, flags=re.S)
    return sorted(set(f for f in FILE_RE.findall(body) if ".bak" not in f))


def pack(tid):
    p = find_ticket(tid)
    if not p:
        return {"error": f"티켓 {tid} 를 찾지 못했습니다"}
    meta, text = parse(p)
    files = work_files(text)
    diff, pool = difficulty(meta, text)
    research = len(re.findall(r"조사지도|qlog|사전 조사|선작업", text))
    # 교차앱 병렬 판정: 진행중 티켓과 파일 겹침/프로젝트 겹침 비교
    conflicts, caution, parallel = [], [], 0
    my_project = meta.get("project", "")
    for other in sorted(Q.glob("진행중/*/*.md")):
        if other == p:
            continue
        om, ot = parse(other)
        ofiles = set(work_files(ot))
        overlap = sorted(set(files) & ofiles)
        holder = other.parent.name
        if overlap:
            conflicts.append({"holder": holder, "id": om.get("id", other.name),
                              "files": overlap[:5]})
        elif my_project and om.get("project", "") == my_project:
            caution.append({"holder": holder, "id": om.get("id", other.name),
                            "project": my_project})
        else:
            parallel += 1
    return {
        "id": meta.get("id", tid), "title": meta.get("title", p.name),
        "path": str(p), "bytes": p.stat().st_size,
        "priority": meta.get("priority", "?"), "size": meta.get("size", "미지정"),
        "project": my_project or "미지정", "owner": meta.get("owner", "?"),
        "claimed_by": meta.get("claimed_by", ""),
        "difficulty": diff, "worker_pool": pool,
        "excluded_workers": sorted(EXCLUDE_WORKERS),
        "files_mentioned": files[:20], "research_mentions": research,
        "has_scout": "사전 조사" in text, "has_prework": "선작업 결과" in text,
        "parallel": {"file_conflicts": conflicts, "same_project_caution": caution,
                     "parallel_safe_count": parallel},
    }


def preload(n):
    now = datetime.now(KST)
    items = []
    for p in Q.glob("대기/*.md"):
        meta, text = parse(p)
        head = text[:2500]
        if any(k in head for k in SENSITIVE):
            continue
        if 'decision_owner: "지우' in head or "decision_owner: 지우" in head:
            continue
        ra = meta.get("resume_after", "")
        if ra:
            try:
                d = datetime.fromisoformat(ra.replace("Z", "+00:00"))
                if d.tzinfo is None:
                    d = d.replace(tzinfo=KST)
                if d > now:
                    continue
            except ValueError:
                pass
        try:
            pr = int(meta.get("priority", "9"))
        except ValueError:
            pr = 9
        diff, _ = difficulty(meta, text)
        items.append((pr, p.stat().st_mtime, {
            "id": meta.get("id", p.name), "title": meta.get("title", p.name)[:80],
            "priority": pr, "project": meta.get("project", "미지정"),
            "size": meta.get("size", "미지정"), "difficulty": diff}))
    items.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in items[:n]]


def render(pk, nxt):
    lines = []
    if "error" in pk:
        return pk["error"]
    lines.append(f"# claim 준비물 패키지 {pk['id']}")
    lines.append(f"- 제목: {pk['title']}")
    lines.append(f"- 위치: {pk['path']} ({pk['bytes']}바이트)")
    lines.append(f"- 우선순위 {pk['priority']} · 규모 {pk['size']} · 프로젝트 {pk['project']} · 담당 {pk['claimed_by'] or pk['owner']}")
    lines.append(f"- 난이도: {pk['difficulty']} → {pk['worker_pool']}")
    lines.append(f"- 배정 제외: {', '.join(pk['excluded_workers'])} (키링1·키링3 휴먼·헤르메스 본티켓 금지)")
    lines.append(f"- 준비물: 사전조사 {'있음' if pk['has_scout'] else '없음'} · 선작업 {'있음' if pk['has_prework'] else '없음'} · 조사지도 언급 {pk['research_mentions']}곳")
    lines.append(f"- 언급 파일 {len(pk['files_mentioned'])}개: {', '.join(pk['files_mentioned'][:8]) or '없음'}")
    par = pk["parallel"]
    lines.append(f"- 교차앱 병렬: 파일 겹침 {len(par['file_conflicts'])}건 · 같은 프로젝트 주의 {len(par['same_project_caution'])}건 · 병렬 가능 {par['parallel_safe_count']}건")
    for c in par["file_conflicts"]:
        lines.append(f"  - 파일 락 충돌: {c['holder']} {c['id']} {c['files']}")
    lines.append("- 다음 티켓 선로딩:")
    for t in nxt:
        lines.append(f"  - [{t['id']}] P{t['priority']} {t['project']} {t['size']} {t['difficulty']} {t['title']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="claim 준비물 패키지 (기본 읽기 전용)")
    ap.add_argument("--id", help="티켓 번호")
    ap.add_argument("--next", type=int, default=5, help="선로딩할 다음 티켓 수")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--apply", action="store_true", help="준비물 파일을 증거 폴더에 쓴다")
    a = ap.parse_args()
    nxt = preload(a.next)
    if not a.id:
        print(json.dumps({"preload_next": nxt}, ensure_ascii=False, indent=1) if a.json
              else "\n".join(f"[{t['id']}] P{t['priority']} {t['project']} {t['difficulty']} {t['title']}" for t in nxt))
        return 0
    pk = pack(a.id)
    out = render(pk, nxt)
    if a.json:
        print(json.dumps({"pack": pk, "preload_next": nxt}, ensure_ascii=False, indent=1))
    else:
        print(out)
    if a.apply and "error" not in pk:
        dest = Q / "증거" / f"claim_pack_{pk['id']}.md"
        dest.parent.mkdir(exist_ok=True)
        dest.write_text(out + "\n", encoding="utf-8")
        print(f"\n[apply] {dest} {dest.stat().st_size}바이트")
    return 0 if "error" not in pk else 1


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_claim_pack', 1, True)
    sys.exit(main())
