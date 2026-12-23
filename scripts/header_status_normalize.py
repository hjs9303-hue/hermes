#!/usr/bin/env python3
"""티켓 머리말 status 표기를 폴더(정본)에 정렬. 무토큰, 삭제 없음.
- 대상 폴더: 대기 진행중(레인 하위) 보류 제안함 취소 아카이브 보류_중복정리
- 완료의 최종완료/완료는 3단 성과 표기라 유지. 증거/백업/완료_아카이브(통합기록) 제외.
- 원표기는 status_raw에 보존. frontmatter 없는 파일은 건드리지 않고 보고만.
사용: --check (불일치 있으면 종료 1) | --apply | 기본 dry-run 보고
"""
import argparse, json, os, re, sys, time
from pathlib import Path
ROOT = Path(os.path.expanduser("~/.hermes/local_queue/백로그_큐"))
FOLDERS = ["대기", "보류", "제안함", "취소", "아카이브", "보류_중복정리"]
KEEP = {"완료": {"완료", "최종완료"}, "제안함": {"제안함", "제안", "자료"}}
def targets():
    for folder in FOLDERS:
        d = ROOT / folder
        if d.is_dir():
            for p in sorted(d.glob("*.md")):
                if ".bak" not in p.name:
                    yield folder, p
    d = ROOT / "진행중"
    if d.is_dir():
        for p in sorted(d.glob("*/*.md")):
            if ".bak" not in p.name and "_티켓백업" not in str(p):
                yield "진행중", p
def scan():
    bad, nofm = [], []
    for folder, p in targets():
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.match(r"^---\s*\n(.*?)\n---", txt, re.S)
        if not m:
            nofm.append({"folder": folder, "file": p.name})
            continue
        sm = re.search(r"^status:\s*(.+)$", m.group(1), re.M)
        st = sm.group(1).strip().strip("\"'") if sm else ""
        if st == folder or st in KEEP.get(folder, set()):
            continue
        bad.append({"folder": folder, "file": p.name, "status": st or "(없음)", "path": str(p)})
    return bad, nofm
def apply(bad):
    changed = []
    for item in bad:
        p = Path(item["path"]); folder = item["folder"]
        txt = p.read_text(encoding="utf-8", errors="replace")
        m = re.match(r"^(---\s*\n)(.*?)(\n---)", txt, re.S)
        if not m:
            continue
        fm = m.group(2)
        if re.search(r"^status:", fm, re.M):
            fm2 = re.sub(r"^status:.*$", f"status: {folder}", fm, count=1, flags=re.M)
        else:
            fm2 = fm + f"\nstatus: {folder}"
        if not re.search(r"^status_raw:", fm2, re.M):
            fm2 += f"\nstatus_raw: {item['status']}"
        new = m.group(1) + fm2 + m.group(3) + txt[m.end():]
        tmp = p.with_suffix(".md.tmp_muse4")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, p)
        __import__("queue_transition").mirror_path(p)  # 270 관문
        changed.append(item)
    return changed
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    bad, nofm = scan()
    from collections import Counter
    print(f"머리말 상태 불일치 {len(bad)}건, frontmatter 없음 {len(nofm)}건")
    for k, v in Counter((b['folder'], b['status']) for b in bad).most_common():
        print(f"  {k[0]} 폴더 / status={k[1]}: {v}건")
    if a.apply and bad:
        changed = apply(bad)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        manifest = Path.home() / ".hermes/state" / f"header_status_manifest_{stamp}.json"
        manifest.write_text(json.dumps({"ts": stamp, "changed": changed, "nofm": nofm}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"정렬 완료 {len(changed)}건, 매니페스트 {manifest}")
        bad2, _ = scan()
        print(f"재검사 불일치 {len(bad2)}건")
        return 0 if not bad2 else 1
    if a.check:
        return 1 if bad else 0
    return 0
if __name__ == "__main__":
    sys.exit(main())
