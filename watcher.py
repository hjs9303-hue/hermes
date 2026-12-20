import os, json, pathlib
from telethon import TelegramClient, events

API_ID   = int(os.getenv("TELEGRAM_API_ID"))
API_HASH = os.getenv("TELEGRAM_API_HASH")
SESSION  = "watcher_session"

client = TelegramClient(SESSION, API_ID, API_HASH)

SAVE_DIR = pathlib.Path("/home/fred9303/watcher_data")
SAVE_DIR.mkdir(parents=True, exist_ok=True)
FILE = SAVE_DIR / "messages.jsonl"

@client.on(events.NewMessage)
async def handler(event):
    msg = {
        "msg_id": event.id,
        "chat_id": event.chat_id,
        "sender_id": event.sender_id,
        "date": event.date.isoformat(),
        "text": event.message.message,
    }
    with open(FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(msg, ensure_ascii=False) + "\n")
    print(f"✅ saved msg {event.id}")

async def main():
    await client.start()
    print("👀 Watcher started – press Ctrl+C to stop")
    await client.run_until_disconnected()

if __name__ == "__main__":
    client.loop.run_until_complete(main())
