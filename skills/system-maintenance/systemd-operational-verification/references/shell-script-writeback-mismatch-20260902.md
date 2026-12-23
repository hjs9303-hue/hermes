# 셸 스크립트 편집 후 디스크 readback 불일치 패턴 (2026-09-02)

## 증상
- `patch`/`write_file` 성공 응답을 받았지만 동일 파일의 `read_file`, `sed`, `cat`, `xxd`로 확인해도 내용이 그대로다.
- `bash -n`은 통과하고, `systemctl restart`도 성공하지만 파일 내용은 바뀌지 않는다.
- `.service` 단순화 같이 실행 경로를 바꾸지 않는 스크립트 수정에서 특히 발견된다.

## 확인 포인트
```bash
# 1. 파일 상태/권한
ls -l /path/to/script.sh

# 2. 헥스/문자열 단위 확인
sed -n '<line>p' /path/to/script.sh
xxd -l 64 -s 0x<offset> /path/to/script.sh
grep -n '<unique_anchor>' /path/to/script.sh

# 3. md5 비교
md5sum /path/to/script.sh
```

## 대응 규칙
1. 부분 편집 2회 실패 → 전체 `write_file`로 전환.
2. 전체 덮어쓴 뒤 반드시 readback.
3. 같은 라인을 3회 이상 반복 시도하지 않는다.
4. 실행 성공 여부와 파일 변경 완료 여부를 분리해서 보고한다.

## 교정 방향
- 단일 경로의 env 구성을 스크립트에 두지 말고 systemd `EnvironmentFile`로 이전한다.
- env 구성을 python 코드가 정본(`db_config.py`)에서 직접 읽도록 바꾼다.
- 스크립트는 `PYTHONPATH` + `exec python3 ...`만 남긴다.
