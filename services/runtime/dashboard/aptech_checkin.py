"""앱테크 출첵 실행 요청 (티켓 261217-118).

지우님 지시(2026-12-17 12:36): "이건 사이트연결만 해주는거잖아 실제로 키링이나 피클보고
실행하도록 만들어야지 자동화" — '버튼 하나로 모두 출첵하기'는 사이트를 여는 데서 끝나면 안 되고,
실행팀(키링·피클)이 실제로 출첵을 하도록 작업판에 티켓이 생겨야 한다.

- 접수: 작업판(queue_board)에 owner=any 티켓 1건. 같은 날 두 번 누르면 같은 티켓을 돌려준다.
- 상태: 그 티켓이 대기/진행중/완료 중 어디 있는지 읽어 접수됨/실행중/완료 로 알려준다.
무토큰 원칙: 접수·상태 표시는 이 스크립트가, 실제 출첵은 에이전트가 한다.
로그인 정보는 받지도 남기지도 않는다.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
BOARD = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
REQ_DIR = Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech/checkin")
LOCAL_FALLBACK = Path("/home/fred9303/.hermes/runtime/state/aptech/checkin")
QB = Path("/home/fred9303/.hermes/scripts/queue_board.py")
DEFAULT_WHO = "jiwoo"
LOCK = threading.Lock()
MAX_ITEMS = 60


def _now() -> datetime:
    return datetime.now(KST)


def _today() -> str:
    return _now().strftime("%Y-%m-%d")


def _safe_who(who) -> str:
    raw = str(who or DEFAULT_WHO).strip().lower()
    return (re.sub(r"[^a-z0-9_-]+", "", raw)[:32]) or DEFAULT_WHO


def _req_dir() -> Path:
    try:
        REQ_DIR.mkdir(parents=True, exist_ok=True)
        probe = REQ_DIR / ".wtest"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return REQ_DIR
    except Exception:
        LOCAL_FALLBACK.mkdir(parents=True, exist_ok=True)
        return LOCAL_FALLBACK


def _req_path(who: str, day: str) -> Path:
    return _req_dir() / ("req_%s_%s.json" % (who, day))


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_json_strict(path: Path):
    """파일이 있는데 못 읽으면 예외. 없으면 None.
    깨진 접수기록을 '기록 없음'으로 오해해 같은 날 중복 접수하지 않게 한다."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError("접수기록 파일이 깨져 있어요(%s): %s" % (path.name, str(exc)[:80]))


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _clean_items(items) -> list:
    out = []
    if not isinstance(items, list):
        return out
    for it in items[:MAX_ITEMS]:
        if not isinstance(it, dict):
            continue
        site = " ".join(str(it.get("site") or "").split())[:40]
        name = " ".join(str(it.get("name") or "").split())[:60]
        url = str(it.get("url") or "").strip()[:300]
        if not site and not name:
            continue
        out.append({"site": site, "name": name, "url": url})
    return out


def _find_ticket(ticket: str):
    """작업판에서 티켓 파일을 찾아 (상태, 경로) 를 돌려준다. 없으면 ("", None)."""
    if not ticket:
        return "", None
    for where in ("대기", "진행중", "완료", "보류", "제안함"):
        base = BOARD / where
        if not base.is_dir():
            continue
        try:
            for p in base.rglob("*%s*" % ticket):
                if p.is_file() and p.suffix == ".md":
                    return where, p
        except Exception:
            continue
    return "", None


def status(who=None, ticket="", day="") -> dict:
    who = _safe_who(who)
    day = day or _today()
    try:
        doc = _read_json_strict(_req_path(who, day))
    except RuntimeError as exc:
        # 261220-1758D: 깨진 접수기록을 접수 없음으로 숨기지 않는다
        return {"ok": True, "who": who, "date": day, "exists": True, "ticket": ticket or "",
                "state": "확인안됨", "state_label": "확인 안 됨(접수기록 깨짐)", "error": str(exc)[:120]}
    if doc is not None and not isinstance(doc, dict):
        return {"ok": True, "who": who, "date": day, "exists": True, "ticket": ticket or "",
                "state": "확인안됨", "state_label": "확인 안 됨(접수기록 모양 깨짐)"}
    doc = doc or {}
    ticket = ticket or (doc.get("ticket") if isinstance(doc.get("ticket"), str) else "")
    if not ticket:
        return {"ok": True, "who": who, "date": day, "exists": False,
                "state": "", "state_label": "", "ticket": ""}
    where, path = _find_ticket(ticket)
    if where == "완료":
        state, label = "완료", "완료"
    elif where == "진행중":
        state, label = "실행중", "실행중"
    elif where == "대기":
        state, label = "접수됨", "접수됨(대기)"
    elif where in ("보류", "제안함"):
        state, label = "보류", "보류"
    else:
        # 티켓을 어느 폴더에서도 못 찾았다. 이때 '접수됨'이라고 보여주면 거짓말이 된다.
        state, label = "확인안됨", "확인 안 됨(티켓 못 찾음)"
    return {"ok": True, "who": who, "date": day, "exists": True, "ticket": ticket,
            "state": state, "state_label": label,
            "total": doc.get("total") if isinstance(doc.get("total"), int) and not isinstance(doc.get("total"), bool) and doc.get("total") >= 0 else 0,
            "requested_at": doc.get("requested_at") if isinstance(doc.get("requested_at"), str) else ""}


def submit(who=None, items=None, day="") -> dict:
    who = _safe_who(who)
    day = day or _today()
    clean = _clean_items(items)
    if not clean:
        raise ValueError("출첵할 항목이 없어요.")
    with LOCK:
        path = _req_path(who, day)
        prev = _read_json_strict(path) or {}
        prev_ticket = str(prev.get("ticket") or "")
        if prev_ticket and _find_ticket(prev_ticket)[0]:
            st = status(who, ticket=prev_ticket, day=day)
            st["duplicate"] = True
            st["message"] = "오늘은 이미 실행팀에 접수돼 있어요."
            return st
        lines = ["## 앱테크 출첵 실행 요청 (%s)" % day, "",
                 "앱테크 화면의 '버튼 하나로 모두 출첵하기' → '실행팀에 맡기기' 로 접수된 요청입니다.",
                 "실행팀(키링·피클)이 아래 사이트에 지우 님 브라우저 세션으로 실제 출석체크를 하고,",
                 "성공/실패를 앱테크 화면의 오늘 완료 표시에 반영해 주세요.", "",
                 "### 출첵 대상 %d곳" % len(clean)]
        for i, it in enumerate(clean, 1):
            lines.append("%d. %s · %s%s" % (i, it["site"] or "-", it["name"] or "-",
                                            ("  " + it["url"]) if it["url"] else ""))
        lines += ["", "### 지킬 것",
                  "- 로그인 정보는 채팅·기록에 남기지 않는다(기존 세션 사용, 없으면 지우 님께 한 번만 요청).",
                  "- 네이버 제외, 추천인 코드 금지.",
                  "- 이미 오늘 완료한 곳은 건너뛴다.",
                  "- 주소가 없는 항목은 건너뛰고 그 사실을 적는다.",
                  "- 실제로 눌러서 참여한 곳만 완료로 표시한다(짐작으로 표시 금지).",
                  "- 앱테크 화면 상태: 접수됨 → 실행중 → 완료 는 이 티켓의 위치로 자동 표시된다."]
        content = "\n".join(lines)
        cmd = ["python3", str(QB), "add",
               "--title", "[앱테크] 오늘 출첵 실행 %d곳 (%s)" % (len(clean), day),
               "--owner", "any", "--priority", "high", "--size", "중간",
               "--source", "앱테크 화면", "--content", content, "--approved"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        except Exception as exc:
            raise RuntimeError("작업판에 접수하지 못했어요: %s" % str(exc)[:120])
        out = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 0:
            # 접수 명령이 실패했으면 티켓 번호가 출력에 섞여 있어도 접수된 것으로 치지 않는다.
            raise RuntimeError("작업판 접수가 실패했어요(rc=%s): %s" % (r.returncode, out[-160:]))
        mo = re.search(r"\[(\d{6}-\d+)\]", out)
        if not mo:
            raise RuntimeError("티켓 번호를 받지 못했어요: " + out[-160:])
        ticket = mo.group(1)
        doc = {"who": who, "date": day, "ticket": ticket, "total": len(clean),
               "items": clean, "requested_at": _now().isoformat(timespec="seconds")}
        _write_json(path, doc)
    return {"ok": True, "who": who, "date": day, "exists": True, "ticket": ticket,
            "state": "접수됨", "state_label": "접수됨(대기)", "total": len(clean),
            "requested_at": doc["requested_at"], "duplicate": False,
            "message": "실행팀에 접수했어요."}
