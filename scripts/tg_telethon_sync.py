#!/usr/bin/env python3
"""0-token shared Telegram Telethon watcher & backfill for N100."""
import argparse, asyncio, json, os, sys, time
from datetime import datetime, timedelta, timezone

SESSION_PATH = os.path.expanduser("~/.hermes/secrets/tg_jiwoo")
OUT_CHANNELS = os.path.expanduser("~/.hermes/data/tg_joined_channels.json")
OUT_RECENT = os.path.expanduser("~/.hermes/data/tg_recent_93ch.json")
NAS_RECENT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/tg_recent_93ch.json"

def check_load():
    try:
        import load_gate as _lg_tg
        l1 = float(_lg_tg.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
        if l1 >= 8.0:
            print(f"LOAD_GUARD_SKIP: load5={l1:.2f} >= 8.0")
            sys.exit(0)
    except Exception:
        pass

def load_env():
    env_p = os.path.expanduser("~/.hermes/.env")
    if os.path.exists(env_p):
        for line in open(env_p, encoding="utf-8", errors="ignore"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH") and k not in os.environ:
                os.environ[k] = v

async def run(args):
    from telethon import TelegramClient, events
    from telethon.errors import FloodWaitError

    api_id = os.environ.get("TELEGRAM_API_ID", "").strip()
    api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip()
    if not api_id or not api_hash:
        print("ENV_MISSING: Set TELEGRAM_API_ID and TELEGRAM_API_HASH in ~/.hermes/.env")
        sys.exit(2)
    if not os.path.exists(SESSION_PATH + ".session"):
        print("SESSION_MISSING:", SESSION_PATH + ".session")
        sys.exit(2)

    client = TelegramClient(SESSION_PATH, int(api_id), api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        print("SESSION_UNAUTHORIZED")
        await client.disconnect()
        sys.exit(2)

    dialogs = await client.get_dialogs(limit=None)
    chans = []
    for d in dialogs:
        if d.is_channel or d.is_group:
            ent = d.entity
            chans.append({
                "id": d.id,
                "title": d.name,
                "username": getattr(ent, "username", None),
                "is_channel": bool(d.is_channel),
                "is_group": bool(d.is_group),
                "unread": d.unread_count,
                "_entity": ent,
            })

    clean_chans = [{k: v for k, v in c.items() if k != "_entity"} for c in chans]
    open(OUT_CHANNELS, "w", encoding="utf-8").write(json.dumps(clean_chans, ensure_ascii=False, indent=2))
    print(f"CHANNELS_SYNCED: {len(clean_chans)}")

    if getattr(args, "listen", False):
        rt_local = os.path.expanduser("~/.hermes/data/tg_realtime.jsonl")
        rt_nas = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/tg_realtime.jsonl"
        os.makedirs(os.path.dirname(rt_local), exist_ok=True)
        await client.start()
        @client.on(events.NewMessage())
        async def _on_new(ev):
            try:
                chat = await ev.get_chat()
                title = getattr(chat, "title", None) or getattr(chat, "username", None) or str(ev.chat_id)
                txt = (ev.raw_text or "").strip()
                if not txt:
                    return
                row = {
                    "ts": datetime.now(timezone(timedelta(hours=9))).isoformat(),
                    "chat_id": ev.chat_id,
                    "title": title,
                    "msg_id": ev.id,
                    "text": txt[:2000],
                }
                line = json.dumps(row, ensure_ascii=False) + "\n"
                with open(rt_local, "a", encoding="utf-8") as f:
                    f.write(line)
                try:
                    with open(rt_nas, "a", encoding="utf-8") as f:
                        f.write(line)
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
                try:
                    import redis as _rds
                    _rds.Redis(db=0, decode_responses=True, socket_connect_timeout=1).publish("tg:events", line.strip())
                except Exception:
                    pass
                try:
                    if "/home/fred9303/.hermes/scripts" not in sys.path:
                        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
                    from kv_state import record_collector_heartbeat
                    record_collector_heartbeat("telegram", 1)
                except Exception:
                    pass
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
        print("TG_LISTEN_STARTED", flush=True)
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from kv_state import record_collector_heartbeat
            _fresh = os.path.exists(rt_local) and (time.time() - os.path.getmtime(rt_local)) < 26 * 3600
            record_collector_heartbeat("telegram", 1 if _fresh else 0,
                                       error=None if _fresh else "tg_realtime_stale")
        except Exception:
            pass
        await client.run_until_disconnected()
        return

    if args.list:
        await client.disconnect()
        return

    cutoff = None
    if args.backfill:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)

    results = []
    total = 0
    for c in chans:
        ent = c["_entity"]
        msgs = []
        lim = args.limit if args.watch else 200
        try:
            async for m in client.iter_messages(ent, limit=lim):
                if cutoff and m.date and m.date < cutoff:
                    break
                txt = (m.message or "").strip()
                if txt:
                    msgs.append({
                        "id": m.id,
                        "date": m.date.isoformat() if m.date else "",
                        "text": txt[:1500],
                    })
        except FloodWaitError as fw:
            await asyncio.sleep(min(fw.seconds + 1, 30))
        except Exception:
            pass
        if msgs:
            results.append({
                "id": c["id"],
                "title": c["title"],
                "username": c["username"],
                "messages": msgs,
            })
            total += len(msgs)
        await asyncio.sleep(0.35)

    payload = json.dumps(results, ensure_ascii=False)
    open(OUT_RECENT, "w", encoding="utf-8").write(payload)
    if os.path.isdir(os.path.dirname(NAS_RECENT)):
        open(NAS_RECENT, "w", encoding="utf-8").write(payload)
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from kv_state import record_collector_heartbeat
        record_collector_heartbeat(
            "telegram", total, error=None if total > 0 else "telegram_0_msgs"
        )
    except Exception:
        pass
    print(f"SYNC_OK: channels={len(results)} msgs={total}")
    await client.disconnect()

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    p = argparse.ArgumentParser()
    p.add_argument("--listen", action="store_true")
    p.add_argument("--list", action="store_true")
    p.add_argument("--watch", action="store_true")
    p.add_argument("--backfill", action="store_true")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--limit", type=int, default=20)
    args = p.parse_args()
    if not (args.list or args.watch or args.backfill or args.listen):
        args.watch = True
    check_load()
    load_env()
    asyncio.run(run(args))
