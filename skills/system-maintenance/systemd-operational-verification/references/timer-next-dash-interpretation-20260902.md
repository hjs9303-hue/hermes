# 타이머 NEXT=`-` 해석 패턴 (2026-09-02)

## 증상
`systemctl --user list-timers --all` 출력에서 bridge-raw-news.timer 등의 NEXT가 `-`로 표시된다.

## 원인 구분
1. `UnitFileState=disabled` → 자동 실행이 꺼져 있는 게 원인
2. `ActiveState=active (elapsed)` → `Persistent=true` 타이머는 실행 후 elapsed로 기록되며 NEXT가 다시 계산되기 전까지 `-`일 수 있음

## 오해 금지
- NEXT=`-`를 "타이머 고장"으로 단정하지 않는다.
- enabled 상태이고 elapsed라면 정상이다.

## 확인 명령
```bash
systemctl --user show <timer> -p ActiveState,SubState,UnitFileState,NextElapseUSecMonotonic,LastTriggerUSec
systemctl --user list-timers --all | grep <timer>
systemctl --user daemon-reload && systemctl --user restart <timer>
```

## 교정 사례
bridge-raw-news.timer가 disabled 상태였고, `enable --now`로 활성화한 뒤에도 NEXT=`-`가 남아 있었다.
`daemon-reload` + `restart` 후 `SubState=running`, `NextElapseUSecMonotonic=infinity`로 정상화됨.
