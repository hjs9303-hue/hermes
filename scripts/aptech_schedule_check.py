#!/usr/bin/env python3
"""앱테크 자동 일정 4개 (티켓 261212-230, 261212-216 후속).

화면에 적힌 일정 4개가 시각마다 실제로 돌면서 지우님께 알림을 보낸다.
  - 매일 08:30  오늘 할 일 정리
  - 매일 11:00  경품 이벤트 찾기
  - 매일 18:30  설문 초대 확인
  - 매주 일요일 주간 적립·환급·소멸 리포트

하는 일:
  1) NAS 의 앱테크 상태를 읽어 그 시각에 맞는 알림 문구를 만든다.
  2) ntfy_core_push.push_notice 정본 경로로 지우님께 보낸다.
  3) schedule_log.json 에 실행 기록과 알림 발송 여부를 남긴다.

자동 로그인·자동 참여는 하지 않는다. 사람이 누른 기록만 읽는다.
없는 적립·설문·공모전을 지어내지 않는다. 비어 있으면 비었다고 말한다.
"""
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes/services/runtime/dashboard")
KST = timezone(timedelta(hours=9))

SLOTS = {
    "0830": "오늘 할 일 정리",
    "1100": "경품 이벤트 찾기",
    "1830": "설문 초대 확인",
    "weekly": "주간 적립·환급·소멸 리포트",
}


def _list(v):
    return v if isinstance(v, list) else []


def _text(v, default=""):
    return v.strip() if isinstance(v, str) and v.strip() else (default if not isinstance(v, (int, float)) or isinstance(v, bool) else str(v))


def _count(v):
    try:
        return max(0, int(v))
    except Exception:
        return 0


def _won(v):
    try:
        return "{:,}원".format(int(round(float(v))))
    except Exception:
        return "0원"


def _notify(title, msg):
    """지우님 알림 전송(ntfy_core_push 정본 경유). 실패해도 일정 기록은 남기고 계속한다."""
    try:
        try:
            import ntfy_core_push
        except ImportError:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import ntfy_core_push
        res = ntfy_core_push.push_notice("aptech", title, msg, gap_min=0, again_hours=0)
        return bool(res.get("ok") and (res.get("sent") or res.get("feed_only")))
    except Exception as exc:  # noqa: BLE001
        print("NOTIFY_FAIL: %s" % exc, file=sys.stderr)
        return False


def _build_message(slot, summary, not_done, empty, state):
    """슬롯별 알림 제목·본문. 확인한 값만 쓴다."""
    total = _count(summary.get("checkin_total"))
    done = min(_count(summary.get("checkin_done_today")), total)
    left = total - done
    survey_todo = _count(summary.get("survey_todo"))
    not_done = [_text(x, "이름 없음") for x in _list(not_done)]
    month_amt = _won(summary["month_amount"])
    today_amt = _won(summary["today_amount"])
    surveys = _list(state.get("surveys"))
    contests = _list(state.get("contests"))
    earnings = _list(state.get("earnings"))
    referrals = _list(state.get("referrals"))

    if slot == "0830":
        title = "앱테크 · 오늘 할 일 정리"
        lines = ["좋은 아침이에요. 오늘 앱테크 할 일이에요.", ""]
        if left > 0:
            lines.append("· 출석체크 %d개 남음 (전체 %d개 중 %d개 완료)" % (left, total, done))
            lines.append("  " + ", ".join(not_done[:8]) + (" 외" if len(not_done) > 8 else ""))
        else:
            lines.append("· 출석체크 %d개 모두 완료했어요. 오늘은 끝!" % total)
        lines.append("· 설문 대기 %d건" % survey_todo)
        if earnings:
            lines.append("· 이번 달 적립 %s (오늘 %s)" % (month_amt, today_amt))
        else:
            lines.append("· 이번 달 적립 기록은 아직 비어 있어요")
        if empty:
            lines.append("")
            lines.append("아직 비어 있는 칸: " + ", ".join(empty))
        return title, "\n".join(lines)

    if slot == "1100":
        title = "앱테크 · 경품 이벤트 찾기"
        lines = ["경품 이벤트 찾는 시간이에요.", ""]
        if contests:
            open_ones = [c for c in contests
                         if isinstance(c, dict) and c.get("status") not in ("done", "skip")]
            if open_ones:
                lines.append("· 등록된 공모전·경품 %d건 중 진행할 것 %d건" % (len(contests), len(open_ones)))
                for c in open_ones[:5]:
                    name = _text(c.get("name")) or _text(c.get("title")) or "이름 없음"
                    end = _text(c.get("end")) or _text(c.get("due"))
                    lines.append("  - %s%s" % (name, (" (~%s)" % end) if end else ""))
            else:
                lines.append("· 등록된 공모전·경품 %d건은 모두 처리했어요" % len(contests))
        else:
            lines.append("· 등록된 공모전·경품이 아직 없어요.")
            lines.append("  앱 [공모전·경품] 탭에서 하나 찾아 넣어 주세요.")
            lines.append("  (자동 참여는 만들지 않아요. 직접 응모하셔야 해요.)")
        return title, "\n".join(lines)

    if slot == "1830":
        title = "앱테크 · 설문 초대 확인"
        lines = ["설문 초대 확인할 시간이에요.", ""]
        todo = [s for s in surveys
                if isinstance(s, dict) and s.get("status") not in ("done", "skip")]
        if todo:
            lines.append("· 아직 안 한 설문 %d건" % len(todo))
            for s in todo[:5]:
                name = _text(s.get("name")) or _text(s.get("title")) or "이름 없음"
                reward = s.get("reward") or s.get("amount") or ""
                lines.append("  - %s%s" % (name, (" (%s)" % _won(reward)) if reward else ""))
        elif surveys:
            lines.append("· 등록된 설문 %d건 모두 처리했어요" % len(surveys))
        else:
            lines.append("· 등록된 설문이 아직 없어요.")
            lines.append("  앱 [설문] 탭에서 초대 온 것을 넣어 주세요.")
        if left > 0:
            lines.append("")
            lines.append("· 오늘 출석체크 아직 %d개 남았어요" % left)
        return title, "\n".join(lines)

    # weekly
    title = "앱테크 · 주간 리포트"
    lines = ["이번 주 앱테크 결산이에요.", ""]
    lines.append("· 이번 달 적립 합계 %s (확인된 기록 %d건)" % (month_amt, _count(summary.get("earnings_total"))))
    lines.append("· 오늘 적립 %s" % today_amt)
    months = [m for m in _list(summary.get("months")) if isinstance(m, dict)]
    if months:
        m = months[0]
        lines.append("· %s 적립 %s / %d건" % (_text(m.get("month"), "?"), _won(m.get("amount", 0)), _count(m.get("count"))))
    lines.append("· 출석체크 %d/%d 완료" % (done, total))
    lines.append("· 설문 대기 %d건" % survey_todo)
    if referrals:
        lines.append("· 추천인·패널 %d건" % len(referrals))
    if empty:
        lines.append("")
        lines.append("아직 비어 있는 칸: " + ", ".join(empty))
        lines.append("다음 주엔 이 칸부터 채워 봐요.")
    return title, "\n".join(lines)


def _slot_from_clock():
    """타이머가 인자 없이 부를 때 지금 시각으로 슬롯을 고른다.

    일요일 19시 이후면 주간 리포트, 그 밖에는 가장 가까운 시각 슬롯.
    """
    now = datetime.now(KST)
    if now.weekday() == 6 and now.hour >= 19:
        return "weekly"
    minutes = now.hour * 60 + now.minute
    return min((("0830", 8 * 60 + 30), ("1100", 11 * 60), ("1830", 18 * 60 + 30)),
               key=lambda x: abs(x[1] - minutes))[0]


def main():
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print("사용법: aptech_schedule_check.py [0830|1100|1830|weekly]  (무인자는 현재 시각 슬롯, 실제 알림 발송)")
        return 0
    if len(args) > 1 or (args and args[0] not in SLOTS):
        print("모르는 인자: %s (0830|1100|1830|weekly 중 하나만)" % " ".join(args), file=sys.stderr)
        return 2
    slot = args[0] if args else _slot_from_clock()

    import aptech_store as store

    doc = store.load("jiwoo")
    state = doc.get("state") or {}
    summary = store.summarize(state)
    today = summary["today"]
    checkins = _list(state.get("checkins"))
    not_done = [c.get("site") for c in checkins
                if isinstance(c, dict) and c.get("doneDate") != today]
    empty = [name for name, key in (("적립", "earnings"), ("설문", "surveys"),
                                    ("공모전·경품", "contests"), ("추천인", "referrals"))
             if not _list(state.get(key))]

    title, message = _build_message(slot, summary, not_done, empty, state)
    sent = _notify(title, message)

    record = {
        "ran_at": datetime.now(KST).isoformat(timespec="seconds"),
        "slot": slot,
        "slot_name": SLOTS[slot],
        "notified": bool(sent),
        "checkin_total": summary["checkin_total"],
        "checkin_done_today": summary["checkin_done_today"],
        "checkin_not_done": not_done,
        "month_amount": summary["month_amount"],
        "survey_todo": summary["survey_todo"],
        "empty_categories": empty,
        "message": message,
    }
    root = Path(store._root())
    log_path = root / "schedule_log.json"
    history = []
    if log_path.is_file():
        try:
            history = json.loads(log_path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                raise ValueError("목록이 아님")
        except Exception as exc:
            stamp = datetime.now(KST).strftime("%Y%m%d_%H%M%S")
            aside = log_path.with_name("schedule_log.broken-%s.json" % stamp)
            try:
                log_path.rename(aside)
            except Exception as exc2:
                print("LOG_BROKEN_KEEP_FAIL: %s / %s" % (exc, exc2), file=sys.stderr)
                return 1
            print("LOG_BROKEN_PRESERVED: %s (%s)" % (aside.name, exc), file=sys.stderr)
            record["log_recovered_from"] = aside.name
            history = []
    history.append(record)
    log_path.write_text(json.dumps(history[-120:], ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(json.dumps({k: record[k] for k in
                      ("ran_at", "slot", "slot_name", "notified")}, ensure_ascii=False))
    return 0 if sent else 1


if __name__ == "__main__":
    raise SystemExit(main())
