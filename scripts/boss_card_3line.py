#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""boss_card_3line.py — 퇴근길 3줄 사장님 결재 카드 (0원 · 순수 파이썬 표준 라이브러리)

매일 퇴근길에 지우 님이 3줄만 읽고 끝낼 수 있게, 흩어진 숫자를 읽기 전용으로
한 번씩만 읽어 영문·개발 용어 없는 3줄로 압축한다. LLM 호출 0회.

읽는 곳(모두 읽기 전용, 파일마다 1회만):
  - state/autonomy_7day_scorecard.json   7일 성적표 · 지난 하루 완료 · 경고 · 미달 기준 · 어제 기록
  - state/queue_counts_ssot.json         최신 큐 숫자(대기 · 진행중 · 보류 · 완료)
  - state/queue_block_triage.json        막힌 일감(멈춤 · 되돌아옴 · 시간 지남) · 사람 결정 대기
  - state/map5_gaps_current.md           5지도 빈칸 1순위 (파일이 있을 때만)
  - state/regression_cases.json          되풀이 실패 · 예방주사
  - state/zero_poll_ask_pending.json     답을 기다리는 질문 (있을 때만)
  - local_queue/백로그_큐/제안함          지우 님 결재함(제안서 + _결재검토상태.json)

출력은 정확히 3줄(영문 알파벳 0개 · 개발 용어 0개):
  ① 좋아진 숫자
  ② 진짜 막힌 곳 1개 (없으면 "막힌 곳 없음")
  ③ 버튼 한 번으로 끝낼 결정 1개 (없으면 "오늘 결재할 건 없음")

원칙: 상태 파일 쓰기 0 · 새 파일/타이머/데몬/DB 0 · 삭제 0 · 비밀값/내부 주소 출력 0.
롤백: BOSS_CARD_3LINE_V1=0 → 아무 파일도 읽지 않고 조용히 끝(출력 0줄, 종료코드 0).

쓰는 법:
  python3 boss_card_3line.py                 # 3줄 출력
  python3 boss_card_3line.py --json          # 기계용 결괏값(줄 그대로 포함)
  python3 boss_card_3line.py --selftest      # 격리 자체 시험(임시 폴더만 사용)
  python3 boss_card_3line.py --state-dir /경로 --queue-root /경로
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
ENV_FLAG = "BOSS_CARD_3LINE_V1"

LATIN_RE = re.compile(r"[A-Za-z]")
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
HANGUL_RE = re.compile(r"[가-힣]")
LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.\-/]*")

# 출력 3줄에 남으면 안 되는 개발 용어(한글 표기 포함)
DEV_JARGON_TERMS: Tuple[str, ...] = (
    "파이프라인", "디버그", "컴파일", "리팩토링", "해시", "토큰", "데몬", "크론",
    "스냅샷", "레시피", "프록시", "체크섬", "롤백", "페이로드", "스키마", "트리아지",
    "티켓", "게이트", "리그레션", "슬롯", "엔드포인트", "타임아웃", "인덱스", "캐시",
    "스텁", "워커", "세션", "로드", "락",
)

# 결재함 분류 규칙(decision_exit.py 와 같은 기준)
CLOSED_STAGES = ("done", "보강요청", "자동닫기후보", "반려", "삭제됨")
BOSS_TITLE_WORDS = (
    "결제", "구매", "환불", "계약", "외부 발송", "밖으로 보내", "열쇠 교체", "키 교체",
    "비밀번호 교체", "보안 범위", "포트 개방", "방화벽 열", "영구 삭제", "휴지통 비우",
    "나스 정리", "NAS 정리", "NAS 용량 정리", "NAS_정리", "임시파일_정리", "미참조JS_정리",
    "삭제 승인", "결제 승인",
)
BOSS_BODY_WORDS = (
    "삭제해 주세요", "삭제 승인", "결제해 주세요", "구매해 주세요", "열쇠를 교체", "키를 교체",
    "보안 범위를 넓", "포트를 개방", "외부로 발송", "밖으로 보내 주세요",
    "사장님 결정이 필요", "사장님 결재가 필요",
)

# 되풀이 실패 원인 코드 → 쉬운 한글
REASON_PLAIN: Dict[str, str] = {
    "selftest_fake_reply": "형식뿐인 답장",
    "verify_fail": "검사에서 떨어진 일감",
    "timeout_no_heartbeat": "오래 멈춘 일감",
    "gitleaks": "비밀값이 섞인 결과물",
    "artifact_check": "결과물 확인에서 걸린 일감",
    "done_check_gate": "마무리 확인에서 걸린 일감",
    "ui_dynamic_gate": "화면 확인에서 걸린 일감",
}

# 대기 일감이 이만큼 쌓였을 때만 '막힘'으로 본다
QUEUE_WAIT_ALARM = 150


# ---------------------------------------------------------------------------
# 기본 도우미
# ---------------------------------------------------------------------------

def flag_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """롤백 스위치. BOSS_CARD_3LINE_V1=0 이면 꺼짐."""
    src = os.environ if env is None else env
    return str(src.get(ENV_FLAG, "1")).strip() != "0"


def _as_int(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return None


def _as_num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _as_dict(v: Any) -> Dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _dig(d: Any, *keys: str) -> Any:
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _read_text(path: Path, max_bytes: int = 262_144) -> str:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(max_bytes)
    except OSError:
        return ""
    return raw.decode("utf-8", errors="ignore")


def _read_json(path: Path) -> Any:
    txt = _read_text(path, 4_000_000)
    if not txt.strip():
        return None
    try:
        return json.loads(txt)
    except (ValueError, TypeError):
        return None


def _fmt_num(v: float) -> str:
    if float(v).is_integer():
        return str(int(v))
    return ("%.1f" % float(v)).rstrip("0").rstrip(".")


def plain_korean(text: Any, max_len: int = 48, fallback: str = "") -> str:
    """영문·개발 용어를 걷어 내고 쉬운 한글만 남긴다. 한글이 거의 없으면 fallback."""
    s = "" if text is None else str(text)
    s = IP_RE.sub(" ", s)
    s = LATIN_TOKEN_RE.sub(" ", s)
    for term in DEV_JARGON_TERMS:
        s = s.replace(term, " ")
    s = re.sub(r"[`*_~^<>|\[\]#=]+", " ", s)
    s = re.sub(r"[→←⇒⇐▶◀●◆■□★☆✓✔]", " ", s)
    s = s.replace('"', " ").replace("'", " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip(" .,:;·-–—/+")
    s = re.sub(r"\s+", " ", s)
    if len(HANGUL_RE.findall(s)) < 2:
        return fallback
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def validate_card_lines(lines: Any) -> Tuple[bool, List[str]]:
    """3줄 카드 불변식: 정확히 3줄 · 빈 줄 없음 · 영문/주소/개발 용어 0개."""
    errors: List[str] = []
    if not isinstance(lines, list) or len(lines) != 3:
        errors.append("line_count_must_be_3")
        return False, errors
    for i, line in enumerate(lines, start=1):
        if not isinstance(line, str) or not line.strip():
            errors.append("line_%d_empty" % i)
            continue
        if LATIN_RE.search(line):
            errors.append("line_%d_latin" % i)
        if IP_RE.search(line):
            errors.append("line_%d_ip" % i)
        for term in DEV_JARGON_TERMS:
            if term in line:
                errors.append("line_%d_jargon_%s" % (i, term))
    return (len(errors) == 0), errors


def _parse_pass_num(v: Any) -> Optional[int]:
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    if isinstance(v, str) and "/" in v:
        head = v.split("/", 1)[0].strip()
        if head.isdigit():
            return int(head)
    return None


# ---------------------------------------------------------------------------
# 1줄 — 좋아진 숫자
# ---------------------------------------------------------------------------

def _line1(sc: Dict[str, Any], rc: Dict[str, Any], qc: Dict[str, Any]) -> str:
    segs: List[str] = []
    improved: List[str] = []

    pc = _as_dict(sc.get("pass_criteria"))
    pass_count = _as_int(pc.get("pass_count"))
    total = _as_int(pc.get("total"))
    if pass_count is not None and total is not None and total > 0:
        segs.append("7일 성적표 합격 %d/%d" % (pass_count, total))

    comp = _as_dict(_dig(sc, "metrics", "compounding"))
    done24 = _as_int(comp.get("done_24h"))
    if done24 is not None and done24 >= 0:
        segs.append("지난 하루 완료 %d건" % done24)

    ops = _as_dict(_dig(sc, "metrics", "autonomy_maintenance", "ops_state"))
    warn = _as_int(ops.get("warn"))
    crit = _as_int(ops.get("critical"))
    if warn is not None and crit is not None and (warn + crit) == 0:
        segs.append("경고 0건")

    cases = rc.get("cases") if isinstance(rc.get("cases"), list) else []
    vacc = [
        c for c in cases
        if isinstance(c, dict) and isinstance(c.get("vaccine"), dict)
        and str(c.get("status") or "open").lower() not in ("resolved", "closed", "done")
    ]
    if vacc:
        hits = 0
        for c in vacc:
            v = _as_dict(c.get("vaccine"))
            h = _as_int(v.get("fail_count"))
            if h is None:
                h = _as_int(c.get("hits"))
            if h and h > hits:
                hits = h
        if hits > 0:
            segs.append("예방주사 %d개(같은 원인 %d번 막아냄)" % (len(vacc), hits))
        else:
            segs.append("예방주사 %d개" % len(vacc))

    # 어제 기록이 있을 때만 '어제보다' 비교를 붙인다
    hist = sc.get("daily_history") if isinstance(sc.get("daily_history"), list) else []
    prev: Optional[Dict[str, Any]] = None
    if len(hist) >= 2 and isinstance(hist[-1], dict):
        last_date = str(hist[-1].get("date") or "")
        for e in reversed(hist[:-1]):
            if isinstance(e, dict) and str(e.get("date") or "") != last_date:
                prev = e
                break
    if prev is not None:
        prev_pass = _parse_pass_num(prev.get("pass"))
        if pass_count is not None and prev_pass is not None and pass_count > prev_pass:
            improved.append("합격 %d칸" % (pass_count - prev_pass))
        prev_done = _as_int(prev.get("done_24h"))
        if done24 is not None and prev_done is not None and done24 > prev_done:
            improved.append("완료 %d건" % (done24 - prev_done))

    if not segs:
        return "① 좋아진 숫자: 아직 잴 숫자가 없어요"
    body = " · ".join(segs)
    if improved:
        return "① 좋아진 숫자: 어제보다 %s 늘었어요 — %s" % (", ".join(improved), body)
    return "① 좋아진 숫자: %s" % body


# ---------------------------------------------------------------------------
# 2줄 — 진짜 막힌 곳 1개
# ---------------------------------------------------------------------------

def _gap_ratio(c: Dict[str, Any]) -> float:
    """목표에서 얼마나 크게 어긋났는지(상대 비율). 클수록 급하다."""
    cur = _as_num(c.get("current"))
    tgt = _as_num(c.get("target_value"))
    op = str(c.get("op") or "")
    if cur is None or tgt is None:
        return -1.0
    if op in (">=", ">"):
        return (tgt - cur) / abs(tgt) if tgt else (1.0 if cur < tgt else 0.0)
    if op in ("<=", "<"):
        return (cur - tgt) / abs(tgt) if tgt else (1.0 if cur > tgt else 0.0)
    if op == "==":
        return abs(cur - tgt) / (abs(tgt) if tgt else 1.0)
    return abs(cur - tgt) / (abs(tgt) if tgt else 1.0)


def _criterion_ko(c: Dict[str, Any]) -> str:
    key = str(c.get("key") or "")
    cur = _as_num(c.get("current"))
    tgt = _as_num(c.get("target_value"))
    unit = str(c.get("unit") or "")
    if key == "strict_pct" and cur is not None and tgt is not None:
        return "일관성 %s%% — 목표 %s%%보다 %s%% 낮아요" % (
            _fmt_num(cur), _fmt_num(tgt), _fmt_num(round(tgt - cur, 1)))
    if key == "lock_max_s" and cur is not None and tgt is not None:
        return "한 번에 하나씩 쓰는 자리를 기다린 최대 시간이 %s초 — 목표 %s초 이하예요" % (
            _fmt_num(cur), _fmt_num(tgt))
    if key == "done_24h" and cur is not None and tgt is not None:
        return "지난 하루 완료 %s건 — 목표 %s건에 모자라요" % (_fmt_num(cur), _fmt_num(tgt))
    if key == "load1" and cur is not None and tgt is not None:
        return "일이 몰려 부하가 %s까지 올라왔어요 — 목표는 %s 아래예요" % (_fmt_num(cur), _fmt_num(tgt))
    if key == "orphans" and cur is not None:
        return "숨은 프로세스가 %s건 남아 있어요 — 0건이어야 해요" % _fmt_num(cur)
    if key == "ops_alerts" and cur is not None:
        return "운영 경고가 %s건 떠 있어요 — 0건이어야 해요" % _fmt_num(cur)
    label = plain_korean(c.get("label"), 26)
    target_txt = plain_korean(c.get("target"), 14)
    if label and cur is not None:
        if target_txt:
            return "%s %s%s — 목표 %s에 못 미쳐요" % (label, _fmt_num(cur), unit, target_txt)
        return "%s %s%s — 목표에 못 미쳐요" % (label, _fmt_num(cur), unit)
    return "7일 성적표 항목 하나가 목표에 못 미쳐요"


def _top_gap_from_markdown(text: str) -> str:
    """map5_gaps_current.md 에서 1순위 빈칸 한 줄을 뽑는다(표 첫 행 → 번호 목록 순)."""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:\-|]+\|\s*$", lines[i + 1]):
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                cands = [c for c in cells if len(HANGUL_RE.findall(c)) >= 4]
                if cands:
                    return cands[0]
                j += 1
            break
    for ln in lines:
        m = re.match(r"^\s*(?:\d+[.)]|[-*•])\s+(.+)$", ln)
        if m and len(HANGUL_RE.findall(m.group(1))) >= 4:
            return m.group(1)
    return ""


def _line2(sc: Dict[str, Any], bt: Dict[str, Any], rc: Dict[str, Any],
           qc: Dict[str, Any], gaps_txt: str) -> str:
    # 1) 운영 경고
    ops = _dig(sc, "metrics", "autonomy_maintenance", "ops_state")
    if isinstance(ops, dict):
        crit = _as_int(ops.get("critical")) or 0
        warn = _as_int(ops.get("warn")) or 0
        if crit > 0:
            return "② 막힌 곳: 운영 경고 심각 %d건이 떠 있어요" % crit
        if warn > 0:
            return "② 막힌 곳: 운영 경고 %d건이 떠 있어요" % warn

    # 2) 일감이 걸려 멈춘 곳
    counts = _as_dict(bt.get("counts"))
    pd = _as_dict(counts.get("pending_done"))
    stuck = _as_int(pd.get("stuck")) or 0
    if stuck > 0:
        return "② 막힌 곳: 끝난 일감 %d건이 마무리 확인에서 멈춰 있어요" % stuck
    rq = _as_dict(counts.get("return_quarantine"))
    blocked = _as_int(rq.get("blocked")) or 0
    if blocked > 0:
        return "② 막힌 곳: 되돌아온 일감 %d건이 다시 못 들어가 막혀 있어요" % blocked
    el = _as_dict(counts.get("expired_lease"))
    expired = _as_int(el.get("n")) or 0
    if expired > 0:
        return "② 막힌 곳: 일감 %d건이 시간이 다 지났는데 아직 안 풀려 있어요" % expired

    # 3) 되풀이 실패(예방주사로 흡수된 원인은 뺀다)
    cases = rc.get("cases") if isinstance(rc.get("cases"), list) else []
    fails: List[Dict[str, Any]] = []
    for c in cases:
        if not isinstance(c, dict):
            continue
        if isinstance(c.get("vaccine"), dict):
            continue
        status = str(c.get("status") or "open").lower()
        if status in ("resolved", "closed", "done"):
            continue
        fails.append(c)
    if fails:
        fails.sort(key=lambda c: (-(_as_int(c.get("hits")) or 0), str(c.get("first_seen") or "")))
        top = fails[0]
        reason = str(top.get("reason") or "")
        plain = REASON_PLAIN.get(reason) or plain_korean(top.get("detail"), 34) or "원인 확인이 필요한 되풀이 실패"
        return "② 막힌 곳: 되풀이 실패 %d건, 그중 대표는 %s" % (len(fails), plain)

    # 4) 7일 성적표 미달 항목 중 가장 크게 어긋난 1개
    pc = _as_dict(sc.get("pass_criteria"))
    crits = pc.get("criteria") if isinstance(pc.get("criteria"), list) else []
    failing = [c for c in crits if isinstance(c, dict) and c.get("pass") is False]
    if failing:
        worst = max(failing, key=_gap_ratio)
        txt = _criterion_ko(worst)
        if txt:
            return "② 막힌 곳: %s" % txt

    # 5) 5지도 빈칸 1순위
    if gaps_txt and gaps_txt.strip():
        gap = plain_korean(_top_gap_from_markdown(gaps_txt), 46)
        if gap:
            return "② 막힌 곳: 5지도 빈칸 1순위 — %s" % gap

    # 6) 대기 일감이 크게 쌓였을 때
    qcounts = _as_dict(qc.get("queue_counts"))
    waiting = _as_int(qcounts.get("대기")) or 0
    if waiting >= QUEUE_WAIT_ALARM:
        return "② 막힌 곳: 대기 일감이 %d건 쌓여 있어요" % waiting

    return "② 막힌 곳: 막힌 곳 없음"


# ---------------------------------------------------------------------------
# 3줄 — 버튼 한 번으로 끝낼 결정 1개
# ---------------------------------------------------------------------------

def _scan_proposals(queue_root: Optional[Path], now: float) -> Dict[str, Any]:
    """결재함(제안함)을 읽기 전용으로 훑어 decision_exit.py 와 같은 칸으로 나눈다."""
    out: Dict[str, Any] = {
        "boss_wait": [], "exit48": [], "coord_wait": [], "dev_wait": [],
        "other": [], "approved_cleanup": [], "scanned": 0,
    }
    if queue_root is None:
        return out
    prop = Path(queue_root) / "제안함"
    if not prop.is_dir():
        return out
    state = _as_dict(_read_json(prop / "_결재검토상태.json"))
    reg = _as_dict(_read_json(prop / "_문서번호.json"))
    try:
        names = sorted(os.listdir(prop))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".md") or name.startswith("_") or ".bak" in name:
            continue
        fp = prop / name
        try:
            st = fp.stat()
        except OSError:
            continue
        txt = _read_text(fp, 200_000)
        if "## 처리 결과" in txt:
            continue
        e = _as_dict(state.get(name))
        stage = str(e.get("stage") or "").strip()
        if stage in CLOSED_STAGES:
            continue
        if stage == "승인완료":
            bucket = "approved_cleanup"
        elif e.get("exit_48h"):
            bucket = "exit48"
        elif stage == "coord":
            bucket = "coord_wait"
        elif stage == "boss":
            bucket = "boss_wait"
        elif stage in ("dev", ""):
            bucket = "dev_wait"
        else:
            bucket = "other"
        title = str(e.get("title") or "")
        head = title + " " + name
        needs_boss = str(e.get("route") or "") == "boss" or any(w in head for w in BOSS_TITLE_WORDS)
        if not needs_boss and txt:
            body = txt[:4000]
            needs_boss = any(w in body for w in BOSS_BODY_WORDS)
        no = _as_int(e.get("proposal_no"))
        if no is None:
            no = _as_int(reg.get(name))
        if no is None:
            m = re.search(r"^제안 번호:\s*(\d+)", txt, re.M)
            if m:
                no = int(m.group(1))
        out[bucket].append({
            "no": no or 0,
            "needs_boss": bool(needs_boss),
            "mtime": st.st_mtime,
            "age_h": round(max(0.0, (now - st.st_mtime) / 3600.0), 1),
        })
        out["scanned"] += 1
    return out


def _line3(proposals: Dict[str, Any], bt: Dict[str, Any], ask: Dict[str, Any]) -> str:
    boss_wait = proposals.get("boss_wait", [])
    exit48 = proposals.get("exit48", [])
    other_boss: List[Dict[str, Any]] = []
    for key in ("coord_wait", "dev_wait", "other", "approved_cleanup"):
        for it in proposals.get(key, []):
            if it.get("needs_boss"):
                other_boss.append(it)

    ready = list(boss_wait) + list(exit48) + other_boss
    if ready:
        # 지우 님 결정이 꼭 필요한 것 → 오래 기다린 것(1분 같은 시각은 동점) → 번호 작은 것
        ready.sort(key=lambda it: (0 if it.get("needs_boss") else 1,
                                   int(float(it.get("mtime") or 0.0) // 60),
                                   int(it.get("no") or 999999)))
        top = ready[0]
        no_txt = "%d번" % top["no"] if top.get("no") else "한 건"
        if exit48 and not boss_wait and not other_boss:
            return ("③ 결재할 것: 48시간 넘게 답 없는 제안 %d건 — 그중 가장 오래된 %s 하나만 "
                    "승인·반려 버튼 한 번이면 끝나요" % (len(exit48), no_txt))
        if boss_wait and not exit48 and not other_boss:
            return ("③ 결재할 것: 사장님 결재만 남은 제안 %d건 — %s 하나만 "
                    "승인·반려 버튼 한 번이면 끝나요" % (len(boss_wait), no_txt))
        return ("③ 결재할 것: 지우 님 결정을 기다리는 제안 %d건 — %s 하나만 "
                "승인·반려 버튼 한 번이면 끝나요" % (len(ready), no_txt))

    hd = _as_int(bt.get("human_decision_n"))
    if hd is None and isinstance(bt.get("human_decision"), list):
        hd = len(bt["human_decision"])
    if hd and hd > 0:
        return "③ 결재할 것: 사람 손이 필요한 판단 %d건 — 가장 급한 1건만 확인 버튼 한 번이면 끝나요" % hd

    pend = _as_int(ask.get("pending_count"))
    if pend and pend > 0:
        return "③ 결재할 것: 답을 기다리는 질문 %d건 — 그중 1건만 답을 누르면 돼요" % pend

    return "③ 결재할 것: 오늘 결재할 건 없음"


# ---------------------------------------------------------------------------
# 카드 만들기
# ---------------------------------------------------------------------------

def build_card(state_dir: Path, queue_root: Optional[Path] = None,
               now: Optional[float] = None, enabled: bool = True) -> Dict[str, Any]:
    """상태를 읽기 전용으로 한 번씩 읽어 3줄 카드를 만든다."""
    if not enabled:
        return {
            "ok": True, "enabled": False, "reason": "flag_off_rollback",
            "version": VERSION, "lines": [], "text": "", "errors": [],
        }
    now = time.time() if now is None else float(now)
    state_dir = Path(state_dir)

    sc = _as_dict(_read_json(state_dir / "autonomy_7day_scorecard.json"))
    qc = _as_dict(_read_json(state_dir / "queue_counts_ssot.json"))
    bt = _as_dict(_read_json(state_dir / "queue_block_triage.json"))
    rc = _as_dict(_read_json(state_dir / "regression_cases.json"))
    ask = _as_dict(_read_json(state_dir / "zero_poll_ask_pending.json"))
    gaps_txt = _read_text(state_dir / "map5_gaps_current.md")
    proposals = _scan_proposals(queue_root, now)

    raw_lines = [
        _line1(sc, rc, qc),
        _line2(sc, bt, rc, qc, gaps_txt),
        _line3(proposals, bt, ask),
    ]
    # 마지막 안전망: 3줄 어디에도 영문·개발 용어·주소가 남지 않게 한 번 더 걷어 낸다
    lines = [plain_korean(ln, 220, ln) for ln in raw_lines]
    ok, errors = validate_card_lines(lines)

    facts = {
        "generated_epoch": round(now, 1),
        "sources": {
            "scorecard": bool(sc),
            "queue_counts": bool(qc),
            "block_triage": bool(bt),
            "regression": bool(rc),
            "ask_pending": bool(ask),
            "map5_gaps": bool(gaps_txt.strip()),
            "proposals_scanned": proposals.get("scanned", 0),
        },
        "proposals_counts": {
            k: len(proposals.get(k, []))
            for k in ("boss_wait", "exit48", "coord_wait", "dev_wait", "other", "approved_cleanup")
        },
        "queue_counts": _as_dict(qc.get("queue_counts")),
    }
    return {
        "ok": ok, "enabled": True, "version": VERSION,
        "lines": lines, "text": "\n".join(lines),
        "errors": errors, "facts": facts,
    }


# ---------------------------------------------------------------------------
# 기본 경로
# ---------------------------------------------------------------------------

def default_paths(state_dir_arg: Optional[str] = None,
                  queue_root_arg: Optional[str] = None) -> Tuple[Path, Path]:
    hermes_home = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    if state_dir_arg:
        state_dir = Path(state_dir_arg)
    elif os.environ.get("BOSS_CARD_STATE_DIR"):
        state_dir = Path(os.environ["BOSS_CARD_STATE_DIR"])
    else:
        state_dir = hermes_home / "state"
    if queue_root_arg:
        queue_root = Path(queue_root_arg)
    elif os.environ.get("BOSS_CARD_QUEUE_ROOT"):
        queue_root = Path(os.environ["BOSS_CARD_QUEUE_ROOT"])
    elif os.environ.get("HERMES_QUEUE_ROOT"):
        queue_root = Path(os.environ["HERMES_QUEUE_ROOT"])
    else:
        queue_root = hermes_home / "local_queue" / "백로그_큐"
    return state_dir, queue_root


# ---------------------------------------------------------------------------
# 격리 자체 시험 (임시 폴더만 사용 · 실제 상태 파일 안 건드림)
# ---------------------------------------------------------------------------

def _selftest() -> int:
    passed = 0

    def check(cond: bool, name: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError("SELFTEST_FAIL: " + name)
        passed += 1

    def _wjson(path: Path, obj: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)

        # ---- 1) 정상 데이터: 3줄 · 각 줄 내용 ----
        st = base / "normal" / "state"
        qr = base / "normal" / "queue"
        _wjson(st / "autonomy_7day_scorecard.json", {
            "pass_criteria": {
                "pass_count": 4, "total": 6,
                "criteria": [
                    {"key": "strict_pct", "label": "일관성 strict", "target": "≥95%",
                     "target_value": 95.0, "op": ">=", "current": 83.4, "unit": "%", "pass": False},
                    {"key": "ops_alerts", "label": "ops 경고", "target": "0건",
                     "target_value": 0, "op": "==", "current": 0, "unit": "건", "pass": True},
                    {"key": "lock_max_s", "label": "board.lock 최대 대기", "target": "≤30s",
                     "target_value": 30.0, "op": "<=", "current": 60.0, "unit": "s", "pass": False},
                    {"key": "done_24h", "label": "24h 완료", "target": "≥70건",
                     "target_value": 70, "op": ">=", "current": 76, "unit": "건", "pass": True},
                ],
            },
            "metrics": {
                "compounding": {"done_24h": 76},
                "autonomy_maintenance": {"ops_state": {"available": True, "overall": "ok", "warn": 0, "critical": 0}},
            },
            "daily_history": [
                {"date": "2026-12-28", "pass": "4/6", "done_24h": 76, "ops_alerts": 0},
            ],
        })
        _wjson(st / "queue_counts_ssot.json", {
            "ts": "2026-12-28T11:08:51+09:00",
            "queue_counts": {"대기": 83, "진행중": 16, "보류": 0, "제안함": 2, "완료": 3773, "취소": 8},
        })
        _wjson(st / "queue_block_triage.json", {
            "counts": {
                "pending_done": {"total": 30, "pending": 0, "retry": 0, "stuck": 0},
                "expired_lease": {"n": 1, "sample": ["pickle/auto_261228-212_x"]},
                "return_quarantine": {"total": 4, "blocked": 0, "unblocked": 4},
            },
            "human_decision_n": 0,
        })
        _wjson(st / "regression_cases.json", {
            "cases": [
                {"id": "rc_a", "status": "open", "verdict": "hold", "hits": 1,
                 "reason": "selftest_fake_reply", "detail": "형식뿐인 답장 차단 시연"},
                {"id": "vac_b", "status": "open", "verdict": "warn", "hits": 39,
                 "reason": "timeout_no_heartbeat", "detail": "오래 멈춘 일감",
                 "vaccine": {"cause": "timeout_no_heartbeat", "fail_count": 39}},
            ],
        })
        prop = qr / "제안함"
        prop.mkdir(parents=True, exist_ok=True)
        (prop / "p_one.md").write_text("# 제안 하나\n본문 실측 근거\n", encoding="utf-8")
        (prop / "p_two.md").write_text("# 제안 둘\n본문\n", encoding="utf-8")
        _wjson(prop / "_결재검토상태.json", {
            "p_one.md": {"stage": "boss", "exit_48h": True, "route": "auto", "title": "가짜 제목"},
            "p_two.md": {"stage": "boss", "exit_48h": True, "route": "auto", "title": "둘째"},
        })
        _wjson(prop / "_문서번호.json", {"p_one.md": 907, "p_two.md": 909})

        r1 = build_card(st, qr, now=1798423000.0, enabled=True)
        check(r1["ok"] is True and len(r1["lines"]) == 3, "normal_3lines")
        check(not LATIN_RE.search(r1["text"]), "normal_no_latin")
        check("합격 4/6" in r1["lines"][0], "line1_pass_count")
        check("완료 76건" in r1["lines"][0], "line1_done24")
        check("경고 0건" in r1["lines"][0], "line1_zero_warn")
        check("예방주사 1개" in r1["lines"][0] and "39번" in r1["lines"][0], "line1_vaccine")
        check(r1["lines"][0].endswith(")"), "line1_paren_kept")
        check("일감 1건이 시간이 다 지났는데" in r1["lines"][1], "line2_expired_lease")
        check("48시간 넘게 답 없는 제안 2건" in r1["lines"][2], "line3_exit48_count")
        check("907번" in r1["lines"][2], "line3_oldest_no")
        check(r1["facts"]["proposals_counts"]["exit48"] == 2, "facts_exit48")
        check(r1["facts"]["sources"]["scorecard"] is True, "facts_source_scorecard")

        # ---- 2) 우선순위: 운영 경고가 있으면 그게 1순위 ----
        st2 = base / "warn" / "state"
        _wjson(st2 / "autonomy_7day_scorecard.json", {
            "metrics": {"autonomy_maintenance": {"ops_state": {"warn": 3, "critical": 0}}},
            "pass_criteria": {"pass_count": 1, "total": 6, "criteria": []},
        })
        _wjson(st2 / "queue_block_triage.json", {
            "counts": {"expired_lease": {"n": 5}, "pending_done": {"stuck": 2}},
        })
        r2 = build_card(st2, base / "warn" / "queue", now=1798423000.0)
        check("운영 경고 3건" in r2["lines"][1], "priority_ops_warn_first")
        check(r2["ok"] is True, "warn_card_ok")

        # ---- 3) 성적표 미달 항목: 가장 크게 어긋난 것 1개 + 영문/용어 섞인 라벨도 안전 ----
        st3 = base / "crit" / "state"
        _wjson(st3 / "autonomy_7day_scorecard.json", {
            "pass_criteria": {"pass_count": 2, "total": 6, "criteria": [
                {"key": "strict_pct", "label": "일관성 strict", "target": "≥95%",
                 "target_value": 95.0, "op": ">=", "current": 83.4, "unit": "%", "pass": False},
                {"key": "lock_max_s", "label": "board.lock 최대 대기", "target": "≤30s",
                 "target_value": 30.0, "op": "<=", "current": 60.0, "unit": "s", "pass": False},
            ]},
        })
        r3 = build_card(st3, base / "crit" / "queue", now=1798423000.0)
        check("자리를 기다린 최대 시간이 60초" in r3["lines"][1], "worst_criterion_lock")
        check(r3["ok"] is True and not LATIN_RE.search(r3["text"]), "criterion_no_latin")

        # 반례: 모르는 항목의 라벨에 영문·개발 용어·주소가 섞여도 3줄은 깨끗해야 한다
        st3b = base / "crit_dirty" / "state"
        _wjson(st3b / "autonomy_7day_scorecard.json", {
            "pass_criteria": {"criteria": [
                {"key": "weird_api", "label": "API 게이트 해시 비율 10.0.0.1", "target": "<10",
                 "target_value": 10.0, "op": ">=", "current": 21.5, "unit": "%", "pass": False},
            ]},
        })
        r3b = build_card(st3b, base / "crit_dirty" / "queue", now=1798423000.0)
        check(r3b["ok"] is True, "dirty_label_ok")
        check(not LATIN_RE.search(r3b["text"]) and not IP_RE.search(r3b["text"]), "dirty_label_no_latin_ip")
        check(all(t not in r3b["text"] for t in DEV_JARGON_TERMS), "dirty_label_no_jargon")

        # ---- 4) 빈 파일 · 빈 폴더 안전 처리 ----
        st4 = base / "empty" / "state"
        st4.mkdir(parents=True)
        for nm in ("autonomy_7day_scorecard.json", "queue_counts_ssot.json",
                   "queue_block_triage.json", "regression_cases.json",
                   "zero_poll_ask_pending.json", "map5_gaps_current.md"):
            (st4 / nm).write_text("", encoding="utf-8")
        r4 = build_card(st4, base / "empty" / "queue", now=1798423000.0)
        check(r4["ok"] is True and len(r4["lines"]) == 3, "empty_files_3lines")
        check("아직 잴 숫자가 없어요" in r4["lines"][0], "empty_line1")
        check("막힌 곳 없음" in r4["lines"][1], "empty_line2")
        check("오늘 결재할 건 없음" in r4["lines"][2], "empty_line3")

        # 아예 없는 경로(파일 자체가 없음)도 안전
        r4b = build_card(base / "nope" / "state", base / "nope" / "queue", now=1798423000.0)
        check(r4b["ok"] is True and len(r4b["lines"]) == 3, "missing_path_safe")
        check("막힌 곳 없음" in r4b["lines"][1] and "오늘 결재할 건 없음" in r4b["lines"][2], "missing_path_defaults")

        # ---- 5) 깨진 파일(잘못된 JSON · 이상한 값)도 안전 ----
        st5 = base / "corrupt" / "state"
        st5.mkdir(parents=True)
        (st5 / "autonomy_7day_scorecard.json").write_text("{broken json", encoding="utf-8")
        (st5 / "queue_counts_ssot.json").write_text("[1,2,3]", encoding="utf-8")
        (st5 / "queue_block_triage.json").write_text("null", encoding="utf-8")
        (st5 / "regression_cases.json").write_text('{"cases": "nope"}', encoding="utf-8")
        (st5 / "map5_gaps_current.md").write_text("| a | b |\n|---|---|\n| x | y |\n", encoding="utf-8")
        r5 = build_card(st5, base / "corrupt" / "queue", now=1798423000.0)
        check(r5["ok"] is True and len(r5["lines"]) == 3, "corrupt_safe")
        check("막힌 곳 없음" in r5["lines"][1], "corrupt_line2")

        # 불리언/문자열을 숫자로 착각하지 않는다
        st5b = base / "bools" / "state"
        _wjson(st5b / "autonomy_7day_scorecard.json", {
            "metrics": {
                "compounding": {"done_24h": True},
                "autonomy_maintenance": {"ops_state": {"warn": True, "critical": False}},
            },
            "pass_criteria": {"pass_count": "4", "total": 6},
        })
        r5b = build_card(st5b, base / "bools" / "queue", now=1798423000.0)
        check("완료" not in r5b["lines"][0] and "경고 0건" not in r5b["lines"][0], "bool_not_int")

        # ---- 6) 5지도 빈칸 파일(있을 때만) ----
        st6 = base / "gap" / "state"
        st6.mkdir(parents=True, exist_ok=True)
        (st6 / "map5_gaps_current.md").write_text(
            "# 5지도 진짜 빈칸\n\n| 순위 | 빈칸 | 이유 |\n|---|---|---|\n"
            "| 1 | 교통 법규 서가가 비어 있음 | 아직 0권 |\n"
            "| 2 | 신호 설비 책이 오래됨 | 2024년 |\n", encoding="utf-8")
        r6 = build_card(st6, base / "gap" / "queue", now=1798423000.0)
        check("5지도 빈칸 1순위" in r6["lines"][1], "map5_top_gap")
        check("교통 법규 서가가 비어 있음" in r6["lines"][1], "map5_top_gap_text")
        check(r6["ok"] is True and not LATIN_RE.search(r6["text"]), "map5_no_latin")

        # ---- 7) 결재함: 지우 님 결정이 꼭 필요한 제안(route=boss) ----
        st7 = base / "boss" / "state"
        st7.mkdir(parents=True, exist_ok=True)
        qr7 = base / "boss" / "queue"
        p7 = qr7 / "제안함"
        p7.mkdir(parents=True, exist_ok=True)
        (p7 / "b_one.md").write_text("# 제안 셋\n사장님 결재가 필요합니다\n", encoding="utf-8")
        _wjson(p7 / "_결재검토상태.json", {"b_one.md": {"stage": "coord", "route": "boss"}})
        _wjson(p7 / "_문서번호.json", {"b_one.md": 951})
        r7 = build_card(st7, qr7, now=1798423000.0)
        check("지우 님 결정을 기다리는 제안 1건" in r7["lines"][2], "boss_needs_decision")
        check("951번" in r7["lines"][2], "boss_no")

        # ---- 8) 어제 기록이 있으면 '어제보다' 비교 ----
        st8 = base / "hist" / "state"
        _wjson(st8 / "autonomy_7day_scorecard.json", {
            "pass_criteria": {"pass_count": 4, "total": 6},
            "metrics": {"compounding": {"done_24h": 76}},
            "daily_history": [
                {"date": "2026-12-27", "pass": "3/6", "done_24h": 60},
                {"date": "2026-12-28", "pass": "4/6", "done_24h": 76},
            ],
        })
        r8 = build_card(st8, base / "hist" / "queue", now=1798423000.0)
        check("어제보다" in r8["lines"][0] and "합격 1칸" in r8["lines"][0], "hist_improved_pass")
        check("완료 16건" in r8["lines"][0], "hist_improved_done")

        # ---- 9) 줄 검사기: 반례(줄 수 · 영문 · 개발 용어 · 주소) ----
        ok_bad1, e1 = validate_card_lines(["한 줄만"])
        check(ok_bad1 is False and "line_count_must_be_3" in e1, "validator_line_count")
        ok_bad2, e2 = validate_card_lines(["① 좋아진 숫자: ok", "② 막힌 곳: 없음", "③ 결재할 것: 없음"])
        check(ok_bad2 is False and any("latin" in x for x in e2), "validator_latin")
        ok_bad3, e3 = validate_card_lines(["① 좋아진 숫자: 좋음", "② 막힌 곳: 데몬 오류", "③ 결재할 것: 확인"])
        check(ok_bad3 is False and any("jargon" in x for x in e3), "validator_jargon")
        ok_bad4, e4 = validate_card_lines(["① 좋아진 숫자: 좋음", "② 막힌 곳: 10.0.0.1", "③ 결재할 것: 확인"])
        check(ok_bad4 is False and any("ip" in x for x in e4), "validator_ip")

        # ---- 10) 걷어내기 필터 ----
        s10 = plain_korean("API timeout 500 파이프라인 해시 불일치 10.0.0.1", 60, "")
        check(bool(s10) and not LATIN_RE.search(s10) and not IP_RE.search(s10), "sanitizer_latin_ip")
        check(all(t not in s10 for t in DEV_JARGON_TERMS), "sanitizer_jargon")
        check(plain_korean("hello world 123", 40, "대체문구") == "대체문구", "sanitizer_fallback_when_no_hangul")

        # ---- 11) 롤백: BOSS_CARD_3LINE_V1=0 ----
        check(flag_enabled({}) is True, "flag_default_on")
        check(flag_enabled({"BOSS_CARD_3LINE_V1": "1"}) is True, "flag_explicit_on")
        check(flag_enabled({"BOSS_CARD_3LINE_V1": "0"}) is False, "flag_off")
        r11 = build_card(base / "never_read" / "state", base / "never_read" / "queue",
                         now=1798423000.0, enabled=flag_enabled({"BOSS_CARD_3LINE_V1": "0"}))
        check(r11["enabled"] is False and r11["lines"] == [] and r11["text"] == "", "rollback_no_output")
        check(r11["ok"] is True and r11.get("reason") == "flag_off_rollback", "rollback_reason")
        check(not (base / "never_read").exists(), "rollback_reads_nothing")

    print("BOSS_CARD_3LINE_SELFTEST PASS count=%d" % passed)
    return 0


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="퇴근길 3줄 사장님 결재 카드 (0원 · 읽기 전용)")
    ap.add_argument("--state-dir", default=None, help="상태 파일 폴더(기본: ~/.hermes/state)")
    ap.add_argument("--queue-root", default=None, help="백로그 큐 폴더(제안함이 들어 있는 곳)")
    ap.add_argument("--json", action="store_true", help="기계용 결괏값 출력")
    ap.add_argument("--selftest", action="store_true", help="격리 자체 시험")
    ap.add_argument("--version", action="store_true", help="버전")
    args = ap.parse_args(argv)

    if args.version:
        print(VERSION)
        return 0
    if args.selftest:
        return _selftest()

    if not flag_enabled():
        # 롤백: 아무 파일도 읽지 않고 조용히 끝
        if args.json:
            print(json.dumps({"ok": True, "enabled": False, "reason": "flag_off_rollback",
                              "version": VERSION, "lines": [], "text": ""}, ensure_ascii=False))
        return 0

    state_dir, queue_root = default_paths(args.state_dir, args.queue_root)
    result = build_card(state_dir, queue_root, enabled=True)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        sys.stdout.write(result["text"] + "\n")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
