#!/usr/bin/env python3
import json, urllib.request
try:
    r = urllib.request.urlopen("http://127.0.0.1:8000/api/", timeout=5)
    print(json.dumps({"ok": True, "paperless_api_status": r.status}))
except Exception as e:
    print(json.dumps({"ok": False, "detail": str(e)[:120]}))
