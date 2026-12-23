"""study_audio — 공부방·뮤직 오디오 API (261213-18 모듈화).

원래 study_audio_api.py 한 파일(3,800줄)이 하던 일을 기능별 모듈로 나눴습니다.
routes/study.py·routes/music.py 는 예전처럼 `import study_audio_api` 로 그대로 씁니다
(study_audio_api.py 는 이 패키지를 가리키는 얇은 껍데기).

모듈 파일들은 **하나의 이름공간**에 차례로 실행됩니다. 그래서 원문의 전역 변수·전역 함수가
그대로 이어지고, `global X` 도 예전과 똑같이 동작합니다. 모듈을 나눈 것은 읽기·수정 편의이고,
실행 시점의 이름 해석은 원문 단일 모듈과 같습니다.
"""
import pathlib as _pathlib

_HERE = _pathlib.Path(__file__).resolve().parent
_PARTS = ("state", "common", "admin_auth", "quality", "library", "search", "lyrics", "artist", "media",
          "youtube", "http_api")

# 원문이 보던 __file__ 은 대시보드 폴더의 study_audio_api.py 였습니다.
# 그 값으로 경로(DASHBOARD_DIR 등)를 계산하므로 같은 값을 넘겨 줍니다.
_NS = {"__name__": __name__, "__file__": str(_HERE.parent / "study_audio_api.py"),
       "__builtins__": __builtins__, "__doc__": None}

for _name in _PARTS:
    _file = _HERE / (_name + ".py")
    exec(compile(_file.read_text(encoding="utf-8"), str(_file), "exec"), _NS)

globals().update({_k: _v for _k, _v in _NS.items() if not _k.startswith("__")})
for _tmp in ("_HERE", "_PARTS", "_NS", "_file", "_name", "_pathlib", "_tmp"):
    globals().pop(_tmp, None)

# 원문이 모듈을 불러올 때 하던 준비 작업(디스크 캐시 읽기)을 같은 순서로 합니다.
_nas_cache_load_search()
_nas_cache_load_lyr()
