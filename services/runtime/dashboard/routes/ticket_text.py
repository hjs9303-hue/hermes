"""티켓 글 읽기 규칙. server.py 에서 떼어 냈다. 바깥 자료를 읽지 않는 순수 판정만 둔다."""
import re


def _bl_parse(text):
    """frontmatter + 본문. queue_board.py 와 같은 규칙."""
    meta, body = {}, text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].splitlines():
                if ":" not in line or line.lstrip().startswith("#"):
                    continue
                k, v = line.split(":", 1)
                meta[k.strip()] = v.split("#")[0].strip().strip('"')
            body = text[end + 4:]
    return meta, body


def _bl_priority(value):
    raw = str(value if value is not None else "").strip()
    try:
        return int(raw)
    except (TypeError, ValueError):
        return {"high": 2, "높음": 2, "medium": 5, "보통": 5, "low": 8, "낮음": 8}.get(raw.lower(), 9)


def _bl_priority_kr(n):
    return "높음" if n <= 3 else ("보통" if n <= 6 else "낮음")


def _bl_pretty(fallback):
    """파일명 슬러그를 사람이 읽는 제목으로 (auto_AP004_8082_공부방... -> 8082 공부방...)."""
    s = re.sub(r"^(auto|web)[_-]+", "", str(fallback or ""))
    s = re.sub(r"^[A-Z]{1,3}\d{1,3}[_-]+", "", s)
    s = re.sub(r"_[0-9a-f]{8,}$", "", s)
    s = s.replace("_", " ").strip(" -")
    return s or str(fallback or "")


def _bl_title(meta, body, fallback):
    t = str(meta.get("title") or "").strip()
    if t:
        return t[:120]
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("# "):
            t = re.sub(r"^[A-Z]{1,3}\d{1,3}\s*·\s*", "", s[2:].strip())
            if t and t != fallback and "_" not in t:
                return t[:120]
            break
    return _bl_pretty(fallback)[:120]


# --- 2026-12-12 AP096(261212-46) 1단계: 작업 생명주기 · 표시 이름 분리 -------------
# 기준서 3-1: 대기 / 배정 / 진행 / 완료보고 / 자동검증 / 최종완료 / 보류 / 실패 / 취소.
# "했다고 보고함"(완료보고)과 "자동 검증 통과"(최종완료)를 같은 칸에 두지 않는다.
_BL_LIFECYCLE = ("대기", "보조", "배정", "진행", "완료보고", "자동검증", "최종완료", "보류", "실패", "취소")
_BL_LIFECYCLE_KR = {"대기": "대기", "배정": "배정", "진행": "진행 중", "완료보고": "완료 보고",
                    "자동검증": "자동 검증", "최종완료": "최종 완료", "보류": "보류",
                    "실패": "실패", "취소": "취소", "보조": "선작업 보조"}
_BL_VERIFY_PASS = ("pass", "passed", "통과", "ok", "true", "yes", "1")


def _bl_verified(meta):
    """자동 검증 통과 증거가 티켓 메타에 있는지. 증거가 없으면 미기록(False)."""
    if str(meta.get("verified_at") or "").strip():
        return True
    return str(meta.get("verify_result") or meta.get("verified") or "").strip().lower() in _BL_VERIFY_PASS


def _bl_lifecycle(status, where, meta):
    """티켓 한 건의 생명주기 단계. 저장소는 그대로 두고 읽을 때 판정한다."""
    st = str(status or "").strip().lower()
    if st in ("취소", "canceled", "cancelled") or meta.get("canceled_at"):
        return "취소"
    if st in ("실패", "failed", "fail") or meta.get("failed_at"):
        return "실패"
    # 261217-9910: 보조 레인(선작업)은 실행 대기와 다른 칸으로 센다.
    if where == "보조" and st not in ("완료", "done", "최종완료"):
        return "보조"
    # 완료 폴더로 옮겨진 티켓은 과거 blocked_at 이 남아 있어도 완료다.
    if where == "완료" or st in ("완료", "done"):
        return "최종완료" if _bl_verified(meta) else "완료보고"
    if st in ("보류", "held", "blocked") or meta.get("blocked_at"):
        return "보류"
    if where == "진행중":
        return "자동검증" if st in ("검증중", "검증", "verifying") else "진행"
    return "대기"


def _bl_ticket_label(stem):
    """파일명에서 화면에 쓸 작업 ID 를 뽑는다. (261212-46_... -> 261212-46)"""
    import re as _re
    m = _re.match(r"^(\d{6}-\d+)", str(stem or ""))
    if m:
        return m.group(1)
    m = _re.search(r"AP\d+", str(stem or ""), _re.I)
    return m.group(0).upper() if m else ""
