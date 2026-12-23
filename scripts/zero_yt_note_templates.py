#!/usr/bin/env python3
"""유튜브 전용 노트 양식 3종 생성·검증기 (261217-RR03)

지원 양식:
- lecture (강의): 한눈에 3줄 + 용어표 + 자가점검 3문항 + 순서 본문
- tutorial (튜토리얼): 한눈에 3줄 + 준비물 + 장면 플레이북
- invest_interview (투자·인터뷰): 한눈에 3줄 + 주장 + 근거 + 위험 + 액션아이템 (매수·매도 판단 금지)

지원 모드:
- deep: 전체 구간 기반 상세 노트
- core: deep 길이의 1/3 이하로 압축한 핵심 노트

네트워크 다운로드 기능 없음. 로컬 자막 JSON(*.transcript.json)만 읽는다.
기본 동작은 미리보기(dry-run)이며, --apply 옵션일 때만 파일로 저장한다.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sys

SEG_SEC = 150  # 2분 30초 구간
VALID_KINDS = ("lecture", "tutorial", "invest_interview")


def fmt_ts(sec):
    sec = max(0, int(sec))
    if sec >= 3600:
        return f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"
    return f"{sec // 60}:{sec % 60:02d}"


def ts_link(vid, sec):
    return f"[{fmt_ts(sec)}](https://www.youtube.com/watch?v={vid}&t={int(sec)}s)"


def load_transcript(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    vid = data.get("video") or os.path.basename(path).split(".")[0]
    rows = data.get("rows", [])
    return vid, rows


def group_segments(rows, seg_sec=SEG_SEC):
    segs = {}
    for r in rows:
        start = float(r.get("start", 0))
        idx = int(start // seg_sec)
        segs.setdefault(idx, []).append(r)
    result = []
    for k in sorted(segs):
        start = k * seg_sec
        text = " ".join(x.get("text", "").replace("\n", " ").strip() for x in segs[k]).strip()
        result.append((k + 1, start, text))
    return result


def extract_keywords(segs, limit=5):
    freq = {}
    stop = {
        "그리고", "그래서", "하지만", "그런데", "입니다", "있습니다", "합니다", "것입니다",
        "때문에", "부분", "경우", "정도", "생각", "공부", "준비", "많이", "이제", "같습니다",
        "저는", "제가", "있는", "하는", "되는", "대한", "위해", "통해", "하고", "해서", "있고",
        "없고", "좋은", "같은", "이런", "그런", "원래", "일단", "약간", "가장", "정말", "진짜",
    }
    for _, _, txt in segs:
        for w in re.findall(r"[가-힣A-Za-z0-9]{2,12}", txt):
            stem = re.sub(r"(은|는|이|가|을|를|의|에|로|와|과|도|만)$", "", w)
            if len(stem) < 2 or stem in stop or w in stop or stem.isdigit():
                continue
            freq[stem] = freq.get(stem, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    return [w for w, _ in ranked[:limit]]


def pick_summary_lines(vid, segs):
    if not segs:
        return ["1. 자막 없음 (미확인)", "2. 자막 없음 (미확인)", "3. 자막 없음 (미확인)"]
    picks = [segs[0]]
    if len(segs) >= 3:
        picks.append(segs[len(segs) // 2])
    else:
        picks.append(segs[-1])
    picks.append(segs[-1])
    lines = []
    for i, (_, st, txt) in enumerate(picks[:3], 1):
        snippet = txt[:90].rstrip() + ("..." if len(txt) > 90 else "")
        lines.append(f"{i}. {snippet} {ts_link(vid, st)}")
    return lines


def build_deep(kind, vid, segs, title=None):
    today = datetime.date.today().isoformat()
    label = {"lecture": "강의", "tutorial": "튜토리얼", "invest_interview": "투자·인터뷰"}[kind]
    head_title = title or vid
    lines = [
        f"# [유튜브 {label} 노트] {head_title}",
        "",
        f"- 원본: https://www.youtube.com/watch?v={vid}",
        f"- 형식: {label} · 딥 버전 · 만든 날: {today} · 구간 {len(segs)}개",
    ]
    if kind == "invest_interview":
        lines.append("- 주의: 개인 학습 정리용이며 매수·매도 판단을 하지 않습니다. 숫자·날짜·이름은 원본 대조 필수(미확인은 미확인 표기).")
    lines += ["", "## 한눈에 3줄"] + pick_summary_lines(vid, segs)

    kws = extract_keywords(segs, limit=6)
    first_ts = ts_link(vid, segs[0][1]) if segs else "[0:00]"

    if kind == "lecture":
        lines += ["", "## 용어표", "| 용어 | 쉬운 뜻 (원본 대조 후 보완) | 처음 나온 시점 |", "| --- | --- | --- |"]
        for kw in (kws[:5] or ["핵심용어"]):
            kw_ts = first_ts
            for _, st, txt in segs:
                if kw in txt:
                    kw_ts = ts_link(vid, st)
                    break
            lines.append(f"| {kw} | 영상 맥락 기준 설명 작성 필요 (미확인) | {kw_ts} |")
        lines += ["", "## 자가점검 3문항"]
        for idx in range(3):
            seg = segs[min(idx, len(segs) - 1)] if segs else (1, 0, "미확인")
            lines.append(f"{idx + 1}. 구간 {seg[0]} 핵심 내용을 쉬운 말로 설명할 수 있는가? — 확인 시점: {ts_link(vid, seg[1])}")
        lines += ["", "## 순서 본문 (구간별)"]
        for idx, st, txt in segs:
            excerpt = txt[:280].rstrip() + ("..." if len(txt) > 280 else "")
            lines += [f"", f"### {ts_link(vid, st)} 구간 {idx}", f"- 요지: {excerpt} {ts_link(vid, st)}"]

    elif kind == "tutorial":
        lines += [
            "",
            "## 준비물",
            f"- 도구·환경: {', '.join(kws[:3]) if kws else '미확인'} (자막 대조 필요)",
            "- 사전 조건: 미확인 (영상 초반 안내 확인)",
            "",
            "## 장면 플레이북",
        ]
        for idx, st, txt in segs:
            excerpt = txt[:260].rstrip() + ("..." if len(txt) > 260 else "")
            lines.append(f"{idx}. {ts_link(vid, st)} 단계 {idx} — {excerpt}")

    elif kind == "invest_interview":
        lines += ["", "## 주장"]
        for idx, st, txt in segs[:max(1, len(segs) // 2 + 1)]:
            excerpt = txt[:200].rstrip() + ("..." if len(txt) > 200 else "")
            lines.append(f"- 구간 {idx} 주장: {excerpt} {ts_link(vid, st)}")
        lines += ["", "## 근거 (원본 숫자·날짜·이름 대조)"]
        for idx, st, txt in segs:
            nums = re.findall(r"\d+(?:[.,]\d+)?%?", txt)
            num_note = f"언급 수치 후보: {', '.join(nums[:5])}" if nums else "수치 언급 미확인"
            lines.append(f"- 구간 {idx} ({num_note}): {txt[:160].rstrip()} {ts_link(vid, st)}")
        lines += [
            "",
            "## 위험 (반대 시각·전제 조건)",
            f"- 영상 내 반대 시각·리스크 언급 여부: 미확인 (원본 대조 필요) {first_ts}",
            "- 투자 판단 유의: 단일 영상 주장을 근거로 매수·매도를 결정하지 않음.",
            "",
            "## 액션아이템 (확인용 · 매매 지시 아님)",
            "1. 언급된 수치·날짜·고유명사를 공식 공시·원본 자료와 대조하기",
            "2. 반대 의견이나 반례 자료를 추가로 찾아 균형 맞추기",
        ]

    return "\n".join(lines).strip() + "\n"


def build_core(kind, vid, segs, deep_text, title=None):
    today = datetime.date.today().isoformat()
    label = {"lecture": "강의", "tutorial": "튜토리얼", "invest_interview": "투자·인터뷰"}[kind]
    head_title = title or vid
    max_chars = max(120, len(deep_text) // 3)

    lines = [
        f"# [유튜브 {label} 핵심] {head_title}",
        f"- 원본: https://www.youtube.com/watch?v={vid} · 핵심(딥 1/3 이하) · {today}",
        "",
        "## 한눈에 3줄",
    ] + [
        f"{i}. {txt[:50].rstrip()}... {ts_link(vid, st)}"
        for i, (_, st, txt) in enumerate(
            [segs[0], segs[len(segs) // 2], segs[-1]] if len(segs) >= 3 else (segs or [(1, 0, "미확인")]),
            1,
        )
    ]

    kws = extract_keywords(segs, limit=3)
    first_ts = ts_link(vid, segs[0][1]) if segs else "[0:00]"

    if kind == "lecture":
        lines += [
            "",
            "## 핵심 용어",
            f"- {', '.join(kws) if kws else '미확인'} {first_ts}",
            "",
            "## 자가점검 3문항",
            f"1. 핵심 주제 한 줄 설명? {first_ts}",
            f"2. 주요 용어 뜻 구분? {first_ts}",
            f"3. 적용 사례 1가지? {ts_link(vid, segs[-1][1]) if segs else first_ts}",
        ]
    elif kind == "tutorial":
        lines += [
            "",
            "## 준비물",
            f"- {', '.join(kws[:2]) if kws else '미확인'}",
            "",
            "## 핵심 플레이북",
        ]
        for idx, st, txt in segs[:3]:
            lines.append(f"{idx}. {ts_link(vid, st)} {txt[:45].rstrip()}")
    elif kind == "invest_interview":
        lines += [
            "",
            "## 핵심 요약 (매수·매도 판단 금지)",
            f"- 주장: {segs[0][2][:50].rstrip() if segs else '미확인'} {first_ts}",
            f"- 근거: 원본 대조 필요 (미확인 포함) {first_ts}",
            f"- 위험: 전제 조건·반대 시각 별도 확인",
            "- 액션: 공식 자료 대조 1건",
        ]

    core_text = "\n".join(lines).strip() + "\n"
    # 딥 길이의 1/3 이하 보장
    if len(core_text) > max_chars:
        trimmed = core_text[: max_chars - 16].rstrip() + "\n... (1/3 길이 상한)\n"
        return trimmed
    return core_text


def main():
    p = argparse.ArgumentParser(description="유튜브 전용 노트 양식 3종 생성기 (로컬 자막 전용)")
    p.add_argument("transcript_json", help="로컬 *.transcript.json 경로")
    p.add_argument("--kind", choices=VALID_KINDS, required=True, help="양식 종류")
    p.add_argument("--mode", choices=("deep", "core", "both"), default="both", help="출력 모드")
    p.add_argument("--title", default="", help="영상 제목 (선택)")
    p.add_argument("--out", default="", help="저장할 마크다운 경로 (--apply 시 사용)")
    p.add_argument("--apply", action="store_true", help="실제 파일 저장 (기본은 미리보기)")
    args = p.parse_args()

    vid, rows = load_transcript(args.transcript_json)
    segs = group_segments(rows)
    deep_text = build_deep(args.kind, vid, segs, args.title or None)
    core_text = build_core(args.kind, vid, segs, deep_text, args.title or None)

    ratio = (len(core_text) / len(deep_text)) if deep_text else 0.0
    print(f"[정보] video={vid} kind={args.kind} segs={len(segs)} deep={len(deep_text)}자 core={len(core_text)}자 비율={ratio:.2f} (기준 <=0.33)")

    if args.mode == "deep":
        out_text = deep_text
    elif args.mode == "core":
        out_text = core_text
    else:
        out_text = core_text + "\n---\n\n" + deep_text

    if not args.apply:
        print(out_text[:600])
        return 0

    if not args.out:
        print("[오류] --apply 사용 시 --out 경로가 필요합니다.", file=sys.stderr)
        return 2

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if os.path.exists(args.out):
        bak = f"{args.out}.bak_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        shutil.copy2(args.out, bak)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(out_text)
    print(f"[저장] {args.out} ({len(out_text)}자)")
    return 0


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_yt_note_templates', 1, True)
    sys.exit(main())
