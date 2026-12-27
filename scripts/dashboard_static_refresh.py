#!/usr/bin/env python3
"""dashboard_static_refresh.py — 대시보드 정적 JSON 정본 재생성 (261227 슬롯E).

왜: `state/compound_bypass_audit.json` 의 `stale_dashboard_json` 이 7일 넘은 대시보드 JSON 을
정체로 잡는다. 그중 PWA 매니페스트·스킬 한 줄 사전은 생산자가 없어 한 번 손으로 쓴 뒤 그대로였다.
이 스크립트가 매일 그 정본들을 다시 만들어(정규화·최신 스킬 반영) 정체를 없앤다.

하는 일
  1) PWA 매니페스트(manifest*.json): 앱 화면(<title>·theme-color)과 대조하고, 아이콘 파일이
     실제로 있는지 확인한 뒤 정본 JSON(키 정렬·2칸 들여쓰기)으로 다시 쓴다.
     - 매니페스트가 없는 값은 고치지 않는다(이름이 다르면 경고만 — 팀 보드는 긴 이름을 일부러 쓴다).
     - 아이콘 파일이 없으면 경고만(지우지 않는다).
  2) skills_kr.json(스킬 이름 → 쉬운 한글 한 줄): 지금 SKILL.md 가 있는 스킬만 남기고,
     빠진 스킬은 SKILL.md front-matter 설명을 한 줄로 넣는다. 수기 설명은 그대로 둔다.
     근원 폴더는 대시보드 스킬 화면(routes/legacy.py `_skill_roots`)과 같은 3곳이다.

롤백: DASHBOARD_STATIC_REFRESH_V1=0 → 아무것도 하지 않는다(1초 롤백).
사용: python3 dashboard_static_refresh.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).expanduser()
DASH = HOME / "services" / "runtime" / "dashboard"
SKILLS_KR = DASH / "skills_kr.json"
SKILL_ROOTS = [
    Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬"),
    Path.home() / "workspace" / "custom-skills",
    HOME / "skills",
]
SKILL_MD_MAX = 8000
DESC_MAX = 140

# 매니페스트 파일 이름 → 대표 화면(HTML). 없으면 None.
PAGE_OF = {
    "manifest-aptech.json": "aptech.html",
    "manifest-life.json": "life.html",
    "manifest-news.json": "news.html",
    "manifest-team.json": "team.html",
    "manifest-invest.json": "invest.html",
    "manifest-music.json": "music.html",
    "manifest-study.json": "study.html",
    "manifest-shift.json": "shift.html",
    "manifest-health.json": "health.html",
    "manifest-watch.json": "watch.html",
    "manifest-collab.json": "collab.html",
    "manifest-deck.json": "deck.html",
    "manifest.json": "home3.html",
}


def _on() -> bool:
    return os.environ.get("DASHBOARD_STATIC_REFRESH_V1", "1") != "0"


def _write_if_changed(path: Path, text: str, dry: bool) -> str:
    """정본 텍스트로 다시 쓴다. 내용이 같아도 mtime 은 갱신한다(정체 해소 = 실제 재생성).

    반환: "written" | "same"
    """
    old = path.read_text(encoding="utf-8") if path.exists() else None
    status = "same" if old == text else "written"
    if not dry:
        tmp = path.with_suffix(path.suffix + ".tmp_refresh")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    return status


def _page_meta(page: Path) -> dict:
    out = {"title": "", "theme": ""}
    try:
        head = page.read_text(encoding="utf-8", errors="ignore")[:8000]
    except OSError:
        return out
    m = re.search(r"<title>(.*?)</title>", head, re.S | re.I)
    if m:
        out["title"] = m.group(1).strip()
    m = re.search(r'<meta[^>]+name=["\']theme-color["\'][^>]*content=["\']([^"\']+)', head, re.I)
    if not m:
        m = re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*name=["\']theme-color["\']', head, re.I)
    if m:
        out["theme"] = m.group(1).strip()
    return out


def _audit_manifest(path: Path) -> list[str]:
    """매니페스트 하나를 읽고 확인한다. 고칠 수 없는 결함은 경고 줄로 돌려준다."""
    warns: list[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"{path.name}: 깨진 JSON ({type(exc).__name__}) — 건드리지 않음"]
    if not isinstance(data, dict):
        return [f"{path.name}: 객체가 아님 — 건드리지 않음"]
    for key in ("name", "short_name", "start_url", "display", "icons"):
        if not data.get(key):
            warns.append(f"{path.name}: 필수 값 없음({key})")
    for ic in data.get("icons") or []:
        src = str((ic or {}).get("src") or "")
        if not src.startswith("/"):
            continue
        if not (DASH / src.lstrip("/")).exists():
            warns.append(f"{path.name}: 아이콘 파일 없음({src})")
    page_name = PAGE_OF.get(path.name)
    if page_name:
        meta = _page_meta(DASH / page_name)
        if meta["title"] and data.get("name") and meta["title"] not in str(data["name"]):
            warns.append(f"{path.name}: 화면 제목('{meta['title']}')과 name('{data.get('name')}')이 다름")
        if meta["theme"] and data.get("theme_color") and meta["theme"].lower() != str(data["theme_color"]).lower():
            warns.append(f"{path.name}: theme_color({data.get('theme_color')})와 화면 meta({meta['theme']})가 다름")
    return warns


def refresh_manifests(dry: bool = False) -> dict:
    written = same = 0
    warns: list[str] = []
    for p in sorted(DASH.glob("manifest*.json")):
        w = _audit_manifest(p)
        warns.extend(w)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        st = _write_if_changed(p, text, dry)
        if st == "written":
            written += 1
        else:
            same += 1
    return {"written": written, "same": same, "warns": warns}


def _skill_dirs() -> dict[str, tuple[Path, Path]]:
    """name -> (SKILL.md, root). 대시보드 스킬 화면과 같은 규칙으로 훑는다."""
    out: dict[str, tuple[Path, Path]] = {}
    for root in SKILL_ROOTS:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "_")) and ".bak" not in d]
            if "SKILL.md" not in filenames:
                continue
            p = Path(dirpath) / "SKILL.md"
            out.setdefault(Path(dirpath).name, (p, root))
    return out


def _skill_desc(skill_md: Path) -> str:
    try:
        head = skill_md.read_text(encoding="utf-8", errors="replace")[:SKILL_MD_MAX]
    except OSError:
        return ""
    m = re.search(r"^---\s*$(.*?)^---\s*$", head, re.S | re.M)
    if m:
        fm = m.group(1)
        for key in ("index_description", "description"):
            km = re.search(r"^" + key + r":\s*(.+)$", fm, re.M)
            if km:
                v = km.group(1).strip().strip("'\"").strip()
                # 한 줄로: 여러 줄 따옴표 값은 첫 문장만 남긴다
                v = re.split(r"(?<=[.!?。])\s", v)[0].strip()
                if v:
                    return v[:DESC_MAX]
    for line in head.splitlines():
        s = line.strip()
        if not s or s.startswith(("---", "|", "```", "*", "- ")):
            continue
        if s.startswith("#"):
            s = s.lstrip("# ").strip()
        if s.startswith(">"):
            s = s.lstrip("> ").strip()
            if s.startswith("공용 스킬:"):
                continue
            if s.startswith("쉬운 한글 요약:"):
                s = s.split(":", 1)[1].strip()
        if s:
            return s[:DESC_MAX]
    return ""


def refresh_skills_kr(dry: bool = False) -> dict:
    try:
        cur = json.loads(SKILLS_KR.read_text(encoding="utf-8"))
        if not isinstance(cur, dict):
            cur = {}
    except Exception:  # noqa: BLE001
        cur = {}
    cur = {str(k): str(v) for k, v in cur.items() if str(k) and str(v)}
    live = _skill_dirs()
    kept = {k: v for k, v in cur.items() if k in live}
    dropped = sorted(set(cur) - set(kept))
    added = []
    for name, (md, _root) in live.items():
        if name in kept:
            continue
        d = _skill_desc(md)
        if d:
            kept[name] = d
            added.append(name)
    text = json.dumps(dict(sorted(kept.items())), ensure_ascii=False, indent=1) + "\n"
    st = _write_if_changed(SKILLS_KR, text, dry)
    return {"status": st, "total": len(kept), "kept": len(cur) - len(dropped),
            "dropped": dropped, "added": sorted(added)}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    if not _on():
        print("DASHBOARD_STATIC_REFRESH_V1=0 — skip")
        return 0
    if not DASH.is_dir():
        print(f"dashboard 없음: {DASH}", file=sys.stderr)
        return 1
    mf = refresh_manifests(dry)
    sk = refresh_skills_kr(dry)
    print(json.dumps({
        "dry_run": dry,
        "manifests": {"written": mf["written"], "same": mf["same"], "warns": mf["warns"]},
        "skills_kr": {"status": sk["status"], "total": sk["total"],
                      "dropped": len(sk["dropped"]), "added": len(sk["added"])},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
