import os
import sys
from datetime import datetime
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from telethon import TelegramClient, events

# ===== 설정(SSOT 분리) =====
# API/세션은 환경변수 또는 기존값 사용 (하드코딩금지원칙: 실제운영은 .env에서로드)
API_ID = 33209716
API_HASH = "bb3dfe379237ee539a528d3ad17b43fb"
BOT_TOKEN = "8454891794:***"

# DB는 hermes(백필자산위치) — db_url을 .env에서 로드, 실패시 hermes기본값
def load_db_url():
    try:
        # bot/.env 에서 DATABASE_URL 로드 (telegram_messages 아님, hermes DB)
        envp = "/home/fred9303/.env/bot/.env"
        if os.path.exists(envp):
            for line in open(envp):
                if line.startswith("DATABASE_URL="):
                    return line.strip().split("=", 1)[1]
    except:
        pass
    return "postgresql://hermes:***@localhost:5432/hermes"

db_url = load_db_url()
engine = create_engine(db_url, poolclass=NullPool)
Session = sessionmaker(bind=engine)

# 채널목록: DB(raw_messages)의 distinct channel_id가 SSOT (봇은 정수 ID 필수)
def load_channel_ids():
    sess = Session()
    try:
        # SSOT: raw_messages의 distinct channel_id (정수만)
        rows = sess.execute(text("SELECT DISTINCT channel_id FROM raw_messages WHERE channel_id IS NOT NULL")).fetchall()
        ids = [int(r[0]) for r in rows if r[0] is not None]
        if ids:
            return ids
    except Exception as e:
        print(f"[경고] raw_messages 조회실패: {e}")
    finally:
        sess.close()
    # DB실패시 최소보장(과거 하드코딩 3개 채널의 알려진 ID - 실제 운영 시 DB에서 로드되어야 함)
    return []
CHANNELS = load_channel_ids()
print(f"[초기화] 감시채널 {len(CHANNELS)}개 로드 (정수 ID): {CHANNELS[:5]}{'...' if len(CHANNELS)>5 else ''}")
print(f"[초기화] 감시채널 {len(CHANNELS)}개 로드: {CHANNELS[:5]}{'...' if len(CHANNELS)>5 else ''}")

client = TelegramClient("/home/fred9303/bot/bot_session", API_ID, API_HASH)
print("Starting Telegram listener bot...")

@client.on(events.NewMessage(chats=CHANNELS))
async def handler(event):
    message_text = event.message.message
    chat = await event.get_chat()
    channel_username = getattr(chat, "username", "Unknown")
    # channel_id 추출 (비동기안전하게 동기세션사용)
    sess = Session()
    try:
        sess.execute(text(
            "INSERT INTO raw_messages (channel, channel_id, content, created_at, message_date) "
            "VALUES (:channel, :cid, :content, :created_at, :mdate)"
        ), {
            "channel": channel_username,
            "cid": getattr(chat, "id", None),
            "content": message_text,
            "created_at": datetime.utcnow(),
            "mdate": event.message.date
        })
        sess.commit()
        print(f"[{channel_username}] Message persisted to hermes.raw_messages.")
    except Exception as e:
        sess.rollback()
        print(f"Error saving message: {e}")
    finally:
        sess.close()

async def main():
    await client.start(bot_token=BOT_TOKEN)
    print("🤖 Telegram Bot Listener is ONLINE and monitoring channels.")
    await client.run_until_disconnected()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
