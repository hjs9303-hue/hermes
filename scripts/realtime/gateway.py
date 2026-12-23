"""HTTP gateway for other programs to read Hermes realtime data."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "services"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "libs"))

from typing import Any
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import threading

from realtime.hub import hub


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            if self.path == '/status':
                body = json.dumps({"cached": len(hub._cache), "freshness": hub.status().get('freshness', {})}, ensure_ascii=False)
            elif self.path.startswith('/symbol/'):
                symbol = self.path.split('/symbol/')[-1].split('?')[0]
                matches = {k: v for k, v in hub._cache.items() if symbol in k}
                body = json.dumps({
                    "symbol": symbol,
                    "count": len(matches),
                    "items": [
                        {
                            "key": k,
                            "price": (v.get('data') or {}).get('price'),
                            "collected_at": v.get('meta', {}).get('collected_at'),
                            "source": v.get('meta', {}).get('source'),
                            "status": v.get('meta', {}).get('status'),
                        }
                        for k, v in list(matches.items())[:20]
                    ],
                }, ensure_ascii=False)
            elif self.path == '/all':
                body = json.dumps({
                    "count": len(hub._cache),
                    "items": [
                        {
                            "key": k,
                            "price": (v.get('data') or {}).get('price'),
                            "collected_at": v.get('meta', {}).get('collected_at'),
                            "source": v.get('meta', {}).get('source'),
                            "status": v.get('meta', {}).get('status'),
                        }
                        for k, v in list(hub._cache.items())[:100]
                    ],
                }, ensure_ascii=False)
            else:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b'not found')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.end_headers()
            self.wfile.write(body.encode('utf-8'))
        except Exception as e:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(str(e).encode('utf-8'))

    def log_message(self, format, *args):
        pass


def start(port: int = 8765, host: str = '127.0.0.1') -> HTTPServer:
    server = HTTPServer((host, port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def stop(server: HTTPServer) -> None:
    server.shutdown()


if __name__ == '__main__':
    srv = start()
    print('gateway running on http://127.0.0.1:8765  paths: /status /symbol/<SYMBOL> /all')
    try:
        while True:
            pass
    except KeyboardInterrupt:
        stop(srv)
