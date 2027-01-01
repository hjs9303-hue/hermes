#!/usr/bin/env python3
"""최근 로그 10개(최신 수정순)의 꼬리만 읽어 반복 오류 후보를 집계한다.

261224: 로그 전체를 read_text()로 읽고 알파벳순 첫 10개만 보던 것을
  (1) 최신 mtime 순 10개 + (2) 파일 끝 32KB만 seek 로 읽도록 바꿨다.
  큰 로그(수 MB)가 끼면 스캐너 CPU가 튀어 L6 성능 래칫이 오탐 경고를 냈다.
261228 L6_SCANNER_INPROC_V1: 실측 분해 — 스캔 실제 비용은 2~4ms 인데,
  매 회 새 CPython 기동(+ re·collections import)이 부하에 따라 55~100ms CPU 를
  써서 L6(scanner>80ms) 오탐이 났다. 그래서
  (1) re·collections import 제거(숫자 런 정규화 + dict),
  (2) scan()·main() 함수화 — run_all_gates L6 가 같은 프로세스에서 main() 을
      직접 불러 process_time 으로 잰다. CLI 출력·OUT 파일 형식은 100% 동일.
"""
import os
import sys

TAIL_BYTES = 32768
LOGS = '/home/fred9303/.hermes/logs'
OUT = '/home/fred9303/.hermes/state/recurring_error_candidates.txt'
KEYS = ('ERROR', 'Error', 'Exception', 'failed', 'Timeout')
TOP_N = 5
MAX_FILES = 10
TAIL_LINES = 80
KEY_MAX = 70


def _norm_key(line):
    """re.sub(r'\\d+', 'N', line.strip())[:70] 와 동치(숫자 '런'만 한 글자 N).

    re \\d 는 유니코드 10진 숫자(Nd)와 일치하므로 isdecimal() 로 같은 범위를 쓴다.
    """
    out = []
    in_num = False
    for ch in line.strip():
        if ch.isdecimal():
            if not in_num:
                out.append('N')
            in_num = True
        else:
            out.append(ch)
            in_num = False
    return ''.join(out)[:KEY_MAX]


def _recent_logs(logs_dir=LOGS, limit=MAX_FILES):
    """최신 mtime 순 .log 파일 limit 개. 동률은 경로 역순(기존 sort(reverse=True) 동치)."""
    cand = []
    try:
        for n in os.listdir(logs_dir):
            if n.endswith('.log'):
                p = os.path.join(logs_dir, n)
                try:
                    cand.append((os.stat(p).st_mtime, p))
                except OSError:
                    pass
    except Exception:
        return []
    cand.sort(reverse=True)
    return [p for _, p in cand[:limit]]


def scan(logs_dir=LOGS, tail_bytes=TAIL_BYTES, keys=KEYS):
    """최근 로그 꼬리(32KB)의 마지막 80줄에서 반복 오류 후보 [(정규화 라인, 횟수)] 상위 5개."""
    counts = {}
    for f in _recent_logs(logs_dir):
        try:
            sz = os.path.getsize(f)
            with open(f, 'rb') as fh:
                if sz > tail_bytes:
                    fh.seek(sz - tail_bytes)
                data = fh.read().decode('utf-8', errors='ignore')
        except Exception:
            continue
        for line in data.splitlines()[-TAIL_LINES:]:
            if any(k in line for k in keys):
                k = _norm_key(line)
                counts[k] = counts.get(k, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    return [(k, v) for k, v in ranked if v >= 2][:TOP_N]


def main(logs_dir=None, out_path=None):
    # 261231-786 체크2: 로그 폴더 없음/빈 폴더(seen=0)인데 SCANNER_OK rc0 거짓통과 금지.
    # 후보 존재는 보고일 뿐 실패가 아니므로 rc0 유지(L6 소비자 계약). OUT 쓰기 실패도 숨기지 않는다.
    # 롤백 RECURRING_ERROR_HONEST_V1=0 (구 상시 rc0).
    honest = os.getenv("RECURRING_ERROR_HONEST_V1", "1") != "0"
    logs = logs_dir or LOGS
    seen = len(_recent_logs(logs))
    top = scan(logs)
    write_ok = True
    try:
        with open(out_path or OUT, 'w', encoding='utf-8') as _o:
            body = '\n'.join(f"{v}x | {k}" for k, v in top)
            if not body:
                body = "NOT_SEEN_NO_LOGS" if (honest and seen == 0) else "NO_RECURRING_ERRORS"
            _o.write(body)
    except Exception:
        write_ok = False
    if honest and seen == 0:
        print(f"SCANNER_NOT_SEEN seen=0 candidates={len(top)}")
        return 2
    if honest and not write_ok:
        print(f"SCANNER_WRITE_FAIL seen={seen} candidates={len(top)}")
        return 2
    print(f"SCANNER_OK candidates={len(top)}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
