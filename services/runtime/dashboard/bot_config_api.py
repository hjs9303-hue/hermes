"""
봇 설정 API 모듈 - 기존 server.py에 import하여 사용
"""
import yaml
import json
import os
from pathlib import Path
from datetime import datetime, timezone

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))


def load_gateway_profiles():
    """게이트웨이 설정에서 프로필별 설정 로드"""
    gateway_config_path = HERMES_HOME / "config" / "gateway.yaml"
    gateway_config = {}
    if gateway_config_path.exists():
        with open(gateway_config_path, "r", encoding="utf-8") as f:
            gateway_config = yaml.safe_load(f) or {}
    return gateway_config.get("profiles", {})


def load_bridge_services():
    """독립 브리지 서비스 설정 로드"""
    # 환경변수나 별도 설정 파일에서 읽을 수 있도록 확장 가능
    return {
        "hermes-antigravity-bot.service": {
            "name": "안티그래비티 1호기", "type": "bridge", "role": "실시간 대화 & 작업 수행",
            "model_env": "ANTIGRAVITY_MODEL", "home_dir": "/home/fred9303/.gemini/antigravity-cli/brain"
        },
        "hermes-antigravity2-bot.service": {
            "name": "안티그래비티 2호기", "type": "bridge", "role": "연구 & 데이터 분석",
            "model_env": "ANTIGRAVITY_MODEL", "home_dir": "/home/fred9303/.antigravity2_home/.gemini/antigravity-cli/brain"
        },
        "hermes-antigravity3-bot.service": {
            "name": "안티그래비티 3호기", "type": "bridge", "role": "코드 개발 & 유지보수",
            "model_env": "ANTIGRAVITY_MODEL", "home_dir": "/home/fred9303/.antigravity3_home/.gemini/antigravity-cli/brain"
        },
        "hermes-antigravity4-bot.service": {
            "name": "안티그래비티 4호기", "type": "bridge", "role": "지식 베이스 & 문서화",
            "model_env": "ANTIGRAVITY_MODEL", "home_dir": "/home/fred9303/.antigravity4_home/.gemini/antigravity-cli/brain"
        },
        "hermes-codex-bot.service": {
            "name": "오픈AI 코덱스봇", "type": "bridge", "role": "독립 코딩 & 자동화",
            "model_env": "ANTIGRAVITY_MODEL", "home_dir": "/home/fred9303/.codex_home/.gemini/antigravity-cli/brain"
        },
    }


def serve_bot_configs_get(handler, query: dict):
    """봇별 설정 조회 (GET /api/bots/configs)"""
    try:
        profiles = load_gateway_profiles()
        bridges = load_bridge_services()

        bot_configs = []

        # 게이트웨이 프로필 7개
        gateway_profiles = [
            {"id": "jiwoo_hermes_bot", "name": "헤르메스 메인봇", "type": "gateway", "role": "총괄 비서 & 브리핑"},
            {"id": "dispatch_bot", "name": "디스패치봇", "type": "gateway", "role": "작업 분배 & 알림"},
            {"id": "jiwoo_investing_bot", "name": "투자봇", "type": "gateway", "role": "투자 분석 & 차트 리포트"},
            {"id": "supervisor_bot", "name": "수퍼바이저봇", "type": "gateway", "role": "운영 감독 & 이상 감지"},
            {"id": "hermes_gpt3_bot", "name": "GPT3 모델봇", "type": "gateway", "role": "고속 추론 & 요약"},
            {"id": "hermes_gpt4_bot", "name": "GPT4 모델봇", "type": "gateway", "role": "심층 분석 & 연구"},
            {"id": "hermes_gpt12_bot", "name": "GPT12 모델봇", "type": "gateway", "role": "대용량 컨텍스트 처리"},
        ]

        for bp in gateway_profiles:
            pid = bp["id"]
            pconfig = profiles.get(pid, {})
            bot_configs.append({
                "id": pid,
                "name": bp["name"],
                "type": "게이트웨이 프로필",
                "role": bp["role"],
                "model": pconfig.get("model", "gateway-managed"),
                "prompt": pconfig.get("prompt", ""),
                "enabled": pconfig.get("enabled", True),
                "priority": pconfig.get("priority", 0),
                "extra": pconfig.get("extra", {})
            })

        # 독립 브리지 5개
        for svc_id, info in bridges.items():
            bot_configs.append({
                "id": svc_id,
                "name": info["name"],
                "type": "독립 브리지",
                "role": info["role"],
                "model": os.environ.get(info["model_env"], "gemini-cli"),
                "prompt": "",
                "enabled": True,
                "priority": 0,
                "home_dir": info["home_dir"],
                "service_name": svc_id
            })

        handler._send_json({
            "status": "success",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "bots": bot_configs,
            "total": len(bot_configs)
        })

    except Exception as e:
        handler._send_json({"status": "error", "message": f"봇 설정 조회 실패: {str(e)}"}, 500)


def serve_bot_configs_save(handler, query: dict):
    """봇별 설정 저장 (POST /api/bots/configs)"""
    try:
        # Body 파싱
        import sys
        length = int(handler.headers.get("Content-Length", "0"))
        body = json.loads(handler.rfile.read(length))

        bot_id = body.get("bot_id")
        updates = body.get("updates", {})

        if not bot_id:
            handler._send_json({"status": "error", "message": "bot_id 필수"}, 400)
            return

        # 게이트웨이 프로필인 경우 gateway.yaml 업데이트
        gateway_profiles = {
            "jiwoo_hermes_bot", "dispatch_bot", "jiwoo_investing_bot", "supervisor_bot",
            "hermes_gpt3_bot", "hermes_gpt4_bot", "hermes_gpt12_bot"
        }

        if bot_id in gateway_profiles:
            gateway_config_path = HERMES_HOME / "config" / "gateway.yaml"
            gateway_config = {}
            if gateway_config_path.exists():
                with open(gateway_config_path, "r", encoding="utf-8") as f:
                    gateway_config = yaml.safe_load(f) or {}

            if "profiles" not in gateway_config:
                gateway_config["profiles"] = {}

            if bot_id not in gateway_config["profiles"]:
                gateway_config["profiles"][bot_id] = {}

            # 업데이트 허용 필드만
            allowed = {"model", "prompt", "enabled", "priority", "extra"}
            for key, value in updates.items():
                if key in allowed:
                    gateway_config["profiles"][bot_id][key] = value

            with open(gateway_config_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(gateway_config, f, allow_unicode=True, sort_keys=False)

            handler._send_json({
                "status": "success",
                "message": f"{bot_id} 설정 저장됨 (게이트웨이 리로드 필요)",
                "bot_id": bot_id
            })
        else:
            # 독립 브리지는 환경변수 기반이라 런타임 변경 제한적
            handler._send_json({
                "status": "error",
                "message": "독립 브리지는 환경변수로 관리됩니다. .env 수정 후 재시작 필요."
            }, 400)

    except Exception as e:
        handler._send_json({"status": "error", "message": f"봇 설정 저장 실패: {str(e)}"}, 500)