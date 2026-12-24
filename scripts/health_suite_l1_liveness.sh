#!/usr/bin/env bash
# L1 liveness health check
# 2026-12-11 수정:
#  - 레거시 *-gateway.service(7개)는 공유 게이트웨이(hermes-gateway.service)로 통합되며
#    의도적으로 mask된 상태다. masked 여부를 grep -q 파이프로 판정하던 기존 코드는
#    `set -o pipefail` + grep 조기종료(SIGPIPE 141) 때문에 같은 상태에서도 OK/FAIL이
#    갈렸다(30분마다 거짓 FAIL). 출력을 먼저 변수로 받아 케이스 매칭으로 바꿔 고정한다.
#  - 실제 서비스 경로인 hermes-gateway.service 도 함께 확인한다.
set -uo pipefail
FAIL=0

unit_file_listing(){
 systemctl --user list-unit-files \"$1\" 2>/dev/null || true;
}

check_unit_if_present(){
  local unit=\"$1\" listing active enabled
  listing=\"$(unit_file_listing \"$unit\")\"
  # mask된 유닛은 \"검사 대상 아님\"이 의도된 상태(레거시 정리 결과)
  case \"$listing\" in
    *masked*) return 0 ;;
  esac
  # 존재하지 않는 유닛은 검사하지 않는다
  printf '%s\n' \"$listing\" | grep -q -- \"$unit\" || return 0
  active=$(systemctl --user is-active \"$unit\" 2>/dev/null || true)
  enabled=$(systemctl --user is-enabled \"$unit\" 2>/dev/null || true)
  if [ \"$active\" != \"active\" ] || [ \"$enabled\" != \"enabled\" ]; then
    echo \"FAIL liveness $unit active=$active enabled=$enabled\"
    FAIL=1
  fi
}

# 레거시(통합 전) 유닛 — masked면 통과
check_unit_if_present dispatch_bot-gateway.service
check_unit_if_present supervisor_bot-gateway.service
check_unit_if_present hermes-telegram-dispatcher.service
# 실제 게이트웨이(공유 멀티플렉스) — 실제로 살아 있어야 한다
check_unit_if_present hermes-gateway.service

set -x
if [ "$FAIL" -eq 0 ]; then
  echo \"OK liveness\"
fi
exit "$FAIL"