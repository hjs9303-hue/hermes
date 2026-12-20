# -*- coding: utf-8 -*-
"""261221-401 검사: 개수 고정 검사(6/6)가 '전부 통과' 검사로 완화되는지."""
import subprocess
import sys

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import queue_board_verify as q

c1, ch1 = q.soften_count_pins("grep -q 6/6 out.txt")
assert ch1, "6/6 이 완화되지 않음"
assert "([0-9]+)" in c1, c1
c2, ch2 = q.soften_count_pins("grep -q 3/10 out.txt")
assert ch2 is False, "3/10 같은 진짜 다른 수는 그대로 둬야 함"
assert q.soften_count_pins(c1)[1] is False, "두 번 돌리면 또 바뀜(멱등 아님)"
assert q.get_verify_cmd({"verify_cmd": "grep -q 10/10 out.txt"}, "") == c1, "get_verify_cmd 가 완화 안 함"

open("/tmp/v401_pass.txt", "w").write("selftest 10/10 ok\n")
open("/tmp/v401_fail.txt", "w").write("selftest 9/10 fail\n")
ok = subprocess.run(q.get_verify_cmd({"verify_cmd": "grep -q 10/10 " + "/tmp/v401_pass.txt"}, ""),
                    shell=True, capture_output=True, text=True)
bad = subprocess.run(q.get_verify_cmd({"verify_cmd": "grep -q 10/10 " + "/tmp/v401_fail.txt"}, ""),
                     shell=True, capture_output=True, text=True)
assert ok.returncode == 0, "정상 10/10 이 실패로 나옴"
assert bad.returncode == 1, "진짜 깨진 9/10 이 통과로 나옴"
print("ok")
