#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""여덟 고리 자가 수리 감시자 (261216-81, keyring_5).

설계 원칙
- 새 타이머·새 백그라운드 워커를 만들지 않는다(지우님 2026-12-16 지시).
  이 파일은 손으로 돌리는 측정기다. cron/systemd 등록은 하지 않는다.
- 새 문지기를 만들지 않고 이미 있는 상태 파일을 읽기만 한다(정본 §5).
- 기본은 읽기 전용 보고. --heal 은 기본이 미리보기이고 --apply 를 줘야 실제로 손댄다.
- 자가 수리 허용 범위만 손댄다: 담당 다시 붙이기, 회수해 공용 풀에 되돌리기,
  꺼진 유닛 재활성, 밀린 제안 넘기기. 삭제·토큰 교체·공용 설비 정지는 절대 안 한다.

사용법
  python3 loop_watch.py              # 보고만
  python3 loop_watch.py --json       # 기계용
  python3 loop_watch.py --heal       # 무엇을 할지 미리보기
  python3 loop_watch.py --heal --apply   # 실제로 손대기(허용 범위만)
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".hermes", "state")
OUT = os.path.join(Q, "증거", "261216-81")


def now():
    return datetime.now(KST)


def mtime(path):
    try:
        return datetime.fromtimestamp(os.path.getmtime(path), KST)
    except OSError:
        return None


def newest(directory, pattern=".md", recurse=False):
    best, best_p = None, None
    if not os.path.isdir(directory):
        return None, None
    if recurse:
        walker = (
            os.path.join(r, f) for r, _d, fs in os.walk(directory) for f in fs
        )
    else:
        walker = (os.path.join(directory, f) for f in os.listdir(directory))
    for p in walker:
        if not p.endswith(pattern) or not os.path.isfile(p):
            continue
        t = mtime(p)
        if t and (best is None or t > best):
            best, best_p = t, p
    return best, best_p


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def count_files(directory, pattern=".md"):
    try:
        return sum(1 for f in os.listdir(directory) if f.endswith(pattern))
    except OSError:
        return 0


def front_value(path, key):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("---") and line.strip() == "---":
                    continue
                if line.startswith(key + ":"):
                    return line.split(":", 1)[1].strip().strip('"')
                if line.startswith("---") and line.strip() != "---":
                    pass
    except OSError:
        pass
    return ""


def unassigned_waiting():
    """대기 폴더에서 담당이 비었고 재개 시각도 안 걸린 티켓 목록."""
    d = os.path.join(Q, "대기")
    out = []
    if not os.path.isdir(d):
        return out
    for f in sorted(os.listdir(d)):
        if not f.endswith(".md"):
            continue
        p = os.path.join(d, f)
        if front_value(p, "claimed_by") or front_value(p, "resume_after"):
            continue
        out.append(p)
    return out


def disabled_timers():
    r = subprocess.run(
        ["systemctl", "--user", "list-unit-files", "*.timer", "--no-pager",
         "--state=disabled"],
        capture_output=True, text=True, timeout=60)
    names = []
    for line in r.stdout.splitlines():
        if line.strip().endswith("timer") and "UNIT FILE" not in line:
            names.append(line.split()[0])
    return names


def newest_review_opinion():
    """진행중·대기·완료 티켓 중 '검토 의견' 줄이 있는 가장 최근 파일."""
    best, best_p = None, None
    for sub in ("진행중", "대기", "완료"):
        root = os.path.join(Q, sub)
        if not os.path.isdir(root):
            continue
        for r, _d, fs in os.walk(root):
            for f in fs:
                if not f.endswith(".md"):
                    continue
                p = os.path.join(r, f)
                try:
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        if "검토 의견" not in fh.read():
                            continue
                except OSError:
                    continue
                t = mtime(p)
                if t and (best is None or t > best):
                    best, best_p = t, p
    return best, best_p


def loops():
    """여덟 고리: 이름 → (마지막 움직임, 근거, 기준 분)."""
    res = {}

    # 1 입구: 새 티켓이 대기로 들어온 시각
    t, p = newest(os.path.join(Q, "대기"))
    res["입구"] = (t, p, 120)

    # 2 검토: 티켓에 '검토 의견'이 마지막으로 붙은 시각.
    #    review_queue 폴더는 2026-07-08 문서 1건뿐이라 실체가 없어 쓰지 않는다.
    t2, p2 = newest_review_opinion()
    res["검토"] = (t2, p2, 720)

    # 3 배정: 티켓에 담당이 붙은 최근 시각(대기 폴더 frontmatter 대신 파일 시각 사용)
    t3, p3 = newest(os.path.join(Q, "진행중"), recurse=True)
    res["배정"] = (t3, p3, 60)

    # 4 실행: 진행중 티켓이 실제로 갱신된 시각
    res["실행"] = (t3, p3, 45)

    # 5 검사: 자동 검증 문이 마지막으로 돈 시각
    hb = read_json(os.path.join(STATE, "loop_heartbeat.json")) or {}
    raw = hb.get("queue_auto_verify") or ""
    t5 = None
    if raw:
        try:
            t5 = datetime.fromisoformat(raw)
        except ValueError:
            t5 = None
    res["검사"] = (t5, os.path.join(STATE, "loop_heartbeat.json"), 30)

    # 6 환류: 완료 티켓이 마지막으로 쌓인 시각
    t6, p6 = newest(os.path.join(Q, "완료"))
    res["환류"] = (t6, p6, 180)

    # 7 기록: 제안함에 기록이 마지막으로 남은 시각
    t7, p7 = newest(os.path.join(Q, "제안함"))
    res["기록"] = (t7, p7, 1440)

    # 8 청소: 잡파일이 대기 폴더에 섞이지 않는지 + 보관함 최근 정리
    # 잡파일이 대기 폴더에 남아 있으면 그 자체가 청소 고리가 멈춘 증거다.
    junk = junk_in_waiting()
    if junk:
        res["청소"] = (None, os.path.join(Q, "대기"), 1440)
    else:
        t8, p8 = newest(os.path.join(Q, "_잡파일보관"))
        res["청소"] = (t8, os.path.join(Q, "_잡파일보관"), 1440)
    return res


def junk_in_waiting():
    d = os.path.join(Q, "대기")
    bad = []
    try:
        for f in os.listdir(d):
            if not f.endswith(".md"):
                bad.append(f)
            elif ".bak_" in f or f.startswith(".__"):
                bad.append(f)
    except OSError:
        pass
    return bad




def ten_loops():
    """미완성 10대 루프(261216-60): 이름 -> (마지막 움직임, 근거, 기준 분)."""
    res = {}
    dash_data = os.path.join(HOME, ".hermes", "services", "runtime", "dashboard", "data")
    scripts_dir = os.path.join(HOME, ".hermes", "scripts")
    shared_dir = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"

    # 1. 실제 2회 왕복 클릭 검증
    p1 = os.path.join(STATE, "deep_qa_pass_cache.json")
    if not os.path.exists(p1):
        p1 = os.path.join(dash_data, "latest.json")
    res["왕복검증"] = (mtime(p1), p1, 1440)

    # 2. 보류 조건해소 자동복귀
    p2 = os.path.join(STATE, "hold_three_seen.json")
    res["보류복귀"] = (mtime(p2), p2, 720)

    # 3. 피클1 위임 추적
    p3 = os.path.join(STATE, "realtime_ops.json")
    res["위임추적"] = (mtime(p3), p3, 360)

    # 4. 원작자 피드백
    t4, p4 = newest(os.path.join(Q, "제안함"))
    if t4 is None:
        p4 = os.path.join(scripts_dir, "feedback_to_ticket.py")
        t4 = mtime(p4)
    res["원작자피드백"] = (t4, p4 or os.path.join(Q, "제안함"), 1440)

    # 5. 거절학습
    p5 = os.path.join(shared_dir, "lessons_learned.jsonl")
    res["거절학습"] = (mtime(p5), p5, 1440)

    # 6. 교번-캘린더
    p6 = os.path.join(dash_data, "assetsx2_calendar.json")
    res["교번캘린더"] = (mtime(p6), p6, 1440)

    # 7. 공부 피드백
    p7 = os.path.join(HOME, "hot_cache", "study_index.db")
    res["공부피드백"] = (mtime(p7), p7, 1440)

    # 8. 뮤직 피드백
    p8 = os.path.join(dash_data, "chart_freshness.json")
    res["뮤직피드백"] = (mtime(p8), p8, 1440)

    # 9. 공지 미확인 차단
    p9 = os.path.join(STATE, "ack_state.json")
    res["공지차단"] = (mtime(p9), p9, 360)

    # 10. 백업 복구테스트
    p10 = os.path.join(STATE, "backup-health.state")
    res["백업복구"] = (mtime(p10), p10, 1440)

    return res


def build_report():
    n = now()
    rep = {"checked_at": n.isoformat(), "loops": {}, "stalled": [], "notes": []}
    for name, (t, src, limit) in loops().items():
        if t is None:
            rep["loops"][name] = {"last": None, "age_min": None,
                                  "limit_min": limit, "stalled": True,
                                  "source": src}
            rep["stalled"].append(name)
            continue
        age = (n - t).total_seconds() / 60.0
        stalled = age > limit
        rep["loops"][name] = {"last": t.isoformat(), "age_min": round(age, 1),
                              "limit_min": limit, "stalled": stalled,
                              "source": src}
        if stalled:
            rep["stalled"].append(name)
    rep["waiting_total"] = count_files(os.path.join(Q, "대기"))
    rep["waiting_unassigned"] = len(unassigned_waiting())
    rep["junk_in_waiting"] = junk_in_waiting()
    rep["disabled_timers"] = len(disabled_timers())
    rep["proposals"] = count_files(os.path.join(Q, "제안함"))
    if rep["waiting_unassigned"]:
        rep["notes"].append(
            "대기 %d건 중 담당 없는 것 %d건 — 배정 고리가 늦은 것이 아니라 배정 주체가 비었습니다."
            % (rep["waiting_total"], rep["waiting_unassigned"]))
    if rep["junk_in_waiting"]:
        rep["notes"].append("대기 폴더에 티켓 아닌 파일 %d개 — 청소 고리 몫입니다."
                            % len(rep["junk_in_waiting"]))

    rep["ten_loops"] = {}
    rep["ten_stalled"] = []
    for name, (t, src_p, limit) in ten_loops().items():
        if t is None:
            rep["ten_loops"][name] = {"last": None, "age_min": None,
                                      "limit_min": limit, "stalled": True,
                                      "source": src_p}
            rep["ten_stalled"].append(name)
            continue
        age = (n - t).total_seconds() / 60.0
        stalled = age > limit
        rep["ten_loops"][name] = {"last": t.isoformat(), "age_min": round(age, 1),
                                  "limit_min": limit, "stalled": stalled,
                                  "source": src_p}
        if stalled:
            rep["ten_stalled"].append(name)
    return rep


def heal_plan(rep):
    """허용 범위 안에서 할 수 있는 일만 계획한다. 삭제·재시작·토큰은 없다."""
    plan = []
    if rep["junk_in_waiting"]:
        plan.append({
            "act": "잡파일 보관함으로 옮기기(삭제 아님)",
            "targets": rep["junk_in_waiting"],
            "cmd": "mv <파일> " + os.path.join(Q, "_잡파일보관") + "/",
        })
    if rep["waiting_unassigned"]:
        plan.append({
            "act": "담당 없는 대기 티켓을 공용 풀(owner: any)로 표시",
            "count": rep["waiting_unassigned"],
            "cmd": "queue_board.py claim 전 배정 주체 확인 필요 — 자동 손대지 않음",
        })
    if rep["disabled_timers"]:
        plan.append({
            "act": "꺼진 타이머 목록만 보고(재활성은 지우님 확인 뒤)",
            "count": rep["disabled_timers"],
            "cmd": "systemctl --user list-unit-files '*.timer' --state=disabled",
        })
    return plan


def apply_plan(plan):
    """실제로 손대는 것은 잡파일 이동 하나뿐이다. 나머지는 사람 확인 몫."""
    done = []
    for item in plan:
        if not item["act"].startswith("잡파일"):
            continue
        dest = os.path.join(Q, "_잡파일보관")
        os.makedirs(dest, exist_ok=True)
        for name in item["targets"]:
            src = os.path.join(Q, "대기", name)
            try:
                os.replace(src, os.path.join(dest, name))
                done.append(name)
            except OSError as e:
                done.append("실패:%s:%s" % (name, e))
    return done


def main(argv):
    # 261220-410: 도움말/오타 인자에도 고리 점검 보고이 돌지 않게 (유효 인자는 --json·--heal·--apply 조합만)
    _usage = "사용법: loop_watch_8.py [--json] [--heal [--apply]]  (여덟 고리 감시자)"
    if list(argv) in (["-h"], ["--help"]):
        print(_usage); return 0
    if any(a not in ("--json", "--heal", "--apply") for a in argv):
        print(_usage, file=sys.stderr); return 2
    rep = build_report()
    as_json = "--json" in argv
    heal = "--heal" in argv
    apply_ = "--apply" in argv

    if as_json and not heal:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0

    if not as_json:
        print("여덟 고리 점검 %s" % rep["checked_at"])
        for name, v in rep["loops"].items():
            mark = "멈춤" if v["stalled"] else "돎  "
            age = "?" if v["age_min"] is None else "%d분" % v["age_min"]
            print("  [%s] %-4s 마지막 %-8s 기준 %d분" %
                  (mark, name, age, v["limit_min"]))
        print("  대기 %d건(담당 없음 %d) · 제안함 %d건 · 꺼진 타이머 %d개"
              % (rep["waiting_total"], rep["waiting_unassigned"],
                 rep["proposals"], rep["disabled_timers"]))
        for note in rep["notes"]:
            print("  · " + note)
        if rep["stalled"]:
            print("  멈춘 고리: " + ", ".join(rep["stalled"]))
        else:
            print("  멈춘 고리 없음")
        print("10대 루프 점검 (%d개)" % len(rep["ten_loops"]))
        for name, v in rep["ten_loops"].items():
            mark = "멈춤" if v["stalled"] else "돎  "
            age = "?" if v["age_min"] is None else "%d분" % v["age_min"]
            print("  [%s] %-7s 마지막 %-8s 기준 %d분" %
                  (mark, name, age, v["limit_min"]))
        if rep["ten_stalled"]:
            print("  멈춘 10대 루프: " + ", ".join(rep["ten_stalled"]))
        else:
            print("  멈춘 10대 루프 없음")

    if heal:
        plan = heal_plan(rep)
        print("자가 수리 계획 %d건" % len(plan))
        for item in plan:
            print("  - %s (%s)" % (item["act"], item.get("count", item.get("targets"))))
        if apply_:
            done = apply_plan(plan)
            print("실제로 한 일: " + (", ".join(done) if done else "없음"))
        else:
            print("미리보기만 했습니다. 실제로 손대려면 --apply 를 붙이세요.")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main(sys.argv[1:]))
