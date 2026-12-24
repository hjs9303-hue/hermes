#!/usr/bin/env python3
# 261224 ORG-STOP-PINGPONG: 대기→보류 이동(핑퐁 루프)을 끊는다.
# 단일 정본은 hold_to_two_state.py(보류→대기(막힘))이며, 반송(대기→보류)은 폐지.
# 원본 백업: queue_reap_quarantine.py.bak_pingpong_261224
import pathlib, re
def main():
    lq = pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐')
    wait_d = lq / '대기'
    n = 0
    for f in wait_d.glob('*.md'):
        txt = f.read_text(encoding='utf-8', errors='ignore')
        m = re.search(r'^return_count:\s*"?(\d+)"?', txt, re.M)
        if m and int(m.group(1)) >= 2:
            n += 1
    print(f"QUARANTINE_DISABLED_261224_PINGPONG would_move={n} moved=0")
if __name__ == '__main__':
    main()
