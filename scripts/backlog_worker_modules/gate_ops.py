from __future__ import annotations
from .common import *
from .queue_ops import run_qb


def record_failure(qb, dest: Path, meta: dict, quality_msg: str) -> None:
    """실패 1회 기록: 시도 횟수 +1, 2회째면 강한 담당자 필요 표시 + 피클 알림(쉬는 시간 없음)."""
    tid = meta.get("id") or dest.stem.split("_")[0]
    try:
        m2, b2 = qb.parse(dest)
        att = int(m2.get("attempts") or 0) + 1
        upd = {"attempts": str(att)}
        if att >= 2:
            upd["needs_strong"] = "1"
        qb.write_fm(dest, m2, b2, upd)
        if att >= 2:
            post_event({"source": WHO, "to": "pickle",
                        "task": f"[{tid}] 2회 실패 → 강한 담당자 필요: {dest.stem}",
                        "status": "blocked",
                        "summary": f"자율 워커가 2번 실패했습니다({quality_msg[:200]}). 강한 담당자가 가져가야 합니다."})
    except Exception as exc:
        log(f"[record_failure] 시도 횟수 기록 실패: {exc}", "warn")


def _reshape_after_reject(dest, reason):
    try:
        t = dest.read_text(encoding="utf-8", errors="ignore")
        if "거절 뒤 모양 고침" in t:
            return
        paths = sorted(set(re.findall(r"/(?:home|mnt)/[^\s'`,)]+", t)))[:6]
        block = "\n\n## 거절 뒤 모양 고침\n- 거절 이유: " + str(reason)[:200] + "\n"
        block += "".join("- 확인할 자리: %s\n" % x for x in paths) or "- 확인할 자리: 티켓 본문에 적힌 폴더와 파일\n"
        block += "- 끝난 모양: 실제로 확인한 자리와 건수와 증거 파일이 함께 있어야 완료입니다.\n"
        block += "- 다시 배정 조건: 위 확인 자리와 끝난 모양을 갖춘 뒤에만 지원팀으로 다시 보냅니다.\n"
        dest.write_text(t + block, encoding="utf-8")
    except Exception:
        pass

def reject_too_quick(qb, dest: Path, meta: dict, summary: str, elapsed_sec: float) -> str:
    """선점 1분 안에 '완료' — 진짜 일은 1분에 안 끝난다. 완료로 치지 않고 대기로 되돌린다.
    같은 티켓이 계속 1분 안에 끝나면(2회) 강한 담당자 필요 표시를 붙여 워커가 다시 집지 않게 한다."""
    tid = meta.get("id") or dest.stem.split("_")[0]
    try:
        m2, b2 = qb.parse(dest)
    except Exception:
        m2, b2 = dict(meta), ""
    try:
        n = int(m2.get("quick_rejects") or 0) + 1
    except Exception:
        n = 1
    upd = {"status": "대기", "quick_rejects": str(n), "claimed_by": "",
           "quick_reject_by": WHO, "quick_reject_at": iso()}
    if n >= 2:
        upd["needs_strong"] = "1"
    try:
        qb.append_log(dest, f"{WHO}: {elapsed_sec:.0f}초 만에 완료 시도 → 자동 거절(가짜 완료 의심 {n}회), 대기 복귀")
        m3, b3 = qb.parse(dest)
        qb.write_fm(dest, m3, b3, upd)
    except Exception as exc:
        log(f"[too_quick] 기록 실패({tid}): {exc}", "warn")
    _reshape_after_reject(dest, "빨리 끝냈으나 증거 부족")
    try:
        _lane = "보조" if getattr(qb, "is_prework_meta", lambda m: False)(m3) else "대기"
        (qb.ROOT / _lane).mkdir(parents=True, exist_ok=True)
        shutil.move(str(dest), str(qb.ROOT / _lane / dest.name))
    except Exception as exc:
        log(f"[too_quick] 대기 복귀 실패({tid}): {exc}", "error")
        return "error"
    log(f"[too_quick] {tid} {elapsed_sec:.0f}초 완료 시도 → 거절·대기 복귀 ({n}회)", "warn")
    post_event({"source": WHO, "to": "pickle",
                "task": f"[{tid}] 1분 안 완료 자동 거절: {dest.stem}",
                "status": "queued",
                "summary": f"가져간 지 {elapsed_sec:.0f}초 만에 완료를 시도해 거절하고 대기로 되돌렸습니다(가짜 완료 의심 {n}회). {summary[:300]}"})
    try:
        qb.record_fake_completion_lesson(qb.ROOT / "대기" / dest.name, f"가짜 완료 의심({elapsed_sec:.0f}초): {summary[:300]}")
    except Exception:
        pass
    return "too_quick"


def _evidence_place_count(summary, files):
    """실제로 확인한 자리와 건수가 있는가. 파일 실물과 건수 표기가 함께 있어야 한다."""
    real = [f for f in (files or []) if Path(f).is_file() and Path(f).stat().st_size > 0]
    text = summary or ""
    has_place = bool(real) or bool(re.search(r"/(?:home|mnt|tmp)/[^\s'`,)]+", text))
    has_count = bool(re.search(r"\d+\s*(?:건|곳|개|줄|카드|섹션)|카드\s*\d+", text))
    return bool(real and has_place and has_count)

def finish(qb, dest: Path, meta: dict, summary: str, files: list[str], quality_ok: bool, quality_msg: str,
           elapsed_sec: float | None = None) -> str:
    tid = meta.get("id") or dest.stem.split("_")[0]
    if elapsed_sec is not None and elapsed_sec < MIN_WORK_SEC and not _evidence_place_count(summary, files):
        return reject_too_quick(qb, dest, meta, summary, elapsed_sec)
    for f in files:
        if not (f.startswith("/mnt/nas_10tb/hermes/") or f.startswith(str(Path.home()))):
            quality_ok, quality_msg = False, f"허용 경로 밖 산출물: {f}"
    if quality_ok and not _evidence_place_count(summary, files):
        quality_ok, quality_msg = False, "실제 확인한 자리와 건수가 없음: " + quality_msg
    if not quality_ok:
        _reshape_after_reject(dest, quality_msg)
        record_failure(qb, dest, meta, quality_msg)
        rc, out = run_qb(["block", "--id", tid, "--who", WHO,
                          "--summary", f"[자율 워커] 품질 게이트 실패: {quality_msg} / {summary}"[:900]])
        log(f"[block] {tid} 품질 게이트 실패 → 대기 차단(ready=false): {quality_msg}", "warn")
        return "blocked"
    # 완료 다섯 줄을 티켓에 채운다. 하나라도 빠지면 완료로 닫히지 않는다.
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path.home() / ".hermes" / "scripts"))
        import completion_five as _five
        _m, _b = qb.parse(dest)
        _evidence = ", ".join(files) if files else "보고서 자리 없음"
        _body = _five.ensure_five_block(
            _m, _b,
            result=summary[:300] or "산출물을 만들었습니다",
            check=f"품질 검사를 통과했습니다. {quality_msg}"[:300],
            reuse="다음 일은 증거 자리의 산출물부터 읽고 이어서 하세요",
            failure="없었음, 품질 검사를 한 번에 통과했습니다",
            evidence=_evidence)
        if _body != _b:
            qb.write_fm(dest, _m, _body)
    except Exception as _exc:
        log(f"[다섯 가지] 기록 실패 {tid}: {_exc}", "warn")
    rc, out = run_qb(["done", "--id", tid, "--who", WHO,
                      "--summary", summary[:900], "--files", ",".join(files),
                      "--verify-timeout", "240"])
    tail = "\n".join(out.splitlines()[-12:])
    if rc == 0 and "검증 실패" not in out:
        log(f"[done] {tid} 완료/ 이동: {summary[:160]}")
        return "done"
    if rc == 5:
        log(f"[다섯 가지 빠짐] {tid} 완료 막힘 → 대기 차단으로 내림\n{tail}", "warn")
    log(f"[done-fail] {tid} rc={rc} → 대기 차단으로 내림\n{tail}", "warn")
    run_qb(["block", "--id", tid, "--who", WHO,
            "--summary", f"[자율 워커] verify_cmd 실패(rc={rc}) — {tail[-500:]}"[:900]], timeout=120)
    return "verify_failed"


# ---------------------------------------------------------------- 공통: 검증 후 게시
def hangul_ratio(s: str) -> float:
    if not s:
        return 0.0
    h = sum(1 for ch in s if "\uac00" <= ch <= "\ud7a3")
    return h / max(1, len(s))


def publish(outpath: Path, doc: str, ok: bool) -> Path:
    """품질 게이트를 통과한 문서만 산출물 경로에 쓴다. 미달이면 .failed_ 로 검사용 보관."""
    outpath.parent.mkdir(parents=True, exist_ok=True)
    if ok:
        from backlog_worker_modules.exec_lanes import backup  # 순환 import 방지: 호출 때만 가져오기
        backup(outpath)
        outpath.write_text(doc, encoding="utf-8")
        return outpath
    fp = outpath.with_name(outpath.name + f".failed_{now():%Y%m%d_%H%M%S}")
    try:
        fp.write_text(doc, encoding="utf-8")
    except Exception as exc:
        log(f"[publish] 실패본 저장 오류: {exc}", "warn")
    log(f"[publish] 품질 미달 → 산출물 경로에 쓰지 않음(검사본 {fp.name})", "warn")
    return fp


def strip_prose(ans: str) -> str:
    """모델이 앞에 흘린 사고 과정·영어 문장을 잘라내고 첫 제목부터 사용."""
    t = strip_code_fence(ans)
    m = re.search(r"(?m)^#{1,3}\s", t)
    if m and m.start() > 0:
        t = t[m.start():]
    keep = []
    for line in t.splitlines():
        if re.match(r"^(We need|We must|We can|We should|Let'?s|Let me|Okay|Sure|I need|I'll|Thus,|Therefore|First,|The user|It seems|"
                    r"Better|But |However|Note that|So |Then |Now )", line.strip(), re.I):
            continue
        keep.append(line)
    return "\n".join(keep).strip()


# ---------------------------------------------------------------- 라인 1: OCR 발췌

# ---------------------------------------------------------------- 라인 3: 일반 문서
ENG_LINE_RE = re.compile(r"^(We\b|We'|Better\b|But\b|However\b|Note that\b|So\b|Then\b|Now\b|"
                      r"We can|We should|We need|We must|Let me|Let'?s|Okay\b|Sure\b|I \b|"
                      r"The user|However|Therefore|Thus\b|First,\b|Answer:|Explanation:|Revised)")


def hangul_ratio_clean(s: str) -> float:
    """경로·인라인 코드·URL 을 뺀 뒤의 한글 비율 — 파일 경로가 많다고 한국어 문서가 아니게 되지 않게."""
    t = re.sub(r"https?://\S+", " ", s)
    t = re.sub(r"`[^`]*`", " ", t)
    t = re.sub(r"(?:~|/(?:home|mnt|tmp))[\w./\-가-힣]*", " ", t)
    t = re.sub(r"[\w\-]+\.(?:md|txt|json|csv|pdf)", " ", t, flags=re.I)
    return hangul_ratio(t)


def doc_answer_ok(ans: str) -> tuple[bool, str]:
    """LLM 이 쓴 '문서'로 쓸 수 있는지 — 영어 사고 과정·제목 중복·분량·섹션을 본다."""
    if not ans:
        return False, "빈 응답"
    body = ans.strip()
    if not body.startswith("#"):
        return False, "제목(#)으로 시작하지 않음"
    h1 = len(re.findall(r"(?m)^#\s", body))
    h2 = len(re.findall(r"(?m)^##\s", body))
    eng = [l for l in body.splitlines()
           if l.strip() and ENG_LINE_RE.match(l.strip())]
    noisy = [l for l in body.splitlines()
             if len(l.strip()) > 25 and not re.search(r"[가-힣]", l) and len(re.findall(r"[A-Za-z]", l)) > 12]
    if eng or noisy:
        return False, f"영어 사고 과정 문장 {len(eng) + len(noisy)}줄"
    if h1 != 1:
        return False, f"제목이 {h1}개(1개여야 함)"
    if len(body.encode()) < 800:
        return False, f"{len(body.encode())}B < 800B"
    if h2 < 2:
        return False, f"섹션 {h2}개 < 2"
    if hangul_ratio_clean(body) < 0.30:
        return False, f"한글 비율 {hangul_ratio_clean(body):.2f}"
    return True, f"{len(body.encode())}B · 섹션 {h2}"


def filler_doc(ans: str, no_sources: bool = False) -> str:
    """근거 없는 '자료 없음' 나열 문서인지 본다. 걸리면 사유 문자열, 아니면 빈 문자열.

    no_sources(주입한 참고문서·폴더목록이 0건)이면 기준을 낮춘다 — 근거가 하나도 없는
    문서에서 '자료 없음'이 두 번만 나와도 그건 일을 한 게 아니라 못 했다고 쓴 것이다.
    """
    body = (ans or "").strip()
    if not body:
        return ""
    # '자료 없음' 한 표현만 세면 '자료 없음으로 기록', '확인할 수 없다' 같은 바꿔쓰기가 빠져나간다.
    absence = re.findall(
        r"자료\s*없|자료가\s*없|확인할\s*수\s*없|제공되지\s*않|명시되어\s*있지\s*않|"
        r"부재|확인되지\s*않|없는\s*상태", body)
    hits = len(absence)
    need = 2 if no_sources else 4
    if hits < need:
        return ""
    density = sum(len(x) for x in absence) / max(1, len(body))
    # 근거가 0건인데 '자료 없음'을 3회(1.4%) 쓴 문서가 통과했다(261212-269 실측).
    # 주입 근거가 없을 때는 밀도 문턱도 낮춘다 — 짧은 문서에서 두세 번이면 이미 일을 안 한 것이다.
    limit = 0.008 if no_sources else 0.015
    if density >= limit:
        return f"근거없음 표현 {hits}회({density:.1%})"
    return ""


