#!/usr/bin/env python3
"""0-token GitBap RSS collector: fetches new unseen repos into state/gitbap_inbox.json."""
import json, pathlib, re, time, urllib.request, xml.etree.ElementTree as ET

H = pathlib.Path.home() / ".hermes"
IDX = H / "docs/ZERO_ABSORB_INDEX.md"
OUT = H / "state/gitbap_inbox.json"
FEEDS = [
    "https://www.gitbap.com/rss/mcp",
    "https://www.gitbap.com/rss/automation",
    "https://www.gitbap.com/rss/design-ui",
]

def load_seen():
    seen = set()
    if IDX.exists():
        for m in re.findall(r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", IDX.read_text(encoding="utf-8", errors="ignore")):
            seen.add(m.lower())
    return seen

def fetch_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent": "HermesZeroFetch/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()

def main():
    seen = load_seen()
    items, errors = [], []
    picked = set()
    for u in FEEDS:
        try:
            raw = fetch_feed(u)
            root = ET.fromstring(raw)
            for it in root.findall(".//item"):
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                desc = (it.findtext("description") or "").strip()
                slug = title.split()[0].lower() if title else link.lower()
                if not slug or slug in seen or slug in picked:
                    continue
                picked.add(slug)
                items.append({
                    "title": title,
                    "link": link,
                    "summary": re.sub(r"<[^>]+>", " ", desc)[:260].strip(),
                    "feed": u.rsplit("/", 1)[-1],
                })
        except Exception as e:
            errors.append(f"{u}: {e}")
    payload = {
        "updated_ts": int(time.time()),
        "new_count": len(items),
        "seen_count": len(seen),
        "errors": errors,
        "items": items[:15],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "new_count": len(items), "seen_count": len(seen), "errors": len(errors)}, ensure_ascii=False))

if __name__ == "__main__":
    main()
