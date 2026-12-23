#!/usr/bin/env python3
"""재생목록 통합 보고서 (티켓 261217-RR04, keyring1-1, 2026-12-18)

여러 유튜브 영상의 자막을 합쳐 한 보고서로 만든다.
  · 출처를 영상별로 구분 (V1/V2/..., 각 줄 끝에 [V2 3:12] 링크)
  · 교차 질문: 키워드가 어느 영상 몇 분에 나오는지 답한다
  · 난이도별 퀴즈 (쉬움/보통/어려움) + 정답 근거 타임스탬프

새 서비스 없음. 이미 돌고 있는 yt_note.py(자막→NAS) 와 yt_index.py(구간·키워드)를 그대로 쓴다.
로컬 규칙(TF-IDF)만 써서 토큰 비용 0. 원본 자막은 NAS 안에만 둔다.

사용:
  yt_playlist_report.py build <재생목록URL|list=id> [--slug s] [--max N] [--force]
  yt_playlist_report.py build --videos id1,id2,... --slug s
  yt_playlist_report.py list <재생목록URL>
  yt_playlist_report.py ask <slug> "질문"
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
YT_INDEX = os.path.join(SCRIPT_DIR, "yt_index.py")
YT_NOTE = os.path.join(SCRIPT_DIR, "yt_note.py")
LOAD_GATE = os.path.join(SCRIPT_DIR, "load_gate.sh")
YTDLP = os.path.expanduser("~/.hermes/hermes-agent/.venv/bin/yt-dlp")
NODE = "/home/fred9303/.local/bin/node"
BGUTIL = "http://127.0.0.1:4416"
NAS_NOTES = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/유튜브노트"
OUT_DIR = os.path.join(NAS_NOTES, "재생목록")


def _yi():
    spec = importlib.util.spec_from_file_location("yt_index", YT_INDEX)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ts(sec) -> str:
    # 261220-1315: 깨진·음수 시간은 충돌/음수표시 대신 0으로
    try:
        sec = max(0, int(float(sec or 0)))
    except (TypeError, ValueError, OverflowError):
        sec = 0
    return f"{sec//3600}:{(sec%3600)//60:02d}:{sec%60:02d}" if sec >= 3600 else f"{sec//60}:{sec%60:02d}"


def slugify(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_가-힣-]+", "_", str(s or "").strip())
    return s.strip("_")[:60] or "playlist"


def load_gate():
    try:
        r = subprocess.run(["bash", LOAD_GATE, "--json"], capture_output=True, text=True, timeout=10)
        d = json.loads((r.stdout or "{}").strip().splitlines()[-1])
        return d.get("code", 0), d.get("route", "?")
    except Exception:
        return 0, "?"


def _ytdlp_base():
    return [YTDLP, "--no-warnings", "--js-runtimes", "node:" + NODE,
            "--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL}"]


def playlist_items(url: str, limit: int = 0) -> tuple[str, list[dict]]:
    """재생목록 → (제목, [{id,title,duration,channel}])"""
    cmd = _ytdlp_base() + ["--flat-playlist", "--print",
                           "%(playlist_title)s\t%(id)s\t%(title)s\t%(duration)s\t%(channel)s", url]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    items, ptitle = [], ""
    for line in (r.stdout or "").splitlines():
        f = line.split("\t")
        if len(f) < 5 or not f[1]:
            continue
        if not ptitle and f[0] not in ("", "NA", "None"):
            ptitle = f[0]
        try:
            dur = int(float(f[3])) if f[3] not in ("NA", "None", "") else 0
        except Exception:
            dur = 0
        items.append({"id": f[1], "title": f[2] if f[2] not in ("NA", "None") else f[1],
                      "duration": dur, "channel": f[4] if f[4] not in ("NA", "None") else ""})
        if limit and len(items) >= limit:
            break
    if not ptitle:
        ptitle = "재생목록 보고서"
    return ptitle, items


def ensure_transcript(vid: str, force: bool = False) -> tuple[list[dict], str]:
    """NAS 자막 JSON 이 있으면 쓰고, 없으면 yt_note.py 로 받는다."""
    yi = _yi()
    if not force:
        rows = yi.rows_from_nas(vid)
        if rows:
            return rows, "nas"
    try:
        subprocess.run([sys.executable, YT_NOTE, vid] + (["--force"] if force else []),
                       capture_output=True, text=True, timeout=240)
    except Exception as exc:
        print(f"[warn] yt_note.py {vid}: {exc}", file=sys.stderr)
    rows = yi.rows_from_nas(vid)
    return rows, ("nas" if rows else "없음")


def _seg_hit(seg: dict, kw: str) -> int:
    t = (seg.get("text") or "") + " " + (seg.get("summary") or "")
    return t.count(kw)


def build(args):
    code, route = load_gate()
    print(f"[부하 게이트] {route} (code {code})")
    if code >= 2 and not args.force:
        print("부하가 높아 지금은 시작하지 않습니다(load_gate CLOUD_ONLY). --force 로만 진행.")
        return 2

    if args.videos:
        ids = [v.strip() for v in args.videos.split(",") if v.strip()]
        ptitle = args.title or f"{len(ids)}개 영상 통합"
        pslug = args.slug or slugify("videos_" + "_".join(ids[:3]))
        if args.max:
            ids = ids[:args.max]
        pl_url = "https://www.youtube.com/playlist?list=" + pslug if args.slug else ""
        items = [{"id": v, "title": v, "duration": 0, "channel": ""} for v in ids]
    else:
        url = args.target
        m = re.search(r"list=([\w-]+)", url)
        pslug = args.slug or (m.group(1) if m else slugify(url))
        ptitle, items = playlist_items(url, args.max)
        pl_url = url
    if not items:
        print("재생목록에서 영상을 못 읽었습니다:", args.target)
        return 3
    print(f"[재생목록] 「{ptitle}」 영상 {len(items)}개")

    yi = _yi()
    videos, fails = [], []
    for i, it in enumerate(items, 1):
        vid = it["id"]
        rows, src = ensure_transcript(vid, force=args.force)
        if not rows:
            fails.append({"id": vid, "title": it["title"]})
            continue
        title = it["title"] if it["title"] and it["title"] != vid else vid
        segs, vkw = yi.build_segments(rows, title)
        dur = it.get("duration") or int(max(r["start"] + (r.get("dur") or 0) for r in rows))
        videos.append({"code": f"V{i}", "idx": i, "id": vid, "title": title,
                       "channel": it.get("channel") or "", "dur": dur, "rows": len(rows),
                       "segs": segs, "kw": vkw, "src": src})
        print(f"  {i}/{len(items)} {vid} · {len(rows)}줄 · 구간 {len(segs)}개 · {src}")
        if args.pace and i < len(items):
            time.sleep(args.pace)

    if not videos:
        print("자막을 얻은 영상이 없습니다.")
        return 4

    rep = render_report(ptitle, pslug, pl_url, videos, fails)
    os.makedirs(OUT_DIR, exist_ok=True)
    md_path = os.path.join(OUT_DIR, f"{pslug}.md")
    json_path = os.path.join(OUT_DIR, f"{pslug}.index.json")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(rep["md"])
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump({"slug": pslug, "title": ptitle, "made": rep["made"], "videos": rep["index"]},
                  fh, ensure_ascii=False)

    print("\n== 완료 ==")
    print("보고서:", md_path, f"({len(rep['md'])}자)")
    print("색인:", json_path)
    print("영상:", len(videos), "실패:", len(fails))
    print("교차 질문:", rep["n_cross"], "퀴즈: 쉬움", rep["n_quiz"]["쉬움"],
          "보통", rep["n_quiz"]["보통"], "어려움", rep["n_quiz"]["어려움"])
    print("검수 일치:", rep["check_ok"], "/", rep["check_total"])
    return 0


def render_report(ptitle, pslug, pl_url, videos, fails):
    made = datetime.date.today().isoformat()
    by_kw = {}   # kw -> list[(v, seg)]
    for v in videos:
        for kw in v["kw"]:
            for s in v["segs"]:
                if _seg_hit(s, kw) > 0 and all(x[0]["id"] != v["id"] for x in by_kw.get(kw, [])):
                    by_kw.setdefault(kw, []).append((v, s))
                    break
    for kw in by_kw:
        by_kw[kw].sort(key=lambda x: -_seg_hit(x[1], kw))

    # 주제: 두 편 이상에 나오는 키워드 우선
    BADKW = {"음악", "으", "아", "어", "그", "이", "저", "것", "수", "때", "거", "좀", "더", "뭐"}
    themes = sorted([k for k in by_kw if k not in BADKW and len(k) >= 2],
                    key=lambda k: (-len(by_kw[k]), -sum(_seg_hit(s, k) for _, s in by_kw[k])))[:12]

    lines = []
    total_dur = sum(v["dur"] for v in videos)
    lines += [f"# 재생목록 통합 보고서 · {ptitle}", "",
              f"- 만든 날: {made} · 원본: {pl_url or '(영상 목록 직접 지정)'}",
              f"- 영상 {len(videos)}개 (자막 없는 영상 {len(fails)}개 제외) · 합계 길이 {ts(total_dur)}",
              "- 출처 표기: `[V2 3:12]` = 아래 「영상 목록」의 V2 영상 3분 12초. 링크를 누르면 그 지점이 열린다.",
              "- 방식: yt_note(자막→NAS) + yt_index(구간·키워드) 재사용. 로컬 규칙 요약, 외부로 안 보냄.",
              "", "## 영상 목록"]
    for v in videos:
        lines.append(f"- **{v['code']}** 「{v['title']}」 · {v['channel'] or '채널 미상'} · {ts(v['dur'])} · "
                     f"[열기](https://www.youtube.com/watch?v={v['id']})")
    if fails:
        lines.append("- 자막 없어서 제외: " + ", ".join(f"{x['title']}({x['id']})" for x in fails))

    lines += ["", "## 한눈에 보기"]
    for kw in themes[:5]:
        vv = by_kw[kw]
        heads = "; ".join(f"{v['code']} [{s['ts']}](https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s)"
                          for v, s in vv[:3])
        lines.append(f"- **{kw}** — {len(vv)}개 영상: {heads}")

    lines += ["", "## 주제별 교차 정리"]
    multi = [k for k in themes if len(by_kw[k]) >= 2]
    show = multi if multi else themes
    if len(show) < 4:
        show = show + [k for k in themes if k not in show][:4 - len(show)]
    for i, kw in enumerate(show[:8], 1):
        vv = by_kw[kw]
        lines.append(f"### {i}. {kw} ({len(vv)}개 영상)")
        for v, s in vv[:4]:
            lines.append(f"- {v['code']} 「{v['title']}」 [{s['ts']}](https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s) "
                         f"— {s['summary'][:110]}")

    # ---------- 교차 질문 ----------
    cross = []
    for kw in themes:
        vv = by_kw[kw]
        if len(vv) < 2:
            continue
        # 가장 강한 영상 하나 + 다른 영상 하나
        q = f"「{kw}」는 어느 영상 어느 시각에 나오나요?"
        ans = [f"{v['code']} 「{v['title']}」 [{s['ts']}](https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s)"
               for v, s in vv[:3]]
        cross.append((q, ans))
        if len(cross) >= 8:
            break
    lines += ["", "## 교차 질문 (영상 가로지르기)"]
    for n, (q, ans) in enumerate(cross, 1):
        lines.append(f"{n}. Q. {q}")
        lines.append("   - A. " + " / ".join(ans))

    # ---------- 난이도별 퀴즈 ----------
    BAD = {"음악", "으", "아", "어", "그", "이", "저", "것", "수", "때", "거", "좀", "더", "뭐", "네", "예"}
    def _good(k):
        return len(k) >= 2 and k not in BAD
    quiz = {"쉬움": [], "보통": [], "어려움": []}
    # 쉬움: 영상별 최상위 키워드
    for v in videos:
        kw = next((k for k in v["kw"] if _good(k)), None)
        if not kw:
            continue
        s = next((s for s in v["segs"] if _seg_hit(s, kw) > 0), v["segs"][0])
        quiz["쉬움"].append((f"{v['code']} 「{v['title']}」 영상에서 가장 자주 나온 주제어(두 글자 이상)는?",
                             f"{kw} · {v['code']} [{s['ts']}](https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s)"))
    # 보통: 빈칸 채우기 (구간 요약에서 키워드 하나 가리고, 빈칸 앞뒤만 보여 준다)
    for v in videos:
        used = 0
        for s in v["segs"]:
            if used >= 2:
                break
            cand = [k for k in s["keywords"] if _good(k) and k in s["text"] and k in s["summary"]]
            if not cand:
                continue
            kw = cand[0]
            i = s["summary"].find(kw)
            lo = max(0, i - 30)
            hi = min(len(s["summary"]), i + len(kw) + 40)
            frag = ("…" if lo else "") + s["summary"][lo:i] + "____" + s["summary"][i + len(kw):hi] + ("…" if hi < len(s["summary"]) else "")
            quiz["보통"].append((f"{v['code']} [{s['ts']}] 요약 빈칸: {frag}",
                                 f"{kw} · {v['code']} [{s['ts']}](https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s)"))
            used += 1
    # 어려움: 두 영상 이상에 나온 키워드 → 두 곳의 영상·시각
    for kw in themes:
        if not _good(kw):
            continue
        vv = by_kw[kw]
        if len(vv) < 2:
            continue
        q = f"「{kw}」를 다룬 영상 두 곳과 각 시각을 쓰시오."
        a = " / ".join(f"{v['code']} [{s['ts']}](https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s)" for v, s in vv[:3])
        quiz["어려움"].append((q, a))
        if len(quiz["어려움"]) >= 8:
            break
    for k in quiz:
        quiz[k] = quiz[k][:8]

    lines += ["", "## 난이도별 퀴즈"]
    for lvl in ("쉬움", "보통", "어려움"):
        lines.append(f"### {lvl} ({len(quiz[lvl])}문항)")
        for n, (q, a) in enumerate(quiz[lvl], 1):
            lines.append(f"{n}. Q. {q}")
        lines.append("")
        lines.append("<details><summary>정답 보기</summary>")
        for n, (q, a) in enumerate(quiz[lvl], 1):
            lines.append(f"{n}. A. {a}")
        lines.append("</details>")

    # ---------- 검수 ----------
    def _ok(a):
        m = re.search(r"\[(\d+):(\d{2})(?::(\d{2}))?\]", a)
        return bool(m)
    allq = [a for lvl in quiz for _, a in quiz[lvl]] + [a for _, ans in cross for a in ans]
    ok = sum(1 for a in allq if _ok(a))
    n_quiz = {k: len(v) for k, v in quiz.items()}
    lines += ["", "## 검수",
              f"- 정답·근거 타임스탬프 형식 일치 {ok}/{len(allq)}",
              f"- 자막 있는 영상 {len(videos)}/{len(videos)+len(fails)} · 구간 {sum(len(v['segs']) for v in videos)}개",
              "- 자동 생성 퀴즈는 검수용 초안이다. 공부방 투입 전 사람이 한 번 읽는다."]

    md = "\n".join(lines) + "\n"
    index = [{"code": v["code"], "id": v["id"], "title": v["title"], "channel": v["channel"],
              "dur": v["dur"], "kw": v["kw"],
              "segs": [{"ts": s["ts"], "start_sec": s["start_sec"], "end_sec": s["end_sec"],
                        "summary": s["summary"], "keywords": s["keywords"], "text": (s["text"] or "")[:800]}
                       for s in v["segs"]]} for v in videos]
    return {"md": md, "index": index, "made": made, "n_cross": len(cross), "n_quiz": n_quiz,
            "check_ok": ok, "check_total": len(allq)}


def cmd_list_pl(a):
    t, items = playlist_items(a.target)
    print(f"{t} · 영상 {len(items)}개")
    for i, it in enumerate(items, 1):
        print(f"  {i}. {it['id']} · {it['title']} · {ts(it['duration'])}")


def cmd_ask(args):
    path = os.path.join(OUT_DIR, f"{slugify(args.slug)}.index.json")
    if not os.path.exists(path):
        print("그 이름의 보고서가 없습니다:", path)
        return 2
    try:
        d = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        print("보고서 색인을 읽지 못했습니다:", path)
        return 2
    if not isinstance(d, dict) or not isinstance(d.get("videos"), list):
        print("보고서 색인 형식이 이상합니다:", path)
        return 2
    yi = _yi()
    toks = [t for t in yi.tokens(args.question) if len(t) >= 2][:8]
    if not toks:
        print("질문에서 찾을 낱말이 없습니다.")
        return 3
    scored = []
    for v in d["videos"]:
        if not isinstance(v, dict):
            continue
        for s in v.get("segs") if isinstance(v.get("segs"), list) else []:
            if not isinstance(s, dict):
                continue
            txt = (s.get("text") or "") + " " + (s.get("summary") or "")
            hit = sum(1 for k in s["keywords"] if k in toks)
            cnt = sum(txt.count(t) for t in toks)
            score = cnt + hit * 3
            if score:
                scored.append((score, v, s))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        print("보고서 안에서 그 낱말을 찾지 못했습니다(확인 못 함).")
        return 4
    print(f"질문: {args.question}")
    seen = set()
    n = 0
    for sc, v, s in scored:
        key = (v["code"], s["ts"])
        if key in seen:
            continue
        seen.add(key)
        print(f"- {v['code']} 「{v['title']}」 [{s['ts']}] "
              f"https://www.youtube.com/watch?v={v['id']}&t={s['start_sec']}s")
        print(f"  {s['summary'][:160]}")
        n += 1
        if n >= 3:
            break
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("target", nargs="?", default="")
    b.add_argument("--videos", default="")
    b.add_argument("--slug", default="")
    b.add_argument("--title", default="")
    b.add_argument("--max", type=int, default=0)
    b.add_argument("--force", action="store_true")
    b.add_argument("--pace", type=float, default=0.0)
    b.set_defaults(fn=build)
    l = sub.add_parser("list")
    l.add_argument("target")
    l.set_defaults(fn=lambda a: cmd_list_pl(a))
    a = sub.add_parser("ask")
    a.add_argument("slug")
    a.add_argument("question")
    a.set_defaults(fn=cmd_ask)
    args = ap.parse_args()
    # 261220-1315: 음수 한도·간격은 조회 전에 막는다
    if getattr(args, "max", 0) < 0 or not math.isfinite(getattr(args, "pace", 0.0)) or getattr(args, "pace", 0.0) < 0:
        ap.error("--max와 --pace는 0 이상이어야 합니다")
    return args.fn(args) or 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
