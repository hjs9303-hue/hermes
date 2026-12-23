"""CLI entrypoint for realtime hub: verify, status, refresh."""
from __future__ import annotations

import sys


def main():
    if len(sys.argv) < 2:
        print('Usage: realtime.cli <status|verify|refresh|start-loop|stop-loop> [symbol] [period] [interval]')
        return
    cmd = sys.argv[1]
    from realtime.hub import get_realtime, hub
    from realtime.freshness import verify_once, start_loop, stop_loop
    if cmd == 'status':
        print('cached:', len(hub._cache))
        for key, val in list(hub._cache.items())[:20]:
            meta = val.get('meta', {})
            print(meta.get('symbol'), '->', meta.get('status'), meta.get('collected_at'))
    elif cmd == 'verify':
        print(verify_once())
    elif cmd == 'refresh':
        symbol = sys.argv[2] if len(sys.argv) > 2 else 'AAPL'
        period = sys.argv[3] if len(sys.argv) > 3 else '5d'
        interval = sys.argv[4] if len(sys.argv) > 4 else '1d'
        r = get_realtime(symbol, period=period, interval=interval, refresh=True)
        print(r.get('meta'))
    elif cmd == 'start-loop':
        start_loop()
        print('freshness loop started')
    elif cmd == 'stop-loop':
        stop_loop()
        print('freshness loop stopped')
    else:
        print('unknown command:', cmd)


if __name__ == '__main__':
    main()
