#!/usr/bin/env python3
"""세션 파일 유효성 확인"""
import asyncio
from telethon import TelegramClient

API_ID = 33209716
API_HASH = "bb3dfe379237ee539a528d3ad17b43fb"
SESSION_PATH = "/home/fred9303/investment_memory_system/session/telegram"

async def main():
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.connect()
    
    if await client.is_user_authorized():
        me = await client.get_me()
        print(f"✅ 세션 유효: {me.first_name} (@{me.username})")
        print(f"   Phone: {me.phone}")
    else:
        print("❌ 세션 미인증 또는 만료됨")
    
    await client.disconnect()

asyncio.run(main())