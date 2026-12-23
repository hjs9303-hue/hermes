#!/usr/bin/env python3
"""
HERMES Dashboard WebSocket Server — 독립 실행형 이벤트 버스 (261223-CORE-067)
HTTP 서버(8082)와 별도로 WebSocket(8083) 서비스 + Fail-closed 토큰 인증 & RBAC
"""

import asyncio
import json
import sys
import time
from pathlib import Path

_DASHBOARD_DIR = Path(__file__).resolve().parent
if str(_DASHBOARD_DIR) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD_DIR))

from routers import AuthRBACMiddleware, mask_token  # noqa: E402

_WS_PORT = 8083
_WS_CLIENTS = set()
_WS_CLIENTS_LOCK = asyncio.Lock()


def _parse_auth_payload(raw_line: bytes) -> tuple[str, str]:
    raw = raw_line.decode("utf-8", errors="ignore").strip()
    if not raw:
        return "", "music"
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
            return str(obj.get("token", "")), str(obj.get("channel", "music"))
        except Exception:
            return "", "music"
    return raw, "music"


async def ws_handler(reader, writer, rbac: AuthRBACMiddleware | None = None):
    middleware = rbac or AuthRBACMiddleware.from_env("WS_AUTH_ENABLED")
    role = "bypass"
    channel = "music"

    try:
        if middleware.is_enabled():
            try:
                auth_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
            except asyncio.TimeoutError:
                auth_line = b""
            token, channel = _parse_auth_payload(auth_line)
            code, info = middleware.authorize_ws(token, channel)
            if code != 1000:
                err_msg = json.dumps({"type": "error", "code": code, **info}, ensure_ascii=False) + "\n"
                writer.write(err_msg.encode("utf-8"))
                await writer.drain()
                return
            role = str(info.get("role", "shared"))

        async with _WS_CLIENTS_LOCK:
            _WS_CLIENTS.add(writer)

        initial_data = {
            "type": "init",
            "timestamp": time.time(),
            "data": {
                "server_time": time.time(),
                "version": "2.1.0",
                "role": role,
                "channel": channel,
            },
        }
        message = json.dumps(initial_data, ensure_ascii=False) + "\n"
        writer.write(message.encode("utf-8"))
        await writer.drain()

        while True:
            data = await reader.readline()
            if not data:
                break
    except Exception:
        pass
    finally:
        async with _WS_CLIENTS_LOCK:
            _WS_CLIENTS.discard(writer)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def broadcast_message(message: dict):
    """모든 연결된 클라이언트에게 메시지 브로드캐스트"""
    async with _WS_CLIENTS_LOCK:
        if not _WS_CLIENTS:
            return
        data = json.dumps(message, ensure_ascii=False) + "\n"
        dead = []
        for writer in _WS_CLIENTS:
            try:
                writer.write(data.encode("utf-8"))
                await writer.drain()
            except Exception:
                dead.append(writer)
        for writer in dead:
            _WS_CLIENTS.discard(writer)


async def main():
    rbac = AuthRBACMiddleware.from_env("WS_AUTH_ENABLED")
    server = await asyncio.start_server(lambda r, w: ws_handler(r, w, rbac), "0.0.0.0", _WS_PORT)
    print(f"WebSocket server running on ws://0.0.0.0:{_WS_PORT} (auth_enabled={rbac.is_enabled()})")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
