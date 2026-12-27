#!/usr/bin/env python3
"""Universal 0-won SLOT PACK generator for all Pickles (pickle~pickle_4)."""
import argparse, glob, os, re, subprocess, sys

HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
SCRIPTS = os.path.join(HERMES, "scripts")
PROJECTS = os.path.join(HERMES, "projects")
# 261227 fix: 실제 큐를 먼저 본다 (진행중/대기/보류/완료). 옛 projects는 뒤에서 호환용으로만.
QUEUE_ROOT = os.environ.get("HERMES_QUEUE_ROOT") or os.path.join(HERMES, "local_queue", "백로그_큐")
QB = os.path.join(SCRIPTS, "queue_board.py")
FREE_LLM = os.path.join(SCRIPTS, "free_llm_helper.py")

EXEC_GUARD = (
    "[고정 실행 가드]\n"
    "1) 조회·패치·검증은 n100_exec.py 1방 묶음(왕복 최소화, 통파일 출력 금지)\n"
    "2) 초안·분류·JSON 매핑은 free_llm_helper.py(Cloudflare/NVIDIA) 1순위 사용\n"
    "3) 완료는 실동작 증거(py_compile / ui_dynamic_gate / 전후 크기·캡처) 필수, 444 잠금 직접 수정 금지"
)


def run_cmd(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "").strip(), r.returncode
    except Exception as e:
        return f"[ERR] {e}", 1


def _ticket_name_match(tid, fn):
    if not fn.endswith(".md"):
        return False
    stem = fn[:-3]
    return stem == tid or tid in stem.split("_")


def _find_ticket_under(root, tid):
    if not os.path.isdir(root):
        return None
    for sub in ("진행중", "대기", "보류", "대기_격리", "완료"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dp, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in ("backups", "__pycache__", "_아카이브", "아카이브", "_backup"))
            for fn in sorted(files):
                if _ticket_name_match(tid, fn):
                    return os.path.join(dp, fn)
    return None


def find_ticket_md(tid):
    if not tid:
        return None
    hit = _find_ticket_under(QUEUE_ROOT, tid)
    if hit:
        return hit
    return _find_ticket_under(PROJECTS, tid)


def find_lessons(query_text, limit=3):
    kws = list(dict.fromkeys(w.lower() for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", query_text)))[:12]
    lesson_files = [
        os.path.join(HERMES, "lessons_learned.md"),
        os.path.join(HERMES, "state", "lessons_learned.md"),
        os.path.join(HERMES, "projects", "lessons_learned.md"),
    ]
    candidates = []
    for p in lesson_files:
        if not os.path.exists(p):
            continue
        try:
            for line in open(p, encoding="utf-8", errors="ignore"):
                s = line.strip()
                if len(s) < 12 or s.startswith("#"):
                    continue
                low = s.lower()
                score = sum(1 for k in kws if k in low)
                if score > 0:
                    candidates.append((score, s[:140]))
        except Exception:
            pass
    candidates.sort(key=lambda x: (-x[0], len(x[1])))
    out, seen = [], set()
    for _, s in candidates:
        if s in seen:
            continue
        seen.add(s)
        out.append("- " + s)
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", default="")
    ap.add_argument("--ticket", default="")
    ap.add_argument("--paths", nargs="*", default=[])
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()

    chunks = []
    if args.goal:
        chunks.append(f"GOAL: {args.goal}")

    t_body = ""
    t_path = find_ticket_md(args.ticket)
    if t_path:
        with open(t_path, encoding="utf-8", errors="ignore") as f:
            t_body = "".join(f.readline() for _ in range(60))
        chunks.append(f"[TICKET FILE: {t_path}]\n{t_body[:2400]}")
    elif args.ticket and os.path.exists(QB):
        out, rc = run_cmd([sys.executable, QB, "context", args.ticket], timeout=12)
        if out:
            chunks.append(f"[TICKET QB {args.ticket} rc={rc}]\n{out[:1600]}")

    for p in args.paths:
        ep = os.path.expanduser(p)
        if not os.path.exists(ep):
            chunks.append(f"[PATH MISSING] {ep}")
            continue
        if os.path.isdir(ep):
            names = sorted(os.listdir(ep))
            chunks.append(f"[DIR {ep}] {len(names)} items: {', '.join(names[:25])}")
        else:
            sz = os.path.getsize(ep)
            with open(ep, encoding="utf-8", errors="ignore") as f:
                head = "".join(f.readline() for _ in range(25))
            chunks.append(f"[FILE {ep}] {sz}B\n{head[:700]}")

    raw_ctx = "\n\n".join(chunks)[:5000]
    lessons = find_lessons((args.goal or "") + " " + t_body[:800], limit=3)

    if args.no_llm or not os.path.exists(FREE_LLM):
        print("=== SLOT PACK (NO-LLM) ===")
        print(raw_ctx[:2000])
    else:
        prompt = (
            "아래 실제 티켓과 폴더 정보에 있는 사실만 사용해 실행 슬롯용 8줄 이내 핵심 브리프를 한국어 개조식으로 써라. "
            "없는 과목명·파일명은 절대 지어내지 말고, 과목·범위·금지사항·첫 단계만 정확히 적어라.\n\n" + raw_ctx
        )
        out, rc = run_cmd([sys.executable, FREE_LLM, "--role", "role-1", prompt], timeout=35)
        if rc == 0 and out and len(out) > 10:
            print(f"=== SLOT PACK (0원 · rc={rc}) ===")
            lines=[l for l in out.splitlines() if re.match(r"^(?:[0-9]+[.)]|[-*•])", l.strip()) and re.search(r"[가-힣]", l)]; print(chr(10).join(lines[:10]) if lines else out[:1200])
        else:
            print(f"=== SLOT PACK FALLBACK (LLM rc={rc}) ===")
            print(raw_ctx[:1500])

    if lessons:
        print("\n[과거 교훈 TOP 3]")
        print("\n".join(lessons))

    print("\n" + EXEC_GUARD)


if __name__ == "__main__":
    main()
