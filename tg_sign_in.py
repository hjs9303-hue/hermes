import os, asyncio
from telethon import TelegramClient

API_ID = 33209716
API_HASH = "bb3dfe379237ee539a528d3ad17b43fb"
SESSION_PATH = "/home/fred9303/bot/user_session.session"
PHONE = "+821026706755"

async def main():
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.connect()
    # Load the code hash generated in step 1
    with open('/tmp/tg_hash.txt', 'r') as f:
        phone_code_hash = f.read().strip()
    code = os.getenv('TELEGRAM_CODE')
    if not code:
        raise RuntimeError('TELEGRAM_CODE env var not set')
    await client.sign_in(phone=PHONE, code=code, phone_code_hash=phone_code_hash)
    print('✅ Signed in successfully')
    await client.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
