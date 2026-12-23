#!/usr/bin/env python3
"""Docker 컨테이너 → 호스트 loopback 서비스 터널 (pickle 2026-12-11)

open-webui / n8n 같은 컨테이너는 호스트의 127.0.0.1 에 붙을 수 없다.
그래서 도커 브리지 게이트웨이 IP 에만 리스너를 열고 127.0.0.1 서비스로 넘긴다.
- LAN(192.168.x)에는 열리지 않는다. 컨테이너 네트워크에서만 보인다.

 172.17.0.1:8090  -> 127.0.0.1:8090   (pickle bridge /exec /events /ask-smart)
 172.17.0.1:18081 -> 127.0.0.1:18081  (hermes llm proxy, 10키)
 172.28.0.1:8090  -> 127.0.0.1:8090   (n8n 네트워크)
 172.28.0.1:18081 -> 127.0.0.1:18081
"""
import asyncio
import ipaddress
import os
import socket
import sys
import time

BIND_IPS = ("172.17.0.1", "172.28.0.1")
PORTS = (8090, 18081)


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def _ip_exists(ip):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.3)
        s.bind((ip, 0))
        s.close()
        return True
    except OSError:
        return False


async def _pump(reader, writer):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def _handle(cr, cw, target):
    try:
        tr, tw = await asyncio.open_connection(*target)
    except Exception as e:
        log("target %s unreachable: %s" % (target, e))
        try:
            cw.close()
        except Exception:
            pass
        return
    await asyncio.gather(_pump(cr, tw), _pump(tr, cw))


def _make_handler(port):
    async def handler(reader, writer):
        await _handle(reader, writer, ("127.0.0.1", port))
    return handler


async def main():
    servers = []
    for ip in BIND_IPS:
        if not _ip_exists(ip):
            log("skip bind %s (interface missing)" % ip)
            continue
        for port in PORTS:
            try:
                srv = await asyncio.start_server(_make_handler(port), ip, port)
                servers.append(srv)
                log("forward %s:%d -> 127.0.0.1:%d" % (ip, port, port))
            except OSError as e:
                log("bind %s:%d failed: %s" % (ip, port, e))
    if not servers:
        log("no listeners, exiting")
        return 1
    await asyncio.gather(*(s.serve_forever() for s in servers))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(0)
