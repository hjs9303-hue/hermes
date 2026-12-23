#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opct_chain.py — OPCT 방식 고정 워크플로우 직렬 체인 (0토큰 수집 → 0토큰 정제 → 무료모델 가공 → 0토큰 검증 → 발행)

설계 원칙
- '바이브 실행' 금지: 단계(stage)를 코드로 고정하고, 각 단계는 자기 일만 한다.
- 앞 단계 출력이 계약(스키마)을 못 맞추면 다음 단계로 넘기지 않는다(직렬·fail-closed).
- 0토큰 구간(수집·정제·검증)은 순수 파이썬/정규식. 무료모델 구간은 로컬 :18081 이 있으면 쓰고,
  없으면 결정론적 템플릿으로 대체한다(둘 다 토큰 0).
- 롤백 가드: 환경변수 OPCT_CHAIN_V1=0 이면 체인 전체를 건너뛰고 exit 0(기존 화면·데이터 그대로).
- 부하 가드: loadavg 가 OPCT_LOAD_MAX(기본 6.0) 이상이면 수집·가공을 건너뛰고 옛 산출물을 유지한다.

사용)
  python3 opct_chain.py --self-test                 # 내장 픽스처로 전 구간 검증(외부 의존 0)
  python3 opct_chain.py --dry-run                   # 판정만, 파일 안 씀
  python3 opct_chain.py                             # 실제 수집 → 발행
  python3 opct_chain.py --src <dir> --out <dir>      # 경로 바꾸기
  OPCT_CHAIN_V1=0 python3 opct_chain.py              # 롤백(즉시 종료)
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

VERSION = "OPCT_CHAIN_V1"
HOME = Path.home()
DEF_SRC = HOME / ".hermes/data/opct_src"                      # 수집 원본(텔레그램 요약 json·유튜브 자막 txt 등)
DEF_OUT = HOME / ".hermes/services/runtime/dashboard/data"     # 대시보드가 읽는 발행 폴더
DEF_STATE = HOME / ".hermes/state/opct_chain"
FREE_MODEL = "http://127.0.0.1:18081"
LOAD_MAX = float(os.environ.get("OPCT_LOAD_MAX", "6.0"))
LOG_PATH = Path("/tmp/opct_chain.log")

MAX_ITEM_CHARS = 4000
MIN_ITEM_CHARS = 40
CARD_MAX = 12


def log(msg):
    line = "%s %s" % (datetime.datetime.now().strftime("%H:%M:%S"), msg)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if os.environ.get("OPCT_VERBOSE"):
        print(line, file=sys.stderr)


def load1():
    try:
        return os.getloadavg()[0]
    except OSError:
        return 0.0


def enabled():
    """롤백 가드: OPCT_CHAIN_V1=0 이면 꺼진다. 값이 없으면 켜짐."""
    return os.environ.get(VERSION, "1").strip() not in ("0", "false", "False", "off", "no")


# ---------------------------------------------------------------- stage 1: 수집(0토큰)
def stage_collect(src_dir):
    """원본 폴더에서 텍스트/json 을 읽어 정규화된 항목 목록을 만든다."""
    src = Path(src_dir)
    items = []
    if not src.is_dir():
        return items, {"reason": "src 없음: %s" % src}
    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (".txt", ".md", ".json"):
            continue
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            log("read fail %s %s" % (p.name, e))
            continue
        if p.suffix.lower() == ".json":
            try:
                d = json.loads(raw)
            except ValueError:
                log("json parse fail %s" % p.name)
                continue
            for row in (d if isinstance(d, list) else d.get("items", []) if isinstance(d, dict) else []):
                if isinstance(row, dict):
                    items.append({"source": p.name,
                                  "title": str(row.get("title") or row.get("channel") or p.stem)[:120],
                                  "text": str(row.get("text") or row.get("summary") or "")[:MAX_ITEM_CHARS],
                                  "url": str(row.get("url") or ""),
                                  "ts": str(row.get("ts") or row.get("date") or "")})
                elif isinstance(row, str):
                    items.append({"source": p.name, "title": p.stem, "text": row[:MAX_ITEM_CHARS],
                                  "url": "", "ts": ""})
        else:
            # 첫 줄을 제목으로
            lines = [l.strip() for l in raw.splitlines() if l.strip()]
            if not lines:
                continue
            items.append({"source": p.name, "title": lines[0][:120],
                          "text": "\n".join(lines[1:])[:MAX_ITEM_CHARS] or lines[0][:MAX_ITEM_CHARS],
                          "url": "", "ts": ""})
    return items, {"files": len({i["source"] for i in items})}


# ---------------------------------------------------------------- stage 2: 정제(0토큰)
NOISE_RE = re.compile(r"(https?://\S+|@\w+|#\w+|[^\w\s가-힣.,%·:;!?()\[\]'\"-])")


def compress_text(text, limit=1200):
    """0토큰 정제: 공백·중복 줄·과한 특수문자 정리. ctx_compress.py 가 있으면 그 요약 규칙을 흉내 낸다."""
    seen, out = set(), []
    for line in text.splitlines():
        s = re.sub(r"\s+", " ", line).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if sum(len(x) + 1 for x in out) >= limit:
            break
    joined = "\n".join(out)
    joined = NOISE_RE.sub(" ", joined)
    return re.sub(r"\s+", " ", joined).strip()[:limit]


def stage_refine(items):
    refined, dropped = [], 0
    for it in items:
        body = compress_text(it.get("text", ""))
        if len(body) < MIN_ITEM_CHARS:
            dropped += 1
            continue
        refined.append({**it, "body": body,
                        "keys": sorted({w for w in re.findall(r"[A-Za-z]{3,}|[가-힣]{2,}", body)
                                        if len(w) >= 3})[:12]})
    return refined, {"kept": len(refined), "dropped": dropped}


# ---------------------------------------------------------------- stage 3: 무료 가공
def free_model_ready():
    try:
        import urllib.request
        req = urllib.request.Request(FREE_MODEL + "/v1/models", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _local_model_name():
    """무료 모델 서버가 알려 주는 첫 모델 id 를 쓴다(모델명을 코드에 박지 않는다)."""
    try:
        import urllib.request
        with urllib.request.urlopen(FREE_MODEL + "/v1/models", timeout=2) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        data = d.get("data") or []
        if data and isinstance(data, list):
            return data[0].get("id") or ""
    except Exception as e:
        log("models probe fail %s" % e)
    return ""


def _local_summarize(model, text):
    """OpenAI 호환 chat/completions 로 요약. 실패하면 None."""
    import urllib.request
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "너는 한국어 금융 리서치 편집자다. 군더더기 없이 2문장으로 요약한다."},
            {"role": "user", "content": "다음 글을 한국어 2문장으로 요약해라. 숫자는 그대로 옮겨라.\n\n" + text},
        ],
        "max_tokens": 220,
        "temperature": 0.2,
    }).encode()
    req = urllib.request.Request(FREE_MODEL + "/v1/chat/completions", data=body,
                                 headers={"Content-Type": "application/json", "x-hermes-agent": "opct_chain"})
    with urllib.request.urlopen(req, timeout=25) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    ch = (d.get("choices") or [{}])[0]
    txt = ((ch.get("message") or {}).get("content") or ch.get("text") or "").strip()
    return txt or None


def stage_free_process(refined):
    """무료 경량 모델(:18081)이 있으면 요약을 맡기고, 없거나 실패하면 결정론 템플릿. 둘 다 토큰 0."""
    used = "template"
    model = _local_model_name()
    if model:
        used = "local18081"
        ok = 0
        for it in refined:
            try:
                txt = _local_summarize(model, it["body"][:1500])
                if txt:
                    it["summary"] = re.sub(r"\s+", " ", txt)[:400]
                    ok += 1
            except Exception as e:
                log("local model fail(%s) %s" % (it.get("title", "")[:20], e))
        if ok == 0:
            used = "template"
        else:
            used = "local18081(%d/%d)" % (ok, len(refined))
    for it in refined:
        if not it.get("summary"):
            # 템플릿 폴백: 제목을 반복하지 않고 본문 앞부분 + 키워드만.
            it["summary"] = re.sub(r"\s+", " ", it["body"])[:220]
            it["keywords"] = ", ".join(it.get("keys", [])[:5]) or "핵심"
    return refined, {"engine": used}


# ---------------------------------------------------------------- stage 4: 검증(0토큰)
def stage_verify(cards):
    """fail-closed: 필수 필드·길이·중복·출처가 하나라도 어긋나면 통과시키지 않는다."""
    errs = []
    seen = set()
    for c in cards:
        for f in ("title", "summary", "source"):
            if not str(c.get(f) or "").strip():
                errs.append("missing:%s:%s" % (f, c.get("title", "?")[:30]))
        if len(c.get("summary", "")) < 20:
            errs.append("short_summary:%s" % c.get("title", "?")[:30])
        h = hashlib.sha1((c.get("title", "") + c.get("summary", "")).encode()).hexdigest()
        if h in seen:
            errs.append("dup:%s" % c.get("title", "?")[:30])
        seen.add(h)
    return (len(errs) == 0), errs


# ---------------------------------------------------------------- stage 5: 발행
def stage_publish(cards, out_dir, meta, dry_run):
    out = Path(out_dir)
    payload = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "chain": VERSION,
        "engine": meta.get("engine"),
        "count": len(cards),
        "cards": cards,
    }
    md = ["# OPCT 리서치 자동 조립", "",
          "- 생성: %s · 체인 %s · 가공엔진 %s" % (payload["generated_at"], VERSION, meta.get("engine")),
          "- 카드 %d장" % len(cards), ""]
    for c in cards:
        md.append("## %s" % c["title"])
        md.append("")
        md.append(c["summary"])
        md.append("")
        md.append("- 출처: %s%s" % (c["source"], (" · " + c["url"]) if c.get("url") else ""))
        if c.get("keywords"):
            md.append("- 키워드: %s" % c["keywords"])
        md.append("")
    if dry_run:
        log("dry-run: would write %d cards to %s" % (len(cards), out))
        return {"written": False, "path": str(out)}
    out.mkdir(parents=True, exist_ok=True)
    (out / "opct_cards.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "opct_cards.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"written": True, "path": str(out), "count": len(cards)}


# ---------------------------------------------------------------- 오케스트레이터
def run(src_dir, out_dir, dry_run=False, self_test=False):
    t0 = time.time()
    if not enabled():
        print("OPCT_CHAIN_V1=0 — 체인 건너뜀(롤백 가드). 아무것도 쓰지 않았습니다.")
        return 0
    l1 = load1()
    if not self_test and l1 >= LOAD_MAX:
        print("loadavg %.2f >= %.1f — 이번 회차 건너뜀(옛 산출물 유지)." % (l1, LOAD_MAX))
        return 0

    if self_test:
        items = [
            {"source": "fixture_a.json", "title": "텔레그램 39채널 요약",
             "text": "퀀텀 알고리즘이 엔비디아 목표가를 상향했다.\n"
                     "타점읽어주는 여자는 반도체 비중확대를 언급했다.\n"
                     "머니서퍼는 현대차 목표가를 하향 조정했다.\n"
                     "퀀텀 알고리즘이 엔비디아 목표가를 상향했다.\n",
             "url": "https://example.test/a", "ts": "2026-12-22"},
            {"source": "fixture_b.txt", "title": "유튜브 자막 요약",
             "text": "OPCT는 0토큰 수집과 정제를 먼저 고정하고 무료 모델로 가공한 뒤 검증한다.\n"
                     "바이브 실행은 금지하고 단계 계약을 코드로 박아 둔다.\n"
                     "롤백 가드는 환경변수 하나로 체인 전체를 끈다.\n",
             "url": "", "ts": ""},
            {"source": "fixture_c.txt", "title": "짧은 잡음", "text": "짧음", "url": "", "ts": ""},
        ]
        col_meta = {"files": 3, "selftest": True}
    else:
        items, col_meta = stage_collect(src_dir)
    log("collect items=%d %s" % (len(items), col_meta))

    refined, ref_meta = stage_refine(items)
    log("refine %s" % ref_meta)

    cards = []
    for it in refined[:CARD_MAX]:
        cards.append({"title": it["title"], "summary": "", "source": it["source"],
                      "url": it.get("url", ""), "body": it["body"], "keys": it.get("keys", [])})

    processed, proc_meta = stage_free_process(cards)
    log("free_process %s" % proc_meta)
    cards = [{"title": c["title"], "summary": c.get("summary", ""), "source": c["source"],
              "url": c.get("url", ""), "keywords": c.get("keywords", "")} for c in processed]

    ok, errs = stage_verify(cards)
    if not ok:
        log("verify FAIL %s" % errs[:5])
        print("검증 실패 — 발행하지 않았습니다: %s" % "; ".join(errs[:5]))
        return 2
    log("verify PASS cards=%d" % len(cards))

    res = stage_publish(cards, out_dir, proc_meta, dry_run)
    log("publish %s" % res)
    print("OK chain=%s cards=%d engine=%s collect=%s refine=%s %.2fs%s"
          % (VERSION, len(cards), proc_meta.get("engine"), col_meta, ref_meta,
             time.time() - t0, " [self-test]" if self_test else ""))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DEF_SRC))
    ap.add_argument("--out", default=str(DEF_OUT))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    return run(a.src, a.out, a.dry_run, a.self_test)


if __name__ == "__main__":
    sys.exit(main())
