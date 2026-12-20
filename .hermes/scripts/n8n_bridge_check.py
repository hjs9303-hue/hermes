#!/usr/bin/env python3
import json, urllib.request
r1 = urllib.request.urlopen("http://127.0.0.1:5678/", timeout=5).status
r2 = urllib.request.urlopen("http://127.0.0.1:18080/", timeout=5).status
print(json.dumps({"n8n_5678": r1, "open_webui_18080": r2}))
