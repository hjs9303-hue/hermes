from __future__ import annotations
import datetime as _dt
import os
import json as _json
import pathlib as _pathlib
from . import common
from .common import *
from .queue_ops import *
from .gate_ops import *
# gate_ops 안의 이름을 별표 가져오기에만 기대지 않고 이름을 직접 못박는다.
# 2026-12-13 261213-1037: gate_ops 가 파일 위쪽에서 exec_lanes 를 import 하던 시절,
# 순환 import 때문에 `from .gate_ops import *` 가 반쯤 만들어진 모듈에서 돌아
# strip_prose·doc_answer_ok·filler_doc·hangul_ratio·hangul_ratio_clean 이 조용히 빠졌고,
# 문서 일이 60번 'name strip_prose is not defined' 로 빈 답이 됐다.
# 이제는 직접 가져와서, 다시 깨지면 import 시점에 크게 실패한다(조용한 NameError 금지).
from .gate_ops import (  # noqa: E402,F401
    strip_prose,
    doc_answer_ok,
    filler_doc,
    hangul_ratio,
    hangul_ratio_clean,
)


def _publish_safe(outpath, doc: str, ok: bool):
    """gate_ops.publish 를 호출 시점에 가져온다.

    gate_ops 와 exec_lanes 가 서로를 import 해서, 파일 위쪽의 `from .gate_ops import *`
    는 gate_ops 가 아직 비어 있을 때 실행된다. 그래서 publish 가 모듈에 안 들어와
    NameError: name 'publish' is not defined 로 워커가 티켓을 버렸다(2026-12-13 12:12; 261213-116).

    실패본은 워커가 남기는 마지막 증거라, publish 를 부를 수 없는 상황에서도 저장이 죽지 않게 한다.
    미달본(ok=False)이면 gate_ops 와 같은 규칙(.failed_<시각>)으로 직접 남기고 그 경로를 돌려준다.
    """
    out = _pathlib.Path(outpath)
    try:
        from .gate_ops import publish as _p
        return _p(out, doc, ok)
    except Exception as exc:
        if ok:
            log(f"[publish] 산출물 기록 실패({type(exc).__name__}: {exc}) — {out}", "warn")
            raise
        log(f"[publish] publish 호출 실패({type(exc).__name__}: {exc}) — 실패본을 직접 저장", "warn")
        fp = out.with_name(out.name + f".failed_{now():%Y%m%d_%H%M%S}")
        try:
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(doc if doc else "(내용 없음)\n", encoding="utf-8")
        except Exception as exc2:
            log(f"[publish] 실패본 직접 저장도 실패: {exc2}", "warn")
            return out
        return fp

def lane_model(lane: str | None = None) -> str:
    """지금 길에 맞는 1순위 모델. 길을 모르면 기본 모델."""
    return LANE_MODELS.get((lane or common.ACTIVE_LANE or "").strip().lower(), DEFAULT_MODEL)


def model_chain(lane: str | None = None) -> list[str]:
    """1순위부터 폴백까지, 중복 없이."""
    chain = [lane_model(lane)]
    for m in MODEL_FALLBACKS:
        if m not in chain:
            chain.append(m)
    return chain


EMPTY_LOG_PATH = _pathlib.Path.home() / ".hermes" / "state" / "llm_empty_answers.json"


class EmptyAnswerError(RuntimeError):
    """모델이 답을 비워 돌려준 경우. truncated=True 면 사고 토큰만 쓰고 잘린 것."""

    def __init__(self, msg: str, model: str = "", truncated: bool = False):
        super().__init__(msg)
        self.model = model
        self.truncated = truncated


def record_empty_answer(model: str, reason: str) -> dict:
    """빈 답 횟수를 날짜·모델별로 state 파일에 적는다(261213-49: 몇 번 나는지 세어 두기)."""
    day = _dt.date.today().isoformat()
    data: dict = {}
    try:
        if EMPTY_LOG_PATH.exists():
            data = _json.loads(EMPTY_LOG_PATH.read_text(encoding="utf-8") or "{}")
    except Exception:
        data = {}
    days = data.setdefault("days", {})
    d = days.setdefault(day, {})
    m = d.setdefault(model or "unknown", {"count": 0, "truncated": 0, "last": ""})
    m["count"] += 1
    if reason.startswith("truncated"):
        m["truncated"] += 1
    m["last"] = _dt.datetime.now().strftime("%H:%M:%S")
    data["total"] = data.get("total", 0) + 1
    try:
        EMPTY_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        EMPTY_LOG_PATH.write_text(_json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as exc:
        log(f"빈 답 기록 실패: {exc}", "warn")
    return m


def ask_llm_proxy(prompt: str, max_tokens: int, model: str | None = None,
                  timeout: int | None = None) -> str:
    """프록시로 한 번 물어보기. model 을 안 주면 지금 길의 모델. 실패하면 예외.

    사고형 모델(glm·kimi)은 content 가 비고 reasoning_content 만 차는 경우가 있어
    finish_reason=length 로 잘린 빈 응답은 '빈 응답'으로 분명히 알린다(조용한 실패 방지).
    """
    use = model or lane_model()
    to = timeout or LANE_TIMEOUT.get((common.ACTIVE_LANE or "").strip().lower(), LLM_TIMEOUT)
    body = {"model": use,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "temperature": 0.2}
    req = urllib.request.Request(
        PROXY_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 # 261222-ZERO-ALL1: 이름표가 없으면 프록시가 EMPTY_AGENT로 세어 토큰 누수가 숨는다
                 "x-hermes-agent": os.environ.get("HERMES_AGENT_NAME") or "backlog_worker_k5"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=to) as r:
        d = json.loads(r.read().decode() or "{}")
    ch = (d.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    ans = (msg.get("content") or "").strip()
    if not ans:
        truncated = bool(msg.get("reasoning_content")) and ch.get("finish_reason") == "length"
        raise EmptyAnswerError(
            f"{use}: " + (f"사고 토큰만 쓰고 잘림(max_tokens={max_tokens})" if truncated else "빈 응답"),
            model=use, truncated=truncated)
    return ans


def ask_llm(prompt: str, mode: str = "balanced", max_tokens: int = LLM_MAX_TOKENS) -> str:
    """로컬 무료 LLM. 길별 1순위 모델 → 폴백 사슬 → /ask-smart 순서. 다 실패하면 예외.

    261213-49: 빈 답은 같은 조건으로 다시 부르지 않는다(같은 조건이면 또 빈다 — 토큰만 두 번).
      - 잘림(사고 토큰만 씀): 그 모델만 토큰을 2배로 한 번 늘려 재시도(최대 8000). 그래도 비면 다음 모델.
      - 그냥 빈 응답: 재시도 없이 바로 다음 모델.
      - 모든 빈 답은 state/llm_empty_answers.json 에 날짜·모델별로 센다.
    """
    for model in model_chain():
        # glm 처럼 추론 토큰을 많이 쓰는 모델만 최소 토큰을 보장한다(다른 모델에 4000을 강제하지 않음).
        base = max(max_tokens, GLM_MIN_TOKENS) if "glm" in model else max_tokens
        tries = [base]
        for attempt in range(2):
            try:
                ans = ask_llm_proxy(prompt, tries[attempt], model=model)
                if ans:
                    return ans
                record_empty_answer(model, "empty")
                log(f"{model} 빈 응답 → 다음 모델", "warn")
                break
            except EmptyAnswerError as exc:
                record_empty_answer(model, "truncated" if exc.truncated else "empty")
                bumped = min(tries[attempt] * 2, 8000)
                if exc.truncated and attempt == 0 and bumped > tries[0]:
                    log(f"{model} 잘림(max_tokens={tries[0]}) → 같은 모델 토큰 {bumped}로 한 번만 재시도", "warn")
                    tries.append(bumped)
                    continue
                log(f"{model} 빈 답({'잘림' if exc.truncated else '빈 응답'}) → 다음 모델로 넘김", "warn")
                break
            except Exception as exc:
                log(f"{model} 실패 → 다음 모델: {exc}", "warn")
                break
    log("프록시 모델 전부 실패, /ask-smart로 넘어감", "warn")
    d = bridge_post("/ask-smart",
                    {"prompt": prompt, "mode": mode, "max_tokens": max_tokens, "cache": True},
                    timeout=LLM_TIMEOUT)
    if not d.get("ok"):
        raise RuntimeError(f"LLM 실패: {d.get('error') or d}")
    ans = (d.get("answer") or "").strip()
    if not ans:
        raise RuntimeError("LLM 빈 응답")
    return ans



def scan_ocr_corpus(inputs: list[Path], targets: list[str], max_lines_per_target: int = 30,
                    deadline: float | None = None) -> dict:
    """rg(ripgrep) 우선 — CIFS 대용량 코퍼스에서도 수십 초. 없으면 파이썬 스캔 폴백."""
    hits: dict[str, list[tuple[str, int, str]]] = {t: [] for t in targets}
    paths = [str(p) for p in inputs if p.exists()]
    if not paths:
        return hits
    remain = 240.0 if deadline is None else max(30.0, min(240.0, deadline - time.monotonic()))
    args = ["rg", "-n", "-i", "--no-heading", "--color", "never", "--max-filesize", "3M",
            "--max-count", "60", "--max-columns", "400",
            "-g", "*.md", "-g", "*.txt", "-g", "*.csv", "-g", "*.json"]
    for t in targets:
        for a in TICKER_ALIASES.get(t, [t]):
            args += ["-e", re.escape(a)]
    args += paths

    def _parse(out: str) -> None:
        for line in (out or "").splitlines():
            parts = line.split(":", 2)
            if len(parts) < 3:
                continue
            fp, ln, txt = parts[0], parts[1], parts[2].strip()
            low = txt.lower()
            for t in targets:
                if any(a.lower() in low for a in TICKER_ALIASES.get(t, [t])):
                    if len(hits[t]) < max_lines_per_target:
                        try:
                            hits[t].append((fp, int(ln), txt))
                        except ValueError:
                            pass
                    break

    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=remain)
        _parse(r.stdout)
        log(f"[ocr] rg 스캔 {len(paths)}경로 → " + ", ".join(f"{t}:{len(v)}" for t, v in hits.items()))
        return hits
    except FileNotFoundError:
        log("[ocr] rg 없음 → 파이썬 스캔 폴백", "warn")
    except subprocess.TimeoutExpired as exc:
        # rg 는 매치를 흘려 내보내므로 부분 출력을 그대로 쓴다(파이썬 폴백으로 가지 않음).
        partial = exc.stdout or ""
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", "ignore")
        _parse(partial)
        log(f"[ocr] rg {remain:.0f}s 시간 초과 → 부분 결과 사용 " +
            ", ".join(f"{t}:{len(v)}" for t, v in hits.items()), "warn")
        if any(hits.values()):
            return hits
    except Exception as exc:
        log(f"[ocr] rg 오류: {exc}", "warn")

    # 폴백: 파일 수·용량·시간 상한을 짧게
    files: list[Path] = []
    for p in inputs:
        if p.is_dir():
            files.extend(sorted(x for x in p.rglob("*") if x.suffix.lower() in (".md", ".txt", ".csv", ".json")))
        elif p.suffix.lower() in (".md", ".txt", ".csv", ".json"):
            files.append(p)
    kept, total, t0 = [], 0, time.monotonic()
    for f in files:
        try:
            sz = f.stat().st_size
        except OSError:
            continue
        if sz >= 3_000_000:
            continue
        kept.append(f)
        total += sz
        if total > 40_000_000 or len(kept) >= 300:
            break
        if deadline is not None and time.monotonic() > deadline:
            break
    for f in kept:
        if deadline is not None and time.monotonic() > deadline:
            break
        try:
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                low = line.strip()
                if not low or len(low) > 400:
                    continue
                for t in targets:
                    if any(a.lower() in low.lower() for a in TICKER_ALIASES.get(t, [t])):
                        if len(hits[t]) < max_lines_per_target:
                            hits[t].append((str(f), i, low))
                        break
        except Exception:
            continue
    log(f"[ocr] 파이썬 스캔 {len(kept)}파일/{total // 1048576}MB ({time.monotonic() - t0:.0f}s)")
    return hits


def _quote_lines(lines, n=6) -> str:
    return "\n".join(f"- {txt[:180]} — 출처: {Path(fp).name}:{ln}" for fp, ln, txt in lines[:n])


def lane_ocr_excerpt(ctx: dict) -> tuple[bool, str, list[str]]:
    qb, dest, meta, body, outpath, deadline = (ctx["qb"], ctx["dest"], ctx["meta"], ctx["body"],
                                               ctx["outpath"], ctx["deadline"])
    inputs = ctx["inputs"]
    targets = find_targets(dest, body) or ["NVDA", "TSLA", "GOOGL", "BTC", "삼성전자", "현대차"]
    if not inputs:
        return False, "입력 경로를 티켓에서 찾지 못함", [str(outpath)]
    log(f"[ocr] 코퍼스 스캔: {len(inputs)}개 경로 · 대상 {targets}")
    hits = scan_ocr_corpus(inputs, targets, deadline=deadline)
    muser = [p for p in inputs if p.is_file() and ("뮤즈" in p.name or "muse" in p.name.lower())]
    ref = read_text(muser[0], 2000) if muser else ""

    parts: list[str] = []
    for t in targets:
        lines = hits.get(t, [])
        log(f"[ocr] {t}: 매칭 {len(lines)}줄")
        if not lines:
            parts.append(f"## {t}\n\n- **OCR 자료 없음** — ocr_text 코퍼스에서 '{t}' 관련 문장을 찾지 못했습니다. "
                         f"출처: (없음)\n")
            continue
        if time.monotonic() > deadline:
            raise TimeoutError("시간 예산 초과(ocr_excerpt)")
        digest = "\n".join(f"[{k + 1}] {Path(fp).name}:{ln} {txt}"
                           for k, (fp, ln, txt) in enumerate(lines[:24]))
        prompt = (
            "아래 OCR 원문 문장만 근거로 5~8줄 요약을 써라. 추론 과정·영어·인사말 금지, 불릿만.\n"
            f"대상: {t}\n[원문]\n{digest[:2400]}\n"
            + (f"[참고 리서치]\n{ref[:1000]}\n" if ref else "")
            + "규칙: 각 줄은 실적·수급·촉매·리스크 중 하나로 시작하고 끝에 `출처: 파일명:행` 표기. "
              "겹치면 `(일치)`/`(상충)`. 매수 의견·목표가 금지. 원문에 없는 내용 금지."
        )
        ans = ""
        try:
            ans = strip_prose(ask_llm(prompt, mode="ko", max_tokens=700))
        except Exception as exc:
            log(f"[ocr] {t} LLM 실패: {exc}", "warn")
        bullets = [l.strip() for l in ans.splitlines() if l.strip().startswith(("-", "*"))]
        bullets = [re.sub(r"^\*\s+", "- ", b) for b in bullets]
        bullets = [b for b in bullets if "출처" in b]
        if len(bullets) < 3:
            log(f"[ocr] {t}: LLM 불릿 부족({len(bullets)}) → 원문 직접 인용으로 대체", "warn")
            ans = _quote_lines(lines)
        else:
            ans = "\n".join(bullets)
        parts.append(f"## {t}\n\n{ans}\n")

    doc = (f"# 6종목 OCR 발췌 요약 — {now():%Y-%m-%d %H:%M} KST\n\n"
           f"- 티켓: {meta.get('id', '?')} · 실행: hermes 자율 워커(로컬 무료 LLM)\n"
           f"- 입력: {', '.join(str(p) for p in inputs[:3])}\n"
           f"- 규칙: 원문 사실만, 모든 줄 출처 표기, 매수 의견·목표가 금지\n\n"
           + "\n".join(parts)
           + "\n## 출처\n- OCR 코퍼스: " + ", ".join(str(p) for p in inputs[:2]) + "\n")

    bullets = [x for x in doc.splitlines() if x.strip().startswith("- ")]
    missing = [t for t in targets if f"## {t}" not in doc]
    # 금지어: 실제 목표가 숫자나 매수 의견 표시만 잡는다(머리말의 '목표가 금지' 문구는 제외)
    forbidden = re.search(r"목표가\s*[:：]?\s*[$₩]?\d", doc) or re.search(r"매수\s*의견\s*[:：]", doc) \
        or re.search(r"목표\s*주가\s*[:：]?\s*\d", doc)
    ok = (len(doc.encode()) >= 800 and not missing
          and sum(1 for x in bullets if "출처" in x) >= max(3, len(targets))
          and not forbidden)
    fp = _publish_safe(outpath, doc, ok)
    msg = (f"{len(doc.encode())}B · 종목 {len(targets) - len(missing)}/{len(targets)} · "
           f"출처줄 {sum(1 for x in bullets if '출처' in x)}")
    return ok, msg, [str(fp)]


# ---------------------------------------------------------------- 라인 2: 함정/암기 카드
def parse_cards(text: str) -> list[tuple[str, str, str, str]]:
    cards = []
    for block in re.split(r"(?m)^###\s*\d+\.\s*", text)[1:]:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        title, q, a, r = lines[0][:60], "", "", ""
        for l in lines[1:]:
            clean = re.sub(r"^[-*]?\s*", "", l)
            if re.match(r"^\*\*Q", clean):
                q = re.sub(r"^\*\*Q\.?\*\*\s*", "", clean)
            elif re.match(r"^\*\*A", clean):
                a = re.sub(r"^\*\*A\.?\*\*\s*", "", clean)
            elif re.match(r"^\*\*이유", clean):
                r = re.sub(r"^\*\*이유\.?\*\*\s*", "", clean)
        if q and a:
            cards.append((title, q, a, r or "정답과 함께 근거를 기억"))
    return cards


def render_cards(cards: list[tuple[str, str, str, str]]) -> str:
    out = []
    for i, (title, q, a, r) in enumerate(cards, 1):
        out.append(f"### {i}. {title}\n- **Q.** {q}\n- **A.** {a}\n- **이유.** {r}")
    return "\n\n".join(out)


def cards_from_candidates(uniq: list[str], need: int) -> list[tuple[str, str, str, str]]:
    cards = []
    for c in uniq:
        parts = [p.strip() for p in c.split("|")]
        parts = [p for p in parts if p]
        if len(parts) < 2:
            continue
        q, a = parts[0], parts[1]
        r = parts[2] if len(parts) > 2 else "정답과 함께 근거를 기억"
        if len(q) > 120 or len(a) > 200:
            continue
        cards.append((re.sub(r"[\.\?\!]+$", "", q)[:44], q if q.endswith("?") else q + "?", a, r[:120]))
        if len(cards) >= need:
            break
    return cards


def lane_flashcards(ctx: dict) -> tuple[bool, str, list[str]]:
    dest, meta, body, outpath, deadline = ctx["dest"], ctx["meta"], ctx["body"], ctx["outpath"], ctx["deadline"]
    inputs = [p for p in ctx["inputs"] if p.is_file()]
    need = item_count_wanted(dest, body)
    if not inputs:
        return False, "참고 자료(입력)를 찾지 못함", [str(outpath)]
    log(f"[cards] 목표 {need}개 · 참고 {len(inputs)}개: {[p.name for p in inputs]}")

    cand_lines: list[str] = []
    for i, p in enumerate(inputs[:4]):
        if time.monotonic() > deadline:
            raise TimeoutError("시간 예산 초과(flashcards·수집)")
        prompt = (
            "아래 학습노트에서 '시험장 함정'(단위·부호·방향·법칙·공식 혼동) 후보를 최대 12개 뽑아라.\n"
            "출력은 한 줄에 `질문 | 정답 | 1줄 이유` 형식만. 번호·머리말·설명·영어 금지.\n"
            "예: 압력 1MPa는 몇 bar인가? | 10 bar | 1 bar=0.1 MPa 단위 환산 함정\n\n"
            + excerpt(f"[{p.name}]\n" + read_text(p, 3000), 3000)
        )
        try:
            ans = strip_prose(ask_llm(prompt, mode="ko", max_tokens=900))
        except Exception as exc:
            log(f"[cards] 후보 추출 실패({p.name}): {exc}", "warn")
            continue
        for line in ans.splitlines():
            line = re.sub(r"^[\-\*\d\.\)\s]+", "", line).strip()
            if line.count("|") >= 1 and len(line) < 400 and hangul_ratio(line) > 0.15:
                cand_lines.append(line)

    uniq, seen = [], set()
    for c in cand_lines:
        key = re.sub(r"\W+", "", c.split("|")[0])[:40]
        if key and key not in seen:
            seen.add(key)
            uniq.append(c)
    log(f"[cards] 후보 {len(cand_lines)} → 중복 제거 {len(uniq)}")

    cards = cards_from_candidates(uniq, need)
    if len(cards) < 10 and time.monotonic() < deadline:
        # 후보가 모자라면 한 번 더 요청(다른 각도)
        try:
            more = strip_prose(ask_llm(
                f"'{dest.stem}' 주제로 시험 함정 {need - len(cards)}개를 더 만들어라. "
                "출력은 한 줄에 `질문 | 정답 | 1줄 이유` 형식만, 번호·설명 금지.", mode="ko", max_tokens=1200))
            for line in more.splitlines():
                line = re.sub(r"^[\-\*\d\.\)\s]+", "", line).strip()
                if line.count("|") >= 1 and hangul_ratio(line) > 0.15:
                    key = re.sub(r"\W+", "", line.split("|")[0])[:40]
                    if key and key not in seen:
                        seen.add(key)
                        uniq.append(line)
            cards = cards_from_candidates(uniq, need)
        except Exception as exc:
            log(f"[cards] 추가 요청 실패: {exc}", "warn")
    if len(cards) < 10:
        return False, f"후보 부족({len(cards)}개) — LLM 응답 불량", [str(outpath)]

    # 선택: 표현 다듬기(실패하면 결정론 카드 유지)
    polished = None
    if time.monotonic() < deadline:
        try:
            ans = strip_prose(ask_llm(
                "아래 카드의 질문을 시험형으로 다듬고 이유를 1줄로 정리해라. 카드 수·형식 유지, 다른 말·영어 금지.\n"
                "형식: ### {번호}. {제목}\\n- **Q.** ...\\n- **A.** ...\\n- **이유.** ...\n\n"
                + render_cards(cards)[:4500], mode="ko", max_tokens=3500))
            pc = parse_cards(ans)
            if len(pc) >= max(10, int(len(cards) * 0.8)):
                polished = pc
            else:
                log(f"[cards] 다듬기 결과 불량({len(pc)}개) → 결정론 카드 사용", "warn")
        except Exception as exc:
            log(f"[cards] 다듬기 실패: {exc} → 결정론 카드 사용", "warn")

    final = polished or cards
    doc = (f"# 기계일반 고빈출 함정 플래시카드 {need}선 — {now():%Y-%m-%d}\n\n"
           f"- 티켓 {meta.get('id', '?')} · hermes 자율 워커(로컬 무료 LLM) 작성\n"
           f"- 참고: {', '.join(p.name for p in inputs[:4])}\n"
           f"- 사용법: Q만 보고 답하기 → 이유로 검증. 시험 전날 30분 회독용.\n"
           f"- ⚠️ 검수 전 초안입니다. 원문 OX 정답키에 상충이 있을 수 있으니, 해설과 앞뒤가 맞지 않는 카드는 버리고 보세요.\n\n---\n\n"
           + render_cards(final) + "\n")
    count = len(final)
    ok = len(doc.encode()) >= 1000 and count >= int(need * 0.8) and hangul_ratio(doc) > 0.2
    fp = _publish_safe(outpath, doc, ok)
    return ok, f"{len(doc.encode())}B · 카드 {count}/{need} · 다듬기={'예' if polished else '아니오'}", [str(fp)]



def lane_llm_doc(ctx: dict) -> tuple[bool, str, list[str]]:
    """일반 문서 — 실행 전에 티켓이 가리키는 폴더의 실제 목록과 참고 .md 본문을 프롬프트에 주입한다.

    v1 은 제목·짧은 본문만 LLM 에 던져 파일 목록을 추측하게 했고, Q14/Q16 이 168~349B 로
    품질 게이트에 걸렸다. v2 는 ① 폴더 ls -lh 상당 목록(파일명·크기·수정시각) ② 참고 .md 앞부분
    (각 3.5KB, 총 12KB 이내)을 실제로 읽어 넣는다.
      - 점검·목록형(SCAN_INTENT): 실제 목록 기반 결정론 표를 본문으로 쓰고, 무료 LLM 은 검증을
        통과한 '한눈 요약'만 얹는다 — 수치·파일명은 전부 서버에서 읽은 사실값.
      - 그 외 문서형: LLM 에 먼저 쓰게 하고, 게이트를 못 넘으면 결정론 리포트/기존 실패 처리.
    """
    dest, meta, body, outpath, deadline = ctx["dest"], ctx["meta"], ctx["body"], ctx["outpath"], ctx["deadline"]
    if time.monotonic() > deadline:
        raise TimeoutError("시간 예산 초과(llm_doc)")
    task = task_text(body)
    scan_intent = bool(SCAN_INTENT_RE.search(task + " " + dest.stem))
    c = build_llm_doc_context(list(ctx["inputs"]), body + "\n" + dest.stem, scan_intent, deadline)  # 목록은 점검형만
    n_folders = len(re.findall(r"(?m)^\[폴더\]", c["listing"]))
    log(f"[doc] 문맥 주입: 참고문서 {len(c['files'])}개/{c['used_chars']}자 · "
        f"폴더목록 {n_folders}곳/{len(c['listing'])}자 · 점검형={scan_intent}")
    if scan_intent and not c["files"] and not c["listing"]:
        # 탐색형인데 자료 경로를 하나도 못 찾음 — 빈손으로 LLM을 두 번 돌리지 않고 바로 내려놓는다.
        # (AP068: 본문이 비어 있어 폴더를 찾지 못함. 강한 담당자가 티켓을 고쳐서 다시 시도한다.)
        return False, ("GIVE_UP: 탐색 대상 폴더를 찾지 못함 — 티켓 본문에 폴더 경로가 없고 "
                       "제목의 폴더도 읽지 못함 (참고문서 0개, 폴더목록 0곳)"), []

    def _publish_doc(doc: str, how: str) -> tuple[bool, str, list[str]]:
        heads = len(re.findall(r"(?m)^##\s", doc))
        ok = len(doc.encode()) >= 700 and heads >= 2 and hangul_ratio_clean(doc) > 0.15
        fp = _publish_safe(outpath, doc, ok)
        return ok, f"{len(doc.encode())}B · 섹션 {heads} · {how} · 폴더목록 {n_folders}곳 · 참고 {len(c['files'])}개", [str(fp)]

    # (A) 점검·목록형 + 실제 폴더 목록이 있으면 실제 목록 그대로 표를 적는다(수치·파일명은 사실값)
    if scan_intent and c["listing"]:
        fb = deterministic_doc(dest, meta, c)
        if fb:
            return _publish_doc(fb, "목록 기반")
        log("[doc] 결정론 리포트 생성 실패 → LLM 경로로", "warn")

    # (B) 일반 문서형 — 주입한 실제 근거로 LLM 작성
    rules = ("① 입력 자료·폴더 목록에 없는 사실·수치·파일명을 만들지 마라(없으면 '자료 없음') "
             "② 매수/목표가 등 투자 권유 금지 ③ 표·목록으로 읽기 쉽게 "
             "④ 문서 본문만(설명·인사말·사고 과정·영어 금지) ⑤ 맨 앞 제목 한 줄(#)만, 나머지는 ## 절 "
             "⑥ 근거 문장에는 파일명만 표기(절대경로 금지) "
             "⑦ 문서는 최소 800바이트 이상, ## 절 2개 이상으로 자세히 써라")
    if c["listing"]:
        rules += (" ⑦ '폴더 실제 목록'은 이 서버에서 직접 읽은 사실이다 — 파일명·크기·수정시각을 그대로 인용하고 "
                  "목록에 없는 파일을 언급하지 마라 ⑧ 중복·구버전 판단은 이름 규칙(.bak·.failed·사본·초안·"
                  "v1 등)과 크기·수정시각 근거로만 하고, 삭제는 제안하지 말고 '검토 후 이동' 권고까지만 써라 "
                  "⑨ 파일 표에는 파일명·크기·수정시각을 실제 값으로 적어라")
    ref = ""
    if ctx.get("skills"):
        excerpts = [f"[{s}]\n{read_skill_excerpt(s, 350)}" for s in ctx["skills"]]
        excerpts = [e for e in excerpts if e.strip()]
        if excerpts:
            ref += "\n[참고 스킬 지침]\n" + "\n\n".join(excerpts) + "\n"
    if c["src"]:
        ref += f"\n[참고 문서 본문]\n{c['src']}\n"
    if c["listing"]:
        ref += f"\n[폴더 실제 목록 — ls -lh]\n{c['listing']}\n"
    if not ref:
        ref = "\n[참고 자료] 없음 — 자료가 없는 부분은 '자료 없음'으로 표기하고 추측하지 마라\n"
    base_prompt = (
        "너는 한국어 문서 작성 보조다. 아래 티켓 지시를 따라 마크다운 문서를 써라. 영어 문장·사고 과정을 금지한다.\n"
        f"규칙: {rules}\n\n"
        f"[티켓] {dest.stem}\n[지시]\n{task}\n{ref}"
    )

    best = ""
    for mode in ("ko", "balanced", "hard"):
        if time.monotonic() > deadline:
            raise TimeoutError("시간 예산 초과(llm_doc)")
        try:
            cand = strip_prose(ask_llm(base_prompt, mode=mode, max_tokens=max(LLM_MAX_TOKENS, 4000)))
        except Exception as exc:
            log(f"[doc] {mode} 호출 실패: {exc}", "warn")
            continue
        good, why = doc_answer_ok(cand)
        log(f"[doc] {mode} 응답 검사: {'통과' if good else '미달'} ({why})")
        if good:
            best = cand
            break
        if len(cand.encode()) > len(best.encode()):
            best = cand

    if best:
        doc = (f"> 티켓 {meta.get('id', '?')} · hermes 자율 워커(로컬 무료 LLM) · "
               f"{now():%Y-%m-%d %H:%M} KST\n\n{best.strip()}\n")
        good, why = doc_answer_ok(best)
        # 근거를 하나도 못 넣었는데 '자료 없음'만 반복하는 문서는 완료가 아니라 가짜 완료다.
        # (261212-273: 22:15 이전 산출물 32건 중 17건이 자료없음 보일러플레이트로 완료 처리됨)
        _nosrc = not c["files"] and not c["listing"]
        if good and filler_doc(best, no_sources=_nosrc):
            good, why = False, (f"근거 {len(c['files'])}건·폴더 {n_folders}곳 + "
                                f"'자료 없음' 반복({filler_doc(best, no_sources=_nosrc)}) — 가짜 완료 차단")
        if good:
            return _publish_doc(doc, "LLM")
        log(f"[doc] LLM 산출 미달({why}) → 목록 점검형이 아니므로 결정론 대체 없이 보류")
        fp = _publish_safe(outpath, best, False)
        return False, f"LLM 응답이 문서 형태가 아님({len(best.encode())}B · 검사본 {fp.name})", [str(fp)]
    return False, "LLM 응답이 문서 형태가 아님(0B · 빈 응답)", [str(outpath)]




def _sandbox_backup(fp):
    """원본 옆에 .bak_sandbox 를 만든다.

    261214-59 / 261214-96 반납 원인: 원본(server.py)이 444 읽기전용이면
    copy2 가 권한까지 444 로 복사해 기존 백업이 덮어쓸 수 없게 되고,
    두 번째 실행에서 PermissionError 로 티켓이 1초 만에 반납됐다.
    백업은 항상 다시 쓸 수 있게(644) 만든다.
    """
    import shutil as _sh
    bak = fp.with_suffix(fp.suffix + ".bak_sandbox")
    if bak.exists():
        try:
            bak.chmod(0o644)
        except OSError:
            pass
    _sh.copy2(fp, bak)
    try:
        bak.chmod(0o644)
    except OSError:
        pass
    return bak


def _patch_targets_ok(targets):
    """패치 레인은 실제 수정 대상이 하나 이상 확인돼야 성공할 수 있다."""
    if not targets:
        return False, "실제 수정 대상 파일을 찾지 못함 — 변경 0개이므로 완료 처리하지 않습니다"
    return True, ""


# 261218-9985: 샌드박스 패치가 아무것도 바꾸지 않고도 '완료'로 닫히던 구멍을 막는다.
# (261217-47: timer_survival.py 티켓이 server.py 를 잡고도 '샌드박스 패치·검증 완료'로 4번 닫힘)
_SANDBOX_FORBIDDEN_TOKENS = ("/mnt/nas_10tb/인우", "인우/", "/flag", "flag/",
                             "/etc/", "/usr/", "/boot/", "/proc/", "/sys/", "/root/")
_SANDBOX_SEARCH_DIRS = (
    Path("/home/fred9303/.hermes/scripts"),
    Path("/home/fred9303/.hermes/scripts/backlog_worker_modules"),
    Path("/home/fred9303/.hermes/scripts/backlog_worker_modules_k5"),
    Path("/home/fred9303/.hermes/services/runtime/dashboard"),
    Path("/home/fred9303/.hermes/services/runtime/dashboard/data"),
    Path("/home/fred9303/.hermes/services/runtime/dashboard/routes"),
)


def _sandbox_safe_path(fp) -> bool:
    """패치 대상으로 삼아도 되는 실존 파일인지(금지 경로·백업·캐시 제외)."""
    try:
        p = Path(fp)
        s = str(p)
        if any(tok in s for tok in _SANDBOX_FORBIDDEN_TOKENS):
            return False
        if ".bak" in p.name or "__pycache__" in p.parts or p.name.startswith("."):
            return False
        if not p.is_file():
            return False
        rp = str(p.resolve())
        return rp.startswith("/home/fred9303/") or rp.startswith("/mnt/nas_10tb/hermes/")
    except Exception:
        return False


def _sandbox_resolve_meta_target(tok: str):
    """티켓 meta 의 files:·target_file: 토큰을 실존 파일 경로로 바꾼다."""
    tok = str(tok or "").strip().strip('"').strip("'").strip("`").strip()
    if not tok:
        return None
    try:
        cand = Path(tok).expanduser()
    except Exception:
        return None
    if tok.startswith("/") or tok.startswith("~"):
        return cand if _sandbox_safe_path(cand) else None
    name = Path(tok.replace("\\", "/")).name
    if not name:
        return None
    for d in _SANDBOX_SEARCH_DIRS:
        try:
            c = d / name
            if _sandbox_safe_path(c):
                return c
        except Exception:
            continue
    for root in (Path("/home/fred9303/.hermes/services/runtime/dashboard"),
                 Path("/home/fred9303/.hermes/scripts")):
        try:
            for c in sorted(root.rglob(name))[:3]:
                if _sandbox_safe_path(c):
                    return c
        except Exception:
            continue
    return None


def _sandbox_meta_targets(meta) -> list:
    """티켓 frontmatter 의 target_file:·files: 에서 대상 파일 후보를 먼저 모은다."""
    out = []
    if not isinstance(meta, dict):
        return out
    raw_items = []
    for key in ("target_file", "files"):
        v = meta.get(key)
        if isinstance(v, (list, tuple)):
            raw_items.extend(v)
        elif v:
            raw_items.extend(str(v).split(","))
    for tok in raw_items:
        fp = _sandbox_resolve_meta_target(tok)
        if fp is not None and fp not in out:
            out.append(fp)
    return out


def _sandbox_sha256(fp) -> str:
    try:
        import hashlib as _hl
        return _hl.sha256(Path(fp).read_bytes()).hexdigest()
    except OSError:
        return ""


def lane_sandbox_patch(ctx: dict) -> tuple[bool, str, list[str]]:
    import json as _json, shutil as _shutil, subprocess as _sp, tempfile as _tf
    tid = ctx.get("id", "AP")
    body = ctx["body"]
    title = ctx.get("title", tid)
    outpath = Path(ctx["outpath"])
    outpath.parent.mkdir(parents=True, exist_ok=True)
    dash = Path("/home/fred9303/.hermes/services/runtime/dashboard")
    # 261218-9985: 티켓이 적은 target_file·files 를 본문 키워드보다 먼저 반영한다.
    # 261218-10017: meta 대상이 있으면 본문 키워드로 다른 파일을 붙이지 않는다.
    # (엉뚱한 파일만 바뀌어도 '바뀐 파일 있음'으로 통과하던 구멍 차단)
    targets = _sandbox_meta_targets(ctx.get("meta"))
    if not targets:
        for name in ("study.html", "music.html", "server.py"):
            if name in body or name.split(".")[0] in body or "공부앱" in body or "오늘 화면" in body or "플래너" in body or "부교공" in body or "MuseWave" in body:
                fp = dash / name
                if fp.exists():
                    targets.append(fp)
        for jf in ("study_corp_info.json", "study_major_questions.json", "study_ncs_modules.json", "study_law_study.json"):
            if jf in body or "기업정보" in body or "1502" in body or "610제" in body:
                fp = dash / "data" / jf
                if fp.exists():
                    targets.append(fp)
    targets = list(dict.fromkeys(targets))[:4]
    _targets_ok, _targets_reason = _patch_targets_ok(targets)
    if not _targets_ok:
        return False, "GIVE_UP: " + _targets_reason + " (상위 담당자가 실제 경로를 확인해야 함)", []
    # 원본 압축파일(.zip)이 본문에 적혀 있는데 없으면, 패치를 만들지 않고 바로 내려놓는다.
    # (AP028: LLM이 추측한 zip 경로가 없어서 패치가 실패했다. 강한 담당자가 실제 경로를 찾아야 한다.)
    _missing_zips = []
    if re.search(r"복원|추출|파싱|압축|원본", body):
        for _tok in re.findall(r"[\w가-힣@%\-./]+\.zip", body):
            if "://" in _tok:
                continue
            if resolve_token(_tok) is None:
                _missing_zips.append(_tok)
    if _missing_zips:
        return False, ("GIVE_UP: 원본 zip 파일을 찾지 못함 — " + ", ".join(sorted(set(_missing_zips))[:3]) +
                       " (강한 담당자가 실제 경로를 찾아야 함)"), []
    # 261218-9985: 패치 전 내용 지문(sha256). 패치가 아무것도 바꾸지 않았으면 완료가 아니다.
    before = {fp: _sandbox_sha256(fp) for fp in targets}
    baks = {}
    try:
        for fp in targets:
            baks[fp] = _sandbox_backup(fp)
    except OSError as _bk_exc:
        return False, ("GIVE_UP: 백업 파일을 만들 수 없음 — %s" % _bk_exc), []
    def _rollback():
        for fp, bak in baks.items():
            if bak.exists():
                _mode = fp.stat().st_mode
                try:
                    fp.chmod(_mode | 0o200)
                except OSError:
                    pass
                _shutil.copy2(bak, fp)
                try:
                    fp.chmod(_mode)
                except OSError:
                    pass
    def _build_prompt(blen: int, strict: bool) -> str:
        head = (
            f"티켓 [{tid}] {title}\n요구사항:\n{body[:blen]}\n\n"
            f"대상 파일 경로: {[str(x) for x in targets]}\n"
        )
        if strict:
            return head + "반드시 ```python ... ``` 블록 1개만 출력하세요. 설명·인사말 금지. 파일을 직접 읽고 최소 범위만 수정하세요."
        return head + ("위 요구사항을 안전하게 반영하는 Python 3 스크립트 코드만 ```python ... ``` 블록 1개로 출력하세요. "
                       "파일을 직접 읽고 최소 범위만 수정하세요. 설명 금지.")
    def _save_failed(text: str, note: str) -> str:
        fp = _publish_safe(outpath, text if text else f"(LLM 응답 없음 — {note})\n", False)
        return str(fp)
    code = None
    ans = ""
    last_err = ""
    for mode, blen, strict in (("balanced", 1800, False), ("ko", 800, True)):
        try:
            ans = ask_llm(_build_prompt(blen, strict), mode=mode, max_tokens=max(LLM_MAX_TOKENS, 4000))
        except Exception as exc:
            last_err = f"{mode} 호출 실패: {exc}"
            log(f"[sandbox] {last_err}", "warn")
            continue
        m = re.search(r"```python\s*(.*?)```", ans or "", re.S)
        if m:
            code = m.group(1)
            break
        last_err = f"{mode} 응답에 python 블록 없음({len((ans or '').encode())}B)"
        log(f"[sandbox] {last_err}", "warn")
    if code is None:
        _rollback()
        fp = _save_failed(ans or "", last_err or "LLM 응답 없음")
        return False, f"[샌드박스] Python 패치 코드 생성 실패 → 롤백 (검사본 {Path(fp).name})", [fp]
    try:
        compile(code, "<sandbox_patch>", "exec")
    except SyntaxError as exc:
        _rollback()
        fp = _save_failed(code, f"문법 오류: {exc}")
        return False, f"[샌드박스] 생성 코드 문법 오류({exc}) → 롤백 (검사본 {Path(fp).name})", [fp]
    with _tf.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(code)
        tf_path = tf.name
    try:
        proc = _sp.run(["python3", tf_path], capture_output=True, text=True, timeout=45)
        if proc.returncode != 0:
            _rollback()
            fp = _save_failed(code, f"실행 실패 rc={proc.returncode}: {proc.stderr[:200]}")
            return False, f"[샌드박스] 실행 실패(rc={proc.returncode}): {proc.stderr[:200]} → 롤백 (검사본 {Path(fp).name})", [fp]
        # Verify JSON validity and HTTP 200
        for fp in targets:
            if fp.suffix == ".json":
                _json.loads(fp.read_text(encoding="utf-8"))
        for url in ("http://127.0.0.1:8082/study-app", "http://127.0.0.1:8082/music-app"):
            hc = _sp.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", url], capture_output=True, text=True, timeout=10).stdout.strip()
            if hc != "200":
                _rollback()
                return False, f"[샌드박스] {url} HTTP {hc} 실패 → 롤백", []
        # 261218-9985: 패치 전후 내용 지문을 비교한다. 바뀐 파일이 0개면 거짓 성공이다.
        missing_after = [fp for fp in targets if not fp.exists()]
        if missing_after:
            _rollback()
            fp = _save_failed(code, "패치 뒤 대상 파일이 사라짐: " + ", ".join(x.name for x in missing_after[:3]))
            return False, (f"[샌드박스] 패치 뒤 대상 파일이 사라짐({', '.join(x.name for x in missing_after[:3])}) "
                           f"— 롤백 (검사본 {Path(fp).name})"), [fp]
        changed = [fp for fp in targets if _sandbox_sha256(fp) != before.get(fp, "")]
        if not changed:
            _rollback()
            fp = _save_failed(code, "바뀐 파일 0개: 패치가 대상 파일을 고치지 않음")
            return False, (f"[샌드박스] 바뀐 파일 0개 — 패치가 아무것도 고치지 않아 완료 처리하지 않습니다 "
                           f"(대상 {len(targets)}개: {', '.join(x.name for x in targets[:4])} · 검사본 {Path(fp).name})"), [fp]
        _tail = (proc.stdout or "").strip()[:200]
        _names = ", ".join(x.name for x in changed)
        summary = f"샌드박스 패치·검증 완료 ({len(changed)}개 파일 바뀜: {_names})" + (f": {_tail}" if _tail else "")
        outpath.write_text(f"# [{tid}] {title}\n\n{summary}\n", encoding="utf-8")
        out_files = [str(outpath)] + [str(x) for x in changed if str(x) != str(outpath)]
        return True, summary, out_files
    except Exception as exc:
        _rollback()
        return False, f"[샌드박스] 예외 {exc} → 롤백", []
    finally:
        Path(tf_path).unlink(missing_ok=True)

def backup(path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        try:
            bp = path.with_name(path.name + f".bak_{now():%Y%m%d_%H%M%S}")
            shutil.copy2(path, bp)
            log(f"[backup] 기존 산출물 사본: {bp.name}")
        except Exception as exc:
            log(f"[backup] 실패: {exc}", "warn")


LANES = {"ocr_excerpt": lane_ocr_excerpt, "flashcards": lane_flashcards, "llm_doc": lane_llm_doc, "sandbox_patch": lane_sandbox_patch}

SKILLS_ROOT = Path("/home/fred9303/.hermes/skills")
SKILL_LANE_MAP: dict[str, tuple[str, tuple[str, ...]]] = {
    "analysis-judgment": ("llm_doc", ("분석", "판단", "비교", "평가", "원인")),
    "apple": ("llm_doc", ("apple", "맥", "아이폰", "ios", "macos")),
    "autonomous-ai-agents": ("sandbox_patch", ("자율", "에이전트", "워커", "agent", "worker")),
    "chabun-chart-analyzer": ("llm_doc", ("차분", "차트", "캔들", "지지", "저항")),
    "chabun-trading-method": ("llm_doc", ("차분", "매매", "손절", "익절", "진입")),
    "creative": ("llm_doc", ("창작", "글쓰기", "초안", "카피", "아이디어")),
    "data-engineering": ("sandbox_patch", ("데이터", "파이프라인", "etl", "json", "csv", "파싱")),
    "devops": ("sandbox_patch", ("배포", "서비스", "systemd", "도커", "docker", "포트")),
    "domain": ("llm_doc", ("도메인", "업무", "규정", "정책")),
    "email": ("llm_doc", ("이메일", "메일", "회신", "발송")),
    "execution-change": ("sandbox_patch", ("실행", "변경", "패치", "수정", "업그레이드")),
    "governance": ("llm_doc", ("거버넌스", "규칙", "원칙", "정책", "감사", "표준")),
    "hermes-agent": ("sandbox_patch", ("헤르메스", "hermes", "티켓", "백로그", "스킬")),
    "hermes-proxy-dynamic-routing": ("sandbox_patch", ("프록시", "라우팅", "모델", "분배", "fallback")),
    "information-collection": ("llm_doc", ("수집", "조사", "리서치", "검색", "정리")),
    "investment": ("llm_doc", ("투자", "주식", "종목", "시장", "재무", "경제")),
    "knowledge": ("llm_doc", ("지식", "개념", "노트", "백과", "요약")),
    "knowledge-storage": ("llm_doc", ("저장", "인덱스", "아카이브", "보관", "nas")),
    "leisure": ("llm_doc", ("여가", "여행", "취미", "일정")),
    "media": ("ocr_excerpt", ("미디어", "이미지", "영상", "오디오", "ocr", "pdf")),
    "memory-canonical-path-governance": ("llm_doc", ("메모리", "경로", "정본", "ssot", "심볼릭")),
    "meta": ("llm_doc", ("메타", "구조", "목록", "분류", "스킬")),
    "monitoring": ("sandbox_patch", ("모니터링", "헬스", "로그", "상태", "알림")),
    "note-taking": ("flashcards", ("필기", "노트", "암기", "카드", "ox", "함정")),
    "ops": ("sandbox_patch", ("운영", "점검", "복구", "장애", "cron", "워커")),
    "productivity": ("llm_doc", ("생산성", "할일", "우선순위", "체크리스트")),
    "prompt-engineering": ("llm_doc", ("프롬프트", "지시문", "템플릿")),
    "providers": ("sandbox_patch", ("프로바이더", "api", "연동", "토큰", "키링")),
    "proxy-infrastructure-stabilization": ("sandbox_patch", ("프록시", "안정화", "타임아웃", "재시도")),
    "research": ("llm_doc", ("리서치", "조사", "비교", "보고서", "검토")),
    "social-media": ("llm_doc", ("소셜", "sns", "유튜브", "블로그", "포스팅")),
    "software-development": ("sandbox_patch", ("개발", "코드", "함수", "버그", "테스트", "리팩터")),
    "system-maintenance": ("sandbox_patch", ("유지보수", "정리", "백업", "청소", "디스크")),
    "telegram-analysis-pipeline": ("sandbox_patch", ("텔레그램", "봇", "메시지", "알림")),
    "uncle-chart-trading-method": ("llm_doc", ("삼촌", "차트", "매매", "추세")),
    "user-request-handling": ("llm_doc", ("요청", "응대", "티켓", "분류", "라우팅")),
    "v2": ("llm_doc", ("v2", "개편", "업글", "업그레이드")),
    "verification": ("sandbox_patch", ("검증", "확인", "테스트", "체크", "audit")),
    "web": ("llm_doc", ("웹", "사이트", "크롤링", "url", "html")),
    "youtube-textbook-delivery": ("ocr_excerpt", ("유튜브", "교재", "발췌", "자막", "시험")),
    "_templates": ("llm_doc", ("템플릿", "양식", "서식")),
    "_tiered": ("llm_doc", ("티어", "계층", "우선순위")),
    "scripts": ("sandbox_patch", ("스크립트", "자동화", "배치")),
    "SKILLS_5YEAR_STRUCTURE_GOVERNANCE.md": ("llm_doc", ("5년", "거버넌스", "스킬", "구조")),
}


def select_skills_for_ticket(lane: str, text: str, limit: int = 2) -> list[str]:
    """티켓 종류(lane)와 본문 키워드를 보고 먼저 볼 헤르메스 스킬을 고른다."""
    low = text.lower()
    scored: list[tuple[int, str]] = []
    for name, (s_lane, kws) in SKILL_LANE_MAP.items():
        if not (SKILLS_ROOT / name).exists():
            continue
        score = 2 if s_lane == lane else 0
        hits = sum(1 for kw in kws if kw in low)
        if hits:
            score += hits * 3
        if score > 2 or (s_lane == lane and hits > 0):
            scored.append((score, name))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [name for _, name in scored[:limit]]


def read_skill_excerpt(skill_name: str, max_chars: int = 500) -> str:
    """스킬 폴더에서 SKILL.md(또는 대표 .md) 앞부분만 짧게 읽는다."""
    target = SKILLS_ROOT / skill_name
    if target.is_file():
        md = target
    elif target.is_dir():
        md = target / "SKILL.md"
        if not md.exists():
            mds = sorted(target.rglob("SKILL.md"))
            md = mds[0] if mds else None
    else:
        return ""
    if not md or not md.exists():
        return ""
    try:
        return md.read_text(encoding="utf-8", errors="replace").strip()[:max_chars]
    except OSError:
        return ""


# ---------------------------------------------------------------- 주기
