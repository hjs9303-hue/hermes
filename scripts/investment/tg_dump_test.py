
import asyncio
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

async def main():
    # Search for any .session files in the user home or .hermes
    session_files = []
    for root, dirs, files in os.walk('/home/fred9303'):
        for file in files:
            if file.endswith('.session'):
                session_files.append(os.path.join(root, file))
    
    print(f"Found session files: {session_files}")
    
    for session_path in session_files:
        session_name = session_path.replace('.session', '')
        try:
            client = TelegramClient(session_name, 33209716, 'bb3dfe379237ee539a528d3ad17b43fb')
            await client.connect()
            if not await client.is_user_authorized():
                print(f"Session {session_name} is not authorized.")
                continue
            
            print(f"Successfully connected with session: {session_name}")
            try:
                entity = await client.get_entity(-1002500703027)
                print(f"Successfully accessed channel: {entity.title}")
                
                # Try to get last 5 messages to verify read access
                messages = await client.get_messages(entity, limit=5)
                print(f"Read {len(messages)} messages. Sample: {messages[0].text if messages else 'None'}")
                return True
            except Exception as e:
                print(f"Error accessing channel: {e}")
        except Exception as e:
            print(f"Error with session {session_name}: {e}")
    
    return False

if __name__ == "__main__":
    import os
    result = asyncio.run(main())
    print(f"FINAL_RESULT: {result}")
