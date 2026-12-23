
import asyncio
import sys
from pathlib import Path
import os
from telethon import TelegramClient
from sqlalchemy import create_engine, text
from datetime import datetime, timezone

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2])).resolve()
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))
from libs.core.db_config import get_operational_database_url

# Configuration
API_ID = 33209716
def _tg_api_hash() -> str:  # 261218-sec01 평문 제거
    v = os.environ.get("TG_API_HASH", "").strip()
    if v:
        return v
    p = HERMES_HOME / "runtime" / "config" / "telegram_secrets.env"
    try:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip().startswith("TG_API_HASH="):
                return ln.split("=", 1)[1].strip().strip(chr(34) + chr(39))
    except OSError:
        pass
    return ""

API_HASH = _tg_api_hash()
SESSION_PATH = str(HERMES_HOME / 'runtime' / 'watcher' / 'user_session.session')
CHANNEL_ID = -1002500703027
DB_URL = get_operational_database_url()

async def main():
    engine = create_engine(DB_URL)
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    
    try:
        await client.start()
        print(f"Connected. Fetching messages from {CHANNEL_ID}...")
        
        count = 0
        async for message in client.iter_messages(CHANNEL_ID):
            if not message.text:
                continue
            
            # Insert into raw_news
            with engine.begin() as conn:
                conn.execute(
                    text("INSERT INTO raw_news (body, source_channel_id, collected_at) VALUES (:body, :cid, :now)"),
                    {"body": message.text, "cid": CHANNEL_ID, "now": datetime.now(timezone.utc)}
                )
            count += 1
            if count % 100 == 0:
                print(f"Inserted {count} messages...")
        
        print(f"Successfully backfilled {count} messages from education channel.")
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await client.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
