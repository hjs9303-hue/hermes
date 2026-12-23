"""팀 명부 정본을 읽는 한곳.

서버와 화면이 이름표를 따로 적으면 키링2와 키링4처럼 서로 어긋난다.
명부 파일이 있으면 그 값을 쓰고, 못 읽을 때만 정본과 같은 예비값을 쓴다.
"""
import json
from pathlib import Path

REGISTRY_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/team_registry.json")
_FALLBACK_NAMES = {
    "pickle": "피클1", "pickle_4": "피클2", "muse": "뮤즈1", "muse_2": "뮤즈2",
    "keyring": "키링1", "keyring_2": "키링2", "keyring_3": "키링3",
    "keyring_4": "키링4", "keyring_5": "키링5", "pickle_3": "피클3",
    "pickle_2": "피클4", "hermes": "헤르메스", "hermes_2": "헤르메스2",
    "queing": "큐잉1", "queing_2": "큐잉2", "gemini_agent": "제미나이 에이전트",
}
_FALLBACK_TEAMS = {
    "총괄팀": ["pickle", "pickle_4", "muse", "muse_2", "gemini_agent"],
    "실행팀": ["keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "pickle_3", "pickle_2"],
    "지원팀": ["hermes", "hermes_2", "queing", "queing_2"],
}

def load_registry(path=REGISTRY_PATH):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        names = {str(k): str(v).replace(" ", "") for k, v in data.get("names_kr", {}).items()}
        teams = {str(k): [str(x) for x in v] for k, v in data.get("teams", {}).items() if isinstance(v, list)}
        if len(names) < 15 or not teams:
            raise ValueError("명부가 비어 있음")
        # 첫 번째 사람도 숫자를 붙인다는 사용자 규칙을 정본 표시보다 우선한다.
        names.update({"hermes_2": "헤르메스2", "queing": "큐잉1"})
        return names, teams
    except Exception:
        return dict(_FALLBACK_NAMES), {k: list(v) for k, v in _FALLBACK_TEAMS.items()}

AGENT_KR, TEAMS = load_registry()
ALL_PEOPLE = tuple(dict.fromkeys(p for members in TEAMS.values() for p in members))
DORMANT = frozenset(TEAMS.get("휴면", []))
PEOPLE = tuple(p for p in ALL_PEOPLE if p not in DORMANT)
PERSON_ALIAS = {name: who for who, name in AGENT_KR.items()}
PERSON_ALIAS.update({"cue": "queing", "muse2": "muse_2", "keyring1": "keyring",
                     "pickle1": "pickle", "hermes2": "hermes_2", "키링": "keyring",
                     "피클": "pickle", "뮤즈": "muse", "큐잉": "queing", "헤르메스 2": "hermes_2"})

def person(value):
    text = str(value or "").strip()
    if not text:
        return ""
    # 2026-12-16 (261216-135): "제미나이 에이전트"가 "제미나이"(gemini)로 잘못 풀려
    # 새 식구(gemini_agent) 기록이 기존 제미나이와 섞였다. 공백을 뺀 전체 표기를 먼저 본다.
    whole = text.replace(" ", "")
    for key in (whole, whole.lower()):
        hit = PERSON_ALIAS.get(key)
        if hit:
            return hit
    name = text.split()[0].strip("()") if text else ""
    return PERSON_ALIAS.get(name, PERSON_ALIAS.get(name.lower(), name.lower()))
