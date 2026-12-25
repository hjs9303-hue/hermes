#!/usr/bin/env python3
"""index_src build → zr_modules/app_builder (110탄 통합 shim · _inline_css/_bundle_css·JS번들 · 롤백 APP_BUILDER_V1=0)."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "scripts" / "zr_modules"))
import app_builder
PARTS = ["01_head_open.html", "03_head_close.html", "04_body", "05_app.js", "06_tail.html"]
def assemble(): return app_builder.assemble_bytes("index")
if __name__ == "__main__": raise SystemExit(app_builder.main(sys.argv[1:], "index"))
