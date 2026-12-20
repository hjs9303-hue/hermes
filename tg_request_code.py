import asyncio
import os
from telethon import TelegramClient

API_ID = 33209716
API_HASH = "bb3dfe379237ee539a528d3ad17b43fb"
SESSION_PATH = "/home/fred9303/bot/user_session.session"
PHONE = "+821026706755"

async def main():
    # Force clean session
    if os.path.exists(SESSION_PATH):
        os.remove(SESSION_PATH)
        
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.connect()
    
    print(f"Requesting Telegram verification code for {PHONE}...")
    sent_code = await client.send_code_request(PHONE)
    
    # Save code hash to tmp for Step 2
    with open("/tmp/tg_hash.txt", "w") as f:
        f.write(sent_code.phone_code_hash)
        
    print("✅ Verification code successfully requested! Check your Telegram app.")
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
