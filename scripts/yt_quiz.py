#!/usr/bin/env python3
"""yt_quiz.py — 유튜브 요약 노트에서 퀴즈·플래시카드·OX 를 0원 규칙으로 만든다 (261217-RR06).

입력: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/유튜브노트/<id>.transcript.json  (rows: start, dur, text)
출력: 같은 폴더에 <id>.quiz.json  (문항 + 정답 + 근거 타임스탬프)
      같은 폴더에 <id>.quiz.md   (사람이 읽는 초안 · 검수 표 포함)

원칙
- LLM 없이 정규식·문장 규칙만 쓴다(0원).
- 모든 문항에 근거 타임스탬프(src)와 그 시점 자막 조각(src_text)을 붙인다.
- 검수: src 가 자막 범위 안이고, src_text 가 그 시점 자막에 실제로 있는지 대조한다.
- 공부방(study) 투입은 이 스크립트가 하지 않는다 — 검수 뒤 별도 단계.

쓰는 법
  python3 yt_quiz.py --all                # 모든 노트로 초안 생성 + 검수
  python3 yt_quiz.py <video_id>           # 한 편만
  python3 yt_quiz.py --check <video_id>   # 생성 없이 검수만
"""
import json
import os
import re
import sys

OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/유튜브노트"


def ts(sec):
    sec = int(sec)
    return f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def _num(x, default=None):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else default


def load(v):
    # 261220-1227: 영상번호로 노트 폴더 밖 파일을 읽고 쓰지 않는다
    if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", v):
        raise ValueError("영상번호 형식이 올바르지 않아요")
    p = os.path.join(OUT, v + ".transcript.json")
    d = json.load(open(p, encoding="utf-8"))
    rows = d.get("rows", []) if isinstance(d, dict) else []
    return rows if isinstance(rows, list) else []


def sentences(rows, gap=1.2, maxlen=140):
    """자막 조각을 문장 하나로 잇는다. (text, start) 목록."""
    out, buf, s0, last = [], [], None, None
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("text"), str):
            continue
        start = _num(r.get("start"))
        if start is None:
            continue
        t = r["text"].strip()
        if not t:
            continue
        if s0 is None:
            s0 = start
        buf.append(t)
        last = start + (_num(r.get("dur"), 0) or 0)
        joined = " ".join(buf)
        if joined.endswith((".", "?", "!", "다.", "요.", "죠.")) or len(joined) > maxlen:
            out.append((joined.strip(), s0))
            buf, s0 = [], None
    if buf:
        out.append((" ".join(buf).strip(), s0 or 0))
    return [(t, s) for t, s in out if 25 <= len(t) <= 220]


def _has_number(t):
    return bool(re.search(r"\d", t))


def make_ox(sents, rows):
    """OX: 참 문장 그대로(O) + 숫자 바꿈(X)."""
    items = []
    used = set()
    for t, s in sents:
        if t in used:
            continue
        used.add(t)
        items.append({"type": "OX", "q": t, "answer": "O", "src": s,
                      "src_text": _near(rows, s), "why": "자막 그대로"})
        m = re.search(r"(\d+(?:\.\d+)?)", t)
        if m and len(items) < 40:
            n = m.group(1)
            try:
                nv = str(int(float(n)) + 1) if "." not in n else n
            except ValueError:
                nv = n
            if nv != n:
                q = t[:m.start(1)] + nv + t[m.end(1):]
                items.append({"type": "OX", "q": q, "answer": "X", "src": s,
                              "src_text": _near(rows, s), "why": "숫자 %s→%s 바꿈" % (n, nv)})
    return items


def _near(rows, s, win=6):
    """s 시점 앞뒤 자막 조각을 붙인다."""
    near = [r["text"] for r in rows if isinstance(r, dict) and isinstance(r.get("text"), str)
            and _num(r.get("start")) is not None and _num(s) is not None
            and abs(r["start"] - s) <= win]
    return " ".join(near).strip()[:200]


def make_flash(sents, rows):
    """플래시카드: 문장에서 핵심 명사구(한글 2~8자 반복어)를 뽑아 '정의' 카드 골격."""
    from collections import Counter
    words = Counter()
    for t, _ in sents:
        for w in re.findall(r"[가-힣]{2,8}", t):
            if w in ("있습니다", "합니다", "이라고", "에서는", "그리고", "때문에", "같은", "저는"):
                continue
            words[w] += 1
    cards = []
    for w, _c in words.most_common(60):
        for t, s in sents:
            if w in t:
                cards.append({"type": "flash", "front": w, "back": t, "src": s,
                              "src_text": _near(rows, s)})
                break
        if len(cards) >= 20:
            break
    return cards


def check(v, items, rows):
    """검수: 모든 문항에 근거가 있고, 타임스탬프가 자막 범위 안이고, src_text가 실제 자막에 있는지."""
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    hay = " ".join(r["text"] for r in rows if isinstance(r.get("text"), str))
    starts = [r["start"] for r in rows if _num(r.get("start")) is not None]
    lo = min(starts, default=0)
    hi = max((r["start"] + (_num(r.get("dur"), 0) or 0) for r in rows
              if _num(r.get("start")) is not None), default=0)
    # 261220-1285: 빈 문항은 통과가 아니고, 깨진 모양은 충돌 대신 bad로 센다
    if not isinstance(items, list) or not items:
        return {"total": 0, "bad": 1, "bad_detail": [(0, "문항 없음")], "ok": False}
    bad = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            bad.append((i, "문항 모양 깨짐"))
            continue
        for _f in ("q", "answer", "front", "back"):
            if _f in it and (not isinstance(it[_f], str) or not it[_f].strip()):
                bad.append((i, "%s 글자 아님" % _f))
        s = it.get("src")
        if _num(s) is None:
            bad.append((i, "근거 타임스탬프 없음"))
            continue
        if not (lo - 1 <= s <= hi + 1):
            bad.append((i, "타임스탬프 범위 밖 %s" % s))
        st = it.get("src_text").strip() if isinstance(it.get("src_text"), str) else ""
        if not st:
            bad.append((i, "src_text 없음"))
        else:
            # src_text 조각 하나가 실제 자막 어딘가에 있어야 한다
            probe = st[:40]
            if probe and probe not in hay:
                bad.append((i, "src_text 가 자막과 불일치"))
    return {"total": len(items), "bad": len(bad), "bad_detail": bad[:10], "ok": len(bad) == 0}


def build(v):
    rows = load(v)
    if not rows:
        print(v, "no rows")
        return 1
    sents = sentences(rows)
    items = make_ox(sents, rows) + make_flash(sents, rows)
    rep = check(v, items, rows)
    # 261220-932: 빈 문항·검수 실패 초안은 기존 좋은 초안을 덮지 않는다
    if not items or not rep["ok"]:
        print("%s: 문항 %d, 검수 ok=%s (bad %d) — 기존 초안을 지키고 멈춰요" % (v, len(items), rep["ok"], rep["bad"]))
        return 1
    out = {"video": v, "counts": {"OX": sum(1 for x in items if x["type"] == "OX"),
                                 "flash": sum(1 for x in items if x["type"] == "flash")},
           "check": rep, "items": items}
    _jp = os.path.join(OUT, v + ".quiz.json")
    with open(_jp + ".tmp", "w", encoding="utf-8") as _f:
        json.dump(out, _f, ensure_ascii=False, indent=1)
    os.replace(_jp + ".tmp", _jp)
    lines = ["# 유튜브 노트 퀴즈 초안 · " + v,
             "", "- 원본: https://www.youtube.com/watch?v=" + v,
             "- 문항: OX %d · 플래시카드 %d" % (out["counts"]["OX"], out["counts"]["flash"]),
             "- 검수: 통과=%s (총 %d, 문제 %d)" % (rep["ok"], rep["total"], rep["bad"]),
             "- 공부방 투입: 검수 뒤 별도(이 파일은 초안)", ""]
    for i, it in enumerate(items, 1):
        if it["type"] == "OX":
            lines.append("%d. [OX] %s → 정답 **%s** · [%s](https://www.youtube.com/watch?v=%s&t=%ds)"
                         % (i, it["q"], it["answer"], ts(it["src"]), v, int(it["src"])))
        else:
            lines.append("%d. [카드] **%s** → %s · [%s](https://www.youtube.com/watch?v=%s&t=%ds)"
                         % (i, it["front"], it["back"][:120], ts(it["src"]), v, int(it["src"])))
    _mp = os.path.join(OUT, v + ".quiz.md")
    with open(_mp + ".tmp", "w", encoding="utf-8") as _f:
        _f.write("\n".join(lines) + "\n")
    os.replace(_mp + ".tmp", _mp)
    print("%s: OX %d, flash %d, check ok=%s (bad %d)" % (
        v, out["counts"]["OX"], out["counts"]["flash"], rep["ok"], rep["bad"]))
    return 0 if rep["ok"] else 1


def main():
    args = sys.argv[1:]
    # 261220-932: 도움말은 단독일 때만, 모르는 옵션은 성공으로 숨기지 않는다
    if args in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if args == ["--all"]:
        try:
            vs = sorted(f[:-16] for f in os.listdir(OUT) if f.endswith(".transcript.json"))
        except OSError as e:
            print("노트 폴더를 읽지 못했어요:", e)
            return 1
        if not vs:
            print("처리할 유튜브 노트가 없어요")
            return 1
        rc = 0
        for v in vs:
            try:
                rc |= build(v)
            except Exception as e:
                print(v, "ERR", e)
                rc = 1
        return rc
    if len(args) == 2 and args[0] == "--check" and not args[1].startswith("--"):
        v = args[1]
        try:
            rows = load(v)
            q = json.load(open(os.path.join(OUT, v + ".quiz.json"), encoding="utf-8"))
            items = q.get("items") if isinstance(q, dict) else None
            if not isinstance(items, list) or not items:
                print(json.dumps({"ok": False, "why": "퀴즈 문항이 비어 있어요"}, ensure_ascii=False))
                return 1
            r = check(v, items, rows)
        except Exception as e:
            print(json.dumps({"ok": False, "why": "%s: %s" % (type(e).__name__, str(e)[:120])}, ensure_ascii=False))
            return 1
        print(json.dumps(r, ensure_ascii=False)[:600])
        return 0 if r["ok"] and r["total"] else 1
    if len(args) == 1 and not args[0].startswith("-"):
        try:
            return build(args[0])
        except Exception as e:
            print(args[0], "ERR", e)
            return 1
    print(__doc__)
    print("잘못된 인자:", " ".join(args), file=sys.stderr)
    return 2


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
