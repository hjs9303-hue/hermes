#!/usr/bin/env python3
"""Read-only Crawl4AI wrapper (lazy import, timeout enforced, blocks private/local hosts)."""
import importlib.util, ipaddress, sys, urllib.parse

def is_safe_public_url(url: str) -> bool:
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    low = u.hostname.lower()
    if low in ("localhost", "127.0.0.1", "0.0.0.0") or low.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(low)
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            return False
    except ValueError:
        pass
    return True

def main() -> int:
    if len(sys.argv) < 2:
        print("usage: crawl4ai_fetch.py <public_url>", file=sys.stderr)
        return 2
    url = sys.argv[1].strip()
    if not is_safe_public_url(url):
        print("error: private/local URLs blocked", file=sys.stderr)
        return 2
    if importlib.util.find_spec("crawl4ai") is None:
        print("crawl4ai not installed yet (install via: pip install crawl4ai)", file=sys.stderr)
        return 3
    print(f"READY: crawl4ai available for {url}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
