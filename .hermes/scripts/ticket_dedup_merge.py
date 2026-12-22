#!/usr/bin/env python3
"""0토큰 유사 티켓 입구 합체 + 24시간 쿨다운 + 사후 병합기 (삭제 0건)."""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

Q_ROOT = Path.home() / ".hermes/local_queue/백로그_큐"
WAIT_DIR = Q_ROOT / "대기"
PROP_DIR = Q_ROOT / "제안함"
INPROG_DIR = Q_ROOT / "진행중"
DONE_DIR = Q_ROOT / "완료"
DUP_HOLD_DIR = Q_ROOT / "보류_중복정리"  # 병합된 중복은 완료가 아니다: 대표가 끝나야 총괄이 확인한다
COOLDOWN_PATH = Path.home() / ".hermes/state/dedup_cooldown.json"


def _meta(text: str) -> dict:
    m = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    m[k.strip()] = v.strip().strip('"').strip("'")
    # 머리말이 두 겹인 티켓(자동채움 블록 뒤 실제 머리말)도 읽는다. 안 읽으면 선행·제목을 놓쳐 별개 일을 병합한다.
    known = ("id", "title", "depends_on", "waiting_for", "resume_after", "blocked_reason", "stage", "role_stage", "files", "target_file", "priority", "prio")
    for line in text.splitlines()[:80]:
        mm = re.match(r"^(" + "|".join(known) + r"):\s*(.+)$", line)
        if mm and not m.get(mm.group(1)):
            m[mm.group(1)] = mm.group(2).strip().strip('"').strip("'")
    return m


def _tokens(s: str) -> set:
    s = re.sub(r"\[[^\]]+\]", " ", s)
    s = re.sub(r"[^\w가-힣]+", " ", s.lower())
    stop = {"티켓", "자동", "추가", "수정", "개선", "연결", "정리", "확인", "후속", "선작업", "체크", "프리셋"}
    return {t for t in s.split() if len(t) >= 2 and t not in stop}


def _norm_files(f: str) -> set:
    if not f:
        return set()
    out = set()
    for it in re.split(r"[,\s]+", f.strip()):
        it = it.strip().strip("`")
        if it and it not in ("없음", "none", "-", "N/A"):
            out.add(Path(it).name)
    return out


def _load_cd() -> dict:
    try:
        return json.loads(COOLDOWN_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cd(d: dict):
    COOLDOWN_PATH.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    clean = {k: v for k, v in d.items() if now - float(v) < 86400}
    COOLDOWN_PATH.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")


def gate_or_append(title: str, files: str = "", body_line: str = "", cluster_key: str = "", cooldown_sec: int = 86400) -> dict:
    """새 티켓 발행 전 입구 게이트:
    1) 24시간 동일 cluster_key 쿨다운이면 생성 차단
    2) 대기/진행중/제안함에 동일 files + 유사 제목 열린 티켓이 있으면 체크리스트(- [ ]) 1줄만 append
    반환: {"merged": bool, "reason": str, "target": str}
    """
    now_ts = time.time()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    cd = _load_cd()
    if cluster_key and now_ts - float(cd.get(cluster_key, 0)) < cooldown_sec:
        return {"merged": True, "reason": "cooldown_24h", "target": cluster_key}

    new_files = _norm_files(files)
    new_toks = _tokens(title)
    for d in (INPROG_DIR, WAIT_DIR, PROP_DIR):
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            m = _meta(txt)
            efiles = _norm_files(m.get("files") or m.get("target_file") or "")
            etoks = _tokens(m.get("title") or p.stem)
            same_file = bool(new_files & efiles)
            inter = len(new_toks & etoks)
            union = len(new_toks | etoks) or 1
            if (same_file and inter >= 2 and inter / union >= 0.25) or (inter / union >= 0.45 and inter >= 3):
                line = body_line.strip() or title
                if line not in txt:
                    p.write_text(txt.rstrip() + f"\n- [ ] ({now_str} 입구합체) {line}\n", encoding="utf-8")
                if cluster_key:
                    cd[cluster_key] = now_ts
                    _save_cd(cd)
                return {"merged": True, "reason": "appended_existing", "target": str(p)}

    if cluster_key:
        cd[cluster_key] = now_ts
        _save_cd(cd)
    return {"merged": False, "reason": "allow_new", "target": ""}


def find_clusters(target_dir: Path):
    items = []
    for p in sorted(target_dir.glob("*.md")):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        m = _meta(txt)
        tid = m.get("id") or p.stem.split("_", 1)[0]
        title = m.get("title") or p.stem
        try:
            prio = int(re.sub(r"\D", "", m.get("priority") or m.get("prio") or "2") or "2")
        except ValueError:
            prio = 2
        files = _norm_files(m.get("files") or m.get("target_file") or "")
        toks = _tokens(title)
        items.append({"path": p, "id": tid, "title": title, "prio": prio, "files": files, "toks": toks, "text": txt, "meta": m})

    used = set()
    clusters = []
    for i in range(len(items)):
        if i in used:
            continue
        grp = [items[i]]
        for j in range(i + 1, len(items)):
            if j in used:
                continue
            a, b = items[i], items[j]
            inter = len(a["toks"] & b["toks"])
            union = len(a["toks"] | b["toks"]) or 1
            jac = inter / union
            # 2026-12-22: 같은 파일+토큰2개 기준이 별개 일(Q91/SYS3/PROP-650)을 완료로 닫았다.
            # 제목이 실제로 닮은 경우만 중복 후보로 본다.
            if jac >= 0.60 and inter >= 3:
                grp.append(b)
                used.add(j)
        if len(grp) >= 2:
            used.add(i)
            grp.sort(key=lambda x: (x["prio"], x["id"]))
            clusters.append(grp)
    return clusters


_done_cache = {}

def _is_done(tid: str) -> bool:
    if tid not in _done_cache:
        _done_cache[tid] = any(DONE_DIR.rglob(f"*{tid}*.md")) if DONE_DIR.is_dir() else False
    return _done_cache[tid]


def _dep_ids(meta: dict) -> list:
    raw = " ".join(str(meta.get(k, "")) for k in ("depends_on", "waiting_for"))
    return [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-]*", raw) if "-" in t or "_" in t]


def merge_block_reason(dup: dict, rep: dict) -> str:
    """병합으로 닫으면 안 되는 경우만 막는다(본질 가드). 빈 문자열이면 병합 가능."""
    inter = len(dup["toks"] & rep["toks"])
    union = len(dup["toks"] | rep["toks"]) or 1
    jac = inter / union
    if jac < 0.60 or inter < 3:
        return f"별개 일로 보임(제목 닮음 {jac:.2f})"
    deps = _dep_ids(dup.get("meta", {}))
    if rep["id"] in deps:
        return "대표가 이 일의 선행이라 순서가 있는 별개 일"
    unmet = [d for d in deps if not _is_done(d)]
    if unmet:
        return f"선행 미완 {','.join(unmet)}"
    resume = str(dup.get("meta", {}).get("resume_after", "")).strip()
    if resume[:10] > datetime.now().strftime("%Y-%m-%d"):
        return f"다시 볼 날 {resume[:10]} 전"
    if str(dup.get("meta", {}).get("blocked_reason", "")).strip():
        return "막힌 사유가 적혀 있음"
    stage = str(dup.get("meta", {}).get("stage", "")) + str(dup.get("meta", {}).get("role_stage", ""))
    if ("검수" in dup["title"] or "자동검사" in dup["title"] or "검수" in stage) and jac < 0.90:
        return "검수 전 일을 다른 일로 병합해 닫을 수 없음"
    return ""


def run_merge(folder_name: str, apply: bool) -> int:
    tdir = Q_ROOT / folder_name
    if not tdir.is_dir():
        return 0
    DUP_HOLD_DIR.mkdir(parents=True, exist_ok=True)
    clusters = find_clusters(tdir)
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
    merged_cnt = 0
    blocked_cnt = 0
    print(f"[{folder_name}] CLUSTERS: {len(clusters)}")
    for grp in clusters:
        rep = grp[0]
        dups = grp[1:]
        print(f"  * 대표 [{rep['id']}] {rep['title'][:45]} <-- 합침 후보 {len(dups)}건")
        add_lines = []
        for d in dups:
            reason = merge_block_reason(d, rep)
            if reason:
                blocked_cnt += 1
                print(f"    - 차단 [{d['id']}]: {reason} (그대로 둠)")
                continue
            if apply:
                # 대표가 아직 안 끝났으므로 중복을 완료로 닫지 않는다. 중복보류로 옮겨 되돌릴 수 있게 한다.
                dest = DUP_HOLD_DIR / d["path"].name
                if dest.exists():
                    dest = DUP_HOLD_DIR / f"{d['path'].stem}_{now[:10].replace('-', '')}{d['path'].suffix}"
                d_txt = d["text"] + f"\n- {now} ticket_dedup_merge: 대표 티켓 `{rep['id']}`와 중복이라 보류_중복정리로 옮김(완료 아님, 대표 완료 뒤 총괄 확인).\n"
                dest.write_text(d_txt, encoding="utf-8")
                d["path"].unlink()
                add_lines.append(f"- [ ] `{d['id']}`: {d['title']}")
                merged_cnt += 1
        if apply and add_lines:
            rep["path"].write_text(rep["text"].rstrip() + f"\n\n## 자동 병합된 유사 티켓 ({now})\n" + "\n".join(add_lines) + "\n", encoding="utf-8")
    if apply:
        print(f"[{folder_name}] MERGED_TO_DUPHOLD: {merged_cnt} BLOCKED: {blocked_cnt}")
    return merged_cnt


def selftest():
    r1 = gate_or_append("없는테스트파일제목XYZ", files="__nonexistent__.py", cluster_key="__selftest_ck__")
    assert r1["merged"] is False
    r2 = gate_or_append("없는테스트파일제목XYZ2", files="__nonexistent__.py", cluster_key="__selftest_ck__")
    assert r2["merged"] is True and r2["reason"] == "cooldown_24h"
    cd = _load_cd()
    cd.pop("__selftest_ck__", None)
    _save_cd(cd)
    print("DEDUP_SELFTEST_OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="대기", choices=["대기", "제안함", "보류"])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
    elif args.all:
        tot = sum(run_merge(d, args.apply) for d in ("대기", "제안함", "보류"))
        print(f"ALL_MERGED: {tot}")
    else:
        run_merge(args.dir, args.apply)
