# systemctl 이름 오탐 방지

telegram_dispatcher.service 라고 추정해서 조회했더니 실제 유닛은 hermes-telegram-dispatcher.service 이었다.
서비스명을 추측해서 systemctl status를 호출하면 존재하는 서비스도 빈 결과가 나온다.

해결: list-unit-files 로 먼저 매핑하고 resolve 된 유닛으로만 status 조회.

## 표준 절차

1. `systemctl --user list-unit-files --type=service` 출력에서 키워드 매칭
2. 매칭된 유닛명을 확인 후에만 `systemctl --user --no-pager --full status <unit>` 실행
3. 매칭되지 않으면 NOT_FOUND 처리, 추정 이름으로 재조회 금지

## 금지 패턴

- `systemctl --user status telegram_dispatcher.service` 같은 추정 이름 직접 호출
- `cronjob list` 등 다른 도구로 서비스 유닛 존재 여부 확인 시도

## 예시

```bash
kw="telegram-dispatcher"
unit="$(systemctl --user list-unit-files --type=service | awk -v k="$kw" 'NR>1 && tolower($0) ~ tolower(k) {print $1; exit}')"
[[ -z "${unit:-}" ]] && { echo "NOT_FOUND: $kw" >&2; exit 1; }
systemctl --user --no-pager --full status "$unit"
```

## 교정 후 검증

```python
import subprocess
out = subprocess.check_output(['systemctl','--user','list-unit-files','--type=service'], text=True)
unit = next((line.split()[0] for line in out.splitlines()[1:] if 'telegram-dispatcher' in line.lower()), None)
assert unit == 'hermes-telegram-dispatcher.service'
subprocess.check_call(['systemctl','--user','show','--property=ActiveState,SubState',unit])
```
