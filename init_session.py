import asyncio
import os
from telethon import TelegramClient

API_ID = int(os.getenv('API_ID'))
API_HASH = os.getenv('API_HASH')
SESSION = "tg_session"
PHONE = os.getenv('TG_PHONE', '+821026706755')  # default from user

async def main():
    client = TelegramClient(SESSION, API_ID, API_HASH)
    await client.start(phone=PHONE)
    print("✅ Session created:", SESSION + ".session")
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
