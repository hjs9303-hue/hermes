"""공부방·뮤직 오디오 API — 261213-18 모듈화 이후의 얇은 껍데기.

실제 코드는 같은 폴더의 study_audio/ 패키지에 기능별로 나뉘어 있습니다.
  state.py 경로·상수·캐시 / common.py 공용 도우미 / quality.py 음질·음량
  library.py 목록·스캔·커버·태그 / search.py 검색·warmup / lyrics.py 가사
  artist.py 가수·앨범 / media.py 스트림·업로드 / youtube.py 유튜브 / http_api.py 라우터

routes/study.py·routes/music.py 는 예전처럼 `import study_audio_api` 로 그대로 씁니다.
"""
from study_audio import *  # noqa: F401,F403
from study_audio import (  # noqa: F401
    handle_get,
    handle_post,
    ensure_dirs,
    list_tracks,
    list_tracks_cached,
    playlist_items,
    quality_stats,
)
from study_audio import (  # noqa: F401
    DASHBOARD_DIR, UPLOAD_DIR, NAS_DIR, BGM_DIR, CHART_DIR, QUALITY_PRESETS,
)

# star import 는 밑줄 이름을 가져오지 않으므로, 예전에 쓰던 내부 이름도 그대로 보이게 합니다.
import study_audio as _pkg

for _k, _v in vars(_pkg).items():
    if _k.startswith("__"):
        continue
    globals().setdefault(_k, _v)
del _k, _v, _pkg

if __name__ == "__main__":
    import sys

    _args = sys.argv[1:]
    if _args and _args not in (["-h"], ["--help"]):
        print("사용법: study_audio_api.py [-h|--help] (공부방 오디오 API 라이브러리라 직접 실행으로는 서버가 뜨지 않습니다)", file=sys.stderr)
        raise SystemExit(2)
    print("study_audio_api.py는 공부방 오디오 API 라이브러리예요. 직접 실행으로는 서버가 뜨지 않고, 앱 서버가 import해서 씁니다.")
