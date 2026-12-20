#!/usr/bin/env python3
"""Telethon 세션 1회 인증 (OTP 입력 필요)"""
import os
import asyncio
import sys
sys.path.insert(0, "/home/fred9303")

from telethon import TelegramClient
from dotenv import load_dotenv

load_dotenv("/home/fred9303/.env")

API_ID = int(os.getenv("TG_API_ID", "0"))
API_HASH = os.getenv("TG_API_HASH", "")
PHONE = os.getenv("TG_PHONE", "")
SESSION_PATH = "/home/fred9303/investment_memory_system/session/telegram"

async def main():
    if not API_ID or not API_HASH:
        print("환경변수 필요: TG_API_ID, TG_API_HASH, TG_PHONE")
        return
    
    print(f"로그인 시도: {PHONE}")
    print(f"세션 파일: {SESSION_PATH}.session")
    
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    
    # start()에 phone 전달하면 OTP 프롬프트 표시
    await client.start(phone=PHONE)
    
    me = await client.get_me()
    print(f"인증 성공: {me.first_name} (@{me.username})")
    print(f"세션 저장됨: {SESSION_PATH}.session")
    
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())