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


def write_section(key, brief, title, name, role, lo, hi, prev_summary=""):
    system = SECTION_SYSTEM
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


def generate(video_id, out_dir, force=False, retries=2, verbose=True):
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

    parts, report = [], []
    prev_summary = ""
    for name, role, lo, hi in SECTIONS:
        best, best_problems = "", ["생성 실패"]
        for attempt in range(retries + 1):
            try:
                raw = write_section(key, brief, title, name, role, lo, hi, prev_summary)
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
    tail = ["---", "", f"원본: `{SOURCE_DIR}/{video_id}.md`", ""]

    doc = "\n".join(head + body_md + tail)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")

    failed = [r for r in report if r["problems"]]
    rec = {"id": video_id, "ok": not failed, "path": str(out_path),
           "chars": len(doc), "secs": round(time.time() - t0, 1),
           "sections": report, "failed_sections": [r["section"] for r in failed]}
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def check_file(p):
    t = strip_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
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
    a = ap.parse_args()
    out_dir = Path(a.out)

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
            key = load_key()
            print(build_brief(key, src, src["meta"].get("title", a.id)))
            return
        print(f"[{a.id}] 생성 시작")
        r = generate(a.id, out_dir, a.force, a.retries)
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
