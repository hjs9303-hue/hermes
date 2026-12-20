import os
import sys
import logging
from datetime import datetime
from telethon import TelegramClient, events
from telethon.tl.types import MessageMediaPhoto, MessageMediaDocument, DocumentAttributeFilename
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("watcher_ims")

# Hardcoded Telegram credentials
API_ID = 33209716
API_HASH = "bb3dfe379237ee539a528d3ad17b43fb"

# Safe session file path (User Session)
SESSION_PATH = "/home/fred9303/bot/user_session.session"
os.makedirs(os.path.dirname(SESSION_PATH), exist_ok=True)

# Safe Media Directory
MEDIA_DIR = "/home/fred9303/bot/media"
os.makedirs(MEDIA_DIR, exist_ok=True)

# List of target channel usernames or numeric chat IDs to monitor (19 Channels Total)
TARGET_CHANNELS = [
    "insidertracking",
    "The_MariTimes",
    "assets_x2",
    "Clare_PerpDEX",
    "chavoonnam",
    "cointradersiwoo",
    "quantum_ALGO",
    "yaza_stock",
    "kimcharger",
    "fourgachi",
    "stocktrip",
    "Ten_level",
    "hermitcrab41_1",
    "daegurr",
    "tazastock",
    "FastStockNews",
    "newszzang",
    "jsinside",
    "jsheo",
]

# DB connection using im_db postgres configuration
db_url = "postgresql://im_user:im_pass@localhost:5433/im_db"
engine = create_engine(db_url, poolclass=QueuePool, pool_size=10, max_overflow=5, pool_timeout=3, pool_recycle=1800)
Session = sessionmaker(bind=engine)

# Apply migrations at startup
def run_migrations():
    sess = Session()
    try:
        sess.execute(text("ALTER TABLE raw_messages ADD COLUMN IF NOT EXISTS media_path VARCHAR(512);"))
        sess.commit()
        logger.info("Database migration check passed: raw_messages.media_path column verified.")
    except Exception as e:
        sess.rollback()
        logger.error(f"Migration failed: {e}")
    finally:
        sess.close()

async def handler(event):
    message_text = event.message.message if getattr(event.message, "message", None) else ""
    chat = await event.get_chat()
    channel_username = getattr(chat, "username", "Unknown")
    chat_id = event.chat_id

    if channel_username in TARGET_CHANNELS or str(chat_id) in TARGET_CHANNELS:
        logger.info(f"[{channel_username} ({chat_id})] Target message captured.")
        media_path = None
        if getattr(event.message, "media", None):
            is_valid_media = False
            ext = ""
            if isinstance(event.message.media, MessageMediaPhoto):
                is_valid_media = True
                ext = "jpg"
            elif isinstance(event.message.media, MessageMediaDocument):
                doc = event.message.media.document
                mime = getattr(doc, "mime_type", "")
                if "video" not in mime and "audio" not in mime and "gif" not in mime:
                    for attr in getattr(doc, "attributes", []):
                        if isinstance(attr, DocumentAttributeFilename):
                            _, file_ext = os.path.splitext(attr.file_name)
                            ext = file_ext.lstrip(".")
                    if not ext:
                        ext = "bin"
                    if ext.lower() in ["pdf", "jpg", "jpeg", "png", "xlsx", "xls", "csv"]:
                        is_valid_media = True
            if is_valid_media:
                filename = f"msg_{chat_id}_{event.id}.{ext}"
                full_path = os.path.join(MEDIA_DIR, filename)
                try:
                    logger.info(f"Downloading media for message {event.id}...")
                    await event.message.download_media(file=full_path)
                    media_path = full_path
                    logger.info(f"Saved media to {media_path}")
                except Exception as dl_err:
                    logger.error(f"Failed to download media: {dl_err}")
        sess = Session()
        try:
            sess.execute(text(
                "INSERT INTO raw_messages (channel, content, status, created_at, media_path) "
                "VALUES (:channel, :content, 'pending', :created_at, :media_path)"
            ), {
                "channel": channel_username if channel_username else str(chat_id),
                "content": message_text,
                "created_at": datetime.utcnow(),
                "media_path": media_path,
            })
            res = sess.execute(text("SELECT id FROM raw_messages WHERE channel=:channel ORDER BY id DESC LIMIT 1"), {"channel": channel_username if channel_username else str(chat_id)})
            msg_id = res.scalar()
            sess.execute(text(
                "INSERT INTO processing_queue (raw_id, status, attempts) VALUES (:raw_id, 'pending', 0)"
            ), {"raw_id": msg_id})
            sess.commit()
            logger.info(f"[{channel_username}] Message persisted to raw_messages & queue.")
        except Exception as e:
            sess.rollback()
            logger.error(f"Error saving message to IMS: {e}")
        finally:
            sess.close()

async def main():
    run_migrations()
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.start()
    me = await client.get_me()
    logger.info(f"Successfully logged in as Telegram User: {me.first_name} (@{me.username})")
    client.add_event_handler(handler, events.NewMessage())
    logger.info(f"Watcher started - Monitoring all user chats. Filtering for: {TARGET_CHANNELS}")
    await client.run_until_disconnected()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
