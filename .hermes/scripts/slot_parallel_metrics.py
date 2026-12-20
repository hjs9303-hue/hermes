#!/usr/bin/env python3
"""261216-100 관측 도구: 슬롯 병렬 배정의 네 가지 숫자를 잰다.

  python3 slot_parallel_metrics.py            # 최근 24시간
  python3 slot_parallel_metrics.py 72         # 최근 72시간

재는 것
  시간당 완료 수   완료 폴더에서 completed_at 기준
  리드타임(분)     created -> completed_at 중앙값
  재작업 비율      완료 티켓 중 return_count/stall_count 가 1 이상인 비율
  파일 충돌 건수   진행중 폴더에서 같은 실행자의 두 티켓이 같은 파일을 든 짝
"""
import datetime, pathlib, re, statistics, sys

BASE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
DOING, DONE = BASE / "진행중", BASE / "완료"
RE = re.compile(r'([A-Za-z0-9_.-]+\.(?:html|js|py|css))')
KEY = {"music.html", "study.html", "collab.html", "invest.html", "index.html",
       "server.py", "collab.js", "app-main.js", "study_audio_api.py",
       "factory_supervisor.py", "queue_board.py", "07-settings.js"}


def fm(txt, k):
    m = re.search(r'(?m)^%s:\s*"?([^"\n]*)"?\s*$' % k, txt)
    return m.group(1).strip() if m else ""


def parse(s):
    if not s:
        return None
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
    return d


def is_readonly(txt):
    head = txt[:2500]
    if re.search(r'(?mi)^prework:\s*"?(1|true|yes)', head):
        return True
    if re.search(r'(?mi)^lane:\s*"?prework', head):
        return True
    return "[선작업]" in (fm(head, "title") or "")


def main():
    hours = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    since = now - datetime.timedelta(hours=hours)

    done, lead, rework = 0, [], 0
    for f in DONE.rglob("*.md"):
        txt = f.read_text(encoding="utf-8", errors="ignore")
        c = parse(fm(txt, "completed_at")) or parse(fm(txt, "claimed_at"))
        if not c or c < since:
            continue
        done += 1
        cr = parse(fm(txt, "created"))
        if cr:
            lead.append((c - cr).total_seconds() / 60)
        for k in ("return_count", "stall_count"):
            try:
                if int(fm(txt, k) or 0) > 0:
                    rework += 1
                    break
            except ValueError:
                pass

    conflicts = 0
    for d in DOING.iterdir():
        if not d.is_dir():
            continue
        tg = []
        for f in d.rglob("*.md"):
            t = f.read_text(encoding="utf-8", errors="ignore")
            if is_readonly(t):
                continue
            s = set()
            for m in RE.finditer(f.name + "\n" + t[:2500]):
                b = m.group(1).lower()
                if b in KEY:
                    s.add(b)
            tg.append(s)
        for i in range(len(tg)):
            for j in range(i + 1, len(tg)):
                if tg[i] & tg[j]:
                    conflicts += 1

    print("창: 최근 %d시간" % hours)
    print("시간당 완료 수 : %.2f  (완료 %d건)" % (done / hours, done))
    if lead:
        print("리드타임 중앙값: %.1f분  (표본 %d)" % (statistics.median(lead), len(lead)))
    else:
        print("리드타임 중앙값: 표본 없음")
    print("재작업 비율    : %.1f%%  (%d/%d)" % (100.0 * rework / done if done else 0.0, rework, done))
    print("파일 충돌 건수 : %d" % conflicts)


if __name__ == "__main__":
    main()
