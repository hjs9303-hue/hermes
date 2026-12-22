#!/usr/bin/env python3
"""교재 생성 엔진 v2 (2026-12-13, 키링4)

기존 textbook_generator.py 는 구조 검사만 하고 실제 생성을 하지 않았다.
이 엔진은 실제로 LLM 을 불러 9섹션 교재를 만들고, 품질을 스스로 검사해
떨어지면 그 섹션만 다시 쓴다.

핵심 설계
- 섹션별로 따로 생성한다. 한 번에 다 쓰게 하면 뒤 섹션이 부실해진다.
- 생성 사고 과정(CoT)이 본문에 새는 사고를 잡는다. 기존 교재 92개 중 2개가
  "We need to output JSON..." 을 본문에 그대로 담고 있었다.
- 검사 → 실패 → 그 섹션만 재생성 (최대 N회). 통과 못 하면 사유와 함께 실패로 남긴다.
- 원본 transcript 를 프롬프트에 넣지 않고, 먼저 '사실 브리프'를 뽑아 그것만 넘긴다.
  원문 통째로 넣으면 모델이 요약·반복으로 흐른다.

쓰는 법
  python3 textbook_engine_v2.py --id <video_id> [--out DIR] [--force]
  python3 textbook_engine_v2.py --batch 5 [--out DIR]
  python3 textbook_engine_v2.py --check-only [--out DIR]
  python3 textbook_engine_v2.py --id <video_id> --dry-run   # 브리프만 보고 끝
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
SOURCE_DIR = HERMES_HOME / "governance" / "knowledge" / "YOUTUBE"
OUT_DIR = HERMES_HOME / "knowledge" / "textbooks" / "v2"
LOG_PATH = HERMES_HOME / "knowledge" / "textbooks" / "v2_generation_log.jsonl"
SECRET = HERMES_HOME / "registry" / "secrets" / "nvidia_api_key.secret"
API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
# 2026-12-13 실측: nemotron 은 사고에 토큰을 다 써 본문이 비는 일이 잦다(2000토큰 중 2000 소진).
# glm-5.3-flash 는 33초에 672자를 정상 반환했다. 본문 생성은 glm 을 기본으로 쓴다.
MODEL = "z-ai/glm-5.3-flash"
FALLBACK_MODEL = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
RULE_VERSION = "3.2"

# ── 3모드 프리셋 (261221-TB-MODE3) ────────────────────────────
# exam  : 기존 9섹션 올인원 (기본값 · 무모드와 100% 동일)
# chart : exam 9섹션 + 0토큰 SVG 도식 + [MM:SS] ffmpeg 1프레임 링크 + 차트 타점 드릴
# quick : LLM 호출 0회. 로컬 파서/템플릿만으로 사실 브리프·핵심 3줄·키워드·체크리스트·기존 퀴즈
MODES = ("exam", "chart", "quick")
DEFAULT_MODE = "exam"

MODE_PRESETS = {
    "exam":  {"llm": True,  "use_svg": False, "use_frame": False, "domain": "study",
              "prompt_hint": "원리·비유·판별조건·함정·4지선다 중심"},
    "chart": {"llm": True,  "use_svg": True,  "use_frame": True,  "domain": "invest",
              "prompt_hint": "차트 구조·종가 판정·손절/R:R·타점 드릴 중심"},
    "quick": {"llm": False, "use_svg": False, "use_frame": False, "domain": "any",
              "prompt_hint": ""},
}
PREF_INJECT_ENV = "TEXTBOOK_PREF_INJECT_V1"


def mode_preset(requested=None):
    """모드 이름 -> MODE_PRESETS 항목. 킬 스위치면 exam."""
    m = resolve_mode(requested)
    return MODE_PRESETS.get(m, MODE_PRESETS["exam"])


def pref_hint(scope="study_exam"):
    """textbook_pref.pref_block(취향 4줄)을 프롬프트에 붙일 문구. 실패하거나 꺼져 있으면 빈 문자열."""
    if os.environ.get(PREF_INJECT_ENV, "1") == "0":
        return ""
    try:
        import importlib.util
        fp = Path(__file__).with_name("textbook_pref.py")
        if not fp.exists():
            return ""
        spec = importlib.util.spec_from_file_location("textbook_pref", fp)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return (mod.pref_block(scope) or "").strip()
    except Exception:
        return ""
MODE_KILL_SWITCH_ENV = "TEXTBOOK_MODE_V1"


def mode_enabled():
    """TEXTBOOK_MODE_V1=0 이면 3모드 분기를 끄고 v3.2 동작으로 되돌린다."""
    return os.environ.get(MODE_KILL_SWITCH_ENV, "1") != "0"


def resolve_mode(requested):
    """요청 모드를 실제 동작 모드로 확정한다. 킬 스위치가 켜지면 언제나 exam."""
    if not mode_enabled():
        return "exam"
    m = (requested or DEFAULT_MODE).strip().lower()
    return m if m in MODES else DEFAULT_MODE


# ── 로컬 파서 (0토큰 · quick/chart 공용) ──────────────────────
_KO_STOP = set("""
그리고 그러나 하지만 그래서 이렇게 저렇게 그것 이것 우리 저희 여러분 여러분이 때문에 대한 있는 있습니다 없습니다
합니다 합니다 그리고 하는 하게 되면 이라고 라고 에서 으로 로서 부터 까지 보다 처럼 만큼 이나 든지
그게 거기 여기 어떤 무슨 어느 누가 무엇 언제 어디 왜 어떻게 좀 잘 더 못 안 그 저 이 수 등 및
있었다 없었다 했다 하였다 된다 이었다 그런 이런 그러한 것이다 것이 그것 자신 모든 않았다 않는다
하지 하고 하면 해서 되어 되고 있는 없는 같다 이제 다시 아주 매우 정말 다른 많은 세계 내게
""".split())

_TS_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]")
_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(%|퍼센트|배|원|달러|억|만|천|명|개|년|월|일|시간|분|초|포인트|pt|bp)?")


def parse_timestamps(text, limit=12):
    """대본의 [MM:SS] / [HH:MM:SS] 표기를 초 단위로 뽑는다. 지어내지 않는다."""
    out = []
    for m in _TS_RE.finditer(text or ""):
        a, b, c = m.group(1), m.group(2), m.group(3)
        secs = int(a) * 60 + int(b) if c is None else int(a) * 3600 + int(b) * 60 + int(c)
        raw = m.group(0).strip("[]")
        out.append({"raw": raw, "secs": secs})
        if len(out) >= limit:
            break
    return out


def extract_numbers(text, limit=12):
    """본문에 실제로 적힌 '숫자+단위'만 모은다. 문맥 한 조각을 함께 남긴다.

    타임스탬프([00:15]) 안의 숫자는 수치가 아니므로 건너뛴다.
    """
    text = text or ""
    ts_spans = [(m.start(), m.end()) for m in _TS_RE.finditer(text)]
    seen, out = set(), []
    for m in _NUM_RE.finditer(text):
        if any(a <= m.start() < b for a, b in ts_spans):
            continue
        val, unit = m.group(1), (m.group(2) or "").strip()
        if not unit and len(val.replace(".", "")) < 3:
            continue  # 단위 없는 한두 자리 숫자는 수치가 아니다(연도 조각·번호 등)
        key = (val, unit)
        if key in seen:
            continue
        seen.add(key)
        s = max(0, m.start() - 40)
        ctx = re.sub(r"\s+", " ", (text or "")[s:m.end() + 40]).strip()
        out.append({"value": val, "unit": unit, "context": ctx})
        if len(out) >= limit:
            break
    return out


def extract_keywords(text, limit=12):
    """한국어 명사 후보 빈도 상위. 형태소 분석기 없이 조사 꼬리만 다듬는다(0토큰)."""
    freq = {}
    for w in re.findall(r"[가-힣]{2,10}", text or ""):
        w2 = re.sub(r"(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|까지|부터|라고|라는)$", "", w)
        if len(w2) < 2 or w2 in _KO_STOP:
            continue
        freq[w2] = freq.get(w2, 0) + 1
    return [w for w, n in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0])) if n >= 2][:limit]


def extract_checklist(text, limit=8, max_len=160):
    """조건·의무 표현이 있는 문장만 체크리스트 후보로 뽑는다. 문장 길이도 자른다."""
    keys = ("반드시", "해야", "확인", "주의", "금지", "필수", "조심", "체크", "기준", "조건")
    out = []
    for s in re.split(r"(?<=[.!?。])\s+|\n+", text or ""):
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) < 12:
            continue
        if any(k in s for k in keys):
            out.append(s[:max_len])
        if len(out) >= limit:
            break
    return out


def extract_summary3(text, limit_chars=220):
    """앞쪽 문장 3개로 핵심 3줄을 만든다. 요약을 지어내지 않고 원문 문장을 쓴다.

    문장부호가 거의 없는 대본(낭독·강의)에서는 한 '문장'이 수만 자가 될 수 있으므로
    길이 상한을 두고, 넘치면 그 상한에서 끊고 말줄임을 붙인다. 0토큰.
    """
    raw = re.split(r"(?<=[.!?。])\s+|\n+", text or "")
    out = []
    for s in raw:
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) < 8 or s.startswith("#"):
            continue
        # 원본 머리표(title:, channel:, category: …)는 본문 문장이 아니다
        if re.match(r"^[A-Za-z_]{2,20}[ 	]*:[ 	]*[^ 	]", s) and len(s) < 200:
            continue
        if len(s) > limit_chars:
            s = s[:limit_chars].rstrip() + "…"
        out.append(s)
        if len(out) >= 3:
            break
    return out


def extract_quiz(text, limit=3):
    """원본에 이미 있는 퀴즈(4지선다)만 그대로 옮긴다. 새로 만들지 않는다."""
    out = []
    blocks = re.split(r"\n(?=(?:\*\*)?Q\d*[\.\):]|\d+[\.\)]\s)", text or "")
    for b in blocks:
        b = b.strip()
        if not b or not re.search(r"[①②③④]|[A-D]\)", b):
            continue
        out.append(b[:600])
        if len(out) >= limit:
            break
    return out


# ── 0토큰 SVG 도식 (chart 모드) ───────────────────────────────
def svg_bar_chart(numbers, title="대본 속 수치"):
    """추출한 수치를 세로 막대로 그린다. 값은 원문 그대로, 없는 값은 만들지 않는다."""
    rows = [n for n in numbers if re.fullmatch(r"\d+(?:\.\d+)?", n["value"])][:8]
    if not rows:
        return ""
    vals = [float(r["value"]) for r in rows]
    top = max(vals) or 1.0
    W, H, PAD, BW = 640, 260, 28, 56
    bars = []
    for i, r in enumerate(rows):
        h = int((float(r["value"]) / top) * (H - 2 * PAD - 24))
        x = PAD + i * (BW + 16)
        y = H - PAD - h
        label = (r["value"] + r["unit"])[:7]
        bars.append(
            f'<rect x="{x}" y="{y}" width="{BW}" height="{max(h, 2)}" fill="#4a90d9" rx="3"/>'
            f'<text x="{x + BW // 2}" y="{y - 6}" font-size="12" text-anchor="middle" fill="#333">{label}</text>'
            f'<text x="{x + BW // 2}" y="{H - PAD + 16}" font-size="11" text-anchor="middle" fill="#777">{i + 1}</text>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" '
        f'style="max-width:{W}px;font-family:Noto Sans KR,sans-serif">'
        f'<rect width="{W}" height="{H}" fill="#fafbfc"/>'
        f'<text x="{PAD}" y="20" font-size="14" fill="#222">{title}</text>'
        + "".join(bars) + "</svg>"
    )


def svg_flow_diagram(steps, title="원인 → 메커니즘 → 귀결"):
    """로컬에서 뽑은 단계를 3칸 흐름도로 그린다(0토큰)."""
    steps = [s for s in steps if s][:3]
    if not steps:
        return ""
    W, H, BW, BH = 700, 170, 200, 76
    boxes = []
    for i, s in enumerate(steps):
        x = 20 + i * (BW + 30)
        y = (H - BH) // 2 + 8
        txt = s[:26] + ("…" if len(s) > 26 else "")
        boxes.append(
            f'<rect x="{x}" y="{y}" width="{BW}" height="{BH}" rx="8" fill="#eef4fb" stroke="#4a90d9"/>'
            f'<text x="{x + BW // 2}" y="{y + 30}" font-size="12" text-anchor="middle" fill="#222">{txt}</text>'
            f'<text x="{x + BW // 2}" y="{y + 52}" font-size="11" text-anchor="middle" fill="#666">단계 {i + 1}</text>'
        )
        if i < len(steps) - 1:
            ax = x + BW + 4
            boxes.append(
                f'<path d="M{ax} {y + BH // 2} L{ax + 20} {y + BH // 2}" stroke="#4a90d9" '
                f'stroke-width="2" marker-end="url(#ar)"/>'
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" '
        f'style="max-width:{W}px;font-family:Noto Sans KR,sans-serif">'
        '<defs><marker id="ar" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
        '<path d="M0,0 L6,3 L0,6 z" fill="#4a90d9"/></marker></defs>'
        f'<rect width="{W}" height="{H}" fill="#fafbfc"/>'
        f'<text x="20" y="24" font-size="13" fill="#222">{title}</text>'
        + "".join(boxes) + "</svg>"
    )


def ffmpeg_frame_link(video_id, ts, out_dir):
    """[MM:SS] 한 점의 1프레임 캡처 명령·경로를 만든다. 실행은 하지 않는다(0토큰)."""
    if not ts:
        return None
    name = f"{video_id}_{ts['raw'].replace(':', '')}.jpg"
    target = Path(out_dir) / "frames" / name
    cmd = (f"ffmpeg -ss {ts['secs']} -i {video_id}.mp4 -frames:v 1 -q:v 2 "
           f"\"{target}\"")
    return {"at": ts["raw"], "secs": ts["secs"], "path": str(target), "cmd": cmd}


def chart_extras(video_id, src, out_dir, brief=""):
    """chart 모드 전용 슬롯: 도식 2종 + 프레임 링크 + 타점 드릴. 전부 0토큰."""
    body = src.get("body", "")
    nums = extract_numbers(brief + "\n" + body)
    stamps = parse_timestamps(body)
    steps = [s for s in re.split(r"\n+", brief) if "→" in s or "때문" in s][:3]
    return {
        "numbers": nums,
        "timestamps": stamps,
        "bar_svg": svg_bar_chart(nums),
        "flow_svg": svg_flow_diagram(steps or [n["context"][:26] for n in nums[:3]]),
        "frame": ffmpeg_frame_link(video_id, stamps[0] if stamps else None, out_dir),
    }


def render_chart_sections(extras, out_dir):
    """chart 모드에서 본문 뒤에 붙일 마크다운 블록."""
    parts = ["## 차트 도식 (0토큰 자동 생성)", ""]
    if extras["flow_svg"]:
        parts += [extras["flow_svg"], "", "*위 도식은 대본 문장에서 뽑은 단계를 그대로 이은 것입니다.*", ""]
    if extras["bar_svg"]:
        parts += [extras["bar_svg"], ""]
        parts += ["| # | 값 | 대본 문맥 |", "|---|---|---|"]
        for i, n in enumerate([x for x in extras["numbers"]
                               if re.fullmatch(r"\d+(?:\.\d+)?", x["value"])][:8], 1):
            parts.append(f"| {i} | {n['value']}{n['unit']} | {n['context'][:60]} |")
        parts.append("")
    else:
        parts += ["*대본에서 막대로 그릴 수치를 찾지 못했습니다(값을 지어내지 않습니다).*", ""]

    parts += ["## 화면 캡처 지점", ""]
    if extras["frame"]:
        f = extras["frame"]
        parts += [f"대본의 `[{f['at']}]` 지점(={f['secs']}초) 1프레임.", "",
                  "```sh", f["cmd"], "```", "",
                  f"저장 위치: `{f['path']}`", ""]
    else:
        parts += ["*대본에 `[MM:SS]` 표기가 없어 캡처 지점을 만들지 않았습니다.*", ""]

    parts += ["## 차트 타점 드릴", "",
              "아래 3문항은 이 교재의 도식·수치만 보고 답한다. 새 수치를 만들지 않는다.", "",
              "1. 위 막대에서 가장 큰 값은 무엇이고, 대본에서 무엇을 뜻했나?",
              "2. 흐름도 1단계(원인)가 3단계(귀결)로 이어지는 메커니즘을 한 문장으로 설명해 보라.",
              "3. 캡처 지점의 화면에서 확인해야 할 축·범례는 무엇인가?", ""]
    return parts


def quick_brief_text(src, title):
    """quick 모드 사실 브리프 — LLM 없이 로컬에서만 만든다."""
    body = src.get("body", "")
    nums = extract_numbers(body, 10)
    kws = extract_keywords(body, 10)
    lines = [f"주제: {title}", f"대본 분량: {len(body)}자"]
    if kws:
        lines.append("핵심 개념·용어: " + ", ".join(kws))
    if nums:
        lines.append("중요 수치: " + ", ".join(f"{n['value']}{n['unit']}" for n in nums))
    stamps = parse_timestamps(body, 5)
    if stamps:
        lines.append("타임스탬프: " + ", ".join("[" + s["raw"] + "]" for s in stamps))
    return "\n".join(lines)


def generate_quick(video_id, out_dir, force=False, verbose=True):
    """quick 모드: LLM 0회. 로컬 파서·템플릿만으로 초고속 교재를 만든다."""
    if video_id.lower() in {"index", "readme", "목록", "summary", "toc", "manifest"}:
        return {"id": video_id, "ok": False, "error": "색인·목록 문서는 교재 대상이 아님", "mode": "quick"}
    src = read_source(video_id)
    if not src:
        return {"id": video_id, "ok": False, "error": "원본 대본 없음", "mode": "quick"}
    if src["chars"] < 500:
        return {"id": video_id, "ok": False, "error": f"대본이 너무 짧음({src['chars']}자)", "mode": "quick"}

    out_dir = Path(out_dir)
    out_path = out_dir / f"{video_id}_quick.md"
    if out_path.exists() and not force:
        return {"id": video_id, "ok": True, "skipped": True, "path": str(out_path), "mode": "quick"}

    meta = src.get("meta", {})
    title = meta.get("title") or first_heading(src["body"]) or video_id
    title = re.sub(r"^(title|제목)\s*[:：]\s*", "", title, flags=re.I).strip()
    body = src["body"]
    t0 = time.time()

    brief = quick_brief_text(src, title)
    summary = extract_summary3(body)
    kws = extract_keywords(body, 12)
    checklist = extract_checklist(body)
    quiz = extract_quiz(body)
    extras = chart_extras(video_id, src, out_dir, brief)

    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    head = ["---", f'video_id: "{video_id}"', f'title: "{title}"',
            f'channel: "{meta.get("channel", "")}"', f'upload_date: "{meta.get("upload_date", "")}"',
            f'rule_version: "{RULE_VERSION}"', 'engine: "textbook_engine_v2"',
            'mode: "quick"', 'tokens: 0', f'generated_at: "{now}"',
            f'source_path: "{SOURCE_DIR}/{video_id}.md"', 'format: "release-textbook-quick"',
            "---", "", f"# {title}", "", "> 0토큰 초고속 요약본 · LLM 호출 0회", ""]

    md = ["## 사실 브리프", "", "```", brief, "```", ""]
    md += ["## 핵심 3줄", ""]
    md += [f"{i}. {s}" for i, s in enumerate(summary, 1)] or ["*요약할 문장을 찾지 못했습니다.*"]
    md += [""]
    md += ["## 키워드", ""]
    md += [", ".join(f"`{k}`" for k in kws)] if kws else ["*반복 등장 키워드를 찾지 못했습니다.*"]
    md += [""]
    md += ["## 체크리스트", ""]
    md += [f"- [ ] {c}" for c in checklist] if checklist else ["- [ ] (조건·의무 문장을 찾지 못했습니다)"]
    md += [""]
    md += ["## 퀴즈 (원본에 있던 것만)", ""]
    md += quiz if quiz else ["*원본 대본에 4지선다 퀴즈가 없습니다(새로 만들지 않습니다).*"]
    md += [""]
    if extras["bar_svg"] or extras["flow_svg"]:
        md += ["## 수치 도식 (0토큰)", ""]
        if extras["flow_svg"]:
            md += [extras["flow_svg"], ""]
        if extras["bar_svg"]:
            md += [extras["bar_svg"], ""]

    tail = ["---", "", f"원본: `{SOURCE_DIR}/{video_id}.md`", ""]
    doc = "\n".join(head + md + tail)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")

    rec = {"id": video_id, "ok": True, "mode": "quick", "tokens": 0,
           "path": str(out_path), "chars": len(doc), "secs": round(time.time() - t0, 2),
           "keywords": len(kws), "checklist": len(checklist), "quiz": len(quiz)}
    if verbose:
        print(f"  OK quick: {len(doc)}자 · 키워드 {len(kws)} · 체크 {len(checklist)} · 퀴즈 {len(quiz)} · {rec['secs']}s")
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return rec


def generate_textbook(video_id, out_dir=None, mode=DEFAULT_MODE, force=False, retries=2, verbose=True):
    """261221-ICT-PLAN30 등 다른 스크립트가 부르는 단일 진입점.

    mode="quick" 이면 LLM 0회, 그 외에는 exam/chart 로 생성한다.
    """
    out = Path(out_dir) if out_dir else OUT_DIR
    m = resolve_mode(mode)
    if m == "quick":
        return generate_quick(video_id, out, force=force, verbose=verbose)
    return generate(video_id, out, force=force, retries=retries, verbose=verbose, mode=m)


# ── 품질 기준 ────────────────────────────────────────────────
SECTIONS = [
    ("한눈에 이해하기", "왜 오늘 이 내용을 배워야 하는지 문제의식과 핵심 질문으로 시작하는 강의 오프닝. 배울 내용과 최종 결론을 3~5문장으로.", 400, 900),
    ("핵심 주장", "화자가 전달하려는 최종 결론 1~2개에만 집중. 객관적 사실과 화자의 주관적 주장을 구분해 서술.", 500, 1400),
    ("내용을 쉽게 풀어 설명", "교재의 본체. 일상 비유와 상황 예시로 개념을 시각화한 뒤 원리와 핵심 데이터를 가르친다. 가장 긴 섹션.", 1800, 4500),
    ("핵심 논리", "앞 본문을 반복하지 않고 '원인 → 메커니즘 → 귀결' 인과관계만 정리. 말미에 인과 요약 한 줄.", 700, 1800),
    ("화자의 전망과 주장", "화자의 시나리오가 실현되려면 필요한 전제 조건과, 어긋날 때 결론이 달라지는 조건부 서술.", 600, 1600),
    ("핵심적으로 알아둘 것", "복습용 사전. 용어 정의, 핵심 공식·스펙, 법률·정책의 정밀한 제약 조건만 단정하게.", 600, 1800),
    ("한계와 생각할 점", "이 주장이나 방법이 위험해지거나 맞지 않는 구체적 현실 실패 사례와 부작용.", 500, 1400),
    ("검증 필요", "영상 속 숫자·스펙·사실과 실제 공시·산식·실험 기준의 차이를 짚고, 판단 전 확인할 행동 요령.", 400, 1200),
    ("복습", "처음 던진 질문으로 돌아와 실전 질문 2~3개를 풀며 원리를 연결. 맨 끝에 '### [오늘 배운 내용, 1분 만에 정리해 볼까요?]' 소제목과 3줄 정리.", 600, 1600),
]

FORBIDDEN = ["Hermes가", "추천합니다", "매수하세요", "매도하세요"]

# 생성 사고 과정이 본문에 새는 흔적. 기존 교재에서 실제로 나온 것들.
COT_PATTERNS = [
    r"We need to (output|answer|write|produce|include)",
    r"Must not (include|use|add|create|repeat)",
    r"The user asks",
    r"Let me (think|write|structure|plan)",
    r"Output (only )?JSON",
    r"At least \d+ (Korean )?characters",
    r"Ensure (it'?s|that)",
    r"constraints:",
    r"Here is the (JSON|textbook|section)",
    r"^\s*(Title|Subtitle|Content):",
    r"^\s*\{?\s*\"(title|subtitle|content)\"\s*:",
    r"As an AI",
    r"I (will|need to) (now )?(write|output|produce)",
    r"요구사항:",
    r"위 조건에 맞춰",
]
COT_RE = [re.compile(p, re.I | re.M) for p in COT_PATTERNS]


def load_key():
    if not SECRET.exists():
        raise SystemExit("모델 키 파일이 없어요: " + str(SECRET))
    return SECRET.read_text(encoding="utf-8").strip()


def _call_once(key, system, user, model, max_tokens, temperature, timeout):
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        # 2026-12-13 실측: 이 계열은 reasoning_effort=low 일 때만 사고를 줄이고
        # 6초 만에 539자를 냈다. 없으면 사고에 토큰을 다 써 본문이 빈다.
        "reasoning_effort": "low",
    }
    body = json.dumps(payload).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode())
    ch = (d.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    return (msg.get("content") or "").strip(), ch.get("finish_reason"), d.get("usage") or {}


def call_llm(key, system, user, model=MODEL, max_tokens=4000, temperature=0.4, timeout=240):
    """추론형 모델은 사고에 토큰을 먼저 쓴다. 본문이 비면 여유를 늘리고 예비 모델로 다시 부른다."""
    last = ""
    for m, mt in ((model, max_tokens), (model, int(max_tokens * 1.6)), (FALLBACK_MODEL, max_tokens * 2)):
        try:
            txt, fin, usage = _call_once(key, system, user, m, mt, temperature, timeout)
        except Exception as e:
            last = f"{m}: {str(e)[:70]}"
            continue
        # 261217-78: 종료신호 확인 — finish_reason 이 length(잘림)거나 누락이면 정상 완료로 쓰지 않는다.
        try:
            import stream_integrity as _si
            _chk = _si.check_completion(txt, fin, usage)
            _ok, _why = _chk["ok"], "; ".join(_chk["reasons"])
        except Exception:
            _ok = bool(txt) and fin == "stop"
            _why = "" if _ok else "finish=%s" % fin
        if txt and _ok:
            return txt
        rt = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
        last = f"{m}: {(_why or '빈 응답')[:110]}(finish={fin}, 추론토큰={rt})"
    raise RuntimeError("본문 없음 — " + last)


def first_heading(body):
    """대본 첫머리에서 제목다운 줄을 찾는다. 'title:' 같은 머리표는 떼어 낸다."""
    for line in body.split("\n")[:40]:
        t = line.strip().lstrip("#").strip()
        t = re.sub(r"^(title|제목|channel|채널)\s*[:：]\s*", "", t, flags=re.I).strip()
        if len(t) >= 8:
            return t[:120]
    return ""


# ── 원본 읽기 ────────────────────────────────────────────────
def read_source(video_id):
    p = SOURCE_DIR / f"{video_id}.md"
    if not p.exists():
        return None
    raw = p.read_text(encoding="utf-8", errors="replace")
    meta, body = {}, raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].strip().split("\n"):
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
            body = parts[2].strip()
    return {"meta": meta, "body": body, "chars": len(body)}


def build_brief(key, src, title):
    """원문을 통째로 넘기지 않고, 사실만 뽑은 브리프를 만든다."""
    text = src["body"]
    if len(text) > 60000:
        text = text[:60000] + "\n…(이하 생략)"
    system = (
        "너는 영상 대본에서 '사실만' 뽑는 분석가다. 추측·평가·권유를 넣지 않는다. "
        "대본에 없는 내용은 절대 만들지 않는다. 한국어로 답한다."
    )
    user = (
        f"다음 영상 대본에서 교재를 쓰는 데 필요한 사실만 정리해라.\n"
        f"영상 제목: {title}\n\n"
        "아래 형식으로만 답한다. 각 항목은 대본에 실제로 나온 것만 쓴다.\n"
        "주제: (한 문장)\n"
        "화자: (누가 말하는지, 여러 명이면 구분)\n"
        "핵심 주장: (3개까지, 각 한 줄)\n"
        "핵심 개념·용어: (5개까지, '용어 = 대본에서의 뜻')\n"
        "중요 수치: (숫자와 그 숫자가 무엇인지, 10개까지)\n"
        "인과관계: ('A 때문에 B' 꼴로 3개까지)\n"
        "화자가 밝힌 한계·조건: (2개까지)\n"
        "확인이 필요한 주장: (2개까지)\n"
        "타임스탬프: (대본에 [MM:SS] 표기가 있으면 3개까지 그대로)\n\n"
        "--- 대본 ---\n" + text
    )
    return call_llm(key, system, user, max_tokens=2500, temperature=0.2)


SECTION_SYSTEM = (
    "너는 한국어 학습 교재를 쓰는 과외 선생님이다. 독자는 이 영상을 한 번도 보지 않았다. "
    "규칙: (1) 마크다운 본문만 쓴다. JSON·설명·머리말·맺음말을 절대 붙이지 않는다. "
    "(2) 네가 어떻게 쓰겠다는 생각이나 지시 확인을 본문에 쓰지 않는다. 바로 교재 본문만 쓴다. "
    "(3) 대본에 없는 수치·사건·인용을 만들지 않는다. 모르면 쓰지 않는다. "
    "(4) 화자의 주장과 확인된 사실을 구분해 '화자는 ~라고 주장한다' 꼴로 쓴다. "
    "(5) 투자 권유·매매 지시를 쓰지 않는다. (6) 같은 내용을 다른 섹션에서 반복하지 않는다."
)


def write_section(key, brief, title, name, role, lo, hi, prev_summary="", pref_scope="study_exam"):
    system = SECTION_SYSTEM
    _ph = pref_hint(pref_scope)
    if _ph:
        system = system + "\n\n[독자 취향 반영]\n" + _ph
    user = (
        f"영상 제목: {title}\n\n[사실 브리프]\n{brief}\n\n"
        + (f"[앞 섹션 요약 — 같은 말 반복 금지]\n{prev_summary}\n\n" if prev_summary else "")
        + f"이제 교재의 '{name}' 섹션만 써라.\n"
        f"이 섹션이 할 일: {role}\n"
        f"분량: {lo}~{hi}자. 이 범위를 지켜라.\n"
        f"'## {name}' 제목 줄은 쓰지 말고 본문만 써라(제목은 내가 붙인다).\n"
        "본문만 출력해라."
    )
    return call_llm(key, system, user, max_tokens=3000, temperature=0.5)


def strip_frontmatter(text):
    """YAML 머리말(title: ...)은 본문이 아니다. 검사에서 뺀다."""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            return parts[2]
    return text


def has_cot_leak(text):
    text = strip_frontmatter(text)
    for rx in COT_RE:
        m = rx.search(text)
        if m:
            return m.group(0)[:40]
    # 같은 구절 6회 이상 반복 = 루프
    for seg in re.findall(r"([^\s]{4,}(?:\s[^\s]{2,}){3,8})", text[:40000]):
        if len(seg) >= 20 and text.count(seg) >= 6:
            return "반복 루프: " + seg[:30]
    return None


def clean_section(text, name):
    t = text.strip()
    # 코드펜스 제거
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    # 모델이 붙인 제목 줄 제거(내가 붙인다)
    t = re.sub(r"^\s*#{1,4}\s*" + re.escape(name) + r"\s*$", "", t, flags=re.M)
    # JSON 껍데기면 content 만 꺼낸다
    if t.startswith("{") and '"content"' in t:
        try:
            obj = json.loads(t)
            t = str(obj.get("content") or "")
        except Exception:
            m = re.search(r'"content"\s*:\s*"(.+?)"\s*(,|\})', t, re.S)
            if m:
                t = m.group(1).encode().decode("unicode_escape", "ignore")
    return t.strip()


def check_section(text, lo, hi):
    problems = []
    n = len(text)
    if n < lo:
        problems.append(f"짧음 {n}자(<{lo})")
    if n > hi * 1.6:
        problems.append(f"너무 김 {n}자(>{int(hi*1.6)})")
    leak = has_cot_leak(text)
    if leak:
        problems.append("사고과정 누출: " + leak)
    for f in FORBIDDEN:
        if f in text:
            problems.append("금지 표현: " + f)
    if text.count("\n\n") < 1 and n > 600:
        problems.append("문단 구분 없음")
    return problems


def generate(video_id, out_dir, force=False, retries=2, verbose=True, mode="exam"):
    if video_id.lower() in {"index", "readme", "목록", "summary", "toc", "manifest"}:
        return {"id": video_id, "ok": False, "error": "색인·목록 문서는 교재 대상이 아님"}
    src = read_source(video_id)
    if not src:
        return {"id": video_id, "ok": False, "error": "원본 대본 없음"}
    if src["chars"] < 500:
        return {"id": video_id, "ok": False, "error": f"대본이 너무 짧음({src['chars']}자)"}

    out_path = out_dir / f"{video_id}.md"
    if out_path.exists() and not force:
        return {"id": video_id, "ok": True, "skipped": True, "path": str(out_path)}

    key = load_key()
    meta = src["meta"]
    title = meta.get("title") or first_heading(src["body"]) or video_id
    title = re.sub(r"^(title|제목)\s*[:：]\s*", "", title, flags=re.I).strip()
    t0 = time.time()

    try:
        brief = build_brief(key, src, title)
    except Exception as e:
        return {"id": video_id, "ok": False, "error": f"브리프 실패: {str(e)[:80]}"}

    _dom = mode_preset(mode).get("domain", "study")
    _pscope = "ict_chart" if _dom == "invest" else "study_exam"
    parts, report = [], []
    prev_summary = ""
    for name, role, lo, hi in SECTIONS:
        best, best_problems = "", ["생성 실패"]
        for attempt in range(retries + 1):
            try:
                raw = write_section(key, brief, title, name, role, lo, hi, prev_summary, pref_scope=_pscope)
            except Exception as e:
                best_problems = [f"호출 실패: {str(e)[:60]}"]
                time.sleep(2)
                continue
            body = clean_section(raw, name)
            problems = check_section(body, lo, hi)
            if not problems:
                best, best_problems = body, []
                break
            if len(body) > len(best):
                best, best_problems = body, problems
        parts.append((name, best))
        report.append({"section": name, "chars": len(best), "problems": best_problems,
                       "retried": bool(best_problems)})
        if verbose:
            flag = "OK " if not best_problems else "!! "
            print(f"  {flag}{name}: {len(best)}자 {best_problems if best_problems else ''}")
        prev_summary = best[:300]

    # 문서 조립
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    head = [
        "---",
        f'video_id: "{video_id}"',
        f'title: "{title}"',
        f'channel: "{meta.get("channel", "")}"',
        f'upload_date: "{meta.get("upload_date", "")}"',
        f'rule_version: "{RULE_VERSION}"',
        f'engine: "textbook_engine_v2"',
        f'generated_at: "{now}"',
        f'source_path: "{SOURCE_DIR}/{video_id}.md"',
        "format: \"release-textbook\"",
        "---",
        "",
        f"# {title}",
        "",
        f"> 교재 릴리즈 · 규칙 버전 {RULE_VERSION}",
        "",
    ]
    body_md = []
    for name, text in parts:
        body_md.append(f"## {name}")
        body_md.append("")
        body_md.append(text.strip())
        body_md.append("")
    # chart 모드면 0토큰 도식·캡처·드릴 슬롯을 본문 뒤에 붙인다(exam 은 아무것도 안 붙는다).
    if resolve_mode(mode) == "chart":
        try:
            body_md += render_chart_sections(chart_extras(video_id, src, out_dir, brief), out_dir)
        except Exception as e:  # 도식 실패가 교재 생성을 죽이지 않게 한다
            body_md += ["## 차트 도식 (0토큰 자동 생성)", "",
                        f"*도식 생성 실패: {type(e).__name__}. 본문 교재는 정상입니다.*", ""]

    tail = ["---", "", f"원본: `{SOURCE_DIR}/{video_id}.md`", ""]

    doc = "\n".join(head + body_md + tail)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")

    failed = [r for r in report if r["problems"]]
    rec = {"id": video_id, "ok": not failed, "mode": resolve_mode(mode), "path": str(out_path),
           "chars": len(doc), "secs": round(time.time() - t0, 1),
           "sections": report, "failed_sections": [r["section"] for r in failed]}
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def check_file(p):
    raw = p.read_text(encoding="utf-8", errors="replace")
    # quick 모드 산출물은 9섹션 구조가 아니다. exam 기준으로 검사하면 정상 파일을 FAIL 로 만든다.
    if 'format: "release-textbook-quick"' in raw or 'mode: "quick"' in raw:
        return []
    t = strip_frontmatter(raw)
    problems = []
    for name, _role, lo, _hi in SECTIONS:
        m = re.search(r"^## " + re.escape(name) + r"\s*$(.*?)(?=^## |\Z)", t, re.M | re.S)
        if not m:
            problems.append(f"섹션 없음: {name}")
            continue
        body = m.group(1)
        if len(body.strip()) < lo * 0.7:
            problems.append(f"{name} 짧음 {len(body.strip())}자")
    leak = has_cot_leak(t)
    if leak:
        problems.append("사고과정 누출: " + leak)
    for f in FORBIDDEN:
        if f in t:
            problems.append("금지 표현: " + f)
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id")
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--mode", choices=MODES, default=DEFAULT_MODE,
                    help="교재 모드: exam(기본·9섹션 올인원) | chart(+0토큰 도식·캡처·타점드릴) | quick(0토큰 초고속 요약)")
    a = ap.parse_args()
    out_dir = Path(a.out)
    run_mode = resolve_mode(a.mode)
    if a.mode != DEFAULT_MODE and not mode_enabled():
        print(f"[mode] {MODE_KILL_SWITCH_ENV}=0 → 요청 {a.mode} 무시하고 exam 으로 실행합니다.")

    if a.check_only:
        bad = 0
        for p in sorted(out_dir.glob("*.md")):
            pr = check_file(p)
            if pr:
                bad += 1
                print(f"FAIL {p.name}: {pr[:3]}")
        print(f"검사 {len(list(out_dir.glob('*.md')))}개 · 문제 {bad}개")
        return

    if a.id:
        src = read_source(a.id)
        if not src:
            print("원본 없음:", a.id)
            return
        if a.dry_run:
            if run_mode == "quick":
                print(quick_brief_text(src, src["meta"].get("title", a.id)))
                return
            key = load_key()
            print(build_brief(key, src, src["meta"].get("title", a.id)))
            return
        if run_mode == "quick":
            print(f"[{a.id}] quick 생성 시작 (LLM 0회)")
            r = generate_quick(a.id, out_dir, a.force)
            print(json.dumps(r, ensure_ascii=False))
            return
        print(f"[{a.id}] 생성 시작 (mode={run_mode})")
        r = generate(a.id, out_dir, a.force, a.retries, mode=run_mode)
        print(json.dumps({k: v for k, v in r.items() if k != "sections"}, ensure_ascii=False))
        return

    if a.batch:
        done = 0
        cands = []
        skip_names = {"index", "readme", "목록", "summary", "toc", "manifest"}
        for p in sorted(SOURCE_DIR.glob("*.md"), key=lambda x: -x.stat().st_size):
            stem = p.stem
            # 영상 ID 는 보통 11자 영숫자·-·_ 다. 색인·목록 문서는 대상이 아니다.
            if stem.lower() in skip_names:
                continue
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,20}", stem):
                continue
            if stem in {q.stem for q in out_dir.glob("*.md")}:
                continue
            if p.stat().st_size > 3000:
                cands.append(stem)
            if len(cands) >= a.batch:
                break
        print(f"대상 {len(cands)}개")
        for vid in cands:
            r = generate(vid, out_dir, a.force, a.retries)
            print(json.dumps({k: v for k, v in r.items() if k != "sections"}, ensure_ascii=False))
            if r.get("ok"):
                done += 1
        print(f"완료 {done}/{len(cands)}")
        return

    ap.print_help()


if __name__ == "__main__":
    main()
